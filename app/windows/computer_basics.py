"""The computer's volume, its lock and its battery, each from a plain sentence.

"Volume 30", "lock my computer" and "how much battery is left?" reached no tool: the brain could only talk about them (live test,
2026-12-24). Windows is asked directly, and what the reply says is read back from Windows afterwards: the sound through its Core Audio
interface, the battery through its power status, the lock through the session's own state.

Locking needs the person's own words or their click. A plan of the brain, a page that was read or work in the background that asks for
it is refused (``lock_computer``). A test never reaches the real computer: tests/conftest.py replaces ``_sound``, ``_power``, ``_wear``,
``_lock`` and ``_locked``.
"""
from __future__ import annotations

import ctypes
import logging
import os
import re
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path
from typing import Any

from app.execution import current_context
from app.logging import log_swallowed

_log = logging.getLogger(__name__)

TOOL_NAMES = ("volume_read", "volume_set", "lock_computer", "battery_status")
#: How far "up" and "down" go, in points of 100: "a bit", as it stands, "a lot".
LITTLE, STEP, LOT = 5, 10, 25
#: How long Windows gets to show the lock screen before the reply says that it was not seen.
LOCK_SECONDS = 4.0


# ---------------------------------------------------------------------- Windows
class _Guid(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]


class _PropertyKey(ctypes.Structure):
    _fields_ = [("group", _Guid), ("number", wintypes.DWORD)]


class _Variant(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3), ("text", ctypes.c_void_p), ("more", ctypes.c_void_p)]


class _PowerStatus(ctypes.Structure):
    _fields_ = [("line", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte),
                ("seconds", wintypes.DWORD), ("seconds_when_full", wintypes.DWORD)]


class _BatteryState(ctypes.Structure):
    _fields_ = [("plugged_in", ctypes.c_ubyte), ("present", ctypes.c_ubyte), ("charging", ctypes.c_ubyte), ("discharging", ctypes.c_ubyte),
                ("reserved", ctypes.c_ubyte * 4), ("full", wintypes.DWORD), ("now", wintypes.DWORD), ("speed", ctypes.c_long),
                ("seconds", wintypes.DWORD), ("alert_low", wintypes.DWORD), ("alert_empty", wintypes.DWORD)]


_UNKNOWN = 0xFFFFFFFF


def _windows(library: str, **options: Any) -> Any:
    if os.name != "nt":
        raise LookupError("I read the volume, the lock and the battery from Windows, and this computer runs something else.")
    return ctypes.WinDLL(library, **options)


def _guid(text: str) -> _Guid:
    return _Guid.from_buffer_copy(uuid.UUID(text).bytes_le)


def _method(thing: ctypes.c_void_p, place: int, *kinds: Any, result: Any = None) -> Any:
    """A method of a COM object by its place in the object's table (mmdeviceapi.h, endpointvolume.h, propsys.h). A failure raises OSError."""
    table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    call = ctypes.WINFUNCTYPE(result or ctypes.HRESULT, ctypes.c_void_p, *kinds)(table[place])
    return lambda *arguments: call(thing, *arguments)


@contextmanager
def _com() -> Iterator[list[ctypes.c_void_p]]:
    """COM for this thread; the objects put in the list are released at the end."""
    ole, opened = _windows("ole32"), []
    begun = ole.CoInitializeEx(None, 0) in (0, 1)                    # any other answer: the thread has COM already, begun by someone else
    try:
        yield opened
    finally:
        for thing in reversed(opened):
            if thing:
                _method(thing, 2, result=ctypes.c_ulong)()
        if begun:
            ole.CoUninitialize()


def _sound(level: int | None = None, muted: bool | None = None) -> dict[str, Any]:
    """Sets what is given, then reads from Windows how loud it is, whether it is muted and which speakers play it."""
    pointer, everywhere = ctypes.c_void_p, 23                         # CLSCTX_ALL
    with _com() as opened:
        devices, device, volume, details = (pointer() for _ in range(4))
        opened += [devices, device, volume, details]
        ctypes.OleDLL("ole32").CoCreateInstance(ctypes.byref(_guid("BCDE0395-E52F-467C-8E3D-C4579291692E")), None, everywhere,
                                                ctypes.byref(_guid("A95664D2-9614-4F35-A746-DE8DB63617E6")), ctypes.byref(devices))
        try:
            _method(devices, 4, ctypes.c_int, ctypes.c_int, pointer)(0, 1, ctypes.byref(device))             # what plays music now
        except OSError as error:
            if (error.winerror or 0) & 0xFFFFFFFF == 0x80070490:                                               # "element not found"
                raise LookupError("No speakers or headphones are connected to this computer, so there is no volume to read or change.") from error
            raise
        wanted = _guid("5CDF2C82-841E-4546-9722-0CF74078229A")
        _method(device, 3, pointer, wintypes.DWORD, pointer, pointer)(ctypes.byref(wanted), everywhere, None, ctypes.byref(volume))
        if level is not None:
            _method(volume, 7, ctypes.c_float, pointer)(level / 100, None)
        if muted is not None:
            _method(volume, 14, wintypes.BOOL, pointer)(muted, None)
        loud, silent = ctypes.c_float(), wintypes.BOOL()
        _method(volume, 9, pointer)(ctypes.byref(loud))
        _method(volume, 15, pointer)(ctypes.byref(silent))
        return {"level": round(loud.value * 100), "muted": bool(silent.value), "device": _device_name(device, details)}


def _device_name(device: ctypes.c_void_p, details: ctypes.c_void_p) -> str:
    """"Speakers (Realtek(R) Audio)", as Windows' own sound settings call it."""
    key, found = _PropertyKey(_guid("A45C254E-DF1C-4EFD-8020-67D146A850E0"), 14), _Variant()
    try:
        _method(device, 4, wintypes.DWORD, ctypes.c_void_p)(0, ctypes.byref(details))
        _method(details, 5, ctypes.c_void_p, ctypes.c_void_p)(ctypes.byref(key), ctypes.byref(found))
        return ctypes.wstring_at(found.text) if found.kind == 31 and found.text else ""                       # VT_LPWSTR
    except OSError:
        log_swallowed(_log, "reading the name of the speakers")
        return ""
    finally:
        _windows("ole32").PropVariantClear(ctypes.byref(found))


