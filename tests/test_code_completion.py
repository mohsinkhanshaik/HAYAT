"""Generated programs must finish structurally before becoming chat answers."""
from __future__ import annotations

import pytest

from app.agent.conversation import ConversationService
from app.answers import assess
from app.code_completion import code_issue, code_task, merge_code_continuation
from app.memory.database import MemoryDatabase
from app.models.base import ModelError, ModelProvider, ModelResponse
from app.models.streaming import GenerationCancelled


REQUEST = (
    "Write exactly one complete Python program. Run ollama ps with subprocess.run "
    "and a 5-second timeout. Print stdout on success and print stderr on failure. "
    "Handle FileNotFoundError and subprocess.TimeoutExpired. Maximum 35 lines. No explanations. "
    "No markdown except one Python code block."
)
SIMPLE_REQUEST = "Write one complete Python program. No explanations. No markdown except one Python code block."


@pytest.mark.parametrize("answer", ["s[::-1]", "`s[::-1]`", "```python\ns[::-1]\n```"])
def test_one_liner_can_be_bare_inline_or_fenced(answer):
    assert code_issue(answer, "Give me a Python one-liner that reverses a string s.") == ("", "")


@pytest.mark.parametrize("answer", ['"hello"[::-1]', "Use reverse slicing.", "s[", '```python\ns = "hello"[::-1]\nprint(s)\n```',
                                     's = "hello"[::-1]; print(s)'])
def test_one_liner_still_checks_syntax_and_requested_variable(answer):
    assert code_issue(answer, "Give me a Python one-liner that reverses a string s.")[0]


def test_a_name_is_what_the_request_calls_its_input_not_any_word_after_it():
    """Field exam, 2026-12-09: "the sum of the divisors of a number, including n itself" made "itself" a variable the
    program had to use, and a correct program was thrown away."""
    from app.code_completion import given_names

    assert given_names("Write a function divisor_sum(n) that adds up every divisor of the number n itself.") == []
    assert given_names("Write a function that returns the list reversed, each number once.") == []
    assert given_names("Reverse a string s.") == ["s"]
    assert given_names("Sum a list called scores and an array nums, up to an integer max_len.") == [
        "scores", "nums", "max_len"]
    assert given_names("Sort the list `rows` by a string key.") == ["rows"]


@pytest.mark.parametrize("code,issue", [
    ("def reverse(text):\n    return text[::-1]", "renamed_input"),
    ("print(input()[::-1])", "renamed_input"),
    ('print("hello"[::-1])', "ignored_names"),
    ("def reverse(s):\n    return s[::-1]", ""),
])
def test_a_renamed_input_is_told_from_a_replaced_one(code, issue):
    assert code_issue(f"```python\n{code}\n```", "Write a Python program that reverses a string s.")[0] == issue


class SequenceModel(ModelProvider):
    name = "sequence"

    def __init__(self, answers: list[str]):
        self.answers = iter(answers)
        self.calls = 0

    def list_models(self):
        return [self.name]

    def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None):
        self.calls += 1
        value = next(self.answers)
        if isinstance(value, Exception):
            raise value
        return ModelResponse(value, self.name, self.name, finish_reason="stop")


def _chat(tmp_path, answers):
    memory = MemoryDatabase(tmp_path / "conversation.db")
    memory.initialize()
    model = SequenceModel(answers)
    return ConversationService(model, memory, "session-test"), memory, model


def test_open_or_invalid_python_block_is_not_complete():
    open_code = '```python\noutput = run_cmd("nvidia-smi'
    assert code_issue(open_code, REQUEST)[0] == "open_fence"
    assert not assess(open_code, question=REQUEST, finish_reason="stop").complete
    assert code_issue('```python\nprint(\n```', REQUEST)[0] == "invalid_python"
    assert code_issue("Ask me about those directly and I will take them one at a time.", REQUEST)[0] == "missing_program"


