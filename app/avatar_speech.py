"""The link from the voice that is speaking to the face that is shown: mouth cues timed to the real audio.

The voice (app/voice/tts.py) hands each sentence's audio to `ANIMATION.prepare` just after making it and calls
`start` when the sentence begins to play. Nothing here ever holds speech up:

* `prepare` returns at once with a first mouth track made from the sound itself (app/avatar/visemes.py,
  a few milliseconds), and starts Rhubarb Lip Sync (MIT, a local program) on the same audio in the background;
* Rhubarb's track replaces the first one as soon as it is ready, usually before the sentence starts to play
  (measured: 0.74 s for 7.3 s of speech, while the sentence before it is still being spoken).

Only while the face is on screen (`touch`, renewed by the face view) is any of this done. No microphone audio is
used, Rhubarb's phonetic mode needs no transcript, and the temporary audio file is deleted as soon as it is read.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import tempfile
import threading
import time
import wave
from dataclasses import dataclass, field
from pathlib import Path

from app.avatar.visemes import NAMES, MouthTrack, cues_from_audio, merge_tracks
from app import concurrency

ROOT = Path(__file__).resolve().parents[1]
RHUBARB = ROOT / "data/tools/rhubarb/Rhubarb-Lip-Sync-1.14.0-Windows/rhubarb.exe"
#: Seconds the face counts as watched after its last `touch`.
WATCH_SECONDS = 4.0
#: Rhubarb runs at most this many sentences at once.
ALIGNERS = 2


def parse_cues(payload: dict, duration: float) -> MouthTrack:
    """Rhubarb's JSON as a mouth track; anything out of order or unknown is refused, not guessed at."""
    cues, end = [], 0.0
    for cue in payload.get("mouthCues", []):
        start, stop = float(cue["start"]), float(cue["end"])
        shape = str(cue["value"])
        if not (math.isfinite(start) and math.isfinite(stop) and end <= start + 1e-6 and start < stop <= duration + .1):
            raise ValueError("Invalid mouth-cue timing")
        if shape not in NAMES:
            raise ValueError("Unknown mouth shape")
        cues.append((start, stop, shape))
        end = stop
    if not cues:
        raise ValueError("No mouth cues returned")
    return MouthTrack(tuple(cues), duration, "rhubarb")


@dataclass
class PreparedSpeech:
    """The mouth track of one sentence. `track` is swapped for Rhubarb's when that arrives."""

    track: MouthTrack | None = None
    duration: float = 0.0
    error: str = ""
    aligned: threading.Event = field(default_factory=threading.Event, repr=False)
    #: The face for what this sentence says (app/avatar/library.cue_for_text), or None for an ordinary one.
    expression: tuple[str, float] | None = None

    @property
    def cues(self) -> tuple:
        return self.track.cues if self.track else ()


