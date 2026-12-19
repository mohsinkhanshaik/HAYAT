"""A prediction is kept exactly as it was made, and it is scored once (2026-12-12).

HAYAT keeps three records of its own predictions:

- forecasts it gave in conversation, judged by the owner (app/forecasts.py);
- market odds and ranges, scored against later prices (app/market_intelligence.py);
- its guess of what the owner will ask about next, scored by the next request (app/situation.py).

A track record is worth something only if no prediction is rewritten after its outcome is known. HAYAT's code never
did that, but nothing stopped it: an UPDATE that touched a forecast's text, its odds or a score would have gone
through without a word. The triggers installed here refuse it in the database itself, for every writer.

What stays open, on purpose: the owner's own verdict on a conversation forecast can be corrected, process flags
(such as "a lookup was queued") can change, and rows can be deleted, so the owner can still erase their data.
"""
from __future__ import annotations

import re
import sqlite3
from collections.abc import Sequence

#: The messages SQLite raises (sqlite3.IntegrityError) when a rewrite is refused.
KEPT_AS_MADE = "a recorded prediction is kept as it was made"
SCORED_ONCE = "a scored prediction keeps its score"

_NAME = re.compile(r"[a-z_][a-z0-9_]*")


def _name(value: str) -> str:
    """Only plain column and table names reach the SQL below: they are constants of HAYAT's code, never input."""
    if not _NAME.fullmatch(value):
        raise ValueError(f"not a plain SQL name: {value!r}")
    return value


def _changed(columns: Sequence[str]) -> str:
    return " OR ".join(f"NEW.{_name(column)} IS NOT OLD.{_name(column)}" for column in columns)


def guard(db: sqlite3.Connection, table: str, *, made: Sequence[str], scored: Sequence[str] = (),
          scored_flag: str = "") -> None:
    """Keep `made` columns as they were inserted; once `scored_flag` is set (not NULL, not 0), keep `scored` too.

    Idempotent (CREATE TRIGGER IF NOT EXISTS), so it runs on every database, old ones included, when it is opened."""
    table = _name(table)
    if not made:
        raise ValueError("a guarded table needs the columns that make up the prediction")
    db.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_kept_as_made BEFORE UPDATE ON {table} "
               f"WHEN {_changed(made)} BEGIN SELECT RAISE(ABORT, '{KEPT_AS_MADE}'); END")
    if scored:
        flag = _name(scored_flag)
        db.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_scored_once BEFORE UPDATE ON {table} "
                   f"WHEN COALESCE(OLD.{flag}, 0) != 0 AND ({_changed(scored)}) "
                   f"BEGIN SELECT RAISE(ABORT, '{SCORED_ONCE}'); END")


def guarded(db: sqlite3.Connection, table: str) -> set[str]:
    """Which of this module's triggers a table has (for status reports and tests)."""
    rows = db.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name=?", (_name(table),)).fetchall()
    names = {str(row[0]) for row in rows}
    return {kind for kind in ("kept_as_made", "scored_once") if f"{table}_{kind}" in names}
