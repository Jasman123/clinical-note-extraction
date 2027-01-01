"""Tests that uncertainty always reaches the reader, without hiding the model's own work."""

import json
from pathlib import Path

import pytest

from app.flags import add_flags
from app.guards import clean
from app.schema import ExtractionResult

DATA = Path(__file__).parent.parent / "data"
NOTES = {n["id"]: n["text"] for n in json.loads((DATA / "clinical_notes.json").read_text("utf-8"))}
KEY = {n["id"]: n for n in json.loads((DATA / "expected.json").read_text("utf-8"))}


def run(note_id, language="en", **changes):
    """Take the answer key, apply changes, and run clean() and add_flags()."""
    answer = ExtractionResult.model_validate({**KEY[note_id]["expected"], **changes})
    result, log = clean(answer, NOTES[note_id])
    return add_flags(result, NOTES[note_id], log, language)


@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize("note_id", NOTES)
def test_forgotten_flags_are_added(note_id, language):
    result, _ = run(note_id, language, uncertainty_flags=[])
    text = " ".join(result.uncertainty_flags).lower()
    for alternatives in KEY[note_id]["checks"]["required"].get("uncertainty_flags", []):
        assert any(word.lower() in text for word in alternatives), alternatives


def test_clear_note_gets_no_flags():
    assert run("note_01")[0].uncertainty_flags == []


def test_model_flags_are_kept_and_not_repeated():
    own = "Allergy is only a suspicion ('V.a. Penicillinallergie')"
    result, added = run("note_04", uncertainty_flags=[own])
    assert result.uncertainty_flags[0] == own and own not in added
    assert not any("V.a." in flag for flag in added)
    assert any("nicht gesichert" in flag for flag in added)


def test_model_flag_in_its_own_words_is_not_repeated():
    own = "Switch to HCT 12.5mg was only discussed ('besprochen')"
    _, added = run("note_02", uncertainty_flags=[own])
    assert not any("besprochen" in flag for flag in added)


@pytest.mark.parametrize(
    ("note_id", "changes", "invented"),
    [
        ("note_02", {"medications": [{"name": "HCT", "dose": "25mg", "status": "uncertain"}]}, "25mg"),
        ("note_05", {"medications": [{"name": "Metformin", "dose": None, "status": "active"}]}, "Metformin"),
        ("note_01", {"symptoms": ["Halsschmerzen"]}, "Halsschmerzen"),
        ("note_03", {"follow_up_actions": ["Nachsorge am 05.01.2027"]}, "05.01.2027"),
        ("note_05", {"uncertainty_flags": ["CT on 14.05.2027 must be verified"]}, "2027"),
    ],
)
@pytest.mark.parametrize("language", ["en", "de"])
def test_removed_value_is_flagged_but_not_repeated(note_id, changes, invented, language):
    result, added = run(note_id, language, **{"uncertainty_flags": [], **changes})
    assert any("removed" in flag or "entfernt" in flag for flag in added)
    assert invented not in result.model_dump_json()
