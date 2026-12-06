"""Timers, alarms and reminders as registered tools: they pass the same gate as everything else and are logged.

Setting, cancelling and snoozing write HAYAT's own store (filesystem_write_project, as the business ledger's work
timer does); listing reads it. A web page or background work cannot set one: the authority kernel refuses untrusted
and background principals. What goes off is said (app/reminders.py); nothing is run.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.reminders import Reminders, say_duration, say_repeat, say_time
from app.tools.registry import ToolRegistry

#: How a repeat is written in a tool call: "day", "weekday", "week:<0-6, Monday first>" or "interval:<seconds>".
REPEAT_HELP = 'Optional repeat: "day", "weekday", "week:N" (N = 0 for Monday to 6 for Sunday) or "interval:SECONDS".'


def repeat_rule(text: str) -> dict[str, Any] | None:
    value = str(text or "").strip().lower()
    if not value:
        return None
    if value in {"day", "daily"}:
        return {"every": "day"}
    if value in {"weekday", "weekdays"}:
        return {"every": "weekday"}
    kind, _, number = value.partition(":")
    if kind == "week" and number.isdigit() and 0 <= int(number) <= 6:
        return {"every": "week", "weekday": int(number)}
    if kind == "interval" and number.isdigit() and int(number) >= 60:
        return {"every": "interval", "seconds": int(number)}
    raise ValueError(REPEAT_HELP)


def repeat_text(rule: dict[str, Any] | None) -> str:
    """The tool-call form of a repeat rule (the inverse of repeat_rule)."""
    if not rule:
        return ""
    every = rule.get("every")
    if every == "week":
        return f"week:{int(rule.get('weekday', 0))}"
    if every == "interval":
        return f"interval:{int(rule.get('seconds') or 3600)}"
    return str(every or "")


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
    return {"id": row["id"], "kind": row["kind"], "label": row.get("label") or "", "words": row.get("words") or "",
            "goes_off": say_time(due, now), "left": say_duration(left), "seconds_left": left,
            "repeats": say_repeat(row.get("repeat")), "seconds": row.get("seconds")}


def register_reminder_tools(registry: ToolRegistry, reminders: Reminders) -> None:
    def schema(properties: dict, required: tuple = ()) -> dict:
        return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}

    name = {"type": "string", "maxLength": 60}
    words = {"type": "string", "maxLength": 200}
    when = {"type": "string", "minLength": 10, "maxLength": 40}
    repeat = {"type": "string", "maxLength": 20}
    every = {"type": "boolean"}
    write, read = "filesystem_write_project", "filesystem_read"

    def countdown_timer_start(seconds: int, label: str = "") -> dict[str, Any]:
        length = int(seconds)
        if not 1 <= length <= Reminders.LONGEST_TIMER:
            raise ValueError("A timer runs from 1 second to 7 days.")
        row = reminders.add("timer", reminders.clock() + timedelta(seconds=length), label=label.strip(), seconds=length)
        return shown(row)

    def countdown_timer_cancel(label: str = "", every: bool = False) -> dict[str, Any]:
        return {"cancelled": [shown(row) for row in reminders.cancel(kind="timer", label=label, every=every)]}

    def alarm_set(at: str, label: str = "", repeat: str = "") -> dict[str, Any]:
        return shown(reminders.add("alarm", _local(at), label=label.strip(), repeat=repeat_rule(repeat)))

    def alarm_cancel(label: str = "", every: bool = False) -> dict[str, Any]:
        return {"cancelled": [shown(row) for row in reminders.cancel(kind="alarm", label=label, every=every)]}

    def reminder_set(words: str, at: str, repeat: str = "") -> dict[str, Any]:
        return shown(reminders.add("reminder", _local(at), words=words.strip(), repeat=repeat_rule(repeat)))

    def reminder_cancel(about: str = "", every: bool = False) -> dict[str, Any]:
        return {"cancelled": [shown(row) for row in reminders.cancel(kind="reminder", about=about, every=every)]}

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
    reg("countdown_timer_cancel", "Stop a countdown timer: the one named, the soonest, or every one.",
        {"label": name, "every": every}, (), write, countdown_timer_cancel)
    reg("alarm_set", "Set an alarm for a local date and time (ISO 8601), with an optional name. " + REPEAT_HELP,
        {"at": when, "label": name, "repeat": repeat}, ("at",), write, alarm_set)
    reg("alarm_cancel", "Cancel an alarm: the one named, the soonest, or every one.",
        {"label": name, "every": every}, (), write, alarm_cancel)
    reg("reminder_set", "Remind the owner at a local date and time (ISO 8601) with their own words. The words are "
        "said, never run as a task. " + REPEAT_HELP, {"words": words, "at": when, "repeat": repeat}, ("words", "at"),
        write, reminder_set)
    reg("reminder_cancel", "Cancel a reminder: the one whose words contain the text, the soonest, or every one.",
        {"about": words, "every": every}, (), write, reminder_cancel)
    reg("reminders_list", "List the countdown timers, alarms and reminders that are set, with when each goes off "
        "and how long is left.", {"kind": {"type": "string", "enum": ["", "timer", "alarm", "reminder"]}}, (), read,
        reminders_list)
    reg("reminder_snooze", "Make the timer, alarm or reminder that went off in the last 15 minutes go off again "
        "after the given minutes.", {"minutes": {"type": "integer", "minimum": 1, "maximum": 120}}, (), write,
        reminder_snooze)
