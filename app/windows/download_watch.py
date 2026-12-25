"""Says when a download is finished.

"When a download finishes, tell me" stood in HAYAT's own list of examples, and nothing could do it (catalog check, 2026-12-22).

A browser writes an unfinished download under a name of its own (.crdownload, .part) next to where the finished file will be. While
the owner waits for one, and only then, this looks at the Downloads folder every few seconds. It reads names and sizes, never what is
in a file.
"""
from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app import concurrency

TOOL_NAMES = ("tell_when_downloaded",)
UNFINISHED = (".crdownload", ".part", ".partial", ".download", ".opdownload", ".aria2", ".!ut", ".!qb", ".fdmdownload", ".tmp")
EVERY_SECONDS, LONGEST_HOURS = 3.0, 12


def unfinished(name: str) -> bool:
    return name.casefold().endswith(UNFINISHED)


class DownloadWatch:
    """One waiting thread while the owner waits for a download, none otherwise."""

    def __init__(self, folder: Callable[[], Path], *, say: Callable[[dict[str, Any], str], None] | None = None, chime: Callable[[], None] | None = None,
                 every: float = EVERY_SECONDS, hours: float = LONGEST_HOURS, in_background: bool = True) -> None:
        self.folder, self.say, self.chime = folder, say, chime
        self.every, self.hours, self.in_background = every, hours, in_background
        self._lock, self._stop = threading.Lock(), threading.Event()
        self._thread: threading.Thread | None = None
        self._words, self._each, self._ends = "", False, 0.0
        self._known: dict[str, tuple[int, float]] = {}
        self._sizes: dict[str, int] = {}
        self._running: set[str] = set()
        self._missing = 0

    def _list(self) -> dict[str, tuple[int, float]]:
        found = {}
        try:
            for path in self.folder().iterdir():
                try:
                    if path.is_file():
                        details = path.stat()
                        found[path.name] = (details.st_size, details.st_mtime)
                except OSError:
                    continue
        except OSError:
            return {}
        return found

    @property
    def waiting(self) -> bool:
        return bool(self._ends)

    def start(self, words: str = "", each: bool = False) -> dict[str, Any]:
        """Begins to wait. ``words`` is what the owner wants to be reminded of then; ``each`` says every download until told to stop."""
        folder = self.folder()
        if not folder.is_dir():
            raise FileNotFoundError(f"There is no Downloads folder at {folder}.")
        now = self._list()
        with self._lock:
            self._words, self._each, self._ends = " ".join(str(words or "").split())[:200], bool(each), time.monotonic() + self.hours * 3600
            self._running = {name for name in now if unfinished(name)}
            # A browser keeps a place for the finished file: it is not one that was there before.
            self._known = {name: details for name, details in now.items() if not unfinished(name) and details[0] and not self._beside(name, now)}
            self._sizes, self._missing = {}, 0
            if self.in_background and (self._thread is None or not self._thread.is_alive()):
                self._stop.clear()
                self._thread = concurrency.thread(target=self._loop, name="hayat-download-watch", daemon=True, context=concurrency.FRESH)
                self._thread.start()
        return {"download_watch": True, "watching": True, "folder": str(folder), "running": len(self._running), "each": self._each, "words": self._words, "hours": self.hours}

    def stop(self) -> dict[str, Any]:
        """Ends the waiting."""
        with self._lock:
            was, self._ends = bool(self._ends), 0.0
        self._stop.set()
        return {"download_watch": True, "watching": False, "was_watching": was}

    close = stop

    @staticmethod
    def _beside(name: str, now: dict[str, Any]) -> bool:
        """Whether an unfinished twin of this name lies next to it (Firefox keeps "report.pdf" empty beside "report.pdf.part")."""
        return any(other.casefold().startswith(name.casefold()) and unfinished(other) for other in now if other != name)

    def look(self) -> list[str]:
        """One look at the folder. Returns what was said."""
        now, texts = self._list(), []
        with self._lock:
            if not self._ends:
                return []
            fresh = {name: details for name, details in now.items() if not unfinished(name) and details[0] and self._known.get(name) != details and not self._beside(name, now)}
            done = [name for name, (size, _when) in fresh.items() if self._sizes.get(name) == size]        # the same size twice: nothing writes to it any more
            self._sizes = {name: size for name, (size, _when) in fresh.items()}
            running = {name for name in now if unfinished(name)}
            for name in done:
                self._known[name] = now[name]
                texts.append(self._finished(name, now[name][0], len(running)))
            gone = self._running - running
            self._running = running if done or not gone else self._running
            if gone and not fresh and not running:
                self._missing += 1
                if self._missing >= 2 and not done:                          # two looks later there is still nothing new
                    texts.append("The download stopped before it was finished: nothing new is in your Downloads folder.")
                    self._running, self._missing = set(), 0
            else:
                self._missing = 0
            if texts and not self._each:
                self._ends = 0.0
            elif not texts and time.monotonic() > self._ends:
                texts.append(f"No download has finished in the last {self.hours:g} hours, so I stopped watching for one.")
                self._ends = 0.0
        for text in texts:
            self._announce(text)
        return texts

    def _finished(self, name: str, size: int, others: int) -> str:
        from app.windows.find_files import size_words

        text = f"Your download is finished: {name} ({size_words(size)}), in your Downloads folder."
        if self._words:
            text += f" You wanted to be reminded: {self._words}."
        if others and not self._each:
            text += f" {others} more {'is' if others == 1 else 'are'} still running; say “tell me about every download” to hear of each."
        return text

    def _announce(self, text: str) -> None:
        import logging

        from app.logging import log_swallowed

        for act in (self.chime, (lambda: self.say({"id": "download", "kind": "download"}, text)) if self.say else None):
            if act is not None:
                try:
                    act()
                except Exception:
                    log_swallowed(logging.getLogger(__name__), "saying that a download is finished")

    def _loop(self) -> None:
        while not self._stop.wait(self.every):
            self.look()
            if not self._ends:
                return


