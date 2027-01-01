"""Tests of the model connection against a small local fake server."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.llm import ModelUnavailable, ReplayMissing, Settings, build_messages, make_ask

NOTE = "Pat. nimmt Bisoprolol 2.5mg {1-0-1}."


@pytest.fixture
def server(monkeypatch):
    """A fake OpenAI-compatible server. Set .status, .content and .finish; read .requests."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            fake.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            body = {
                "id": "1", "object": "chat.completion", "created": 1, "model": "fake",
                "choices": [{"index": 0, "finish_reason": fake.finish, "message": {"role": "assistant", "content": fake.content}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 7, "total_tokens": 27},
            }  # fmt: skip
            data = json.dumps(body if fake.status == 200 else {"error": {"message": "refused"}}).encode()
            self.send_response(fake.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    fake = HTTPServer(("127.0.0.1", 0), Handler)
    fake.requests, fake.status, fake.content, fake.finish = [], 200, '{"symptoms": []}', "stop"
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    monkeypatch.setenv("LLM_BASE_URL", f"http://127.0.0.1:{fake.server_port}/v1")
    monkeypatch.setenv("LLM_API_KEY", "secret-test-key")
    monkeypatch.setenv("LLM_MODEL", "fake")
    monkeypatch.setenv("LLM_EXTRA_BODY", '{"chat_template_kwargs": {"enable_thinking": false}}')
    yield fake
    fake.shutdown()
    fake.server_close()


def test_request_and_reply(server):
    reply = make_ask()(NOTE, None, [])
    request = server.requests[0]
    assert request["temperature"] == 0 and request["model"] == "fake"
    assert request["response_format"]["json_schema"]["schema"]["additionalProperties"] is False
    assert request["chat_template_kwargs"] == {"enable_thinking": False}
    assert NOTE in request["messages"][1]["content"]
    assert (reply.content, reply.input_tokens, reply.output_tokens) == (server.content, 20, 7)
    assert reply.latency_ms > 0


@pytest.mark.parametrize(("content", "finish"), [("no json", "stop"), ('{"symptoms": [', "length"), ("", "stop")])
def test_wrong_answers_keep_their_text_and_tokens(server, content, finish):
    server.content, server.finish = content, finish
    reply = make_ask()(NOTE, None, [])
    assert (reply.content, reply.input_tokens, reply.output_tokens) == (content, 20, 7)


@pytest.mark.parametrize("status", [401, 503])
def test_refused_request_is_a_clear_error_without_the_key(server, status):
    server.status = status
    with pytest.raises(ModelUnavailable) as error:
        make_ask()(NOTE, None, [])
    assert "127.0.0.1" in str(error.value) and "secret-test-key" not in str(error.value)


def test_unreachable_server_is_a_clear_error(server, monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:1/v1")
    with pytest.raises(ModelUnavailable):
        make_ask()(NOTE, None, [])


def test_retry_message_contains_answer_and_errors():
    messages = build_messages(NOTE, "old answer", ["dose is wrong"], "de")
    assert [role for role, _ in messages] == ["system", "user", "assistant", "user"]
    assert "German for everything" in messages[0][1]
    assert messages[2][1] == "old answer" and "- dose is wrong" in messages[3][1]


def test_replay_returns_the_recording_without_a_server(server, tmp_path, monkeypatch):
    file = tmp_path / "replay.json"
    recorded = make_ask("record", replay_file=file)(NOTE, None, [])
    monkeypatch.delenv("LLM_BASE_URL")
    replay = make_ask("replay", replay_file=file)
    assert replay(NOTE, None, []) == recorded and len(server.requests) == 1
    assert "secret-test-key" not in file.read_text("utf-8")
    with pytest.raises(ReplayMissing):
        replay(NOTE + " changed", None, [])


def test_key_is_hidden_when_settings_are_printed(server):
    assert "secret-test-key" not in repr(Settings())
