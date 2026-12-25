"""The question reaches the camera's picture, and a scene is looked at once (app/perception/camera/asking.py)."""
from __future__ import annotations

from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from PIL import Image

from app.perception.camera import asking
from app.perception.camera.asking import about_movement, asked_of_camera, movement, sheet
from app.perception.camera.manager import CameraManager


@pytest.mark.parametrize("said, question", [
    ("how many fingers am I holding up in front of the camera?", "how many fingers am I holding up?"), ("use the camera and tell me what colour my shirt is", "tell me what colour my shirt is"),
    ("what colour is my shirt? use the camera", "what colour is my shirt?"), ("look at me, do I look tired?", "do I look tired?"), ("Look at me and tell me if my tie is straight", "tell me if my tie is straight"),
    ("read this label with the camera", "read this label"), ("how many people are on the camera?", "how many people are there?"), ("what am I holding?", "what am I holding?"),
    ("is there anyone at the door? use the camera", "is there anyone at the door?"), ("through the camera, how many people are in the room?", "how many people are in the room?"),
    # nothing particular: it says what it sees
    ("can you access the camera and look at me?", ""), ("look at me", ""), ("can you see me?", ""), ("what do you see", ""), ("watch this!", ""), ("what is in front of the camera?", ""), ("look through the camera", ""),
    ("describe the room through my webcam", ""),
    # about the camera itself
    ("is my camera working?", None), ("what cameras do I have", None), ("turn on the camera", None), ("open my camera", None), ("turn off the camera", None), ("is the camera on?", None), ("camera status", None),
    ("why is the camera so dark?", None), ("my camera is broken", None), ("how does the camera work", None), ("how do I turn on the camera?", None), ("how do I use my camera?", None), ("should I open the camera?", None),
    ("should I cover my webcam?", None), ("what happens when I turn on the camera?", None), ("how can I connect a second camera?", None),
])
def test_what_is_asked_of_the_camera(said, question):
    assert asked_of_camera(said) == question


class Camera:
    """A camera with a bright square that stays, or moves to the right with every frame."""

    active, device_index, frames = False, None, 0

    def __init__(self, moves=False):
        self.moves = moves

    def open(self, index, width, height):
        self.active, self.device_index = True, index
        return {"active": True}

    def read(self):
        picture = np.full((360, 640, 3), 90, np.uint8)
        noise = np.random.default_rng(3).integers(0, 60, (360, 640, 3), np.uint8)
        left = 40 + (self.frames * 140 if self.moves else 0)
        picture = cv2.add(picture, noise)
        cv2.rectangle(picture, (left, 120), (left + 110, 230), (250, 250, 250), -1)
        cv2.putText(picture, "A", (left + 25, 210), cv2.FONT_HERSHEY_SIMPLEX, 3, (0, 0, 0), 8)
        return picture

    def save(self, path):
        cv2.imwrite(str(path), self.read())
        self.frames += 1
        return {"path": str(path), "width": 640, "height": 360, "bytes": path.stat().st_size}

    def close(self):
        self.active, self.device_index = False, None


def _manager(tmp_path, camera, replies, asked):
    def analyze(path, prompt, shown=None, most=None):
        asked.append({"prompt": prompt, "size": Image.open(path).size})
        return {"path": path, "interpretation": replies.pop(0)}

    manager = CameraManager({"retain_frames": False}, vision=SimpleNamespace(analyze=analyze))
    manager.temp_root, manager.capture_backend = tmp_path, camera
    manager.ocr = SimpleNamespace(status=lambda: {"available": True}, read=lambda path: {"available": True, "text": ""})
    return manager


def test_the_question_goes_to_the_clearest_frame_and_the_answer_is_the_reply(tmp_path):
    from app.assistant import AssistantService

    asked = []
    seen = _manager(tmp_path, Camera(), ["WORK: thumb folded\nANSWER: Four."], asked).observe("how many fingers am I holding up?", interval_ms=0)
    assert len(asked) == 1 and "Question: how many fingers am I holding up?" in asked[0]["prompt"] and "do not describe darkness" in asked[0]["prompt"]
    assert seen["vision"]["interpretation"] == "Four." and seen["frames_analyzed"] == 1 and seen["question"] == "how many fingers am I holding up?"
    reply = AssistantService._camera_observation(SimpleNamespace(history=[{"result": {"output": seen}}]))
    assert reply.startswith("Four.") and "raw frame retained: False" in reply and "Here's what I see" not in reply
    assert not list(tmp_path.glob("*.jpg")), "every frame is deleted"


