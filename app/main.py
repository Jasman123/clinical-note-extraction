"""Script: runs the pipeline on every note and prints the JSON results.

The JSON goes to stdout and the run details to stderr, so this works:
    uv run python -m app.main > results.json
"""

import argparse
import json
import sys

from pydantic import ValidationError

from app.llm import ROOT, ModelUnavailable, ReplayMissing, make_ask
from app.pipeline import Extraction, extract_note

NOTES_FILE = ROOT / "data" / "clinical_notes.json"


def load_notes() -> dict[str, str]:
    return {note["id"]: note["text"] for note in json.loads(NOTES_FILE.read_text("utf-8"))}


def parse_args(argv: list[str] | None, description: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=description)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--replay", dest="mode", action="store_const", const="replay", help="use recorded answers, no model needed")
    source.add_argument("--record", dest="mode", action="store_const", const="record", help="ask the model and save its answers")
    parser.add_argument("--language", choices=["en", "de"], default="en", help="language of the uncertainty flags")
    parser.add_argument("--thinking", choices=["on", "off"], default="off", help="let the model reason first: slower, more tokens")
    parser.set_defaults(mode="live")
    return parser.parse_args(argv)


def run_all(mode: str, language: str, thinking: bool) -> dict[str, Extraction]:
    """Extract every note, or stop with a clear message if that is not possible."""
    try:
        ask = make_ask(mode, language, thinking)
        return {note_id: extract_note(text, ask, language) for note_id, text in load_notes().items()}
    except (ModelUnavailable, ReplayMissing) as error:
        sys.exit(f"Stopped: {error}")
    except ValidationError as error:  # settings; do not print the values, one of them is the API key
        names = ", ".join(str(e["loc"][0]).upper() for e in error.errors())
        sys.exit(f"Stopped: check {names} in .env (see .env.example)")


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv, "Extract structured JSON from the clinical notes.")
    extractions = run_all(args.mode, args.language, args.thinking == "on")
    for note_id, run in extractions.items():
        print(
            f"{note_id}: {len(run.scores)} call(s), problems per call {run.scores}, {run.latency_ms:.0f} ms, "
            f"{run.input_tokens}+{run.output_tokens} tokens{', FALLBACK' if run.used_fallback else ''}",
            file=sys.stderr,
        )
    results = {note_id: run.result.model_dump() for note_id, run in extractions.items()}
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
