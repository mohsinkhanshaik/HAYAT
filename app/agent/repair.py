"""Going on when a program or test HAYAT is working on fails (23 December 2026).

HAYAT added a feature to two files, the project's test failed, and the plan to mend it began by reading the two files
again. A read that had run before was taken out of a plan, though the files had changed since; that left the plan empty,
and the task ended with the test failing (field exam: both coding tasks lost, in 116 and 122 seconds). Now a call counts
as known only while it would still give the same, and the plan that mends a failure gets the error and the changed files'
text as they are now, so it can correct them straight away. Rounds go on while the error changes. A failed test stands
until that test passes: a small program run to look into it, which ended well, had been taken for the test.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: Steps that change a file: what was read of it, every listing and every program's run is out of date after one.
CHANGES = frozenset({"write_file", "append_file", "edit_file", "save_edited_file", "move_file", "copy_file", "delete_file",
                     "edit_document_text", "edit_spreadsheet_cells"})
LOOKS = frozenset({"list_folder", "search_files", "file_exists", "get_file_info"})
RUNS = frozenset({"python_execute_file", "python_execute_code"})
#: Rounds of mending beyond the plan's usual ones, and how many corrections may leave the same error before it is told.
MORE_ROUNDS, IN_VAIN = 3, 2
#: Characters of the changed files that go into the plan which mends them, together.
ROOM = 16_000
#: "Make test_plan.py pass", "until it works": a change is asked for without a word such as "fix".
_SHOULD_PASS = re.compile(r"(?i)\b(?:make|get|until|till|so(?:\s+that)?|needs?\s+to|must|should)\b[^.?!]{0,80}?\b(?:pass(?:es|ing)?|works?|working|succeeds?|green)\b")


def step_key(tool: Any, arguments: Any) -> tuple[str, str]:
    return str(tool), json.dumps(arguments or {}, sort_keys=True, default=str)


def _output(event: dict[str, Any]) -> dict[str, Any]:
    output = (event.get("result") or {}).get("output")
    return output if isinstance(output, dict) else {}


def _passed(event: dict[str, Any]) -> bool:
    return bool((event.get("result") or {}).get("success")) and bool((event.get("verification") or {}).get("passed"))


def _places(event: dict[str, Any]) -> list[str]:
    """The files a step names, as it was told them and as the tool found them."""
    named = [source.get(key) for source in (_output(event), event.get("arguments") or {}) for key in ("path", "source", "destination")]
    return [str(path).replace("\\", "/").strip("/").casefold() for path in named if isinstance(path, str) and path]


def _same(one: Sequence[str], other: Sequence[str]) -> bool:
    return any(a == b or a.endswith("/" + b) or b.endswith("/" + a) for a in one for b in other)


def _still_so(event: dict[str, Any]) -> bool:
    """Whether a file read for editing still holds what was read (a program may have changed it too)."""
    output = _output(event)
    if event.get("tool") != "read_editable_file" or not output.get("sha256"):
        return True
    try:
        return hashlib.sha256(Path(str(output.get("path"))).read_bytes()).hexdigest() == output["sha256"]
    except OSError:
        return True


def known(history: Sequence[dict[str, Any]]) -> set[tuple[str, str]]:
    """The calls that ran, passed, and would give the same again."""
    kept: dict[tuple[str, str], tuple[str, list[str]]] = {}
    for event in history:
        if not _passed(event):
            continue
        tool, places = str(event.get("tool")), _places(event)
        if tool in CHANGES:
            kept = {key: (what, where) for key, (what, where) in kept.items() if what not in LOOKS | RUNS and not _same(where, places)}
        if _still_so(event):
            kept[step_key(tool, event.get("arguments"))] = (tool, places)
    return set(kept)


def worth_running(steps: Sequence[Any], history: Sequence[dict[str, Any]]) -> list[Any]:
    """The planned steps without a run that can only fail again: the same program, with nothing changed since or before it in
    the plan. One round of mending went on "run the test to see which assertion fails", right after it had failed."""
    failing: set[tuple[str, str]] = set()
    for event in history:
        if event.get("tool") in CHANGES and _passed(event):
            failing.clear()
        elif event.get("tool") in RUNS and (event.get("result") or {}).get("success") and not _passed(event):
            failing.add(step_key(event.get("tool"), event.get("arguments")))
    kept = []
    for step in steps:
        if step.tool in RUNS and step_key(step.tool, step.arguments) in failing:
            continue
        if step.tool in CHANGES | RUNS:       # a program may change files too
            failing.clear()
        kept.append(step)
    return kept


@dataclass(frozen=True)
class Failure:
    program: str
    error: str
    #: What the error says, without the lines that only move with the code.
    said: str


def failure(event: dict[str, Any]) -> Failure | None:
    """A run that ended with an error."""
    output = _output(event)
    if event.get("tool") not in RUNS or not output or (event.get("verification") or {}).get("passed"):
        return None
    told = str(output.get("stderr") or "").strip() or str(output.get("stdout") or "").strip()
    lines = [line.strip() for line in told.splitlines() if line.strip() and not re.match(r'\s*(?:File "|[\^~\s]+$)', line)]
    program = Path(str((event.get("arguments") or {}).get("path") or output.get("script") or "the program")).name
    return Failure(program, told[-1500:], " ".join(lines[-2:]))


def _program(event: dict[str, Any]) -> str:
    """Which program ran: its file, or "" for one written for the moment."""
    return "" if event.get("tool") == "python_execute_code" else (_places(event) or ["?"])[-1]


def standing(history: Sequence[dict[str, Any]], goal: str = "") -> dict[str, Any] | None:
    """The run that still stands as failed: a file's until that file has passed, one for the moment until anything has.
    Once the program the request names has passed, another one it does not name counts no more."""
    failed: dict[str, dict[str, Any]] = {}
    named = str(goal or "").casefold()
    for event in history:
        if event.get("tool") not in RUNS or not _output(event):
            continue
        program = _program(event)
        failed.pop(program, None)
        if not _passed(event):
            failed[program] = event
        else:
            failed.pop("", None)
            if program and program.rsplit("/", 1)[-1] in named:
                failed = {other: event for other, event in failed.items() if other.rsplit("/", 1)[-1] in named}
    files = [event for program, event in failed.items() if program]
    return files[-1] if files else failed.get("")


def last_failure(history: Sequence[dict[str, Any]], goal: str = "") -> Failure | None:
    """How the run that still stands as failed went wrong; None when none does."""
    event = standing(history, goal)
    return failure(event) if event is not None else None


def in_vain(history: Sequence[dict[str, Any]], goal: str = "") -> int:
    """How many corrections in a row left the standing error as it was."""
    last = standing(history, goal)
    if last is None:
        return 0
    program, said, times, changed = _program(last), "", 0, False
    for event in history:
        if event.get("tool") in CHANGES and _passed(event):
            changed = True
        elif event.get("tool") in RUNS and _program(event) == program and _output(event):
            found = failure(event)
            now = found.said if found is not None else ""
            times = times + 1 if now and now == said and changed else times if now and now == said else 0
            said, changed = now, False
    return times


def may_mend(goal: str, history: Sequence[dict[str, Any]]) -> bool:
    """Whether a failed run is HAYAT's to mend: a change was asked for, or the failing work is its own from this task.

    "Run test_plan.py and tell me the result" asks for the result. The next plan was still told to change the code until
    the test passed, in files nobody had asked it to touch."""
    from app.intent.local_files import asks_to_alter, local_work_request, request_words

    if (local_work_request(goal) or {}).get("read_only"):
        return False
    return ((standing(history, goal) or {}).get("tool") == "python_execute_code" or any(event.get("tool") in CHANGES and _passed(event) for event in history)
            or asks_to_alter(goal) or bool(_SHOULD_PASS.search(request_words(goal))))


def _now(history: Sequence[dict[str, Any]], room: int = ROOM) -> dict[str, dict[str, Any]]:
    """The text files this task has changed, by where they lie, as they stand on the disk, with the fingerprint an edit has to name."""
    found: dict[str, dict[str, Any]] = {}
    for event in history:
        path = _output(event).get("path")
        if event.get("tool") not in CHANGES or not _passed(event) or not path or str(path).casefold() in found:
            continue
        try:
            data = Path(str(path)).read_bytes()
            text = data.decode("utf-8-sig")
        except (OSError, UnicodeDecodeError):
            continue
        told = str((event.get("arguments") or {}).get("path") or path)
        room -= len(text)
        found[str(path).casefold()] = {"path": told, "sha256": hashlib.sha256(data).hexdigest(),
                                       **({"text": text} if room >= 0 else {"text": None, "note": "too long to show here: read the part you need"})}
    return found


def files_now(history: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    return list(_now(history).values())


def places_now(history: Sequence[dict[str, Any]]) -> frozenset[str]:
    """Where the files lie whose text goes into the plan that mends them."""
    return frozenset(place for place, item in _now(history).items() if item["text"] is not None)


def to_mend(history: Sequence[dict[str, Any]], goal: str = "") -> dict[str, Any]:
    """What the next plan needs when a run stands as failed; {} when none does."""
    failed = last_failure(history, goal)
    if failed is None:
        return {}
    files = files_now(history)
    # A test the owner has given is what the code is held to; one HAYAT wrote for the task may be wrong itself.
    own = any(event.get("tool") in {"write_file", "append_file"} and _passed(event) and _same(_places(event), _places(standing(history, goal) or {})) for event in history)
    return {
        "last_run_failed": {"program": failed.program, "error": failed.error},
        **({"files_as_they_are_now": files} if files else {}),
        "still_to_do": (f"{failed.program} fails. Find the cause in its error, correct the code so that it is right in every case the goal "
                        f"describes, and run {failed.program} again." + (
                            " files_as_they_are_now holds the text and the sha256 of each file you changed: correct it straight away "
                            "(save_edited_file with the whole corrected file, or edit_file with the exact old text). Reading it again first "
                            "is not needed." if files else "") + (
                            "" if own or failed.program == "the program" else f" {failed.program} was there before you: what it expects is right, and it stays as it is.") + (
                            " Your last correction did not change this error: the cause is another one than you thought." if in_vain(history, goal) else "")),
    }
