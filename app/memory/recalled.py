"""The part of a long record that bears on what is asked.

A recalled record went into the prompt as its first 1,000 characters. HAYAT's records average about 10,000, so the
sentence a record was recalled for often stood further down and was never shown, while eight such openings cost some
2,000 tokens to read on every turn, about four seconds before the first word on this laptop (2026-12-21). A long
record is now shown as its first lines, which say what it is about, and the passages that hold the words of the
question; what is left out is marked.
"""
from __future__ import annotations

from app.reading import passages, scores

#: Characters shown of one record. Shorter records are shown whole.
ROOM = 640
#: Characters in one passage: about two sentences.
PIECE = 220
#: What stands where a part was left out.
GAP = "[…]"


def recalled_part(content: str, question: str, room: int = ROOM) -> str:
    """``content`` when it fits in ``room`` characters, else its opening and the passages that bear on ``question``."""
    text = str(content or "").strip()
    if len(text) <= room:
        return text
    cuts = passages(text, size=PIECE)
    value = scores(cuts, question)
    if not cuts or not any(one > 0 for one in value):
        return text[:room].rstrip() + f" {GAP}"
    chosen = {0}
    spent = len(cuts[0].words)
    for index in sorted(range(len(cuts)), key=lambda one: (-value[one], one)):
        if value[index] <= 0:
            break
        cost = len(cuts[index].words) + len(GAP) + 1
        if index in chosen or spent + cost > room:
            continue
        chosen.add(index)
        spent += cost
    pieces: list[str] = []
    for index in sorted(chosen):
        if index and index - 1 not in chosen:
            pieces.append(GAP)
        pieces.append(cuts[index].words.strip())
    if max(chosen) < len(cuts) - 1:
        pieces.append(GAP)
    return "\n".join(pieces)