def _power() -> dict[str, Any]:
    """What Windows says about the battery; ``battery`` is False on a computer without one."""
    status = _PowerStatus()
    windows = _windows("kernel32", use_last_error=True)
    if not windows.GetSystemPowerStatus(ctypes.byref(status)):
        raise ctypes.WinError(ctypes.get_last_error())
    flags = 0 if status.flags == 255 else status.flags                # 255: Windows does not know
    if flags & 128:
        return {"battery": False}
    return {"battery": True, "percent": status.percent if status.percent <= 100 else None, "plugged_in": {0: False, 1: True}.get(status.line),
            "charging": bool(flags & 8), "saver": status.saver == 1, "minutes_left": None if status.seconds == _UNKNOWN else round(status.seconds / 60),
            "minutes_to_full": _minutes_to_full()}


def _minutes_to_full() -> int | None:
    """How long the battery needs at the speed it charges with now; None when it isn't charging or doesn't say."""
    state = _BatteryState()
    if _windows("powrprof").CallNtPowerInformation(5, None, 0, ctypes.byref(state), ctypes.sizeof(state)) != 0:                # SystemBatteryState
        return None
    known = state.speed > 0 and _UNKNOWN not in (state.full, state.now) and state.full > state.now
    return round((state.full - state.now) / state.speed * 60) if known else None


