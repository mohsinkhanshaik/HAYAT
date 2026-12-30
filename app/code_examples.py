"""Code for a request that came with examples is run on them before he sees it.

"Write chain_length(n) ... chain_length(9117064) == 7" was answered with code nobody had run: whether it gave 7 was left
to him to find out. The examples are the cheapest test there is, and they are his own. They are read out of the request
exactly (a call with plain values, and the value it should give), the code runs on them in the calculation sandbox
(app/compute_sandbox.py: no files, no network, a time limit), and a version that fails goes back to the brain with what it
really gave. Code that needs more than calculation (files, the web, a package) is not run here, and nothing is said about
it. When no version passes, he is told which example fails and what it gives; the code is never called finished.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Any, Callable

_CALL = re.compile(r"(?<![\w.])([A-Za-z_]\w*)\(")
#: Between the call and its value: "==", "->", "returns", "should give", "is".
_RELATION = re.compile(
    r"`?\s*(?:,|\()?\s*(?:={1,3}|-+>|=+>|→|⇒|↦|"
    r"(?:(?:should|must|would|will)\s+)?(?:returns?|gives?|yields?|outputs?|equals?|produces?|evaluates?\s+to|be|is)\b)"
    r"\s*:?\s*`?\s*(?!not\b)", re.I)
_RAISES = re.compile(r"`?\s*(?:,|\()?\s*(?:(?:should|must|would|will)\s+)?raises?\s+(?:an?\s+)?`?([A-Z]\w*(?:Error|Exception|Interrupt|"
                     r"Iteration|Exit))\b", re.I)
#: "f(3) returns 5 instead of 6", "gives 5 but it should be 6": the second value is the one he wants.
_REALLY_WANTED = re.compile(
    r"`?\s*,?\s*(?:(?:instead\s+of|rather\s+than|when\s+i\s+(?:want|need|expect(?:ed)?)|(?:but|and|when|where|while)?\s*"
    r"(?:it|that|this|which)?\s*(?:should(?:'ve|\s+have)?|must|ought\s+to|is\s+(?:supposed|meant)\s+to)\s*"
    r"(?:be(?:en)?|give|return|print|come\s+out\s+as)?|(?:but\s+)?i\s+(?:want(?:ed)?|expect(?:ed)?|need(?:ed)?))\s+)`?\s*", re.I)
#: "Why does f(3) return 5?", "f(3) gives 5, not 6", "f(3) currently returns 5": what it does now, not what it should.
_REPORTED = re.compile(r"(?i)\b(?:why|does|do|did|when|if|currently|now|still|keeps?|wrongly)\b[^.!?\n]{0,40}$")
_NOT_WANTED = re.compile(r"(?i)`?\s*,?\s*(?:which\s+is\s+wrong|and\s+not|not|but\s+not|\(wrong\))\b")
#: How a failing test is reported: the call, and below it "expected: ..." and "got: ...", in either order. Until 2026-12-28 no such report was read as an
#: example, so a correction of exactly the code it is about was never run on it.
_EXPECTED = re.compile(r"`?\s*(?:[,(#]\s*)*(?:expected|expects?|wanted?|should\s+be)(?:\s+(?:result|output|value|return\s+value))?\s*[:=]\s*`?\s*", re.I)
_GOT = re.compile(r"`?\s*(?:[,(#]\s*)*(?:got|actual(?:ly)?|returned|received|result|output)(?:\s+(?:result|output|value))?\s*[:=]\s*`?\s*", re.I)
_ERROR = re.compile(r"([A-Z]\w*(?:Error|Exception))\b")
_DOCTEST = re.compile(r"(?m)^\s*>>>\s*(.+?)\s*\n\s*(?!>>>)(\S.*?)\s*$")
_PLAIN = re.compile(r"-?\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?(?![\w.]*\w)|True\b|False\b|None\b")
_PYTHON_BLOCK = re.compile(r"```[ \t]*(?:python3?|py)?[ \t]*\r?\n(.*?)\r?\n?[ \t]*```", re.S | re.I)
_PAIR = {"(": ")", "[": "]", "{": "}"}
#: He said what the reply may hold: nothing is added to it.
_FORM_IS_SET = re.compile(
    r"(?i)\b(?:only|just|nothing\s+(?:else|but)|no\s+(?:explanations?|comments?|other\s+text|prose))\b|"
    r"\b(?:reply|respond|answer|end|finish)\s+with\b|\b(?:one|single)\s+(?:```|code\s+block|python\s+code\s+block)")


@dataclass(frozen=True)
class Example:
    """One call from the request and what it should give; ``raises`` names an error instead."""
    call: str
    expected: Any = None
    raises: str = ""

    def wanted(self) -> str:
        return f"raises {self.raises}" if self.raises else repr(self.expected)


@dataclass
class Checked:
    """What running the code on the examples showed."""
    total: int
    failures: list[tuple[Example, str]] = field(default_factory=list)
    #: The code could not be run here (it needs files, the web or a package), so nothing is known.
    unchecked: str = ""

    @property
    def passed(self) -> bool:
        return not self.unchecked and not self.failures

    def described(self, most: int = 3) -> str:
        """"f(3) gives 8, not 9; f(0) raises ZeroDivisionError instead of giving 1"."""
        parts = []
        for example, got in self.failures[:most]:
            if got.startswith(("gives", "raises")):
                parts.append(f"{example.call} {got} instead of " + (
                    f"raising {example.raises}" if example.raises else repr(example.expected)))
            else:
                parts.append(f"{example.call} should " + (f"raise {example.raises}" if example.raises else
                                                          f"give {example.expected!r}") + f", and the code {got}")
        return "; ".join(parts)


def _closing(text: str, start: int) -> int:
    """The index just past the bracket that closes the one at ``start``, or -1; text in quotes is passed over."""
    stack, quote, index = [], "", start
    while index < len(text):
        char = text[index]
        if quote:
            if char == "\\":
                index += 1
            elif char == quote:
                quote = ""
        elif char in "'\"":
            quote = char
        elif char in _PAIR:
            stack.append(_PAIR[char])
        elif char in ")]}":
            if not stack or stack.pop() != char:
                return -1
            if not stack:
                return index + 1
        elif char == "\n" and len(stack) == 1 and stack[0] == ")" and text[index:index + 2] == "\n\n":
            return -1
        index += 1
    return -1


def _value_at(text: str, start: int) -> tuple[bool, Any, int]:
    """The plain value written at ``start``: (found, value, the index after it)."""
    if start >= len(text):
        return False, None, start
    char = text[start]
    if char in "[{(":
        end = _closing(text, start)
        source = text[start:end] if end > 0 else ""
    elif char in "'\"":
        end = start + 1
        while end < len(text) and text[end] != char:
            end += 2 if text[end] == "\\" else 1
        source = text[start:end + 1]
    else:
        match = _PLAIN.match(text, start)
        source = match.group() if match else ""
    if not source:
        return False, None, start
    try:
        return True, ast.literal_eval(source), start + len(source)
    except (ValueError, SyntaxError, MemoryError, RecursionError, TypeError):
        return False, None, start


def _plain_call(source: str) -> str:
    """The call as written when every argument is a plain value ("f(3, [1, 2])"), else "" ("f(n)")."""
    try:
        node = ast.parse(source.strip(), mode="eval").body
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            return ""
        for value in [*node.args, *(keyword.value for keyword in node.keywords)]:
            ast.literal_eval(value)
        return ast.unparse(node)
    except (ValueError, SyntaxError, MemoryError, RecursionError, TypeError):
        return ""


def _expected_below(text: str, end: int) -> tuple[Any, str] | None:
    """(the value, "") or (None, the error) a test report names as expected after the call that ends here; None when there is no such report."""
    if (got := _GOT.match(text, end)) is not None:
        known, _value, after = _value_at(text, got.end())
        error = None if known else _ERROR.match(text, got.end())
        end = after if known else text.find("\n", error.end()) if error else end
    if end < 0 or (expected := _EXPECTED.match(text, end)) is None:
        return None
    known, value, _after = _value_at(text, expected.end())
    if known:
        return value, ""
    raised = _ERROR.match(text, expected.end())
    return (None, raised[1]) if raised else None


def examples_in(request: str) -> list[Example]:
    """The examples a request gives: "chain_length(9117064) == 7", "f('ab') -> 'ba'", ">>> f(2)" and the line below."""
    text = str(request or "")
    found: list[Example] = []
    for match in _CALL.finditer(text):
        end = _closing(text, match.end() - 1)
        call = _plain_call(text[match.start():end]) if end > 0 else ""
        if not call:
            continue
        raised = _RAISES.match(text, end)
        if raised:
            found.append(Example(call, raises=raised.group(1)))
            continue
        if (reported := _expected_below(text, end)) is not None:
            found.append(Example(call, *reported))
            continue
        relation = _RELATION.match(text, end)
        if relation is None:
            continue
        known, value, after = _value_at(text, relation.end())
        if not known:
            continue
        wanted = _REALLY_WANTED.match(text, after)
        if wanted:
            known, value, after = _value_at(text, wanted.end())
            if known:
                found.append(Example(call, value))
        elif not (_REPORTED.search(text[max(0, match.start() - 80):match.start()]) or _NOT_WANTED.match(text, after)
                  or re.search(r"(?i)\b(?:currently|now|still|wrongly)\b", relation.group())):
            found.append(Example(call, value))
    for source, shown in _DOCTEST.findall(text):
        call = _plain_call(source)
        known, value, _ = _value_at(shown, 0)
        if call and known:
            found.append(Example(call, value))
    unique: dict[str, Example] = {}
    clashes = set()
    for example in found:
        if example.call in unique and unique[example.call] != example:
            clashes.add(example.call)                  # two different values for one call: neither is a test
        unique.setdefault(example.call, example)
    return [example for call, example in unique.items() if call not in clashes][:20]


def code_in(reply: str, examples: list[Example]) -> str:
    """The reply's program: the last block that defines what the examples call, with the blocks it builds on; else "".

    The last one, because a reply that corrects his code may show his version first. A reply that defines none of it (an
    explanation, a snippet) is not a program to run.
    """
    blocks = [block.strip("\n") for block in _PYTHON_BLOCK.findall(str(reply or ""))]
    names = {example.call.split("(", 1)[0] for example in examples}
    defined = [_defined(block) for block in blocks]
    last = next((index for index in range(len(blocks) - 1, -1, -1) if names & defined[index]), None)
    if last is None:
        return ""
    used = {node.id for node in ast.walk(ast.parse(blocks[last])) if isinstance(node, ast.Name)} - defined[last]
    helpers = [block for index, block in enumerate(blocks[:last]) if used & defined[index] and not names & defined[index]]
    return "\n\n".join([*helpers, blocks[last]])


def _defined(source: str) -> set[str]:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return set()                                   # unfinished code is app/code_completion.py's to handle
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(target.id for target in node.targets if isinstance(target, ast.Name))
    return names


def _without_main(source: str) -> str:
    """The program without its ``if __name__ == "__main__":`` part, which would ask for input or print a demonstration."""
    tree = ast.parse(source)
    tree.body = [node for node in tree.body if not (
        isinstance(node, ast.If) and any(isinstance(name, ast.Name) and name.id == "__name__"
                                         for name in ast.walk(node.test)))]
    return ast.unparse(tree)


_CHECKS = '''

def hayat_same(got, wanted):
    if isinstance(wanted, float) and isinstance(got, (int, float)) and not isinstance(got, bool):
        places = len(repr(wanted).partition(".")[2])
        return abs(got - wanted) <= 1e-9 * max(1.0, abs(wanted)) or (places >= 2 and round(got, places) == wanted)
    if isinstance(wanted, (list, tuple)) and isinstance(got, (list, tuple)):
        return len(got) == len(wanted) and all(hayat_same(one, other) for one, other in zip(got, wanted))
    if isinstance(wanted, bool) or isinstance(got, bool):
        return got is wanted
    return got == wanted

for hayat_number, (hayat_call, hayat_wanted, hayat_error) in enumerate([
%s
]):
    try:
        hayat_got = hayat_call()
        hayat_said = "gives " + repr(hayat_got)[:160]
        hayat_fine = not hayat_error and hayat_same(hayat_got, hayat_wanted)
    except Exception as error:
        hayat_said = "raises " + type(error).__name__ + (": " + str(error)[:120] if str(error) else "")
        hayat_fine = bool(hayat_error) and type(error).__name__ == hayat_error
    print("HAYAT-CHECK", hayat_number, "ok" if hayat_fine else hayat_said.replace("\\n", " "))
'''
_LINE = re.compile(r"(?m)^HAYAT-CHECK (\d+) (.*)$")


def run(code: str, examples: list[Example], runner: Callable[..., str] | None = None) -> Checked:
    """Run the code on the examples. A refusal by the sandbox leaves them unchecked; anything else is the code's own."""
    if runner is None:
        from app.compute_sandbox import run_snippet as runner
    total = len(examples)
    try:
        program = _without_main(code)
    except (SyntaxError, ValueError, RecursionError) as error:
        return Checked(total, [(examples[0], f"cannot run (the code has a syntax error on line {getattr(error, 'lineno', '?')})")])
    calls = ",\n".join(f"    (lambda: {example.call}, {example.expected!r}, {example.raises!r})" for example in examples)
    printed = runner(program + _CHECKS % calls, timeout=10.0)
    if printed.startswith("Refused before running"):
        return Checked(total, unchecked=printed.splitlines()[0][:200])
    if printed.startswith("Stopped"):
        return Checked(total, [(examples[0], "is still running after 10 seconds")])
    results = {int(number): said for number, said in _LINE.findall(printed)}
    if not results:
        last = printed.strip().splitlines()[-1][:200] if printed.strip() else "nothing was printed"
        if re.search(r"not allowed|not available in the calculation sandbox|NameError: name '(?:open|input|exit|quit)'", last):
            return Checked(total, unchecked=last)
        return Checked(total, [(examples[0], f"cannot run ({last})")])
    return Checked(total, [(example, results.get(index, "was never reached")) for index, example in enumerate(examples)
                           if results.get(index) != "ok"])


