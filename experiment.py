"""Runs the five notes with thinking on and off, and logs prompt, quality, speed and tokens.

    uv run python experiment.py --repeat 2

Every run is added to experiments/runs.jsonl (full prompt and answers), and the
table in PROMPT_LOG.md is rebuilt from that file. Quality is measured on the
model's first answer, before the guards change anything.
"""

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path

from app.guards import all_words_in_note, normalize
from app.llm import PROMPT_VERSION, ROOT, SYSTEM_PROMPT, Settings, make_ask
from app.main import load_notes
from app.pipeline import extract_note, validate

RUNS_FILE = ROOT / "experiments" / "runs.jsonl"
LOG_FILE = ROOT / "PROMPT_LOG.md"
START, END = "<!-- runs:start -->\n", "<!-- runs:end -->"
KEY = {n["id"]: n for n in json.loads((ROOT / "data" / "expected.json").read_text("utf-8"))}
# USD per 1 million tokens (input, output), OpenRouter list of 2027-01-01.
PRICES = {"Haiku 5.5": (0.10, 0.50), "GPT-5 mini": (0.25, 2.00), "Sonnet 5.6": (2.00, 10.00)}


def measure(note_id: str, note: str, content: str) -> dict[str, int]:
    """Compare one raw answer with the answer key. Only counts, no pass or fail."""
    key, checks = KEY[note_id]["expected"], KEY[note_id]["checks"]
    counts = dict.fromkeys(("dose", "dose_of", "status", "status_of", "found", "found_of", "flags", "flags_of", "unwanted"), 0)
    counts["dose_of"] = counts["status_of"] = len(key["medications"])
    answer, _ = validate(content)
    given = {normalize(m.name).strip(" ."): m for m in answer.medications} if answer else {}
    for med in key["medications"]:
        found = given.pop(normalize(med["name"]).strip(" ."), None)
        strength = (found.dose or "").replace(" ", "").startswith(med["dose"]) if found and med["dose"] else None
        counts["dose"] += bool(found) and (strength if med["dose"] else found.dose is None)
        counts["status"] += bool(found) and found.status == med["status"]
    counts["unwanted"] += len(given)  # medications that are not in the answer key

    def text(field: str) -> str:
        items = getattr(answer, field) if answer else []
        return normalize(" | ".join(item if isinstance(item, str) else item.name for item in items))

    for field, groups in checks["required"].items():
        name = "flags" if field == "uncertainty_flags" else "found"
        counts[f"{name}_of"] += len(groups)
        counts[name] += sum(any(normalize(word) in text(field) for word in group) for group in groups)
    for field, forbidden in checks["forbidden"].items():
        if field != "medications":
            counts["unwanted"] += sum(normalize(word) in text(field) for word in forbidden)
    if answer:  # a warning must come from the note, and the key must have one at all
        warnings = answer.allergies_or_warnings
        counts["unwanted"] += sum(not key["allergies_or_warnings"] or not all_words_in_note(w, note) for w in warnings)
    return counts


def run_once(thinking: bool, replay_file: Path | None = None) -> dict:
    ask = make_ask("replay" if replay_file else "live", thinking=thinking, replay_file=replay_file)
    settings, notes, totals = Settings(), {}, {}
    for note_id, note in load_notes().items():
        answers = []

        def keep(*args):
            answers.append(ask(*args))
            return answers[-1]

        run = extract_note(note, keep)
        for name, value in measure(note_id, note, answers[0].content).items():
            totals[name] = totals.get(name, 0) + value
        notes[note_id] = {
            "latency_ms": round(run.latency_ms), "input_tokens": run.input_tokens, "output_tokens": run.output_tokens,
            "scores": run.scores, "answers": [a.content for a in answers], "final": run.result.model_dump(),
        }  # fmt: skip
    return {
        "time": datetime.now().isoformat(timespec="minutes"), "prompt": PROMPT_VERSION,
        "prompt_sha": hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()[:8], "prompt_text": SYSTEM_PROMPT,
        "model": settings.llm_model, "thinking": thinking, "max_tokens": settings.llm_max_tokens,
        "quality": totals, "notes": notes,
    }  # fmt: skip


def table(runs: list[dict]) -> str:
    lines = [
        "| Prompt | Thinking | Dosis | Status | Isi penting | Flag model | Isi keliru | Panggilan | Detik/catatan | Terlama | Token masuk+keluar | " + " | ".join(PRICES) + " |",
        "|" + "---|" * (11 + len(PRICES)),
    ]
    for run in runs:
        q, notes = run["quality"], run["notes"].values()
        size = len(notes)
        tokens = [sum(n[name] for n in notes) / size for name in ("input_tokens", "output_tokens")]
        cells = [
            f"{run['prompt']} `{run['prompt_sha']}`", "nyala" if run["thinking"] else "mati",
            *(f"{q[name]}/{q[name + '_of']}" for name in ("dose", "status", "found", "flags")), str(q["unwanted"]),
            str(sum(len(n["scores"]) for n in notes)),
            f"{sum(n['latency_ms'] for n in notes) / size / 1000:.1f}", f"{max(n['latency_ms'] for n in notes) / 1000:.1f}",
            f"{tokens[0]:.0f}+{tokens[1]:.0f}",
            *(f"${(tokens[0] * p[0] + tokens[1] * p[1]) / 1000:.2f}" for p in PRICES.values()),
        ]  # fmt: skip
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure the current prompt and log the result.")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--thinking", choices=["on", "off", "both"], default="both")
    parser.add_argument("--replay-file", type=Path, help="log an existing recording instead of asking the model")
    args = parser.parse_args()
    RUNS_FILE.parent.mkdir(exist_ok=True)
    for thinking in {"on": [True], "off": [False], "both": [False, True]}[args.thinking]:
        for _ in range(args.repeat):
            with RUNS_FILE.open("a", encoding="utf-8") as file:
                file.write(json.dumps(run_once(thinking, args.replay_file), ensure_ascii=False) + "\n")
    runs = [json.loads(line) for line in RUNS_FILE.read_text("utf-8").splitlines()]
    text = LOG_FILE.read_text("utf-8")
    before, rest = text.split(START)
    LOG_FILE.write_text(before + START + table(runs) + END + rest.split(END)[1], "utf-8")
    print(table(runs))


if __name__ == "__main__":
    main()
