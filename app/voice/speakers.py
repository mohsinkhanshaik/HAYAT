"""Who is speaking: the owner, someone else, or HAYAT's own voice coming back through the microphone.

The owner, 2026-11-12: "hayat should understand if I am talking to someone else, or someone else is talking to someone
else, and its own voice, and two different people talking, which to focus on, who is main, who to listen to, and
when to be silent or ignore."

A voice is turned into a voiceprint (a 512-number embedding) by WeSpeaker CAM++ (Apache-2.0, trained on VoxCeleb's
thousands of speakers), run on the CPU through the onnxruntime HAYAT already has; the audio features are Kaldi
filterbanks from torchaudio, as the model was trained on. Two recordings of the same voice score high cosine
similarity, different voices low. The owner's print is learned only when he asks ("learn my voice") and is kept on
this computer in data/memory/voiceprints.json; it is never sent anywhere and never used to identify anyone else.
"""
from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.logging import log_swallowed

_log = logging.getLogger(__name__)

MODEL = Path(__file__).resolve().parents[2] / "data" / "voices" / "speakers" / "wespeaker_en_voxceleb_CAM++.onnx"
MODEL_SHA256 = "c46fad10b5f81e1aa4a60c162714208577093655076c5450f8c469e522ec54ef"
#: Shortest stretch of speech that gives a usable voiceprint.
MIN_SECONDS = 1.0

_session = None
_session_lock = threading.Lock()


def available(model: Path = MODEL) -> bool:
    import importlib.util

    return model.is_file() and importlib.util.find_spec("torchaudio") is not None


def _model_session(model: Path = MODEL):
    global _session
    with _session_lock:
        if _session is None:
            import onnxruntime

            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = 2
            _session = onnxruntime.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
        return _session


def voiceprint(samples: Any, sample_rate: int = 16000):
    """The unit-length voiceprint of a recording, or None when it holds less than a second of sound."""
    import numpy as np

    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
    if sample_rate != 16000:
        from scipy import signal

        audio = signal.resample_poly(audio, 16000, sample_rate).astype(np.float32)
    # Only the parts with sound: silence carries no voice, and long silences pull every print toward each other.
    frame = 400
    if len(audio) >= frame:
        usable = len(audio) - len(audio) % frame
        energy = np.sqrt(np.mean(audio[:usable].reshape(-1, frame) ** 2, axis=1))
        keep = energy > max(0.004, float(np.percentile(energy, 30)) * 1.5)
        voiced = audio[:usable].reshape(-1, frame)[keep].reshape(-1)
        audio = voiced if len(voiced) >= 16000 * MIN_SECONDS else audio
    if len(audio) < 16000 * MIN_SECONDS:
        return None
    import torch
    import torchaudio

    wave = torch.from_numpy(audio * 32768.0).unsqueeze(0)  # the model was trained on 16-bit sample values
    features = torchaudio.compliance.kaldi.fbank(wave, num_mel_bins=80, frame_length=25, frame_shift=10,
                                                 dither=0.0, energy_floor=0.0, sample_frequency=16000)
    features = features - features.mean(dim=0, keepdim=True)  # per-recording mean normalisation
    embedding = _model_session().run(None, {"feats": features.unsqueeze(0).numpy().astype(np.float32)})[0][0]
    norm = float(np.linalg.norm(embedding)) or 1.0
    return (embedding / norm).astype(np.float32)


def similarity(a, b) -> float:
    import numpy as np

    if a is None or b is None:
        return 0.0
    return float(np.dot(np.asarray(a, dtype=np.float32), np.asarray(b, dtype=np.float32)))


@dataclass(frozen=True)
class Speaker:
    who: str              # "owner", "hayat", "other" or "unknown"
    score: float          # similarity to the print it matched (or to the owner's, for "other")

    @property
    def is_owner(self) -> bool:
        return self.who == "owner"