def hard_coded(code: str, examples: list[Example]) -> bool:
    """Whether the code answers an example by recognising its input ("if n == 9117064: return 7") instead of computing."""
    telling = set()
    for example in examples:
        call = ast.parse(example.call, mode="eval").body
        for value in [*call.args, *(keyword.value for keyword in call.keywords)]:
            plain = ast.literal_eval(value)
            if isinstance(plain, (int, float)) and abs(plain) > 20 or isinstance(plain, str) and len(plain) > 3:
                telling.add(plain)
            elif isinstance(plain, (list, tuple)) and len(plain) > 2:
                telling.add(repr(list(plain)))
    if not telling:
        return False

    def holds(node: ast.AST) -> bool:
        if isinstance(node, ast.Constant):
            return not isinstance(node.value, bool) and node.value in telling
        if isinstance(node, (ast.List, ast.Tuple)):
            try:
                return repr(list(ast.literal_eval(node))) in telling
            except (ValueError, TypeError):
                return False
        return False

    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and any(isinstance(op, (ast.Eq, ast.In, ast.Is)) for op in node.ops):
            compared = [node.left, *node.comparators]
            if any(holds(item) or isinstance(item, (ast.Tuple, ast.List, ast.Set)) and any(map(holds, item.elts))
                   for item in compared):
                return True
        elif isinstance(node, ast.Dict) and any(key is not None and holds(key) for key in node.keys):
            return True
        elif isinstance(node, ast.MatchValue) and holds(node.value):
            return True
    return False


