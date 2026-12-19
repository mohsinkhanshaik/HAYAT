"""Isolated libVLC audio player for one radio stream (2026-12-19): no picture, no other address.

Reads one JSON request ({"url": ..., "volume": ...}) on stdin, plays that stream, and writes its state and the
stream's "now playing" title as JSON lines on stdout. "stop" on stdin, or the end of stdin, stops it. A stream that
cannot be opened or ends is tried again a few times with growing pauses, then given up with an error line.
"""
from __future__ import annotations

import json
import sys
import threading
import time
from urllib.parse import urlsplit


def emit(**event) -> None:
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def main() -> int:
    request = json.loads(sys.stdin.readline(8000) or "{}")
    url = str(request.get("url") or "")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        emit(state="error", error="Only a public http or https stream can be played.")
        return 2
    from app.video_player_worker import load_vlc
    vlc = load_vlc()
    instance = vlc.Instance("--quiet", "--no-video", "--no-media-library")
    player = instance.media_player_new()
    stop = threading.Event()

    def commands() -> None:
        for line in iter(sys.stdin.readline, ""):
            if line.strip() == "stop":
                break
        stop.set()  # "stop", or HAYAT closed its end

    from app import concurrency
    concurrency.thread(target=commands, name='hayat-radio-commands', daemon=True, context=concurrency.FRESH).start()

    def start() -> object:
        media = instance.media_new_location(url)
        media.add_option(":network-caching=3000")
        media.add_option(":http-reconnect")
        media.add_option(":no-video")
        player.set_media(media)
        player.audio_set_volume(max(0, min(100, int(request.get("volume", 70)))))
        player.play()
        return media

    media, attempts, last = start(), 0, None
    names = {vlc.State.Opening: "opening", vlc.State.Buffering: "buffering", vlc.State.Playing: "playing",
             vlc.State.Paused: "paused", vlc.State.Stopped: "stopped", vlc.State.Ended: "ended", vlc.State.Error: "error"}
    while not stop.wait(1.0):
        state = names.get(player.get_state(), "opening")
        now = media.get_meta(vlc.Meta.NowPlaying) or ""
        if state in ("ended", "error"):
            attempts += 1
            if attempts > 4:
                emit(state="error", error="The stream could not be played (it ended or did not answer).")
                break
            emit(state="buffering", now_playing=now)
            time.sleep(min(30, 2 ** attempts))
            media = start()
            continue
        if state == "playing":
            attempts = 0
        if (state, now) != last:
            emit(state=state, now_playing=now)
            last = (state, now)
    player.stop()
    emit(state="stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
