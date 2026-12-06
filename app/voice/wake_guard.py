"""Was HAYAT really called, or did the recogniser write its name over a noise?

The owner, 2026-11-14: "even if I am not calling it, it still turns on or wakes up." His voice log of that night shows
why. Five recordings woke HAYAT that its recogniser scored 0.15-0.33 and labelled Norwegian or Korean; his real calls
scored 0.62-0.71. The recogniser is told HAYAT's names (hotwords and a prompt) so that it can spell them, it turns
quiet audio up to eight times louder, and when unsure it tries again with a stronger name hint: on a fan, a cough or
a television it then writes "Hayat ..." by itself. Wake mode took any transcript that started with a name.

A call is now believed only on evidence a person would accept:

- **A voice is in the recording.** Silero VAD (MIT, shipped with faster-whisper) must find speech in it, and the
  amount of text must be sayable in that much speech.
- **The recogniser was not guessing.** A confident transcript in one of his languages is taken as heard. A doubtful
  one is listened to again with no name hints at all: if that plain hearing has something that sounds like the name
  where the name was, he called; if it has nothing or other words, the name came from the hint.
- **It is not HAYAT's own voice** (app/voice/speakers.py), which the manager checks before asking.

Measured with scripts/measure_false_wakes.py; the numbers are in docs/talk-speed-wake-2026-11-12.md.
"""
from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from app.logging import log_swallowed

_log = logging.getLogger(__name__)

#: Languages the owner speaks to HAYAT in. A doubtful recording "in Norwegian" or "in Korean" is a noise.
OWNER_LANGUAGES = frozenset({"en", "hi", "ur", "ar", "te"})
_vad_lock = threading.Lock()


def speech_seconds(samples: Any, sample_rate: int = 16000) -> float:
    """Seconds of human speech in a recording, by Silero VAD; quiet audio is lifted first, as the recogniser does."""
    import numpy as np

    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
    if sample_rate != 16000 and len(audio):
        from scipy import signal

        audio = signal.resample_poly(audio, 16000, sample_rate).astype(np.float32)
    if len(audio) < 1600:
        return 0.0
    audio = audio - float(np.mean(audio))
    peak = float(np.max(np.abs(audio)))
    if 0.001 <= peak < 0.8:
        audio = np.clip(audio * min(8.0, 0.8 / peak), -1.0, 1.0)
    from faster_whisper import vad

    with _vad_lock:
        spans = vad.get_speech_timestamps(audio, vad.VadOptions(threshold=0.4, min_speech_duration_ms=120,
                                                                min_silence_duration_ms=200, speech_pad_ms=0))
    return sum(span["end"] - span["start"] for span in spans) / 16000.0


def _sound(word: str) -> tuple[str, int]:
    """(consonant key, letters): "hayat", "hyatt", "hayaat", "hi yacht" give "ht"; "jarvis" and "jervis" "jrvs".

    "hey what" keeps its w, so it is not the name; "hat" and "hot" share the key but are too short to be it.
    """
    value = re.sub(r"[^a-z]", "", word.lower()).replace("yacht", "yat")
    value = value.replace("gh", "").replace("ph", "f").replace("ck", "k").replace("th", "t")
    if not value:
        return "", 0
    rest = re.sub(r"[aeiouyh]", "", value[1:])
    return value[0] + re.sub(r"(.)\1+", r"\1", rest), len(value)


def sounds_like_a_name(plain_text: str, names: tuple[str, ...]) -> bool:
    """Whether the plain hearing has a word (or two words run together) that sounds like one of HAYAT's names near
    its start: "Hyatt, what's the time", "hi yacht", "Jervis open notepad"."""
    words = re.findall(r"[a-z']+", str(plain_text or "").lower())[:5]
    wanted = [_sound(name) for name in names if _sound(name)[0]]
    if not words or not wanted:
        return False
    candidates = [*words, *("".join(pair) for pair in zip(words, words[1:]))]
    for candidate in candidates:
        key, letters = _sound(candidate)
        if any(key == name_key and letters >= name_letters - 1 for name_key, name_letters in wanted):
            return True
    return False


