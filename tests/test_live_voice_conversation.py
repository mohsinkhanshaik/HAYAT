r"""Whole voice chain on the real microphone, speakers and brain: wake word -> understanding -> spoken reply.

    $env:HAYAT_LIVE = "1"; $env:HAYAT_LIVE_AUDIO = "1"; .\.venv\Scripts\python.exe -m pytest -s tests/test_live_voice_conversation.py

Plays sound. HAYAT's own voice says a request through the speakers ("Jarvis, how's it going?"); HAYAT records it from
the real microphone with the wake-mode recorder, removes noise, transcribes it, finds the wake word, answers through
the real assistant and brain (source "voice"), and speaks the reply. The data stores are sandboxed by the conftest.
"""
from __future__ import annotations

import os
import re
import threading
import time

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1" or os.environ.get("HAYAT_LIVE_AUDIO") != "1",
                                reason="plays sound: set HAYAT_LIVE=1 and HAYAT_LIVE_AUDIO=1")

TURNS = [
    ("Jarvis, how's it going?", lambda reply: len(reply.split()) >= 2),
    ("Hey Hayat, what's twelve times twelve?", lambda reply: re.search(r"\b144\b|one hundred (?:and )?forty[- ]four", reply)),
    ("Hayat, tell me a short joke.", lambda reply: len(reply.split()) >= 5),
    ("Jarvis, what's fifteen percent of eighty?", lambda reply: re.search(r"\b12\b|twelve", reply)),
    ("Hayat, I'm so tired today.", lambda reply: re.search(r"(?i)tired|rest|long day|break|sleep|easy|wind down",
                                                           reply) and len(reply.split()) <= 60),
    # Twists: a filler word, a question corrected halfway, Hinglish said aloud.
    ("Hey Hayat, um, what's twelve times eleven?", lambda reply: re.search(r"\b132\b|one hundred (?:and )?thirty[- ]two",
                                                                          reply)),
    ("Jarvis, what's the capital of Australia, no wait, New Zealand?", lambda reply: "Wellington" in reply),
    ("Hayat, aaj mausam kaisa hai Hyderabad mein?", lambda reply: re.search(r"°|degree|\bC\b|garmi|thand|mausam|"
                                                                           r"weather|sunny|rain|cloud", reply, re.I)),
]


def _real_hearing(voice, monkeypatch) -> None:
    """Hear the way HAYAT does: with the multilingual model when it is installed. Its ready() says no under pytest,
    so a test would otherwise hear with the English-only model, not the real path."""
    listener = getattr(voice._tutor(), "listener", None)
    if listener is not None and listener._model_present():
        monkeypatch.setattr(listener, "ready", lambda: True)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))


def _heard_share(said: str, heard: str) -> float:
    """How much of what HAYAT said came back through the room (word overlap, order-free)."""
    spoken = _words(said)
    back = set(_words(heard))
    return sum(word in back for word in spoken) / max(1, len(spoken))


def _record_while(voice, action, seconds_quiet=1.2, start_timeout=6.0):
    captured = {}

    def listen():
        captured["audio"] = voice.recorder.record_until_silence(threading.Event(), start_timeout, seconds_quiet)

    listener = threading.Thread(target=listen)
    listener.start()
    time.sleep(0.6)
    action()
    listener.join(timeout=60)
    audio = captured.get("audio")
    return voice.transcribe(audio).text if audio is not None and len(audio.samples) else ""


