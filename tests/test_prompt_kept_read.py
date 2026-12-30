"""The conversation part of the prompt reads the same from turn to turn, so the model server reads only what is new.

At the owner's Deep setting every turn read 2,500 to 7,000 tokens again, 5 to 15 seconds before the first word
(measured 2026-12-21): notes about the current message stood before the conversation, a window of the last N messages
lost its first one every time, and a change of subject took the other subjects' messages out.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from app.agent.conversation import ConversationService
from app.context_budget import RECAP_MARK, ContextBudget, HistoryWindow, recap_of
from app.memory.database import MemoryDatabase
from app.memory.recalled import GAP, ROOM, recalled_part
from app.models import prompt_cache
from app.models.base import ModelProvider, ModelResponse
from app.models.prompt_cache import STANDING_MARK, STATE_MARK, TURN_MARK, PromptPrimer
from app.topics import ConversationTopics


def _rows(count: int, words: int = 6, first: int = 1) -> list[dict]:
    return [{"id": first + index, "role": "user" if index % 2 == 0 else "assistant",
             "content": f"message {first + index} " + "word " * words} for index in range(count)]


# ------------------------------------------------------------------------------------------- which messages are shown
def test_the_window_keeps_its_first_message_until_it_is_full_and_then_moves_once():
    window, firsts = HistoryWindow(), []
    rows = _rows(HistoryWindow.LEAST + 1)
    for turn in range(12):
        shown = window.show("s", rows[-2 * HistoryWindow.MOST:], room=6000)
        firsts.append(shown[0]["id"])
        rows += _rows(2, first=rows[-1]["id"] + 1)
    assert len(set(firsts)) <= 3                                     # a sliding window would have had twelve
    assert firsts == sorted(firsts) and shown[0]["role"] == "user"   # it never opens on a reply without its question


def test_a_conversation_too_long_for_its_room_is_folded_into_a_recap_that_stands_still():
    window, rows = HistoryWindow(), _rows(17, words=500)
    first = window.show("s", rows, room=6000)
    assert first[0]["content"].startswith(RECAP_MARK) and len(first) - 1 >= HistoryWindow.KEEP
    again = window.show("s", [*rows, *_rows(2, first=18)], room=6000)
    assert again[: len(first)] == first                              # what was read stays as it was


def test_a_second_recap_keeps_how_the_conversation_opened():
    first = recap_of(_rows(6))
    second = recap_of(_rows(6, first=7), before=first)
    assert "message 1 " in second["content"] and "message 12" in second["content"]


def test_the_room_is_the_turns_own_or_a_quarter_of_a_large_window():
    assert HistoryWindow.room(4000, 32768) == HistoryWindow.ROOM
    assert HistoryWindow.room(4000, 8192) == 2400 and HistoryWindow.room(4000, None) == 2400


# ----------------------------------------------------------------------------------------------- what is recalled
def test_a_short_record_is_shown_whole_and_a_long_one_where_it_answers():
    assert recalled_part("Vikram drinks oat milk.", "what does Vikram drink?") == "Vikram drinks oat milk."
    filler = " ".join(f"Entry {n}: the meeting about the roof went on for an hour and nothing was decided." for n in range(60))
    record = f"Notes from the house project. {filler} The plumber's name is Oskar and he charges 80 dollars an hour. {filler}"
    shown = recalled_part(record, "what is the plumber's name?")
    assert "Oskar" in shown and shown.startswith("Notes from the house project") and GAP in shown
    assert len(shown) <= ROOM + 40 and "Oskar" not in record[:1000]


def test_a_record_with_none_of_the_words_shows_its_opening():
    record = "The roof was discussed. " * 100
    shown = recalled_part(record, "zebra?")
    assert shown.startswith("The roof was discussed.") and shown.endswith(GAP) and len(shown) <= ROOM + 5


# ------------------------------------------------------------------------------------- the server reads ahead
START = [{"role": "system", "content": "You are HAYAT."}, {"role": "system", "content": STANDING_MARK + " be kind."}]


def _prompt(*talk: tuple[str, str]) -> dict:
    return {"model": "brain", "messages": [
        *START, {"role": "system", "content": STATE_MARK + ":\n{}"}, *({"role": role, "content": text} for role, text in talk),
        {"role": "system", "content": TURN_MARK + " the time"}], "options": {"num_ctx": 32768}, "think": False}


def _server(monkeypatch):
    """A server that shows its prompt text and keeps what it was asked to read."""
    monkeypatch.setattr(prompt_cache, "IDLE_SECONDS", 0.01)
    monkeypatch.setenv("HAYAT_PROMPT_PRIMING", "1")
    sent: list[tuple[str, dict]] = []

    def rendered(base_url, payload):
        return "".join(f"<{item['role']}>{item['content']}" for item in payload["messages"]) + "<assistant>"

    primer = PromptPrimer(poster=lambda url, body: sent.append((url, body)) or SimpleNamespace(status_code=200),
                          renderer=rendered)
    return primer, sent


def _wait(condition, seconds: float = 5.0) -> bool:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if condition():
            return True
        time.sleep(0.01)
    return False


def test_after_a_reply_the_server_reads_the_conversation_that_the_next_prompt_begins_with(monkeypatch):
    primer, sent = _server(monkeypatch)
    turn = _prompt(("user", "hi"))
    primer.before("http://local", turn)
    primer.after("http://local", turn)
    known = [*turn["messages"][:3], {"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}]
    assert primer.follow(lambda: known) is True
    assert _wait(lambda: primer.follows == 1)
    url, body = sent[-1]
    assert url.endswith("/api/generate") and body["raw"] is True and body["options"]["num_predict"] == 1
    # The exact text any next message's prompt starts with, and nothing of the next message itself.
    following = "".join(f"<{item['role']}>{item['content']}" for item in known)
    assert body["prompt"].startswith(following) and TURN_MARK not in body["prompt"]
    assert primer.status()["http://local brain"] == {"primed": True, "known_start": True, "conversation_read": True}


def test_another_kind_of_prompt_makes_it_read_again_and_a_reply_from_elsewhere_reads_nothing(monkeypatch):
    primer, _sent = _server(monkeypatch)
    assert primer.follow(lambda: START) is False                     # no local server answered this conversation
    turn = _prompt(("user", "hi"))
    primer.before("http://local", turn)
    primer.after("http://local", turn)
    primer.follow(lambda: START)
    assert _wait(lambda: primer.follows == 1)
    primer.before("http://local", {"model": "brain", "messages": [{"role": "user", "content": "review this"}]})
    assert primer.status()["http://local brain"]["conversation_read"] is False


def test_nothing_is_read_while_a_request_runs(monkeypatch):
    primer, sent = _server(monkeypatch)
    turn = _prompt(("user", "hi"))
    primer.before("http://local", turn)                              # the reply is still being written
    primer.follow(lambda: START)
    time.sleep(0.1)
    assert not sent
    primer.after("http://local", turn)
    assert _wait(lambda: primer.follows == 1)


# --------------------------------------------------------------------------------------- the prompt HAYAT sends
class _Model(ModelProvider):
    """Stands in for the brain and keeps every prompt it is sent."""

    name = "stand-in"

    def __init__(self):
        self.prompts: list[list[tuple[str, str]]] = []

    def list_models(self):
        return [self.name]

    def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None):
        self.prompts.append([(item.role, str(item.content)) for item in messages])
        return ModelResponse("They calm themselves that way, and it can also mean they are content with you.", self.name, self.name)


@pytest.fixture
def talk(tmp_path):
    memory = MemoryDatabase(tmp_path / "m.db")
    memory.initialize()
    topics, model = ConversationTopics(tmp_path / "t.db"), _Model()
    chat = ConversationService(model, memory, "s")
    chat.topic_scope, chat.budget = topics.scope_history, ContextBudget()

    def say(text: str) -> list[tuple[str, str]]:
        model.prompts.clear()
        chat.topic_decision = topics.decide("s", text)
        chat.reply(text)
        return model.prompts[0]

    return SimpleNamespace(chat=chat, say=say)


def _whole(prompt: list[tuple[str, str]]) -> str:
    return "\n".join(f"<{role}>{content}" for role, content in prompt)


def _notes(prompt: list[tuple[str, str]]) -> int:
    """Where this message's own notes begin."""
    return next(index for index, (role, content) in enumerate(prompt) if role == "system" and content.startswith(TURN_MARK))


