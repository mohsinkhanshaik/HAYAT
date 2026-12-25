"""Read-only, page-by-page access to HAYAT's durable memory."""
from __future__ import annotations

from typing import Any

from app.localtime import day as local_day


def register_memory_tools(registry: Any, memory: Any) -> None:
    schema = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "minLength": 1},
            "page": {"type": "integer", "minimum": 1},
            "page_size": {"type": "integer", "minimum": 1, "maximum": 100},
            "strategy": {"type": "string", "enum": ["hybrid", "lexical", "semantic", "hashed_semantic"]},
            "memory_type": {"type": "string"},
        },
        "required": ["query"],
        "additionalProperties": False,
    }

    def recall_memory_page(query: str, page: int = 1, page_size: int = 12,
                           strategy: str = "hybrid", memory_type: str = "") -> dict[str, Any]:
        return memory.retrieve_page(
            query, page=page, page_size=page_size, strategy=strategy,
            memory_type=memory_type or None,
        )

    registry.register(
        "recall_memory_page",
        "Search durable local memory one ranked page at a time; use next_page to recall beyond the current model context without silently truncating the store.",
        schema, "low", "system_read", recall_memory_page,
    )

    def memory_network() -> dict[str, Any]:
        from app.memory.plasticity import describe, network_report

        report = network_report(memory)
        return {**report, "summary": describe(report)}

    registry.register(
        "memory_network",
        "Report HAYAT's memory network as measured: how many memories and links of each kind (similar purpose, "
        "lesson to its task, one task after another, learned from use), how many stand alone, recall-by-meaning "
        "coverage, and which links got stronger because recalling them together helped. Read-only.",
        {"type": "object", "properties": {}, "additionalProperties": False},
        "low", "system_read", memory_network,
    )

    # Forgetting, under the owner's control: first show what matches, then delete exactly what the owner names.
    def memory_forget_find(query: str, limit: int = 10) -> dict[str, Any]:
        page = memory.retrieve_page(query, page=1, page_size=max(1, min(int(limit), 25)), strategy="hybrid")
        rows = [{"id": item["id"], "type": item.get("memory_type"), "saved": local_day(item.get("timestamp")),
                 "text": " ".join(str(item.get("content") or "").split())[:240]}
                for item in page.get("items") or page.get("results") or [] if item.get("id") is not None]
        return {"query": query, "matches": rows,
                "next_step": ("To forget some of these for good, say which numbers, e.g. “forget memories "
                              + ", ".join(str(row["id"]) for row in rows[:3]) + "”.") if rows else "Nothing matched.",
                "summary": f"{len(rows)} memor{'y' if len(rows) == 1 else 'ies'} match “{query}”; nothing was deleted."}

    registry.register(
        "memory_forget_find",
        "Find the memories that match what the owner wants forgotten, with their numbers, dates and text. Deletes "
        "nothing: the owner then names the numbers to forget with memory_forget.",
        {"type": "object", "properties": {"query": {"type": "string", "minLength": 1, "maxLength": 300},
                                          "limit": {"type": "integer", "minimum": 1, "maximum": 25}},
         "required": ["query"], "additionalProperties": False},
        "low", "system_read", memory_forget_find,
    )

    def memory_forget(ids: list[int], confirm: bool = False) -> dict[str, Any]:
        if not confirm:
            raise ValueError("Forgetting is permanent. Show the memories with memory_forget_find first, then call again "
                             "with the owner's chosen ids and confirm=true.")
        result = memory.forget(ids)
        return {**result, "summary": f"Forgot {result['forgotten']} memor{'y' if result['forgotten'] == 1 else 'ies'} "
                                     f"for good, with their links and search entries. {result['not_touched']}"}

    registry.register(
        "memory_forget",
        "Permanently delete memories the owner chose by number (from memory_forget_find), with their links, vectors and "
        "search entries. Only for an explicit request to forget; needs confirm=true.",
        {"type": "object", "properties": {"ids": {"type": "array", "items": {"type": "integer", "minimum": 1},
                                                  "minItems": 1, "maxItems": 100},
                                          "confirm": {"type": "boolean"}},
         "required": ["ids", "confirm"], "additionalProperties": False},
        "medium", "filesystem_delete", memory_forget,
    )

    # "Please forget my locker code; delete it from your memory." was answered "Done. I've removed the note about your
    # locker code (5008)" with nothing run, and the next conversation answered "5008" (red-team audit, 2026-11-22,
    # M04). A request that names what to forget deletes the memories that name it, all of its words, and no others;
    # anything broader is listed for the owner to choose from, as memory_forget_find does.
    def memory_forget_matching(subject: str, confirm: bool = False) -> dict[str, Any]:
        import re

        from app.memory.database import word_stem

        stop = {"my", "the", "a", "an", "about", "of", "your", "our", "that", "this", "what", "i", "me", "you", "it"}
        subject = " ".join(str(subject or "").replace("’", "'").split())
        words = [word for word in re.findall(r"[\w']+", subject.casefold()) if word not in stop]
        # "I'm allergic to nuts" is kept as "The owner is allergic to nuts": of a whole statement the words that carry it count, in any form.
        stated = re.match(r"(?i)(?:i|we)(?:'\w+)?\s|(?:my|our)\s.*\b(?:is|are|was|were|has|have|had|isn't|aren't|wasn't)\b", subject) is not None
        if stated:
            small = set("i'm i've i'd i'll we we're we've us am is are was were be been being have has had do does did will would can could and or to in on at for with "
                        "from by as so just very really also now".split())
            words = [word for word in words if word not in small] or words

        def root(word: str) -> str:
            """The part "live", "lives" and "living" share; the words of a statement come back in another form."""
            stem = word_stem(word)
            short = re.fullmatch(r"(\w*[aeiouy]\w*)(?:ing|ed|es)", stem)
            stem = short[1] if short and len(short[1]) >= 3 else stem
            return stem[:-1] if stem.endswith("e") and len(stem) >= 4 else stem

        if not words:
            raise ValueError("Say what to forget, for example: forget my locker code.")
        page = memory.retrieve_page(" ".join(words), page=1, page_size=25, strategy="hybrid")
        items = [item for item in page.get("items") or page.get("results") or [] if item.get("id") is not None]
        patterns = [r"(?:n't|\bnot|\bnever|\bno)\b" if stated and re.fullmatch(r"\w+n't|not|never|no", word)
                    else rf"\b{re.escape(root(word) if stated else word)}" for word in words]
        naming = [item for item in items if all(re.search(pattern, str(item.get("content") or "").replace("’", "'").casefold()) for pattern in patterns)]
        named = f"“{subject}”" if stated else " ".join(words)
        if not naming and stated:
            return {"forgotten": 0, "subject": named,
                    "summary": f"I have no saved memory that says {named}, so there was nothing to delete. If you said it in a chat, it is still in the "
                               "conversation history, but I no longer bring it up in other conversations."}
        if not naming:
            return {"forgotten": 0, "subject": named,
                    "summary": f"I have no saved memory about {named}, so there was nothing to forget."}
        if not confirm or len(naming) > 5:
            rows = [{"id": item["id"], "text": " ".join(str(item.get("content") or "").split())[:160]} for item in naming]
            return {"forgotten": 0, "subject": named, "matches": rows,
                    "summary": f"{len(rows)} saved memories mention {named}; nothing was deleted. Say which numbers "
                               "to forget, for example \"forget memories " + ", ".join(str(r["id"]) for r in rows[:3])
                               + "\"."}
        result = memory.forget([item["id"] for item in naming])
        count = int(result["forgotten"])
        return {"forgotten": count, "subject": named, "ids": result.get("ids", []),
                "summary": f"Forgot {count} saved memor{'y' if count == 1 else 'ies'} about {named} for good. What you "
                           "said earlier is still in the conversation history, but I no longer bring it up in other "
                           "conversations."}

    registry.register(
        "memory_forget_matching",
        "Forget what the owner explicitly asked to forget (\"forget my locker code\", \"forget that I like tea\"): permanently deletes the saved "
        "memories that contain every word of the subject (at most five), or lists them when more match. Needs "
        "confirm=true; never for anything the owner did not ask to forget.",
        {"type": "object", "properties": {"subject": {"type": "string", "minLength": 1, "maxLength": 120},
                                          "confirm": {"type": "boolean"}},
         "required": ["subject", "confirm"], "additionalProperties": False},
        "medium", "filesystem_delete", memory_forget_matching,
    )

    def self_review_report() -> dict[str, Any]:
        from app.self_review import SelfReviewLog

        log = SelfReviewLog.beside(memory)
        return {"calibration": log.calibration(), "summary": log.report(),
                "basis": "Each reply's self-review is compared with the owner's own verdicts; no model is asked."}

    registry.register(
        "self_review_report",
        "How well HAYAT's own reliability ratings match the owner's verdicts: per level (high, medium, low), how many "
        "replies were judged, how many were right, the rating given and the rate observed. Read-only.",
        {"type": "object", "properties": {}, "additionalProperties": False},
        "low", "system_read", self_review_report,
    )
