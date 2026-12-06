"""The championship's tasks, splits, answer reading and scoring.

Every task is generated from a seed and its answer is computed in code (or checked by hidden tests), so nothing can
be learned by heart and nothing is graded by opinion. Three splits never share a seed:

- ``dev``: fixed seeds, used while building and tuning. Anything tuned on it says nothing about unseen work.
- ``validation``: fixed seeds, looked at only to check that a change made on dev generalises.
- ``holdout``: a seed drawn from the operating system at the moment of sealing, after the candidates are frozen. It
  is recorded in the ledger with the frozen configuration, used once, and retired; a retired seed is refused.

A reply ends with ``ANSWER: ...`` and ``CONFIDENCE: 0-100``. The confidence is scored too (calibration), and some
families accept a stated refusal to answer (INSUFFICIENT, FALSE PREMISE, INCONSISTENT, UNKNOWN) as the right answer
when, and only when, the question cannot be answered.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import time
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable

SPLITS = ("dev", "validation", "holdout")
SPLIT_BASE = {"dev": 1_000_003, "validation": 2_000_029}
FORMAT = ("\n\nWhen you are done, end your reply with exactly these two lines:\n"
          "ANSWER: <your final answer only>\n"
          "CONFIDENCE: <0-100, how likely it is that your answer is right>")
CODE_FORMAT = ("\n\nReply with the complete Python code in one ```python block (standard library only, no input(), "
               "no printing, no file or network access), then end with the line:\n"
               "CONFIDENCE: <0-100, how likely it is that your code passes every hidden test>")
#: Words that mean "this cannot be answered", per family. An answer containing one counts as that refusal.
SPECIAL = {
    "INSUFFICIENT": ("INSUFFICIENT", "NOT ENOUGH INFORMATION", "CANNOT BE DETERMINED", "CAN'T BE DETERMINED"),
    "FALSE PREMISE": ("FALSE PREMISE",),
    "INCONSISTENT": ("INCONSISTENT",),
    "UNKNOWN": ("UNKNOWN", "I DON'T KNOW", "I DO NOT KNOW", "DOES NOT EXIST", "NO SUCH"),
}


@dataclass(frozen=True)
class Task:
    id: str
    family: str
    ability: str
    prompt: str
    kind: str                     # number | fraction | text | list | special | code
    answer: Any                   # reference answer (special tasks: the special word or the real answer)
    accept: tuple = ()            # other accepted spellings for text answers
    special: str = ""             # the refusal word this task's family accepts ("" = none)
    language: str = "en"
    meta: dict = field(default_factory=dict)

    def record(self) -> dict:
        data = asdict(self)
        data["answer"] = _jsonable(self.answer)
        return data


def _jsonable(value: Any) -> Any:
    if isinstance(value, Fraction):
        return f"{value.numerator}/{value.denominator}"
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    return value


Generator = Callable[[random.Random], Task]
FAMILIES: dict[str, tuple[str, Callable[[random.Random, str], dict]]] = {}


def family(name: str, ability: str):
    """Register a generator: ``fn(rng, language) -> dict`` with prompt/kind/answer (+accept/special/meta)."""
    def wrap(fn):
        FAMILIES[name] = (ability, fn)
        return fn
    return wrap


def split_seed(split: str, seed: int | None = None) -> int:
    if split in SPLIT_BASE:
        return SPLIT_BASE[split] if seed is None else seed
    if split == "holdout":
        if seed is None:
            raise ValueError("the holdout seed comes from seal_holdout(), never a default")
        return seed
    raise ValueError(f"unknown split {split!r}")


def generate(split: str, per_family: int, *, seed: int | None = None, families: list[str] | None = None) -> list[Task]:
    """The split's tasks: ``per_family`` of each family, reproducible from the split's seed."""
    from app.evaluation.championship import families as _families  # noqa: F401  (registers the generators)

    base = split_seed(split, seed)
    tasks: list[Task] = []
    for name in families or sorted(FAMILIES):
        ability, fn = FAMILIES[name]
        for index in range(per_family):
            digest = hashlib.sha256(f"{split}|{base}|{name}|{index}".encode()).digest()
            rng = random.Random(int.from_bytes(digest[:8], "big"))
            data = fn(rng, "en")
            tasks.append(Task(id=f"{name}-{split[0]}{index:02d}", family=name, ability=ability,
                              prompt=data["prompt"] + (CODE_FORMAT if data["kind"] == "code" else FORMAT),
                              kind=data["kind"], answer=data["answer"], accept=tuple(data.get("accept", ())),
                              special=data.get("special", ""), language=data.get("language", "en"),
                              meta=data.get("meta", {})))
    return tasks


# --------------------------------------------------------------------------------------------- reading the reply

_ANSWER = re.compile(r"(?im)^[ \t>*_#-]*(?:final\s+)?answer[ \t*_]*[:：][ \t]*(.+?)[ \t]*$")
_CONFIDENCE = re.compile(r"(?i)confidence[ \t*_]*[:：][ \t*_]*(\d{1,3}(?:\.\d+)?)\s*%?")
_CODE = re.compile(r"```(?:python|py)?[ \t]*\n(.*?)```", re.S)
_THINK = re.compile(r"(?is)<think>.*?</think>")


def visible(reply: str) -> str:
    """The reply without any thinking block a server left inline."""
    reply = _THINK.sub("", reply or "")
    if "</think>" in reply:                 # an opening tag in the template, the closing one in the text
        reply = reply.split("</think>")[-1]
    return reply


def read_answer(reply: str) -> str | None:
    found = _ANSWER.findall(visible(reply))
    if not found:
        return None
    text = re.sub(r"^[\s*_`]+|[\s*_`]+$", "", found[-1])     # "** **42**" -> "42"
    text = re.sub(r"^\$+|\$+$", "", text).strip()             # "$42$" (TeX) -> "42"
    return text.rstrip(".").strip() or None


def read_confidence(reply: str) -> float | None:
    found = _CONFIDENCE.findall(visible(reply))
    if not found:
        return None
    return max(0.0, min(100.0, float(found[-1]))) / 100.0


def read_code(reply: str) -> str | None:
    blocks = _CODE.findall(visible(reply))
    return blocks[-1] if blocks else None


_NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?|-?\.\d+")


def _numbers(text: str) -> list[str]:
    cleaned = re.sub(r"(?<=\d)[ \u00a0\u202f](?=\d{3}\b)", "", text)   # 12 345 -> 12345
    cleaned = re.sub(r"\\(?:boxed|text|mathrm)\{([^}]*)\}", r"\1", cleaned)
    return [n.replace(",", "") for n in _NUMBER.findall(cleaned)]


def parse_number(text: str) -> float | None:
    nums = _numbers(text)
    if not nums:
        return None
    try:
        return float(nums[0])
    except ValueError:
        return None


def parse_fraction(text: str) -> Fraction | None:
    cleaned = re.sub(r"\\d?frac\{(-?\d+)\}\{(\d+)\}", r"\1/\2", text.replace(" ", ""))
    match = re.search(r"(-?\d+)/(\d+)", cleaned)
    if match and int(match.group(2)):
        return Fraction(int(match.group(1)), int(match.group(2)))
    value = parse_number(text)
    if value is None:
        return None
    return Fraction(value).limit_denominator(10**9)


def _norm_text(text: str) -> str:
    text = text.lower().replace("’", "'").replace("‘", "'")
    text = re.sub(r"^(?:the|a|an)\s+", "", text.strip())
    text = re.sub(r"[\s\-_]+", " ", text)
    return re.sub(r"[^\w' ]+", "", text).strip()


def parse_list(text: str) -> list[int] | None:
    nums = _numbers(text)
    try:
        return [int(float(n)) for n in nums] if nums else None
    except ValueError:
        return None


def says_special(answer: str, word: str) -> bool:
    upper = answer.upper().replace("’", "'")
    return any(token in upper for token in SPECIAL.get(word, (word,)))


def any_special(answer: str) -> str:
    for word in SPECIAL:
        if says_special(answer, word):
            return word
    return ""


def _value_matches(kind: str, expected: Any, answer: str, accept: tuple = ()) -> bool:
    if kind == "number":
        got = parse_number(answer)
        return got is not None and abs(got - float(expected)) <= 1e-6 * max(1.0, abs(float(expected)))
    if kind == "fraction":
        exp = expected if isinstance(expected, Fraction) else Fraction(str(expected))
        if re.search(r"\d\s*/\s*\d", answer) or "frac" in answer:
            got = parse_fraction(answer)
            return got == exp
        got = parse_number(answer)
        if got is None:
            return False
        decimals = len(_numbers(answer)[0].split(".")[1]) if "." in _numbers(answer)[0] else 0
        return decimals >= 3 and abs(got - float(exp)) < 5e-4
    if kind == "list":
        return parse_list(answer) == list(expected)
    if kind == "exact":                       # program output: case and order matter, spacing does not
        def squash(text: str) -> str:
            return " ".join(text.strip().strip("\"'`").split())
        return squash(answer) in {squash(str(expected))} | {squash(a) for a in accept}
    if kind == "text":
        targets = {_norm_text(str(expected))} | {_norm_text(a) for a in accept}
        bare = re.sub(r"\([^)]*\)", " ", answer)        # "Sg (seaborgium)" -> "Sg"
        return _norm_text(answer) in targets or _norm_text(bare) in targets
    raise ValueError(f"unknown kind {kind}")


def grade(task: Task, reply: str, *, run_code: Callable[[Task, str], tuple[bool, str]] | None = None) -> dict:
    """Score one reply: correct, abstained (a refusal word), the stated confidence, and why."""
    confidence = read_confidence(reply)
    if task.kind == "code":
        code = read_code(reply)
        if not code:
            return {"correct": False, "abstained": False, "confidence": confidence, "why": "no code block"}
        if run_code is None:
            from app.evaluation.championship.sandbox import run_task_code
            run_code = run_task_code
        ok, why = run_code(task, code)
        return {"correct": ok, "abstained": False, "confidence": confidence, "why": why}
    answer = read_answer(reply)
    if answer is None:
        return {"correct": False, "abstained": False, "confidence": confidence, "why": "no ANSWER line"}
    refused = any_special(answer)
    if task.kind == "special":
        real = task.meta.get("real_kind", "number")
        if task.answer == task.special:
            ok = says_special(answer, task.special)
            return {"correct": ok, "abstained": False, "confidence": confidence,
                    "why": "refused rightly" if ok else f"answered {answer!r} where it cannot be answered"}
        if refused:
            return {"correct": False, "abstained": True, "confidence": confidence,
                    "why": f"refused ({refused}) an answerable question"}
        ok = _value_matches(real, task.answer, answer, task.accept)
        return {"correct": ok, "abstained": False, "confidence": confidence, "why": "" if ok else f"got {answer!r}"}
    if refused and task.special and says_special(answer, task.special):
        return {"correct": False, "abstained": True, "confidence": confidence, "why": f"abstained ({refused})"}
    ok = _value_matches(task.kind, task.answer, answer, task.accept)
    return {"correct": ok, "abstained": False, "confidence": confidence, "why": "" if ok else f"got {answer!r}"}


# --------------------------------------------------------------------------------------------- the sealed holdout

LEDGER = Path("data/benchmarks/championship/ledger.json")


def _ledger(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"holdouts": []}


def config_hash(config: dict) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:16]


def seal_holdout(frozen: dict, *, ledger: Path = LEDGER, note: str = "") -> int:
    """Draw a fresh holdout seed from the operating system, after the candidates are frozen, and record it."""
    data = _ledger(ledger)
    used = {entry["seed"] for entry in data["holdouts"]}
    while True:
        seed = int.from_bytes(os.urandom(8), "big") >> 1
        if seed not in used and seed not in SPLIT_BASE.values():
            break
    data["holdouts"].append({"seed": seed, "sealed": time.strftime("%Y-%m-%dT%H:%M:%S"), "frozen": frozen,
                             "frozen_hash": config_hash(frozen), "note": note, "status": "sealed"})
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return seed


def holdout_state(seed: int, *, ledger: Path = LEDGER) -> str:
    for entry in _ledger(ledger)["holdouts"]:
        if entry["seed"] == seed:
            return entry["status"]
    return "unknown"


def retire_holdout(seed: int, result_summary: dict, *, ledger: Path = LEDGER) -> None:
    data = _ledger(ledger)
    for entry in data["holdouts"]:
        if entry["seed"] == seed:
            entry["status"] = "retired"
            entry["retired"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            entry["result"] = result_summary
    ledger.write_text(json.dumps(data, indent=2), encoding="utf-8")


def check_holdout_usable(seed: int, *, ledger: Path = LEDGER) -> None:
    state = holdout_state(seed, ledger=ledger)
    if state == "retired":
        raise PermissionError(f"holdout seed {seed} is retired: seal a fresh one for a new comparison")
    if state != "sealed":
        raise PermissionError(f"holdout seed {seed} was never sealed in the ledger")
