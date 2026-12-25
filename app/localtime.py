"""A time HAYAT stored, as the owner's own calendar and clock have it.

Records are stored in UTC. Cut to their first ten characters they gave the day in Greenwich: a page read at 6:40 PM
in Phoenix on December 20 was cited as "retrieved 2026-12-21", and the Mind window's "Last talked about" was seven
hours ahead (live audit, 2026-12-20). Times of events in the world (a quake, a market's close) stay in UTC and say so.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime, tzinfo
from typing import Any


def moment(value: Any, zone: tzinfo | None = None) -> datetime | None:
    """A stored time on this computer's clock (or in ``zone``); a time without an offset was stored in UTC."""
    text = str(value or "").strip()
    if not text or re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None                                     # a calendar day has no time to move
    try:
        found = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (found if found.tzinfo is not None else found.replace(tzinfo=UTC)).astimezone(zone)


def day(value: Any, zone: tzinfo | None = None) -> str:
    """'2026-12-20' for the moment stored as '2026-12-21T01:40:12+00:00'; a value that is no time is cut as it stands."""
    found = moment(value, zone)
    return found.strftime("%Y-%m-%d") if found is not None else str(value or "")[:10]


def minute(value: Any, zone: tzinfo | None = None, *, seconds: bool = False) -> str:
    """'2026-12-20 18:40', the day and the time of day."""
    found = moment(value, zone)
    if found is None:
        return str(value or "")[:19 if seconds else 16].replace("T", " ")
    return found.strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M")
