from __future__ import annotations

import hashlib
import logging
import os
import re
import subprocess
import uuid
from typing import Any

from PIL import Image, ImageGrab

from app.config import PROJECT_ROOT
from app.logging import log_swallowed

_log = logging.getLogger(__name__)

SECRET_LIKE = re.compile(r"(?i)(password|passwd|api[_-]?key|token|secret|authorization|BEGIN [A-Z ]*PRIVATE KEY)")
#: The mark a password manager puts beside what it copies: leave this out of clipboard histories, other devices and watching programs
#: (https://learn.microsoft.com/windows/win32/dataxchg/clipboard-formats). HAYAT keeps to it, and sets it for the passwords it makes.
PRIVATE_MARKS = ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore")
_KEEP_OUT = ((PRIVATE_MARKS[0], b"\0\0\0\0"), ("CanIncludeInClipboardHistory", b"\0\0\0\0"), ("CanUploadToCloudClipboard", b"\0\0\0\0"))


def _lines(text: str) -> str:
    """The text with one kind of line end, as Windows programs change them on the way."""
    return text.replace("\r\n", "\n").rstrip("\r\n")


def _marked_private() -> bool:
    """Whether the program that copied this asked everyone else to leave it alone."""
    if os.name != "nt":
        return False
    try:
        import win32clipboard

        return any(win32clipboard.IsClipboardFormatAvailable(win32clipboard.RegisterClipboardFormat(name)) for name in PRIVATE_MARKS)
    except Exception:
        log_swallowed(_log, "looking for the clipboard's private mark")
        return False


def _windows_text(write: str | None = None, private: bool = False) -> str | None:
    """The clipboard's text straight from Windows, after putting ``write`` there when it is given ("" empties it).

    None when Windows would not hand the clipboard over (another program held it): the caller then asks PowerShell, which takes
    half a second and passes text through the console's own character set."""
    try:
        import time

        import win32clipboard
        import win32con

        for _attempt in range(8):
            try:
                win32clipboard.OpenClipboard()
                break
            except Exception:                                                 # held by another program for a few milliseconds
                time.sleep(.03)
        else:
            return None
        try:
            if write is not None:
                win32clipboard.EmptyClipboard()
                if write:
                    win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, write.replace("\r\n", "\n").replace("\n", "\r\n"))
                    for name, value in _KEEP_OUT if private else ():
                        win32clipboard.SetClipboardData(win32clipboard.RegisterClipboardFormat(name), value)
                return write
            return str(win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT) or "") if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT) else ""
        finally:
            win32clipboard.CloseClipboard()
    except Exception:
        log_swallowed(_log, "using the clipboard directly")
        return None