def test_a_message_adds_to_the_prompt_instead_of_changing_its_beginning(talk):
    prompts = [talk.say(message) for message in (
        "why do cats purr when you stroke them?", "do big cats like lions purr as well?",
        "explain how vaccines work in simple words", "how do planes stay up in the air?")]
    for before, after in zip(prompts, prompts[1:]):
        assert _whole(after).startswith(_whole(before[:_notes(before)]))   # all but that message's own notes is kept
        assert after[-1][0] == "user" and _notes(after) > _notes(before)


def test_what_is_read_ahead_is_what_the_next_prompt_begins_with(talk):
    talk.say("why do cats purr when you stroke them?")
    ahead = "\n".join(f"<{item['role']}>{item['content']}" for item in talk.chat.next_prompt_start())
    assert "stroke them" in ahead and "They calm themselves" in ahead
    assert _whole(talk.say("do big cats like lions purr as well?")).startswith(ahead)


def test_a_few_messages_about_another_subject_stay_and_are_said_to_be_about_it(talk):
    talk.say("why do cats purr when you stroke them?")
    talk.say("do big cats like lions purr as well?")
    for message in ("what should I look for when I buy a second-hand road bicycle?", "how do vaccines train the immune system?"):
        prompt = talk.say(message)
    decision = talk.chat.topic_decision
    assert "stroke them" in _whole(prompt)
    if decision.set_aside:                                            # something else's messages are there: it is said
        assert decision.still_shown and "is not about them unless it says so" in decision.note()


