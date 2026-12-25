"""A stop ends the model call in progress at once, and is reported as a stop, never as a failure.

Red-team audit 2026-11-22, A37: "Write a 3,000 word essay" was stopped 4 s in and took 23.4 s to stop, because the
plan was being written by a blocking HTTP call nothing could interrupt; the reply then read "Task failed during
planning: GenerationCancelled ... Want me to diagnose the verified failure?". These use a real local socket server
that never answers, so they observe both the caller returning and the server seeing its client leave (which is what
makes Ollama stop generating).
"""
from __future__ import annotations

import json
import re
import socket
import threading
import time
from types import SimpleNamespace

import httpx
import pytest

from app.agent.core import Agent, TaskOutcome
from app.agent.executor import Executor
from app.agent.planner import PlanStep
from app.agent.verifier import Verifier
from app.memory.database import MemoryDatabase
from app.model_outage import outage, outage_reply
from app.models.base import ModelError
from app.models.intelligent_router import BoundedFallbackProvider
from app.models.local import OllamaProvider
from app.models.streaming import (GenerationCancelled, answer_stream, cancel_events, cancel_scope, check_cancelled,
                                  post_cancellable, stream_local)
from app.safety.permissions import PermissionManager
from app.tools.registry import ToolRegistry
from app.turns import TurnRecord, TurnStatus


class SilentServer:
    """Accepts one HTTP request and never finishes answering: optionally one streamed line, then nothing."""

    def __init__(self, first_line: bytes | None = None, patience: float = 20.0) -> None:
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.url = f"http://127.0.0.1:{self.sock.getsockname()[1]}"
        self.first_line = first_line
        self.patience = patience
        self.received = threading.Event()
        self.client_left = threading.Event()
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        conn, _ = self.sock.accept()
        try:
            conn.settimeout(self.patience)
            data = b""
            while b"\r\n\r\n" not in data:
                data += conn.recv(65536)
            head, _, body = data.partition(b"\r\n\r\n")
            length = re.search(rb"(?i)content-length:\s*(\d+)", head)
            while length and len(body) < int(length[1]):
                body += conn.recv(65536)
            self.received.set()
            if self.first_line is not None:
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/x-ndjson\r\n"
                             b"Transfer-Encoding: chunked\r\n\r\n")
                conn.sendall(f"{len(self.first_line):x}\r\n".encode() + self.first_line + b"\r\n")
            try:
                while conn.recv(1024):
                    pass
            except TimeoutError:
                return              # the client never left
            except OSError:
                pass                # reset by the client: it left
            self.client_left.set()
        finally:
            conn.close()
            self.sock.close()


def stop_after(seconds: float) -> threading.Event:
    event = threading.Event()
    timer = threading.Timer(seconds, event.set)
    timer.daemon = True
    timer.start()
    return event


# --------------------------------------------------------------------------------------- the model call itself


def test_a_cancelled_call_returns_at_once_and_the_server_sees_its_client_leave():
    server = SilentServer()
    event = stop_after(.3)
    started = time.monotonic()
    with cancel_scope(event), pytest.raises(GenerationCancelled):
        post_cancellable(server.url + "/api/chat", payload={"model": "m"}, timeout=30)
    assert time.monotonic() - started < 2.5
    assert server.received.is_set()
    assert server.client_left.wait(5), "the server saw the client leave, which is what stops Ollama generating"


def test_a_plan_being_written_stops_when_the_owner_presses_stop():
    """OllamaProvider.generate (used for plans) under the answer stream's own event, as the window runs it."""
    server = SilentServer()
    provider = OllamaProvider(server.url, model="hayat:latest", timeout=30)
    event = stop_after(.3)
    started = time.monotonic()
    with answer_stream(lambda *_: None, event), pytest.raises(GenerationCancelled):
        provider.generate([{"role": "user", "content": "plan it"}], response_schema={"type": "object"})
    assert time.monotonic() - started < 2.5
    assert server.client_left.wait(5)


def test_a_stream_stops_on_the_turns_own_event_too():
    """stream_local watched only the stream's event; a turn taken back must stop its stream as well."""
    line = json.dumps({"message": {"content": "Bridges began as"}, "done": False}).encode() + b"\n"
    server = SilentServer(first_line=line)
    provider = OllamaProvider(server.url, model="hayat:latest", timeout=30)
    turn = TurnRecord()
    chunks: list[str] = []
    threading.Timer(.3, lambda: turn.transition(TurnStatus.SUPERSEDED)).start()
    started = time.monotonic()
    with cancel_scope(turn.cancel_event), pytest.raises(GenerationCancelled):
        stream_local(provider, {"model": "hayat:latest", "messages": []}, on_chunk=chunks.append)
    assert time.monotonic() - started < 2.5
    assert chunks == ["Bridges began as"]
    assert server.client_left.wait(5)