def test_another_frame_is_shown_only_when_the_first_does_not_answer(tmp_path):
    asked = []
    seen = _manager(tmp_path, Camera(), ["ANSWER: It is too blurred to tell.", "ANSWER: A blue mug."], asked).observe("what am I holding?", interval_ms=0)
    assert seen["vision"]["interpretation"] == "A blue mug." and seen["frames_analyzed"] == 2
    asked = []
    seen = _manager(tmp_path, Camera(), ["ANSWER: It is too blurred to tell."] * 3, asked).observe("what am I holding?", interval_ms=0)
    assert len(asked) == 3 and seen["vision"]["interpretation"] == "It is too blurred to tell."


def test_movement_is_measured_first_and_then_shown_on_one_sheet(tmp_path):
    asked = []
    seen = _manager(tmp_path, Camera(moves=True), ["ANSWER: It moves to the right."], asked).observe("which way is the square moving?", interval_ms=0)
    assert seen["movement"]["moved"] and seen["vision"]["interpretation"] == "It moves to the right." and seen["frames_analyzed"] == 1
    assert "numbered in the order they were taken" in asked[0]["prompt"] and "HAYAT measured between them" in asked[0]["prompt"] and asked[0]["size"] == (640, 360)
    asked = []
    still = _manager(tmp_path, Camera(), ["ANSWER: Nothing moves."], asked).observe("what is happening?", interval_ms=0)
    assert not still["movement"]["moved"] and "sheet" not in asked[0]["prompt"] and "Nothing changed." in asked[0]["prompt"]
    assert not list(tmp_path.glob("*.jpg"))


def test_the_sheet_holds_up_to_four_frames_in_order(tmp_path):
    frames = []
    for at in range(6):
        frames.append(tmp_path / f"f{at}.jpg")
        Image.new("RGB", (640, 360), (at * 40, 0, 0)).save(frames[-1])
    page = Image.open(sheet(frames, tmp_path / "sheet.jpg"))
    assert page.size == (640, 360) and page.getpixel((300, 160))[0] < 20 and page.getpixel((620, 340))[0] > 180, "the first at the top left, the last at the bottom right"
    assert sheet(frames[:1], tmp_path / "one.jpg") is None and sheet([tmp_path / "none.jpg"] * 2, tmp_path / "two.jpg") is None
    assert movement(frames[:1]) == {} and movement([tmp_path / "none.jpg"] * 2) == {}
    assert about_movement("what am I doing?") and not about_movement("what am I holding?")
    assert asking.best([{"analysis": {"interpretation": "unclear"}}, {"analysis": {"interpretation": "A mug."}}])["analysis"]["interpretation"] == "A mug."


def test_the_router_and_the_planner_carry_the_question(tmp_path):
    from app.agent.planner import Planner
    from app.intent.router import IntentRouter
    from app.session import SessionState

    router, state = IntentRouter(), SessionState("s")
    for said, question in (("how many fingers am I holding up?", "how many fingers am I holding up?"), ("how many people are on the camera?", "how many people are there?"), ("look at me", ""), ("is the camera on?", None)):
        intent = router.route(said, state)
        assert intent.entities["modality"] == "camera" and intent.entities["observation"] is (question is not None), said
        assert intent.entities.get("question", "") == (question or ""), said
        planner = Planner(SimpleNamespace(names=lambda: {"camera_status", "camera_observe", "camera_on", "camera_off"}, catalog=lambda: []), None)
        step = planner._deterministic_plan(said, intent, state)[0]
        assert step.tool == ("camera_observe" if question is not None else "camera_status") and step.arguments.get("prompt", "") == (question or ""), said
