"""Copying to the clipboard, showing what is on it, and working on it, in chat (app/clipboard_request.py, app/perception/clipboard.py)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from app.clipboard_request import clipboard_request, copied_reply
from app.observed_reply import render

LAST = "Here you go:\n```python\nprint(1)\n```\nSee https://example.org/a. Call 020 7946 0958 or mail info@example.org."


@pytest.mark.parametrize("said, tool, argument", [
    ("Copy 'see you at 5' to the clipboard", "clipboard_write_text", "see you at 5"), ("copy see you at 5 to my clipboard", "clipboard_write_text", "see you at 5"), ("put this on my clipboard: Müller, 12 €", "clipboard_write_text", "Müller, 12 €"),
    ("copy that to my clipboard", "clipboard_write_text", LAST), ("copy your answer", "clipboard_write_text", LAST), ("copy the code to my clipboard", "clipboard_write_text", "print(1)"),
    ("copy the link to the clipboard", "clipboard_write_text", "https://example.org/a"), ("copy the phone number to my clipboard", "clipboard_write_text", "020 7946 0958"), ("copy the email to my clipboard", "clipboard_write_text", "info@example.org"),
    ("clear my clipboard", "clipboard_write_text", ""), ("what is on my clipboard?", "clipboard_read_text", None), ("what did I copy a moment ago", "clipboard_read_text", None), ("show me what I copied", "clipboard_read_text", None),
    ("clipboard status", "clipboard_status", None), ("is my clipboard empty?", "clipboard_status", None), ("how much is the total in the picture I copied?", "clipboard_analyze_image", "how much is the total in the picture?"),
    ("what does the copied image say?", "clipboard_analyze_image", "what does this image say?"),
])
def test_what_is_asked_about_the_clipboard(said, tool, argument):
    wanted = clipboard_request(said, LAST)
    assert wanted["tool"] == tool and next(iter(wanted["arguments"].values()), None) == argument and not wanted.get("work")


def test_work_on_the_copied_text_and_what_is_not_about_it():
    assert all(clipboard_request(said)["work"] for said in ("Explain what I copied", "translate what I copied into German", "summarise my clipboard", "is what I copied a scam?"))
    assert not any(clipboard_request(said) for said in ("how does the clipboard work?", "copy the file a.txt to b.txt", "copy that", "don't read my clipboard", "what is clipboard history in Windows?", "copy that, over and out"))
    assert "quotes" in clipboard_request("copy the third paragraph to my clipboard", LAST)["missing"]
    assert "no code" in clipboard_request("copy the code to my clipboard", "Hello.")["missing"] and "no reply" in clipboard_request("copy that to my clipboard", "")["missing"]


def test_what_is_said_after_copying_and_about_what_is_there():
    assert copied_reply({"said": "see you at 5"}, {"characters": 12, "verified": True}) == "Copied “see you at 5” to your clipboard."
    assert copied_reply({"said": "my last reply"}, {"characters": 1412, "verified": True}) == "Copied my last reply (1,412 characters) to your clipboard."
    assert "something else" in copied_reply({"said": "x"}, {"characters": 1, "verified": False}) and copied_reply({"said": ""}, {"characters": 0, "verified": True}) == "Your clipboard is empty now."
    status = {"content_persisted": False}
    assert render(status | {"type": "image", "width": 640, "height": 480}) == "There is a picture on your clipboard (640 × 480). Ask me what it shows."
    assert render(status | {"type": "files", "count": 1}) == "There is 1 file on your clipboard." and render(status | {"type": "empty"}) == "Your clipboard is empty."
    assert "password" in render(status | {"type": "text", "characters": 20, "sensitive_possible": True}) and "busy" not in render(status | {"type": "temporarily_unavailable"})
    ephemeral = {"memory_policy": "not_persisted"}
    assert render(ephemeral | {"type": "text", "content": "Two\nlines"}) == "On your clipboard:\nTwo\nlines" and render(ephemeral | {"type": "text", "content": ""}) == "There is no text on your clipboard."
    assert render(ephemeral | {"type": "files", "files": ["a.txt", "b.txt"]}) == "You copied 2 files:\n  - a.txt\n  - b.txt"
    assert "can't look at it: No local vision" in render({"type": "image", "width": 4, "height": 4, "raw_image_retained": False, "analysis": {"available": False, "reason": "No local vision model is configured"}})


@pytest.fixture
def chat(tmp_path, monkeypatch):
    """HAYAT without a brain, with a clipboard of its own: the owner's is never read nor changed."""
    from app.perception import clipboard
    from app.runtime import build_runtime

    held = {"text": "", "picture": None}

    def text(write=None, private=False):
        if write is not None:
            held.update(text=write, picture=None, private=private)
        return held["text"] if write is None else write

    monkeypatch.setattr(clipboard, "_windows_text", text)
    monkeypatch.setattr(clipboard, "_marked_private", lambda: bool(held.get("private")))
    monkeypatch.setattr(clipboard, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(clipboard.ImageGrab, "grabclipboard", lambda: held["picture"])
    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    asked = []
    runtime.clipboard.vision = SimpleNamespace(analyze=lambda path, prompt, shown=None, most=None: asked.append(prompt) or {"path": path, "interpretation": "WORK: the last line\nANSWER: 41.20 euros."})
    try:
        yield SimpleNamespace(say=lambda words: runtime.assistant.handle(words).response.display_text, held=held, asked=asked, runtime=runtime)
    finally:
        runtime.close()


def test_the_example_in_hayats_own_list_works_in_chat(chat):
    assert chat.say("Copy 'see you at 5' to the clipboard") == "Copied “see you at 5” to your clipboard." and chat.held["text"] == "see you at 5"
    assert chat.say("what is on my clipboard?") == "On your clipboard:\nsee you at 5"
    assert chat.say("clipboard status").startswith("There is text on your clipboard: 12 characters.")
    assert chat.say("clear my clipboard") == "Your clipboard is empty now." and chat.held["text"] == ""
    assert "Put the words in quotes" in chat.say("copy the third paragraph to my clipboard")
    chat.held["picture"] = Image.new("RGB", (400, 300), "white")
    assert chat.say("how much is the total in the picture I copied?") == "41.20 euros." and "Question: how much is the total in the picture?" in chat.asked[-1]
    chat.held["picture"] = None
    chat.held["text"] = "Hi mum, I dropped my phone, this is my new number. Can you send £900 today? I will pay you back tomorrow, please don't call."
    assert "scam" in chat.say("is what I copied a scam?").lower()


def test_what_a_password_manager_copied_is_left_alone(chat):
    """A chat is saved, and the clipboard often holds a password that was copied a minute ago."""
    chat.held.update(text="kofmut-Bivxar-pyd4em", private=True)
    for question in ("what is on my clipboard?", "clipboard status", "summarise what I copied"):
        said = chat.say(question)
        assert "kofmut" not in said and "private" in said, said
    assert chat.say("read my clipboard anyway") == "On your clipboard:\nkofmut-Bivxar-pyd4em"
    assert chat.say("Copy 'see you at 5' to the clipboard").startswith("Copied") and chat.held["private"] is False
    assert chat.say("what is on my clipboard?") == "On your clipboard:\nsee you at 5"


@pytest.mark.skipif(os.name != "nt", reason="Windows' clipboard")
def test_a_password_stays_out_of_windows_clipboard_history():
    """The marks that password managers set, and that HAYAT keeps to (in a window station of its own)."""
    script = (
        "import win32service, win32con, win32clipboard\n"
        "station = win32service.CreateWindowStation(None, 0, win32con.MAXIMUM_ALLOWED, None); station.SetProcessWindowStation()\n"
        "from app.perception.clipboard import ClipboardManager, _marked_private\n"
        "manager = ClipboardManager()\n"
        "assert manager.write('hello')['verified'] and not _marked_private() and manager.read()['content'] == 'hello'\n"
        "assert manager.write('kofmut-Bivxar-pyd4em', private=True)['verified'] and _marked_private()\n"
        "assert manager.status()['type'] == 'private' and 'content' not in manager.read() and manager.read(even_if_private=True)['content'] == 'kofmut-Bivxar-pyd4em'\n"
        "win32clipboard.OpenClipboard()\n"
        "for name in ('CanIncludeInClipboardHistory', 'CanUploadToCloudClipboard'):\n"
        "    assert win32clipboard.GetClipboardData(win32clipboard.RegisterClipboardFormat(name))[:4] == bytes(4), name\n"
        "win32clipboard.CloseClipboard()\n"
        "assert manager.write('')['characters'] == 0 and not _marked_private()\n"
        "print('fine')\n")
    done = subprocess.run([sys.executable, "-X", "utf8", "-c", script], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, encoding="utf-8", timeout=60)
    if "CreateWindowStation" in done.stderr:
        pytest.skip("this account may not make a window station")
    assert done.stdout.strip().endswith("fine"), done.stderr[-600:]


@pytest.mark.skipif(os.name != "nt", reason="Windows' clipboard")
def test_text_in_any_script_comes_back_as_it_was_put_there():
    """In a window station of its own, which has its own clipboard: the owner's is another one."""
    script = (
        "import sys, win32service, win32con\n"
        "station = win32service.CreateWindowStation(None, 0, win32con.MAXIMUM_ALLOWED, None); station.SetProcessWindowStation()\n"
        "from app.perception.clipboard import ClipboardManager, _windows_text\n"
        "manager = ClipboardManager()\n"
        "for text in ('Müller, 12 €', 'two\\nlines', 'مرحبا بالعالم'):\n"
        "    assert manager.write(text)['verified'], text\n"
        "    assert manager.read()['content'].replace('\\r\\n', '\\n') == text, text\n"
        "assert manager.write('')['characters'] == 0 and _windows_text() == ''\n"
        "print('fine')\n")
    done = subprocess.run([sys.executable, "-X", "utf8", "-c", script], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, encoding="utf-8", timeout=60)
    if "CreateWindowStation" in done.stderr:
        pytest.skip("this account may not make a window station")
    assert done.stdout.strip().endswith("fine"), done.stderr[-600:]


def test_no_test_touches_what_somebody_has_copied(shared_tk):
    """Full runs used to leave "unchanged clipboard" in the person's own clipboard (28 December 2026); tests/conftest.py gives windows one of their own."""
    import tkinter as tk

    from PIL import ImageGrab

    shared_tk.clipboard_clear()
    shared_tk.clipboard_append("only here")
    assert tk.Frame(shared_tk).clipboard_get() == "only here"
    with pytest.raises(RuntimeError, match="may not touch"):
        ImageGrab.grabclipboard()
    win32clipboard = pytest.importorskip("win32clipboard")
    with pytest.raises(RuntimeError, match="may not touch"):
        win32clipboard.OpenClipboard()
