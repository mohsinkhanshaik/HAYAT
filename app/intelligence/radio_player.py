"""Listening to radio: one station at a time, through an isolated libVLC process with no picture (2026-12-19).

The stream address comes from Radio Browser's community directory, so it is checked before anything plays: http or
https only, no user name or password, a public address (`PublicFetcher.validate_url` refuses private, loopback and
link-local hosts), at most 500 characters. The worker (`app/radio_player_worker.py`) checks the scheme again and
plays only that address. It reports its state and the stream's "now playing" title, and stops on a stop command, on
end of input, or when HAYAT closes.
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from typing import Any, Callable
from urllib.parse import urlsplit

from app import concurrency


def admitted(url: str, validate: Callable[[str], Any] | None = None) -> str:
    """The stream address if it may be played, else ValueError: http(s), no credentials, a public host."""
    value = str(url or "").strip()
    try:
        parts = urlsplit(value)
    except ValueError as exc:
        raise ValueError("That stream address cannot be read.") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password or len(value) > 500:
        raise ValueError("Only a public http or https stream address can be played.")
    if validate is not None:
        validate(value)  # raises for private, loopback and link-local hosts
    return value


class RadioPlayer:
    """Starts, stops and reports the radio worker. `launch` makes the process (tests pass a fake: no sound in tests)."""

    def __init__(self, launch: Callable[[], Any] | None = None, validate: Callable[[str], Any] | None = None) -> None:
        self.launch = launch or self._launch
        self.validate = validate
        self._lock = threading.Lock()
        self._process: Any = None
        self._state: dict[str, Any] = {"playing": False, "state": "stopped"}

    @staticmethod
    def _launch() -> Any:
        from app.config import PROJECT_ROOT
        return subprocess.Popen([sys.executable, "-m", "app.radio_player_worker"], cwd=str(PROJECT_ROOT),
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def _read(self, process: Any) -> None:
        for line in iter(process.stdout.readline, ""):
            try:
                event = json.loads(line)
            except ValueError:
                continue
            with self._lock:
                if process is not self._process:
                    return
                self._state.update({key: value for key, value in event.items() if key in ("state", "now_playing", "error")})
                self._state["playing"] = event.get("state") in ("opening", "buffering", "playing")
                self._state["checked_at"] = time.time()
        with self._lock:
            if process is self._process:
                self._state.update(playing=False, state="stopped" if self._state.get("state") != "error" else "error")

    def play(self, station: dict[str, Any], volume: int = 70) -> dict[str, Any]:
        url = admitted(station.get("stream", ""), self.validate)
        self.stop()
        from app.video_player_worker import native_player_available
        if not native_player_available():
            raise ValueError("Listening needs libVLC. On Windows run python scripts/setup_video_player.py and restart HAYAT.")
        process = self.launch()
        with self._lock:
            self._process = process
            self._state = {"playing": True, "state": "opening", "station": station.get("name", ""), "id": station.get("id", ""),
                           "started_at": time.time()}
        process.stdin.write(json.dumps({"url": url, "volume": max(0, min(100, int(volume)))}) + "\n")
        process.stdin.flush()
        concurrency.thread(target=self._read, args=(process,), name="hayat-radio-status", daemon=True,
                           context=concurrency.FRESH).start()
        return self.status()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            process, self._process = self._process, None
            station = self._state.get("station", "")
            self._state = {"playing": False, "state": "stopped"}
        if process is not None:
            try:
                process.stdin.write("stop\n")
                process.stdin.flush()
            except (OSError, ValueError):
                pass
            try:
                process.wait(timeout=3)
            except Exception:
                process.kill()
            return {"stopped": station or "the radio", **self.status()}
        return {"stopped": "", **self.status()}

    def status(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)
