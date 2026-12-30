"""The builds of the model HAYAT's brain is made from.

One foundation in two builds: the full one, and a smaller pack for computers with less memory. They take the same requests, so an installation needs one of
them, whichever it is: a computer that has the other one goes on with it for pictures and second opinions too, although the settings name the first
(docs/core-brain-2026-12-28.md has what was measured). Three trained versions of the full one were tried and not taken (docs/training.md).
"""
from __future__ import annotations

from collections.abc import Iterable

FULL = "qwen4-35b-a3b-abliterated:ud-q4_k_xl"
SMALLER = "qwen4-35b-a3b-abliterated:iq3_s"
#: The build HAYAT is made from comes first. ``config/models.yaml``, ``models/hayat/Modelfile`` and ``app/portable.py`` name the same one (tests/test_foundation.py).
BUILDS = (FULL, SMALLER)


def standing_in(name: str, installed: Iterable[str]) -> str:
    """The build that is there, when a setting names another one of the same foundation; every other name as it is."""
    have = set(installed)
    if name not in BUILDS or name in have:
        return name
    return next((build for build in BUILDS if build in have), name)
