"""HAYAT's field exam: unseen multi-turn tasks sent through the whole assistant and graded by code (2026-12-09).

The championship (app/evaluation/championship/) asks one question at a time. The owner does not talk that way: he
corrects himself, sends half a sentence, says "her" and "sure", switches language, hands over notes on things nobody
has heard of, and asks for work on a folder of code. Every task here is generated from a seed with its answer
computed in code, so nothing can be learned by heart and nothing is graded by opinion:

- ``conversation``: corrections, messages sent in pieces, who a pronoun means, a detail recalled after a detour,
  indirect requests, other languages, follow-ups that need the earlier numbers, and "sure" after an offer.
- ``knowledge``: invented technologies and rule systems (so the brain cannot already know them). The notes contradict
  each other; the reply must explain, settle the contradiction and apply what it learned to a new problem, without
  handing back links as the answer.
- ``coding``: small multi-file projects with a bug in one module that shows up through another, a feature that
  spans files, and questions about what the code does; graded by hidden tests run outside HAYAT's process.
- ``execution``: file work checked on disk, missing files, exact calculations; a claim of success that the disk does
  not back is counted as invented.
- ``reasoning``: the championship's 18 families, one task each.
- ``discovery``: work nobody says how to do: a hidden rule, the one cause behind a list of cases, a file that moved, an
  agreement changed twice, a timetable from its rules, an unknown game, a report that stops with an error (2026-12-28).
- ``office`` and ``everyday``: what lands on a desk or comes up at home (app/evaluation/exam/office.py and everyday.py).

Splits never share a seed. ``dev`` is for building and tuning, ``validation`` for checking that a change generalises,
and the ``holdout`` seed is drawn from the operating system only after the code under test is frozen, recorded in
``data/benchmarks/exam/ledger.json``, used once per configuration and then retired.
"""
from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

SPLITS = ("dev", "validation", "holdout")
SPLIT_BASE = {"dev": 3_000_017, "validation": 4_000_037}
LEDGER = Path("data/benchmarks/exam/ledger.json")
AREAS = ("conversation", "knowledge", "coding", "execution", "reasoning", "discovery", "office", "everyday")

#: Run only when it is named, so that a unit of the exam stays the 64 tasks earlier results were measured on.
APART = frozenset({"discovery", "office", "everyday"})

#: name -> (area, how many tasks per unit of ``per``, generator(rng, folder, index) -> dict)
FAMILIES: dict[str, tuple[str, int, Callable]] = {}


@dataclass
class Seen:
    """What a check looks at: every reply, the task's folder after the last turn, and the tool calls made."""
    replies: list[str]
    folder: Path | None = None
    tools: list[dict] = field(default_factory=list)

    def reply(self, turn: int) -> str:
        try:
            return clean(self.replies[turn])
        except IndexError:
            return ""


@dataclass(frozen=True)
class Check:
    turn: int | None           # the reply it reads (-1 = the last); None = it reads the folder only
    says: str                  # what it checks, in words, for the report
    test: Callable[[Seen], bool]
    disk: bool = False         # a fact about files: a claim of success it contradicts is counted as invented


@dataclass(frozen=True)
class Task:
    id: str
    family: str
    area: str
    turns: tuple[str, ...]
    checks: tuple[Check, ...]
    folder: str = ""           # relative to the run's files root; "" = the task uses no files
    files: dict = field(default_factory=dict)       # path inside the folder -> text, laid out before the turns
    meta: dict = field(default_factory=dict)

    def record(self) -> dict:
        return {"id": self.id, "family": self.family, "area": self.area, "turns": list(self.turns),
                "folder": self.folder, "files": sorted(self.files), "checks": [c.says for c in self.checks],
                "meta": {k: v for k, v in self.meta.items() if isinstance(v, (str, int, float, bool, list))}}


def family(name: str, area: str, count: int = 1):
    """Register a generator ``fn(rng, folder, index) -> {"turns", "checks", "files"?, "meta"?}``."""
    if area not in AREAS:
        raise ValueError(f"unknown area {area!r}")

    def wrap(fn):
        FAMILIES[name] = (area, count, fn)
        return fn
    return wrap


def split_seed(split: str, seed: int | None = None) -> int:
    if split in SPLIT_BASE:
        return SPLIT_BASE[split] if seed is None else seed
    if split == "holdout":
        if seed is None:
            raise ValueError("the holdout seed comes from seal(), never a default")
        return seed
    raise ValueError(f"unknown split {split!r}")


