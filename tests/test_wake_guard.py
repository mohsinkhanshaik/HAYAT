"""HAYAT wakes only when it was really called (app/voice/wake_guard.py and the wake cycle).

The owner's voice log of 2026-11-14: five wake-ups on recordings scored 0.15-0.33 and labelled Norwegian or Korean,
the same 18-character transcript three times in 70 seconds. Reproduced by scripts/measure_false_wakes.py: every
sound with no voice in it was transcribed as the recogniser's own name hints, "HAYAT Jarvis HAYAT".
"""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import numpy as np

from app.voice import wake_guard
from app.voice.models import AudioData, Transcription
from app.voice.wake_guard import WakeGuard, sounds_like_a_name
from app.voice.wakeword import WakeWordDetector

NAMES = ("hayat", "jarvis")


def test_a_plain_hearing_that_sounds_like_the_name_counts_and_ordinary_words_do_not():
    for heard in ("Hyatt, what is the time", "hi yacht open notepad", "Jervis open notepad", "Hayat", "hey yacht",
                  "Hi yet", "jarvis", "hi yat"):
        assert sounds_like_a_name(heard, NAMES), heard
    for heard in ("Thank you.", "you", "", "hey what time is it", "hat on the table", "hot water", "Harvest time",
                  "Travis is here", "I think it's going to rain"):
        assert not sounds_like_a_name(heard, NAMES), heard


def _guard(monkeypatch, *, speech=1.2, plain=""):
    monkeypatch.setattr(wake_guard, "speech_seconds", lambda samples, rate=16000: speech)
    heard_again = []

    def hear_plainly(audio):
        heard_again.append(1)
        return SimpleNamespace(text=plain)

    return WakeGuard({}, plain=hear_plainly), heard_again


def test_the_owners_false_wakes_are_refused_and_his_real_calls_are_kept(monkeypatch):
    detector = WakeWordDetector()
    audio = AudioData([0.0] * 16000, 16000)
    # The recogniser's own hints written over a fan: no voice in the recording at all.
    guard, again = _guard(monkeypatch, speech=0.0)
    verdict = guard.judge(audio, Transcription("HAYAT Jarvis HAYAT", "nn", 0.13), detector)
    assert not verdict.accept and verdict.reason == "no voice in that sound" and not again
    # A voice was there (a television), but the transcript is a guess: scored 0.19, labelled Korean.
    guard, again = _guard(monkeypatch, plain="")
    assert not guard.judge(audio, Transcription("Hayat", "ko", 0.19), detector).accept and not again
    # Doubtful and in a language he does not speak to it in: listened to again without hints; the name is not there.
    guard, again = _guard(monkeypatch, plain="Thank you.")
    verdict = guard.judge(audio, Transcription("HAYAT Jarvis HAYAT", "nn", 0.4), detector)
    assert not verdict.accept and again and "listened again" in verdict.reason
    # His real calls on that night scored 0.62-0.71: taken at once, no second listen.
    guard, again = _guard(monkeypatch)
    assert guard.judge(audio, Transcription("Hayat, what's the time?", "en", 0.68), detector).accept and not again
    # A quieter real call: doubtful score, and the plain hearing has "Hyatt" where the name was.
    guard, again = _guard(monkeypatch, plain="Hyatt, what's the time?")
    verdict = guard.judge(audio, Transcription("Hayat, what's the time?", "en", 0.38), detector)
    assert verdict.accept and again and verdict.evidence["plain"].startswith("Hyatt")
    # Forty-nine characters "heard" in a third of a second of speech cannot have been said.
    guard, _ = _guard(monkeypatch, speech=0.3)
    assert guard.judge(audio, Transcription("Hayat " + "x" * 43, "en", 0.7), detector).reason == \
        "more words than that much speech can hold"
    # Hindi is one of his languages: a confident call in it is a call.
    guard, again = _guard(monkeypatch)
    assert guard.judge(audio, Transcription("हयात, आज मौसम कैसा है?", "hi", 0.72), detector).accept and not again


def test_real_silence_and_noise_have_no_voice_and_speech_has():
    rng = np.random.default_rng(3)
    assert wake_guard.speech_seconds(np.zeros(16000, dtype=np.float32)) == 0.0
    # Hiss can register as a blip; it stays under what the guard takes as a voice (0.18 s).
    assert wake_guard.speech_seconds((0.03 * rng.standard_normal(32000)).astype(np.float32)) < WakeGuard({}).min_speech
    clicks = np.zeros(32000, dtype=np.float32)
    for start in range(2000, 30000, 2400):
        clicks[start:start + 150] = 0.3 * rng.standard_normal(150)
    assert wake_guard.speech_seconds(clicks) < 0.18


