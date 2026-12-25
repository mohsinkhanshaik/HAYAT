"""Learning round the clock on the owner's word, a subject to learn about while they are away, and what HAYAT is curious about."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.intent.router import IntentRouter
from app.learning.always import CURIOUS, LearningSwitch, learning_order, start_if_chosen
from app.learning.continuous import ContinuousLearner
from app.session import SessionState


@pytest.mark.parametrize("said, do", [
    ("Keep learning 24/7", "always"), ("keep on learning all the time", "always"), ("I want you to learn all the time", "always"),
    ("learn 24/7 while I'm away", "always"), ("Never stop learning.", "always"), ("don't stop learning", "always"), ("turn on background learning", "always"),
    ("Turn your 24/7 learning on please", "always"), ("enable continuous learning", "always"), ("Hayat, always keep learning new things", "always"),
    ("can you learn round the clock?", "always"), ("start learning in the background", "start"), ("start learning", "start"), ("keep learning", "start"),
    ("learn on your own while I'm away", "start"), ("learn new things by yourself", "start"), ("start the background learner", "start"),
    ("stop learning", "stop"), ("turn off 24/7 learning", "stop"), ("Stop learning in the background", "stop"), ("disable self-learning", "stop"),
    ("don't learn on your own", "stop"), ("switch background learning off", "stop"),
])
def test_what_he_says_about_its_learning(said, do):
    assert learning_order(said) == {"do": do}
    intent = IntentRouter(None).route(said, SessionState())
    assert intent.control == "LEARNING_SWITCH" and intent.entities["do"] == do


@pytest.mark.parametrize("said, topic", [
    ("Learn about tidal energy while I sleep", "tidal energy"), ("read up on the history of the Hanseatic League tonight", "the history of the Hanseatic League"),
    ("Research solid-state batteries in the background", "solid-state batteries"), ("add quantum error correction to your learning list", "quantum error correction"),
    ("Please study how heat pumps work while I'm at work.", "how heat pumps work"),
])
def test_a_subject_to_learn_about(said, topic):
    assert learning_order(said) == {"do": "topic", "topic": topic}


@pytest.mark.parametrize("said", [
    "start learning Arabic", "I want to learn Spanish", "teach me about tidal energy", "learn about tidal energy", "how do I keep learning every day?",
    "my daughter keeps learning all the time", "stop the music", "what did you learn today?", "turn on the lights", "learn my voice", "keep going",
    "I am learning on my own", "is machine learning on the rise?", "Turn on machine learning in Excel", "stop learning Arabic", "research cheap flights to Rome",
])
def test_what_is_not_about_its_learning(said):
    assert learning_order(said) is None
    assert IntentRouter(None).route(said, SessionState()).control != "LEARNING_SWITCH"


@pytest.mark.parametrize("said, control", [
    ("what are you curious about?", "CURIOSITY"), ("What do you want to learn next?", "CURIOSITY"), ("What's on your learning list?", "CURIOSITY"),
    ("Are you curious?", "CURIOSITY"), ("is 24/7 learning on?", "BACKGROUND_LEARNING"), ("are you learning?", "BACKGROUND_LEARNING"),
    ("Is background learning still running?", "BACKGROUND_LEARNING"),
])
def test_questions_about_it(said, control):
    assert IntentRouter(None).route(said, SessionState()).control == control
    assert not CURIOUS.match("what are you curious about in this photo?") and not CURIOUS.match("What do people want to learn next?")


@pytest.fixture
def switch(tmp_path):
    runtime = SimpleNamespace(authority=None)
    runtime.learner = ContinuousLearner(root=tmp_path / "learning", cycle=lambda topic: None)
    made = LearningSwitch(runtime, interval=60)
    yield made
    runtime.learner.stop(timeout=10)


def test_his_choice_is_kept_between_starts(switch):
    assert switch.always is False and start_if_chosen(switch) is False and not switch.runtime.learner.running
    said = switch.obey({"do": "always"})
    assert "Round-the-clock learning is on" in said and "public pages only" in said and switch.runtime.learner.running
    assert json.loads(switch.path.read_text(encoding="utf-8"))["on"] is True
    # The next start of HAYAT, with another learner over the same folder.
    again = SimpleNamespace(authority=None, learner=ContinuousLearner(root=switch.path.parent, cycle=lambda topic: None))
    assert start_if_chosen(LearningSwitch(again)) is True and again.learner.running
    again.learner.stop(timeout=10)
    assert "stays off when HAYAT starts" in switch.obey({"do": "stop"}) and switch.always is False
    assert "nothing to stop" in switch.obey({"do": "stop"})
    # The settings file's word holds until the owner gives theirs.
    assert LearningSwitch(SimpleNamespace(learner=SimpleNamespace(root=switch.path.parent / "elsewhere")), configured=True).always is True
    assert LearningSwitch(switch.runtime, configured=True).always is False


def test_it_starts_again_after_it_was_stopped(switch):
    assert "until HAYAT closes" in switch.obey({"do": "start"}) and switch.always is False
    assert "already learning" in switch.obey({"do": "start"})
    switch.obey({"do": "stop"})
    assert "until HAYAT closes" in switch.obey({"do": "start"}) and switch.runtime.learner.running and not switch.runtime.learner.stopped_because


def test_a_subject_goes_first_on_the_list_and_private_ones_do_not(switch):
    learner = switch.runtime.learner
    learner.enqueue("how do tides form in the Bay of Fundy", source="open_question", priority=55)
    said = switch.obey({"do": "topic", "topic": "tidal energy"})
    assert "first on my learning list" in said and learner.running
    assert "public pages" in switch.obey({"do": "topic", "topic": "my email account"})
    listed = switch.curious()
    assert listed.index("tidal energy (you asked me to)") < listed.index("Bay of Fundy (research left it open)") and "2 on my list" in listed


def test_with_an_empty_list_it_says_so(switch):
    assert "Nothing is on my list" in switch.curious()
    switch.runtime.authority = SimpleNamespace(privacy_mode=True)
    assert "Privacy mode is on" in switch.obey({"do": "always"})