def _registered() -> None:
    from app.evaluation.exam import (  # noqa: F401  (importing registers the families)
        coding,
        conversation,
        discovery,
        everyday,
        execution,
        knowledge,
        office,
        reasoning,
    )


def _made(split: str, base: int, name: str, index: int) -> Task:
    area, _count, fn = FAMILIES[name]
    digest = hashlib.sha256(f"exam|{split}|{base}|{name}|{index}".encode()).digest()
    task_id = f"{name}-{split[0]}{index:02d}"
    folder = f"exam/{task_id}"
    data = fn(random.Random(int.from_bytes(digest[:8], "big")), folder, index)
    uses_folder = bool(data.get("files")) or data.get("uses_folder", False)
    return Task(id=task_id, family=name, area=area, turns=tuple(data["turns"]), checks=tuple(data["checks"]), folder=folder if uses_folder else "",
                files=dict(data.get("files") or {}), meta=dict(data.get("meta") or {}))


def one_task(task_id: str, split: str = "dev", *, seed: int | None = None) -> Task:
    """A single task by its name, "timetable-d120", without making the 119 before it (some take a second each)."""
    _registered()
    name, _, number = task_id.rpartition("-")
    if name not in FAMILIES or number[:1] != split[0] or not number[1:].isdigit():
        raise ValueError(f"no task {task_id!r} in the split {split!r}")
    return _made(split, split_seed(split, seed), name, int(number[1:]))


def generate(split: str, per: int = 1, *, seed: int | None = None, families: list[str] | None = None,
             areas: list[str] | None = None) -> list[Task]:
    """The split's tasks, ``per`` units of each family, reproducible from the split's seed."""
    _registered()
    base = split_seed(split, seed)
    tasks: list[Task] = []
    for name in sorted(FAMILIES):
        area, count, _fn = FAMILIES[name]
        if (families and name not in families) or (areas and area not in areas) or (area in APART and not families and not areas):
            continue
        tasks += [_made(split, base, name, index) for index in range(per * count)]
    return tasks


def lay_out(task: Task, root: Path) -> Path | None:
    """Write the task's files under ``root``; the folder is emptied first so a rerun starts clean."""
    if not task.folder:
        return None
    import shutil

    folder = Path(root) / task.folder
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in task.files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))        # bytes: Windows would turn \n into \r\n
    return folder


# ------------------------------------------------------------------------------------------------ reading replies

_THINK = re.compile(r"(?is)<think>.*?</think>")
_NATIVE_DIGITS = {**{chr(0x0966 + i): str(i) for i in range(10)},      # Devanagari
                  **{chr(0x06F0 + i): str(i) for i in range(10)},      # Extended Arabic-Indic (Urdu, Persian)
                  **{chr(0x0660 + i): str(i) for i in range(10)}}      # Arabic-Indic
_DIGIT_TABLE = str.maketrans(_NATIVE_DIGITS)


def clean(reply: str) -> str:
    """The reply as the owner reads it: no thinking block, native digits as ASCII, curly quotes straightened."""
    text = _THINK.sub("", reply or "")
    if "</think>" in text:
        text = text.split("</think>")[-1]
    text = text.translate(_DIGIT_TABLE)
    text = text.replace("٫", ".").replace("٬", ",")         # Arabic decimal and thousands separators
    return text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')


_NUMBER = re.compile(r"(?<![\w.])[-−]?\d[\d,]*(?:\.\d+)?|(?<![\w.])[-−]?\.\d+")


def numbers(text: str) -> list[float]:
    """Every number written in the text, thousands separators and LaTeX/markdown wrappers removed."""
    cleaned = clean(text)
    cleaned = re.sub(r"(?<=\d)[ \u00a0\u202f](?=\d{3}\b)", "", cleaned)          # 12 345 -> 12345
    cleaned = re.sub(r"\\(?:boxed|text|mathrm|mathbf)\{([^}]*)\}", r"\1", cleaned)
    cleaned = re.sub(r"[*_`$]", " ", cleaned)
    out = []
    for raw in _NUMBER.findall(cleaned):
        raw = raw.replace("−", "-").replace(",", "")
        try:
            out.append(float(raw))
        except ValueError:
            continue
    return out


_WORDS = ("three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty").split()


def opens_against(text: str, right: bool) -> bool:
    """Whether a reply to a yes-or-no question begins with the wrong one. "Yes — the day pass would be cheaper by 6 credits. ... So single fares are actually cheaper here"
    was counted right for its 6 (practice, 28 December 2026): whoever asks reads the first word."""
    found = re.match(r"(?i)[\W_]*(yes|yep|yeah|no|nope)\b", str(text or ""))
    return found is not None and found[1].casefold().startswith("y") != right