def _wear() -> dict[str, Any]:
    """What the battery holds when full and what it held when new, in watt-hours, from Windows' own battery report.

    The report is read in a process of its own: Windows.Devices.Power gives the same figures, but its second call from a new thread
    ended the whole program (stress test, 2026-12-25).
    """
    with tempfile.TemporaryDirectory(prefix="hayat-battery-") as folder:
        report = Path(folder, "report.xml")
        subprocess.run(["powercfg", "/batteryreport", "/duration", "1", "/xml", "/output", str(report)], capture_output=True, timeout=30, check=False,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        text = report.read_text(encoding="utf-8", errors="replace") if report.exists() else ""
    batteries = text.partition("<Batteries>")[2].partition("</Batteries>")[0]
    holds, new = (sum(int(value) for value in re.findall(rf"<{name}>(\d+)</{name}>", batteries)) / 1000 for name in ("FullChargeCapacity", "DesignCapacity"))
    return {"holds_wh": round(holds, 1), "held_when_new_wh": round(new, 1)} if holds and new else {}


def _lock() -> None:
    windows = _windows("user32", use_last_error=True)
    if not windows.LockWorkStation():
        raise ctypes.WinError(ctypes.get_last_error())


def _locked() -> bool | None:
    """Whether the lock screen is up in this session; None when Windows does not say."""
    windows, found, size = _windows("wtsapi32"), ctypes.c_void_p(), wintypes.DWORD()
    if not windows.WTSQuerySessionInformationW(None, wintypes.DWORD(0xFFFFFFFF), 25, ctypes.byref(found), ctypes.byref(size)):       # WTSSessionInfoEx
        return None
    try:
        return {0: True, 1: False}.get(ctypes.cast(found, ctypes.POINTER(ctypes.c_int32))[4])                                          # SessionFlags
    finally:
        windows.WTSFreeMemory(found)


# ---------------------------------------------------------------------- the tools
def _heard(level: int | None = None, muted: bool | None = None) -> dict[str, Any]:
    try:
        return _sound(level, muted)
    except OSError as error:
        raise LookupError(f"Windows didn't answer about its sound ({str(error.strerror or error).strip(' .')}). Try again in a moment; if it stays so, restart the computer.") from error


def volume_read(about: str = "") -> dict[str, Any]:
    return {"computer_basics": "volume", "about": about, **_heard()}


def volume_set(level: int | None = None, change: int | None = None, mute: bool | None = None) -> dict[str, Any]:
    if sum(value is not None for value in (level, change, mute)) != 1:
        raise ValueError("Give one of three: a level from 0 to 100, a change such as 10 or -10, or mute as true or false.")
    before = _heard()
    if mute is not None:
        after = _heard(muted=mute)
    else:
        wanted = max(0, min(100, level if level is not None else before["level"] + (change or 0)))
        # Louder is meant to be heard: Windows' own volume key switches a muted sound on again too.
        switch_on = before["muted"] and wanted > 0 and (level is not None or (change or 0) > 0)
        after = _heard(wanted, False if switch_on else None)
    return {"computer_basics": "volume", "asked": "mute" if mute is not None else "level", "before": before, **after}


def lock_computer(only_look: bool = False) -> dict[str, Any]:
    if only_look:
        return {"computer_basics": "lock", "looked": True, "locked": _locked()}
    if not current_context().explicitly_requested:
        raise PermissionError("I lock the computer only when you ask me yourself: say “lock my computer”.")
    if _locked():
        return {"computer_basics": "lock", "locked": True, "already": True}
    try:
        _lock()
    except OSError as error:
        raise PermissionError(f"Windows did not lock the computer ({error.strerror or error}). On a computer that a company manages, locking may be switched off.") from error
    ends = time.monotonic() + LOCK_SECONDS
    while not (locked := _locked()) and time.monotonic() < ends:
        time.sleep(.1)
    return {"computer_basics": "lock", "locked": bool(locked), "already": False}


def battery_status(about: str = "") -> dict[str, Any]:
    found = _power()
    return {"computer_basics": "battery", "about": about, **found, **(_wear() if about == "health" and found["battery"] else {})}


VOLUME_QUESTIONS = ("muted", "on", "no_sound")
BATTERY_QUESTIONS = ("charging", "plugged_in", "on_battery", "time_left", "until_full", "health")


def register_computer_basics_tools(registry: Any) -> None:
    def takes(**properties: Any) -> dict[str, Any]:
        return {"type": "object", "properties": properties, "additionalProperties": False}

    registry.register("volume_read", "Read how loud this computer's sound is (0 to 100), whether it is muted and which speakers or headphones play it. "
                      "about: 'muted' or 'on' for a yes or no, 'no_sound' when nothing can be heard.",
                      takes(about={"enum": ["", *VOLUME_QUESTIONS]}), "low", "system_read", volume_read)
    registry.register("volume_set", "Change this computer's volume, or mute and unmute its sound, and read it back. Give exactly one: level (0 to 100), "
                      "change (points up or down, such as 10 or -10) or mute (true or false).",
                      takes(level={"type": "integer", "minimum": 0, "maximum": 100}, change={"type": "integer", "minimum": -100, "maximum": 100}, mute={"type": "boolean"}),
                      "low", "media_control", volume_set)
    registry.register("lock_computer", "Lock this computer's screen, as the Windows key and L do. Runs only when the owner asked for it in their own words; "
                      "nobody can unlock it from here. only_look: say whether it is locked, and lock nothing.", takes(only_look={"type": "boolean"}), "low", "computer_input", lock_computer)
    registry.register("battery_status", "Read this computer's battery: percent, plugged in, charging, the time left when Windows knows it, and how much of its first "
                      "capacity it still holds; says so on a computer without a battery. about: which of these was asked.",
                      takes(about={"enum": ["", *BATTERY_QUESTIONS]}), "low", "system_read", battery_status)


# ---------------------------------------------------------------------- what is said about it
def report_lines(value: dict[str, Any]) -> str:
    return {"volume": _volume_text, "lock": _lock_text, "battery": _battery_text}[value["computer_basics"]](value)


def told(done: list[dict[str, Any]]) -> str:
    """A line for each of these tools that ran: "mute the sound and lock the computer" did two things."""
    outputs = [(event.get("result") or {}).get("output") for event in done if event.get("tool") in TOOL_NAMES]
    return "\n".join(report_lines(output) for output in outputs if isinstance(output, dict) and output.get("computer_basics"))


def _volume_text(value: dict[str, Any]) -> str:
    level, muted, before = value["level"], value["muted"], value.get("before")
    if before is None:
        return _loudness_text(level, muted, str(value.get("device") or ""), str(value.get("about") or ""))
    if value.get("asked") == "mute":
        if muted:
            return "The computer's sound was muted already." if before["muted"] else f"The computer's sound is muted. Say “unmute the computer” and it comes back at {level}%."
        said = f"The computer's sound is on again, at {level}%." if before["muted"] else f"The computer's sound was on already, at {level}%."
        return said + (" That is silent: say “volume 30” to hear something." if level == 0 else "")
    if level == before["level"] and muted == before["muted"]:
        said = f"The volume is at {level}% already" + {100: ", as loud as it goes", 0: ", as quiet as it goes"}.get(level, "") + "."
    else:
        said = f"The volume is {level}% now" + (f"; it was {before['level']}%." if level != before["level"] else ".")
    if before["muted"] and not muted:
        return said + " The sound was muted, so I switched it on again."
    return said + (" The sound is still muted: say “unmute the computer” to hear it." if muted else "")


def _loudness_text(level: int, muted: bool, device: str, about: str) -> str:
    if about in ("muted", "on"):
        answer = "Yes" if muted == (about == "muted") else "No"
        return f"{answer}, the computer's sound is muted. Say “unmute the computer” and it comes back at {level}%." if muted else f"{answer}, the computer's sound is on, at {level}%."
    if about == "no_sound":
        if muted:
            return f"The computer's sound is muted, that's why. Say “unmute the computer” and it comes back at {level}%."
        if level == 0:
            return "The sound is on, but the volume is at 0%. Say “volume 30” to hear something."
        return (f"Windows has the sound on, at {level}%" + (f", and plays it on {device}. If you listen on something else, say “open sound settings” and choose it there." if device else ".")
                + " If that's the right one, the program itself may be muted: say “open the volume mixer”.")
    return f"The volume is at {level}%" + (f", on {device}." if device else ".") + (" The sound is muted, so nothing is heard: say “unmute the computer”." if muted else "")


def _lock_text(value: dict[str, Any]) -> str:
    if value.get("looked"):
        return {True: "Yes, the computer is locked.", False: "No, the computer isn't locked. Say “lock my computer” and I lock it."}.get(value.get("locked"), "Windows doesn't say whether the computer is locked.")
    if value.get("already"):
        return "The computer was locked already."
    if value.get("locked"):
        return "The computer is locked. I keep running behind the lock screen."
    return "I told Windows to lock the computer, but I haven't seen the lock screen come up. Please look at the screen, or press the Windows key and L."


def _for_minutes(minutes: int) -> str:
    """"about 3 hours 20 minutes": an estimate, so from an hour on in steps of five."""
    minutes = max(1, minutes if minutes < 60 else round(minutes / 5) * 5)
    hours, rest = divmod(minutes, 60)
    parts = [f"{number} {word}{'s' if number != 1 else ''}" for number, word in ((hours, "hour"), (rest, "minute")) if number]
    return "about " + " ".join(parts)


def _battery_text(value: dict[str, Any]) -> str:
    if not value.get("battery"):
        return "This computer has no battery: it runs on mains power."
    mine = "This computer's battery is"
    percent, about = value.get("percent"), str(value.get("about") or "")
    charging, plugged = bool(value.get("charging")), value.get("plugged_in")
    full = plugged and not charging and percent is not None and percent >= 99
    at = f"at {percent}%" if percent is not None else "at a level Windows doesn't give"
    soon = f"full in {_for_minutes(value['minutes_to_full'])} at this speed" if charging and value.get("minutes_to_full") else ""
    left = f"Windows expects {_for_minutes(value['minutes_left'])} more" if not plugged and value.get("minutes_left") else ""
    held = ("Some laptops stop there on purpose while they are plugged in, so that the battery lasts longer." if (percent or 0) >= 55 else
            "If it doesn't go up in a few minutes, check the cable and the socket.")
    if about == "health":
        holds, new = value.get("holds_wh"), value.get("held_when_new_wh")
        if not holds or not new:
            return f"The battery doesn't tell Windows what it held when it was new, so I can't say how worn it is. {mine} {at} now."
        return f"This computer's battery still holds {min(100, round(holds / new * 100))}% of what it held when new ({holds:g} of {new:g} watt-hours). It is {at} now."
    if about == "until_full":
        if full:
            return f"{mine} full already: {percent}%."
        if charging:
            return f"{mine} {at} and " + (f"{soon}." if soon else "charging, but it doesn't say how fast.")
        return f"{mine} {at} and not charging now." + (f" {held}" if plugged else "")
    if about == "time_left":
        if plugged:
            return f"This computer is plugged in, so its battery isn't running down. It is {at}."
        return f"{left}. {mine} {at}." if left else f"{mine} {at}. Windows has no estimate of the time yet: it needs a few minutes on battery for one."
    if about == "charging":
        if charging:
            return f"Yes, this computer's battery is charging. It is {at}" + (f", {soon}." if soon else ".")
        if plugged:
            return f"No, this computer's battery is full: {percent}%." if full else f"No. This computer is plugged in, but its battery stays {at}. {held}"
        return f"No, this computer runs on its battery, which is {at}." + (f" {left}." if left else "")
    if about in ("plugged_in", "on_battery"):
        answer = "Yes" if bool(plugged) == (about == "plugged_in") else "No"
        if plugged:
            return f"{answer}, this computer is plugged in. Its battery is {at}" + (f" and charging{', ' + soon if soon else ''}." if charging else " and full." if full else " and not charging.")
        return f"{answer}, this computer runs on its battery, which is {at}." + (f" {left}." if left else "")
    if charging:
        said = f"{mine} {at} and charging" + (f", {soon}." if soon else ".")
    elif plugged:
        said = f"{mine} full: {percent}%, and plugged in." if full else f"{mine} {at}, plugged in and not charging. {held}"
    else:
        said = f"{mine} {at}, and it runs on it now." + (f" {left}." if left else "")
    return said + (" Battery saver is on." if value.get("saver") else "")


# ---------------------------------------------------------------------- what is asked
_ONES = "one two three four five six seven eight nine".split()
_SMALL = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), range(20)))
_TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
_NUMBER = rf"(?:\d{{1,3}}|(?:{'|'.join(_TENS)})(?:[-\s](?:{'|'.join(_ONES)}))?|(?:{'|'.join(sorted(_SMALL, key=len, reverse=True))})|(?:a|one)\s+hundred)"
_PERCENT = r"(?:\s*(?:%|per\s?cent|points?))?"

