"""Code for a request that gives examples is run on them before he sees it (9 December 2026).

"Write chain_length(n) ... chain_length(9117064) == 7" was answered with code nobody had run. A wrong version goes back to
the brain with what it really gives, and he is told when none of the versions passes. Code that was cut off is shown as far
as it got and called unfinished; it used to be thrown away behind "could not complete the requested code answer".
"""
from __future__ import annotations

import pytest

from app.agent.conversation import ConversationService
from app.code_completion import unfinished_program
from app.code_examples import Checked, Example, code_in, examples_in, hard_coded, note, run, with_code
from app.exact_working import before_closing_lines
from app.memory.database import MemoryDatabase
from app.models.base import ModelProvider, ModelResponse


def _pairs(request):
    return [(example.call, example.raises or example.expected) for example in examples_in(request)]


@pytest.mark.parametrize("request_, found", [
    ("Write chain_length(n) so that chain_length(9117064) == 7 and chain_length(1) == 1.",
     [("chain_length(9117064)", 7), ("chain_length(1)", 1)]),
    ("rev('ab') -> 'ba', rev('') -> ''", [("rev('ab')", "ba"), ("rev('')", "")]),
    ("`merge([1, 3], [2])` should return `[1, 2, 3]`", [("merge([1, 3], [2])", [1, 2, 3])]),
    ("Write area(r). area(2) is 12.566", [("area(2)", 12.566)]),
    ("add(a, b) returns their sum, e.g. add(2, 3) = 5", [("add(2, 3)", 5)]),
    (">>> total([1, 2])\n3", [("total([1, 2])", 3)]),
    ("parse('x') raises ValueError", [("parse('x')", "ValueError")]),
    ("is_even(3) is False", [("is_even(3)", False)]),
    # what it does now is not what it should do
    ("f(3) returns 5 instead of 6", [("f(3)", 6)]),
    ("f(3) gives 5 but it should be 6", [("f(3)", 6)]),
    ("why does f(3) return 5?", []),
    ("f(3) returns 5, which is wrong", []),
    # nothing to run
    ("f(n) returns n + 1", []),
    ("f(3) is not 4", []),
    ("f(2) == 4 ... no wait, f(2) == 8", []),
])
def test_the_examples_are_read_as_he_wrote_them(request_, found):
    assert _pairs(request_) == found


def test_the_program_is_the_last_block_that_defines_what_is_called_with_the_helpers_it_uses():
    reply = ("Your version:\n```python\ndef f(n):\n    return n\n```\nThe helper:\n```python\ndef twice(n):\n    return 2 * n\n"
             "```\nCorrected:\n```python\ndef f(n):\n    return twice(n)\n```\nUse it like this:\n```python\nprint(f(3))\n```")
    code = code_in(reply, [Example("f(3)", 6)])
    assert "return twice(n)" in code and "def twice" in code and "return n\n" not in code and "print" not in code
    assert code_in("It returns 5 because of this line:\n```python\ntotal += 1\n```", [Example("f(3)", 6)]) == ""


RIGHT = "def double(n):\n    return 2 * n\n\nif __name__ == '__main__':\n    print(double(int(input())))"


def test_right_code_passes_and_its_demonstration_is_not_run():
    assert run(RIGHT, [Example("double(3)", 6), Example("double(0)", 0)]).passed


@pytest.mark.parametrize("code, said", [
    ("def double(n):\n    return n + 2", "double(3) gives 5 instead of 6"),
    ("def double(n):\n    return n / 0", "double(3) raises ZeroDivisionError: division by zero instead of 6"),
    ("def double(n):\n    return missing(n)", "double(3) raises NameError: name 'missing' is not defined instead of 6"),
])
def test_wrong_code_says_what_it_really_gives(code, said):
    checked = run(code, [Example("double(3)", 6)])
    assert not checked.passed and checked.described() == said


def test_an_error_he_asked_for_is_the_right_result():
    code = "def root(n):\n    if n < 0:\n        raise ValueError('negative')\n    return n ** 0.5"
    assert run(code, [Example("root(-1)", raises="ValueError"), Example("root(4)", 2.0)]).passed
    checked = run("def root(n):\n    return 0", [Example("root(-1)", raises="ValueError")])
    assert checked.described() == "root(-1) gives 0 instead of raising ValueError"


def test_a_rounded_example_is_met_by_the_full_value():
    code = "import math\ndef area(r):\n    return math.pi * r * r"
    assert run(code, [Example("area(2)", 12.566)]).passed
    assert not run(code, [Example("area(2)", 12.9)]).passed


def test_code_that_needs_more_than_calculation_is_not_judged():
    code = "import os\ndef size(path):\n    return os.path.getsize(path)"
    checked = run(code, [Example("size('a.txt')", 3)])
    assert checked.unchecked and not checked.passed and note(checked, "write size") == ""


def test_recognising_the_example_is_not_computing_it():
    examples = [Example("chain_length(9117064)", 7)]
    assert hard_coded("def chain_length(n):\n    if n == 9117064:\n        return 7\n    return 1", examples)
    assert hard_coded("KNOWN = {9117064: 7}\ndef chain_length(n):\n    return KNOWN.get(n, 1)", examples)
    assert not hard_coded("def chain_length(n):\n    steps = 1\n    while n != 1:\n        n //= 2\n        steps += 1\n    return steps",
                          examples)


def test_good_news_is_left_out_when_he_said_what_the_reply_may_hold():
    assert note(Checked(2), "Write f.") == "I ran it on your 2 examples and both come out right."
    assert note(Checked(2), "Write f. Reply with only the code.") == ""
    failing = Checked(2, [(Example("f(1)", 2), "gives 3")])
    assert note(failing, "Write f. Reply with only the code.") == (
        "I ran this on your examples, and it isn't right yet: f(1) gives 3 instead of 2 (1 of 2 come out right).")


