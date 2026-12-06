"""What HAYAT's face is asked to do, shared by every view of it (the panel, the window, the expression library).

* `hold(name)` keeps an expression from the library (app/avatar/library.py) until `release()`;
* `play(name)` starts a gesture (a nod, a wink); every view plays it from the same start, so they stay in step;
* `speech_face(...)` is set by the speech link for the sentence being spoken (what she says, as a face);
* `settings` switch each autonomous behaviour on or off, and are kept in data/avatar/settings.json.

Views read `state()` once a frame; nothing here touches Tk or OpenGL.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

from app.logging import log_swallowed
from app.execution import EMPTY_CONTEXT, current_context

_log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
SETTINGS_PATH = ROOT / "data" / "avatar" / "settings.json"

#: Each autonomous behaviour, on by default, with what it does.
BEHAVIOURS = {
    "blink": "Blinking",
    "gaze": "Eye movements (small glances, looking aside while thinking)",
    "head": "Head movement (drift, nods with her speech)",
    "breath": "Breathing (shoulders)",
    "hair": "Hair motion (sway with the head, light ripple)",
    "micro": "Micro-expressions when idle (a small smile, a lip press)",
    "pointer": "Following your pointer over her face",
    "mood": "A face for the conversation's mood",
    "speech_faces": "Faces for what she is saying (an apology looks concerned)",
    "chat_faces": "Faces for typed replies",
}
DEFAULTS: dict[str, Any] = {**{key: True for key in BEHAVIOURS}, "fps": 30}
#: Gestures older than this are forgotten (the longest lasts about 3 s).
GESTURE_MEMORY = 8.0


class Director:
    def __init__(self, path: Path | str = SETTINGS_PATH, clock=time.monotonic) -> None:
        self.path, self.clock = Path(path), clock
        self._lock = threading.Lock()
        self._held: tuple[str, float, float] | None = None
        self._gestures: list[tuple[int, str, float, float]] = []
        self._speech: tuple[str, float, float, float] | None = None
        self._chat: tuple[str, float, float, float] | None = None
        self._serial = 0
        self._revision = 0
        self._changed_at = 0.0
        self._displayed = None
        self._request_context = EMPTY_CONTEXT
        self.settings: dict[str, Any] = dict(DEFAULTS)
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                self.settings.update({key: saved[key] for key in DEFAULTS if key in saved})
        except (OSError, ValueError):
            pass

    # ------------------------------------------------------------------ asking for a face

    def hold(self, name: str, intensity: float = 1.0) -> int:
        from app.avatar.library import BY_NAME

        if name not in BY_NAME:
            raise KeyError(f"No expression called {name!r}")
        with self._lock:
            self._held = (name, max(0.0, min(1.5, float(intensity))), self.clock())
            self._changed_at = self._held[2]
            self._revision += 1
            self._request_context = current_context()
            return self._revision

    def release(self) -> int:
        with self._lock:
            self._held = None
            self._changed_at = self.clock()
            self._revision += 1
            self._request_context = current_context()
            return self._revision

    def play(self, name: str, intensity: float = 1.0) -> int:
        from app.avatar.library import BY_NAME

        if name not in BY_NAME:
            raise KeyError(f"No gesture called {name!r}")
        with self._lock:
            self._serial += 1
            self._revision += 1
            self._request_context = current_context()
            now = self.clock()
            self._changed_at = now
            self._gestures = [g for g in self._gestures if now - g[3] < GESTURE_MEMORY] + [
                (self._serial, name, max(0.0, min(1.5, float(intensity))), now)]
            return self._serial

    def gesture_revision(self, serial: int) -> int | None:
        with self._lock:
            return self._revision if self._gestures and self._gestures[-1][0] == serial else None

    def express(self, name: str, intensity: float = 1.0) -> str:
        """Hold an expression or play a gesture, whichever the name is; returns which."""
        from app.avatar.library import BY_NAME

        if BY_NAME[name].kind == "gesture":
            self.play(name, intensity)
            return "played"
        self.hold(name, intensity)
        return "held"

    def speech_face(self, name: str | None, intensity: float = 0.0, *, start: float = 0.0, end: float = 0.0) -> None:
        with self._lock:
            self._speech = (name, float(intensity), float(start), float(end)) if name else None

    def chat_reply(self, text: str) -> None:
        """A short reaction to the delivered reply; it never drives speech or replaces a held expression."""
        from app.avatar.library import cue_for_text

        cue = cue_for_text(str(text or "")[:1200])
        with self._lock:
            now = self.clock()
            self._chat = (*cue, now, now + 8.0) if cue else None

    # ------------------------------------------------------------------ settings

    def set(self, key: str, value: Any, *, save: bool = True) -> None:
        if key not in DEFAULTS:
            raise KeyError(key)
        with self._lock:
            self.settings[key] = int(value) if key == "fps" else bool(value)
        if save:
            self.save()

    def save(self) -> None:
        # Tests build windows that toggle behaviours; they must never change the owner's saved choices.
        if os.environ.get("PYTEST_CURRENT_TEST") and self.path == SETTINGS_PATH:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._lock:
                text = json.dumps(self.settings, indent=1, sort_keys=True)
            self.path.write_text(text, encoding="utf-8")
        except OSError:
            log_swallowed(_log, "saving the face's behaviour settings")

    # ------------------------------------------------------------------ what views read

    def state(self) -> dict[str, Any]:
        with self._lock:
            now = self.clock()
            return {"revision": self._revision, "changed_at": self._changed_at,
                    "displayed": self._displayed, "held": self._held,
                    "gestures": tuple(g for g in self._gestures if now - g[3] < GESTURE_MEMORY),
                    "speech": self._speech, "chat": self._chat if self._chat and now <= self._chat[3] else None,
                    "settings": dict(self.settings)}

    def request_context(self, revision: int | None = None, *, pending_only: bool = False):
        with self._lock:
            if revision is not None and revision != self._revision:
                return EMPTY_CONTEXT
            if pending_only and self._displayed and self._displayed[0] == self._revision:
                return EMPTY_CONTEXT
            return self._request_context

    def displayed(self, revision: int, pixels: bytes) -> tuple[int, str, float] | None:
        """Receipt only for an actual visible Tk image after its pixel buffer was copied."""
        import hashlib
        with self._lock:
            if revision == self._revision and (self._displayed is None or self._displayed[0] != revision):
                self._displayed = (revision, hashlib.sha256(pixels).hexdigest(), self.clock())
                return self._displayed
        return None


DIRECTOR = Director()
