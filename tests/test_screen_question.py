"""A question about the screen reaches its picture, and the window behind HAYAT's own is the one that is looked at."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from app.intent.models import IntentKind
from app.intent.router import IntentRouter
from app.perception.screen_question import asked_of_screen
from app.session import SessionState

SEEN = [
    ("what's on my screen", ""), ("What is on my screen right now?", ""), ("look at my screen", ""), ("can you see my screen?", ""), ("take a screenshot and tell me what is on my screen.", ""), ("take a screenshot of my screen and describe it", ""),
    ("look at my screen and tell me what the error says", "tell me what the error says"), ("what does the error on my screen say?", "what does the error on my screen say?"), ("how many icons are on my screen?", "how many icons are on my screen?"),
    ("where is the save button on my screen?", "where is the save button on my screen?"), ("translate the text on my screen into German", "translate the text on my screen into German"), ("help me with the error on my screen", "help me with the error on my screen"),
    ("which window is open on my screen?", "which window is open on my screen?"),
]
NOT_SEEN = ["take a screenshot", "read my screen", "is my screen flat?", "why is my screen flickering?", "how do I clean my screen", "what was on my screen earlier?", "how do I get dark mode on my screen?", "why is there a line on my screen?", "put the timer on my screen",
            "what's on the screen of my phone", "what is screen time", "my screen is black", "what is the best film on the big screen?", "is it bad to look at my screen all day?", "don't look at my screen", "can you see me?", "should I put a filter on my screen?"]


@pytest.mark.parametrize("said, question", SEEN)
def test_what_is_asked_about_the_screen(said, question):
    assert asked_of_screen(said) == question
    intent = IntentRouter(None).route(said, SessionState())
    assert intent.intent is IntentKind.COMPUTER_CONTROL and intent.entities["modality"] == "vision" and intent.entities["question"] == question
    assert [item.type for item in intent.success_criteria] == ["vision_interpretation"]


@pytest.mark.parametrize("said", NOT_SEEN)
def test_what_a_picture_of_the_screen_cannot_answer(said):
    assert asked_of_screen(said) is None
    assert IntentRouter(None).route(said, SessionState()).entities.get("modality") != "vision"


def test_the_question_goes_to_the_screen_tool_and_the_window_is_named(tmp_path):
    from app.agent.planner import Planner
    from app.assistant import AssistantService

    registry = SimpleNamespace(names=lambda: ["describe_screen"], get=lambda name: None, describe=lambda: [])
    planner, router = Planner(registry, None), IntentRouter(None)
    plan = lambda said: (intent := router.route(said, SessionState())) and planner._deterministic_plan(intent.goal, intent, None)[0]
    assert plan("what does the error on my screen say?").arguments == {"prompt": "what does the error on my screen say?"} and plan("what's on my screen").arguments == {}
    service = AssistantService.__new__(AssistantService)
    service.runtime = SimpleNamespace(model=None, registry=registry)
    seen = {"interpretation": "The total is 128.40 EUR.", "behind_hayat": True, "window": "Invoice 4721 - Editor"}
    outcome = SimpleNamespace(history=[{"tool": "describe_screen", "result": {"success": True, "output": seen}, "verification": {"passed": True}}], complete=True, cancelled=False, criteria=[], evidence=[], message="", status="complete")
    assert service._outcome_response(router.route("what is the total on my screen?", SessionState()), outcome) == "The total is 128.40 EUR.\n\n(That is the window behind mine: “Invoice 4721 - Editor”.)"


def test_hayat_looks_behind_its_own_window_only_when_it_is_in_front(tmp_path, monkeypatch):
    from PIL import Image

    from app.tools.vision import VisionTools
    from app.windows import top_windows

    asked = []
    vision = SimpleNamespace(permissions=SimpleNamespace(validate_project_path=lambda path, write=False: tmp_path / "screen.png" if str(path).endswith(".png") else tmp_path),
                             analyze=lambda path, prompt, shown=None, most=None: asked.append(prompt) or {"path": path, "interpretation": "ANSWER: 128.40 EUR."})

    def screenshot(path):
        Image.new("RGB", (64, 48), "navy").save(tmp_path / "whole.png")
        return {"path": str(tmp_path / "whole.png"), "width": 64, "height": 48, "exists": True}

    tools = VisionTools(SimpleNamespace(screenshot=screenshot), vision)
    monkeypatch.setattr(tools, "_windows_context", lambda: {"title": "whole screen"})
    monkeypatch.setattr(top_windows, "ours_in_front", lambda: True)
    monkeypatch.setattr(top_windows, "behind_ours", lambda: (7, "Invoice 4721 - Editor"))
    monkeypatch.setattr(top_windows, "window_picture", lambda handle: Image.new("RGB", (320, 200), "white"))
    if os.name == "nt":
        seen = tools.describe_screen(prompt="What is the total?")
        assert seen["behind_hayat"] and seen["window"] == "Invoice 4721 - Editor" and seen["width"] == 320 and seen["interpretation"] == "128.40 EUR."
        assert "Question: What is the total?" in asked[-1] and "Invoice 4721" in asked[-1]
        monkeypatch.setattr(top_windows, "window_picture", lambda handle: None)            # it hands out no picture of itself: the whole screen
        assert "behind_hayat" not in tools.describe_screen(prompt="What is the total?")
    monkeypatch.setattr(top_windows, "ours_in_front", lambda: False)
    assert "behind_hayat" not in tools.describe_screen(prompt="What is the total?") and "whole screen" in asked[-1]


@pytest.mark.skipif(os.name != "nt", reason="Windows' own windows")
def test_a_covered_window_is_found_and_pictured_as_it_looks():
    """A window of another program under one of ours, as it is when the owner types into HAYAT."""
    import tkinter as tk

    from app.windows.top_windows import top_level_windows, window_picture

    title = f"HAYAT-test sheet {os.getpid()}"
    script = f"import tkinter as tk; r = tk.Tk(); r.title({title!r}); r.geometry('360x200+60+60'); r.configure(bg='#10c040'); r.after(9000, r.destroy); r.mainloop()"
    other = subprocess.Popen([sys.executable, "-c", script])
    try:
        try:
            cover = tk.Tk()
        except tk.TclError:
            pytest.skip("no display here")
        cover.geometry("520x360+20+20")
        cover.attributes("-topmost", True)
        handle, until = None, time.monotonic() + 7
        while handle is None and time.monotonic() < until:
            cover.update()
            handle = next((found[0] for found in top_level_windows() if found[1] == title), None)
            time.sleep(.05)
        assert handle, "the other window never appeared"
        time.sleep(.4)
        cover.update()
        picture = window_picture(handle)
        assert picture is not None and picture.width >= 300 and picture.height >= 180
        red, green, blue = picture.getpixel((picture.width // 2, picture.height // 2))
        assert (abs(red - 0x10) < 12, abs(green - 0xc0) < 12, abs(blue - 0x40) < 12) == (True, True, True)
        cover.destroy()
    finally:
        other.kill()
        other.wait(5)
