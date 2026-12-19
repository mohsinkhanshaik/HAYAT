"""Going back to an earlier topic takes its meaning as well as its words (app/topic_meaning.py, 2026-12-16).

The embedding model is a stand-in here: each text gets a fixed direction, so the tests say exactly how close two
messages are in meaning. tests/test_live_topic_meaning.py runs the labelled conversations on the real model.
"""
from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from app.topic_meaning import CALIBRATIONS, COOLDOWN_SECONDS, NeedsMeaning, TopicMeaning, calibration_for
from app.topics import ConversationTopics

PALINDROME = ("Write a Python function longest_palindrome(s) that returns the longest palindromic substring, add "
              "tests and run them")
CALCULATOR = "open the calculator and work out 1234 times 5678"
REVERSE = "Write a Python function that reverses the words in a sentence, add 3 tests, run them and tell me the result."
START = datetime(2026, 12, 16, 9, 0, tzinfo=UTC)


class StandIn:
    """An embedding provider whose vectors come from a table: unknown texts point somewhere unrelated."""

    name, version, available = "stand-in", "1", True

    def __init__(self, table: dict[str, list[float]], model: str = "nomic-embed-text:latest") -> None:
        self.table, self.model, self.calls = table, model, []

    def embed(self, texts):
        self.calls.append(list(texts))
        prefix = CALIBRATIONS["nomic-embed-text"].prefix
        return [list(self.table.get(text.removeprefix(prefix), [0.0, 0.0, 0.0, 0.0, 1.0])) for text in texts]


def at(minutes: int) -> datetime:
    return START + timedelta(minutes=minutes)


def store_with(tmp_path, table: dict[str, list[float]] | None) -> tuple[ConversationTopics, StandIn | None]:
    store = ConversationTopics(tmp_path / "topics.db")
    provider = StandIn(table) if table is not None else None
    store.meaning = TopicMeaning.for_provider(provider) if provider is not None else None
    return store, provider


def unit(*values: float) -> list[float]:
    vector = np.asarray(values, dtype=float)
    return list(vector / np.linalg.norm(vector))


def test_words_alone_still_decide_without_the_embedding_model(tmp_path):
    store, _ = store_with(tmp_path, None)
    store.decide("s", PALINDROME, now=at(0))
    store.decide("s", CALCULATOR, now=at(3))
    decision = store.decide("s", REVERSE, now=at(7))
    assert decision.relation == "return"  # the record's misfiling, kept where no model can say otherwise


def test_a_new_request_that_only_shares_the_words_is_not_sent_back(tmp_path):
    # Live, 2026-12-16: "Write a Python function that reverses the words ..." went back to the palindrome task; it
    # shares write, Python, function, tests and run with it, and nothing it is about.
    store, _ = store_with(tmp_path, {PALINDROME: unit(1, 0, 0, 0), CALCULATOR: unit(0, 0, 1, 0),
                                     REVERSE: unit(0.6, 0.8, 0, 0)})
    store.decide("s", PALINDROME, now=at(0))
    store.decide("s", CALCULATOR, now=at(3))
    decision = store.decide("s", REVERSE, now=at(7))
    assert decision.relation == "new_topic"
    assert decision.title.startswith("Write a Python function that reverses")
    assert any("not its meaning (closeness 0.60)" in reason for reason in decision.reasons)
    assert not decision.restored


def test_the_same_question_again_still_goes_back(tmp_path):
    question = "what's a good way to learn Rust in a month?"
    store, _ = store_with(tmp_path, {question: unit(1, 0, 0, 0), "what's the difference between a crocodile and an "
                                     "alligator?": unit(0, 1, 0, 0)})
    first = store.decide("s", question, now=at(0))
    store.decide("s", "what's the difference between a crocodile and an alligator?", now=at(5))
    decision = store.decide("s", question, now=at(8))
    assert decision.relation == "return" and decision.topic_id == first.topic_id


def test_a_return_must_be_nearer_than_the_topic_he_is_in(tmp_path):
    # Close to the earlier topic (0.9), but closer still to the current one: not a return.
    store, _ = store_with(tmp_path, {PALINDROME: unit(1, 0, 0, 0), CALCULATOR: unit(0.95, 0.31, 0, 0),
                                     REVERSE: unit(0.9, 0.436, 0, 0)})
    store.decide("s", PALINDROME, now=at(0))
    store.decide("s", CALCULATOR, now=at(3))
    assert store.decide("s", REVERSE, now=at(7)).relation != "return"


def test_going_back_finds_the_topic_meant_when_its_words_name_none(tmp_path):
    starter, canada = "How do I make a sourdough starter from scratch?", "what's the capital of Canada?"
    back = "let's go back to the bread thing - how often do I feed it?"
    store, _ = store_with(tmp_path, {starter: unit(1, 0, 0, 0), canada: unit(0, 1, 0, 0), back: unit(0.7, 0.5, 0.51, 0)})
    first = store.decide("s", starter, now=at(0))
    store.decide("s", canada, now=at(2))
    decision = store.decide("s", back, now=at(5))
    assert decision.relation == "return" and decision.topic_id == first.topic_id
    assert any("the earlier topic it means" in reason for reason in decision.reasons)
    assert decision.restored, "the earlier exchange is restored, as for any return"


def test_a_vague_going_back_stays_in_the_current_topic(tmp_path):
    coffee, berlin = "How do I make cold brew coffee?", "what year did the Berlin Wall fall?"
    vague = "as we discussed earlier, why did it happen?"
    store, _ = store_with(tmp_path, {coffee: unit(1, 0, 0, 0), berlin: unit(0, 1, 0, 0), vague: unit(0.53, 0.65, 0.54, 0)})
    store.decide("s", coffee, now=at(0))
    current = store.decide("s", berlin, now=at(2))
    decision = store.decide("s", vague, now=at(3))
    assert decision.relation == "reference" and decision.topic_id == current.topic_id