def test_without_a_cancel_in_scope_the_call_is_exactly_what_it_was(monkeypatch):
    seen = []

    def post(url, **kwargs):
        seen.append((url, kwargs))
        return httpx.Response(200, json={"ok": True}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    assert cancel_events() == ()
    response = post_cancellable("http://127.0.0.1:9/api/chat", payload={"a": 1}, timeout=7)
    assert response.json() == {"ok": True}
    trust = seen[0][1].pop("verify")                                      # reads no certificates (tests/test_http_trust.py)
    assert trust.get_ca_certs() == []
    assert seen == [("http://127.0.0.1:9/api/chat", {"json": {"a": 1}, "timeout": 7, "trust_env": False})]


def test_a_test_double_for_httpx_post_is_still_called_inside_a_scope(monkeypatch):
    calls = []
    monkeypatch.setattr(httpx, "post", lambda url, **kwargs: calls.append(url) or SimpleNamespace(ok=True))
    event = threading.Event()
    with cancel_scope(event):
        assert post_cancellable("http://127.0.0.1:9/x", payload={}, timeout=1).ok
        event.set()
        with pytest.raises(GenerationCancelled):
            post_cancellable("http://127.0.0.1:9/y", payload={}, timeout=1)
    assert calls == ["http://127.0.0.1:9/x"], "a call already cancelled is never sent"


def test_cancel_scopes_nest_and_end_with_their_block():
    outer, inner = threading.Event(), threading.Event()
    with cancel_scope(outer):
        with cancel_scope(inner):
            assert cancel_events() == (outer, inner)
            inner.set()
            with pytest.raises(GenerationCancelled):
                check_cancelled()
        check_cancelled()  # the inner block is over: its event no longer applies
    assert cancel_events() == ()


def test_a_turn_taken_back_or_cancelled_sets_its_cancel_event_and_a_finished_one_does_not():
    for status, expected in ((TurnStatus.SUPERSEDED, True), (TurnStatus.CANCELLED, True),
                             (TurnStatus.FAILED, False)):
        turn = TurnRecord()
        turn.transition(status)
        assert turn.cancel_event.is_set() is expected, status
    done = TurnRecord()
    for step in (TurnStatus.NORMALIZED, TurnStatus.ROUTED, TurnStatus.COMPLETED):
        done.transition(step)
    assert not done.cancel_event.is_set()


# -------------------------------------------------------------------------------------------------- the agent


def _agent(tmp_path, planner, registry=None):
    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    registry = registry or ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    return Agent(planner, Executor(registry), Verifier(), memory), memory


class WritingPlanner:
    """A plan being written: a model call that keeps going until it is stopped."""

    def __init__(self) -> None:
        self.started = threading.Event()

    def create_plan(self, goal, context):
        self.started.set()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            check_cancelled()
            time.sleep(.01)
        return []


def test_stopping_while_the_plan_is_written_is_a_stop_not_a_failure(tmp_path):
    planner = WritingPlanner()
    agent, memory = _agent(tmp_path, planner)
    box = {}
    thread = threading.Thread(target=lambda: box.setdefault("outcome", agent.run("Write a 3,000 word essay")))
    thread.start()
    assert planner.started.wait(5)
    stopped_at = time.monotonic()
    assert agent.cancel_current() is True
    thread.join(5)
    assert time.monotonic() - stopped_at < 2, "cancel_current() now reaches the model call writing the plan"
    outcome = box["outcome"]
    assert outcome.cancelled is True and outcome.complete is False
    assert outcome.summary == "Task cancelled by the user."
    assert memory.recent_tasks()[0]["status"] == "cancelled"
    with memory.connect() as db:
        stored = [row[0] for row in db.execute("SELECT content FROM memories")]
    assert not any("failed during planning" in text for text in stored), stored


def test_a_failure_while_planning_is_still_a_failure(tmp_path):
    class Failing:
        def create_plan(self, goal, context):
            raise TimeoutError("model timed out")

    agent, memory = _agent(tmp_path, Failing())
    outcome = agent.run("a goal")
    assert outcome.cancelled is False and "model timed out" in outcome.summary
    assert memory.recent_tasks()[0]["status"] == "failed"


def test_the_turns_own_stop_halts_the_task_between_steps(tmp_path):
    turn_stop = threading.Event()
    ran: list[str] = []
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))

    def mark(label: str) -> dict:
        ran.append(label)
        turn_stop.set()  # the owner takes the turn back while the first step runs
        return {"marked": label}

    registry.register("mark_step", "Record a label.", {"type": "object", "properties": {"label": {"type": "string"}},
                                                       "required": ["label"], "additionalProperties": False},
                      "low", "system_read", mark)

    class TwoSteps:
        def create_plan(self, goal, context):
            return [PlanStep("first", "mark_step", {"label": "one"}), PlanStep("second", "mark_step", {"label": "two"})]

    agent, _memory = _agent(tmp_path, TwoSteps(), registry)
    agent.parallel_steps = False
    with cancel_scope(turn_stop):
        outcome = agent.run("mark two steps")
    assert ran == ["one"], "the second step never ran once the turn was stopped"
    assert outcome.cancelled is True and outcome.summary == "Task cancelled by the user."


