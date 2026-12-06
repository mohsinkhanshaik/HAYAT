"""Requests sent together are each answered; a cancel or a correction replaces work in progress and stops it.

Red-team audit 2026-11-22: A36 sent four questions together and three came back empty; A42 lost the spoken half of
a spoken-and-typed pair; A38 raised ModelError out of handle() when the model service was down. These drive the
real AssistantService.handle with a conversation that takes time and stops when cancelled, as a model call does.
"""
from __future__ import annotations

import re
import threading
import time
from types import SimpleNamespace

import pytest

from app.assistant import AssistantService
from app.failures import FailureLog
from app.intent.router import IntentRouter
from app.memory.database import MemoryDatabase
from app.models.base import ModelError
from app.models.streaming import GenerationCancelled, check_cancelled
from app.modes import ModeManager
from app.session import SessionState
from app.turn_queue import CANCEL, CORRECTION, Place, Replacing, TurnQueue, replacing, stopped_sentence
from app.turns import TurnLog


class SlowConversation:
    """Answers "Answer about <subject>." after `delay` seconds, stopping like a model call when cancelled."""

    def __init__(self, delay: float = .15) -> None:
        self.delay = delay
        self.calls: list[str] = []
        self.cancelled: list[str] = []
        self.active = 0
        self.most_at_once = 0
        self.started = threading.Event()
        self._lock = threading.Lock()
        self.spoken_turn = False
        self.standing_instruction = ""
        self.incoming_language = ""

    def reply(self, text, *args, **kwargs):
        with self._lock:
            self.calls.append(text)
            self.active += 1
            self.most_at_once = max(self.most_at_once, self.active)
        self.started.set()
        try:
            deadline = time.monotonic() + self.delay
            while time.monotonic() < deadline:
                try:
                    check_cancelled()
                except GenerationCancelled:
                    self.cancelled.append(text)
                    raise
                time.sleep(.005)
            found = re.search(r"about (\w+)", text)
            return f"Answer about {found[1] if found else text}."
        finally:
            with self._lock:
                self.active -= 1


class Bus:
    runtime_id = "rt-test"

    def __init__(self) -> None:
        self.published: list[tuple[str, dict]] = []

    def publish(self, event_type, source, payload=None, **_kwargs):
        self.published.append((event_type, dict(payload or {})))


def runtime(tmp_path, conversation=None):
    memory = MemoryDatabase(tmp_path / "assistant.db")
    memory.initialize()
    result = SimpleNamespace(
        memory=memory, session=SessionState("overlap-session"), intent_router=IntentRouter(),
        conversation=conversation or SlowConversation(), voice=None,
        agent=SimpleNamespace(cancel_current=lambda: False),
        modes=ModeManager(tmp_path / "modes.json"),
        state=SimpleNamespace(set_activity=lambda value: None, answer=lambda value: "grounded state"),
        turns=TurnLog(), events=Bus(), failures=FailureLog(), model=SimpleNamespace(name="stub", model="stub"),
    )
    result.assistant = AssistantService(result)
    return result


def ask_in_thread(rt, text, source="text"):
    box: dict = {}

    def run():
        started = time.monotonic()
        try:
            box["reply"] = rt.assistant.handle(text, source=source)
        except Exception as exc:  # recorded for the assertion that none happened
            box["error"] = exc
        box["seconds"] = time.monotonic() - started

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, box