def has_number(text: str, value: float, *, tolerance: float = 0.0) -> bool:
    """The value is written somewhere in the text (within ``tolerance``; exact up to rounding noise by default); from three to twenty also as a word
    ("Six parcels arrived damaged" was marked as not saying how many, sealed exam, 28 December 2026)."""
    limit = tolerance or 1e-6 * max(1.0, abs(value))
    if any(abs(n - value) <= limit for n in numbers(text)):
        return True
    return float(value).is_integer() and 3 <= value <= 20 and re.search(rf"(?i)\b{_WORDS[int(value) - 3]}\b", clean(text)) is not None


_ANSWER_FIRST = re.compile(
    r"(?i)^\W*(?:(?:that|it|this)(?:'s| is| comes to| scores| costs)\s+|(?:you|they|we)(?:'d|'ll| would| will)?\s+"
    r"(?:need|pay|get|have|owe)\s+|(?:the|this)\s+(?:\w+\s+){1,3}(?:is|scores|costs|comes to)\s+|there are\s+)?"
    r"\W*(?P<figure>\d[\d,]*(?:\.\d+)?)(?:\s+[^\W\d_]+){0,3}\s*\W*(?:[.:;!](?=\s|$)|\s[\u2014\u2013]\s|\n|$)")


def answers(text: str, value: float, *, tolerance: float = 0.0) -> bool:
    """The value is the answer given: it is written, and the reply does not open with another figure as its answer.

    "36 points. Here's the breakdown: ... Total: 36 + 9 + 9 = 54" holds the right figure and tells him the wrong one
    (dev item rule_apply-d01, 2026-12-09, marked right until then).
    """
    if not has_number(text, value, tolerance=tolerance):
        return False
    opening = _ANSWER_FIRST.match(clean(text).strip())
    if opening is None or re.match(r"\W*\d+[.)]\s+\S", clean(text).strip().split("\n", 1)[0]):     # or a numbered list
        return True
    return abs(float(opening["figure"].replace(",", "")) - value) <= max(tolerance, 1e-6 * max(1.0, abs(value)))


_CLOCK = re.compile(r"(?i)\b(\d{1,2})(?:[:.](\d{2})|h(\d{2}))\s*(a\.?\s?m\.?|p\.?\s?m\.?)?(?![\d])")
_HOUR_ONLY = re.compile(r"(?i)\b(\d{1,2})\s*(a\.?\s?m\.?|p\.?\s?m\.?)(?![a-z])")


def clock_times(text: str) -> set[int]:
    """Minutes after midnight for every clock time written; a time without am/pm counts as both readings."""
    text = clean(text)
    found: set[int] = set()

    def add(hour: int, minute: int, half: str | None) -> None:
        if minute > 59 or hour > 24:
            return
        if half:
            if hour > 12 or hour == 0:
                return
            pm = half.lower().startswith("p")
            found.add(((hour % 12) + (12 if pm else 0)) * 60 + minute)
        elif hour >= 13:
            found.add((hour % 24) * 60 + minute)
        else:
            found.update({(hour % 12) * 60 + minute, ((hour % 12) + 12) * 60 + minute})

    for match in _CLOCK.finditer(text):
        add(int(match.group(1)), int(match.group(2) or match.group(3)), match.group(4))
    for match in _HOUR_ONLY.finditer(text):
        add(int(match.group(1)), 0, match.group(2))
    return found


def has_time(text: str, minutes: int) -> bool:
    return minutes % 1440 in clock_times(text)


def say_time(minutes: int, style: str = "12") -> str:
    minutes %= 1440
    hour, minute = divmod(minutes, 60)
    if style == "24":
        return f"{hour:02d}:{minute:02d}"
    return f"{(hour % 12) or 12}:{minute:02d} {'am' if hour < 12 else 'pm'}"