def test_a_stopped_task_is_answered_as_stopped_with_nothing_to_diagnose(tmp_path):
    from tests.test_assistant_service import runtime as assistant_runtime

    rt = assistant_runtime(tmp_path)
    intent = rt.intent_router.route("write the report to notes.txt", rt.session)
    nothing = TaskOutcome("task-1", "goal", False, "Task cancelled by the user.", [], [], cancelled=True)
    assert rt.assistant._outcome_response(intent, nothing) == "Stopped, as you asked. Nothing was done."
    halfway = TaskOutcome("task-2", "goal", False, "Task cancelled by the user.", [], [
        {"tool": "file_exists", "arguments": {"path": "notes.txt"}, "result": {"success": True, "output": "exists"},
         "verification": {"passed": True}}], cancelled=True)
    said = rt.assistant._outcome_response(intent, halfway)
    assert said.startswith("Stopped, as you asked. Before it stopped") and "diagnose" not in said
    unrendered = TaskOutcome("task-3", "goal", False, "Task cancelled by the user.", [], [
        {"tool": "mark_step", "result": {"success": True, "output": None}, "verification": {"passed": True}}],
        cancelled=True)
    assert rt.assistant._outcome_response(intent, unrendered) == ("Stopped, as you asked. Before it stopped, these "
                                                                  "steps had run: mark_step.")


# ------------------------------------------------------------------------------------------- the model is down


def _refused(endpoint="http://127.0.0.1:11435/api/chat"):
    return ModelError("Ollama request failed: [WinError 10061] No connection could be made because the target "
                      "machine actively refused it", provider="ollama", endpoint=endpoint)


def test_the_fallback_chain_keeps_the_last_providers_error_as_its_cause():
    class Down:
        model = "hayat:latest"

        def generate(self, *args, **kwargs):
            raise _refused()

    with pytest.raises(ModelError, match="All bounded model fallbacks failed") as caught:
        BoundedFallbackProvider([Down()]).generate([{"role": "user", "content": "hi"}])
    assert caught.value.__cause__.endpoint == "http://127.0.0.1:11435/api/chat"


@pytest.mark.parametrize("error, kind", [
    (_refused(), "not_running"),
    (ModelError("Ollama request failed: timed out", endpoint="http://127.0.0.1:11435/api/chat"), "not_responding"),
    (ModelError("Ollama answered 404 for a generation request: model 'hayat:latest' not found"), "not_installed"),
    (ModelError("Ollama is reachable but has no installed models."), "not_installed"),
    (ModelError("All bounded model fallbacks failed: hayat:latest: temporarily unavailable or insufficient "
                "resources"), "no_room"),
    (ModelError("Ollama answered 500 for a generation request: llama runner process has terminated"),
     "server_error"),
])
def test_each_kind_of_model_outage_is_recognised(error, kind):
    assert outage(error)["kind"] == kind
    assert outage_reply(error).startswith("I can't answer right now: ")


def test_what_is_not_a_model_outage_is_left_to_raise():
    assert outage(ModelError("Model returned neither public text nor a tool call")) is None
    assert outage(GenerationCancelled("Response cancelled")) is None
    assert outage(ConnectionRefusedError("refused by a web site")) is None, "not the model: a tool's own failure"
    assert outage(ValueError("10061")) is None


def test_the_outage_reply_names_where_and_whether_restarting_failed():
    plain = outage_reply(ModelError("All bounded model fallbacks failed: hayat:latest: ..."))
    assert plain is None, "no evidence of what failed: not guessed at"
    chained = ModelError("All bounded model fallbacks failed: hayat:latest: ModelError: refused")
    chained.__cause__ = _refused()
    said = outage_reply(chained)
    assert "isn't running" in said and "at 127.0.0.1:11435" in said and "restarting" not in said
    recovery = ModelError("Ollama request failed: HAYAT's local model service is not running and could not be "
                          "brought back: port 11435 refused", endpoint="http://127.0.0.1:11435/api/chat")
    assert "restarting it didn't work" in outage_reply(recovery)