def repair_request(checked: Checked) -> str:
    """What the brain is told when its code fails an example."""
    return (f"Your code was run on the examples in the request: {checked.described()}. Find the mistake by following one "
            "failing example through your code by hand, then write the whole reply once more, in the same form, with code "
            "that computes the right values for every input. Never test for an example's own input. Do not mention this "
            "check and do not apologise.")


def rule_by_rule(checked: Checked) -> str:
    """What it is told when its correction fails too. Asked the same once more, it wrote the same program word for word: "'B' moves 4 cells backward" stood there as one cell, three
    times (29 December 2026). The rules set beside the lines that do them show where a number was read over. What it writes for that is not part of the reply (``with_code``)."""
    return (f"Your code was run on the examples in the request: {checked.described()}. Do not send the same program again. First write out every rule of the task, one line each, with every number "
            "and every condition that stands in it, and behind it the line of your code that does it: \"right\", or what the line does instead. Then follow the shortest failing example step by step. "
            "Then write the whole program once more in one ```python block, corrected, so that it computes the right values for every input. Never test for an example's own input.")


def with_code(reply: str, code: str, examples: list[Example]) -> str:
    """The reply with another program in the place of its own; its form and its last lines stay as they are."""
    names = {example.call.split("(", 1)[0] for example in examples}
    blocks = [match for match in _PYTHON_BLOCK.finditer(str(reply or "")) if names & _defined(match.group(1).strip("\n"))]
    if not blocks:
        return f"```python\n{code}\n```"
    start, end = blocks[-1].span(1)
    return reply[:start] + code + ("" if reply[end:end + 1] in "\r\n" else "\n") + reply[end:]


def note(checked: Checked, request: str) -> str:
    """What he is told under the code, or "" when the form he asked for leaves no room for good news."""
    if checked.unchecked:
        return ""
    if checked.failures:
        right = checked.total - len(checked.failures)
        return (f"I ran this on your example{'s' if checked.total > 1 else ''}, and it isn't right yet: {checked.described()}"
                + (f" ({right} of {checked.total} come out right)." if checked.total > 1 else "."))
    if _FORM_IS_SET.search(str(request or "")):
        return ""
    return ("I ran it on your example and it gives the right result." if checked.total == 1 else
            f"I ran it on your {checked.total} examples and {'both' if checked.total == 2 else 'all'} come out right.")