def _manager(said, submitted, turns):
    """A wake-mode manager whose microphone plays back `turns`: (text, confidence, language, who, has_voice)."""
    from app.voice.addressee import Floor
    from app.voice.manager import VoiceManager

    manager = VoiceManager.__new__(VoiceManager)
    manager.config = {"vad": {}}
    manager.wake_gate = None
    manager.cancellation = SimpleNamespace(shutdown=threading.Event())
    manager.mode_changed = threading.Event()
    manager.set_state = lambda state: None
    manager._log = lambda *a, **k: None
    manager._wake_armed, manager._armed_until = False, 0.0
    manager._last_spoken_text = ""
    manager.tts = SimpleNamespace(is_speaking=False)
    manager.wakeword = WakeWordDetector()
    manager.floor = Floor()
    queue = list(turns)
    current = {}

    def record(*args):
        current.update(zip(("text", "confidence", "language", "who", "voice"), queue.pop(0)))
        return AudioData([0.1] * 16000, 16000)

    manager.recorder = SimpleNamespace(record_until_silence=record)
    manager._has_voice = lambda audio: current["voice"]
    manager.transcribe = lambda audio: Transcription(current["text"], current["language"], current["confidence"])
    manager._who_spoke = lambda audio: (current["who"], None)
    manager.wake_guard = WakeGuard({}, plain=lambda audio: SimpleNamespace(text=""))
    manager.submit_transcript = submitted.append
    manager._finish_turn = lambda text: text
    manager._summon_reply = lambda: "Yes?"

    def speak(text):
        said.append(text)
        manager._last_spoken_text = text
        manager._spoke_at = time.monotonic()

    manager._speak = speak
    return manager


def test_wake_mode_ignores_invented_names_and_takes_real_calls(monkeypatch):
    monkeypatch.setattr(wake_guard, "speech_seconds", lambda samples, rate=16000: 1.0)
    said, submitted = [], []
    manager = _manager(said, submitted, [
        ("", None, "", "unknown", False),                              # a door: no voice, never transcribed
        ("HAYAT Jarvis HAYAT", 0.13, "nn", "unknown", True),            # the hints written over a cough
        ("Hayat", 0.19, "ko", "unknown", True),                         # a guess on a television
        ("I think it's going to rain later", 0.8, "en", "unknown", True),  # people talking, nobody called
        ("Hayat, what's the time?", 0.68, "en", "unknown", True),       # a real call
    ])
    for _ in range(5):
        manager._wake_cycle()
    assert said == [] and submitted == ["what's the time?"]


def test_after_yes_the_request_is_waited_for_through_its_own_echo_and_the_wait_ends(monkeypatch):
    monkeypatch.setattr(wake_guard, "speech_seconds", lambda samples, rate=16000: 1.0)
    said, submitted = [], []
    manager = _manager(said, submitted, [
        ("Hayat.", 0.7, "en", "unknown", True),            # called by name only
        ("Yes?", 0.65, "en", "hayat", True),               # its own "Yes?" through the microphone
        ("can you pass the salt", 0.8, "en", "other", True),  # someone else in the room
        ("what's the weather tomorrow", 0.8, "en", "unknown", True),  # his request
        ("and then we left", 0.8, "en", "unknown", True),  # later talk without the name: not a request
    ])
    manager._wake_cycle()
    assert said == ["Yes?"] and manager._wake_armed
    manager._wake_cycle()
    manager._wake_cycle()
    assert manager._wake_armed and submitted == []         # neither its echo nor the guest used the turn up
    manager._wake_cycle()
    assert submitted == ["what's the weather tomorrow"] and not manager._wake_armed
    manager._wake_cycle()
    assert submitted == ["what's the weather tomorrow"]
    # He calls and then says nothing: after the wait, ordinary talk is not taken as a request.
    manager.recorder.record_until_silence = lambda *args: AudioData([0.1] * 16000, 16000)
    manager._wake_armed, manager._armed_until = True, time.monotonic() - 1
    manager.transcribe = lambda audio: Transcription("so anyway I told him no", "en", 0.8)
    manager._who_spoke = lambda audio: ("unknown", None)
    manager._has_voice = lambda audio: True
    manager._wake_cycle()
    assert not manager._wake_armed and submitted == ["what's the weather tomorrow"]


def test_the_recogniser_worker_can_hear_without_name_hints(monkeypatch):
    from app.voice import isolated, stt

    seen = []

    class Recogniser:
        def __init__(self, config):
            self.hotwords, self.initial_prompt, self.multi_decode = "HAYAT Jarvis", "named HAYAT", True

        def transcribe(self, audio):
            seen.append((self.hotwords, self.initial_prompt, self.multi_decode))
            return Transcription("Hyatt what's the time", "en", 0.5)

    monkeypatch.setattr(stt, "FasterWhisperSTT", Recogniser)
    sent = []
    inbox = [("transcribe_plain", "audio"), ("transcribe", "audio")]

    class Connection:
        def recv(self):
            if not inbox:
                raise EOFError
            return inbox.pop(0)

        def send(self, message):
            sent.append(message)

        def close(self):
            pass

    isolated._worker(Connection(), {})
    assert seen == [("", "", False), ("HAYAT Jarvis", "named HAYAT", True)]  # hints off for one call, then back
    assert sent[0]["result"]["text"] == "Hyatt what's the time"