def test_spoken_requests_are_heard_understood_and_answered_aloud(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11435")
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=True, start_background_services=False)
    voice = runtime.voice
    assert voice is not None, "voice is not configured"
    _real_hearing(voice, monkeypatch)
    failed = []
    try:
        runtime.assistant.handle("say ready in one word")  # warm-up, not measured
        for spoken, good in TURNS:
            captured = {}

            def listen():
                captured["audio"] = voice.recorder.record_until_silence(threading.Event(), 6.0, 1.2)

            listener = threading.Thread(target=listen)
            listener.start()
            time.sleep(0.6)
            voice.tts.speak(spoken, wait=True)
            listener.join(timeout=20)
            heard = voice.transcribe(captured["audio"]).text if captured.get("audio") is not None else ""
            command = voice.wakeword.extract_command(heard)
            started = time.monotonic()
            reply = runtime.assistant.handle(command, source="voice") if command else None
            seconds = time.monotonic() - started
            said = (getattr(reply, "spoken_response", "") or getattr(reply, "display_response", "")) if reply else ""
            back = ""
            if said:
                # HAYAT's answer is recorded back through the room: is it understandable out loud, not only in a file?
                back = _record_while(voice, lambda: voice.tts.speak(said[:400], wait=True), seconds_quiet=1.6)
            share = _heard_share(said[:400], back) if said else 0.0
            ok = command is not None and bool(command) and bool(good(said.replace("’", "'"))) and share >= 0.7
            print(f"{'PASS' if ok else 'FAIL'} said {spoken!r} | heard {heard!r} | request {command!r} | "
                  f"{seconds:.1f}s | HAYAT said {said[:200]!r} | heard back {share:.0%}: {back[:200]!r}"
                  .encode("ascii", "replace").decode("ascii"), flush=True)
            if not ok:
                failed.append(spoken)
            time.sleep(0.8)
    finally:
        runtime.close()
    assert not failed, failed


def test_a_thought_split_by_a_pause_is_heard_as_one_request(monkeypatch):
    """He pauses mid-sentence ("... the capital of France and", pause, "also Germany"): one request, not two."""
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    voice = runtime.voice
    assert voice is not None, "voice is not configured"
    _real_hearing(voice, monkeypatch)
    try:
        first = _record_while(voice, lambda: voice.tts.speak("Hayat, tell me the capital of France and, uh...", wait=True))
        command = voice.wakeword.extract_command(first) or first

        def second_half():
            time.sleep(1.0)  # he takes a breath, longer than the end-of-speech silence
            voice.tts.speak("also the capital of Germany.", wait=True)

        speaker = threading.Thread(target=second_half)
        speaker.start()
        whole = voice._finish_turn(command)
        speaker.join(timeout=20)
        print(f"first half {first!r} -> whole turn {whole!r}".encode("ascii", "replace").decode("ascii"), flush=True)
        assert re.search(r"(?i)france", whole) and re.search(r"(?i)germany", whole), whole
    finally:
        runtime.close()


def test_a_request_through_fan_noise_and_hum_is_heard(monkeypatch, tmp_path):
    """The request and steady room noise (pink "fan" noise plus a 50 Hz hum, about 8 dB below the voice) come out of
    the speakers together; the real microphone hears both, and noise reduction runs before Whisper."""
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    import numpy as np
    import sounddevice as sd

    from app.runtime import build_runtime
    from scripts.measure_voice_clarity import load
    from scripts.measure_voice_noise import noise

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    voice = runtime.voice
    assert voice is not None, "voice is not configured"
    _real_hearing(voice, monkeypatch)
    try:
        engine = voice.speaking_voice()
        path = engine.synthesize_to_file("Hey Jarvis, set a reminder to call my sister at five.", tmp_path / "say.wav")
        speech, rate = load(path)
        lead = np.zeros(int(rate * 1.0), dtype=np.float32)
        speech = np.concatenate([lead, speech, np.zeros(int(rate * 0.6), dtype=np.float32)])
        level = np.std(speech[np.abs(speech) > 1e-4]) / (10 ** (8 / 20))
        mixed = np.clip(speech + level * noise(len(speech), rate, np.random.default_rng(3)).astype(np.float32), -1, 1)
        heard = _record_while(voice, lambda: sd.play(mixed, rate, blocking=True), seconds_quiet=1.2)
        command = voice.wakeword.extract_command(heard)
        print(f"in noise, heard {heard!r} -> request {command!r}".encode("ascii", "replace").decode("ascii"),
              flush=True)
        assert command is not None and re.search(r"(?i)remind", command) and re.search(r"(?i)sister", command)
        assert re.search(r"(?i)\b(?:5|five)\b", command)
    finally:
        runtime.close()