def _stored_vectors(tmp_path, store):
    import sqlite3

    from app.topics import _hash

    pairs = [(_hash(text), text) for text in (PALINDROME, CALCULATOR, REVERSE)]
    with sqlite3.connect(tmp_path / "topics.db") as db:
        return store.meaning.vectors(db, pairs)


def test_vectors_are_kept_and_only_new_messages_are_embedded(tmp_path):
    store, provider = store_with(tmp_path, {PALINDROME: unit(1, 0, 0, 0), CALCULATOR: unit(0, 0, 1, 0),
                                            REVERSE: unit(0.6, 0.8, 0, 0)})
    store.decide("s", PALINDROME, now=at(0))
    store.decide("s", CALCULATOR, now=at(3))
    assert provider.calls == []  # nothing would go back: the model is not asked
    store.decide("s", REVERSE, now=at(7))
    embedded = [text for call in provider.calls for text in call]
    assert len(embedded) == len(set(embedded)) == 3  # the message, the topic it might go back to, the current one
    assert len(provider.calls) == 1, "one call for all of them"
    provider.calls.clear()
    assert len(_stored_vectors(tmp_path, store)) == 3
    assert provider.calls == [], "kept in the topic record, not embedded again"


def test_vectors_of_another_model_are_not_compared(tmp_path):
    store, provider = store_with(tmp_path, {PALINDROME: unit(1, 0, 0, 0), CALCULATOR: unit(0, 0, 1, 0),
                                            REVERSE: unit(0.6, 0.8, 0, 0)})
    store.decide("s", PALINDROME, now=at(0))
    store.decide("s", CALCULATOR, now=at(3))
    store.decide("s", REVERSE, now=at(7))
    provider.version = "2"  # the model was updated: its old vectors no longer apply
    with pytest.raises(NeedsMeaning) as needed:
        _stored_vectors(tmp_path, store)
    assert len(needed.value.pairs) == 3, "every vector of the old version is asked for again"


def test_the_model_is_asked_outside_the_topic_lock(tmp_path):
    # The window's topic chip and the Mind view read the topics under the same lock, on the window's thread: a
    # model that has to be loaded first (about 3 s) must never hold them up.
    store, provider = store_with(tmp_path, {PALINDROME: unit(1, 0, 0, 0), CALCULATOR: unit(0, 0, 1, 0),
                                            REVERSE: unit(0.6, 0.8, 0, 0)})
    free: list[bool] = []
    asked = provider.embed

    def embed(texts):
        seen = {}

        def window() -> None:
            seen["free"] = store._lock.acquire(timeout=2)
            if seen["free"]:
                store._lock.release()

        reader = threading.Thread(target=window)
        reader.start()
        reader.join()
        free.append(seen["free"])
        return asked(texts)

    provider.embed = embed
    store.decide("s", PALINDROME, now=at(0))
    store.decide("s", CALCULATOR, now=at(3))
    decision = store.decide("s", REVERSE, now=at(7))
    assert free == [True]
    assert decision.relation == "new_topic", "decided again with the vectors, not by words alone"


def test_a_failing_model_leaves_words_to_decide_and_is_left_alone_for_a_while(tmp_path, monkeypatch):
    store, provider = store_with(tmp_path, {})
    attempts = []

    def broken(texts):
        attempts.append(texts)
        raise OSError("the embedding service stopped")

    provider.embed = broken
    store.meaning._takes_timeout = False
    store.decide("s", PALINDROME, now=at(0))
    store.decide("s", CALCULATOR, now=at(3))
    assert store.decide("s", REVERSE, now=at(7)).relation == "return"  # words, as before
    assert len(attempts) == 1
    store.decide("t", PALINDROME, now=at(20))
    store.decide("t", CALCULATOR, now=at(23))
    store.decide("t", REVERSE + " Please.", now=at(27))
    assert len(attempts) == 1, "within the cooldown the model is not asked again"
    clock = __import__("time").monotonic() + COOLDOWN_SECONDS + 1
    monkeypatch.setattr("app.topic_meaning.time.monotonic", lambda: clock)
    assert store.meaning.usable()


def test_the_timeout_is_passed_when_the_provider_takes_one(tmp_path):
    seen = {}

    class WithTimeout(StandIn):
        def embed(self, texts, timeout=None):
            seen["timeout"] = timeout
            return super().embed(texts)

    meaning = TopicMeaning.for_provider(WithTimeout({}))
    assert meaning is not None and meaning.embed(["hello"]) is not None
    assert seen["timeout"] == pytest.approx(6.0)


def test_only_a_measured_and_available_model_is_used():
    assert calibration_for(StandIn({}, model="nomic-embed-text:latest")) is not None
    assert TopicMeaning.for_provider(StandIn({}, model="all-minilm:latest")) is None  # thresholds never measured
    unavailable = StandIn({})
    unavailable.available = False
    assert TopicMeaning.for_provider(unavailable) is None
    assert TopicMeaning.for_provider(None) is None


def test_invalid_vectors_count_as_a_failure_not_as_a_meaning(tmp_path):
    meaning = TopicMeaning.for_provider(StandIn({"a": [0.0, 0.0, 0.0, 0.0, 0.0]}))
    assert meaning.embed(["a"]) is None
    assert not meaning.usable()