class SpeechAnimation:
    def __init__(self, clock=time.monotonic, executable: Path = RHUBARB, run=subprocess.run):
        self.clock, self.executable, self._run = clock, Path(executable), run
        self._lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(ALIGNERS)
        self._view_until = 0.0
        self._prepared = PreparedSpeech()
        self._started = 0.0
        self._playing = False

    # ------------------------------------------------------------------ the face view says it is on screen

    def touch(self) -> None:
        with self._lock:
            self._view_until = self.clock() + WATCH_SECONDS

    def watched(self) -> bool:
        with self._lock:
            return bool(self._view_until) and self.clock() <= self._view_until

    # ------------------------------------------------------------------ the voice

    def prepare(self, samples, rate: int, text: str = "") -> PreparedSpeech | None:
        """A mouth track for one sentence's audio, ready at once; None while no face is on screen."""
        if not self.watched():
            return None
        try:
            import numpy as np

            mono = np.asarray(samples, dtype=np.float32)
            if mono.ndim > 1:
                mono = mono.mean(axis=1)
            if rate < 8000 or not len(mono) or not np.isfinite(mono).all():
                raise ValueError("Invalid speech audio")
        except Exception as exc:
            return PreparedSpeech(error=f"Lip sync unavailable: {type(exc).__name__}")
        prepared = PreparedSpeech(cues_from_audio(mono, rate), len(mono) / rate)
        try:
            from app.avatar.library import cue_for_text

            prepared.expression = cue_for_text(text)
        except Exception:
            prepared.expression = None
        if not self.executable.is_file():
            prepared.error = "Rhubarb is not installed; the mouth follows the loudness of the voice only"
            prepared.aligned.set()
            return prepared
        concurrency.thread(target=self._align, args=(prepared, mono, rate), name="ai-face-align", daemon=True, context=concurrency.FRESH).start()
        return prepared

    def _align(self, prepared: PreparedSpeech, mono, rate: int) -> None:
        import numpy as np

        try:
            with self._slots, tempfile.TemporaryDirectory(prefix="hayat-mouth-") as folder:
                audio = Path(folder) / "reply.wav"
                with wave.open(str(audio), "wb") as wav:
                    wav.setnchannels(1)
                    wav.setsampwidth(2)
                    wav.setframerate(rate)
                    wav.writeframes((np.clip(mono, -1, 1) * 32767).astype("<i2").tobytes())
                # Phonetic mode works for every language HAYAT speaks; no transcript leaves the voice. The cues go
                # to a file: with --quiet, Rhubarb 1.14 on Windows prints nothing at all, so the first version of
                # this link, which read standard output, never received a cue.
                cues = Path(folder) / "cues.json"
                result = self._run([str(self.executable), "-r", "phonetic", "-f", "json", "--quiet", "-o", str(cues),
                                    str(audio)], capture_output=True, text=True, encoding="utf-8",
                                   timeout=max(3.0, 1.5 * prepared.duration),
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
                if result.returncode:
                    raise RuntimeError("Rhubarb could not align this sentence")
                text = cues.read_text(encoding="utf-8") if cues.is_file() else result.stdout
                sound = prepared.track
                aligned = parse_cues(json.loads(text), prepared.duration)
                # Rhubarb's shapes, shut wherever the sound pauses (it left the mouth open in a third of them)
                prepared.track = merge_tracks(aligned, sound) if sound is not None else aligned
        except Exception as exc:
            prepared.error = f"Rhubarb unavailable for this sentence ({type(exc).__name__}); loudness used instead"
        finally:
            prepared.aligned.set()

    def start(self, prepared: PreparedSpeech | None, *, offset: float = 0.0) -> None:
        with self._lock:
            self._prepared = prepared or PreparedSpeech()
            self._started = self.clock() + max(0.0, offset)
            self._playing = bool(prepared and prepared.track and prepared.track.cues)
            started, duration = self._started, self._prepared.duration
        # The face for what this sentence says, for exactly as long as it is spoken (app/avatar/director.py).
        from app.avatar.director import DIRECTOR

        name, intensity = (prepared.expression if prepared is not None and prepared.expression else (None, 0.0))
        DIRECTOR.speech_face(name, intensity, start=started, end=started + duration + 0.3)

    def stop(self) -> None:
        with self._lock:
            self._playing = False
            self._prepared = PreparedSpeech()
        from app.avatar.director import DIRECTOR

        DIRECTOR.speech_face(None)

    # ------------------------------------------------------------------ the face

    def current(self) -> tuple[MouthTrack | None, float, bool]:
        """The sentence's mouth track, seconds since its sound started (negative before), and whether it plays."""
        with self._lock:
            prepared, started, playing = self._prepared, self._started, self._playing
        elapsed = self.clock() - started
        return prepared.track, elapsed, playing and elapsed < prepared.duration + 0.25

    def snapshot(self) -> dict:
        track, elapsed, playing = self.current()
        with self._lock:
            error = self._prepared.error
        shape, remaining = "X", 0.0
        if playing and track:
            for start, end, value in track.cues:
                if start <= elapsed < end:
                    shape, remaining = value, end - elapsed
                    break
        return {"shape": shape, "remaining": remaining, "playing": playing and elapsed >= 0,
                "alignment": track.source if track else "unavailable", "error": error}


ANIMATION = SpeechAnimation()
