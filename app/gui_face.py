"""HAYAT's face in the main window: a live, lip-synced head-and-shoulders view you can interact with.

`FaceView` shows frames that a worker thread draws (app/avatar/renderer.py, on the graphics chip the brain does not
use) from poses the animator makes (app/avatar/animation.py) out of what is really happening: her voice and its
mouth track, the microphone, whether a request is being worked on, the mood read in the conversation, and the
person in front of her:

* move the pointer over her face and her eyes, and a little her head, follow it;
* click her and she notices you (an eyebrow flash and a smile);
* drag to turn her head (it eases back when you let go);
* double-click to talk to her (the same push-to-talk as the voice controls, with the same checks);
* scroll to frame her closer or wider.

It costs nothing while it cannot be seen: folded, scrolled out of the right column, or the window minimised, the
worker stops drawing and sleeps. While she is quiet it draws 15 frames a second, while she speaks or follows the
pointer 30. The worker never touches Tk; it leaves the newest frame in a slot that the view picks up on Tk's own
thread.

`FaceWindow` is the same face, larger, in a window of its own.
"""
from __future__ import annotations

import logging
import math
import os
import sys
import threading
from collections import deque
import time
import tkinter as tk
from typing import Any

from app.logging import log_swallowed
from app import concurrency

_log = logging.getLogger(__name__)

BUILD_HINT = "Her face has not been built on this computer yet.\nRun: python scripts/build_avatar.py"


def build_hint() -> str:
    """Why there is no face, in the window: which of the build's parts this computer lacks and where her photos go.
    "Run: python scripts/build_avatar.py" alone left out that the build needs photos and tools first, and a public
    installation has neither."""
    from app.avatar.asset import REFERENCES, build_needs

    try:
        missing = [name for name, present in build_needs().items() if not present]
    except Exception:
        log_swallowed(_log, "checking what building the face needs")
        return BUILD_HINT
    lines = ["Her face has not been built on this computer yet."]
    if "reference photos" in missing:
        lines.append(f"Put her photos in {REFERENCES}: front.jpg (relaxed, lips closed, looking at the camera) and "
                     "any three-quarter or side views.")
    tools = [name for name in missing if name != "reference photos"]
    if tools:
        lines.append("The build also needs: " + ", ".join(tools) + ". docs/avatar-2026-11-14.md says where each "
                     "comes from.")
    lines.append("Then build it (about a minute; nothing is sent anywhere): .venv\\Scripts\\python.exe "
                 "scripts\\build_avatar.py")
    return "\n\n".join(lines)
HINT = "Move the pointer: she follows it · click: she notices you · drag: turn her head · double-click: talk · scroll: zoom"
#: How far a drag across the whole picture turns her head (radians), and the closest and widest framings.
DRAG_YAW, DRAG_PITCH = 10 * math.pi / 180, 7 * math.pi / 180
CLOSEST, WIDEST = 0.8, 0.3


def frame_rate(lively: bool, present: bool, chosen_fps: int, quiet_fps: int, away_fps: int) -> int:
    """Frames a second for the next frame: the owner's chosen rate while something happens on the face, the quiet rate
    while someone is there, and a slow rate while nobody is (2026-12-19: idle, with the window shown but not in front,
    painting the face was most of HAYAT's idle CPU, 7-44% of a core against 0.1% with the face switched off)."""
    if lively:
        return max(15, min(60, int(chosen_fps or 30)))
    return quiet_fps if present else away_fps


