"""Which changes of a correction the reported fault needs, and which it does not.

"A test fails in this module. Find the bug, and do not change behaviour that is already right": the brain found the bug and repaired it, and in the
same line it also took the punctuation off a word before looking it up, which nobody had reported and which other tests relied on (field exam,
28 December 2026). The failing example passed with both changes, so the reply looked checked.

Here the correction is taken apart into its single changes, and each is undone by itself: when the examples of the request still pass, the repair did
not need it. That is found by running the code, not by judging it. What to do about it is the brain's decision: the request may ask for more than the
example shows, and a second fault may be real.
"""
from __future__ import annotations

import ast
import difflib
import io
import re
import tokenize
from dataclasses import dataclass
from typing import Any, Callable

#: More single changes than this are a rewrite, not a repair.
MOST = 8
_REPAIR = re.compile(r"(?i)\b(?:bug\w*|fix\w*|fail\w*|broken|wrong|incorrect|repair\w*|correct(?:ed|ion)?|debug\w*|error|should\s+(?:give|return|be)|instead\s+of|expected)\b")
_LEFT_OUT = frozenset({tokenize.COMMENT, tokenize.NL, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER, tokenize.ENCODING})


@dataclass(frozen=True)
class Change:
    """One place where the correction differs from the code that was given."""

    was: str
    now: str
    #: The whole line of the given code and of the correction.
    line_was: str
    line_now: str
    function: str = ""

    def described(self) -> str:
        where = f"in {self.function}: " if self.function else ""
        if not self.was.strip():
            return f"{where}`{_short(self.now)}` was added in the line `{_short(self.line_now, 160)}`"
        if not self.now.strip():
            return f"{where}`{_short(self.was)}` was left out of the line `{_short(self.line_was, 160)}`"
        return f"{where}`{_short(self.was)}` became `{_short(self.now)}` in the line `{_short(self.line_now, 160)}`"


@dataclass(frozen=True)
class _Token:
    text: str
    start: int
    end: int


def _short(text: str, most: int = 90) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= most else text[:most - 3] + "..."


def asks_for_a_repair(request: str) -> bool:
    return bool(_REPAIR.search(str(request or "")))


def _tokens(source: str) -> list[_Token]:
    starts = [0]
    for line in source.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))
    found = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type not in _LEFT_OUT:
            found.append(_Token("\n" if token.type == tokenize.NEWLINE else token.string, starts[token.start[0] - 1] + token.start[1],
                                min(len(source), starts[min(token.end[0], len(starts)) - 1] + token.end[1])))
    return found


def _line_around(source: str, start: int, end: int) -> tuple[int, int]:
    """Where the lines that hold this stretch begin and end (with their line break)."""
    last = source.find("\n", max(start, end - 1))
    return source.rfind("\n", 0, start) + 1, len(source) if last < 0 else last + 1


def _undone(given: str, corrected: str, old: list[_Token], new: list[_Token], edit: tuple[int, int, int, int]) -> str:
    """The correction with one change taken back."""
    i1, i2, j1, j2 = edit
    was = (old[i1].start, old[i2 - 1].end) if i1 < i2 else None
    now = (new[j1].start, new[j2 - 1].end) if j1 < j2 else None

    def whole_lines(source: str, tokens: list[_Token], first: int, after: int) -> bool:
        """Whether the stretch is one or more complete lines."""
        span = (tokens[first].start, tokens[after - 1].end)
        return tokens[after - 1].text == "\n" and not source[_line_around(source, *span)[0]:span[0]].strip()

    if was and now:
        return corrected[:now[0]] + given[was[0]:was[1]] + corrected[now[1]:]
    if now:                                                                          # something was added
        if whole_lines(corrected, new, j1, j2):
            begin, end = _line_around(corrected, *now)
            return corrected[:begin] + corrected[end:]
        return corrected[:now[0]] + corrected[now[1]:]
    place = new[j1].start if j1 < len(new) else len(corrected)                      # something was left out
    if whole_lines(given, old, i1, i2):
        begin, end = _line_around(given, *was)
        line = corrected.rfind("\n", 0, place) + 1
        return corrected[:line] + given[begin:end] + corrected[line:]
    return corrected[:place] + given[was[0]:was[1]] + " " + corrected[place:]


class _Plain(ast.NodeTransformer):
    """A program without its docstrings and type hints: what they say changes nothing."""

    def _body(self, node: Any) -> Any:
        self.generic_visit(node)
        if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant) and isinstance(node.body[0].value.value, str):
            node.body = node.body[1:] or [ast.Pass()]
        if hasattr(node, "returns"):
            node.returns = None
        return node

    visit_Module = visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef = _body

    def visit_arg(self, node: ast.arg) -> ast.arg:
        node.annotation = None
        return node


def _meaning(source: str) -> str:
    return ast.dump(_Plain().visit(ast.parse(source)))


def _function_at(source: str, line: int) -> str:
    found = ""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.lineno <= line <= (node.end_lineno or node.lineno):
            found = node.name                                                        # the innermost comes last
    return found


def not_needed(given: str, corrected: str, passes: Callable[[str], bool]) -> list[Change]:
    """The changes without which the examples still pass. ``passes`` runs a program on them. Empty when each is needed, when the whole was written
    anew, or when it cannot be told."""
    try:
        old, new = _tokens(given), _tokens(corrected)
        meaning = _meaning(corrected)
    except (tokenize.TokenError, SyntaxError, ValueError, RecursionError, IndexError):
        return []
    codes = difflib.SequenceMatcher(None, [token.text for token in old], [token.text for token in new], autojunk=False).get_opcodes()
    edits = [(i1, i2, j1, j2) for tag, i1, i2, j1, j2 in codes if tag != "equal"]
    if not 2 <= len(edits) <= MOST:
        return []
    found = []
    for edit in edits:
        without = _undone(given, corrected, old, new, edit)
        try:
            if _meaning(without) == meaning:
                continue                                                             # a comment, a docstring, a type hint
        except (SyntaxError, ValueError, RecursionError):
            continue                                                                 # it hangs together with another change
        if not passes(without):
            continue
        i1, i2, j1, j2 = edit
        was = given[old[i1].start:old[i2 - 1].end] if i1 < i2 else ""
        now = corrected[new[j1].start:new[j2 - 1].end] if j1 < j2 else ""
        here = new[min(j1, len(new) - 1)].start
        there = old[min(i1, len(old) - 1)].start
        begin, end = _line_around(corrected, here, here + 1)
        before, after = _line_around(given, there, there + 1)
        found.append(Change(was, now, given[before:after].strip(), corrected[begin:end].strip(), _function_at(corrected, corrected.count("\n", 0, here) + 1)))
    return found if len(found) < len(edits) else []                                  # nothing was needed: then the examples do not show the fault


def take_back(changes: list[Change]) -> str:
    """What the brain is told about them."""
    return ("Your correction passes the example. It passes just as well without " + ("this change: " if len(changes) == 1 else "these changes: ")
            + "; ".join(change.described() for change in changes[:4])
            + ". What was already right has to stay exactly as it was, also where you would write it otherwise. Take "
            + ("it" if len(changes) == 1 else "each of them") + " back, unless the request itself asks for it or you can name an input for which the given code is wrong there. "
            "Then write the whole reply once more, in the same form. Do not mention this check.")
