"""Timers, alarms and reminders as registered tools: they pass the same gate as everything else and are logged.

Setting, cancelling and snoozing write HAYAT's own store (filesystem_write_project, as the business ledger's work
timer does); listing reads it. A web page or background work cannot set one: the authority kernel refuses untrusted
and background principals. What goes off is said (app/reminders.py); nothing is run.

What these tools did is said here too (``report``), the same whether the owner's words named the tool or the brain planned it: a
reminder the brain had set was read out as "ID: reminder-6ce0e548 Kind: reminder Words: ..." (23 December 2026).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app import repeats
from app.reminders import Reminders, say_duration, say_repeat, say_time
from app.tools.registry import ToolRegistry

REPEAT_HELP = repeats.HELP
#: The tool-call form of a repeat rule, and back.
repeat_text, repeat_rule = repeats.to_text, repeats.from_text


def _local(at: str) -> datetime:
    try:
        moment = datetime.fromisoformat(str(at).strip())
    except ValueError as exc:
        raise ValueError("Give the time as a local date and time, e.g. 2026-11-29T07:30.") from exc
    return moment if moment.tzinfo is not None else moment.astimezone()


def shown(row: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """A stored timer, alarm or reminder with its time said for a person."""
    now = now or datetime.now().astimezone()
    due = datetime.fromisoformat(row["due_at"])
    left = max(0, int((due - now).total_seconds()))
    days = (due.astimezone(now.tzinfo).date() - now.date()).days
    return {"id": row["id"], "kind": row["kind"], "label": row.get("label") or "", "words": row.get("words") or "",
            # Friday is in two days on a Wednesday, whatever the hour.
            "goes_off": say_time(due, now), "left": f"{days} days" if left >= 2 * 86400 else say_duration(left), "seconds_left": left,
            "repeats": say_repeat(row.get("repeat")), "seconds": row.get("seconds"),
            "at": due.astimezone(now.tzinfo).isoformat(timespec="seconds"), "repeat": repeat_text(row.get("repeat"))}


# ---------------------------------------------------------------------------------------------------- saying what was done

#: Said with every alarm, and with a reminder far ahead: what makes it go off, honestly.
WHILE_RUNNING = "It goes off while HAYAT is running; if HAYAT is closed then, I'll tell you as soon as it starts again."


def _again(row: dict[str, Any]) -> str:
    return f", {row['repeats']}" if row.get("repeats") else ""


def _stop(text: str) -> str:
    """The text as a sentence: "It's 9 AM.." had two full stops."""
    text = text.rstrip()
    return text if text.endswith((".", "!", "?", "…")) else f"{text}."


def _listed(parts: list[str]) -> str:
    return ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else parts[0]


def set_text(rows: list[dict[str, Any]], *, changed: bool = False) -> str:
    """What was set: one timer, alarm or reminder, or the same one at several hours."""
    row, now = rows[0], "Changed: " if changed else ""
    if row["kind"] == "timer":
        name, length = row.get("label") or "", say_duration(row["seconds"])
        set_to = f"{now}the {name + ' ' if name else ''}timer now runs for {length}" if changed else f"Timer set: {name + ', ' if name else ''}{length}"
        return f"{set_to}. It goes off at {row['goes_off']}."
    hours = _listed([str(each["goes_off"]) for each in rows]).replace(" and ", " and at ").replace(", ", ", at ") if len(rows) > 1 else str(row["goes_off"])
    if row["kind"] == "alarm":
        return (f"{now}{'your alarm is ' if changed else 'Alarm ' if len(rows) == 1 else 'Alarms '}set for {hours}" + (f" ({row['label']})" if row.get("label") else "")
                + f"{_again(row)}. {WHILE_RUNNING}")
    # "At 7:00 PM tomorrow (in 40 hours 35 minutes)": tomorrow says it better.
    how_long = "" if 20 * 3600 <= int(row.get("seconds_left") or 0) < 2 * 86400 else f" ({'in' if len(rows) == 1 else 'the first in'} {row['left']})"
    text = f"{now}I'll remind you at {hours}{how_long}{_again(row)}"
    text = _stop(f"{text}: {row['words']}" if row.get("words") else text)
    return f"{text} {WHILE_RUNNING}" if row.get("repeats") or int(row.get("seconds_left") or 0) >= 8 * 3600 else text


def _short(row: dict[str, Any]) -> str:
    """One of several, to tell it from the others: "drink water (at 3:00 PM, every 30 minutes)"."""
    when = f"{row['left']} left" if row["kind"] == "timer" else f"at {row['goes_off']}{_again(row)}"
    name = row.get("words") or row.get("label") or ""
    return f"{name} ({when})" if name else when


def which_text(rows: list[dict[str, Any]], action: str = "cancel") -> str:
    """Several fit what was named: which one is meant?"""
    return (f"{'Which one should I ' + action + '?'} {len(rows)} {rows[0]['kind']}s fit:\n" + "\n".join(f"{number}. {_short(row)}" for number, row in enumerate(rows[:9], 1))
            + "\nSay its number or name, or “all of them”.")


def cancelled_text(kind: str, rows: list[dict[str, Any]], named: str = "") -> str:
    if not rows:
        return {"timer": f"No {named + ' ' if named else ''}timer is running.",
                "alarm": f"You have no alarm{' for ' + named if named else ''} set.",
                "reminder": f"I have no reminder{' about ' + named if named else ''} to cancel."}[kind or "timer"]
    if len(rows) > 1:
        told = [_short(row) for row in rows[:5]] + ([f"{len(rows) - 5} more"] if len(rows) > 5 else [])
        return f"Cancelled {len(rows)} {kind}s: {_listed(told)}."
    row = rows[0]
    if kind == "timer":
        return (f"Stopped the {row['label']} timer" if row.get("label") else "Stopped your timer") + f" ({row['left']} were left)."
    if kind == "alarm":
        return f"Cancelled your alarm for {row['goes_off']}{_again(row)}" + (f" ({row['label']})." if row.get("label") else ".")
    return _stop(f"Cancelled the reminder for {row['goes_off']}{_again(row)}" + (f": {row['words']}" if row.get("words") else ""))


def list_text(kind: str, rows: list[dict[str, Any]]) -> str:
    if not rows:
        return {"timer": "No timers are running.", "alarm": "You have no alarms set.",
                "reminder": "You have no reminders set."}.get(kind, "No timers, alarms or reminders are set.")
    lines = []
    for row in rows:
        if row["kind"] == "timer":
            lines.append(f"Timer{' ' + row['label'] if row.get('label') else ''}: {row['left']} left (goes off at {row['goes_off']}).")
        elif row["kind"] == "alarm":
            lines.append(f"Alarm{' (' + row['label'] + ')' if row.get('label') else ''}: {row['goes_off']}{_again(row)}.")
        else:
            lines.append(_stop(f"Reminder at {row['goes_off']}{_again(row)}: {row.get('words') or 'your reminder'}"))
    return "\n".join(lines)


SETS = ("countdown_timer_start", "alarm_set", "reminder_set")
CANCELS = {"countdown_timer_cancel": "timer", "alarm_cancel": "alarm", "reminder_cancel": "reminder"}


def rows_set(history: Any) -> list[dict[str, Any]]:
    """The timers, alarms and reminders a finished task set and did not cancel again."""
    rows: list[dict[str, Any]] = []
    for event in history or []:
        output = (event.get("result") or {}).get("output") if (event.get("result") or {}).get("success") else None
        if event.get("tool") in SETS and isinstance(output, dict):
            rows.append(output)
        elif event.get("tool") in CANCELS and isinstance(output, dict):
            gone = {row["id"] for row in output.get("cancelled") or []}
            rows = [row for row in rows if row["id"] not in gone]
    return rows


def report(history: Any) -> str:
    """What the reminder tools did, in plain words; empty when the task ran any other tool, whose own words come first."""
    lines: list[str] = []
    events = [event for event in history or [] if event.get("tool")]
    if not events or any(event["tool"] not in {*SETS, *CANCELS, "reminders_list", "reminder_snooze"} for event in events):
        return ""
    together: list[dict[str, Any]] = []

    def say_together() -> None:
        if together:
            lines.append(set_text(together))
            together.clear()

    for event in events:
        result, tool = event.get("result") or {}, event["tool"]
        output = result.get("output")
        if not result.get("success") or not isinstance(output, dict):
            say_together()
            lines.append(f"I couldn't do that: {result.get('error') or 'it did not work'}")
        elif tool in SETS:
            if together and any(together[0].get(key) != output.get(key) for key in ("kind", "words", "label", "repeats")):
                say_together()
            together.append(output)
        else:
            say_together()
            if tool in CANCELS:
                about = str((event.get("arguments") or {}).get("about") or (event.get("arguments") or {}).get("label") or "")
                lines.append(which_text(output["which"]) if output.get("which") else cancelled_text(CANCELS[tool], output["cancelled"], about))
            elif tool == "reminders_list" and event is events[-1]:
                lines.append(list_text(str((event.get("arguments") or {}).get("kind") or ""), output["pending"]))
            elif tool == "reminder_snooze":
                lines.append(snoozed_text(output["snoozed"]))
    say_together()
    return "\n".join(lines)


def snoozed_text(row: dict[str, Any] | None) -> str:
    return f"Snoozed: it goes off again at {row['goes_off']}." if row else "Nothing went off in the last 15 minutes, so there is nothing to snooze."


# ------------------------------------------------------------------------------------------------------------ the tools


def register_reminder_tools(registry: ToolRegistry, reminders: Reminders) -> None:
    def schema(properties: dict, required: tuple = ()) -> dict:
        return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}

    name = {"type": "string", "maxLength": 60}
    words = {"type": "string", "maxLength": 200}
    when = {"type": "string", "minLength": 10, "maxLength": 40}
    repeat = {"type": "string", "maxLength": 90}
    every = {"type": "boolean"}
    ids = {"type": "array", "items": {"type": "string", "maxLength": 60}, "maxItems": 50}
    write, read = "filesystem_write_project", "filesystem_read"

    def countdown_timer_start(seconds: int, label: str = "") -> dict[str, Any]:
        length = int(seconds)
        if not 1 <= length <= Reminders.LONGEST_TIMER:
            raise ValueError("A timer runs from 1 second to 7 days.")
        row = reminders.add("timer", reminders.clock() + timedelta(seconds=length), label=label.strip(), seconds=length)
        return shown(row)

    def cancel(kind: str, named: str, every: bool, ids: list[str] | None) -> dict[str, Any]:
        """The one that is meant. When several fit, none of them is cancelled: "the water reminder" was two, and both were gone."""
        found = reminders.matching(kind=kind, about=named, every=True, ids=ids or None)
        if len(found) > 1 and not every and not ids:
            return {"cancelled": [], "which": [shown(row) for row in found]}
        return {"cancelled": [shown(row) for row in reminders.cancel(kind=kind, ids=[str(row["id"]) for row in found])] if found else []}

    def countdown_timer_cancel(label: str = "", every: bool = False, ids: list[str] | None = None) -> dict[str, Any]:
        return cancel("timer", label, every, ids)

    def alarm_set(at: str, label: str = "", repeat: str = "") -> dict[str, Any]:
        return shown(reminders.add("alarm", _local(at), label=label.strip(), repeat=repeat_rule(repeat)))

    def alarm_cancel(label: str = "", every: bool = False, ids: list[str] | None = None) -> dict[str, Any]:
        return cancel("alarm", label, every, ids)

    def reminder_set(words: str, at: str, repeat: str = "") -> dict[str, Any]:
        return shown(reminders.add("reminder", _local(at), words=words.strip(), repeat=repeat_rule(repeat)))

    def reminder_cancel(about: str = "", every: bool = False, ids: list[str] | None = None) -> dict[str, Any]:
        return cancel("reminder", about, every, ids)

    def reminders_list(kind: str = "") -> dict[str, Any]:
        if kind not in {"", "timer", "alarm", "reminder"}:
            raise ValueError('kind is "timer", "alarm", "reminder" or empty for all.')
        return {"pending": [shown(row) for row in reminders.pending(kind)]}

    def reminder_snooze(minutes: int = 9) -> dict[str, Any]:
        if not 1 <= int(minutes) <= 120:
            raise ValueError("Snooze for 1 to 120 minutes.")
        row = reminders.snooze(int(minutes) * 60)
        return {"snoozed": shown(row) if row else None}

    def reg(tool: str, description: str, properties: dict, required: tuple, category: str, handler) -> None:
        registry.register(tool, description, schema(properties, required), "low", category, handler)

    reg("countdown_timer_start", "Start a countdown timer that goes off after the given number of seconds, with an "
        "optional name (\"tea\"). When it is done HAYAT says so in the chat, aloud and with a chime. Not a client's "
        "work timer.", {"seconds": {"type": "integer", "minimum": 1, "maximum": Reminders.LONGEST_TIMER},
                        "label": name}, ("seconds",), write, countdown_timer_start)
    several = "When several fit, none is cancelled and they are listed under `which`: ask which one is meant, then give its id in `ids`."
    reg("countdown_timer_cancel", f"Stop a countdown timer: the one named, the only one, those with the given ids, or every one. {several}",
        {"label": name, "every": every, "ids": ids}, (), write, countdown_timer_cancel)
    reg("alarm_set", "Set an alarm for a local date and time (ISO 8601), with an optional name. " + REPEAT_HELP,
        {"at": when, "label": name, "repeat": repeat}, ("at",), write, alarm_set)
    reg("alarm_cancel", f"Cancel an alarm: the one with this name or hour (\"7 am\"), the only one, those with the given ids, or every one. {several}",
        {"label": name, "every": every, "ids": ids}, (), write, alarm_cancel)
    reg("reminder_set", "Remind the owner at a local date and time (ISO 8601) with their own words. The words are "
        "said, never run as a task. " + REPEAT_HELP, {"words": words, "at": when, "repeat": repeat}, ("words", "at"),
        write, reminder_set)
    reg("reminder_cancel", f"Cancel a reminder: the one with these words, this hour or day, the only one, those with the given ids, or every one. {several}",
        {"about": words, "every": every, "ids": ids}, (), write, reminder_cancel)
    reg("reminders_list", "List the countdown timers, alarms and reminders that are set, with when each goes off "
        "and how long is left.", {"kind": {"type": "string", "enum": ["", "timer", "alarm", "reminder"]}}, (), read,
        reminders_list)
    reg("reminder_snooze", "Make the timer, alarm or reminder that went off in the last 15 minutes go off again "
        "after the given minutes.", {"minutes": {"type": "integer", "minimum": 1, "maximum": 120}}, (), write,
        reminder_snooze)
