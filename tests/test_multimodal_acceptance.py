"""Opt in with HAYAT_MULTIMODAL_ACCEPTANCE=1. Saves real GUI and generated pixels for inspection."""
import json
import os
from pathlib import Path
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_MULTIMODAL_ACCEPTANCE") != "1", reason="real desktop and GPU acceptance")
OUT = Path(".test-runs/resume-audit-20261119/live").resolve()


def test_real_face_window_and_commands(monkeypatch):
    import tkinter as tk
    from PIL import ImageTk
    from app.gui import HayatGUI
    from app.gui_face import FaceView
    from app.runtime import build_runtime
    from app.avatar.director import DIRECTOR
    from app.avatar.library import BY_NAME

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HAYAT_FACE_IN_TESTS", "1")
    rt = build_runtime(use_model=False, start_background_services=False)
    root = tk.Tk()
    view = FaceView(root, HayatGUI, size=(400, 380))
    view.pack()
    def pump(until, timeout=30):
        end = time.monotonic() + timeout
        while not until() and time.monotonic() < end:
            root.update()
            time.sleep(.008)
        assert until(), view.error
    evidence = []
    try:
        pump(lambda: view._shown > 3)
        ImageTk.getimage(view._photo).save(OUT / "00-neutral.png")
        with ThreadPoolExecutor(1) as pool:
            for idx, (words, expected) in enumerate([("Smile", "Happy"), ("More", "Happy"), ("Show your teeth", "Toothy smile"),
                                                    ("Stop smiling", None), ("Look surprised", "Surprised"),
                                                    ("Talk while smiling", "Happy")], 1):
                start = time.monotonic()
                task = pool.submit(rt.assistant.handle, words, "gui")
                pump(task.done, 90)
                reply = task.result()
                latency = time.monotonic() - start
                frames = view._shown
                pump(lambda: view._shown >= frames + 12)
                held = DIRECTOR.state()["held"]
                evidence.append(dict(command=words, controller=held, seconds=latency, shown=view._shown,
                                     draw_ms=view.draw_ms, response=reply.display_response))
                (OUT / "face.json").write_text(json.dumps(evidence, indent=2), encoding="utf8")
                ImageTk.getimage(view._photo).save(OUT / f"{idx:02}-{words}.png")
                assert (held[0] if held else None) == expected and reply.complete, evidence[-1]
        assert evidence[1]["controller"][1] > evidence[0]["controller"][1]
        assert len(BY_NAME) == rt.state.summary()["avatar"]["expression_count"]
    finally:
        DIRECTOR.release()
        view.close()
        root.destroy()
        rt.close()


def test_real_image_sequence_and_edit(monkeypatch):
    from app.runtime import build_runtime
    from PIL import Image
    import app.models.diffusion as diff
    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(diff, "IMAGE_ROOT", OUT / "images")
    monkeypatch.setattr(diff, "IMAGE_MANIFEST", OUT / "images" / "manifest.jsonl")
    rt = build_runtime(use_model=False, start_background_services=False)
    try:
        result = rt.assistant.handle("Generate quick two images of a red lighthouse on a rocky coast: first in daylight; then at sunset")
        print(result.display_response)
        rows = result.outcome.history[-1]["result"]["output"]["outputs"]
        assert result.complete and len(rows) == len({r["path"] for r in rows}) == 2
        for row in rows:
            with Image.open(row["path"]) as img:
                img.load()
        assert rows[1]["reference"] == rows[0]["path"]
        edit = rt.assistant.handle("Edit this image: the same lighthouse under a dark blue night sky")
        print(edit.display_response)
        edited = edit.outcome.history[-1]["result"]["output"]["outputs"]
        assert edit.complete and edited[0]["reference"] == rows[1]["path"]
        (OUT / "images.json").write_text(json.dumps(rows + edited, indent=2), encoding="utf8")
    finally:
        rt.close()


def test_desktop_composer_displays_expression_and_image(monkeypatch):
    import ctypes
    from PIL import ImageGrab
    from app.avatar.director import DIRECTOR
    from app.gui import HayatGUI
    from app.runtime import build_runtime
    import app.models.diffusion as diffusion

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HAYAT_FACE_IN_TESTS", "1")
    monkeypatch.setattr(diffusion, "IMAGE_ROOT", OUT / "images")
    monkeypatch.setattr(diffusion, "IMAGE_MANIFEST", OUT / "images" / "manifest.jsonl")
    runtime = build_runtime(use_model=False, start_background_services=False)
    runtime.voice.config["enabled"] = False
    gui = HayatGUI(runtime)

    def wait_for(predicate, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            gui.root.update()
            if predicate():
                return
            time.sleep(.01)
        pytest.fail(gui.chat.get("1.0", "end")[-1500:])

    def capture(window, filename):
        if os.name == "nt":
            hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
            ImageGrab.grab(window=hwnd or window.winfo_id()).save(OUT / filename)

    try:
        gui.root.update()
        revision = DIRECTOR.state()["revision"]
        gui.input.insert("1.0", "Show your teeth")
        gui.send()
        def displayed():
            state = DIRECTOR.state()
            return (gui._working_since is None and state["revision"] > revision and state["displayed"]
                    and state["displayed"][0] == state["revision"])
        wait_for(displayed, 45)
        assert DIRECTOR.state()["held"][0] == "Toothy smile"
        wait_for(lambda: "Held Toothy smile" in gui.chat.get("1.0", "end"), 10)
        face_window = getattr(gui, "_face_window", None)
        capture(face_window or gui.root, "desktop-expression.png")
        rendered_before = face_window.view._shown if face_window else gui.face_view._shown
        generation_started = time.monotonic()
        gui.input.insert("1.0", "Generate quick two images of a yellow tulip: first in a garden; then in a vase")
        gui.send()
        wait_for(lambda: gui._working_since is None and len(gui._inline_images) >= 2, 180)
        generation_seconds = time.monotonic() - generation_started
        view = face_window.view if face_window else gui.face_view
        displayed_frames = view._shown - rendered_before
        assert displayed_frames > 5
        (OUT / "desktop-load.json").write_text(json.dumps({
            "generation_wall_seconds": generation_seconds, "displayed_frames": displayed_frames,
            "displayed_fps": displayed_frames / generation_seconds, "median_draw_ms": view.draw_ms,
        }, indent=2), encoding="utf8")
        capture(gui.root, "desktop-image-delivery.png")
    finally:
        DIRECTOR.release()
        gui.close()
        runtime.close()


def test_desktop_camera_displays_real_publisher_pixels():
    from PIL import ImageTk
    from app.gui import HayatGUI
    from app.runtime import build_runtime

    OUT.mkdir(parents=True, exist_ok=True)
    runtime = build_runtime(use_model=False, start_background_services=False, safe_mode=True)
    runtime.voice.config["enabled"] = False
    gui = HayatGUI(runtime)
    try:
        gui.root.update()
        gui.input.insert("1.0", "Play a public camera in London")
        gui.send()
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            gui.root.update()
            card = next((card for card in gui._video_cards.values()
                         if card.camera and card._photo is not None), None)
            if card:
                ImageTk.getimage(card._photo).save(OUT / "desktop-camera-frame.png")
                assert card.camera["feed"] == "cameras_london"
                break
            time.sleep(.025)
        else:
            pytest.fail(gui.chat.get("1.0", "end")[-1500:])
    finally:
        gui.close()
        runtime.close()