# ---------------------------------------------------------------------- what is asked
_LEAD = r"^(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:(?:ok(?:ay)?|so|and|now|please|hey)[\s,]+)*(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?)?(?:please\s+)?"
_TELL = r"(?:tell|let|notify|alert|warn|ping|inform|remind)\s+me(?:\s+know)?"
_DOWN = r"(?:(?:the|my|this|that|a|any|an|each|every|all|all\s+my|all\s+the|the\s+next)\s+)*(?:file\s+|[\w.-]+\s+)?downloads?"
_DONE = r"(?:is\s+|are\s+|has\s+|have\s+)?(?:all\s+)?(?:finish(?:es|ed)?|done|complete(?:s|d)?|ready|end(?:s|ed)?|over|through|there)"
_ASKS = (re.compile(_LEAD + _TELL + r"(?:\s+to\s+(?P<todo>.{3,150}?))?\s+(?:when|once|as\s+soon\s+as|after|if)\s+(?P<what>" + _DOWN + r")\s+" + _DONE + r"(?:\s+(?:please|then|thanks))*\s*[?.!]*$", re.I),
         re.compile(_LEAD + r"(?:when|once|as\s+soon\s+as|after|if)\s+(?P<what>" + _DOWN + r")\s+" + _DONE + r"[\s,]+(?:please\s+|then\s+)?" + _TELL + r"(?:\s+to\s+(?P<todo>.{3,150}?))?(?:\s+(?:please|then|thanks))*\s*[?.!]*$", re.I),
         re.compile(_LEAD + r"(?:tell\s+me\s+about|announce|watch(?:\s+for)?)\s+(?P<what>(?:every|each|all(?:\s+my)?|my|the)\s+downloads?)(?:\s+(?:please|then|thanks))*\s*[?.!]*$", re.I))
_STOPS = re.compile(_LEAD + r"(?:stop|don'?t|do\s+not|cancel|quit|end)\s+(?:watching|telling\s+me\s+about|announcing|watch(?:ing)?\s+for|the\s+watch\s+(?:for|on)|tell\s+me\s+about)\s+(?:for\s+)?(?:(?:my|the|any|every|each|all)\s+)*downloads?(?:\s+watch)?(?:\s+(?:please|then|thanks))*\s*[?.!]*$", re.I)


def download_request(text: str) -> dict[str, Any] | None:
    """The tool's arguments for "tell me when the download is finished", or None."""
    value = " ".join(str(text or "").split())
    if _STOPS.match(value):
        return {"stop": True}
    for pattern in _ASKS:
        if match := pattern.match(value):
            parts = match.groupdict()
            return {**({"words": parts["todo"].strip()} if parts.get("todo") else {}), **({"each": True} if re.search(r"(?i)\b(?:each|every|all|downloads)\b", match["what"]) else {})}
    return None


def report_lines(value: dict[str, Any]) -> str:
    if not value.get("watching"):
        return "I stopped watching for downloads." if value.get("was_watching") else "I wasn't watching for a download."
    running = value["running"]
    head = f"{running} download{'s are' if running != 1 else ' is'} running now. " if running else "No download is running in your Downloads folder right now. "
    when = "when each one is finished" if value["each"] else "when it's finished" if running == 1 else "when the next one is finished"
    return f"{head}I'll tell you here, aloud and with a chime, {when}" + (f", and remind you: {value['words']}" if value["words"] else "") + f". I look for up to {value['hours']:g} hours while HAYAT runs; “stop watching for downloads” ends it."


def register_download_watch_tools(registry: Any, watch: DownloadWatch) -> None:
    # Not a reading tool, though it only reads the folder: starting and ending a watch are things done, and "stop watching for downloads"
    # would otherwise be answered with "I only looked".
    def tell_when_downloaded(words: str = "", each: bool = False, stop: bool = False) -> dict[str, Any]:
        return watch.stop() if stop else watch.start(words, each)

    registry.register("tell_when_downloaded", "Tell the owner when the browser's download is finished: watches the names and sizes in the Downloads folder for up to 12 hours and says it in the chat, aloud and with a chime. "
                      "words: what to remind of then; each: every download, not only the next; stop: end the watching.",
                      {"type": "object", "properties": {"words": {"type": "string", "maxLength": 200}, "each": {"type": "boolean"}, "stop": {"type": "boolean"}}, "additionalProperties": False}, "low", "filesystem_write_project", tell_when_downloaded)
