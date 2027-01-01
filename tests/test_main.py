"""Tests of the command line: clean JSON on stdout, clear errors, no leaked key."""

import json

import pytest

import app.llm
import app.main
from app.llm import ModelUnavailable
from app.schema import ExtractionResult, ModelReply

KEY = {n["id"]: n["expected"] for n in json.loads((app.main.ROOT / "data" / "expected.json").read_text("utf-8"))}


def test_prints_one_strict_result_per_note(monkeypatch, capsys):
    answers = {text: json.dumps(KEY[note_id]) for note_id, text in app.main.load_notes().items()}
    monkeypatch.setattr(app.main, "make_ask", lambda mode, language: lambda note, *_: ModelReply(answers[note]))
    app.main.main([])
    output = capsys.readouterr()
    results = json.loads(output.out)
    assert list(results) == list(KEY)
    for result in results.values():
        ExtractionResult.model_validate(result)
    assert "note_05: 1 call(s)" in output.err


def test_dead_server_stops_with_a_message_and_no_json(monkeypatch, capsys):
    def ask(*_):
        raise ModelUnavailable("No answer from http://example/v1")

    monkeypatch.setattr(app.main, "make_ask", lambda mode, language: ask)
    with pytest.raises(SystemExit, match="No answer from"):
        app.main.main([])
    assert capsys.readouterr().out == ""


def test_missing_setting_is_named_without_showing_the_key(monkeypatch):
    monkeypatch.setitem(app.llm.Settings.model_config, "env_file", None)
    monkeypatch.setenv("LLM_BASE_URL", "http://example/v1")
    monkeypatch.setenv("LLM_API_KEY", "secret-test-key")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    with pytest.raises(SystemExit) as error:
        app.main.main([])
    assert "LLM_MODEL" in str(error.value) and "secret-test-key" not in str(error.value)


def test_replay_without_a_recording(monkeypatch, tmp_path):
    monkeypatch.setattr(app.llm.make_ask, "__defaults__", ("live", "en", tmp_path / "none.json"))
    with pytest.raises(SystemExit, match="does not exist yet"):
        app.main.main(["--replay"])
