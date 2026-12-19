"""Whether a message means the same as what was said in an earlier topic, by HAYAT's local embedding model.

The topic engine (``app/topics.py``) places each message by its words: fast, deterministic and checkable, but words
cannot tell what a request is *about* from what kind of request it is. In the owner's record (294 messages, 9 November
to 16 December 2026) words alone sent four new requests back to older topics that only shared their kind:

* "Write a Python function that reverses the words in a sentence, add 3 tests, run them and tell me the result." went
  back to "Write a Python function longest_palindrome(s) ..." (shared: write, Python, function, tests, run);
* "create an image of ..." went back to "Analyze this image: C:\\..." at a full word match;
* "Check that all your systems work." went back to a complaint that had said "check" and "systems";
* "can u make 3d models?", after a break, went back to an older complaint that had said "model".

Going back restores the old topic's exchange and tells the brain to continue from it, so a wrong return answers from
the wrong conversation. Now a return also takes the meaning: the message must mean nearly the same as something the
owner said in that topic (the closest of its last messages, compared as clustering embeddings), and be nearer to it
than to the topic it is in. Measured on the record with nomic-embed-text, the right returns were 0.88-1.00 close to
the topic they went back to (one at 0.82: "what's running in the background?" after "everything going in the
background", which now starts its own topic, the recent exchanges still in view); the four wrong ones 0.65-0.83.

When the owner says he is going back ("let's go back to the bread thing"), meaning also finds the topic his words do
not name (a sourdough starter), and refuses a topic that only shares the words.

Without the embedding model (not installed, stopped, too slow, or a model whose thresholds were never measured)
nothing changes: words decide, as they did. A failure is logged and the model is left alone for a minute.
"""
from __future__ import annotations

import inspect
import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Iterable

import numpy as np

from app.logging import log_swallowed

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Calibration:
    #: Written before each text: how the model is told the texts are compared with each other.
    prefix: str
    #: Words alone would go back: the message must be at least this close to what was said in the topic (and
    #: nearer to it than to the current topic).
    same: float
    #: He says he is going back but his words name no earlier topic: the closest one is taken when it is at least
    #: this close...
    found: float
    #: ...and nearer than the current topic by this much.
    margin: float


#: Thresholds measured per embedding model; a model not listed is not used for topics. nomic-embed-text, 2026-12-16:
#: the record's right returns 0.88-1.00 close (one 0.82), its wrong ones 0.65-0.83; "back to ..." messages in other
#: words were 0.68-0.80 close to the topic they meant and 0.147-0.28 nearer to it than to the current topic, while
#: the vague "as we discussed earlier, why did it happen?" and "like you said before, is that true?" were nearer the
#: current topic (by 0.12 and 0.02; made-up tuning examples): the margin sits between them. When he says he is going
#: back and his words do find a topic, that topic need only be nearer than the current one.
CALIBRATIONS: dict[str, Calibration] = {
    "nomic-embed-text": Calibration(prefix="clustering: ", same=0.85, found=0.65, margin=0.10),
}
#: How many of a topic's most recent owner messages speak for it.
MESSAGES_PER_TOPIC = 8
#: How many of the most recently active topics a "back to ..." looks through by meaning.
CUE_TOPICS = 30
#: How long one embedding call may take: about 20 ms warm, about 3 s when the model has to be loaded first.
TIMEOUT_SECONDS = 6.0
#: After a failure the model is left alone this long, so a stopped service never slows every message.
COOLDOWN_SECONDS = 60.0
#: Longest text embedded; the model's own window is far larger, and a message's start says what it is about.
MAX_CHARS = 2000


class NeedsMeaning(Exception):
    """A decision needs vectors that are not stored yet: the (hash, text) pairs to embed. The topic engine embeds
    them outside its lock (the window's topic chip reads under it) and decides again; nothing was written."""

    def __init__(self, pairs: list[tuple[str, str]]) -> None:
        super().__init__(f"{len(pairs)} texts to embed")
        self.pairs = pairs


def calibration_for(provider: Any) -> Calibration | None:
    """The measured thresholds for this provider's model ('nomic-embed-text:latest' -> nomic-embed-text), or None."""
    name = str(getattr(provider, "model", "") or "").split(":", 1)[0].strip().lower()
    return CALIBRATIONS.get(name)


