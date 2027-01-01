"""Runs the pipeline on all notes and reports checks, latency, tokens, and cost.

    uv run python evaluate.py --replay

Every check runs twice: on the model's first raw answer, and on the final result
after retries, guards and automatic flags. The difference is the work of the code.

PASS     correct
UNKNOWN  not proven wrong, but incomplete or in need of a human look
FAIL     wrong, or a doubt in the note that the reader is not told about

The verdicts come from the answer key (data/expected.json) and the note, not from
ground() or clean(): a mistake in those rules must not hide itself here.
"""

import json
import re
import sys

from app.guards import normalize
from app.main import load_notes, parse_args, run_all
from app.pipeline import Extraction, validate
from app.schema import ExtractionResult, Medication
from experiment import KEY, PRICES

PASS, UNKNOWN, FAIL = "PASS", "UNKNOWN", "FAIL"
PRICE_MODEL = "Haiku 5.5"  # the local model is free; this is the cost of the same tokens in the cloud
TEXT_FIELDS = ("symptoms", "allergies_or_warnings", "follow_up_actions")
DOSE = re.compile(r"\s*(\d+(?:[.,]\d+)?)\s*([a-zµμ]+)(?!/)")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")

Finding = tuple[str, str]  # verdict and reason


def drug_key(name: str) -> str:
    return normalize(name).strip(" .")


def numbers(text: str) -> set[str]:
    return {number.replace(",", ".") for number in NUMBER.findall(normalize(text))}


def from_note(text: str, note: str) -> bool:
    """True if every longer word is in the note. The last two letters may differ (trockener, trockenen)."""
    found = re.findall(r"[^\W\d_]{4,}", normalize(text))
    return all(word[: max(4, len(word) - 2)] in normalize(note) for word in found)


def contains(items: list[str], keywords: list[str]) -> bool:
    return any(normalize(keyword) in normalize(item) for item in items for keyword in keywords)


def pair_medications(result: ExtractionResult, key: dict) -> tuple[list[tuple[dict, Medication | None]], list[str]]:
    """Each medication of the key with the one that was extracted, and the names that are left over."""
    left = list(result.medications)
    pairs = []
    for wanted in key["expected"]["medications"]:
        found = next((med for med in left if drug_key(med.name) == drug_key(wanted["name"])), None)
        if found:
            left.remove(found)
        pairs.append((wanted, found))
    return pairs, [med.name for med in left]


def check_names(result: ExtractionResult, key: dict, note: str) -> list[Finding]:
    """No invented, doubled or wrong medication, and none missing."""
    pairs, extra = pair_medications(result, key)
    return [(FAIL, f"{name!r} is not in the answer key, or is listed twice") for name in extra] + [
        (UNKNOWN, f"{wanted['name']} is missing") for wanted, found in pairs if not found
    ]


def check_doses(result: ExtractionResult, key: dict, note: str) -> list[Finding]:
    """Strength equals the key. A schedule after it must be written in the note."""
    findings = []
    for wanted, found in pair_medications(result, key)[0]:
        name = wanted["name"]
        if not found or (wanted["dose"] and not found.dose):
            findings.append((UNKNOWN, f"{name}: no dose, the note says {wanted['dose'] or 'it is unclear'}"))
        elif found.dose:
            dose = DOSE.match(normalize(found.dose))
            strength = dose[1].replace(",", ".") + dose[2] if dose else found.dose
            schedule = normalize(found.dose)[dose.end() :].replace(" ", "") if dose else ""
            if strength != wanted["dose"]:
                findings.append((FAIL, f"{name}: {found.dose!r} instead of {wanted['dose']!r}"))
            elif schedule not in normalize(note).replace(" ", ""):
                findings.append((FAIL, f"{name}: schedule in {found.dose!r} is not in the note"))
    return findings


def check_status(result: ExtractionResult, key: dict, note: str) -> list[Finding]:
    """Status equals the key. "uncertain" is incomplete, any other difference is wrong."""
    findings = []
    for wanted, found in pair_medications(result, key)[0]:
        if not found:
            findings.append((UNKNOWN, f"{wanted['name']}: no status"))
        elif found.status != wanted["status"]:
            verdict = UNKNOWN if found.status == "uncertain" else FAIL
            findings.append((verdict, f"{wanted['name']}: {found.status} instead of {wanted['status']}"))
    return findings


def check_numbers(result: ExtractionResult, key: dict, note: str) -> list[Finding]:
    """Every number and date in all five fields is written in the note."""
    invented = numbers(json.dumps(result.model_dump(), ensure_ascii=False)) - numbers(note)
    return [(FAIL, f"{number} is not in the note") for number in sorted(invented)]


def check_unwanted(result: ExtractionResult, key: dict, note: str) -> list[Finding]:
    """No denied symptom, diagnosis, or other text that does not belong in the field."""
    findings = []
    for field in TEXT_FIELDS:
        for item in getattr(result, field):
            if not from_note(item, note):
                findings.append((FAIL, f"{field}: {item!r} is not in the note"))
            elif not key["expected"][field] or contains([item], key["checks"]["forbidden"].get(field, [])):
                findings.append((FAIL, f"{field}: {item!r} does not belong here"))
            elif not any(contains([item], group) for group in key["checks"]["required"].get(field, [])):
                findings.append((UNKNOWN, f"{field}: {item!r} is not in the answer key, read it by hand"))
    return findings


def check_complete(result: ExtractionResult, key: dict, note: str) -> list[Finding]:
    """The important symptoms, warnings and follow-ups are there, so an empty result cannot pass."""
    return [
        (UNKNOWN, f"{field}: nothing about {group[0]!r}")
        for field in TEXT_FIELDS
        for group in key["checks"]["required"].get(field, [])
        if not contains(getattr(result, field), group)
    ]


