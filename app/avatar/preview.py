"""A still of each library entry: the pose a preset shows at its characteristic moment, with no idle life added.

Used for the expression library's thumbnails and for the visual check sheet (scripts/build_avatar.py --library).
Gestures are shown at their `peak` (the top of a nod, the closed eye of a wink); moving expressions after a second.
"""
from __future__ import annotations

import math

import numpy as np

from app.avatar.library import Preset
from app.avatar.renderer import FacePose

DEG = math.pi / 180


def preview_pose(channel_names: list[str], preset: Preset, intensity: float = 1.0) -> FacePose:
    index = {name: i for i, name in enumerate(channel_names)}
    weights = np.zeros(len(channel_names), np.float32)

    def add(name: str, amount: float) -> None:
        for channel in ((name,) if name in index else (name + "_L", name + "_R")):
            if channel in index:
                weights[index[channel]] += amount

    moment = preset.duration * preset.peak if preset.kind == "gesture" else 1.2
    frame = preset.at(moment)
    for name, amount in frame.weights.items():
        add(name, amount * intensity)
    if frame.gaze is not None:
        x, y = (value * min(1.0, intensity) for value in frame.gaze)
        if x >= 0:
            add("eyeLookOut_L", x)
            add("eyeLookIn_R", x)
        else:
            add("eyeLookIn_L", -x)
            add("eyeLookOut_R", -x)
        add("eyeLookUp" if y >= 0 else "eyeLookDown", abs(y))
        add("eyeBlink", max(0.0, -y) * 0.35)
    lean = frame.lean * intensity
    return FacePose(np.clip(weights, -0.2, 1.0), yaw=frame.yaw * intensity * DEG, pitch=frame.pitch * intensity * DEG,
                    roll=frame.roll * intensity * DEG, shift=(0.0, -0.1 * lean, lean),
                    breath=0.5 if frame.breath is None else frame.breath)