def seconds_since_input() -> float:
    """Seconds since the keyboard or mouse was last used anywhere on this computer (Windows' GetLastInputInfo); 0.0
    where that cannot be read, so an unknown never slows the face down."""
    if sys.platform != "win32":
        return 0.0
    try:
        import ctypes
        from ctypes import wintypes

        class LastInput(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        info = LastInput(ctypes.sizeof(LastInput), 0)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0
    except (AttributeError, OSError):
        return 0.0


class FaceView(tk.Frame):
    FPS_ACTIVE, FPS_QUIET = 30, 15
    #: Quiet, and no HAYAT window in front, no pointer over the face for a minute, nobody talking, nothing in progress.
    FPS_AWAY = 4
    PRESENT_SECONDS = 60.0

    def __init__(self, parent: tk.Misc, palette: Any, gui: Any = None, size: tuple[int, int] = (372, 300),
                 face_share: float = 0.5, renderer_factory=None) -> None:
        super().__init__(parent, bg=palette.PANEL)
        self.palette, self.gui = palette, gui
        self.size = (int(size[0]), int(size[1]))
        self.face_share = self._share_drawn = float(face_share)
        self._factory = renderer_factory
        # A label without a picture measures width and height in characters, not pixels (the first version was
        # 4,608 pixels tall while it showed a message), so it sits in a frame of the exact size instead.
        self.holder = tk.Frame(self, bg=palette.PANEL, width=self.size[0], height=self.size[1])
        self.holder.pack_propagate(False)
        self.holder.pack()
        self.picture = tk.Label(self.holder, bg=palette.PANEL, bd=0, highlightthickness=0, cursor="hand2")
        self.picture.pack(fill="both", expand=True)
        self.caption = tk.Label(self, text="", bg=palette.PANEL, fg=palette.MUTED, font=("Segoe UI", 8), anchor="w")
        self.caption.pack(fill="x", pady=(4, 0))
        self._photo = None
        self._lock = threading.Lock()
        self._frame: tuple[bytes, tuple[int, int], int | None] | None = None
        self._shown = 0
        self._active = False
        self._closed = threading.Event()
        self._wake = threading.Event()
        self._worker: threading.Thread | None = None
        self.error = ""
        self._paint_failure = None
        self.info: dict[str, str] = {}
        self.frames_drawn = 0
        self.draw_ms = 0.0
        self._state = ""
        # what the viewer is doing, written on Tk's thread, read by the worker
        self.pointer: tuple[float, float] | None = None
        self.pointer_moved = -1e9
        self.poked_at = self.done_at = -1e9
        self.turn = (0.0, 0.0)
        self._press: tuple[int, int] | None = None
        self._dragged = False
        self._eyes = (0.5, 0.42)                   # where her eyes are in the picture (fractions), once known
        self._was_working = False
        self._present = True                        # written on Tk's thread (see present()), read by the worker
        for sequence, handler in (("<Motion>", self._on_motion), ("<Leave>", self._on_leave),
                                  ("<ButtonPress-1>", self._on_press), ("<B1-Motion>", self._on_drag),
                                  ("<ButtonRelease-1>", self._on_release), ("<Double-Button-1>", self._on_double),
                                  ("<MouseWheel>", self._on_wheel)):
            self.picture.bind(sequence, handler, add="+")
        self.bind("<Destroy>", self._on_destroy, add="+")
        self.after(200, self._tick)

    # ------------------------------------------------------------------ the viewer (Tk's thread)

    def look_at(self) -> tuple[float, float] | None:
        """The pointer relative to her eyes, -1..1 (x to the viewer's right, y up), while it is over her."""
        if self.pointer is None:
            return None
        width, height = self.size
        x, y = self.pointer
        ex, ey = self._eyes[0] * width, self._eyes[1] * height
        return (max(-1.0, min(1.0, (x - ex) / (0.6 * width))), max(-1.0, min(1.0, (ey - y) / (0.6 * height))))

    def _on_motion(self, event: Any) -> None:
        self.pointer, self.pointer_moved = (float(event.x), float(event.y)), time.monotonic()

    def _on_leave(self, _event: Any) -> None:
        self.pointer = None

    def _on_press(self, event: Any) -> None:
        self._press, self._dragged = (event.x, event.y), False
        self.poked_at = time.monotonic()

    def _on_drag(self, event: Any) -> None:
        if self._press is None:
            return
        dx, dy = event.x - self._press[0], event.y - self._press[1]
        if abs(dx) + abs(dy) > 4:
            self._dragged = True
        width, height = self.size
        self.turn = (max(-1.0, min(1.0, dx / (0.5 * width))) * DRAG_YAW,
                     max(-1.0, min(1.0, dy / (0.5 * height))) * DRAG_PITCH)
        self._on_motion(event)

    def _on_release(self, _event: Any) -> None:
        self._press, self.turn = None, (0.0, 0.0)

    def _on_double(self, _event: Any) -> str:
        request = getattr(self.gui, "_request_voice", None)
        if callable(request):
            request("push_to_talk")
            self.caption.configure(text="listening: talk to her")
        return "break"

    def _on_wheel(self, event: Any) -> str:
        step = 0.05 if event.delta > 0 else -0.05
        self.face_share = max(WIDEST, min(CLOSEST, self.face_share + step))
        self._wake.set()
        return "break"

    # ------------------------------------------------------------------ on Tk's thread

    def visible(self) -> bool:
        try:
            return bool(self.winfo_viewable()) and self.winfo_toplevel().state() != "iconic"
        except tk.TclError:
            return False

    def present(self) -> bool:
        """Is someone likely watching: the pointer was over the face within a minute, or a HAYAT window has the keyboard
        focus and the keyboard or mouse was used within a minute. Focus alone is not enough: a window left in front by
        someone who walked away kept the face at its quiet rate (the real start of 2026-12-19). Unknown counts as
        present, so an error never slows the face down."""
        if time.monotonic() - self.pointer_moved < self.PRESENT_SECONDS:
            return True
        try:
            focused = self.focus_displayof() is not None
        except (KeyError, tk.TclError):  # Tk's focus lookup fails on some popups
            return True
        return focused and seconds_since_input() < self.PRESENT_SECONDS

    def _tick(self) -> None:
        if self._closed.is_set():
            return
        try:
            self._active = self.visible()
            if self._active:
                self._present = self.present()
                from app.avatar_speech import ANIMATION

                ANIMATION.touch()
                working = getattr(self.gui, "_working_since", None) is not None
                if self._was_working and not working:
                    self.done_at = time.monotonic()              # a request just finished: a small nod
                self._was_working = working
                self._ensure_worker()
                self._wake.set()
            self._show_newest()
        except tk.TclError:
            return
        except Exception:
            log_swallowed(_log, "updating the face view", level=logging.WARNING)
        self.after(33 if self._active else 400, self._tick)

    def _ensure_worker(self) -> None:
        if self._worker is not None or self.error:
            return
        if os.environ.get("HAYAT_DISABLE_FACE") == "1":
            self.error = "The face is switched off (HAYAT_DISABLE_FACE=1)."
            return
        if (self._factory is None and os.environ.get("PYTEST_CURRENT_TEST")
                and os.environ.get("HAYAT_FACE_IN_TESTS") != "1"):
            # GUI tests build the whole window many times; the real face has its own tests.
            self.error = "The face is not drawn during tests."
            return
        self._worker = concurrency.thread(target=self._run, name="ai-face", daemon=True, context=concurrency.FRESH)
        self._worker.start()

    def _show_newest(self) -> None:
        with self._lock:
            frame, self._frame = self._frame, None
        if frame is None and self.error and self._photo is None:
            self.picture.configure(text=self.error, fg=self.palette.MUTED, wraplength=self.size[0] - 20,
                                   justify="center", font=("Segoe UI", 9))
            return
        if frame is None:
            return
        from PIL import Image, ImageTk

        data, size, revision = frame
        try:
            image = Image.frombuffer("RGB", size, data, "raw", "RGB", 0, 1)
            if self._photo is None or (self._photo.width(), self._photo.height()) != size:
                photo = ImageTk.PhotoImage(image, master=self)
                self.picture.configure(image=photo, text="")
                self._photo = photo
            else:
                self._photo.paste(image)
        except (ValueError, tk.TclError, OSError) as exc:
            if self._paint_failure is None:
                record = self._record_render_failure(exc, stage="avatar_display", revision=revision)
                if record is not None:
                    self._paint_failure = (revision, record)
            self.error = "The desktop face could not display a frame."
            return
        self._shown += 1
        self.error = ""
        if self._active and self._factory is None and revision is not None:
            from app.avatar.director import DIRECTOR
            from app.execution import execution_scope

            context = DIRECTOR.request_context(revision)
            receipt = DIRECTOR.displayed(revision, data)
            runtime = getattr(self.gui, "runtime", None)
            events = getattr(runtime, "events", None)
            pending, self._paint_failure = self._paint_failure, None
            if receipt and events is not None:
                try:
                    with execution_scope(context=context):
                        events.publish("AVATAR_FRAME_DISPLAYED", "avatar", {"revision": revision, "pixel_sha256": receipt[1]})
                        if pending and pending[0] == revision:
                            runtime.failures.record_recovery(pending[1], verified=True,
                                                             evidence="Tk painted the requested avatar revision.")
                except Exception:
                    log_swallowed(_log, "recording a displayed avatar frame")
        if self._shown % 15 == 1 and not self.caption.cget("text").startswith("listening"):
            self.caption.configure(text=self._state)
        elif self._shown % 90 == 0:
            self.caption.configure(text=self._state)

    def _on_destroy(self, event: Any) -> None:
        if event.widget is self:
            self.close()

    def close(self) -> None:
        self._closed.set()
        self._wake.set()

    # ------------------------------------------------------------------ on the worker's thread

    def _make(self):
        """(renderer, animator, asset or None) for this view."""
        if self._factory is not None:
            renderer, animator = self._factory(self.size, self.face_share)
            return renderer, animator, None
        from app.avatar.animation import FaceAnimator
        from app.avatar.asset import FaceAsset, available
        from app.avatar.renderer import FaceRenderer, face_crop

        if not available():
            raise FileNotFoundError(build_hint())
        asset = FaceAsset.load()
        renderer = FaceRenderer(asset, self.size, crop=face_crop(asset, self.size, self.face_share))
        return renderer, FaceAnimator(asset.channel_names), asset

    def _frame_on(self, renderer, asset) -> None:
        """Re-frame for the current zoom, and note where her eyes are in the picture."""
        if asset is not None and abs(self.face_share - self._share_drawn) > 1e-6:
            from app.avatar.renderer import face_crop

            renderer.resize(self.size, face_crop(asset, self.size, self.face_share))
            self._share_drawn = self.face_share
        crop = getattr(renderer, "crop", None)
        if asset is not None and crop:
            x0, y0, x1, y1 = crop
            ex, ey = asset.meta.get("eyes_at", (0.5, 0.4))
            self._eyes = ((ex - x0) / (x1 - x0), (ey - y0) / (y1 - y0))

    def cue(self):
        """What is going on now, from HAYAT's own state and the viewer's pointer."""
        from app.avatar.animation import Cue
        from app.avatar_speech import ANIMATION

        track, elapsed, playing = ANIMATION.current()
        level = hearing = 0.0
        voice = getattr(getattr(self.gui, "runtime", None), "voice", None)
        if voice is not None:
            try:
                levels = voice.levels()
                level, hearing = float(levels.get("output", 0.0)), float(levels.get("input", 0.0))
            except Exception:
                log_swallowed(_log, "reading the voice levels for the face")
        mood = "neutral"
        try:
            from app.voice.expression import RECENT

            mood = RECENT.current().name
        except Exception:
            log_swallowed(_log, "reading the mood for the face")
        thinking = getattr(self.gui, "_working_since", None) is not None
        speaking = bool(playing and elapsed >= -0.1)
        from app.avatar.director import DIRECTOR

        return Cue(speaking=speaking, level=level, track=track if speaking else None, elapsed=elapsed,
                   hearing=hearing, thinking=thinking and not speaking, mood=mood, look_at=self.look_at(),
                   turn=self.turn, poked_at=self.poked_at, done_at=self.done_at, direction=DIRECTOR.state())

    def _run(self) -> None:
        try:
            renderer, animator, asset = self._make()
        except Exception as exc:
            self.error = "The desktop face could not start."
            self._record_render_failure(exc, stage="avatar_start")
            log_swallowed(_log, "starting the face renderer", level=logging.WARNING)
            return
        self.info = dict(getattr(renderer, "info", {}) or {})
        recent: deque[float] = deque(maxlen=60)
        drawing_revision = None
        try:
            while not self._closed.is_set():
                if not self._active:
                    self._wake.wait(1.0)
                    self._wake.clear()
                    continue
                started = time.perf_counter()
                self._frame_on(renderer, asset)
                cue = self.cue()
                drawing_revision = cue.direction.get("revision")
                now = time.monotonic()
                pose = animator.pose(now, cue)
                data = renderer.render(pose)
                direction = cue.direction
                # The first blend can be virtually identical to the previous
                # face. Give the animation time to move before acknowledging.
                revision = direction.get("revision", 0) if now - direction.get("changed_at", 0) >= .09 else None
                with self._lock:
                    self._frame = (data, tuple(renderer.size), revision)
                self.frames_drawn += 1
                spent = time.perf_counter() - started
                recent.append(1000 * spent)
                self.draw_ms = sorted(recent)[len(recent) // 2]          # the median of the last 60 frames
                self._state = ("speaking" if cue.speaking else "thinking" if cue.thinking
                               else "listening" if cue.hearing > 0.12 else "here") + (
                    f" · lips: {cue.track.source}" if cue.speaking and cue.track is not None else "") + (
                    f" · {self.info.get('renderer', 'graphics')} · {self.draw_ms:.1f} ms a frame")
                lively = cue.speaking or self._press is not None or now - self.pointer_moved < 1.5 \
                    or now - self.poked_at < 1.5 or now - self.done_at < 1.5 or bool(direction.get("held")) \
                    or any(now - start < 4.0 for *_rest, start in direction.get("gestures", ()))
                active_fps = int((direction.get("settings") or {}).get("fps", self.FPS_ACTIVE) or self.FPS_ACTIVE)
                # Someone talking near the microphone, or a request in progress, counts as present.
                present = self._present or cue.hearing > 0.12 or cue.thinking
                fps = frame_rate(lively, present, active_fps, self.FPS_QUIET, self.FPS_AWAY)
                self._closed.wait(max(0.0, 1.0 / fps - spent))
        except Exception as exc:
            self.error = "The desktop face stopped drawing."
            self._record_render_failure(exc, stage="avatar_render", revision=drawing_revision)
            log_swallowed(_log, "drawing the face", level=logging.WARNING)
        finally:
            try:
                renderer.close()
            except Exception:
                log_swallowed(_log, "closing the face renderer")

    def _record_render_failure(self, exc: Exception, *, stage: str, revision: int | None = None):
        from app.avatar.director import DIRECTOR
        from app.execution import execution_scope

        failures = getattr(getattr(self.gui, "runtime", None), "failures", None)
        if failures is None:
            return
        context = DIRECTOR.request_context(revision, pending_only=True)
        try:
            with execution_scope(context=context):
                return failures.from_exception(exc, stage=stage, service="desktop_avatar")
        except Exception:
            log_swallowed(_log, "recording an avatar frame failure")


class FaceWindow(tk.Toplevel):
    """HAYAT's face, larger, in a window of its own."""

    def __init__(self, gui: Any) -> None:
        super().__init__(gui.root)
        self.withdraw()
        self.gui, self.palette = gui, type(gui)
        self.title("HAYAT")
        self.configure(bg=gui.BLACK)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _event: (self.close(), "break")[1])
        self.view = FaceView(self, self.palette, gui, size=(560, 640), face_share=0.42)
        self.view.configure(bg=gui.BLACK)
        self.view.pack(padx=12, pady=(12, 4))
        tk.Label(self, text=HINT, bg=gui.BLACK, fg=self.palette.MUTED, font=("Segoe UI", 8), wraplength=560,
                 justify="center").pack(padx=12, pady=(0, 4))
        opener = getattr(gui, "_open_face_library", None)
        if callable(opener):
            from tkinter import ttk

            ttk.Button(self, text="Expressions…", style="Hayat.TButton", command=opener).pack(pady=(0, 10))
        from app.avatar.asset import available

        if not available():
            from tkinter import ttk

            # No face yet: the folder her photos go in, made if it is missing (nothing else is changed).
            self.photos_button = ttk.Button(self, text="Open photo folder", style="Hayat.TButton",
                                            command=self.open_photo_folder)
            self.photos_button.pack(pady=(0, 10))
        try:
            from app.gui_icons import apply_icons
            from app.gui_windows import place_over

            apply_icons(self, self.palette)
            place_over(self, gui.root, (584, 730))
        except Exception:
            log_swallowed(_log, "placing the face window")
        self.deiconify()
        self.lift()

    def open_photo_folder(self) -> None:
        import os

        from app.avatar.asset import REFERENCES

        REFERENCES.mkdir(parents=True, exist_ok=True)
        os.startfile(str(REFERENCES))  # Explorer, on the folder only

    def close(self) -> None:
        self.view.close()
        self.destroy()