class VoicePrints:
    """The owner's voiceprint (learned when he asks) and HAYAT's own, from what it actually played."""

    #: Measured 2026-11-12 with Kokoro's voices as stand-in people, half in fan noise: the same voice scored 0.48-0.80
    #: (median 0.64), different voices median 0.17. At 0.45 every same-voice pair was accepted and 2.7% of different
    #: pairs were too; ignoring the owner is the worse mistake, so the line sits low.
    SAME = 0.45

    def __init__(self, path: Path | str | None) -> None:
        self.path = Path(path) if path else None
        self._lock = threading.Lock()
        self._own = None

    # ---------------------------------------------------------------------------------------------------- owner
    def owner(self):
        import numpy as np

        if self.path is None:
            return None
        try:
            stamp = self.path.stat().st_mtime_ns
        except OSError:
            return None
        cached = getattr(self, "_owner_cache", None)
        if cached is not None and cached[0] == stamp:
            return cached[1]
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            vector = np.asarray(data["owner"]["print"], dtype=np.float32)
            vector = vector if vector.shape == (512,) else None
        except (OSError, ValueError, KeyError, TypeError):
            vector = None
        self._owner_cache = (stamp, vector)
        return vector

    def enrolled(self) -> bool:
        return self.owner() is not None

    def learn_owner(self, prints: list) -> int:
        """Keep the average of these prints as his voice; returns how many recordings it was learned from."""
        import numpy as np

        usable = [np.asarray(p, dtype=np.float32) for p in prints if p is not None]
        if len(usable) < 2:
            raise ValueError("I need at least two clear recordings of your voice.")
        mean = np.mean(usable, axis=0)
        mean = mean / (float(np.linalg.norm(mean)) or 1.0)
        if self.path is None:
            raise ValueError("There is nowhere to keep a voiceprint on this computer.")
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"owner": {"print": [round(float(x), 6) for x in mean],
                                                       "recordings": len(usable)}}), encoding="utf-8")
        return len(usable)

    def forget_owner(self) -> bool:
        if self.path is not None and self.path.exists():
            self.path.unlink()
            return True
        return False

    # ---------------------------------------------------------------------------------------------------- own voice
    def note_own_voice(self, samples, sample_rate: int) -> None:
        """Learn HAYAT's own voice from audio it played, so its voice through the microphone is recognised."""
        try:
            print_ = voiceprint(samples, sample_rate)
        except Exception:
            log_swallowed(_log, "learning HAYAT's own voiceprint")
            return
        if print_ is not None:
            with self._lock:
                self._own = print_ if self._own is None else _blend(self._own, print_)

    # ---------------------------------------------------------------------------------------------------- reading
    def who(self, samples, sample_rate: int = 16000) -> Speaker:
        return self.read(samples, sample_rate)[0]

    def read(self, samples, sample_rate: int = 16000, focus=None) -> tuple[Speaker, Any]:
        """(who is speaking, this recording's print). Without his learned voice, the voice that last called HAYAT
        (`focus`) is the main one, and a different voice is someone else."""
        try:
            heard = voiceprint(samples, sample_rate)
        except Exception:
            log_swallowed(_log, "reading who is speaking")
            return Speaker("unknown", 0.0), None
        if heard is None:
            return Speaker("unknown", 0.0), None
        speaker = self._classify(heard)
        # A person who explicitly called HAYAT can remain the conversation's
        # speaker even when an old enrollment does not match their voice.
        # Owner-only mode must omit focus; a conversational match is not identity.
        if speaker.who in {"unknown", "other"} and focus is not None:
            score = similarity(heard, focus)
            speaker = Speaker("owner" if score >= self.SAME else "other", score)
        return speaker, heard

    def _classify(self, heard) -> Speaker:
        own = similarity(heard, self._own)
        owner = self.owner()
        mine = similarity(heard, owner)
        if self._own is not None and own >= self.SAME and own > mine:
            return Speaker("hayat", own)
        if owner is None:
            return Speaker("unknown", 0.0)
        return Speaker("owner", mine) if mine >= self.SAME else Speaker("other", mine)

    def same_voice(self, samples, sample_rate: int, reference) -> tuple[bool, Any]:
        """Whether this is the voice of `reference` (a print); returns (same, this recording's print)."""
        try:
            heard = voiceprint(samples, sample_rate)
        except Exception:
            log_swallowed(_log, "comparing two voices")
            return True, None
        if heard is None or reference is None:
            return True, heard  # too short to tell: do not shut him out
        return similarity(heard, reference) >= self.SAME, heard


def _blend(old, new, weight: float = 0.3):
    import numpy as np

    mixed = (1 - weight) * np.asarray(old) + weight * np.asarray(new)
    return (mixed / (float(np.linalg.norm(mixed)) or 1.0)).astype(np.float32)
