"""Who is talking and to whom: his voice, someone else's, HAYAT's own; what to answer, what to stay out of, and when
to speak up with news (app/voice/speakers.py, app/voice/addressee.py, VoiceManager.announce)."""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import numpy as np

from app.voice.addressee import Floor


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def wait(self, seconds):
        self.now += seconds


def test_called_by_name_is_answered_and_its_own_voice_never_is():
    clock = Clock()
    floor = Floor(clock)
    assert not floor.decide("what time is it", "hayat", named=False, hands_free=True).answer
    assert floor.decide("Hayat, what time is it?", "owner", named=True, hands_free=False).answer
    assert not floor.decide("so what time is it", "owner", named=False, hands_free=False).answer  # wake mode


def test_two_other_people_talking_and_talk_aimed_at_a_person_are_left_alone():
    clock = Clock()
    floor = Floor(clock)
    assert floor.decide("what's the weather tomorrow", "owner", named=False, hands_free=True).answer  # alone
    clock.wait(30)
    assert not floor.decide("Amir, can you pass me the charger?", "owner", named=False, hands_free=True).answer
    assert not floor.decide("bhai chai peeni hai?", "owner", named=False, hands_free=True).answer
    assert not floor.decide("tell him I'll be late", "owner", named=False, hands_free=True).answer
    reason = floor.decide("yeah sure, here you go", "other", named=False, hands_free=True)
    assert not reason.answer and reason.reason == "someone else talking"
    clock.wait(3)
    # He answers the other person: their conversation, not a request.
    assert floor.decide("thanks, what time is the match?", "owner", named=False, hands_free=True).reason == \
        "talking with someone"
    clock.wait(20)
    # Someone is still around: only by name.
    assert floor.decide("what's 15 times 4", "owner", named=False, hands_free=True).reason == \
        "someone else is here; I answer when called by name"
    assert floor.decide("Jarvis, what's 15 times 4", "owner", named=True, hands_free=True).answer
    clock.wait(70)
    assert floor.decide("what's 15 times 4", "owner", named=False, hands_free=True).answer  # alone again


def test_his_reply_to_hayat_is_followed_and_only_his_voice_when_he_chose_that():
    clock = Clock()
    floor = Floor(clock)
    floor.decide("someone's here", "other", named=False, hands_free=True)
    clock.wait(15)
    floor.spoke()
    clock.wait(3)
    assert floor.decide("yes, the second one", "owner", named=False, hands_free=True).reason == "replying to me"
    floor.only_owner = True
    assert floor.decide("Hayat, play some music", "other", named=True, hands_free=True).reason == \
        "someone else -- I'm only listening to you"
    assert floor.decide("Hayat, play some music", "owner", named=True, hands_free=True).answer


def test_voiceprints_tell_him_someone_else_and_hayats_own_voice(tmp_path, monkeypatch):
    from app.voice import speakers
    from app.voice.speakers import VoicePrints

    rng = np.random.default_rng(0)

    def unit(vector):
        return (vector / np.linalg.norm(vector)).astype(np.float32)

    mohsin, guest, hayat = (unit(rng.standard_normal(512)) for _ in range(3))
    voices = {"mohsin": mohsin, "guest": guest, "hayat": hayat}

    def fake_print(samples, rate=16000):
        name, noise = samples
        return unit(voices[name] + 0.01 * rng.standard_normal(512)) if name else None

    monkeypatch.setattr(speakers, "voiceprint", fake_print)
    prints = VoicePrints(tmp_path / "voiceprints.json")
    assert prints.who(("mohsin", 0)).who == "unknown"  # nothing learned yet
    # Without his learned voice, whoever called HAYAT is the main voice and a different one is someone else.
    caller = fake_print(("mohsin", 0))
    assert prints.read(("mohsin", 0), focus=caller)[0].who == "owner"
    assert prints.read(("guest", 0), focus=caller)[0].who == "other"
    assert prints.learn_owner([fake_print(("mohsin", 0)) for _ in range(3)]) == 3
    assert prints.who(("mohsin", 0)).who == "owner" and prints.who(("guest", 0)).who == "other"
    prints.note_own_voice(("hayat", 0), 24000)
    assert prints.who(("hayat", 0)).who == "hayat"
    assert prints.who(("", 0)).who == "unknown"  # too short to tell
    try:
        prints.learn_owner([None, fake_print(("mohsin", 0))])
        raise AssertionError("one recording is not enough")
    except ValueError:
        pass
    assert prints.forget_owner() and not prints.enrolled()


