"""Once a month: which new AI models came out that this computer could run, and what is new for the brain HAYAT has.

A better brain, a smaller form of the same brain or a helper that drafts its words faster turns up on Hugging Face every few weeks, and nobody
told HAYAT: in December 2026 its brain's file had been overtaken by one that is a third smaller and reads and writes faster, found only because
somebody looked. This looks once a month (while HAYAT is idle and may use the web), keeps what it has already told, and says what is new. It
downloads nothing and changes nothing: "install ..." shows the exact size and asks, and a new brain is only worth having after the exam says so.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from app.models.model_search import BYTES_PER_WEIGHT, LIST, ModelSearch, _base, _count, _licence, _weights

TOOL_NAMES = ("model_news",)
EVERY_DAYS = 30
#: Licences that allow free use and change, also for a business.
OPEN = frozenset({"apache-2.0", "mit", "bsd", "bsd-2-clause", "bsd-3-clause", "cc0-1.0", "unlicense", "openrail", "cc-by-4.0", "gemma", "openmdw"})
_FIELDS = ("gguf", "downloads", "likes", "createdAt", "lastModified", "tags", "gated")
#: What a repository for the brain HAYAT has can be: (words in its name, what it is).
_KINDS = (
    (re.compile(r"(?i)d-?flash|eagle|dspark|draft|[-_.]mtp"), "a helper that drafts its words, for faster answers"),
    (re.compile(r"(?i)gsq|iq\d|ternary|1[-_.]?bit|2[-_.]?bit|qat|\bq[2-4]"), "a smaller form of it"),
    (re.compile(r"(?i)abliterat|uncensor|heretic|unfilter"), "a version without refusals"),
    (re.compile(r"(?i)distill|coder|reason|agent|finetun|fine-tun|sft|grpo|rl\b"), "a version trained further"))


def family(model: str) -> str:
    """The model a local name stands for, as Hugging Face writes it: "qwen4-35b-a3b-abliterated:ud-q4_k_xl" is Qwen4-35B-A3B."""
    match = re.match(r"(?i)([a-z][a-z.-]*?\d*(?:\.\d+)*)[-_](\d+(?:\.\d+)?b)(?:[-_](a\d+(?:\.\d+)?b))?", str(model or "").split("/")[-1].split(":")[0])
    return "-".join(part[0].upper() + part[1:] if index == 0 else part.upper() for index, part in enumerate(filter(None, match.groups()))) if match else ""


class ModelWatch:
    def __init__(self, get_json: Callable[[str], Any], path: Path, brain: Callable[[], str], *, memory: Callable[[], tuple[int | None, int | None]] | None = None) -> None:
        """``path``: a small database of its own. ``brain``: the name of the model HAYAT answers with (its foundation)."""
        self.get_json, self.path, self.brain = get_json, Path(path), brain
        self.memory = memory or ModelSearch._memory

    def _db(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5)
        db.execute("CREATE TABLE IF NOT EXISTS told(id TEXT PRIMARY KEY, at TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS looks(id INTEGER PRIMARY KEY, at TEXT NOT NULL, report TEXT NOT NULL)")
        return db

    def last(self) -> dict[str, Any] | None:
        """What the last look found, with its date."""
        with closing(self._db()) as db:
            row = db.execute("SELECT at,report FROM looks ORDER BY id DESC LIMIT 1").fetchone()
        return {**json.loads(row[1]), "at": row[0]} if row else None

    def due(self, now: datetime | None = None) -> bool:
        found = self.last()
        return found is None or datetime.fromisoformat(found["at"]) <= (now or datetime.now(UTC)) - timedelta(days=EVERY_DAYS)

    def _list(self, **query: str) -> list[dict[str, Any]]:
        rows = self.get_json(f"{LIST}?{urlencode([('filter', 'gguf'), ('direction', '-1'), ('limit', '100'), *query.items(), *(('expand[]', field) for field in _FIELDS)])}")
        if not isinstance(rows, list):
            raise ValueError("Hugging Face gave no list of models this time.")
        return [row for row in rows if row.get("id") and not row.get("gated")]

    def look(self, now: datetime | None = None, *, since_days: int = 45) -> dict[str, Any]:
        """Read the two public lists and keep what is new since the last look."""
        now = now or datetime.now(UTC)
        since = (now - timedelta(days=since_days)).isoformat()
        with closing(self._db()) as db:
            told = {row[0] for row in db.execute("SELECT id FROM told")}
        mine = family(self.brain())
        for_mine: list[dict[str, Any]] = []
        for row in self._list(search=mine, sort="createdAt") if mine else []:
            name = str(row["id"])
            kind = next((what for words, what in _KINDS if words.search(name.split("/")[-1])), "")
            if kind and name not in told and str(row.get("createdAt") or "") >= since:
                for_mine.append({"id": name, "what": kind, "downloads": int(row.get("downloads") or 0), "made": str(row["createdAt"])[:10], "licence": _licence(row)})
        best: dict[str, dict[str, Any]] = {}
        for entry in sorted(for_mine, key=lambda item: -item["downloads"]):
            best.setdefault(entry["what"], entry)                    # the most used of each kind
        _, main = self.memory()
        room = (main - 8e9) if main else 24e9
        new: dict[str, dict[str, Any]] = {}
        for row in self._list(pipeline_tag="text-generation", sort="trendingScore"):
            base = _base(row)
            weights = _weights(row, base) or _weights(row, str(row["id"]))
            licence, size = _licence(row), weights * BYTES_PER_WEIGHT
            if (mine and mine.casefold() in base.casefold()) or base in told or str(row.get("createdAt") or "") < since or licence not in OPEN or not 3e9 <= weights or size > room:
                continue
            entry = new.setdefault(base, {"id": base, "copy": str(row["id"]), "size_gb": round(size / 1e9, 1), "weights_billion": round(weights / 1e9, 1), "licence": licence,
                                          "downloads": 0, "made": str(row.get("createdAt") or "")[:10]})
            entry["downloads"] += int(row.get("downloads") or 0)
        report = {"model_news": True, "brain": mine, "for_my_brain": list(best.values()), "new_models": sorted(new.values(), key=lambda item: -item["downloads"])[:5]}
        with closing(self._db()) as db, db:
            stamp = now.isoformat(timespec="seconds")
            db.execute("INSERT INTO looks(at,report) VALUES(?,?)", (stamp, json.dumps(report)))
            db.executemany("INSERT OR IGNORE INTO told(id,at) VALUES(?,?)", [(entry["id"], stamp) for entry in [*for_mine, *new.values()]])
        return {**report, "at": stamp}

    def news(self, look_now: bool = False) -> dict[str, Any]:
        """The tool: what the last monthly look found; looks now when asked, or when the last look is over a month old."""
        found = self.look() if look_now or self.due() else self.last()
        return {**found, "text": told(found)}


def told(report: dict[str, Any]) -> str:
    """The news in plain words."""
    lines = []
    if report["for_my_brain"]:
        lines.append(f"New for the brain I have ({report['brain']}):")
        lines += [f"- {entry['id']}: {entry['what']} ({_count(entry['downloads'])} downloads, {entry['made']})" for entry in report["for_my_brain"]]
    if report["new_models"]:
        lines.append("New models that would fit this computer and are free to use:")
        lines += [f"- {entry['id']}: about {entry['size_gb']:g} GB, licence {entry['licence']}, {_count(entry['downloads'])} downloads ({entry['made']})" for entry in report["new_models"]]
    if not lines:
        return f"Nothing new since the last look: no better form of my brain ({report['brain'] or 'unknown'}) and no new free model that fits this computer."
    return ("\n".join(lines) + "\n\nDownloads don't prove that a model is good, and I have tested none of these. Say “install hf.co/” with a name and I show its exact size and ask "
            "before anything is downloaded; my brain changes only when the exam says the new one is better.")


def register_model_news(registry: Any, watch: ModelWatch) -> None:
    registry.register("model_news", "What is new among free AI models that this computer could run, and new for HAYAT's own brain (smaller forms, faster helpers): from the monthly look at "
                      "Hugging Face, or a look now. Downloads nothing.", {"type": "object", "properties": {"look_now": {"type": "boolean"}}, "additionalProperties": False}, "low", "public_api_get", watch.news)