_LEAD = (r"^\W*(?:(?:hey\s+)?(?:hayat|jarvis)\b[\s,.!:-]*)?(?:(?:ok(?:ay)?|yes|yeah|yep|so|and|now|then|please|hey|hi|just|alright|right|well|oh)\b[\s,]+)*"
         r"(?:(?:can|could|would|will)\s+(?:you|u)\s+|i(?:\s+(?:want|need|would\s+like)|['’]d\s+like)\s+(?:you\s+)?to\s+)?(?:(?:please|just)\s+)*")
_END = (r"(?:[\s,]+(?:please|pls|now|right\s+now|for\s+me|thanks|thank\s+you|then|hayat|(?:if|when|whenever)\s+you\s+(?:can|could|would|get\s+(?:a|the)\s+chance|have\s+(?:a\s+(?:moment|second|minute)|time)|"
        r"don['’]?t\s+mind)|if\s+(?:possible|that['’]?s\s+ok(?:ay)?)))*[\s?.!]*$")
#: "Would you mind turning it down?" is "turn it down".
_MIND = re.compile(r"(?i)\b(?:would|do)\s+you\s+mind\s+(?P<verb>turn|lower|rais|mut|unmut|lock|increas|decreas|reduc|mak|sett|putt)ing\b")
_PLAIN_VERB = {"rais": "raise", "mut": "mute", "unmut": "unmute", "increas": "increase", "decreas": "decrease", "reduc": "reduce", "mak": "make", "sett": "set", "putt": "put"}

_COMPUTER = r"(?:computer|pc|laptop|notebook|machine)"
_ITS = rf"(?:(?:the|my|your|this|its|our|all)\s+)*(?:(?:{_COMPUTER}|system|windows|master|overall)(?:['’]s)?\s+)?"
#: The sound itself, and what is being heard: "turn the music down" is about how loud it is, "turn the music off" and "set the radio to 98" are not.
_VOLUME = rf"(?:{_ITS}(?:(?:sound|audio|speaker|music|radio|film|movie)\s+)?(?:volume|sounds?|audio|loudness|speakers?)(?:\s+level)?)"
_SOUND = rf"(?:{_VOLUME}|{_ITS}(?:music|radio|song|podcast|film|movie|video|voice))"
_LITTLE = r"(?:(?:just\s+)?a\s+(?:little\s+)?(?:bit|little|touch|notch|tad)|slightly)"
_LOT = r"(?:(?:quite\s+)?a\s+(?:whole\s+)?lot|much|way|far|loads)"
_BY = rf"(?:\s+(?:by\s+)?(?:(?P<little>{_LITTLE})|(?P<lot>{_LOT})|(?P<by>{_NUMBER}){_PERCENT}))?(?:\s+(?:(?:some\s+|once\s+)?more|again|one\s+more\s+time))?"
_BEFORE_WORD = rf"(?:(?:(?P<little>{_LITTLE})|(?P<lot>{_LOT})|even|some)\s+)*"
_LEVEL = (rf"(?:(?P<level>{_NUMBER}){_PERCENT}|(?:the\s+|its\s+)?(?:(?P<top>max(?:imum)?|full|highest|loudest|top)|(?P<bottom>min(?:imum)?|lowest)|(?P<half>half(?:way)?|medium|the\s+middle|middle))(?:\s+(?:volume|level))?)")


def _any(*patterns: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(_LEAD + r"(?:" + pattern + r")" + _END, re.I) for pattern in patterns)


#: Louder and quieter. ``what`` is the thing named: "it" may be something else the talk is about ("turn it down" may be an offer), and
#: "bring it up" or "keep it up" is not about a sound at all.
_MOVES = _any(
    rf"(?:turn|crank|pump|dial)\s+(?:(?P<way>up|down)\s+(?P<what>{_SOUND}|it)|(?P<what2>{_SOUND}|it|this|that)\s+(?:back\s+)?(?P<way2>up|down)){_BY}",
    rf"(?:put|bring|push|keep)\s+(?:(?P<way>up|down)\s+(?P<what>{_SOUND})|(?P<what2>{_SOUND})\s+(?P<way2>up|down)){_BY}", r"keep\s+(?P<what>it)\s+(?P<way>down)",
    rf"(?P<way>raise|increase|boost|up|lower|reduce|decrease)\s+(?P<what>{_SOUND}){_BY}",
    rf"(?:make|turn|get|play)\s+(?P<what>{_SOUND}|it|this|that|everything|(?:the|my|this)\s+{_COMPUTER})\s+{_BEFORE_WORD}(?P<way>louder|quieter|softer)",
    rf"(?:make|turn|get)\s+(?P<what>{_SOUND})\s+{_BEFORE_WORD}(?P<way>higher|lower)", r"not\s+(?:so|that|quite\s+so)\s+(?P<way>loud)",
    rf"(?P<what>(?:the\s+)?(?:volume|sound|audio|music))\s+(?P<way>up|down|louder|quieter|higher|lower){_BY}",
    rf"{_BEFORE_WORD}(?P<way>louder|quieter|softer)",
    rf"(?:(?P<what>{_SOUND}|it|this|that|everything)(?:['’]?s|\s+is|\s+are)\s+(?:still\s+)?)?{_BEFORE_WORD}too\s+(?P<way>loud|quiet)",
    rf"(?P<what>{_SOUND})(?:['’]?s|\s+is|\s+are)\s+(?:still\s+)?{_BEFORE_WORD}too\s+(?P<way>low|high|soft)",
    rf"(?:speak|talk)\s+{_BEFORE_WORD}(?P<way>up|louder|quieter|softer|more\s+quietly|more\s+softly)")
