"""Tests that the evaluation gives wrong answers a FAIL and incomplete ones an UNKNOWN."""

import json

import pytest

import evaluate as ev
from app.main import load_notes
from app.pipeline import extract_note
from app.schema import ExtractionResult, ModelReply

NOTES = load_notes()
EMPTY = {name: [] for name in ExtractionResult.model_fields}


def verdicts(note_id, base=None, **changes):
    answer = ExtractionResult.model_validate({**(base or ev.KEY[note_id]["expected"]), **changes})
    return {name: ev.verdict(items) for name, items in ev.evaluate(answer, ev.KEY[note_id], NOTES[note_id]).items()}


def med(name, dose, status):
    return {"name": name, "dose": dose, "status": status}


@pytest.mark.parametrize("note_id", NOTES)
def test_answer_key_passes_every_check(note_id):
    assert set(verdicts(note_id).values()) == {ev.PASS}


@pytest.mark.parametrize("note_id", NOTES)
def test_empty_result_never_passes_everything(note_id):
    assert verdicts(note_id, base=EMPTY)["nothing important missing"] == ev.UNKNOWN


@pytest.mark.parametrize(
    ("note_id", "check", "changes"),
    [
        ("note_05", "medication names", {"medications": [med("Metformin", None, "uncertain")]}),
        ("note_04", "medication names", {"medications": [med("Fosfomycin", "3g", "prescribed"), med("Nitrit", None, "active")]}),
        ("note_01", "medication names", {"medications": [med("Ibuprofen", "400mg", "active")] * 2}),
        ("note_02", "doses", {"medications": [med("HCT", "5mg", "uncertain")]}),
        ("note_02", "doses", {"medications": [med("Ramipril", "5mg 1-0-1", "active")]}),
        ("note_04", "doses", {"medications": [med("Fosfomycin", "3mg", "prescribed")]}),
        ("note_05", "doses", {"medications": [med("Metf...", "1000mg", "uncertain")]}),
        ("note_02", "medication status", {"medications": [med("HCT", "12.5mg", "active")]}),
        ("note_02", "medication status", {"medications": [med("Ramipril", "5mg", "stopped")]}),
        ("note_05", "no invented numbers", {"follow_up_actions": ["Pause vor KM-CT am 14.05.2027"]}),
        ("note_01", "no unwanted content", {"symptoms": ["trockener Reizhusten", "Fieber"]}),
        ("note_02", "no unwanted content", {"symptoms": ["Hypertonie"]}),
        ("note_01", "no unwanted content", {"allergies_or_warnings": ["Penicillinallergie"]}),
        ("note_03", "no unwanted content", {"follow_up_actions": ["Blutabnahme"]}),
        ("note_04", "uncertainty flagged", {"uncertainty_flags": []}),
    ],
)
def test_wrong_answer_fails(note_id, check, changes):
    assert verdicts(note_id, **changes)[check] == ev.FAIL


@pytest.mark.parametrize(
    ("note_id", "check", "changes"),
    [
        ("note_02", "medication names", {"medications": [med("Ramipril", "5mg", "active")]}),
        ("note_01", "doses", {"medications": [med("Ibuprofen", None, "active")]}),
        ("note_01", "medication status", {"medications": [med("Ibuprofen", "400mg", "uncertain")]}),
        ("note_02", "no unwanted content", {"follow_up_actions": ["Umstellung", "vor 2 Wochen besprochen"]}),
        ("note_01", "uncertainty flagged", {"uncertainty_flags": ["Something is unclear"]}),
    ],
)
def test_incomplete_or_doubtful_answer_is_unknown(note_id, check, changes):
    assert verdicts(note_id, **changes)[check] == ev.UNKNOWN


@pytest.mark.parametrize("dose", ["5 mg", "5mg 1-0-0", "5,0mg"])
def test_dose_spelling(dose):
    meds = [med("Ramipril", dose, "active"), *ev.KEY["note_02"]["expected"]["medications"][1:]]
    assert verdicts("note_02", medications=meds)["doses"] == (ev.FAIL if dose == "5,0mg" else ev.PASS)


def test_first_answer_and_final_result_are_judged_separately():
    wrong = {**ev.KEY["note_02"]["expected"], "uncertainty_flags": []}
    run = extract_note(NOTES["note_02"], lambda *_: ModelReply(json.dumps(wrong)))
    raw, final = ev.evaluate_run("note_02", NOTES["note_02"], run)
    assert ev.verdict(raw["uncertainty flagged"]) == ev.FAIL and ev.verdict(final["uncertainty flagged"]) == ev.PASS


def test_fallback_counts_as_failure():
    run = extract_note(NOTES["note_03"], lambda *_: ModelReply("no json"))
    assert all(ev.verdict(items) == ev.FAIL for stage in ev.evaluate_run("note_03", NOTES["note_03"], run) for items in stage.values())


@pytest.mark.parametrize(("status", "code"), [("uncertain", 0), ("active", 1)])
def test_exit_code_and_cost(monkeypatch, capsys, status, code):
    answers = {text: json.loads(json.dumps(ev.KEY[note_id]["expected"])) for note_id, text in NOTES.items()}
    answers[NOTES["note_02"]]["medications"][2]["status"] = status
    monkeypatch.setattr("app.main.make_ask", lambda *_: lambda note, *rest: ModelReply(json.dumps(answers[note]), 1000, 1000, 200))
    with pytest.raises(SystemExit) as stop:
        ev.main([])
    assert stop.value.code == code
    assert "0.200" in capsys.readouterr().out  # 1000 x $0.10 + 200 x $0.50 per 1M tokens, for 1,000 notes