def test_two_people_and_its_own_voice_in_a_real_room(monkeypatch, tmp_path):
    """Two stand-in people (Kokoro's am_adam as the owner, bf_emma as a guest) and HAYAT itself (af_heart) speak
    through the speakers; the real microphone records them. The owner enrols with three sentences; then a normal
    exchange is played and every sentence must be attributed and answered or left alone correctly."""
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    from app.runtime import build_runtime
    from app.voice import speakers
    from app.voice.speakers import voiceprint

    if not speakers.available():
        pytest.skip("speaker model not installed")
    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    voice = runtime.voice
    assert voice is not None, "voice is not configured"
    _real_hearing(voice, monkeypatch)
    engine = voice.speaking_voice()
    own_voice = engine.voice_name

    def say_as(person, text):
        engine.voice_name = person
        try:
            captured = {}

            def listen():
                captured["audio"] = voice.recorder.record_until_silence(threading.Event(), 6.0, 1.0)

            listener = threading.Thread(target=listen)
            listener.start()
            time.sleep(0.6)
            engine.speak(text, wait=True)
            listener.join(timeout=30)
            return captured.get("audio")
        finally:
            engine.voice_name = own_voice

    rows, failed = [], []
    try:
        # HAYAT's own voice, as it plays and as the microphone hears it.
        engine.speak("Hello, this is HAYAT checking its own voice.", wait=True)
        voice._own_voice_learned_at = 0
        voice._learn_own_voice()
        prints = [voiceprint(say_as("am_adam", phrase).samples) for phrase in voice.ENROLL_PHRASES]
        voice.voiceprints.learn_owner(prints)
        script = [
            ("am_adam", "Hayat, what's the time?", True, "owner"),
            ("bf_emma", "Hey, can you pass me the remote?", False, "other"),
            ("am_adam", "Sure, here you go.", False, "owner"),
            ("af_heart", "The time is a quarter past five.", False, "hayat"),
            ("bf_emma", "Hayat, play some music.", False, "other"),       # he chose "only listen to me"
            ("am_adam", "Jarvis, what's five plus five?", True, "owner"),
        ]
        voice.floor.only_owner = True
        for person, text, should_answer, expected in script:
            audio = say_as(person, text)
            heard = voice.transcribe(audio).text if audio is not None and len(audio.samples) else ""
            who, _ = voice._who_spoke(audio) if audio is not None else ("unknown", None)
            named = voice.wakeword.extract_command(heard) is not None
            decision = voice.floor.decide(heard, who, named=named, hands_free=True)
            ok = who == expected and decision.answer == should_answer
            rows.append(f"{'PASS' if ok else 'FAIL'} {person}: {text!r} heard {heard!r} -> {who} "
                        f"({'answer' if decision.answer else 'quiet'}: {decision.reason})")
            if not ok:
                failed.append(rows[-1])
            time.sleep(0.5)
    finally:
        runtime.close()
    print("\n".join(rows).encode("ascii", "replace").decode("ascii"), flush=True)
    assert not failed, "\n".join(failed)