class TopicMeaning:
    """Embeds owner messages for the topic engine and keeps their vectors in its database."""

    def __init__(self, provider: Any, calibration: Calibration) -> None:
        self.provider = provider
        self.calibration = calibration
        self._failed_at: float | None = None
        self._lock = threading.Lock()
        try:
            self._takes_timeout = "timeout" in inspect.signature(provider.embed).parameters
        except (TypeError, ValueError):
            self._takes_timeout = False

    @classmethod
    def for_provider(cls, provider: Any) -> TopicMeaning | None:
        """Meaning for the topic engine with this embedding provider, or None (words alone) when it cannot be used."""
        if provider is None or not getattr(provider, "available", False):
            return None
        calibration = calibration_for(provider)
        return cls(provider, calibration) if calibration is not None else None

    @property
    def model(self) -> str:
        """Which model made a stored vector: vectors of another model or version are never compared with these."""
        return "/".join(str(getattr(self.provider, key, "") or "") for key in ("name", "model", "version"))

    def usable(self) -> bool:
        with self._lock:
            return self._failed_at is None or time.monotonic() - self._failed_at >= COOLDOWN_SECONDS

    def embed(self, texts: list[str]) -> list[np.ndarray] | None:
        """Unit vectors for the texts, in order, or None when the model cannot give them now."""
        if not texts:
            return []
        if not self.usable():
            return None
        prefixed = [self.calibration.prefix + " ".join(str(text).split())[:MAX_CHARS] for text in texts]
        try:
            if self._takes_timeout:
                values = self.provider.embed(prefixed, timeout=TIMEOUT_SECONDS)
            else:
                values = self.provider.embed(prefixed)
            if not isinstance(values, list) or len(values) != len(texts):
                raise ValueError("the embedding model returned the wrong number of vectors")
            vectors = []
            for value in values:
                vector = np.asarray(value, dtype=np.float32)
                norm = float(np.linalg.norm(vector)) if vector.ndim == 1 and vector.size else 0.0
                if not norm or not np.isfinite(vector).all():
                    raise ValueError("the embedding model returned an empty or invalid vector")
                vectors.append(vector / norm)
            if len({vector.size for vector in vectors}) > 1:
                raise ValueError("the embedding model returned vectors of different sizes")
        except Exception:
            with self._lock:
                self._failed_at = time.monotonic()
            log_swallowed(_log, "comparing a message with its topics by meaning", level=logging.WARNING)
            return None
        with self._lock:
            self._failed_at = None
        return vectors

    def vectors(self, db: Any, texts: Iterable[tuple[str, str]]) -> dict[str, np.ndarray] | None:
        """Stored vectors by content hash for (hash, text) pairs. Raises :class:`NeedsMeaning` with the pairs not
        stored yet (embed them with :meth:`learn` outside any lock, keep them with :meth:`keep`, ask again); None
        when some are missing and the model is not to be asked now."""
        wanted: dict[str, str] = {}
        for content_hash, text in texts:
            if content_hash and content_hash not in wanted:
                wanted[content_hash] = str(text or "")
        found: dict[str, np.ndarray] = {}
        hashes = list(wanted)
        for start in range(0, len(hashes), 400):
            chunk = hashes[start:start + 400]
            marks = ",".join("?" * len(chunk))
            # The marks are only placeholders; every value is bound.
            for content_hash, blob in db.execute(
                    f"SELECT content_hash, vector FROM topic_vectors WHERE model=? AND content_hash IN ({marks})",  # noqa: S608 - placeholders only
                    (self.model, *chunk)):
                vector = np.frombuffer(blob, dtype=np.float32)
                if vector.size and np.isfinite(vector).all():
                    found[content_hash] = vector
        missing = [content_hash for content_hash in hashes if content_hash not in found]
        if missing:
            if not self.usable():
                return None
            raise NeedsMeaning([(content_hash, wanted[content_hash]) for content_hash in missing])
        sizes = {vector.size for vector in found.values()}
        return found if len(sizes) <= 1 else None

    def learn(self, pairs: list[tuple[str, str]]) -> list[tuple[str, bytes]] | None:
        """Embed (hash, text) pairs in one call: rows for :meth:`keep`, or None when the model cannot give them."""
        made = self.embed([text for _content_hash, text in pairs])
        if made is None:
            return None
        return [(content_hash, vector.astype(np.float32).tobytes())
                for (content_hash, _text), vector in zip(pairs, made, strict=True)]

    def keep(self, db: Any, rows: list[tuple[str, bytes]]) -> None:
        """Store learned vectors under this model (the caller's transaction)."""
        db.executemany("INSERT OR REPLACE INTO topic_vectors(content_hash, model, vector) VALUES(?,?,?)",
                       [(content_hash, self.model, blob) for content_hash, blob in rows])