def test_explicit_subprocess_requirements_are_checked_without_execution():
    observed = '''```python
import subprocess, time
try:
    result = subprocess.run(["ollama", "ps"], timeout=5)
    if result.returncode == 0: print(result.stdout.decode())
except FileNotFoundError: print("missing")
except subprocess.TimeoutExpired: print("timeout")
```'''
    assert code_issue(observed, REQUEST)[0] == "uncaptured_output"
    wrong_stderr = '''```python
import subprocess, sys
try:
    result = subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=5)
    if result.returncode == 0: print(result.stdout)
except FileNotFoundError as e: print(e, file=sys.stderr)
except subprocess.TimeoutExpired as e: print(e, file=sys.stderr)
```'''
    assert code_issue(wrong_stderr, REQUEST)[0] == "missing_stderr"
    wrong_branch = '''```python
import subprocess, sys
try:
    res = subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=5)
    if res.returncode == 0: print(res.stdout); exit(0)
except FileNotFoundError as e: print(e)
except subprocess.TimeoutExpired as e: print(e.stderr)
```'''
    assert code_issue(wrong_branch, REQUEST)[0] == "missing_stderr"
    unguarded = '''```python
import subprocess
try:
    res = subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=5)
    print(res.stdout)
    print(res.stderr)
except FileNotFoundError: print("missing")
except subprocess.TimeoutExpired: print("timeout")
```'''
    assert code_issue(unguarded, REQUEST)[0] == "missing_failure_branch"
    swapped = '''```python
import subprocess
try:
    res = subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=5)
    if res.returncode == 0:
        print(res.stderr)
    else:
        print(res.stdout)
except FileNotFoundError: print("missing")
except subprocess.TimeoutExpired: print("timeout")
```'''
    assert code_issue(swapped, REQUEST)[0] == "missing_failure_branch"
    corrected = '''```python
import subprocess
try:
    result = subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=5)
    if result.returncode == 0:
        print(result.stdout)
    else:
        print(result.stderr)
except FileNotFoundError:
    print("ollama missing")
except subprocess.TimeoutExpired:
    print("ollama timed out")
```'''
    assert code_issue(corrected, REQUEST) == ("", "")


def test_code_continuation_preserves_the_partial_line():
    first = '```python\noutput = run_cmd("nvidia-smi'
    addition = '")\nprint(output)\n```'
    assert merge_code_continuation(first, addition) == '```python\noutput = run_cmd("nvidia-smi")\nprint(output)\n```'


def test_short_code_continuation_can_complete_the_program(tmp_path):
    first = '```python\noutput = run_cmd("nvidia-smi'
    chat, memory, model = _chat(tmp_path, [first, '")\nprint(output)\n```'])
    answer = chat.reply(SIMPLE_REQUEST)
    assert 'run_cmd("nvidia-smi")' in answer
    assert answer.endswith("```")
    assert model.calls == 2
    assert memory.conversation_history("session-test")[-1]["content"] == answer


def test_bad_continuation_gets_one_fresh_program_attempt(tmp_path):
    first = '```python\noutput = run_cmd("nvidia-smi'
    fallback = "Ask me about those directly and I will take them one at a time."
    repaired = '```python\nimport subprocess\nprint(subprocess.run(["ollama", "ps"], capture_output=True).stdout)\n```'
    # Every bounded continuation wanders into prose; the one fresh attempt then succeeds.
    continuations = ConversationService.MAX_CONTINUATIONS
    chat, _, model = _chat(tmp_path, [first, *[fallback] * continuations, repaired])
    assert chat.reply(SIMPLE_REQUEST) == repaired
    assert model.calls == continuations + 2


def test_unrepaired_partial_code_is_a_failed_turn_not_a_saved_answer(tmp_path):
    first = '```python\noutput = run_cmd("nvidia-smi'
    fallback = "Ask me about those directly and I will take them one at a time."
    chat, memory, _ = _chat(tmp_path, [first, fallback, fallback, fallback, fallback])
    with pytest.raises(ModelError, match="could not complete"):
        chat.reply(SIMPLE_REQUEST)
    assert [row["role"] for row in memory.conversation_history("session-test")] == ["user"]


