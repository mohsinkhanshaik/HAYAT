"""A word inside a path is not what is asked (2026-12-17).

"Describe the image C:\\Users\\...\\Pictures\\Camera Roll\\IMG_0001.png. What is in it?" turned on the live camera: the
router's camera rule found "camera" in the folder's name, with or without quotes around the path, while the same
picture in a "holiday" folder went to the vision model. A "clipboard" or "second monitor" folder sent it to those, and
a "router" or "csi" folder to the network and Wi-Fi sensing tools, for text files too. Found when a test run's basetemp
was named bt-camera-fit. See docs/path-words-routing-2026-12-17.md.
"""
from __future__ import annotations

import pytest

from app.csi import csi_request
from app.intent.local_files import outside_paths
from app.intent.router import IntentRouter
from app.network import network_request
from app.session import SessionState

#: Folder names that took a picture's description somewhere else before 2026-12-17.
STEERING_FOLDERS = ["Camera Roll", "camera", "webcam", "Webcam Captures", "My Camera Pictures", "look at me", "see me",
                    "can you see", "what am I showing you", "look through the lens", "camera on", "ip camera",
                    "clipboard", "copied image", "second monitor", "monitor 2", "router", "Old router photos", "csi"]
#: Ways of asking about a named picture that reach the vision model when its folder is called "holiday".
ASKING = ["Describe the image {p}. What is in it?", 'Describe the image "{p}". What is in it?', "What does {p} show?",
          "Look at {p} and tell me what is in it", 'Describe the picture "{p}" in one sentence']


def _picture(root, *folders, name="IMG_0001.png"):
    path = root.joinpath(*folders, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n")
    return path


def _route(text):
    return IntentRouter(None).route(text, SessionState())


def test_a_picture_in_the_windows_camera_roll_goes_to_the_vision_model(tmp_path):
    for folder in ("Camera Roll", "holiday"):
        picture = _picture(tmp_path, "Users", "Sam", "Pictures", folder)
        for text in (f"Describe the image {picture}. What is in it?", f'Describe the image "{picture}". What is in it?'):
            routed = _route(text)
            assert routed.entities.get("modality") == "vision", (text, routed)
            assert routed.entities.get("image_path") == str(picture)


@pytest.mark.parametrize("folder", STEERING_FOLDERS)
def test_what_a_folder_is_called_never_chooses_where_a_picture_goes(tmp_path, folder):
    picture = _picture(tmp_path, folder)
    for form in ASKING:
        routed = _route(form.format(p=picture))
        assert routed.entities.get("modality") == "vision", (form, routed)
        assert routed.entities.get("image_path") == str(picture)


@pytest.mark.parametrize("name", ["camera.png", "webcam shot.png", "photo from the webcam today.png", "clipboard.png",
                                  "watch me.png", "look at me.png"])
def test_what_a_picture_file_is_called_never_chooses_where_it_goes(tmp_path, name):
    picture = _picture(tmp_path, "holiday", name=name)
    for form in ASKING:
        assert _route(form.format(p=picture)).entities.get("image_path") == str(picture), form


def test_the_camera_and_the_other_devices_still_answer_when_asked(tmp_path):
    for text in ("what does the camera see", "describe the camera view", "look at me", "can you see me?",
                 "turn on the camera", "watch me", "what am I holding?", "is the webcam working?"):
        assert _route(text).entities.get("modality") == "camera", text
    assert _route("describe the camera view").entities.get("observation")
    # A device word outside the path still counts.
    picture = _picture(tmp_path, "holiday")
    assert _route(f"What does the camera see? Compare it with {picture}").entities.get("modality") == "camera"
    assert _route(f"Look at me and then describe {picture}").entities.get("modality") == "camera"
    assert _route("what's in my clipboard?").entities.get("modality") == "clipboard"
    assert _route("take a screenshot of the second monitor").entities.get("modality") == "display"
    assert _route("check my router").entities.get("modality") == "network"
    assert _route("is csi connected?").entities.get("modality") == "csi"


def test_a_text_file_in_a_router_or_csi_folder_is_read_not_the_device(tmp_path):
    for folder in ("router", "Old router photos", "csi"):
        notes = tmp_path / folder / "notes.txt"
        notes.parent.mkdir(parents=True)
        notes.write_text("a few words\n", encoding="utf-8")
        for text in (f"Read {notes}", f"Show me {notes}", f'Read "{notes}" aloud'):
            assert network_request(text) is None and csi_request(text) is None, text
            assert _route(text).entities.get("modality") not in {"network", "csi"}, text
    assert network_request("check my router") == {"tool": "network_router", "arguments": {}}
    assert csi_request("is csi connected?") == {"tool": "csi_status", "arguments": {}}
    # The arguments still come from the whole message: the recording to replay is a path.
    recording = tmp_path / "rec.csv"
    assert csi_request(f"connect csi from the file {recording}") == {
        "tool": "csi_connect", "arguments": {"kind": "file", "path": str(recording)}}


def test_a_path_is_one_word_not_nothing():
    assert outside_paths(r"Describe the image D:\Pictures\Old Camera Photos\IMG 7.png. What is in it?") == (
        "Describe the image FILE. What is in it?")
    assert outside_paths(r'Describe "D:\Pictures\My Camera Roll\IMG 7.png" please') == "Describe FILE please"
    assert outside_paths("Describe 'photos/My Camera Pictures/x.png' please") == "Describe FILE please"
    assert outside_paths(r"Open \\nas\Old Camera Photos\x.png now") == "Open FILE now"
    assert outside_paths("watch https://example.com/webcam/live") == "watch FILE"
    # Words outside the path stay, and so does a quotation that is not a path.
    assert outside_paths(r"What does the camera see? Save it to D:\shots\now.png") == (
        "What does the camera see? Save it to FILE")
    assert outside_paths('Say "look at me" twice') == 'Say "look at me" twice'
    # Words joined by a slash are words, and so is a command: they were never paths.
    assert outside_paths("is my router/modem ok? and/or 24/7, /camera status") == (
        "is my router/modem ok? and/or 24/7, /camera status")
    assert _route("is my router/modem working?").entities.get("modality") == "network"
    assert _route("turn on the camera/webcam").entities.get("modality") == "camera"
    # Left out altogether, a path would turn "watch this <clip>" into "watch this", which asks for the camera.
    assert IntentRouter.WATCH.search(outside_paths(r'Watch this "D:\clips\my clip.mp4"')) is None
    assert IntentRouter.WATCH.search(outside_paths("Watch this!"))


def test_the_planner_describes_a_picture_from_a_router_folder(tmp_path):
    from app.agent.planner import Planner
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path / "permissions"))
    for name in ("describe_image", "camera_status", "camera_observe", "clipboard_status", "display_status",
                 "network_router", "network_devices", "csi_status", "csi_scan", "sensing_status", "read_file"):
        registry.register(name, name, {"type": "object", "properties": {}, "additionalProperties": True}, "low",
                          "filesystem_read", lambda **kwargs: {"ok": True})
    for folder in ("router", "csi", "Camera Roll"):
        picture = _picture(tmp_path, folder)
        intent = _route(f"Describe the image {picture}. What is in it?")
        steps = Planner(registry, model=None)._deterministic_plan(intent.goal, intent)
        assert [(step.tool, step.arguments.get("path")) for step in steps] == [("describe_image", str(picture))], folder
