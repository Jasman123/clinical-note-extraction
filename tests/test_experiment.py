"""Tests that the experiment log measures answers correctly."""

import json

from app.main import load_notes
from experiment import KEY, measure

NOTES = load_notes()


def total(note_id, **changes):
    return measure(note_id, NOTES[note_id], json.dumps({**KEY[note_id]["expected"], **changes}))


def test_answer_key_gets_full_marks():
    for note_id in NOTES:
        counts = total(note_id)
        assert all(counts[name] == counts[f"{name}_of"] for name in ("dose", "status", "found", "flags")), note_id
        assert counts["unwanted"] == 0, note_id


def test_empty_or_broken_answer_finds_nothing():
    for content in ("no json", json.dumps({k: [] for k in KEY["note_02"]["expected"]})):
        counts = measure("note_02", NOTES["note_02"], content)
        assert counts["dose"] == counts["status"] == counts["found"] == counts["flags"] == 0


def test_wrong_values_are_counted():
    hct = {"name": "HCT", "dose": "5mg", "status": "active"}
    counts = total("note_02", medications=[hct], symptoms=["Hypertonie"])
    assert (counts["dose"], counts["status"], counts["unwanted"]) == (0, 0, 1)
    assert total("note_01", allergies_or_warnings=["V.a."])["unwanted"] == 1
