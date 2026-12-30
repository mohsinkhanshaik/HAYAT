"""The camera opens only for a request to the camera.

"Look through my folder and tell me what I should deal with first this week" switched the owner's camera on and took a
picture, because the planner looked for the two words "look through" anywhere in a request (found by a real-use test on
2026-12-27). A sensor in somebody's room is not opened on a word that merely occurs in a longer request.
"""
from types import SimpleNamespace

import pytest

from app.agent.planner import Planner
from app.intent.router import IntentRouter

CAMERA = {"camera_status", "camera_observe", "camera_on", "camera_off", "camera_devices", "camera_capture"}

NOT_FOR_THE_CAMERA = [
    "look through my folder and tell me what i should deal with first this week",
    "look through my folder",
    "look through my notes and tell me what matters",
    "look through my documents and tell me which is oldest",
    "look through my emails and tell me what is urgent",
    "can you look through these two quotes and pick one",
    "look through the report and list the open points",
    "compare these two cameras for me, the first one costs 300 and has a zoom, the second one is smaller and costs 420",
    "write a short text for my shop about the camera bag we sell, it is waterproof and comes in three colours",
]
FOR_THE_CAMERA = [
    ("look through the camera and tell me what you see", "camera_observe"),
    ("what can you see through the camera", "camera_observe"),
    ("what am i showing you", "camera_observe"),
    ("read this label", "camera_observe"),
    ("turn on the camera", "camera_on"),
    ("turn off the camera", "camera_off"),
    ("is the camera on?", "camera_status"),
]


def _camera_steps(said: str) -> list[str]:
    intent = IntentRouter().route(said, None, allow_model=False)
    planner = Planner(SimpleNamespace(names=lambda: set(CAMERA), catalog=lambda: []), None)
    return [step.tool for step in planner._deterministic_plan(said, intent) or [] if step.tool in CAMERA]


@pytest.mark.parametrize("said", NOT_FOR_THE_CAMERA)
def test_no_other_request_reaches_the_camera(said):
    assert _camera_steps(said) == []


@pytest.mark.parametrize("said, tool", FOR_THE_CAMERA)
def test_a_request_to_the_camera_still_does(said, tool):
    assert _camera_steps(said) == [tool]


def test_no_test_can_open_a_camera_of_this_computer():
    import cv2

    from app.perception.camera.capture import OpenCVCameraCapture

    with pytest.raises(RuntimeError, match="camera"):
        cv2.VideoCapture(0)
    with pytest.raises(RuntimeError, match="camera"):
        OpenCVCameraCapture().open(0)