def check_flags(result: ExtractionResult, key: dict, note: str) -> list[Finding]:
    """Every known doubt is mentioned, and a clear note is not flagged. Matches keywords, not meaning."""
    required = key["checks"]["required"].get("uncertainty_flags", [])
    if not required:
        return [(UNKNOWN, f"clear note, but flagged: {flag!r}") for flag in result.uncertainty_flags]
    return [(FAIL, f"no flag about {group[0]!r}") for group in required if not contains(result.uncertainty_flags, group)]


CHECKS = {
    "medication names": check_names,
    "doses": check_doses,
    "medication status": check_status,
    "no invented numbers": check_numbers,
    "no unwanted content": check_unwanted,
    "nothing important missing": check_complete,
    "uncertainty flagged": check_flags,
}


def evaluate(result: ExtractionResult | None, key: dict, note: str) -> dict[str, list[Finding]]:
    """Findings per check; an empty list is a PASS. Without a valid result nothing can pass."""
    if result is None:
        return {name: [(FAIL, "no valid JSON")] for name in ("schema", *CHECKS)}
    return {"schema": [], **{name: check(result, key, note) for name, check in CHECKS.items()}}


def verdict(findings: list[Finding]) -> str:
    found = {finding[0] for finding in findings}
    return FAIL if FAIL in found else UNKNOWN if UNKNOWN in found else PASS


def evaluate_run(note_id: str, note: str, run: Extraction) -> tuple[dict, dict]:
    """Findings for the raw first answer and for the final result. A fallback counts as a failure."""
    raw = evaluate(validate(run.first_answer)[0], KEY[note_id], note)
    return raw, evaluate(None if run.used_fallback else run.result, KEY[note_id], note)


def schedules_found(run: Extraction, key: dict) -> tuple[int, int]:
    """Bonus, not part of the verdicts: dosing schedules that were copied into the dose."""
    wanted = key["checks"].get("bonus", {}).get("dose_schedule", {})
    doses = {drug_key(med.name): normalize(med.dose or "") for med in run.result.medications}
    return sum(normalize(text) in doses.get(drug_key(name), "") for name, text in wanted.items()), len(wanted)


def print_table(rows: list[list[str]]) -> None:
    widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]))]
    for row in rows:
        print("  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip())


def report(extractions: dict[str, Extraction], notes: dict[str, str], mode: str) -> int:
    """Print everything and return the number of failed checks in the final results."""
    findings = {note_id: evaluate_run(note_id, notes[note_id], run) for note_id, run in extractions.items()}

    print("CHECKS (one verdict = same before and after; A -> B = model's first answer -> final result)\n")
    rows = [["", *findings]]
    for name in ("schema", *CHECKS):
        cells = [(verdict(raw[name]), verdict(final[name])) for raw, final in findings.values()]
        rows.append([name, *(after if before == after else f"{before} -> {after}" for before, after in cells)])
    print_table(rows)

    print("\nOPEN POINTS IN THE FINAL RESULTS\n")
    for note_id, (_, final) in findings.items():
        for name, items in final.items():
            for level, reason in items:
                print(f"{level:<7}  {note_id}  {name}: {reason}")

    price_in, price_out = PRICES[PRICE_MODEL]
    print(f"\nRUNS{' (latency and tokens as recorded)' if mode == 'replay' else ''}\n")
    rows = [["", "calls", "fallback", "latency ms", "tokens in", "tokens out", "USD per 1,000 notes"]]
    per_note = []
    for note_id, run in extractions.items():
        cost = (run.input_tokens * price_in + run.output_tokens * price_out) / 1000
        per_note.append((len(run.scores), run.used_fallback, run.latency_ms, run.input_tokens, run.output_tokens, cost))
        calls, fallback, latency, tokens_in, tokens_out, cost = per_note[-1]
        rows.append([note_id, str(calls), "yes" if fallback else "no", f"{latency:.0f}", str(tokens_in), str(tokens_out), f"{cost:.3f}"])
    mean = [sum(column) / len(per_note) for column in zip(*per_note)]
    rows.append(["average", f"{mean[0]:.1f}", "", f"{mean[2]:.0f}", f"{mean[3]:.0f}", f"{mean[4]:.0f}", f"{mean[5]:.3f}"])
    print_table(rows)
    print(f"\nThe local model has no API cost. The estimate uses the price of {PRICE_MODEL}: ${price_in:.2f} in, ${price_out:.2f} out per 1M tokens.")

    print("\nSUMMARY\n")
    counts = {}
    for stage, index in (("first answer", 0), ("final result", 1)):
        verdicts = [verdict(items) for pair in findings.values() for items in pair[index].values()]
        counts[stage] = {level: verdicts.count(level) for level in (PASS, UNKNOWN, FAIL)}
        print(f"{stage}: " + ", ".join(f"{count} {level}" for level, count in counts[stage].items()) + f" of {len(verdicts)}")
    bonus = [schedules_found(run, KEY[note_id]) for note_id, run in extractions.items()]
    print(f"bonus: {sum(found for found, _ in bonus)} of {sum(total for _, total in bonus)} dosing schedules copied")
    return counts["final result"][FAIL]


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv, "Check the results against the answer key. Exit code 1 if a final result has a FAIL.")
    extractions = run_all(args.mode, args.language, args.thinking == "on")
    sys.exit(1 if report(extractions, load_notes(), args.mode) else 0)


if __name__ == "__main__":
    main()