@dataclass(frozen=True)
class Verdict:
    accept: bool
    reason: str
    evidence: dict[str, Any] = field(default_factory=dict)


class WakeGuard:
    """Decides whether a transcript that starts with HAYAT's name is a real call."""

    def __init__(self, config: dict | None = None, *, english: Any = None,
                 plain: Callable[[Any], Any] | None = None) -> None:
        options = dict((config or {}).get("wake_word", {}).get("guard", {}) or {})
        self.enabled = bool(options.get("enabled", True))
        #: Below this the recogniser was guessing; above `sure` it heard him.
        self.floor = float(options.get("floor", 0.22))
        self.sure = float(options.get("sure", 0.55))
        self.min_speech = float(options.get("min_speech_seconds", 0.18))
        #: Characters of text per second of speech a person can say (fast speech is about 20).
        self.max_rate = float(options.get("max_chars_per_second", 34.0))
        self.languages = frozenset(options.get("languages") or OWNER_LANGUAGES)
        self._plain = plain
        self._english = english

    def _hear_plainly(self, audio: Any) -> str:
        """The same recording heard with no name hints (None when that is not possible)."""
        if self._plain is not None:
            return str(getattr(self._plain(audio), "text", "") or "")
        if self._english is None:
            return ""
        import copy

        self._english._load()
        plain = copy.copy(self._english)
        plain.hotwords, plain.initial_prompt, plain.multi_decode = "", "", False
        return str(plain.transcribe(audio).text or "")

    def judge(self, audio: Any, result: Any, detector: Any) -> Verdict:
        if not self.enabled:
            return Verdict(True, "wake guard off")
        text = str(getattr(result, "text", "") or "")
        confidence = getattr(result, "confidence", None)
        language = str(getattr(result, "language", "") or "")
        try:
            spoken = speech_seconds(getattr(audio, "samples", []), int(getattr(audio, "sample_rate", 16000) or 16000))
        except Exception:
            log_swallowed(_log, "measuring the speech in a wake recording")
            spoken = None
        evidence: dict[str, Any] = {"speech_s": None if spoken is None else round(spoken, 2),
                                    "confidence": None if confidence is None else round(float(confidence), 2),
                                    "language": language}
        if spoken is not None:
            if spoken < self.min_speech:
                return Verdict(False, "no voice in that sound", evidence)
            if len(text) / max(spoken, 0.05) > self.max_rate:
                return Verdict(False, "more words than that much speech can hold", evidence)
        if confidence is not None and confidence < self.floor:
            return Verdict(False, "too unclear to be sure I was called", evidence)
        in_his_language = not language or language in self.languages
        if in_his_language and (confidence is None or confidence >= self.sure):
            return Verdict(True, "called by name", evidence)
        # Doubtful, or heard as a language he does not use: listen again with no name hints.
        try:
            plain = self._hear_plainly(audio)
        except Exception:
            log_swallowed(_log, "hearing a doubtful wake call again without name hints")
            return Verdict(in_his_language, "called by name (could not double-check)", evidence)
        evidence["plain"] = plain[:60]
        names = tuple(getattr(detector, "names", ()) or ("hayat", "jarvis"))
        if detector.extract_command(plain) is not None or sounds_like_a_name(plain, names):
            return Verdict(True, "called by name (heard again without hints)", evidence)
        return Verdict(False, "the name was not there when I listened again", evidence)


def hear(audio: Any, english: Any, multilingual: Any | None, *, sure: float = 0.6) -> Any:
    """English with the fast model; the multilingual one only when that model was unsure (as the voice manager)."""
    result = english.transcribe(audio)
    confident = result.text.strip() and result.confidence is not None and result.confidence >= sure
    if confident or multilingual is None:
        return result
    return multilingual.transcribe(audio)