def test_the_line_he_asked_to_end_with_stays_last():
    assert before_closing_lines("code\n\nCONFIDENCE: 90", "I ran it.") == "code\n\nI ran it.\n\nCONFIDENCE: 90"
    assert before_closing_lines("code\n\nAnswer: 12", "I ran it.") == "code\n\nI ran it.\n\nAnswer: 12"
    assert before_closing_lines("Use it like this.", "I ran it.") == "Use it like this.\n\nI ran it."


class Replies(ModelProvider):
    """Gives the replies it was made with, one after the other, then the last one again."""

    name = "replies"

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def list_models(self):
        return ["replies"]

    def generate(self, messages, **kwargs):
        self.calls.append(list(messages))
        reply = self.replies[min(len(self.calls), len(self.replies)) - 1]
        return ModelResponse(reply, "replies", self.name, finish_reason="stop")


def _chat(tmp_path, *replies):
    memory = MemoryDatabase(tmp_path / "examples.db")
    memory.initialize()
    model = Replies(*replies)
    return ConversationService(model, memory, "examples"), model, memory


ASKED = "Write a Python function double(n) that doubles a number. double(3) == 6 and double(5) == 10."
WRONG_REPLY = "Here it is:\n\n```python\ndef double(n):\n    return n + 3\n```"
RIGHT_REPLY = "Here it is:\n\n```python\ndef double(n):\n    return 2 * n\n```"


def test_code_that_fails_his_example_is_corrected_before_he_sees_it(tmp_path):
    chat, model, memory = _chat(tmp_path, WRONG_REPLY, RIGHT_REPLY)
    answer = chat.reply(ASKED)
    assert "return 2 * n" in answer and "return n + 3" not in answer
    assert "I ran it on your 2 examples and both come out right." in answer
    told = model.calls[1][-1].content
    assert "double(5) gives 8 instead of 10" in told and "double(3)" not in told
    record = memory.conversation_history("examples")[-1]["metadata"]["examples_run"]
    assert record == {"examples": 2, "passed": 2, "corrected": "double(5) gives 8 instead of 10"}


def test_code_no_version_of_which_passes_is_not_called_finished(tmp_path):
    chat, model, memory = _chat(tmp_path, WRONG_REPLY)
    answer = chat.reply(ASKED)
    assert "it isn't right yet: double(5) gives 8 instead of 10 (1 of 2 come out right)." in answer
    assert len(model.calls) == 3                                 # the reply and two corrections, no more


def test_the_second_correction_goes_rule_by_rule_and_keeps_the_form_of_the_reply(tmp_path):
    """Asked the same twice, the brain wrote the same wrong program three times (29 December 2026)."""
    working = "1. double(n) gives twice the number: `return n + 3` adds 3 instead.\n\n```python\ndef double(n):\n    return 2 * n\n```\nNow it is right."
    chat, model, memory = _chat(tmp_path, WRONG_REPLY + "\n\nCONFIDENCE: 90", WRONG_REPLY + "\n\nCONFIDENCE: 90", working)
    answer = chat.reply(ASKED + " End with the line: CONFIDENCE: <0-100>")
    assert answer.startswith("Here it is:") and "return 2 * n" in answer and answer.endswith("CONFIDENCE: 90")
    assert "adds 3 instead" not in answer and answer.count("```python") == 1
    first, second = model.calls[1][-1].content, model.calls[2][-1].content
    assert "every rule of the task" in second and "every rule of the task" not in first and "double(5) gives 8 instead of 10" in second


def test_another_program_takes_the_place_of_the_one_in_the_reply():
    examples = [Example("double(3)", 6)]
    said = "First:\n\n```python\nimport math\n```\n\nThen:\n\n```python\ndef double(n):\n    return n + 3\n```\n\nThat is all."
    assert with_code(said, "def double(n):\n    return 2 * n", examples) == said.replace("n + 3", "2 * n")
    assert with_code("no program here", "def double(n):\n    return 2 * n", examples).startswith("```python\ndef double")


def test_code_that_is_right_the_first_time_costs_no_further_call(tmp_path):
    chat, model, _ = _chat(tmp_path, RIGHT_REPLY)
    assert chat.reply(ASKED).endswith("both come out right.")
    assert len(model.calls) == 1


def test_a_request_without_examples_is_left_alone(tmp_path):
    chat, model, memory = _chat(tmp_path, RIGHT_REPLY)
    answer = chat.reply("Write a Python function double(n) that doubles a number.")
    assert "I ran it" not in answer and len(model.calls) == 1
    assert "examples_run" not in (memory.conversation_history("examples")[-1].get("metadata") or {})


UNFINISHED = ("```python\ndef simulate(rows, seed):\n    state = seed\n    for row in rows:\n        state = step(state, row)\n"
              "    return state\n\ndef step(state, row):\n    if row > state:\n        return (state + ")


def test_a_program_that_was_cut_off_is_shown_and_called_unfinished(tmp_path):
    chat, _, _ = _chat(tmp_path, UNFINISHED)
    answer = chat.reply("Write a Python program that simulates the rows with a seed.")
    assert answer.startswith("I didn't get this finished: ") and "it won't work as it is" in answer
    assert "def simulate(rows, seed):" in answer and answer.count("```") == 2
    assert chat.last_assessment is not None and not chat.last_assessment.complete


def test_a_stub_is_not_worth_showing():
    assert unfinished_program("```python\ndef add(a, b):") == ""
    assert unfinished_program("I would write a loop.") == ""
    assert unfinished_program(UNFINISHED).endswith("```")