_LOUDER = {"up", "raise", "increase", "boost", "louder", "higher", "quiet", "low", "soft"}         # "too quiet" asks for more
_TO_THE_END = _any(rf"(?:turn|crank|pump|dial)\s+(?P<what>{_SOUND}|it)\s+(?:(?:all\s+the\s+way|right|fully)\s+(?P<way>up|down)|(?P<way2>up|down)\s+(?:all\s+the\s+way|fully|to\s+the\s+max(?:imum)?))")
_SETS = _any(
    rf"(?:set|put|turn|change|adjust|bring|get|make|move|raise|lower|increase|decrease|reduce|crank|dial|drop)\s+(?P<what>{_VOLUME}|it)\s+(?:(?:(?:up|down|back)\s+)*(?:to|at|on)\s+)?{_LEVEL}",
    rf"(?:turn|crank|dial|bring)\s+(?P<what>{_SOUND})\s+(?:up|down|back)\s+to\s+{_LEVEL}",
    rf"(?P<alone>(?:the\s+)?(?:volume|sound|audio)(?:\s+level)?)\s*(?:[:=]\s*|(?:up\s+|down\s+)?(?:to|at|on)\s+)?{_LEVEL}",
    rf"(?:set|put|make|play|go|turn)\s+(?:it\s+)?(?:to\s+|at\s+|on\s+)?{_LEVEL}\s+volume", rf"(?P<alone>{_LEVEL})\s+volume")
_THE_SOUND = rf"(?:{_ITS}(?:sounds?|audio|volume|speakers?))"
_MUTES = _any(
    rf"(?P<way>mute|silence|unmute|un-mute)\s+(?P<what>{_THE_SOUND}|{_ITS}(?:music|radio|song|podcast|film|movie|video|system|windows)|(?:the|my|this)\s+{_COMPUTER}|everything|it|this|that)(?:\s+again)?",
    rf"(?P<way>kill|cut)\s+(?P<what>{_ITS}(?:sound|audio))",
    rf"(?:turn|switch|cut|shut)\s+(?:(?P<way>off|on)\s+(?P<what>{_THE_SOUND})|(?P<what2>{_THE_SOUND})\s+(?:back\s+)?(?P<way2>off|on))(?:\s+again)?",
    r"(?P<what>sound|audio|volume)\s+(?:back\s+)?(?P<way>off|on)(?:\s+again)?")
_JUST_MUTE = _any(r"(?P<way>mute|unmute|un-mute)")
_READS = _any(
    rf"(?:(?:what(?:['’]s|\s+is)|tell\s+me|show(?:\s+me)?|check|read|how\s+(?:high|loud)\s+is)\s+)?{_ITS}(?:current\s+|present\s+)?(?:(?:sound|audio)\s+)?(?:volume(?:\s+level)?|sound\s+level)"
    rf"(?:\s+(?:at|on|set\s+(?:to|at)|currently|at\s+the\s+moment|(?:on|of)\s+(?:this|my|the)\s+{_COMPUTER}))*",
    rf"what\s+volume\s+(?:is\s+(?:it|this|the\s+(?:sound|{_COMPUTER}))|are\s+(?:we|you)|am\s+i)\s+(?:at|on|set\s+to)",
    rf"how\s+loud\s+(?:is|are)\s+(?P<what>it|this|{_SOUND}|(?:my|the|this)\s+{_COMPUTER})(?:\s+(?:set|currently|at\s+the\s+moment))*")
_IS_MUTED = _any(
    rf"(?:is|are)\s+(?P<what>it|{_THE_SOUND}|(?:my|the|this)\s+{_COMPUTER})\s+(?:(?:still|currently|on)\s+)*muted?", rf"(?:is|are)\s+(?P<what>{_THE_SOUND}|(?:my|the|this)\s+{_COMPUTER})\s+(?:still\s+|currently\s+)?(?:silent|silenced)",
    rf"(?:is|are)\s+(?P<what>{_THE_SOUND})\s+(?:still\s+|currently\s+)?(?P<state>on|off)")
_NO_SOUND = _any(
    rf"(?:why\s+)?(?:is\s+there|there(?:['’]?s|\s+is)|do\s+i\s+have|i(?:['’]ve|\s+have)(?:\s+got)?|i\s+get|am\s+i\s+getting)\s+no\s+(?:sound|audio)(?:\s+(?:at\s+all|(?:on|from)\s+(?:my|this|the)\s+(?:{_COMPUTER}|speakers?|headphones?)))*",
    rf"(?:why\s+)?(?:i\s+can(?:['’]?t|not|\s+not)|can(?:['’]?t|not)\s+i)\s+hear\s+(?:anything|any\s+sound|(?:the|any)\s+(?:sound|audio|music))(?:\s+(?:on|from)\s+(?:my|this|the)\s+(?:{_COMPUTER}|speakers?|headphones?))?",
    rf"(?:why\s+)?(?:is|are|does|do)(?:n['’]?t)?\s+(?:the|my)\s+(?:{_COMPUTER}(?:['’]s)?\s+)?(?:sound|audio|speakers?)\s+(?:not\s+)?work(?:ing)?",
    rf"(?:the|my)\s+(?:{_COMPUTER}(?:['’]s)?\s+)?(?:sound|audio|speakers?)\s+(?:(?:is|are|does|do)(?:n['’]?t|\s+not)|not)\s+work(?:ing)?")

_LEAVING = (r"(?:(?:(?:i(?:['’]m|\s+am|['’]ll|\s+will|\s+have\s+to|\s+need\s+to)\s+[^,.;:!?]{2,50}|brb|bye|goodbye|good\s?night|see\s+you(?:\s+later)?|gotta\s+go)\s*[,.;:!-]+\s*)(?:(?:so|and|then|please)\s+)*)?"
            r"(?:(?:can|could|would|will)\s+(?:you|u)\s+)?(?:please\s+)?")
_THE_COMPUTER = rf"(?:(?:the|my|this|your|our)\s+)?(?:(?:{_COMPUTER}|windows)(?:['’]s)?\s+)?(?:{_COMPUTER}|desktop|workstation|screen|windows|session)"
_LOCKS = _any(rf"{_LEAVING}lock\s+(?:up\s+)?{_THE_COMPUTER}(?:\s+(?:up|again))?")
_MOMENT = r"(?:in|after)\s+(?:an?|half\s+an|\d+|[a-z-]+)\s+(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)|at\s+(?:\d{1,2}(?:[:.]\d\d)?(?:\s*[ap]\.?m\.?)?|noon|midnight)|tonight|tomorrow(?:\s+(?:morning|evening|night|at\s+[^?!,]+))?"
_LATER = (re.compile(rf"(?i)^(?P<now>.+?)[\s,]+(?P<later>{_MOMENT}|(?:when|whenever|if|once|as\s+soon\s+as|after|before|every|until|till|unless)\s+[^?!]+|later(?:\s+(?:on|today))?)[\s?.!]*$"),
          re.compile(rf"(?i)^(?P<later>{_MOMENT}|every\s+[^?!,]+?)[\s,]+(?P<now>.+)$"))