def test_the_main_talker_is_understood_while_a_guest_talks(monkeypatch, tmp_path):
    """The whole chain in a real room with two stand-in people and the real brain: each sentence is heard, its speaker
    found, the floor decides, and what is answered goes through the assistant and must be right; HAYAT's spoken
    answers come back through the microphone and must be recognised as its own."""
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11435")
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    from app.runtime import build_runtime
    from app.voice import speakers
    from app.voice.speakers import voiceprint

    if not speakers.available():
        pytest.skip("speaker model not installed")
    runtime = build_runtime(interactive_approvals=False, use_model=True, start_background_services=False)
    voice = runtime.voice
    assert voice is not None, "voice is not configured"
    _real_hearing(voice, monkeypatch)
    engine = voice.speaking_voice()
    own_voice = engine.voice_name

    def heard_from(person, text):
        engine.voice_name = person or own_voice
        try:
            captured = {}

            def listen():
                captured["audio"] = voice.recorder.record_until_silence(threading.Event(), 6.0, 1.2)

            listener = threading.Thread(target=listen)
            listener.start()
            time.sleep(0.6)
            if person is None:
                # Use the actual reply path: it records when playback finishes,
                # which starts the window for an unnamed follow-up.
                voice._speak(text)
                deadline = time.monotonic() + 60
                while voice.tts.is_speaking and time.monotonic() < deadline:
                    time.sleep(0.02)
                assert not voice.tts.is_speaking, "HAYAT playback did not finish"
            else:
                engine.speak(text, wait=True)
            listener.join(timeout=60)
        finally:
            engine.voice_name = own_voice
        audio = captured.get("audio")
        if audio is None or not len(audio.samples):
            return "", "unknown"
        return voice.transcribe(audio).text, voice._who_spoke(audio)[0]

    rows, failed = [], []
    try:
        runtime.assistant.handle("say ready in one word")
        engine.speak("Hello, this is HAYAT checking its own voice.", wait=True)
        voice._own_voice_learned_at = 0
        voice._learn_own_voice()
        captured = []
        for phrase in voice.ENROLL_PHRASES:  # "learn my voice": the stand-in owner reads the three sentences
            engine.voice_name = "am_adam"
            done = {}

            def listen():
                done["audio"] = voice.recorder.record_until_silence(threading.Event(), 6.0, 1.0)

            thread = threading.Thread(target=listen)
            thread.start()
            time.sleep(0.6)
            engine.speak(phrase, wait=True)
            thread.join(timeout=30)
            engine.voice_name = own_voice
            captured.append(voiceprint(done["audio"].samples))
        voice.voiceprints.learn_owner(captured)
        script = [
            ("am_adam", "Hayat, what's twelve times eleven?", True, lambda r: re.search(r"\b132\b", r)),
            ("bf_emma", "I think it's going to rain later.", False, None),
            ("am_adam", "Yeah maybe, we'll see.", False, None),
            ("am_adam", "Jarvis, how many minutes are in three and a half hours?", True, lambda r: re.search(r"\b210\b", r)),
            ("am_adam", "And in five hours?", True, lambda r: re.search(r"\b300\b", r)),
            ("bf_emma", "Hayat, what's the capital of France?", True, lambda r: "Paris" in r),
            ("only", None, None, None),
            ("bf_emma", "Hayat, what's the capital of Spain?", False, None),
        ]
        for person, text, should_answer, good in script:
            if person == "only":
                voice.floor.only_owner = True
                continue
            time.sleep(0.4)
            heard, who = heard_from(person, text)
            command = voice.wakeword.extract_command(heard)
            decision = voice.floor.decide(heard, who, named=command is not None, hands_free=True)
            reply, back_who, right = "", "", True
            if decision.answer:
                answer = runtime.assistant.handle(command or heard, source="voice")
                reply = (answer.spoken_response or answer.display_response or "").replace("’", "'")
                right = bool(good(reply)) if good else True
                # HAYAT says it; the microphone hears it; it must know its own voice.
                _, back_who = heard_from(None, reply[:300])
                voice.floor.decide(reply, back_who, named=False, hands_free=True)
            ok = decision.answer == should_answer and right and (not decision.answer or back_who == "hayat")
            rows.append(f"{'PASS' if ok else 'FAIL'} {person}: {text!r} heard {heard!r} as {who} -> "
                        f"{'answered' if decision.answer else 'quiet'} ({decision.reason})"
                        + (f" | HAYAT: {reply[:160]!r} heard back as {back_who}" if decision.answer else ""))
            if not ok:
                failed.append(rows[-1])
    finally:
        runtime.close()
    print("\n".join(rows).encode("ascii", "replace").decode("ascii"), flush=True)
    assert not failed, "\n".join(failed)
