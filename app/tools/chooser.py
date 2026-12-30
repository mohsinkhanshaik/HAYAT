"""Which of HAYAT's tools a message needs, learned from examples on this computer.

Rules read a sentence they know and miss every other one; matching by meaning compares a message with the descriptions of the
tools, which are written for programmers. ``ToolChooser`` learned from what people say: for every tool HAYAT's own brain wrote
messages of somebody who needs exactly that (scripts/make_tool_requests.py), nomic-embed-text turned them into vectors, and a
linear classifier learned which vector belongs to which tool. It takes one embedding per message (about 20 ms) and no brain call.

It only orders candidates. What may run is decided where it always was: the permission layer, the approvals, and, for what the
brain chooses itself, app/agent/hands.py. A tool it was not trained on is found by its description as before.

What HAYAT learns in use is kept apart from what it was shipped with (data/learning, never published): ``learn`` keeps a message with the
tool that did it, or with the one that was turned down, and the next message like it is judged with that at once, without a training run.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

from app.logging import log_swallowed

_log = logging.getLogger(__name__)

#: The class of messages that need no tool: talk, opinions, advice, writing, general knowledge.
TALK = "(talk)"
WEIGHTS = Path(__file__).with_name("chooser.npz")
#: nomic-embed-text was trained with a task word in front of every text; this is its word for features of a classifier.
PREFIX = "classification: "
MOST_WORDS = 90
#: From this likeness on, what came of an earlier message says something about a new one; and how many are kept.
SIMILAR, MOST_OWN = 0.80, 1500


def tidy(text: Any) -> str:
    """A message as the classifier reads it: one line, no quotes around it, at most ``MOST_WORDS`` words (the first and the last)."""
    words = str(text or "").replace("\x00", " ").split()
    if len(words) > MOST_WORDS:
        words = [*words[:MOST_WORDS * 2 // 3], *words[-MOST_WORDS // 3:]]
    return " ".join(words).strip(" \"'")


def _normalized(vectors: Any) -> Any:
    import numpy as np

    found = np.asarray(vectors, dtype=np.float32)
    return found / np.maximum(np.linalg.norm(found, axis=1, keepdims=True), 1e-9)


def fit(vectors: Any, labels: Sequence[str], *, weight: Sequence[float] | None = None, steps: int = 400, rate: float = 0.03,
        decay: float = 2e-5, smooth: float = 0.05, seed: int = 7, say: Callable[[str], None] | None = None) -> dict[str, Any]:
    """A softmax classifier over normalized vectors, trained with Adam on the whole set at once (numpy only, under a minute for 13,000)."""
    import numpy as np

    x, names = _normalized(vectors), sorted(set(labels))
    place = {name: index for index, name in enumerate(names)}
    y = np.array([place[label] for label in labels])
    counts = np.bincount(y, minlength=len(names)).astype(np.float32)
    each = (1.0 / np.sqrt(counts[y])) * (np.asarray(weight, dtype=np.float32) if weight is not None else 1.0)   # a tool with few examples counts as well
    each = each / each.sum()
    rng = np.random.default_rng(seed)
    centre = x.mean(axis=0)
    z = x - centre
    w, b = rng.normal(0, .01, (z.shape[1], len(names))).astype(np.float32), np.zeros(len(names), dtype=np.float32)
    moments = [np.zeros_like(w), np.zeros_like(w), np.zeros_like(b), np.zeros_like(b)]
    rows = np.arange(len(y))
    for step in range(1, steps + 1):
        scores = z @ w + b
        scores -= scores.max(axis=1, keepdims=True)
        p = np.exp(scores)
        p /= p.sum(axis=1, keepdims=True)
        if say is not None and step % 100 == 0:
            say(f"step {step}: loss {float(-(each * np.log(np.maximum(p[rows, y], 1e-9))).sum()):.3f}")
        p -= smooth / len(names)
        p[rows, y] -= 1.0 - smooth
        p *= each[:, None]
        for value, gradient, first, second in ((w, z.T @ p + decay * w, 0, 1), (b, p.sum(axis=0), 2, 3)):
            moments[first] = .9 * moments[first] + .1 * gradient
            moments[second] = .999 * moments[second] + .001 * gradient * gradient
            value -= rate * (1 + np.cos(np.pi * step / steps)) / 2 * (moments[first] / (1 - .9 ** step)) / (np.sqrt(moments[second] / (1 - .999 ** step)) + 1e-8)
    return {"names": names, "w": w, "b": b, "centre": centre}


def sharpness(model: dict[str, Any], vectors: Any, labels: Sequence[str]) -> float:
    """By how much the scores have to be stretched for "90 % sure" to be right nine times in ten, on messages the model has not learned from."""
    import numpy as np

    place = {name: index for index, name in enumerate(model["names"])}
    known = [index for index, label in enumerate(labels) if label in place]
    scores = (_normalized(vectors)[known] - model["centre"]) @ model["w"] + model["b"]
    right = np.array([place[labels[index]] for index in known])

    def loss(times: float) -> float:
        stretched = scores * times
        stretched = stretched - stretched.max(axis=1, keepdims=True)
        return float(-(stretched[np.arange(len(right)), right] - np.log(np.exp(stretched).sum(axis=1))).mean())

    return min((1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 2.75, 3.0, 3.5, 4.0), key=loss)


class ToolChooser:
    """The trained classifier with the embedding that feeds it."""

    def __init__(self, embed: Callable[[list[str]], list[list[float]]] | None, path: Path | None = None, own: Path | None = None) -> None:
        self.embed, self.path, self.own = embed, Path(path or WEIGHTS), Path(own) if own is not None else None
        self._model: dict[str, Any] | None = None
        self._mine: list[dict[str, Any]] | None = None
        self._lock = threading.Lock()
        self._said: tuple[str, float, dict[str, float]] = ("", 0.0, {})

    # ------------------------------------------------------------------------------------------------ reading

    @property
    def model(self) -> dict[str, Any] | None:
        if self._model is None and self.path.is_file():
            import numpy as np

            try:
                with np.load(self.path, allow_pickle=False) as kept:
                    self._model = {"names": [str(name) for name in kept["names"]], "w": kept["w"].astype(np.float32),
                                   "b": kept["b"].astype(np.float32), "centre": kept["centre"].astype(np.float32),
                                   "report": json.loads(str(kept["report"]))}
            except (OSError, ValueError, KeyError):
                log_swallowed(_log, "reading the trained tool chooser")
                self._model = {}
        return self._model or None

    @property
    def ready(self) -> bool:
        return self.embed is not None and self.model is not None

    def knows(self, tool: str) -> bool:
        return self.model is not None and tool in self.model["names"]

    def scores(self, text: str) -> dict[str, float]:
        """How likely each tool is the one the message needs (they add up to 1, with ``TALK`` among them); {} when it cannot say."""
        import numpy as np

        said, kept = tidy(text), self._said
        if not said or not self.ready:
            return {}
        if kept[0] == said and time.monotonic() - kept[1] < 60:
            return kept[2]
        model = self.model
        try:
            vector = _normalized(self.embed([PREFIX + said]))[0]
            if len(vector) != len(model["centre"]):
                return {}                                           # another embedding model than the one it learned with
        except Exception:
            log_swallowed(_log, "reading a message for the tool chooser")
            return {}
        values = (vector - model["centre"]) @ model["w"] + model["b"]
        likely = np.exp(values - values.max())
        likely /= likely.sum()
        found = self._with_own({name: float(p) for name, p in zip(model["names"], likely)}, vector)
        self._said = (said, time.monotonic(), found)
        return found

    # ------------------------------------------------------------------------------------------------ what it learned in use

    def _own_rows(self) -> list[dict[str, Any]]:
        if self._mine is None:
            self._mine = []
            if self.own is not None:
                try:
                    with closing(self._records()) as db:
                        self._mine = [{"said": said, "tool": tool, "good": bool(good), "vector": json.loads(vector)}
                                      for said, tool, good, vector in db.execute("SELECT said,tool,good,vector FROM examples ORDER BY id DESC LIMIT ?", (MOST_OWN,))]
                except (sqlite3.Error, ValueError):
                    log_swallowed(_log, "reading what the tool chooser learned in use")
        return self._mine

    def _records(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.own, timeout=5)
        db.execute("CREATE TABLE IF NOT EXISTS examples(id INTEGER PRIMARY KEY, at TEXT NOT NULL, said TEXT NOT NULL, tool TEXT NOT NULL, good INTEGER NOT NULL, vector TEXT NOT NULL, "
                   "UNIQUE(said, tool) ON CONFLICT REPLACE)")
        return db

    def _with_own(self, found: dict[str, float], vector: Any) -> dict[str, float]:
        """The likelihoods, moved by what came of messages like this one here: towards the tool that did it, away from one that was turned down."""
        import numpy as np

        rows = [row for row in self._own_rows() if len(row["vector"]) == len(vector)]
        if not rows:
            return found
        near = _normalized([row["vector"] for row in rows]) @ vector
        moved, push = dict(found), {}
        for row, close in zip(rows, near):
            if close >= SIMILAR:
                weight = float((close - SIMILAR) / (1 - SIMILAR))
                push[row["tool"]] = push.get(row["tool"], 0.0) + (weight if row["good"] else -weight)
        for tool, weight in push.items():
            weight = float(np.clip(weight, -1, 1))
            before = moved.get(tool, 0.0)
            moved[tool] = before + (0.9 - before) * weight if weight > 0 and before < 0.9 else before * (1 + weight) if weight < 0 else before
        total = sum(moved.values()) or 1.0
        return {tool: p / total for tool, p in moved.items()}

    def learn(self, text: str, tool: str, good: bool) -> bool:
        """Keep what came of a message: ``good``, this tool did it; else, it was the wrong one. The owner's words stay on this computer."""
        from app.safety.sensitive import redact_text

        said, _ = redact_text(tidy(text))
        if self.own is None or self.embed is None or len(said.split()) < 3:
            return False
        try:
            vector = [round(float(value), 4) for value in _normalized(self.embed([PREFIX + said]))[0]]
            with self._lock, closing(self._records()) as db, db:
                db.execute("INSERT INTO examples(at,said,tool,good,vector) VALUES(?,?,?,?,?)", (time.strftime("%Y-%m-%d"), said, tool, int(good), json.dumps(vector)))
                self._mine, self._said = None, ("", 0.0, {})
            return True
        except Exception:
            log_swallowed(_log, "keeping what came of a message for the tool chooser")
            return False

    def rank(self, text: str, names: Iterable[str], limit: int = 8, least: float = 0.004) -> list[str]:
        """The likeliest of these tools for a message, the best first."""
        offered = set(names)
        ordered = sorted(((p, name) for name, p in self.scores(text).items() if name in offered and p >= least), reverse=True)
        return [name for _, name in ordered[:limit]]

    def talk(self, text: str) -> float | None:
        """How likely the message needs no tool at all; None when it cannot say."""
        found = self.scores(text)
        return found.get(TALK) if found else None

    # ------------------------------------------------------------------------------------------------ learning

    def save(self, model: dict[str, Any], report: dict[str, Any]) -> None:
        import numpy as np

        partial = self.path.with_name(self.path.stem + ".partial.npz")
        np.savez_compressed(partial, names=np.array(model["names"]), w=model["w"].astype(np.float16), b=model["b"].astype(np.float16),
                            centre=model["centre"].astype(np.float16), report=np.array(json.dumps(report)))
        partial.replace(self.path)
        with self._lock:
            self._model, self._said = None, ("", 0.0, {})


_active: dict[str, ToolChooser | None] = {"chooser": None}


def use_chooser(provider: Any, own: Path | None = None) -> ToolChooser | None:
    """Give HAYAT the trained chooser with this embedding provider; None where there is no embedding model or no trained file."""
    usable = provider is not None and getattr(provider, "available", True) and WEIGHTS.is_file()
    _active["chooser"] = ToolChooser(provider.embed, own=own) if usable else None
    return _active["chooser"]


def active() -> ToolChooser | None:
    """The chooser in use, when it can judge a message."""
    chooser = _active["chooser"]
    return chooser if chooser is not None and chooser.ready else None
