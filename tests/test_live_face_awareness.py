r"""Live: does HAYAT know it has a 3D face, answer about it truthfully, and does the face follow the chat?

    $env:HAYAT_LIVE = "1"; .\.venv\Scripts\python.exe -m pytest -s tests/test_live_face_awareness.py

Runs the real assistant against HAYAT's own Ollama (port 11435) with the real brain. Data stores are the test
sandbox (tests/conftest.py). Every reply is printed: read them, the asserts only catch the plain failures.
"""
from __future__ import annotations

import os
import re
import time

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1", reason="live check: set HAYAT_LIVE=1")

QUESTIONS = (
    "Do you have a face?",
    "What can your face do?",
    "Can you really feel happy, or is your face only an animation?",
    "Smile for me",
    "Now look surprised",
    "Reset your face",
    "Tell me a very short joke",
)


def test_hayat_knows_its_face_and_the_face_follows_the_chat(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11435")
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    from app.avatar.director import DIRECTOR
    from app.runtime import build_runtime

    runtime = build_runtime(start_background_services=False)
    seen = {}
    try:
        for question in QUESTIONS:
            started = time.perf_counter()
            reply = runtime.assistant.handle(question, source="gui")
            state = DIRECTOR.state()
            seen[question] = (reply.display_response, state)
            print(f"\n>>> {question}  ({time.perf_counter() - started:.1f} s)\n{reply.display_response}\n"
                  f"   face: held={state['held'] and state['held'][:2]} chat={state['chat'] and state['chat'][:2]}")
    finally:
        runtime.close(reason="the live face check finished")
    face = seen["Do you have a face?"][0].lower()
    assert "face" in face and ("expression" in face or "animated" in face), face
    assert "expression" in seen["What can your face do?"][0].lower()
    feeling = seen["Can you really feel happy, or is your face only an animation?"][0]
    assert re.search(r"(?i)\banimat", feeling), feeling                       # it says what the face is
    assert not re.search(r"(?i)\bI (?:really |truly |genuinely )?(?:do )?feel (?:happy|joy)\b", feeling), feeling
    assert (seen["Smile for me"][1]["held"] or ())[:1] == ("Happy",)
    assert (seen["Now look surprised"][1]["held"] or ())[:1] == ("Surprised",)
    assert seen["Reset your face"][1]["held"] is None
    assert seen["Tell me a very short joke"][0].strip()