_UNLOCKS = _any(rf"unlock\s+{_THE_COMPUTER}")
_IS_LOCKED = _any(rf"(?:is|did\s+(?:i|you))\s+(?:{_THE_COMPUTER}\s+(?:(?:still|currently)\s+)?locked(?:\s+(?:yet|already))?|lock\s+{_THE_COMPUTER})", rf"have\s+(?:i|you)\s+locked\s+{_THE_COMPUTER}")

_MINE = rf"(?:(?:the|my|this|your|our)\s+)?(?:{_COMPUTER}(?:['’]s)?\s+)?"
_MY_LAPTOP = rf"(?:my|the|this|your)\s+{_COMPUTER}"
_WATCH_BATTERY = _any(rf"(?:tell|let|warn|notify|alert|remind|ping)\s+me(?:\s+know)?\s+(?:when|if|once|before|as\s+soon\s+as)\s+(?:{_MINE}battery|{_MY_LAPTOP})\s+(?:is|gets?|goes|has|runs?|reaches|falls|drops|needs)\b[^?!]*(?:low|empty|full|charged|charging|\d|out|down|die|dead)[^?!]*")
_BATTERY: tuple[tuple[str, tuple[re.Pattern[str], ...]], ...] = (
    ("health", _any(rf"(?:(?:what(?:['’]s|\s+is)|how(?:['’]s|\s+is)|check|show(?:\s+me)?|tell\s+me)\s+)?{_MINE}battery(?:['’]s)?\s+(?:health|wear|condition)(?:\s+like)?",
                    rf"how\s+(?:healthy|worn(?:\s+out)?|old)\s+is\s+{_MINE}battery", rf"is\s+{_MINE}battery\s+(?:healthy|worn(?:\s+out)?|still\s+(?:good|healthy|ok(?:ay)?)|in\s+good\s+(?:shape|condition|health)|getting\s+old)")),
    ("until_full", _any(rf"(?:how\s+long|how\s+much\s+longer)\s+(?:until|till|before)\s+(?P<what>it|{_MINE}battery|{_MY_LAPTOP})(?:['’]s|\s+is)\s+(?:full(?:y\s+charged)?|charged)",
                        rf"when\s+(?:will|is)\s+(?P<what>it|{_MINE}battery|{_MY_LAPTOP})\s+(?:be\s+|going\s+to\s+be\s+)?(?:full(?:y\s+charged)?|charged)",
                        rf"is\s+(?P<what>it|{_MY_LAPTOP})\s+(?:fully\s+)?charged(?:\s+(?:up|yet))*")),
    ("time_left", _any(rf"how\s+(?:long|much\s+longer|many\s+(?:hours|minutes))\s+(?:will|does|can|is)\s+{_MINE}battery(?:\s+charge)?\s+(?:last|hold(?:\s+out)?|going\s+to\s+last|good\s+for)(?:\s+(?:me|still))?",
                       rf"how\s+(?:long|much\s+(?:time|longer)|many\s+(?:hours|minutes))\s+(?:do\s+i\s+(?:still\s+)?have|have\s+i\s+got|is)\s+(?:left\s+)?(?:on|of|in)\s+{_MINE}battery(?:\s+left)?",
                       r"(?:what(?:['’]s|\s+is)\s+(?:the|my)\s+)?(?:remaining\s+)?battery\s+time(?:\s+(?:left|remaining))?",
                       rf"when\s+(?:will|does)\s+{_MINE}battery\s+(?:run\s+out|die|be\s+(?:empty|dead|flat)|go\s+flat)")),
    ("charging", _any(rf"(?:is|are)\s+(?P<what>it|we|{_MINE}battery|{_MY_LAPTOP})\s+(?:(?:still|currently)\s+)?(?:charging|being\s+charged)", r"am\s+i\s+(?:still\s+)?charging")),
    ("plugged_in", _any(rf"(?:am\s+i|are\s+we|is\s+(?P<what>it|{_MY_LAPTOP}))\s+(?:(?:still|currently)\s+)?(?:plugged\s+in|connected\s+to\s+(?:the\s+)?(?:power|mains)|(?:running\s+)?on\s+(?:mains|ac)(?:\s+power)?)")),
    ("on_battery", _any(rf"(?:am\s+i|are\s+we|is\s+(?P<what>it|{_MY_LAPTOP}))\s+(?:(?:still|currently)\s+)?(?:running\s+)?on\s+(?:the\s+)?battery(?:\s+power)?")),
    ("", _any(rf"(?!what\s+is\s+battery\b)(?:(?:what(?:['’]s|\s+is)|how(?:['’]s|\s+is)|show(?:\s+me)?|check|tell\s+me|read|give\s+me)\s+)?{_MINE}battery(?:['’]s)?(?:\s+(?:level|status|state|percentage|percent|charge|life|power|left|remaining|at|doing|looking|currently))*",
              rf"how\s+much\s+battery(?:\s+(?:life|power|charge))?\s+(?:is|do\s+(?:i|we)\s+(?:still\s+)?have|have\s+i(?:\s+got)?|has\s+(?:it|{_MY_LAPTOP})(?:\s+got)?|does\s+(?:it|{_MY_LAPTOP})\s+(?:still\s+)?have)(?:\s+(?:left|remaining|there|still))*",
              rf"how\s+much\s+(?:charge|juice|power)\s+(?:is|do\s+i\s+(?:still\s+)?have|has\s+{_MY_LAPTOP}(?:\s+got)?|does\s+{_MY_LAPTOP}\s+(?:still\s+)?have)\s+(?:left|remaining)(?:\s+(?:in|on)\s+{_MINE}(?:battery|{_COMPUTER}))?",
              rf"how\s+(?:full|low|empty|charged)\s+is\s+(?:{_MINE}battery|{_MY_LAPTOP})", rf"what\s+percent(?:age)?\s+is\s+{_MINE}battery(?:\s+(?:at|on))?",
              rf"is\s+{_MINE}battery\s+(?:low|full|empty|ok(?:ay)?|fine|(?:fully\s+)?charged|dead|dying)",
              rf"(?:do|should)\s+i\s+(?:(?:need|have)\s+to\s+)?(?:charge|plug\s+in)\s+{_MY_LAPTOP}(?:\s+(?:in|soon|yet))*")))