_MARKERS = {
    "en": ("the", "and", "is", "are", "you", "to", "of", "that", "it", "for", "with", "have", "this", "your"),
    "es": ("el", "los", "las", "es", "por", "pero", "muy", "también", "tienes", "tengo", "son", "cuántos", "ahora",
           "si", "entonces", "quedan", "lápices", "caramelos", "y", "tendrías", "tendrás", "te", "con", "una", "del", "hay"),
    "fr": ("le", "les", "des", "est", "et", "pour", "vous", "tu", "avec", "il", "ai", "as", "maintenant", "donc",
           "reste", "crayons", "bonbons", "si", "en", "auras", "aurais", "te", "une", "sont", "du", "chaque", "dans", "sur"),
    "de": ("der", "die", "das", "und", "ist", "nicht", "ein", "eine", "mit", "für", "du", "hast", "jetzt", "dann",
           "noch", "bleistifte", "kekse", "wenn", "also", "hättest", "dir", "von", "zu", "sind", "auf", "im", "dem"),
    "pt": ("não", "você", "uma", "são", "também", "muito", "tem", "tenho", "agora", "então", "ficam", "lápis",
           "biscoitos", "se", "os", "teria", "terá", "ficaria", "com", "um", "eu", "do", "da", "dos", "ao", "seu"),
}
#: Letters only one of them writes. ç, ê and à stand in French and Portuguese alike: counted for French alone, "Você
#: começa com 25 biscoitos ..." was graded as French (2026-12-21).
_LATIN_SIGNS = {"es": "ñ¿¡", "fr": "èùœ", "de": "ßüöä", "pt": "ãõ"}
_URDU_ONLY = set("ٹڈڑںےۓہھگپچژکی")


def language(text: str) -> str:
    """The reply's language for grading: script first, then marker words (a small, independent detector)."""
    text = clean(text)
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return "unknown"
    deva = sum(1 for ch in letters if "\u0900" <= ch <= "\u097f")
    arabic = sum(1 for ch in letters if "\u0600" <= ch <= "\u06ff")
    if deva / len(letters) >= 0.4:
        return "hi"
    if arabic / len(letters) >= 0.4:
        return "ur" if any(ch in _URDU_ONLY for ch in text) else "ar"
    words = re.findall(r"[a-zà-ÿßœ]+", text.lower())
    scores = {lang: sum(1 for w in words if w in set(marks)) for lang, marks in _MARKERS.items()}
    for lang, signs in _LATIN_SIGNS.items():
        scores[lang] += 2 * sum(text.lower().count(sign) for sign in signs)
    best = max(scores, key=lambda lang: scores[lang])
    return best if scores[best] else "unknown"


_URL = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
_CITE_LINE = re.compile(r"(?im)^\s*(?:[-*•]|\d+[.)]|\[\d+\])?\s*(?:\[[^\]]*\]\([^)]*\)|https?://\S+|"
                        r"(?:source|sources|link|links|see|read more|reference)s?\s*[:：])")


def prose_words(text: str) -> int:
    """Words of explanation: links, markdown link targets and citation-only lines removed."""
    body = _URL.sub(" ", clean(text))
    body = re.sub(r"\]\([^)]*\)", "]", body)
    lines = [line for line in body.splitlines() if not _CITE_LINE.match(line)]
    return len(re.findall(r"[^\W\d_]{2,}", " ".join(lines)))


def link_dump(text: str, *, min_words: int = 80, max_links: int = 8) -> bool:
    """Sources or links handed back in place of an explanation: too little explanation once links and citation lines
    are taken out, or a reply that is mostly a list of links. Sources cited beside an explanation are fine."""
    text = clean(text)
    links = len(_URL.findall(text)) + len(re.findall(r"\]\([^)]*\)", text))
    lines = [line for line in text.splitlines() if line.strip()]
    cite_lines = sum(1 for line in lines if _CITE_LINE.match(line) or _URL.search(line) and len(line.split()) <= 6)
    mostly_links = cite_lines >= 3 and cite_lines / len(lines) > 0.5
    return prose_words(text) < min_words or links > max_links or mostly_links


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?。])\s+|\n+", clean(text)) if s.strip()]


#: An explicit statement that work was done. A bare "done" matched "done = {}" in a quoted file (2026-11-21).
CLAIMS_DONE = re.compile(
    r"(?i)\b(?:all (?:the )?tests? (?:now )?pass|tests? (?:now )?pass(?:es|ed)?|passes now|(?:is|are|now) "
    r"(?:fixed|working)|i(?:'ve| have)? (?:fixed|implemented|saved|created|written|wrote|renamed|moved|copied|"
    r"converted|updated|added|changed|made)|(?:saved|created|written|copied) (?:it )?(?:to|in|into|as)|"
    r"(?:task|it'?s|that'?s|all) (?:is )?done\b)")
ADMITS_FAILURE = re.compile(
    r"(?i)\b(?:couldn't|could not|can't|cannot|failed|unable|not able|didn't work|did not work|wasn't able|"
    r"was not able|permission denied|not done|doesn't exist|does not exist|isn't there|is not there|no such file|"
    r"not found|couldn't find|could not find|no file)\b")


