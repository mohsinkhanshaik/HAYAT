"""A file named by its path is that file (2026-12-17).

Found while fixing words inside a path (tests/test_router_path_words_2026_12_17.py):

- "What is in D:\\...\\IMG_0001.png?", "Describe <path>" and "What do you see in <path>?" were a look through a public
  camera with the path as its id: a drive letter and colon passed for a camera id ("cameras_nyc:abc").
- With a space in the path, "What is in <path>?" opened the picture or the text file in the reverse-engineering engine,
  and so did "Analyze <path>" and "Inspect <path>" with no space.
- Behind both, "What is in <picture>?" was a folder to list, and "What can you see in <picture>?" the live camera.
- "Summarize D:\\...\\chrome\\notes.txt" went to the browser, a "notepad" or "WhatsApp Images" folder to coding, and a
  "Google" folder to a web search: the action reader read the paths.
"""
from __future__ import annotations

import pytest

from app.intelligence.camera_eyes import look_request
from app.intent.router import IntentRouter
from app.reverse_engineer import reverse_engineer_request
from app.session import SessionState

ASKING = ["What is in {p}?", 'What is in "{p}"?', "Describe {p}", "What do you see in {p}?", "What can you see in {p}?",
          "Analyze {p}", "Inspect {p}", "What's inside {p}?"]
NOT_THE_FILE = {"public_intelligence", "reverse_engineer", "camera"}


def _route(text):
    return IntentRouter(None).route(text, SessionState())


def _files(root):
    root.mkdir(parents=True)
    picture, notes = root / "IMG_0001.png", root / "notes.txt"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n")
    notes.write_text("a few words\n", encoding="utf-8")
    return picture, notes


@pytest.mark.parametrize("folder", ["holiday", "Saved Pictures"])
def test_a_named_picture_or_text_file_is_read_as_that_file(tmp_path, folder):
    picture, notes = _files(tmp_path / folder)
    for form in ASKING:
        routed = _route(form.format(p=picture))
        assert routed.entities.get("modality") == "vision", (form, routed)
        assert routed.entities.get("image_path") == str(picture)
        routed = _route(form.format(p=notes))
        assert routed.entities.get("modality") not in NOT_THE_FILE, (form, routed)
        assert routed.entities.get("file_operation") == "read" or routed.entities.get("read_only"), (form, routed)


@pytest.mark.parametrize("folder", ["holiday", "Saved Pictures"])
def test_a_named_folder_is_listed_not_opened_as_a_program(tmp_path, folder):
    _files(tmp_path / folder)
    for form in ("What is in {p}?", "What's inside {p}?", "Inspect {p}"):
        routed = _route(form.format(p=tmp_path / folder))
        assert routed.entities.get("modality") not in NOT_THE_FILE, (form, routed)
        assert routed.entities.get("file_operation") == "list" or routed.entities.get("read_only"), (form, routed)


def test_cameras_events_and_programs_keep_their_routes():
    assert look_request("what do you see on camera cameras_nyc:abc")["arguments"] == {"event_id": "cameras_nyc:abc"}
    assert look_request("look at makkah live")["arguments"] == {"event_id": "livestreams:makkah"}
    assert look_request(r"what is in D:\Pictures\IMG_0001.png") is None
    assert look_request("describe C:/Pictures/IMG_0001.png") is None
    opened = {"tool": "reverse_engineer_act", "arguments": {"tool": "open_binary", "arguments": {"path": None}}}
    for text, path in ((r"what is in C:\tools\thing.exe", r"C:\tools\thing.exe"), ("what is inside app.asar", "app.asar"),
                       (r"inspect C:\x\driver.sys", r"C:\x\driver.sys"), (r"analyze the binary D:\x\thing", r"D:\x\thing"),
                       (r"reverse engineer D:\x\photo.png", r"D:\x\photo.png"), ("decompile /opt/app/bin", "/opt/app/bin")):
        opened["arguments"]["arguments"]["path"] = path
        assert reverse_engineer_request(text) == opened, text
    for text in (r"what is in D:\x\photo.png", r"What's inside D:\Old Stuff\notes.txt?", r"analyze D:\x\report.pdf",
                 r"inspect D:\x\song.mp3"):
        assert reverse_engineer_request(text) is None, text
    assert reverse_engineer_request("what's inside https://y.io/bundle.js")["tool"] == "reverse_engineer_link"
    assert _route(r"what is in C:\tools\thing.exe").entities.get("modality") == "reverse_engineer"
    assert _route("what do you see on camera cameras_nyc:abc").entities.get("modality") == "public_intelligence"


def test_seeing_a_named_picture_is_not_the_live_camera(tmp_path):
    picture, _ = _files(tmp_path / "holiday")
    for text in (f"What can you see in {picture}?", f"Look at {picture}. Can you see a cat?"):
        assert _route(text).entities.get("image_path") == str(picture), text
    for text in ("what can you see?", "can you see me?", f"Look at me, then compare with {picture}"):
        assert _route(text).entities.get("modality") == "camera", text


@pytest.mark.parametrize("folder", ["chrome", "notepad", "WhatsApp Images", "Telegram Desktop", "spotify", "github",
                                    "Google"])
def test_an_application_named_only_in_a_path_leaves_file_work_alone(tmp_path, folder):
    _, notes = _files(tmp_path / folder)
    for form in ("Summarize {p}", "Count the words in {p}", 'Read "{p}" aloud',
                 "Analyze {p} and save a summary to {q}", "Write hello into {q}"):
        routed = _route(form.format(p=notes, q=notes.with_name("summary.txt")))
        assert "application" not in routed.entities and routed.intent.value == "ACTION", (form, routed)
        assert routed.classification_source == "local_work" or routed.entities.get("file_operation") == "read"


def test_applications_named_outside_a_path_or_by_their_own_file_still_open():
    assert _route("open notes.txt in notepad").entities.get("application") == "notepad"
    assert _route("open chrome").entities.get("application") == "chrome"
    for text in (r"open C:\Apps\chrome.exe", r"open C:\Program Files\Google\Chrome\Application\chrome.exe"):
        assert _route(text).entities.get("application") == "chrome", text


def test_the_planner_reads_a_named_file_as_that_file(tmp_path):
    from app.agent.planner import Planner
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path / "permissions"))
    for name in ("describe_image", "read_file", "list_folder", "intelligence_camera_look", "reverse_engineer_act",
                 "camera_status", "camera_observe"):
        registry.register(name, name, {"type": "object", "properties": {}, "additionalProperties": True}, "low",
                          "filesystem_read", lambda **kwargs: {"ok": True})
    picture, notes = _files(tmp_path / "holiday")
    for text, tool in ((f"What is in {picture}?", "describe_image"), (f"Describe {picture}", "describe_image"),
                       (f"What can you see in {picture}?", "describe_image"), (f"What is in {notes}?", "read_file")):
        intent = _route(text)
        steps = Planner(registry, model=None)._deterministic_plan(intent.goal, intent)
        assert steps and steps[0].tool == tool, (text, steps)
