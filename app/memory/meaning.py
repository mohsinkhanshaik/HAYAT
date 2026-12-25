"""Every stored vector side by side, so a question is held against all records at once, and what counts as a match.

A question was compared by meaning only with records that shared a word with it, were important or were recent. "Where
did I leave my vehicle?" never met "I park the car on level 3" once a few hundred other records had come after it: 10 of
30 such questions found their record, though the vectors alone put the right one first for 28 (app/evaluation/
recall_cases.py, 2026-12-21). And the nearest five were always handed to the reply, also for a question nobody had ever
answered, which can only mislead it.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from typing import Any, Callable, Iterable

import numpy as np

from app.logging import log_swallowed

_log = logging.getLogger(__name__)

#: Two texts of the same language that have nothing to do with each other still have a cosine near 0.5 with the local
#: embedding model, and a clear match has 0.6 to 0.75. Between these two the evidence grows from nothing to full.
NOTHING, FULL = 0.50, 0.70
#: From here a record is about the question (27 of 30 right ones; 4 of 20 questions nobody had answered got anything).
ABOUT = 0.55
#: Records held at most (about 3 KB each); beyond it the newest ones.
MOST = 60_000


def share(cosine: float) -> float:
    """How much of a match a cosine is, from 0 (what any two texts have) to 1."""
    return min(1.0, max(0.0, (cosine - NOTHING) / (FULL - NOTHING)))


class MeaningIndex:
    """The vectors of one table in memory, kept up to date from its row count and newest entry."""

    def __init__(self, connect: Callable[[], Any], table: str, key: str) -> None:
        if not (table.isidentifier() and key.isidentifier()):
            raise ValueError("A table and a column name are needed.")     # they stand in the queries below as they are
        self._connect, self._table, self._key = connect, table, key
        self._lock = threading.Lock()
        self._ids = np.empty(0, dtype=np.int64)
        self._rows = np.empty((0, 0), dtype=np.float32)
        self._seen: tuple[str, int, str] = ("", 0, "")

    def _read(self, db: Any, model: str, since: str = "") -> tuple[np.ndarray, np.ndarray]:
        rows = db.execute(f"SELECT {self._key} id, vector_json FROM {self._table} WHERE model=? AND created_at>=? "
                          "ORDER BY created_at DESC LIMIT ?", (model, since, MOST)) if since else db.execute(
                              f"SELECT {self._key} id, vector_json FROM {self._table} WHERE model=? ORDER BY {self._key} DESC LIMIT ?", (model, MOST))
        ids, vectors, width = [], [], self._rows.shape[1] if since else 0
        for row in rows:
            try:
                vector = np.asarray(json.loads(row["vector_json"]), dtype=np.float32)
            except (TypeError, ValueError):
                continue
            width = width or vector.size
            length = float(np.linalg.norm(vector)) if vector.ndim == 1 and vector.size == width else 0.0
            if length > 0 and np.isfinite(length):
                ids.append(int(row["id"]))
                vectors.append(vector / length)
        return np.asarray(ids, dtype=np.int64), (np.stack(vectors) if vectors else np.empty((0, width), dtype=np.float32))

    def _refresh(self, model: str) -> None:
        with self._connect() as db:
            count, newest = db.execute(f"SELECT COUNT(*), MAX(created_at) FROM {self._table} WHERE model=?", (model,)).fetchone()
            now = (model, int(count), str(newest or ""))
            if now == self._seen:
                return
            if self._seen[0] == model and self._seen[2] and now[2] >= self._seen[2] and len(self._ids):
                ids, rows = self._read(db, model, self._seen[2])            # what came since, an edited record's new vector included
                kept = ~np.isin(self._ids, ids)
                self._ids = np.concatenate([self._ids[kept], ids])
                self._rows = np.concatenate([self._rows[kept], rows]) if len(ids) else self._rows[kept]
                if len(self._ids) != count:                                  # some were forgotten
                    left = np.asarray([row[0] for row in db.execute(f"SELECT {self._key} FROM {self._table} WHERE model=?", (model,))], dtype=np.int64)
                    here = np.isin(self._ids, left)
                    self._ids, self._rows = self._ids[here], self._rows[here]
            else:
                self._ids, self._rows = self._read(db, model)
            self._seen = now

    @property
    def ids(self) -> list[int]:
        """The records whose vectors are held."""
        with self._lock:
            return self._ids.tolist()

    def nearest(self, vector: Iterable[float] | None, limit: int, model: str) -> list[tuple[int, float]]:
        """(record id, cosine) of the records nearest in meaning, best first; [] when nothing can be compared."""
        if vector is None:
            return []
        try:
            asked = np.asarray(list(vector), dtype=np.float32)
            length = float(np.linalg.norm(asked))
            with self._lock:
                self._refresh(model)
                if not length or not len(self._ids) or asked.size != self._rows.shape[1]:
                    return []
                near = self._rows @ (asked / length)
                ids = self._ids
            best = np.argsort(-near)[:max(1, limit)] if len(near) <= limit else np.argpartition(-near, limit)[:limit]
            return sorted(((int(ids[index]), float(near[index])) for index in best), key=lambda item: -item[1])
        except Exception:
            log_swallowed(_log, "comparing a question with every stored vector")
            return []


#: The question is what is remembered, not a subject: what is most important or most recent is the answer then.
_ASKS_MEMORY = re.compile(
    r"(?i)\b(?:remember|recall|forget|forgot|forgotten|memor(?:y|ies)|told\s+you|(?:did|have)\s+I\s+(?:say|said|tell|told|mention\w*|ask\w*)|"
    r"know\s+about\s+(?:me|us)|last\s+time|earlier|previous(?:ly)?|before|yesterday|history|we\s+(?:discuss\w*|talk\w*|spoke|did|do))\b")


def about_the_question(item: dict[str, Any]) -> bool:
    """Whether a recalled record has something to do with the question it was recalled for: near in meaning, or holding
    most of what tells the question apart from others. A record without a vector (the embedding model is not there) is
    judged by its words alone."""
    said = item.get("retrieval") or {}
    if not said:
        return True
    if said.get("relation"):
        return False                                       # it came along with another record: worth_showing decides by that one
    lexical = float(said.get("lexical") or 0)
    if not said.get("neural_available"):
        return lexical > 0 or float(said.get("entity") or 0) > 0 or "lexical" not in said
    return (float(said.get("neural") or 0) >= ABOUT or lexical >= 0.6
            or float(said.get("entity") or 0) >= 0.5 and float(said.get("neural") or 0) >= NOTHING)


def worth_showing(items: list[dict[str, Any]], question: str) -> list[dict[str, Any]]:
    """What a reply is given of the records recalled for it: those about the question, and what is linked to one of them."""
    if _ASKS_MEMORY.search(str(question or "")):
        return items
    about = {item.get("id") for item in items if about_the_question(item)}

    def linked(item: dict[str, Any]) -> bool:
        said = item.get("retrieval") or {}
        return any(link.get("seed_id") in about for link in [said, *(said.get("associations") or [])] if link.get("seed_id") is not None)

    return [item for item in items if item.get("id") in about or linked(item)]
