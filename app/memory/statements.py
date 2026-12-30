"""What the owner said in other conversations, found by what it means.

``MemoryDatabase.owner_statements`` finds the owner's messages that hold a word of the question, so "Which day is our
anniversary?" never met "Our wedding was on 12 October 2015" from an earlier chat. Here every statement of theirs (a
message, or the part of one, that is no question, no request and no long paste) has a vector beside it, and a question
about them is held against all of these (app/memory/meaning.py). The vectors are made with the local embedding model, in
the background when HAYAT starts and a few at a time when a question needs them; nothing is copied out of the history,
so what they ask to forget stays forgotten.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.logging import log_swallowed
from app.memory.embeddings import optional_embedding
from app.memory.meaning import NOTHING, MeaningIndex

_log = logging.getLogger(__name__)

#: A question or a request, by how it starts: "Do I drink coffee?", "Suggest a snack for me; keep my allergy in mind."
ASKS = re.compile(
    r"(?i)^\W*(?:(?:and|so|ok(?:ay)?|now|then|also|hey|please|hayat)[\s,]+)*(?:who|what|which|where|when|why|how|whose|"
    r"what['’]s|whats|where['’]s|who['’]s|do|does|did|am|is|are|was|were|can|could|should|would|will|shall|have|has|may|"
    r"suggest|recommend|remind|tell|give|pick|choose|plan|find|help|keep|list|name|guess|say)\b")
#: Something to be done, not something said: "Write a poem about my dog", "Open my mail".
_ORDERS = re.compile(
    r"(?i)^\W*(?:(?:and|so|ok(?:ay)?|now|then|also|hey|please|hayat|just|go\s+ahead\s+and|let['’]?s)[\s,]+)*(?:write|open|"
    r"close|make|create|show|search|look|play|run|check|send|set|turn|start|stop|summari[sz]e|translate|draft|explain|"
    r"compare|read|save|delete|remove|add|install|download|build|fix|calculate|convert|count|describe|draw|generate|"
    r"rewrite|shorten|continue|repeat|try|use|answer|reply|forget|erase|wipe|cancel|schedule|book|order|buy|call|email|message|"
    r"imagine|pretend|act|treat|assume|suppose|if\s+you)\b")
#: The owner speaks of themselves or their own.
_HIS = re.compile(r"(?i)\b(?:my|mine|we|us|our|ours)\b|(?<![\w'’])i(?:['’](?:m|ve|d|ll))?(?![\w'’])")
#: An order to forget something that was said. A message that only holds the word forgets nothing: "I keep forgetting what 88
#: times 89 comes to", or a pasted page with "don't forget" in it, took every earlier statement with one of its words
#: out of what HAYAT had been told.
_FORGET_ORDER = re.compile(
    r"(?i)^\W*(?:(?:hey\s+)?(?:hayat|jarvis)[,!:]?\s+)?(?:(?:please|ok(?:ay)?|and|also|now|just|can\s+you|could\s+you|"
    r"would\s+you|will\s+you|i(?:\s+(?:want|need)|['’]d\s+like)\s+you\s+to|you\s+(?:can|should|must|may))[\s,]+)*"
    r"(?:forget\b|(?:erase|wipe|delete|remove)\b(?=.*\b(?:memor(?:y|ies)|remember\w*|told|said|know\s+about)\b))")
#: "Forget it, what's the weather in Leeds?", "forget that and tell me about tea", "forget about it": the talk goes on with something else. Taken for an order, it
#: took "I live in Leeds" out of what HAYAT had been told.
_LET_IT_GO = re.compile(
    r"(?i)\bforget\s+(?:(?:about\s+)?(?:it|this|all\s+(?:of\s+)?(?:it|that|this))|about\s+that|what\s+i\s+(?:just\s+)?(?:said|asked))(?=\s*(?:[,;:.!?–—-]|$)|\s+(?:and|let|for\s+now|please|then|now|just|i|what|who|how|can|tell|show|we)\b)"
    r"|\bforget\s+that(?=\s*(?:[,;:.!?–—-]|$)|\s+(?:and|let|for\s+now|please|then|now|just)\b)")
#: A message longer than the first of these brings its own material (a text, a puzzle, a log), and only the sentences in
#: which the owner speaks of themselves are their statements; beyond the second it is a paste. The third is how much of it is kept.
MATERIAL, LONGEST, KEPT = 400, 1500, 400
#: How near a statement must be when the question itself does not speak of the owner ("Who looked after the heating?").
ABOUT_ANYONE = 0.62
#: Marks a message that holds no statement, whatever the embedding model.
_NONE = "-"


def statement_in(text: str) -> str:
    """The part of a message that states something: "I moved to Porto. Any gift ideas?" gives "I moved to Porto."."""
    value = " ".join(str(text or "").split())
    if not value or len(value) > LONGEST:
        return ""
    said = [part for part in re.split(r"(?<=[.!?])\s+", value)
            if not part.endswith("?") and len(part) <= KEPT and not ASKS.match(part) and not _ORDERS.match(part)
            and (len(value) <= MATERIAL or _HIS.search(part))]
    return " ".join(said)[:KEPT].strip()


#: How a message begins that puts the one before it right: "no wait, 12:10 pm", "correction: the flight is at 4:40 pm", "sorry, I meant Thursday".
_PUTS_RIGHT = re.compile(
    r"(?i)^\W*(?:(?:oh|ah|uh|hmm|and|but)\b[\s,.!]*)*(?:no,?\s+wait\b|wait\s*[,.!…—–-]|scratch\s+that\b|correction\b|actually\b|oops\b|ups\b|my\s+(?:mistake|bad)\b|i\s+mea?nt?\b|make\s+that\b|"
    r"change\s+of\s+plans?\b|(?:sorry|no)\s*[,.!…—–:-]*\s*(?:scratch|correction|i\s+meant|i\s+mean|actually|make\s+that|not\b|it['’]?s\b|that['’]?s\s+wrong|it\s+(?:is|was)\b|the\b))")


def puts_right(text: str) -> bool:
    """Whether a message corrects what was said in the one before it, with something new in it: a time, a number, a day or a name."""
    value = " ".join(str(text or "").split())
    return len(value) <= KEPT and bool(_PUTS_RIGHT.match(value)) and bool(re.search(r"\d|(?<=\w )[A-Z][a-z]+|\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b", value))


def forget_orders(text: str) -> str:
    """The sentences of a message that order something forgotten, or ""."""
    return " ".join(part for part in re.split(r"(?<=[.!?])\s+", " ".join(str(text or "").split()))
                    if len(part) <= KEPT and _FORGET_ORDER.match(part) and not _LET_IT_GO.search(part))


class StatementIndex:
    """Vectors of the owner's statements, kept beside the conversation history they come from."""

    def __init__(self, memory: Any) -> None:
        self.memory = memory
        self.meaning = MeaningIndex(memory.connect, "statement_vectors", "message_id")

    @property
    def _provider(self) -> Any:
        provider = getattr(self.memory, "embedding_provider", None)
        return provider if provider is not None and provider.available else None

    def fill(self, most: int = 20_000, batch: int = 64) -> int:
        """Give a vector to those of the owner's messages that have none from the active model, newest first; how many were read."""
        provider = self._provider
        if provider is None:
            return 0
        from app.memory.database import now_iso

        model, done = provider.identifier, 0
        while done < most:
            with self.memory.connect() as db:
                rows = db.execute(
                    "SELECT id, content FROM conversations c WHERE role='user' AND NOT EXISTS (SELECT 1 FROM statement_vectors v "
                    "WHERE v.message_id=c.id AND v.model IN (?, ?)) ORDER BY id DESC LIMIT ?", (model, _NONE, min(batch, most - done))).fetchall()
            if not rows:
                break
            said = [(int(row["id"]), statement_in(row["content"])) for row in rows]
            texts = [text for _id, text in said if len(text.split()) >= 3]
            vectors = iter(provider.embed_documents(texts) if texts else [])
            made = [(at, model, json.dumps([round(float(value), 6) for value in next(vectors)])) if len(text.split()) >= 3
                    else (at, _NONE, "") for at, text in said]
            stamp = now_iso()
            with self.memory.connect() as db:
                db.executemany("INSERT OR REPLACE INTO statement_vectors(message_id, model, vector_json, created_at) VALUES(?,?,?,?)",
                               [(*row, stamp) for row in made])
            done += len(rows)
        return done

    def near(self, question: str, *, limit: int = 40) -> list[tuple[int, float]]:
        """(message id, closeness) of the statements nearest to what is asked, best first, those that have no more in
        common with it than any two texts left out; [] without the embedding model."""
        provider = self._provider
        if provider is None:
            return []
        try:
            self.fill(most=64)                       # what was said since the last look; the rest was done at the start
            vector = optional_embedding(lambda: provider.embed_query(question))
            return [found for found in self.meaning.nearest(vector, limit, provider.identifier) if found[1] >= NOTHING]
        except Exception:
            log_swallowed(_log, "holding a question against what was said in other conversations")
            return []

    def held(self) -> set[int]:
        """The messages that were compared: one of them that is not near said nothing about the question."""
        return {int(at) for at in self.meaning.ids}
