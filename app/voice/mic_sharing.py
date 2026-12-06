"""Which other apps are using the microphone right now, so always-on listening can step aside.

The owner wants HAYAT always listening, but never in the way of a call, a recording or a game chat. Windows keeps,
per user, which apps used the microphone and whether they still are (the same record behind the microphone icon in
the taskbar): HKCU\\...\\CapabilityAccessManager\\ConsentStore\\microphone. An app whose LastUsedTimeStop is 0 is using
it now. HAYAT's own Python is left out, so it never pauses for itself.

Only names are read; nothing is changed, and nothing leaves the computer. Off Windows the answer is always "none".
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from app.logging import log_swallowed

_log = logging.getLogger(__name__)

STORE = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"


def _friendly(name: str, packaged: bool) -> str:
    """'MSTeams_8wekyb3d8bbwe' -> 'MSTeams'; 'C:#...#Zoom#bin#Zoom.exe' -> 'Zoom'."""
    if packaged:
        base = name.split("_")[0]
        return base.split(".")[-1] if "." in base else base
    return Path(name.replace("#", "\\")).stem


def _own_paths() -> set[str]:
    from app.config import PROJECT_ROOT

    paths = {str(Path(sys.executable).resolve()).lower()}
    return paths | {str(PROJECT_ROOT).lower()}


def others_using_microphone() -> list[str]:
    """Friendly names of the other apps using the microphone at this moment (empty when none, or off Windows)."""
    if os.name != "nt":
        return []
    try:
        import winreg
    except ImportError:
        return []
    own = _own_paths()
    found: list[str] = []

    def in_use(path: str) -> bool:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as item:
                start = winreg.QueryValueEx(item, "LastUsedTimeStart")[0]
                stop = winreg.QueryValueEx(item, "LastUsedTimeStop")[0]
            return bool(start) and not stop
        except OSError:
            return False

    def children(path: str) -> list[str]:
        names = []
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                index = 0
                while True:
                    try:
                        names.append(winreg.EnumKey(key, index))
                    except OSError:
                        break
                    index += 1
        except OSError:
            log_swallowed(_log, "reading the microphone usage record")
        return names

    for name in children(STORE):
        if name == "NonPackaged":
            for program in children(STORE + "\\NonPackaged"):
                executable = program.replace("#", "\\").lower()
                if any(executable == mine or executable.startswith(mine + "\\") for mine in own):
                    continue
                if in_use(STORE + "\\NonPackaged\\" + program):
                    found.append(_friendly(program, packaged=False))
        elif in_use(STORE + "\\" + name):
            found.append(_friendly(name, packaged=True))
    return sorted(set(found))
