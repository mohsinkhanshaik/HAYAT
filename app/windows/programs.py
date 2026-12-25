"""The programs installed on this computer, as Windows itself lists them: "is VLC installed?", "which version of Zoom do I have?".

Reads the names in Windows' list of installed programs and the names in the Start menu (Store apps are only there). Starts nothing.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable

from app.logging import log_swallowed

_log = logging.getLogger(__name__)
_UNINSTALL = (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall")
#: Parts of other programs, not programs somebody asks for.
_PARTS = re.compile(r"(?i)\b(?:redistributable|runtime\s+package|hotfix|security\s+update|language\s+pack|targeting\s+pack|service\s+pack|update\s+for|(?:x64|x86|arm64)\s+minimum)\b")


def _listed() -> list[dict[str, str]]:
    """Windows' list of installed programs."""
    import winreg

    found = []
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for place in _UNINSTALL:
            try:
                with winreg.OpenKey(hive, place) as folder:
                    for position in range(winreg.QueryInfoKey(folder)[0]):
                        try:
                            with winreg.OpenKey(folder, winreg.EnumKey(folder, position)) as entry:
                                values = {}
                                for field in ("DisplayName", "DisplayVersion", "Publisher"):
                                    try:
                                        values[field] = str(winreg.QueryValueEx(entry, field)[0] or "")
                                    except OSError:
                                        values[field] = ""
                        except OSError:
                            continue
                        if values["DisplayName"]:
                            found.append({"name": values["DisplayName"].strip(), "version": values["DisplayVersion"].strip(), "publisher": values["Publisher"].strip()})
            except OSError:
                continue
    return found


def _in_start_menu() -> list[dict[str, str]]:
    """The names in the Start menu; the apps from the Store are listed only there."""
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    try:
        items = win32com.client.Dispatch("Shell.Application").NameSpace("shell:AppsFolder").Items()
        return [{"name": str(items.Item(position).Name).strip(), "version": "", "publisher": ""} for position in range(items.Count)]
    finally:
        pythoncom.CoUninitialize()


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9+#]+", text.casefold()))


def matches(name: str, wanted: str) -> bool:
    """Whether a program's name holds the wanted words, each at the beginning of a word ("vlc" in "VLC media player")."""
    words = _plain(name).split()
    return bool(_plain(wanted)) and all(any(word.startswith(part) if len(part) > 2 else word == part for word in words) for part in _plain(wanted).split())


def installed_programs(wanted: str, *, sources: tuple[Callable[[], list[dict[str, str]]], ...] = (_listed, _in_start_menu)) -> list[dict[str, str]]:
    """The installed programs whose name holds these words, those that begin with them first."""
    found: dict[str, dict[str, str]] = {}
    for source in sources:
        try:
            rows = source()
        except Exception:                                                   # one of the two lists is enough to answer from
            log_swallowed(_log, "listing the installed programs")
            continue
        for row in rows:
            if matches(row["name"], wanted) and not _PARTS.search(row["name"]) and not re.match(r"(?i)uninstall\b", row["name"]):
                key = _plain(re.sub(r"(?i)\s*\((?:x64|x86|64-bit|32-bit|user)[^)]*\)|\s+v?\d+(?:\.\d+)+.*$", "", row["name"]))
                kept = found.get(key)
                if kept is None or row["version"] and not kept["version"]:
                    found[key] = row
    start = _plain(wanted)
    return sorted(found.values(), key=lambda row: (not _plain(row["name"]).startswith(start), len(row["name"])))
