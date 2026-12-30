"""What a task that changed code did, told from the record (23 December 2026).

HAYAT added a feature to two files and their test failed. Its replies were a listing with the whole text of all four files,
a made-up tool call ("I'll start by exploring the repository structure ..."), and once "I ran test_plan.py again and it
passed", which had not happened (field exam). The brain had been shown every file whole with the request under it, so it
set about the work again. Now it is shown the lines that went and the lines that came, and how the last run ended; what it
says about that run is held against the run.
"""
from __future__ import annotations

import difflib
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.agent.repair import RUNS, failure, standing

_CODE = re.compile(r"(?i)\.(?:pyw?|jsx?|tsx?|mjs|java|kt|go|rs|rb|cs|c|cc|cpp|h|hpp|php|sh|ps1|bat|sql|html?|css|vue|swift|lua|r)$")
#: Lines of changes shown for one file, and for all of them.
_LINES_A_FILE, _LINES = 70, 160

RULES = (
    "The owner asked for the work below and it has been done: you are telling them how it went, from the record between <record> and "
    "</record>. Say what was changed and what it does now, and how the last run ended, in two to five plain sentences, as you would say "
    "them to a colleague; no headings, no bold labels, no whole files (a line or two of code is fine when it shows the change). Under "
    "What changed, a line with - went and a line with + came. When a run failed first, say in that order what failed first, what was "
    "changed, and the result after the change. Only the record counts: a run passed when the record says it passed, and when the last run "
    "failed, say that it still fails and with what. If the request asks to be told something, answer that too. The work is over: do not "
    "begin it again, announce no next step, and write no tool call.")


@dataclass(frozen=True)
class Change:
    name: str
    #: None when what the file held before was not read.
    before: str | None
    after: str


def _record(event: dict[str, Any]) -> tuple[str, dict[str, Any], dict[str, Any], bool]:
    result = event.get("result") or {}
    output = result.get("output")
    return (str(event.get("tool")), event.get("arguments") or {}, output if isinstance(output, dict) else {},
            bool(result.get("success")) and bool((event.get("verification") or {}).get("passed")))


def changes(history: Sequence[dict[str, Any]]) -> list[Change]:
    """Each file the task changed, with its text before the first change and after the last one."""
    texts: dict[str, str] = {}
    found: dict[str, Change] = {}
    for event in history:
        tool, arguments, output, passed = _record(event)
        for one in event.get("changed") or []:                          # by a program, in a file that was read before (app/agent/core.py)
            place = one["path"].replace("\\", "/").casefold()
            earlier = found.get(place)
            found[place] = Change(Path(one["path"]).name, "\n".join(filter(None, [earlier.before if earlier else "", one["before"]])), "\n".join(filter(None, [earlier.after if earlier else "", one["after"]])))
        told = str(output.get("path") or arguments.get("path") or "")
        place = told.replace("\\", "/").casefold()
        if not passed or not place:
            continue
        if tool in {"read_editable_file", "read_file"} and isinstance(output.get("content"), str) and output.get("first_line") is None:
            texts[place] = output["content"]
            continue
        was = texts.get(place)
        if tool in {"write_file", "save_edited_file"}:
            after = str(arguments.get("content") or "")
        elif tool == "append_file":
            after = (was or "") + str(arguments.get("content") or "")
        elif tool == "edit_file":
            old, new = str(arguments.get("old_text") or ""), str(arguments.get("new_text") or "")
            if was is None or old not in was.replace("\r\n", "\n"):
                was, after = (old, new) if place not in found else (found[place].before, f"{found[place].after}\n{new}")
            else:
                after = was.replace("\r\n", "\n").replace(old, new)
        else:
            continue
        found[place] = Change(Path(told).name, found[place].before if place in found else was, after)
        texts[place] = after
    return list(found.values())


def only_work_failed(history: Sequence[dict[str, Any]]) -> bool:
    """Whether every step that failed is a run or an edit: what a report on the work tells, with nothing else in the way."""
    return all(_record(event)[3] or event.get("tool") in RUNS and _record(event)[2] or event.get("tool") in {"edit_file", "save_edited_file"} for event in history)


def of_code(history: Sequence[dict[str, Any]]) -> bool:
    """Whether the task changed a program's text."""
    return any(_CODE.search(change.name) for change in changes(history))


def shown(change: Change, most: int = _LINES_A_FILE) -> str:
    """The lines that went and came; the text itself when the file is new to the record."""
    if change.before is None:
        lines = change.after.splitlines()
        text = [f"+ {line}" for line in lines]
    else:
        text = [f"{line[0]} {line[1:]}" for line in difflib.unified_diff(change.before.splitlines(), change.after.splitlines(), lineterm="", n=2)
                if not line.startswith(("---", "+++", "@@"))]
    if not text:
        return f"{change.name}: saved with the same text"
    more = len(text) - most
    return "\n".join([f"{change.name}{' (written)' if change.before is None else ''}:", *text[:most], *([f"({more} more lines)"] if more > 0 else [])])