def wait_until(condition, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(.005)
    return False


# ------------------------------------------------------------------------------------------- what replaces what


@pytest.mark.parametrize("text, rest", [
    ("never mind", ""), ("Never mind.", ""), ("nvm", ""), ("cancel that", ""), ("cancel", ""), ("stop", ""),
    ("Stop that!", ""), ("forget it", ""), ("scratch that", ""), ("actually never mind", ""), ("no, cancel that", ""),
    ("hayat, stop", ""), ("don't bother", ""), ("ignore my last message", ""), ("never mind, thanks", ""),
    ("never mind, what time is it?", "what time is it?"), ("stop. Tell me a joke", "Tell me a joke"),
])
def test_a_cancel_takes_back_everything_in_progress(text, rest):
    assert replacing(text) == Replacing("cancel", rest)


@pytest.mark.parametrize("text", [
    "actually, make it 23 times 19", "no, I meant the planet", "sorry, I meant Tuesday", "I meant 19", "*19",
    "make it 3 people", "instead, search for dogs", "wait, I meant London", "No, that's wrong",
])
def test_a_correction_takes_back_the_latest_request(text):
    assert replacing(text).kind == "correction"


@pytest.mark.parametrize("text", [
    "cancel my subscription", "stop the music", "forget my password", "never mind the weather report",
    "What is 23 times 17?", "make it louder", "no thanks", "Tell me a fact about apples.", "* item",
])
def test_anything_else_is_a_request_of_its_own(text):
    assert replacing(text) is None, (text, CANCEL.match(text), CORRECTION.match(text))


def test_the_stop_reply_quotes_what_was_stopped():
    assert stopped_sentence([]) == "Stopped."
    assert stopped_sentence(["Tell me about apples"]) == "Stopped. I won't answer “Tell me about apples”."
    two = stopped_sentence(["first one", "second one"])
    assert two == "Stopped all 2: I won't answer “first one” or “second one”."
    long = stopped_sentence(["word " * 40])
    assert long.endswith("…”.") and len(long) < 130


# ------------------------------------------------------------------------------------------------ the queue alone


def test_places_go_in_arrival_order():
    queue = TurnQueue()
    first, second, third = queue.arrive(), queue.arrive(), queue.arrive()
    assert (queue.ahead(first), queue.ahead(second), queue.ahead(third)) == (0, 1, 2)
    went: list[str] = []
    threads = [threading.Thread(target=lambda p=p, name=name: (queue.wait(p), went.append(name), queue.release(p)))
               for p, name in ((third, "third"), (second, "second"))]
    for thread in threads:
        thread.start()
    time.sleep(.1)
    assert went == [], "nothing goes while the first request is being answered"
    queue.release(first)
    for thread in threads:
        thread.join(2)
    assert went == ["second", "third"]


def test_work_taken_back_holds_the_next_request_only_while_it_stops(monkeypatch):
    monkeypatch.setattr(TurnQueue, "STOP_GRACE", .2)
    queue = TurnQueue()
    first, second = queue.arrive(), queue.arrive()
    queue.attach(first, SimpleNamespace(turn_id="turn-a", is_terminal=False, raw_input="A"))
    queue.take_back(["turn-a"])
    started = time.monotonic()
    assert queue.wait(second) is True
    assert .15 <= time.monotonic() - started < 1.5


def test_a_place_taken_back_while_it_waits_never_goes():
    queue = TurnQueue()
    first, second = queue.arrive(), queue.arrive()
    queue.attach(second, SimpleNamespace(turn_id="turn-b", is_terminal=False, raw_input="B"))
    result: list[bool] = []
    thread = threading.Thread(target=lambda: result.append(queue.wait(second)))
    thread.start()
    time.sleep(.05)
    queue.take_back(["turn-b"])
    thread.join(2)
    assert result == [False]
    queue.release(first)


def test_a_request_behind_one_that_never_finishes_is_answered_anyway(monkeypatch):
    monkeypatch.setattr(TurnQueue, "MAX_WAIT", .2)
    queue = TurnQueue()
    queue.arrive()
    stuck_behind = queue.arrive()
    started = time.monotonic()
    assert queue.wait(stuck_behind) is True
    assert time.monotonic() - started < 2


def test_release_tolerates_no_place():
    TurnQueue().release(None)
    assert isinstance(Place(1), Place)


# ------------------------------------------------------------------------------------- through AssistantService


def test_requests_sent_together_are_each_answered_one_at_a_time_in_arrival_order(tmp_path):
    rt = runtime(tmp_path)
    subjects = ["apples", "bridges", "rivers", "clouds"]
    first, first_box = ask_in_thread(rt, f"Tell me a fact about {subjects[0]}.")
    assert rt.conversation.started.wait(5)
    others = []
    for count, subject in enumerate(subjects[1:], start=2):
        others.append(ask_in_thread(rt, f"Tell me a fact about {subject}."))
        assert wait_until(lambda count=count: rt.assistant._turn_queue.waiting() >= count)
    for thread, _ in [(first, first_box), *others]:
        thread.join(10)
    boxes = [first_box, *(box for _, box in others)]
    assert not [box.get("error") for box in boxes if box.get("error")]
    assert [box["reply"].display_response for box in boxes] == [f"Answer about {s}." for s in subjects]
    assert rt.conversation.most_at_once == 1
    assert [re.search(r"about (\w+)", call)[1] for call in rt.conversation.calls] == subjects
    queued = [payload for kind, payload in rt.events.published if kind == "TURN_QUEUED"]
    assert [payload["ahead"] for payload in queued] == [1, 2, 3]


def test_a_spoken_and_a_typed_question_together_both_get_answers(tmp_path):
    rt = runtime(tmp_path)
    spoken, spoken_box = ask_in_thread(rt, "Tell me a fact about owls.", source="voice")
    assert rt.conversation.started.wait(5)
    typed, typed_box = ask_in_thread(rt, "Tell me a fact about maps.", source="text")
    spoken.join(10)
    typed.join(10)
    assert spoken_box["reply"].display_response == "Answer about owls."
    assert typed_box["reply"].display_response == "Answer about maps."


def test_never_mind_stops_the_answer_in_progress_and_says_what_it_stopped(tmp_path):
    rt = runtime(tmp_path, SlowConversation(delay=20))
    asked, asked_box = ask_in_thread(rt, "Tell me a fact about apples.")
    assert rt.conversation.started.wait(5)
    stop, stop_box = ask_in_thread(rt, "never mind")
    asked.join(5)
    stop.join(5)
    assert not asked.is_alive() and asked_box["seconds"] < 5, "the stopped answer ended at once, not after 20 s"
    assert "error" not in asked_box, asked_box.get("error")
    assert asked_box["reply"].display_response == ""
    assert asked_box["reply"].response.metadata.get("suppressed") is True
    assert rt.conversation.cancelled == ["Tell me a fact about apples."]
    assert stop_box["reply"].display_response == "Stopped. I won't answer “Tell me a fact about apples.”."
    statuses = {turn["raw_input"]: turn["status"] for turn in rt.turns.recent()}
    assert statuses == {"Tell me a fact about apples.": "SUPERSEDED", "never mind": "COMPLETED"}


def test_a_cancel_followed_by_a_question_stops_the_old_one_and_answers_the_new(tmp_path):
    rt = runtime(tmp_path, SlowConversation(delay=20))
    asked, asked_box = ask_in_thread(rt, "Tell me a fact about apples.")
    assert rt.conversation.started.wait(5)
    rt.conversation.delay = .05
    after, after_box = ask_in_thread(rt, "never mind, tell me a fact about pears.")
    asked.join(5)
    after.join(5)
    assert asked_box["reply"].display_response == ""
    assert after_box["reply"].display_response == "Answer about pears."


def test_a_correction_replaces_the_request_in_progress(tmp_path):
    rt = runtime(tmp_path, SlowConversation(delay=20))
    asked, asked_box = ask_in_thread(rt, "Tell me a fact about apples.")
    assert rt.conversation.started.wait(5)
    rt.conversation.delay = .05
    corrected, corrected_box = ask_in_thread(rt, "actually, tell me a fact about pears.")
    asked.join(5)
    corrected.join(5)
    assert asked_box["reply"].display_response == "" and asked_box["seconds"] < 5
    assert corrected_box["reply"].display_response == "Answer about pears."


def test_a_request_taken_back_while_it_waits_never_runs(tmp_path):
    rt = runtime(tmp_path, SlowConversation(delay=20))
    running, running_box = ask_in_thread(rt, "Tell me a fact about apples.")
    assert rt.conversation.started.wait(5)
    waiting, waiting_box = ask_in_thread(rt, "Tell me a fact about pears.")
    assert wait_until(lambda: rt.assistant._turn_queue.waiting() >= 2)
    stop, stop_box = ask_in_thread(rt, "cancel that")
    for thread in (running, waiting, stop):
        thread.join(5)
    assert running_box["reply"].display_response == "" and waiting_box["reply"].display_response == ""
    assert rt.conversation.calls == ["Tell me a fact about apples."], "the waiting request never reached the model"
    assert stop_box["reply"].display_response == ("Stopped all 2: I won't answer “Tell me a fact about apples.” or "
                                                  "“Tell me a fact about pears.”.")


def test_a_new_question_no_longer_suppresses_the_one_before_it(tmp_path):
    """The old rule: every arrival superseded the turn in flight, so the first answer came back empty."""
    rt = runtime(tmp_path, SlowConversation(delay=.3))
    first, first_box = ask_in_thread(rt, "Tell me a fact about apples.")
    assert rt.conversation.started.wait(5)
    second, second_box = ask_in_thread(rt, "Tell me a fact about pears.")
    first.join(10)
    second.join(10)
    assert first_box["reply"].display_response == "Answer about apples."
    assert first_box["reply"].response.metadata.get("suppressed") is not True
    assert second_box["reply"].display_response == "Answer about pears."


def test_never_mind_with_nothing_in_progress_keeps_its_old_meaning(tmp_path):
    rt = runtime(tmp_path)
    reply = rt.assistant.handle("never mind")
    assert reply.display_response == "There is no active task to cancel."


def test_a_reply_given_before_routing_still_completes_its_turn(tmp_path):
    """A half-sent message is answered before routing; its turn used to stay RECEIVED for good."""
    rt = runtime(tmp_path)
    reply = rt.assistant.handle("find me the")
    assert reply.display_response
    assert rt.turns.current() is None
    assert rt.turns.recent()[-1]["status"] == "COMPLETED"


# --------------------------------------------------------------------------------------------- the model is down


class DownConversation(SlowConversation):
    def reply(self, text, *args, **kwargs):
        refused = ModelError("Ollama request failed: [WinError 10061] No connection could be made because the "
                             "target machine actively refused it", provider="ollama",
                             endpoint="http://127.0.0.1:11435/api/chat", dependency="Ollama")
        raise ModelError("All bounded model fallbacks failed: hayat:latest: ModelError: " + str(refused)) from refused


def test_a_model_that_cannot_be_reached_is_answered_in_words_on_every_client(tmp_path):
    rt = runtime(tmp_path, DownConversation())
    for source in ("text", "voice", "web"):
        reply = rt.assistant.handle("Tell me a fact about apples.", source=source)
        text = reply.display_response
        assert "my language model isn't running" in text and "127.0.0.1:11435" in text, text
        assert "Try again in a minute" in text
        assert reply.complete is False and reply.response.metadata["model_unavailable"] is True
    last = rt.turns.recent()[-1]
    assert last["status"] == "FAILED" and last["failure_id"]
    assert rt.failures.last.failure_id == last["failure_id"]


def test_other_failures_still_raise(tmp_path):
    class Broken(SlowConversation):
        def reply(self, text, *args, **kwargs):
            raise ValueError("a bug that must stay visible")

    rt = runtime(tmp_path, Broken())
    with pytest.raises(ValueError, match="must stay visible"):
        rt.assistant.handle("Tell me a fact about apples.")
    assert rt.turns.recent()[-1]["status"] == "FAILED"