def test_news_waits_for_a_pause_and_is_never_said_over_anyone(monkeypatch):
    from app.voice.manager import VoiceManager
    from app.voice.models import VoiceState

    said = []
    clock = Clock()
    manager = VoiceManager.__new__(VoiceManager)
    manager.muted = False
    manager.floor = Floor(clock)
    manager.state = VoiceState.READY
    manager._task_thread = None
    manager._announcements = __import__("collections").deque()
    manager._announcer = None
    manager.cancellation = SimpleNamespace(shutdown=threading.Event())
    manager.tts = SimpleNamespace(is_speaking=False)
    manager._speak = lambda text: said.append(text)
    manager.floor.heard("owner")  # he is talking right now
    manager.announce("Your search on flights to Dubai finished: the cheapest is 412 dollars.")
    time.sleep(0.8)
    assert said == []  # not over him
    clock.wait(5)       # a pause
    deadline = time.monotonic() + 3
    while not said and time.monotonic() < deadline:
        time.sleep(0.05)
    assert said == ["By the way, Your search on flights to Dubai finished: the cheapest is 412 dollars."]
    manager.cancellation.shutdown.set()


def test_voice_commands_learn_choose_and_forget(tmp_path):
    from app.intent.router import IntentRouter
    from app.voice.speakers import VoicePrints
    from tests.test_assistant_service import runtime

    router = IntentRouter()
    assert router.route("learn my voice").control == "LEARN_MY_VOICE"
    assert router.route("only listen to me").control == "ONLY_OWNER"
    assert router.route("listen to everyone").control == "EVERYONE"
    assert router.route("forget my voice").control == "FORGET_MY_VOICE"
    rt = runtime(tmp_path)
    chosen = []
    prints = VoicePrints(tmp_path / "voiceprints.json")
    rt.voice = SimpleNamespace(voiceprints=prints, enroll_voice=lambda: False, set_only_owner=chosen.append,
                               status=lambda: {"enabled": False})
    import app.voice.speakers as speakers

    original = speakers.available
    speakers.available = lambda model=None: True
    try:
        assert "Start voice first" in rt.assistant.handle("learn my voice").display_response
        assert "learn your voice first" in rt.assistant.handle("only listen to me").display_response
        prints.learn_owner([np.ones(512, dtype=np.float32), np.ones(512, dtype=np.float32)])
        assert "only answer your voice" in rt.assistant.handle("only listen to me").display_response
        assert chosen == [True]
        assert "deleted your voiceprint" in rt.assistant.handle("forget my voice").display_response
        assert not prints.enrolled() and chosen[-1] is False
    finally:
        speakers.available = original


def test_a_word_before_a_comma_is_a_name_only_when_it_is_one():
    """Live room test, 2026-11-12: "Sure, here you go." was read as talking to someone called Sure."""
    floor = Floor(Clock())
    for to_him in ("Okay, what's the weather tomorrow?", "Sure, set a timer for ten minutes",
                   "Actually, make it twenty", "Well, what do you think?", "Thanks, and what about Friday?"):
        assert floor.decide(to_him, "owner", named=False, hands_free=True).answer, to_him
    for to_them in ("Amir, can you pass the charger?", "Sarah, dinner's ready", "Priya, are you coming?"):
        assert floor.decide(to_them, "owner", named=False, hands_free=True).reason == "said to someone else", to_them


def test_english_is_heard_with_the_fast_model_and_other_languages_with_the_multilingual_one():
    """English speech scored 0.73-0.93 on the English model and Hindi 0.35-0.49 (measured 2026-11-12): the fast model
    answers English alone, the slower multilingual one is used only when it was unsure."""
    from app.voice.manager import VoiceManager
    from app.voice.models import Transcription

    calls = []
    english = {"text": "what's 15% of 80?", "confidence": 0.82}
    manager = VoiceManager.__new__(VoiceManager)
    manager.config = {"stt": {}}
    manager.cancellation = SimpleNamespace(shutdown=threading.Event())
    manager.runtime = SimpleNamespace(session=SimpleNamespace(reply_language="en", pending_learning=None))
    manager.set_state = lambda state: None
    manager._log = lambda *a, **k: None
    manager._arabic_hearing = lambda: "auto"
    listener = SimpleNamespace(ready=lambda: True, transcribe=lambda audio, cancel, **kw: calls.append("multi") or
                               Transcription("आज मौसम कैसा है", confidence=0.7))
    manager._tutor = lambda: SimpleNamespace(listener=listener)
    manager.stt = SimpleNamespace(transcribe=lambda audio, cancel: calls.append("english") or
                                  Transcription(english["text"], confidence=english["confidence"]))
    assert VoiceManager.transcribe(manager, object()).text == "what's 15% of 80?" and calls == ["english"]
    calls.clear()
    english.update(text="Bye Kalka Planka Hey", confidence=0.42)
    assert VoiceManager.transcribe(manager, object()).text == "आज मौसम कैसा है" and calls == ["english", "multi"]
