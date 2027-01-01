"""Tests that deliberately wrong answers are caught by app.guards."""

import json
from pathlib import Path

import pytest

from app.guards import clean, ground
from app.schema import ExtractionResult

DATA = Path(__file__).parent.parent / "data"
NOTES = {n["id"]: n["text"] for n in json.loads((DATA / "clinical_notes.json").read_text("utf-8"))}
EXPECTED = {n["id"]: n["expected"] for n in json.loads((DATA / "expected.json").read_text("utf-8"))}


def check(note, name, dose, status):
    """Run one medication through the guards: (needs retry?, final medications, log)."""
    answer = ExtractionResult.model_validate(
        {
            "symptoms": [],
            "medications": [{"name": name, "dose": dose, "status": status}],
            "allergies_or_warnings": [],
            "follow_up_actions": [],
            "uncertainty_flags": [],
        }
    )
    result, log = clean(answer, note)
    return bool(ground(answer, note)), [(m.name, m.dose, m.status) for m in result.medications], log


@pytest.mark.parametrize("note_id", NOTES)
def test_answer_key_passes_unchanged(note_id):
    answer = ExtractionResult.model_validate(EXPECTED[note_id])
    assert ground(answer, NOTES[note_id]) == []
    assert clean(answer, NOTES[note_id]) == (answer, [])


# C1: invented or misread names are removed.
@pytest.mark.parametrize(
    ("note_id", "name"),
    [("note_05", "Metformin"), ("note_04", "Penicillin"), ("note_05", "KM"), ("note_01", "Aspirin"), ("note_01", "")],
)
def test_name_not_in_note_is_removed(note_id, name):
    retry, medications, log = check(NOTES[note_id], name, None, "active")
    assert retry and medications == []
    assert log[0].rule == "name_not_in_note"


# C2: invented or swapped doses become null.
@pytest.mark.parametrize(
    ("note_id", "name", "dose"),
    [("note_01", "Ibuprofen", "600mg"), ("note_02", "HCT", "5mg"), ("note_04", "Fosfomycin", "3mg"), ("note_01", "Ibuprofen", "400")],
)
def test_wrong_dose_becomes_null(note_id, name, dose):
    retry, medications, _ = check(NOTES[note_id], name, dose, "uncertain")
    assert retry and medications == [(name, None, "uncertain")]


# C3: what the note itself doubts is unknown, without asking the model again.
@pytest.mark.parametrize("dose", ["1000", "1000mg", "1000?", "", None])
def test_doubtful_note_becomes_uncertain_without_retry(dose):
    retry, medications, _ = check(NOTES["note_05"], "Metf...", dose, "active")
    assert not retry and medications == [("Metf...", None, "uncertain")]


def test_doubtful_dose_with_unit():
    retry, medications, _ = check("Ibuprofen 400mg (?) b. Bed.", "Ibuprofen", "400mg", "active")
    assert not retry and medications == [("Ibuprofen", None, "uncertain")]


# C4: a stopped medication is never shown as active.
@pytest.mark.parametrize("status", ["active", "prescribed"])
def test_stopped_medication_becomes_uncertain(status):
    retry, medications, _ = check(NOTES["note_02"], "Amlodipin", "5mg", status)
    assert retry and medications == [("Amlodipin", "5mg", "uncertain")]


def test_stop_word_does_not_affect_other_medication():
    assert check(NOTES["note_02"], "Ramipril", "5mg", "active") == (False, [("Ramipril", "5mg", "active")], [])


# Accepted spellings, and the optional dosing schedule.
@pytest.mark.parametrize(
    ("note_id", "name", "dose", "expected_dose"),
    [
        ("note_01", "ibuprofen", "400 mg", "400 mg"),
        ("note_02", "HCT", "12,5mg", "12,5mg"),
        ("note_01", "Ibuprofen", "400mg b. Bed.", "400mg b. Bed."),
        ("note_02", "Ramipril", "5mg 1-0-0", "5mg 1-0-0"),
        ("note_02", "Ramipril", "5mg 1-0-1", "5mg"),
        ("note_02", "HCT", "12.5mg 1-0-0", "12.5mg"),
        ("note_04", "Fosfomycin", "3g Einmalgabe", "3g Einmalgabe"),
    ],
)
def test_dose_spelling_and_schedule(note_id, name, dose, expected_dose):
    retry, medications, _ = check(NOTES[note_id], name, dose, "uncertain")
    assert not retry and medications == [(name, expected_dose, "uncertain")]