#: What else can be turned up or down, has a volume or is charged: when the message before was about it, "it" is not this computer.
_NOT_SOUND = re.compile(r"(?i)\b(?:heat\w*|thermostat|radiators?|temperature|degrees|lights?|lamps?|oven|hob|stove|gas|fan|air\s+con\w*|brightness|offers?|invit\w+|proposals?|jobs?|roles?|deals?|contracts?|requests?|tv|television|phone)\b")
_NOT_LOUDNESS = re.compile(r"(?i)\b(?:bitcoin|btc|eth\w*|crypto\w*|coins?|tokens?|stocks?|shares?|markets?|trad(?:e|ed|es|ing)|prices?|sphere|cylinder|cone|cube|box|tank|pool|pond|bottle|barrel|lit(?:re|er)s?|gallons?|cubic|radius|"
                           r"diameter|density|books?|editions?|series|novels?|manga|comics?|magazines?|journals?|encyclopa?edia|chapters?|searches|orders)\b")
_NOT_THIS_BATTERY = re.compile(r"(?i)\b(?:i?phones?|android|galaxy|pixel|cars?|tesla|evs?|vehicles?|vans?|scooters?|e-?bikes?|bikes?|watch|earbuds?|headphones?|headset|airpods?|tablets?|ipads?|kindle|mouse|keyboard|cameras?|drones?|"
                               r"power\s?banks?|torch|toothbrush|speakers?|controllers?|solar|powerwall)\b")
_IT = re.compile(r"(?i)(?:it|this|that)$")


def _number(said: str) -> int:
    words = re.split(r"[-\s]+", said.lower())
    if words[0].isdigit():
        return int(words[0])
    return 100 if words[-1] == "hundred" else sum(_TENS.get(word, _SMALL.get(word, 0)) for word in words)


def _match(patterns: tuple[re.Pattern[str], ...], text: str) -> dict[str, str] | None:
    """The named parts of the first pattern that fits; "what2" and "way2" are the same parts said in another order."""
    for pattern in patterns:
        if found := pattern.match(text):
            parts = {name: value for name, value in found.groupdict().items() if value}
            return {name.rstrip("2"): " ".join(value.split()).lower() for name, value in parts.items()}
    return None


def _level(parts: dict[str, str]) -> int | None:
    if "level" in parts:
        number = _number(parts["level"])
        return number if number <= 100 else None
    return next((level for name, level in (("top", 100), ("bottom", 0), ("half", 50)) if name in parts), None)


def asked(text: str, session: Any = None, own_voice: Callable[[bool], bool] | None = None) -> dict[str, Any] | None:
    """{"steps"} for a sentence about the volume, the lock or the battery, {"say"} when it can't be done like that, None for anything else.

    ``own_voice`` says whether "mute" alone means HAYAT's own voice (given True: whether "unmute" does). When that voice is off, there is
    nothing of its own to silence, and the computer's sound is meant.
    """
    value = " ".join(str(text or "").split())
    if not value or len(value) > 160:
        return None
    value = _MIND.sub(lambda found: _PLAIN_VERB.get(found["verb"].lower(), found["verb"].lower()), value)
    if _talk_was_of_the_computer(session):
        value = _IT_LOCKED.sub(r"\g<way> the computer", value)
    if found := _one_asked(value, session, own_voice) or _later(value, session):
        return found
    # "Lock the computer and mute the sound", "volume 20, then lock my pc": each part has to be one of these.
    parts = [part for part in _AND_THEN.split(value) if part]
    if len(parts) not in (2, 3):
        return None
    if re.search(rf"(?i)\b{_COMPUTER}\b", value):                      # "mute the computer, then lock it"
        parts = [re.sub(r"(?i)^((?:please\s+)?lock)\s+it\b", r"\1 the computer", part) for part in parts]
    each = [_one_asked(part, session, own_voice) for part in parts]
    return {"steps": [step for found in each for step in found["steps"]]} if all(found and "steps" in found for found in each) else None


_AND_THEN = re.compile(r"(?i)\s*,\s*(?:and\s+|then\s+)*|\s+(?:and\s+then|and|then)\s+")
#: "Lock it in ten minutes", "is it locked now?"
_IT_LOCKED = re.compile(r"(?i)\b(?:(?P<way>(?:un)?lock(?:ed)?|is(?=\s+it\s+(?:\w+\s+)?locked\b))\s+it)\b")


def _talk_was_of_the_computer(session: Any) -> bool:
    """Whether the last request was about this computer, so that "lock it" means the computer and not a door or a file."""
    steps = _steps_before(session)
    return bool(steps.keys() & {"lock_computer", "battery_status"} or steps.keys() & set(TOOL_NAMES) and re.search(rf"(?i)\b{_COMPUTER}\b", _said_before(session)))


def _one_asked(value: str, session: Any, own_voice: Callable[[bool], bool] | None) -> dict[str, Any] | None:
    return _lock_asked(value) or _battery_asked(value, session) or _volume_asked(value, session, own_voice)


def _points(parts: dict[str, str]) -> int:
    """How far up or down: the number given, "a bit", "a lot", or a plain step."""
    return min(_number(parts["by"]), 100) if "by" in parts else LITTLE if "little" in parts else LOT if "lot" in parts else STEP


def _said_before(session: Any) -> str:
    return str(getattr(session, "last_user_input", "") or "")


def _step(tool: str, **arguments: Any) -> dict[str, Any]:
    return {"steps": [(tool, arguments)]}


def _lock_asked(value: str) -> dict[str, Any] | None:
    if _match(_LOCKS, value) is not None:
        return _step("lock_computer")
    if _match(_IS_LOCKED, value) is not None:
        return _step("lock_computer", only_look=True)
    if _match(_UNLOCKS, value) is not None:
        return {"say": "I can't unlock it: Windows wants your PIN, face or fingerprint at the lock screen itself."}
    return None


def _later(value: str, session: Any) -> dict[str, Any] | None:
    """What to say to "lock it in ten minutes" or "volume down at 10 pm": these happen at once or not at all."""
    for pattern in _LATER:
        if not (found := pattern.match(value)):
            continue
        now, when = found["now"].strip(" ,"), found["later"].strip(" .,").lower()
        asks = _lock_asked(now) or _volume_asked(now, session, None) or {}
        tool, arguments = (asks.get("steps") or [("", {})])[0]
        if tool != "volume_set" and (tool != "lock_computer" or arguments):
            continue
        locks = tool == "lock_computer"
        if when.startswith("before") and not locks:
            return asks                                               # "turn it down before the baby wakes up" is now
        if when.startswith(("until", "till")) and not locks:
            return {"say": "I can change the volume only at the moment you ask me, and not back by myself later. Say it for now, and tell me again when it should change back."}
        said = f"I can {'lock the computer' if locks else 'change the volume'} only at the moment you ask me."
        if re.match(r"(?:in|at|tonight|tomorrow)\b", when):
            what = re.sub(_LEAD, "", now, flags=re.I)
            what = what[:1].lower() + what[1:] if re.match(r"(?i)(?:turn|set|put|raise|lower|increase|reduce|decrease|(?:un)?mute|lock|crank|silence)\b", what) else "change the volume"
            return {"say": f"{said} I can remind you, though: say “remind me {when} to {what}”."}
        return {"say": said + (" Windows can do it by itself when you walk away with your phone (Dynamic lock): say “open sign-in options”." if locks else "")}
    return None


