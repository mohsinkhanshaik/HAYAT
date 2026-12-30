"""What every reply cost: how long it took, and what the brain did for it. Numbers only, never a word of what was said.

HAYAT was measured in test runs and felt slow in use: half of the owner's replies of 26 December 2026 took longer than 78 seconds, a
lesson step five brain calls, and nothing said so until the engine's log was read by hand. Now each turn leaves one row beside the
memory database: seconds, brain calls, tokens read anew and written, tool steps, and which way the message went. "How useful are you?"
and "how fast are you?" are answered from it, and a change that makes replies slower shows within a day.
"""
from __future__ import annotations

import contextvars
import logging
import sqlite3
import statistics
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from app.logging import log_swallowed

_log = logging.getLogger(__name__)
KEEP_DAYS = 120


@dataclass
class Spent:
    """What one turn has cost so far."""

    calls: int = 0
    read: int = 0
    wrote: int = 0
    brain_ms: int = 0
    steps: int = 0


_SPENT: contextvars.ContextVar[tuple[Spent, ...]] = contextvars.ContextVar("hayat_reply_cost", default=())


def note_generation(data: dict[str, Any]) -> None:
    """One brain call of the running turn, with the model server's own counts (app/models/local.py)."""
    whole = int(data.get("prompt_eval_count") or 0)
    for spent in _SPENT.get():
        spent.calls += 1
        spent.read += max(0, whole - int(data.get("prompt_eval_cached_count") or 0))
        spent.wrote += int(data.get("eval_count") or 0)
        spent.brain_ms += round(sum(int(data.get(key) or 0) for key in ("prompt_eval_duration", "eval_duration", "load_duration")) / 1e6)


def note_step() -> None:
    """One tool step of the running turn."""
    for spent in _SPENT.get():
        spent.steps += 1


class ReplyMeter:
    """The rows, one a turn."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    @classmethod
    def beside(cls, memory: Any) -> ReplyMeter:
        return cls(Path(memory.path).with_name("reply_costs.db"))

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE IF NOT EXISTS replies(id INTEGER PRIMARY KEY, at TEXT NOT NULL, seconds REAL NOT NULL, way TEXT NOT NULL, mode TEXT NOT NULL, calls INTEGER, "
                   "read INTEGER, wrote INTEGER, brain_ms INTEGER, steps INTEGER, model TEXT NOT NULL DEFAULT '')")
        return db

    @contextmanager
    def turn(self, about: Any = lambda: {}) -> Iterator[Spent]:
        """Measure what runs inside; ``about()`` gives {"way", "mode", "model"} once it is over."""
        spent, started = Spent(), time.perf_counter()
        token = _SPENT.set((*_SPENT.get(), spent))
        try:
            yield spent
        finally:
            _SPENT.reset(token)
            if not _SPENT.get():                                        # a turn inside a turn belongs to the one around it
                self._keep(round(time.perf_counter() - started, 2), spent, about)

    def _keep(self, seconds: float, spent: Spent, about: Any) -> None:
        try:
            said = {key: str(value or "")[:60] for key, value in dict(about()).items()}
            now = datetime.now(UTC)
            with closing(self._connect()) as db, db:
                db.execute("INSERT INTO replies(at,seconds,way,mode,calls,read,wrote,brain_ms,steps,model) VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (now.isoformat(timespec="seconds"), seconds, said.get("way", ""), said.get("mode", ""), spent.calls, spent.read, spent.wrote, spent.brain_ms,
                            spent.steps, said.get("model", "")))
                db.execute("DELETE FROM replies WHERE at<?", ((now - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds"),))
        except Exception:
            log_swallowed(_log, "keeping what a reply cost")

    def report(self, days: int = 7, now: datetime | None = None) -> dict[str, Any]:
        """Medians of the last days, beside the days before them."""
        now = now or datetime.now(UTC)

        def span(since: datetime, until: datetime) -> dict[str, Any]:
            with closing(self._connect()) as db:
                rows = [dict(row) for row in db.execute("SELECT * FROM replies WHERE at>=? AND at<?", (since.isoformat(timespec="seconds"), until.isoformat(timespec="seconds")))]
            thought = [row for row in rows if row["calls"]]
            if not rows:
                return {"replies": 0}
            waits = sorted(row["seconds"] for row in rows)
            slow: dict[str, list[float]] = {}
            for row in rows:
                slow.setdefault(row["way"], []).append(row["seconds"])
            return {"replies": len(rows), "median_s": round(statistics.median(waits), 1), "slowest_tenth_s": round(waits[int(len(waits) * .9)] if len(waits) > 9 else waits[-1], 1),
                    "with_the_brain": len(thought), "median_with_the_brain_s": round(statistics.median(row["seconds"] for row in thought), 1) if thought else None,
                    "calls": round(statistics.mean(row["calls"] for row in thought), 1) if thought else 0,
                    "read_anew": round(statistics.median(row["read"] for row in thought)) if thought else 0,
                    "written": round(statistics.median(row["wrote"] for row in thought)) if thought else 0,
                    "slowest_way": max(((round(statistics.median(found), 1), way) for way, found in slow.items() if len(found) >= 3), default=(0, ""))[1]}

        try:
            return {"days": days, **span(now - timedelta(days=days), now + timedelta(seconds=1)), "before": span(now - timedelta(days=2 * days), now - timedelta(days=days))}
        except sqlite3.Error:
            log_swallowed(_log, "reading what replies cost")
            return {"days": days, "replies": 0, "before": {"replies": 0}}

    def line(self, days: int = 7) -> str:
        """One sentence for the owner."""
        found = self.report(days)
        if not found["replies"]:
            return f"- Speed: no reply was timed in the last {days} days."
        told = (f"- Speed in the last {days} days: {found['replies']} replies, half of them within {found['median_s']:g} seconds, nine in ten within {found['slowest_tenth_s']:g}.")
        if found["with_the_brain"]:
            told += (f" {found['with_the_brain']} needed my brain: half within {found['median_with_the_brain_s']:g} seconds, {found['calls']:g} calls each on average.")
        if (before := found["before"]).get("replies", 0) >= 10:
            told += f" The {days} days before: half within {before['median_s']:g} seconds."
        return told