@dataclass(frozen=True)
class Run:
    program: str
    passed: bool
    said: str

    @property
    def told(self) -> str:
        if self.passed:
            return f"{self.program} ran without an error" + (f" and printed “{self.said}”." if self.said else ".")
        return f"{self.program} still fails" + (f": {self.said}" if self.said else "") + ("" if self.said.endswith((".", "!", "?")) else ".")


def last_run(history: Sequence[dict[str, Any]], request: str = "") -> Run | None:
    """How the last program or test that was run ended, in a few words of its own; one that still stands as failed comes first."""
    event = standing(history, request) or next((event for event in reversed(history) if event.get("tool") in RUNS and _record(event)[2]), None)
    if event is None:
        return None
    _tool, arguments, output, passed = _record(event)
    program = Path(str(output.get("script") or arguments.get("path") or "")).name or "the program"
    failed = failure(event)
    if failed is None:
        printed = " ".join(str(output.get("stdout") or output.get("out") or "").split())
        return Run(program, passed, printed if len(printed) <= 160 else printed[:159].rstrip() + "…")
    lines = [line.strip() for line in failed.error.splitlines() if line.strip() and not re.fullmatch(r"[\^~\s]+", line.strip())]
    at = next((re.search(r"line (\d+)", line) for line in lines if line.startswith('File "') and program in line), None)
    error = lines[-1] if lines else ""
    source = next((lines[index + 1] for index, line in enumerate(lines[:-1]) if line.startswith('File "') and program in line and not lines[index + 1].startswith('File "')), "")
    said = error + (f" (line {at[1]}" + (f": {source}" if source and source != error else "") + ")" if at else "")
    return Run(program, False, said if len(said) <= 300 else said[:299].rstrip() + "…")


def record(history: Sequence[dict[str, Any]], steps: str = "", request: str = "") -> str:
    """What the reply is written from: the steps, the changed lines, the last run's result."""
    room, parts = _LINES, []
    for change in changes(history):
        if room > 0:
            text = shown(change, min(_LINES_A_FILE, room))
            room -= text.count("\n")
            parts.append(text)
    run = last_run(history, request)
    result = "" if run is None else f"The last run: {run.program} {'PASSED' if run.passed else 'FAILED'}" + (f": {run.said}" if run.said else ".")
    return "\n\n".join(part for part in (steps, "What changed:\n\n" + "\n\n".join(parts) if parts else "", result) if part)


# ------------------------------------------------------------------------------------------------ what it says about the run
_NOT = r"(?:not|never|no\s+longer|n['’]t|without|un(?:able|til)|only\s+(?:when|if)|should|would|could|will|might|once|to\s+make|so\s+that|if|before|used\s+to|supposed\s+to)"
_PASSED = re.compile(r"(?i)\b(?:tests?|test_\w+(?:\.py)?|it|they|run|script|program|everything|all|assertions?|checks?|cases?|suite|\w+\.py)\b[^.!?\n]{0,80}?\b"
                     r"(?:pass(?:es|ed)?|succeed(?:s|ed)|succeeded|went\s+through|(?:runs?|ran|works?|worked|finished|completed)\s+(?:fine|now|correctly|cleanly|successfully|without\s+(?:any\s+)?(?:errors?|problems?)))\b")
_FAILS = re.compile(r"(?i)\bstill\s+(?:fails?|failing|does(?:n['’]t|\s+not)\s+pass|breaks?)\b|\b(?:tests?|\w+\.py|it)\s+(?:fails|does(?:n['’]t|\s+not)\s+pass)\b")
_MENTIONS_FAILURE = re.compile(r"(?i)\bfail\w*|\berrors?\b|\bexit(?:ed|s)?\s+(?:code|with)\b|\b(?:does|did)(?:n['’]t|\s+not)\s+(?:pass|run|work)\b|\bnot\s+pass\w*|\bwrong\b|\bcrash\w*")


#: A reply that says nothing was changed ("No changes were needed", "it already passed").
DENIES_A_CHANGE = re.compile(
    r"(?i)\bno\s+(?:code\s+)?(?:changes?|edits?|fix(?:es)?)\s+(?:was\s+|were\s+)?(?:needed|necessary|required|made)\b|"
    r"\b(?:was|were|is)\s+already\s+(?:passing|correct|working|fine)\b|\balready\s+passe[sd]\b|"
    r"(?P<left>\b(?:didn['’]t|did\s+not|don['’]t|do\s+not)\s+(?:need\s+to\s+)?(?:change|edit|modify|touch)\b)|"
    r"\bleft\s+(?:it|the\s+(?:code|file))\s+(?:unchanged|as\s+it\s+was)\b")
