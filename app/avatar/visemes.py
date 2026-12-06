"""Mouth shapes for speech: what the lips do for each sound, and how one shape runs into the next.

Speech arrives as a track of mouth cues: Rhubarb Lip Sync's nine shapes with their times (app/avatar_speech.py).
Before Rhubarb has listened to a sentence, `cues_from_audio` makes a rougher track from the sound itself in a few
milliseconds, so the face moves from the first syllable and speech never waits for the face.

Each shape is a handful of expression channels (`SHAPES`). `MouthTrack.weights(t)` blends the shapes around a
moment with a short smooth window that starts a little ahead of the sound, because lips move before the sound
they make is heard (about 40 ms) and never jump from one shape to the next.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

#: Rhubarb's shapes (https://github.com/DanielSWolf/rhubarb-lip-sync#mouth-shapes) on HAYAT's channels. A name
#: without _L/_R stands for both sides.
SHAPES: dict[str, dict[str, float]] = {
    "X": {},                                                                              # at rest
    "A": {"mouthPress": 0.32, "mouthRollLower": 0.12, "mouthRollUpper": 0.08},           # M B P: lips together
    "B": {"jawOpen": 0.10, "mouthStretch": 0.22, "mouthLowerDown": 0.18, "mouthUpperUp": 0.12},   # K S T EE
    "C": {"jawOpen": 0.24, "mouthLowerDown": 0.24, "mouthUpperUp": 0.14, "mouthStretch": 0.12},   # EH AE
    "D": {"jawOpen": 0.44, "mouthLowerDown": 0.28, "mouthUpperUp": 0.16},                # AA: wide open
    "E": {"jawOpen": 0.22, "mouthFunnel": 0.34, "mouthPucker": 0.12},                    # AO ER: rounded
    "F": {"jawOpen": 0.10, "mouthPucker": 0.55, "mouthFunnel": 0.40},                    # UW OW W: puckered
    "G": {"jawOpen": 0.07, "mouthRollLower": 0.52, "mouthUpperUp": 0.22},                # F V: teeth on lip
    "H": {"jawOpen": 0.22, "mouthLowerDown": 0.14, "mouthStretch": 0.08},                # L: tongue up
}
NAMES = tuple(SHAPES)
#: Lips lead the sound by this much (seconds), and blend over a window this wide either side.
LEAD, HALF_WIDTH = 0.04, 0.075


def shape_table(channel_names: list[str]) -> np.ndarray:
    """(9, channels): each shape as channel weights, in the order of `NAMES`."""
    index = {name: i for i, name in enumerate(channel_names)}
    table = np.zeros((len(NAMES), len(channel_names)), np.float32)
    for row, shape in enumerate(NAMES):
        for name, weight in SHAPES[shape].items():
            for channel in ((name,) if name in index else (name + "_L", name + "_R")):
                if channel in index:
                    table[row, index[channel]] = weight
    return table


def _window_share(start: float, end: float, centre: float, half: float) -> float:
    """How much of a raised-cosine window around `centre` falls in [start, end] (the whole window is 1)."""
    a, b = max(start, centre - half), min(end, centre + half)
    if b <= a:
        return 0.0

    def area(u: float) -> float:            # integral of 0.5 * (1 + cos(pi u / half)) / half from -half to u
        u = u - centre
        return 0.5 * (u + half + half / math.pi * math.sin(math.pi * u / half)) / half

    return area(b) - area(a)


@dataclass(frozen=True)
class MouthTrack:
    """Mouth cues for one stretch of speech, timed from the moment its sound starts."""

    cues: tuple[tuple[float, float, str], ...]
    duration: float
    source: str = "rhubarb"

    def shares(self, t: float, lead: float = LEAD, half: float = HALF_WIDTH) -> np.ndarray:
        """How much of each shape (in `NAMES` order) the mouth shows at time t; the rest is the rest shape."""
        out = np.zeros(len(NAMES), np.float32)
        centre = t + lead
        for start, end, shape in self.cues:
            if end < centre - half:
                continue
            if start > centre + half:
                break
            out[NAMES.index(shape)] += _window_share(start, end, centre, half)
        out[0] += max(0.0, 1.0 - float(out.sum()))         # before the first cue and after the last: at rest
        return out

    def weights(self, t: float, table: np.ndarray) -> np.ndarray:
        return self.shares(t) @ table


def merge_tracks(shapes: MouthTrack, sound: MouthTrack, min_pause: float = 0.12) -> MouthTrack:
    """Rhubarb's shapes, shut wherever the sound itself pauses for `min_pause` or longer.

    Measured on HAYAT's own voice (Kokoro, 2026-11-14): Rhubarb kept the mouth open through 36% of the frames of
    real pauses; the sound-based track never does. Together: the shapes of the sounds, and silence where it is quiet.
    """
    pauses = [(start, end) for start, end, shape in sound.cues if shape == "X" and end - start >= min_pause]
    if not pauses:
        return shapes
    cues: list[tuple[float, float, str]] = []

    def add(start: float, end: float, shape: str) -> None:
        if end - start <= 1e-6:
            return
        if cues and cues[-1][2] == shape and abs(cues[-1][1] - start) < 1e-6:
            cues[-1] = (cues[-1][0], end, shape)
        else:
            cues.append((start, end, shape))

    for start, end, shape in shapes.cues:
        at = start
        for pause_start, pause_end in pauses:
            if pause_end <= at or pause_start >= end:
                continue
            add(at, max(at, pause_start), shape)
            add(max(at, pause_start), min(end, pause_end), "X")
            at = min(end, pause_end)
        add(at, end, shape)
    return MouthTrack(tuple(cues), shapes.duration, f"{shapes.source}+pauses")


def cues_from_audio(samples, rate: int, frame: float = 0.02) -> MouthTrack:
    """A rough mouth track from the sound alone, in a few milliseconds.

    Loudness decides how open the mouth is; where the sound is bright (s, t, f: energy high up) the teeth show
    (B); a dull, loud sound reads as a rounded vowel (E). Quiet stretches inside speech close the lips (A), long
    ones rest them (X). It is only the first guess: Rhubarb's track replaces it as soon as it is ready.
    """
    mono = np.asarray(samples, dtype=np.float32)
    if mono.ndim > 1:
        mono = mono.mean(axis=1)
    step = max(1, int(rate * frame))
    count = len(mono) // step
    if count == 0:
        return MouthTrack((), len(mono) / max(rate, 1), "audio")
    blocks = mono[:count * step].reshape(count, step)
    rms = np.sqrt(np.mean(blocks ** 2, axis=1) + 1e-12)
    level = np.clip((20 * np.log10(rms + 1e-9) + 50) / 32, 0, 1)        # about -50 dBFS .. -18 dBFS
    crossings = np.mean(np.abs(np.diff(np.signbit(blocks).astype(np.int8), axis=1)), axis=1)
    shapes = []
    for i in range(count):
        if level[i] < 0.08:
            shapes.append("X")
        elif crossings[i] > 0.28 and level[i] < 0.75:
            shapes.append("B")                                          # hiss: teeth together
        elif level[i] > 0.72:
            shapes.append("D" if crossings[i] > 0.06 else "E")
        elif level[i] > 0.42:
            shapes.append("C")
        else:
            shapes.append("B")
    # a short silence between sounds is a closure (lips meeting), not a rest
    for i in range(1, count - 1):
        if shapes[i] == "X" and shapes[i - 1] != "X":
            run = i
            while run < count and shapes[run] == "X":
                run += 1
            if run < count and (run - i) * frame <= 0.18:
                for j in range(i, run):
                    shapes[j] = "A"
    cues, start = [], 0
    for i in range(1, count + 1):
        if i == count or shapes[i] != shapes[start]:
            cues.append((start * frame, i * frame, shapes[start]))
            start = i
    return MouthTrack(tuple(cues), len(mono) / rate, "audio")
