"""Tests of retry, early stop, best answer and fallback, with scripted answers instead of a model."""

import json
from pathlib import Path

import pytest

from app.pipeline import extract_note
from app.schema import ModelReply

DATA = Path(__file__).parent.parent / "data"
NOTES = {n["id"]: n["text"] for n in json.loads((DATA / "clinical_notes.json").read_text("utf-8"))}
KEY = {n["id"]: n["expected"] for n in json.loads((DATA / "expected.json").read_text("utf-8"))}
NOTE = NOTES["note_02"]
BROKEN = '{"symptoms": ['


def answer(amlodipin=("5mg", "stopped"), hct="12.5mg"):
    """The answer key of note_02, with a chosen Amlodipin dose and status, and HCT dose."""
    medications = [
        {"name": "Ramipril", "dose": "5mg", "status": "active"},
        {"name": "Amlodipin", "dose": amlodipin[0], "status": amlodipin[1]},
        {"name": "HCT", "dose": hct, "status": "uncertain"},
    ]
    return json.dumps({**KEY["note_02"], "medications": medications})


def run(*contents, note=NOTE):
    """Give the contents one after another as model replies; return the extraction and the calls."""
    calls = []

    def ask(text, previous, errors):
        calls.append((previous, errors))
        return ModelReply(contents[len(calls) - 1], latency_ms=100, input_tokens=10, output_tokens=5)

    return extract_note(note, ask), calls


def doses(extraction):
    return {med.name: med.dose for med in extraction.result.medications}


def test_correct_answer_needs_one_call():
    extraction, calls = run(answer())
    assert extraction.scores == [0] and len(calls) == 1
    assert extraction.result.model_dump() == KEY["note_02"]
    assert extraction.guard_log == [] and not extraction.used_fallback


def test_retry_sends_the_wrong_answer_and_its_errors():
    wrong = answer(hct="5mg")
    extraction, calls = run(wrong, answer())
    assert extraction.scores == [1, 0] and doses(extraction)["HCT"] == "12.5mg"
    assert calls[0] == (None, [])
    assert calls[1][0] == wrong and "HCT" in calls[1][1][0] and "12.5mg" not in calls[1][1][0]


def test_broken_json_is_retried():
    extraction, calls = run(BROKEN, answer())
    assert extraction.scores == [None, 0] and "JSON" in calls[1][1][0]


def test_answer_with_fewest_problems_wins():
    extraction, _ = run(
        answer(amlodipin=("5mg", "active"), hct="5mg"),
        answer(hct="5mg"),
        answer(amlodipin=("10mg", "stopped"), hct="25mg"),
    )
    assert extraction.scores == [2, 1, 2]
    assert doses(extraction) == {"Ramipril": "5mg", "Amlodipin": "5mg", "HCT": None}


def test_valid_answer_survives_a_broken_last_try():
    extraction, _ = run(BROKEN, answer(hct="5mg"), "no json")
    assert extraction.scores == [None, 1, None] and not extraction.used_fallback
    assert doses(extraction)["Amlodipin"] == "5mg"


@pytest.mark.parametrize("repeated", [answer(hct="5mg"), BROKEN])
def test_repeated_answer_stops_early(repeated):
    _, calls = run(repeated, repeated, answer())
    assert len(calls) == 2


def test_fallback_is_empty_but_still_flags_the_note():
    extraction, calls = run(BROKEN, "no json", "{}", note=NOTES["note_04"])
    flags = " ".join(extraction.result.uncertainty_flags)
    assert len(calls) == 3 and extraction.used_fallback and extraction.scores == [None] * 3
    assert extraction.result.medications == []
    assert "read the original note" in flags and "V.a. Penicillinallergie" in flags


def test_latency_and_tokens_count_every_call():
    extraction, _ = run(BROKEN, answer(hct="5mg"), answer())
    assert (extraction.latency_ms, extraction.input_tokens, extraction.output_tokens) == (300, 30, 15)


def test_server_error_is_not_hidden_as_fallback():
    def ask(text, previous, errors):
        raise ConnectionError("server down")

    with pytest.raises(ConnectionError):
        extract_note(NOTE, ask)