def test_a_whole_program_that_misses_one_wish_is_shown_with_the_wish(tmp_path):
    """It used to be thrown away: the owner got an error in place of a program that worked."""
    program = "```python\ndef reverse(text):\n    return text[::-1]\n```"
    chat, memory, _ = _chat(tmp_path, [program] * 6)
    reply = chat.reply("Write a Python function that reverses a string s.")
    assert reply == f"{program}\n\nOne thing to check: the code calls its input something other than s."
    assert memory.conversation_history("session-test")[-1]["content"] == reply


def test_a_repair_that_fails_does_not_cost_him_the_program_he_had(tmp_path):
    program = "```python\ndef reverse(text):\n    return text[::-1]\n```"
    chat, _, _ = _chat(tmp_path, [program, *[RuntimeError("the model went away")] * 6])
    assert chat.reply("Write a Python function that reverses a string s.").startswith(program)


def test_cancellation_during_code_repair_stays_a_cancellation(tmp_path):
    chat, memory, _ = _chat(tmp_path, [
        '```python\nprint("unfinished', GenerationCancelled("cancelled"),
    ])
    with pytest.raises(GenerationCancelled):
        chat.reply(SIMPLE_REQUEST)
    assert [row["role"] for row in memory.conversation_history("session-test")] == ["user"]


def test_assistant_sends_program_request_through_completion_path(monkeypatch):
    from app.runtime import build_runtime

    runtime = build_runtime(use_model=False, start_background_services=False)
    calls = []
    try:
        monkeypatch.setattr(runtime.research, "recall_verified",
                            lambda *_args: pytest.fail("code request was answered from research recall"))
        monkeypatch.setattr(runtime.conversation, "reply",
                            lambda text, modes=None, *, capability="conversation":
                            (calls.append(capability), '```python\nprint("done")\n```')[1])
        reply = runtime.assistant.handle(REQUEST)
        assert calls == ["coding"]
        assert 'print("done")' in reply.display_response
    finally:
        runtime.close()


@pytest.mark.parametrize("text", [
    "Write a function that converts Roman numerals to integers, test it and run the tests", "write a function that adds two numbers", "write code that sorts a list, with tests",
    "make a program that prints primes and run it", "write a javascript function to debounce clicks", "write an sql query that finds duplicate emails", "write a regex for email addresses",
    "write html for a login page", "implement binary search in C++", "write a class that models a bank account", "write a training program in python", "can you code a calculator",
    "write a python script for a youtube downloader", "Write a script to rename my photos", "write a program",
])
def test_code_is_asked_for(text):
    assert code_task(text), text


@pytest.mark.parametrize("text", [
    "Create a 4-week workout program for beginners", "Write a training program for my dog", "build a loyalty program for my cafe", "make a training program that fits my schedule", "create an exchange program for students",
    "write a script for a youtube video about cats", "write a script for a youtube video about python", "write a phone script for my sales calls", "write a script about a lost dog", "write a program for my wedding ceremony",
    "give me a discount code for nike", "create a QR code for my website", "show me the function of the liver", "write a poem about code", "write a story about a function that feels sad", "write a class schedule for monday", "can you code",
])
def test_what_is_no_software(text):
    """"Create a 4-week workout program for beginners" ended after two minutes in "could not complete and validate the requested code answer" (live, 2026-12-24)."""
    assert not code_task(text), text


def test_words_are_an_answer_when_no_software_was_named():
    plan = "Week 1: three sessions of squats, push-ups and rows. Week 2: add a set."
    assert code_issue(plan, "write a program for the first weeks") == ("", "") and code_issue(plan, "Write a Python program that prints a plan")[0] == "missing_program"
    assert code_issue("Use `SELECT email FROM users GROUP BY email HAVING count(*) > 1`.", "write an sql query that finds duplicate emails") == ("", "")