@pytest.mark.parametrize("dose", ["", None])
def test_missing_dose_asks_again_but_is_not_filled_in(dose):
    retry, medications, log = check(NOTES["note_02"], "Ramipril", dose, "active")
    assert retry and medications == [("Ramipril", None, "active")]
    assert log[0].rule == "dose_missing"


def check_text(field, note, item):
    """Run one text item through the guards: (needs retry?, final list)."""
    empty = {
        "symptoms": [],
        "medications": [],
        "allergies_or_warnings": [],
        "follow_up_actions": [],
        "uncertainty_flags": [],
    }
    answer = ExtractionResult.model_validate({**empty, field: [item]})
    return bool(ground(answer, note)), getattr(clean(answer, note)[0], field)


# C5: invented or denied symptoms are removed.
@pytest.mark.parametrize(
    ("note", "symptom"),
    [
        (NOTES["note_01"], "Halsschmerzen"),
        (NOTES["note_01"], "Husten"),
        (NOTES["note_04"], "Dysurie"),
        (NOTES["note_01"], "Fieber"),
        (NOTES["note_01"], "kein Fieber"),
        (NOTES["note_01"], "Fieber > 38.5 C"),
        ("Gestern kein Fieber, heute Fieber.", "Fieber"),
        ("Kein Husten oder Fieber.", "Fieber"),
        ("Keine Übelkeit.", "Uebelkeit"),
        ("Patient ohne Schwindel.", "Schwindel"),
    ],
)
def test_wrong_symptom_is_removed(note, symptom):
    assert check_text("symptoms", note, symptom) == (True, [])


@pytest.mark.parametrize(
    ("note", "symptom"),
    [
        (NOTES["note_01"], "trockenen Reizhusten"),
        (NOTES["note_01"], "trockener Reizhusten seit 3 Tagen"),
        ("Kopfschmerzen, kein Schwindel.", "Kopfschmerzen"),
        ("Husten ohne Auswurf.", "Husten"),
        ("Husten ohne Auswurf.", "Husten ohne Auswurf"),
        ("Husten seit 3 Tagen, kein Fieber seit 2 Tagen.", "Husten seit 3 Tagen"),
        ("Starke Übelkeit.", "starke Uebelkeit"),
    ],
)
def test_real_symptom_is_kept(note, symptom):
    assert check_text("symptoms", note, symptom) == (False, [symptom])


@pytest.mark.parametrize("field", ["symptoms", "follow_up_actions"])
def test_blank_item_is_dropped_without_retry(field):
    assert check_text(field, NOTES["note_03"], "") == (False, [])


# C6: follow-ups with an invented date, number, weekday or action are removed.
@pytest.mark.parametrize(
    ("note_id", "action"),
    [
        ("note_03", "Termin zur Nachsorge am 05.01.2027"),
        ("note_03", "Termin zur Nachsorge am Mittwoch"),
        ("note_03", "Blutabnahme"),
        ("note_05", "Pause vor KM-CT am 14.05.2027"),
        ("note_01", "Wiedervorstellung bei Fieber > 39 C"),
        ("note_01", "Wiedervorstellung in 1 Woche"),
    ],
)
def test_invented_follow_up_is_removed(note_id, action):
    assert check_text("follow_up_actions", NOTES[note_id], action) == (True, [])


@pytest.mark.parametrize(
    ("note_id", "action"),
    [
        ("note_03", "Nachsorge am kommenden Dienstag"),
        ("note_05", "Pause vor KM-CT am 14.05."),
        ("note_01", "Wiedervorstellung bei Fieber > 38,5 C"),
    ],
)
def test_real_follow_up_is_kept(note_id, action):
    assert check_text("follow_up_actions", NOTES[note_id], action) == (False, [action])
