"""A function is written twice, once the plainest way, and both are tried on many inputs (app/plain_version.py)."""
from __future__ import annotations

import pytest

from app.code_examples import Example, run
from app.plain_version import DECIDE, MINE, WRITE, calls_like, compare, worth_it
from tests.test_code_examples import _chat

ASKED = ("Write `count_windows(xs: list[int]) -> int` returning how many windows of exactly 3 consecutive elements have a sum divisible by 4 and a largest element of at least 21. Elements may be "
         "negative.\n\nTwo examples:\n    count_windows([18, 15, -11, 4, 19, 11, 21, 18, -15]) == 1\n    count_windows([12, 33, 27]) == 1")
WRONG = ("def count_windows(xs):\n    if len(xs) < 3:\n        return 0\n    total, largest = sum(xs[:3]), max(xs[:3])\n    found = int(total % 4 == 0 and largest >= 21)\n    for i in range(3, len(xs)):\n"
         "        total += xs[i] - xs[i - 3]\n        largest = max(largest, xs[i])\n        found += total % 4 == 0 and largest >= 21\n    return found")
PLAIN = "def count_windows(xs):\n    return sum(1 for i in range(len(xs) - 2) if sum(xs[i:i + 3]) % 4 == 0 and max(xs[i:i + 3]) >= 21)"
RIGHT = ("def count_windows(xs):\n    found = 0\n    for i in range(len(xs) - 2):\n        window = xs[i:i + 3]\n        if sum(window) % 4 == 0 and max(window) >= 21:\n            found += 1\n    return found")
EXAMPLES = [Example("count_windows([18, 15, -11, 4, 19, 11, 21, 18, -15])", 1), Example("count_windows([12, 33, 27])", 1)]


def _said(code: str) -> str:
    return f"Here it is:\n\n```python\n{code}\n```"


def test_inputs_like_the_ones_in_the_examples_tell_two_versions_apart():
    found = compare(WRONG, PLAIN, EXAMPLES)
    assert found.tried == 200 and found.different > 5 and found.shown.startswith("- count_windows([") and ", the plain version gives " in found.shown
    assert compare(RIGHT, PLAIN, EXAMPLES).different == 0
    assert compare("def count_windows(xs):\n    import os\n    return 1", PLAIN, EXAMPLES).unknown                                    # not a calculation: nothing is said about it


@pytest.mark.parametrize("calls, holds", [
    (["walk('xRBF')"], lambda args: set(args[0]) <= set("xRBF")), (["f(3)", "f(12)"], lambda args: isinstance(args[0], int) and args[0] >= 0), (["g([(1, 'a'), (2, 'b')])"], lambda args: all(len(item) == 2 for item in args[0])),
    (["h({'a': 1, 'b': 2})"], lambda args: set(args[0]) <= {"a", "b"}), (["k(-3.5, True)"], lambda args: isinstance(args[0], float) and args[1] is True), (["m([])"], lambda args: args[0] == [])])
def test_made_up_inputs_keep_to_the_kind_of_the_given_ones(calls, holds):
    import ast

    name, made = calls_like([Example(call, 0) for call in calls], 40)
    assert name == calls[0].split("(")[0] and made
    for source in made:
        call = ast.parse(f"{name}({source})", mode="eval").body
        assert holds([ast.literal_eval(value) for value in call.args]), source
    assert calls_like([Example("f()", 1)]) == ("", []) and calls_like([Example("f('x')", raises="ValueError")]) == ("", [])


def test_only_code_with_something_to_get_wrong_is_written_twice():
    assert worth_it(WRONG) and worth_it(RIGHT) and not worth_it("def double(n):\n    return 2 * n") and not worth_it("def broken(:")


def test_the_brain_sees_where_they_differ_and_corrects_its_answer(tmp_path):
    """Both examples came out right, and the largest number never went down again (practice, 28 December 2026)."""
    assert run(WRONG, [Example("count_windows([12, 33, 27])", 1)]).passed
    chat, model, memory = _chat(tmp_path, _said(WRONG), _said(PLAIN), _said(RIGHT))
    answer = chat.reply(ASKED)
    assert "window = xs[i:i + 3]" in answer and "largest = max(largest" not in answer and "On 200 other inputs it agrees with a second version of it" in answer
    assert model.calls[1][-1].content == WRITE and model.calls[2][-1].content.startswith(DECIDE.split("{shown}")[0]) and len(model.calls) == 3
    assert memory.conversation_history("examples")[-1]["metadata"]["examples_run"]["plain_version"]["corrected"] > 0


def test_it_may_stand_by_its_answer_and_an_open_difference_is_told(tmp_path):
    chat, model, _ = _chat(tmp_path, _said(WRONG), _said(PLAIN), MINE)
    answer = chat.reply(ASKED)
    assert "largest = max(largest" in answer and "plain version" not in answer and len(model.calls) == 3
    chat, model, _ = _chat(tmp_path, _said(WRONG), _said(PLAIN), _said(WRONG))                                                     # corrected in name only
    answer = chat.reply(ASKED)
    assert "A second, plain version gives something else for some inputs, for example: count_windows([" in answer and len(model.calls) == 4


def test_a_plain_version_that_fails_the_examples_says_nothing(tmp_path):
    chat, model, _ = _chat(tmp_path, _said(RIGHT), _said("def count_windows(xs):\n    return 7"))
    answer = chat.reply(ASKED)
    assert answer.endswith("both come out right.") and len(model.calls) == 2