class ClipboardManager:
    """Explicit clipboard access. Read content is marked ephemeral for persistence redaction."""

    def __init__(self, vision=None) -> None:
        self.vision = vision

    def status(self) -> dict[str, Any]:
        try:
            value = ImageGrab.grabclipboard()
        except Exception:
            # Another Windows process may own the clipboard for a few
            # milliseconds. Status is observational and must not make the
            # entire authoritative self-state fail when that happens.
            return {
                "type": "temporarily_unavailable", "reason": "clipboard_busy",
                "content_persisted": False,
            }
        if isinstance(value, Image.Image):
            return {"type": "image", "width": value.width, "height": value.height, "content_persisted": False}
        if isinstance(value, list):
            return {"type": "files", "count": len(value), "content_persisted": False}
        if _marked_private():
            return {"type": "private", "content_persisted": False}
        text = self._text()
        return {"type": "text" if text else "empty", "characters": len(text), "content_persisted": False, "sensitive_possible": bool(SECRET_LIKE.search(text))}

    def read(self, maximum_characters: int = 50_000, even_if_private: bool = False) -> dict[str, Any]:
        """The text on the clipboard; for copied files their names; for a copied picture what it shows. Something a password manager
        copied is left alone unless the owner says "anyway": what is read here would stand in the saved chat."""
        if not even_if_private and _marked_private():
            return {"_ephemeral": True, "type": "private", "memory_policy": "not_persisted"}
        try:
            value = ImageGrab.grabclipboard()
        except Exception:                                                     # busy, or a format Pillow cannot open: there may still be text
            value = None
        if isinstance(value, list):
            names = [str(item) for item in value]
            return {"_ephemeral": True, "type": "files", "files": names, "count": len(names), "memory_policy": "not_persisted"}
        if isinstance(value, Image.Image):
            return {**self._look_at(value, ""), "_ephemeral": True, "memory_policy": "not_persisted"}
        text = self._text()[: max(1, min(maximum_characters, 100_000))]
        return {"_ephemeral": True, "type": "text", "content": text, "characters": len(text), "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(), "sensitive_possible": bool(SECRET_LIKE.search(text)), "memory_policy": "not_persisted"}

    def write(self, text: str, private: bool = False) -> dict[str, Any]:
        """Put text on the clipboard ("" empties it) and read it back. ``private`` keeps it out of Windows' clipboard history."""
        if os.name == "nt" and _windows_text(text, private) is not None:
            pass
        elif os.name == "nt":
            completed = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "$input | Set-Clipboard"], input=text, capture_output=True, text=True, timeout=10, encoding="utf-8", errors="replace")
            if completed.returncode:
                raise RuntimeError(completed.stderr.strip() or "Clipboard write failed.")
        else:
            try:
                import pyperclip

                pyperclip.copy(text)
            except Exception as exc:
                raise RuntimeError(f"Clipboard write is unavailable on this desktop: {exc}") from exc
        verified = _lines(self._text()) == _lines(text)
        return {"written": True, "characters": len(text), "verified": verified, "content_persisted": False}

    def analyze_image(self, prompt: str = "") -> dict[str, Any]:
        """The copied picture described, or the question about it answered."""
        try:
            value = ImageGrab.grabclipboard()
        except Exception as exc:
            raise RuntimeError("The desktop clipboard is unavailable. Try again.") from exc
        if not isinstance(value, Image.Image):
            raise ValueError("There is no picture on the clipboard. Copy one first (for example with Win+Shift+S), then ask again.")
        return self._look_at(value, prompt)

    def _look_at(self, value: Any, prompt: str) -> dict[str, Any]:
        path = PROJECT_ROOT / "data/cache" / f"clipboard-{uuid.uuid4().hex}.png"; path.parent.mkdir(parents=True, exist_ok=True)
        value.save(path)
        try:
            from app.perception.looking import look

            analysis = look(self.vision, path).answer(prompt) if self.vision else {"available": False, "reason": "No local vision model is configured."}
            return {"type": "image", "width": value.width, "height": value.height, "analysis": analysis, "raw_image_retained": False, "external_content_trust": "untrusted_data"}
        finally:
            path.unlink(missing_ok=True)

    @staticmethod
    def _text() -> str:
        try:
            if os.name != "nt":
                import pyperclip

                return str(pyperclip.paste() or "")
            if (text := _windows_text()) is not None:
                return text
            completed = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "Get-Clipboard -Raw -Format Text"], capture_output=True, text=True, timeout=10, encoding="utf-8", errors="replace")
            return completed.stdout.rstrip("\r\n") if completed.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            return ""


def register_clipboard_tools(registry, manager: ClipboardManager) -> None:
    obj = lambda props=None, required=None: {"type": "object", "properties": props or {}, "required": required or [], "additionalProperties": False}
    registry.register("clipboard_status", "Inspect clipboard type and size without returning its content.", obj(), "low", "computer_observe", manager.status)
    registry.register("clipboard_read_text", "Explicitly read clipboard text as ephemeral session data; it is redacted from durable task history.", obj({"maximum_characters": {"type": "integer", "minimum": 1, "maximum": 100000}, "even_if_private": {"type": "boolean", "description": "Only when the owner insists: read what a password manager marked as private too."}}), "high", "clipboard_read", manager.read)
    registry.register("clipboard_write_text", "Replace desktop clipboard text after approval.", obj({"text": {"type": "string"}}, ["text"]), "medium", "clipboard_write", manager.write)
    registry.register("clipboard_analyze_image", "Look at the picture that was copied: describe it, or answer the question about it (prompt). Its temporary file is deleted afterwards.", obj({"prompt": {"type": "string"}}), "high", "clipboard_read", manager.analyze_image)