_SAYS_A_CHANGE = re.compile(r"(?i)\b(?:i|we)\s+(?:(?:then|also|first|just|only|have|had|next)\s+){0,2}(?:chang|add|updat|rewr[io]te?|fix|replac|edit|modif|adjust|extend|correct|sav|wrote|renam|remov|mov|inserted|put)\w*\b|"
                            r"\b(?:now|new)\s+(?:takes?|accepts?|returns?|has|uses?|version|handles?)\b|→")
#: "Yes", "go on", "keep at it", "try again" to "Shall I keep working on it?".
GO_ON = re.compile(r"(?i)^\W*(?:(?:yes|yep|yeah|sure|ok(?:ay)?|please|go\s+ahead|do)[\s,.!]*(?:and\s+|then\s+)?)*(?:(?:please\s+)?(?:go\s+on|keep\s+(?:going|working|at\s+it|trying)|continue|carry\s+on|try\s+(?:again|once\s+more)|"
                   r"(?:do|fix)\s+(?:it|that)|work\s+on(?:\s+it)?)(?:\s+(?:on\s+it|with\s+it|please|then|until\s+it\s+(?:works|passes)))*)?\W*$")
SHALL_I = " Shall I keep working on it?"


def denies_the_change(text: str, history: Sequence[dict[str, Any]]) -> bool:
    """Whether the reply says nothing was changed though the record holds a change. "I did not change test_plan.py", beside
    what was changed elsewhere, denies nothing."""
    names = {change.name.casefold() for change in changes(history)}
    if not names or not DENIES_A_CHANGE.search(text) or _SAYS_A_CHANGE.search(text):
        return False
    about = [(sentence.casefold(), found) for sentence in _sentences(text) for found in DENIES_A_CHANGE.finditer(sentence)]
    return not all(found["left"] and any(name not in names for name in re.findall(r"[\w-]+\.\w{1,5}\b", sentence)) for sentence, found in about)


def _sentences(text: str) -> list[str]:
    return re.split(r"(?<=[.!?])(?=\s+(?:[A-Z`\"“*]|[\w-]+\.\w{1,5}\b))|\n", text)


def held_to_the_run(text: str, run: Run | None) -> str:
    """The reply with nothing said about the last run that the record contradicts, and a failure named when it was left out."""
    if run is None:
        return text
    kept = []
    for sentence in _sentences(text):
        if not run.passed:
            wrong = any(not re.search(rf"(?i)\b{_NOT}\b|n['’]t\b", sentence[max(0, found.start() - 60):found.end()]) for found in _PASSED.finditer(sentence))
        else:
            wrong = bool(_FAILS.search(sentence)) and not re.search(r"(?i)\b(?:first|before|initially|earlier|originally|at\s+first|until|had)\b", sentence)
        if not wrong:
            kept.append(sentence)
    told = " ".join("\n".join(kept).split(" ")).strip()
    told = re.sub(r"\n{3,}", "\n\n", told)
    if len(kept) == len(_sentences(text)) and (run.passed or _MENTIONS_FAILURE.search(told)):
        return text
    return f"{told}\n\n{run.told}".strip() if not run.passed or not told else f"{told} {run.told}"


def by_record(history: Sequence[dict[str, Any]], request: str = "") -> str:
    """The report without the brain: which files changed by how many lines, and how the last run ended."""
    lines = []
    for change in changes(history):
        if change.before is None:
            lines.append(f"I wrote {change.name} ({len(change.after.splitlines())} lines).")
            continue
        text = shown(change, 10_000).splitlines()[1:]
        came, went = sum(line.startswith("+ ") for line in text), sum(line.startswith("- ") for line in text)
        lines.append(f"I changed {change.name}: {came} new {'line' if came == 1 else 'lines'}" + (f" in place of {went}" if went else "") + ".")
    run = last_run(history, request)
    if run is not None:
        lines.append(run.told)
    return "\n".join(lines)


def told(request: str, history: Sequence[dict[str, Any]], write: Callable[[str, str], str], steps: str = "") -> str:
    """How the work went: the brain's sentences from the record, or the record's own words when those will not do."""
    from app.tool_markup import made_up_call

    text = write(RULES, f"<record>\n{record(history, steps, request)}\n</record>\n\nWhat was asked: {request}\n\nTell the owner how it went.").strip()
    if not text or made_up_call(text) is not None or re.search(r"(?i)<\s*/?\s*(?:use_)?mcp_\w+|<\s*(?:tool_name|server_name|arguments)\s*>", text):
        return by_record(history, request)
    return held_to_the_run(text, last_run(history, request))
