"""A picture whose text is sideways or upside down, turned upright before the vision model reads it.

Red-team V04 (2026-11-22): a word turned a quarter turn was read letter by letter down the page ("meLxZN" for ZMYPB)
by the vision model, which reads the same word upright without fault (V01-V05). For a question about the text in a
picture, the on-device OCR reads the picture as it is and turned 90, 180 and 270 degrees; when one turn reads clearly
more text than the picture as it is, the vision model is shown that one and told what the OCR read. A picture with no
readable text, or whose text reads best as it is, is shown unchanged.
"""
from __future__ import annotations

import re
import tempfile
from collections.abc import Callable
from pathlib import Path

#: A question about the text in a picture: what is written, what it says, a word, a sign, a label.
TEXT_QUESTION = re.compile(r"(?i)\b(?:words?|text|written|writing|says?|spell\w*|read|letters?|captions?|labels?|signs?|"
                           r"titles?|handwrit\w*|numbers?\s+(?:on|in)|code)\b")
#: How much more a turn must read than the picture as it is: at least this many letters, and twice as many.
MIN_READ = 3


def _plausible(word: str) -> bool:
    """A word as text is written: plain letters in one case (or Title case), or plain digits.

    Read upside down, the audit's words came out as "SdNOH", "8dÅVNZ", "zxuvnD", "dOHSLN": mixed case, digits among
    letters, letters that are not plain. Read the right way up they came out exactly ("HGNPS", "ZMYPB", "QUARTZ").
    """
    return word.isascii() and (word.isdigit() or (word.isalpha() and (word.isupper() or word.islower() or word.istitle())))


def readable(text: str) -> int:
    """Letters and digits in plausible words of three or more: a stack of single letters read down a page, or a word
    read upside down, counts for nothing."""
    return sum(len(word) for word in re.findall(r"[^\W_]{3,}", str(text or "")) if _plausible(word))


def _score(text: str) -> tuple[int, int]:
    # On a tie, the reading with more capitals: "ABCDE" upside down came out "aaogv", all lower case.
    return readable(text), sum(1 for char in str(text or "") if char.isascii() and char.isupper())


def _ocr(path: Path) -> str:
    from app.perception.camera.ocr import LocalOCR

    backend = LocalOCR()._backend()
    if not backend.available:
        return ""
    return str(backend.read(path).get("text") or "")


def upright(path: Path, question: str, *, read: Callable[[Path], str] | None = None) -> tuple[Path, int, str]:
    """(the picture to show, the degrees it was turned anticlockwise, what the OCR read in it).

    The picture to show is `path` itself unless a turn reads clearly better; then it is a temporary PNG that the caller
    deletes when it is done with it.
    """
    path = Path(path)
    if not TEXT_QUESTION.search(question or ""):
        return path, 0, ""
    read = read or _ocr
    try:
        from PIL import Image

        with Image.open(path) as opened:
            image = opened.convert("RGB")
    except Exception:
        return path, 0, ""
    as_it_is = read(path)
    best_turn, best_text = 0, as_it_is
    with tempfile.TemporaryDirectory(prefix="hayat-upright-") as folder:
        for turn in (90, 180, 270):
            candidate = Path(folder) / f"turn{turn}.png"
            image.rotate(turn, expand=True).save(candidate)
            text = read(candidate)
            if _score(text) > _score(best_text):
                best_turn, best_text = turn, text
    if best_turn == 0 or readable(best_text) < MIN_READ or readable(best_text) < 2 * readable(as_it_is):
        return path, 0, " ".join(str(as_it_is).split())
    handle, name = tempfile.mkstemp(prefix="hayat-upright-", suffix=".png")
    import os

    os.close(handle)
    image.rotate(best_turn, expand=True).save(name)
    return Path(name), best_turn, " ".join(str(best_text).split())