def test_a_new_subject_he_announces_is_answered_without_the_old_ones(talk):
    talk.say("why do cats purr when you stroke them?")
    prompt = talk.say("different question: how do planes stay up in the air?")
    assert [content for role, content in prompt if role == "user"] == ["different question: how do planes stay up in the air?"]


def test_an_exchange_from_long_ago_comes_back_right_before_his_message(talk, monkeypatch):
    for name, value in {"LEAST": 2, "MOST": 3, "KEEP": 2, "SPARE": 0}.items():
        monkeypatch.setattr(HistoryWindow, name, value)              # a conversation that is soon longer than its window
    talk.say("which wood glue holds best on an oak table outside?")
    for message in ("how do vaccines train the immune system?", "why is the sky blue at noon and red in the evening?",
                    "how do planes stay up in the air?"):
        before = talk.say(message)
    assert "oak table" not in _whole(before)
    prompt = talk.say("back to the wood glue for the oak table: how long must it dry?")
    decision = talk.chat.topic_decision
    assert decision.relation == "return" and decision.restored
    whole = _whole(prompt)
    # What comes back is read after this message's notes, so what the server has read already stays as it was.
    assert whole.index("which wood glue holds best on an oak table outside?") > whole.index(TURN_MARK)
    assert prompt[-1] == ("user", "back to the wood glue for the oak table: how long must it dry?")


def test_the_first_request_has_the_start_read_by_itself_and_no_other_does(monkeypatch):
    """One message after the other left no quiet second: each read all of its prompt again, 20 seconds (measured 29 December 2026)."""
    primer, sent = _server(monkeypatch)
    monkeypatch.setattr(prompt_cache, "IDLE_SECONDS", 60)
    turn, other = _prompt(("user", "hi")), {"model": "brain", "messages": [{"role": "user", "content": "review this"}]}
    primer.before("http://local", turn)
    assert primer.ready("http://local", turn) is True
    url, body = sent[0]
    assert url.endswith("/api/generate") and body["raw"] is True and body["options"]["num_predict"] == 1
    assert body["prompt"].rstrip("<").endswith("be kind.") and "hi" not in body["prompt"].split(STANDING_MARK)[1]                       # the shared start and no word more
    primer.after("http://local", turn)
    for next_one in (turn, other, _prompt(("user", "and now?")), other, turn):                                              # another prompt between does not take it away
        primer.before("http://local", next_one)
        assert primer.ready("http://local", next_one) is False
        primer.after("http://local", next_one)
    assert len(sent) == 1
    primer.reloaded("http://local", "brain")                                                                                # after a rest it was unloaded
    primer.before("http://local", turn)
    assert primer.ready("http://local", turn) is True and len(sent) == 2


def test_reading_the_start_can_be_stopped_and_a_failure_stops_nothing(monkeypatch):
    import threading

    from app.models.streaming import GenerationCancelled

    primer, _sent = _server(monkeypatch)
    turn, stop, let_go = _prompt(("user", "hi")), threading.Event(), threading.Event()
    primer._poster = lambda url, body: let_go.wait(5) and SimpleNamespace(status_code=200)
    primer.before("http://local", turn)
    threading.Timer(0.1, stop.set).start()
    began = time.monotonic()
    with pytest.raises(GenerationCancelled):
        primer.ready("http://local", turn, stop)
    assert time.monotonic() - began < 2
    let_go.set()
    broken, _ = _server(monkeypatch)
    broken._poster = lambda url, body: SimpleNamespace(status_code=500)
    broken.before("http://local", turn)
    assert broken.ready("http://local", turn) is False and broken.ready("http://local", turn) is False                       # tried once; the request itself reads everything