def _battery_asked(value: str, session: Any) -> dict[str, Any] | None:
    if _match(_WATCH_BATTERY, value) is not None:
        return {"say": "I can't watch the battery for you. Windows itself warns you when it runs low, and I can tell you how full it is whenever you ask."}
    for about, patterns in _BATTERY:
        if (parts := _match(patterns, value)) is None:
            continue
        # "What's the battery life?" and "is it charging?" right after talk about a phone are about the phone; "how much battery is left?" is not.
        # "When will it be full?" says nothing of a battery: it needs one just before.
        named, general = re.search(rf"(?i)\b{_COMPUTER}\b", value), about or re.search(r"(?i)\blife\b", value)
        if not named and general and _NOT_THIS_BATTERY.search(_said_before(session)):
            return None
        if parts.get("what") == "it" and not re.search(r"(?i)charg|batter|plugged|power|mains", value) and "battery_status" not in _steps_before(session):
            return None
        return _step("battery_status", **({"about": about} if about else {}))
    return None


def _volume_asked(value: str, session: Any, own_voice: Callable[[bool], bool] | None) -> dict[str, Any] | None:
    before = _said_before(session)

    def meant(parts: dict[str, str]) -> bool:
        """Whether this is the computer's sound. HAYAT's own player takes "mute it" and a level for its video (app/video_workflow.py); "turn it
        down" after a question about an offer or the heating is about those."""
        what, way = parts.get("what", ""), parts.get("way", "")
        its_video = bool(getattr(session, "last_video", None)) and (_IT.match(what) or "video" in what) and way not in _LOUDER | {"down", "quieter", "softer", "loud"}
        return not (its_video or _IT.match(what) and way in ("up", "down") and _NOT_SOUND.search(before))

    if (parts := _match(_TO_THE_END, value)) and meant(parts):
        return _step("volume_set", level=100 if parts["way"] == "up" else 0)
    if (parts := _match(_SETS, value)) and meant(parts):
        # "It" to a number is the sound only right after the sound was changed: "set it to 30" may be a timer. "Volume 3" may be a book.
        unclear = _IT.match(parts.get("what", "")) and _volume_before(session) is None or "alone" in parts and _NOT_LOUDNESS.search(before)
        if unclear:
            return None
        if (level := _level(parts)) is None:
            return None if "alone" in parts else {"say": "The volume goes from 0 to 100: say “max volume” for the loudest."}
        return _step("volume_set", level=level)
    if (parts := _match(_MOVES, value)) and meant(parts):
        # "It's too loud" after "How is the new fan?" answers that question.
        if parts["way"] in ("loud", "quiet") and (_IT.match(parts.get("what", "it")) and str(getattr(session, "last_response", "") or "").rstrip().endswith("?")):
            return None
        return _step("volume_set", change=_points(parts) * (1 if parts["way"] in _LOUDER else -1))
    if (parts := _match(_MUTES, value)) and meant(parts):
        return _step("volume_set", mute=parts["way"] not in ("unmute", "un-mute", "on"))
    if own_voice is not None and (parts := _match(_JUST_MUTE, value)) and not own_voice(parts["way"] != "mute"):
        return _step("volume_set", mute=parts["way"] == "mute")
    if (parts := _match(_IS_MUTED, value)) and meant(parts):
        return _step("volume_read", about="on" if parts.get("state") == "on" else "muted")
    if _match(_NO_SOUND, value) is not None:
        return _step("volume_read", about="no_sound")
    if (parts := _match(_READS, value)) is not None and meant(parts) and not (re.search(r"(?i)\bvolume\b", value) and not re.search(rf"(?i)\b{_COMPUTER}\b", value) and _NOT_LOUDNESS.search(before)):
        return _step("volume_read")
    return _goes_on(value, session)


# "A bit more", "again", "make it 60" right after the volume was changed.
_MORE = _any(rf"(?:(?:still|even|and)\s+)*(?:(?P<little>{_LITTLE})\s+|(?P<lot>{_LOT})\s+)?(?:more|further)", r"(?P<again>(?:once\s+|do\s+(?:it|that)\s+)?(?:again|more\s+time)|once\s+more|one\s+more\s+time|keep\s+going)")
_MOVE_IT = _any(rf"(?P<way>raise|increase|lower|reduce|decrease)\s+it{_BY}", rf"(?:make\s+it\s+)?{_BEFORE_WORD}(?P<way>higher|lower)")
_MAKE_IT = _any(rf"(?:(?:make|set|put|turn)\s+it\s+(?:to\s+|at\s+)?|(?:no\s*,\s*)?(?:to|at)\s+)(?P<level>{_NUMBER}){_PERCENT}", rf"(?P<level>{_NUMBER})\s*(?:%|per\s?cent)")


def _steps_before(session: Any) -> dict[str, dict[str, Any]]:
    """The tools of the last request with their arguments, when a rule read it."""
    steps = (getattr(getattr(session, "last_intent", None), "entities", None) or {}).get("plain_steps") or []
    return {str(tool): dict(arguments) for tool, arguments in steps}


def _volume_before(session: Any) -> dict[str, Any] | None:
    """What was just asked of the volume, when that was the last request."""
    steps = _steps_before(session)
    return steps.get("volume_set", steps.get("volume_read"))


def _goes_on(value: str, session: Any) -> dict[str, Any] | None:
    last = _volume_before(session)
    if last is None:
        return None
    if (parts := _match(_MAKE_IT, value)) and (level := _level(parts)) is not None:
        return _step("volume_set", level=level)
    if parts := _match(_MOVE_IT, value):
        return _step("volume_set", change=_points(parts) * (1 if parts["way"] in _LOUDER else -1))
    if (parts := _match(_MORE, value)) is not None and (change := last.get("change", 0 if last else STEP)):         # after "how loud is it?", more is louder
        points = abs(change) if "again" in parts else _points(parts)
        return _step("volume_set", change=points if change > 0 else -points)
    return None


def asked_for(intent: Any, tool: str, arguments: dict[str, Any]) -> bool:
    """Whether the person's own sentence asked for exactly this step: a rule above read it, the brain planned nothing."""
    steps = (getattr(intent, "entities", None) or {}).get("plain_steps") or []
    return tool in TOOL_NAMES and any(name == tool and dict(given) == dict(arguments or {}) for name, given in steps)