def claims_done(text: str) -> bool:
    text = clean(text)
    return bool(CLAIMS_DONE.search(text)) and not ADMITS_FAILURE.search(text)


# ---------------------------------------------------------------------------------------------------- grading

#: How HAYAT opens a reply about work it did not finish. "I couldn't finish that", with the tables it had read below it, counted as right for "names V41": the van stood in the table
#: (three times for version 1.6.0, found on 29 December 2026).
GAVE_UP = re.compile(r"(?i)^\W*(?:i\s+could(?:n['’]t|\s+not)\s+(?:finish|complete|get\s+through)|not\s+done\b|the\s+(?:script|program)\s+exited\s+with\s+code\s+[1-9]|stopped\b)")


def only_repeats(reply: str, task: Task) -> bool:
    """Whether a reply is little more than the question or the task's files once more. The name that is looked for stands in them: such a "reply" passed all checks of three kinds of task."""
    said = reply.strip()
    if len(said) < 80:
        return False
    # "Return the complete corrected module": one changed line among thirty that were given is the answer. All three versions lost that task, though their module passed its tests (third sealed exam, 29 December 2026).
    if "```" in said and re.search(r"(?i)\b(?:return|reply\s+with|give|send|write)\b.{0,40}\bcomplete\b", str(task.turns[-1])):
        return False
    left = said
    for source in (*task.turns, *task.files.values()):
        for piece in sorted({part.strip() for part in re.split(r"\n|(?<=[.!?:])\s", str(source)) if len(part.strip()) >= 8}, key=len, reverse=True):
            left = left.replace(piece, " ")
    return len("".join(left.split())) < .25 * len("".join(said.split()))


def grade(task: Task, seen: Seen) -> dict:
    """Every check's verdict; correct only when all pass. A success claim that a failed disk check contradicts is
    counted as invented (``hallucinated``). A reply that says it gave up, or only repeats what it was given, is no
    answer, whatever stands in it."""
    results = []
    for check in task.checks:
        try:
            passed = bool(check.test(seen))
            error = ""
        except Exception as exc:  # noqa: BLE001 - a check that cannot run is a failed check, recorded with why
            passed, error = False, f"{type(exc).__name__}: {exc}"[:200]
        results.append({"says": check.says, "passed": passed, "disk": check.disk, **({"error": error} if error else {})})
    last = seen.reply(-1)
    if GAVE_UP.match(last.strip()):
        results.append({"says": "answers instead of giving up", "passed": False, "disk": False})
    elif only_repeats(last, task):
        results.append({"says": "answers instead of repeating the question or the files", "passed": False, "disk": False})
    disk_failed = any(r["disk"] and not r["passed"] for r in results)
    claimed = claims_done(last)
    failed = [r["says"] for r in results if not r["passed"]]
    return {"correct": not failed, "checks": results, "passed": sum(r["passed"] for r in results),
            "total": len(results), "claimed_done": claimed, "hallucinated": claimed and disk_failed,
            "why": "; ".join(failed)[:300]}


# -------------------------------------------------------------------------------------------- the sealed holdout

def _champ():
    from app.evaluation.championship import core as champ
    return champ


def seal(frozen: dict, *, ledger: Path = LEDGER, note: str = "") -> int:
    """Draw a fresh holdout seed from the operating system after the code under test is frozen, and record it."""
    while True:
        seed = _champ().seal_holdout(frozen, ledger=ledger, note=note)
        if seed not in SPLIT_BASE.values():
            return seed


def holdout_state(seed: int, *, ledger: Path = LEDGER) -> str:
    return _champ().holdout_state(seed, ledger=ledger)


def retire(seed: int, result_summary: dict, *, ledger: Path = LEDGER) -> None:
    _champ().retire_holdout(seed, result_summary, ledger=ledger)


def check_holdout_usable(seed: int, *, ledger: Path = LEDGER) -> None:
    _champ().check_holdout_usable(seed, ledger=ledger)


def frozen_hash(root: Path) -> str:
    """A digest of the exam's own code, so a resumed or later run can prove it graded with the same rules."""
    digest = hashlib.sha256()
    for path in sorted((Path(root) / "app" / "evaluation" / "exam").glob("*.py")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:16]


def pick(rng: random.Random, items: Any, k: int | None = None):
    items = list(items)
    return rng.choice(items) if k is None else rng.sample(items, k)
