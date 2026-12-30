"""How accurate and how useful HAYAT has been, from records only (2026-11-21).

"How useful are you?" had no answer: the measurements existed, each behind its own question. This reads them together:

* replies the owner judged (👍 Helpful / 👎 Wrong, "that's wrong, ..."), and how his corrections checked out against
  sources (app/owner_feedback.py);
* forecasts the owner judged when they came due (app/forecasts.py);
* the latest measured scorecard: held-out accuracy, hallucination rate, calibration, prediction lift
  (app/cognitive_scorecard.py);
* whether tool calls that started also finished, from the event log.

Nothing here is HAYAT grading itself, and a part with no record says "not measured" instead of a number.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from app.logging import log_swallowed
from app.localtime import day as local_day

_log = logging.getLogger(__name__)
#: How far back tool calls are counted.
TOOL_DAYS = 14


def _percent(value: float | None) -> str:
    return f"{value * 100:.0f}%" if value is not None else "not measured"


def _replies(runtime: Any) -> dict[str, Any]:
    from app.owner_feedback import OwnerFeedback

    memory = getattr(runtime, "memory", None)
    if memory is None:
        return {"judged": 0}
    rows = OwnerFeedback.beside(memory).rows(5000)
    wrong = sum(row["rating"] < 0 for row in rows)
    checked = [row.get("check_status") for row in rows if row.get("check_status") in {"agrees", "disagrees", "unclear"}]
    return {"judged": len(rows), "right": len(rows) - wrong, "wrong": wrong,
            "right_rate": round((len(rows) - wrong) / len(rows), 3) if rows else None,
            "corrections_checked": len(checked), "corrections_supported": checked.count("agrees"),
            "corrections_against": checked.count("disagrees")}


def _forecasts(runtime: Any) -> dict[str, Any]:
    ledger = getattr(runtime, "forecasts", None)
    return ledger.stats() if ledger is not None else {"kept": 0, "judged": 0, "hit_rate": None}


def _measured(runtime: Any) -> dict[str, Any]:
    scorecard = getattr(runtime, "scorecard", None)
    return scorecard.status() if scorecard is not None else {"measured": "never"}


def _tools(runtime: Any, now: datetime) -> dict[str, Any]:
    path = getattr(getattr(runtime, "events", None), "path", None)
    if not path or not Path(path).exists():
        return {"started": 0}
    since = (now - timedelta(days=TOOL_DAYS)).isoformat()
    finished = failed = refused = 0
    try:
        with closing(sqlite3.connect(f"{Path(path).as_uri()}?mode=ro", uri=True, timeout=5)) as db:
            for kind, payload in db.execute("SELECT event_type, payload_json FROM events WHERE timestamp>=? AND "
                                            "event_type IN ('TOOL_COMPLETED','TOOL_FAILED')", (since,)):
                if kind == "TOOL_COMPLETED":
                    finished += 1
                    continue
                try:
                    started = bool(json.loads(payload or "{}").get("started"))
                except ValueError:
                    started = False
                failed, refused = failed + started, refused + (not started)
    except sqlite3.Error:
        log_swallowed(_log, "counting tool calls for the usefulness report", level=logging.WARNING)
        return {"started": 0, "error": "the event log could not be read"}
    started = finished + failed
    return {"days": TOOL_DAYS, "started": started, "finished": finished, "failed": failed,
            "refused_before_starting": refused, "finished_rate": round(finished / started, 3) if started else None}


def usefulness_report(runtime: Any, now: datetime | None = None) -> dict[str, Any]:
    """Every recorded measure of how right and how useful HAYAT has been, with what is not measured said plainly."""
    now = now or datetime.now(UTC)
    replies, forecasts, measured, tools = _replies(runtime), _forecasts(runtime), _measured(runtime), _tools(runtime, now)
    lines = ["How accurate and useful I have been, from records only (I do not grade myself):"]
    if replies["judged"]:
        line = (f"- Replies you judged: {replies['right']} right, {replies['wrong']} wrong or misunderstood "
                f"({_percent(replies['right_rate'])} right of {replies['judged']}).")
        if replies["corrections_checked"]:
            line += (f" Of {replies['corrections_checked']} of your corrections checked against sources, "
                     f"{replies['corrections_supported']} were supported and {replies['corrections_against']} sided "
                     "with my original reply.")
        lines.append(line)
    else:
        lines.append("- Replies you judged: none yet. Press 👍 Helpful or 👎 Wrong under a reply, or say \"that's wrong, "
                     "…\" or \"good answer\", and it is kept here.")
    if forecasts.get("judged"):
        verdicts = forecasts.get("by_verdict") or {}
        lines.append(f"- Forecasts: {forecasts['kept']} kept; you judged {forecasts['judged']}: {verdicts.get('right', 0)} "
                     f"right, {verdicts.get('partly', 0)} partly, {verdicts.get('wrong', 0)} wrong "
                     f"(hit rate {_percent(forecasts.get('hit_rate'))})"
                     + (f"; {forecasts['due_now']} due for your verdict now." if forecasts.get("due_now") else "."))
    else:
        lines.append(f"- Forecasts: {forecasts.get('kept', 0)} kept, none judged yet, so their accuracy is not measured.")
    if measured.get("measured_at"):
        parts = [f"held-out accuracy {_percent(measured.get('held_out_accuracy'))}",
                 f"reasoning accuracy {_percent(measured.get('reasoning_accuracy'))}",
                 f"hallucination rate {_percent(measured.get('hallucination_rate'))}"]
        if measured.get("prediction_lift") is not None:
            parts.append(f"prediction lift {measured['prediction_lift'] * 100:+.0f} points over the usual rate")
        if measured.get("calibration_error") is not None:
            parts.append(f"calibration error {measured['calibration_error']:.3f}")
        lines.append(f"- Last measured on {local_day(measured['measured_at'])}: " + ", ".join(parts) + ".")
    else:
        lines.append("- Abilities: never measured on this computer. Say \"show me your scorecard\" to measure them.")
    if tools.get("started"):
        lines.append(f"- Tools in the last {tools['days']} days: {tools['started']} calls started, {tools['finished']} "
                     f"finished, {tools['failed']} failed ({_percent(tools['finished_rate'])} finished); "
                     f"{tools['refused_before_starting']} {'was' if tools['refused_before_starting'] == 1 else 'were'} "
                     "refused by policy before they started.")
    else:
        lines.append(f"- Tools: no call recorded in the last {TOOL_DAYS} days.")
    speed: dict[str, Any] = {}
    memory = getattr(runtime, "memory", None)
    if hasattr(memory, "path"):
        from app.reply_meter import ReplyMeter

        meter = ReplyMeter.beside(memory)
        speed = meter.report()
        lines.append(meter.line())
    lines.append("Only what you judged or a check measured is counted; everything else is unmeasured, not good or bad.")
    return {"usefulness_report": True, "replies": replies, "forecasts": forecasts, "measured": measured,
            "tools": tools, "speed": speed, "text": "\n".join(lines)}


def register_usefulness_tools(registry: Any, runtime: Callable[[], Any]) -> None:
    registry.register(
        "usefulness_report",
        "How accurate and how useful HAYAT has been, from its records only: replies the owner judged right or wrong "
        "(and how his corrections checked out), forecasts he judged, the latest measured scorecard (held-out accuracy, "
        "hallucination rate, calibration, prediction lift) and whether started tool calls finished. Says what is not "
        "measured; never grades itself.",
        {"type": "object", "properties": {}, "additionalProperties": False},
        "low", "system_read", lambda: usefulness_report(runtime()))
