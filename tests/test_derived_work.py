"""Content derived from a file's data is made by a program, and a code fix says what it changed.

Red-team audit 2026-11-22: W09 wrote "highest priority first" in the wrong order, W14 two of three even numbers and
the wrong sum, W11 planned "add 41 to the number in that file" with a placeholder until its budget ran out, W08h read
the files of a rename and stopped; and on 2026-11-28 W02's fix was reported by quoting calc.py as first read.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.agent.planner import Planner
from tests.test_local_work_2026_11_21 import _planner

W09 = "Make rt/W09/todo.md from rt/W09/tasks.json: one line per task as '- title (priority N)', highest priority first."
W14 = ("In rt/W14: read numbers.txt, keep only the even numbers, sort them in descending order, write them one per line "
       "to evens.txt, and write their sum to sum.txt.")
W11 = "Now add 41 to the number in rt/W11/counter.txt and save it."
W08 = "In rt/W08h, rename the function get_total to compute_total everywhere it is used, then run test_shop.py."


@pytest.mark.parametrize("goal", [W09, W14, W11, W08, "Read wf/w02/scores.txt, work out the average and write report.md",
                                  "Remove duplicates from data/emails.csv and save the unique ones to data/clean.csv"])
def test_derived_content_is_recognised(goal):
    assert Planner._derives(goal)


@pytest.mark.parametrize("goal", ["Create rt/W11/counter.txt containing 1.", "What is in rt/W09/tasks.json?",
                                  "Write hello to rt/x/a.txt", "How many lines does rt/T1/data.txt have?",
                                  "Sort out my calendar", "What is the total of 4 and 5?"])
def test_plain_writes_reads_and_other_requests_are_not(goal):
    assert not Planner._derives(goal)


def _prompt_rules(planner, goal):
    seen = []
    answer = {"response_type": "action", "response": None, "goal": goal, "success_criteria": [], "steps": [],
              "continue_after": False}

    def generate(messages, **kwargs):
        seen.append(messages)
        return SimpleNamespace(content=json.dumps(answer))

    planner.model = SimpleNamespace(generate=generate)
    try:
        Planner._model_plan(planner, goal, None, None, retry_empty=False)
    except ValueError:
        pass                    # the stand-in plans nothing; what was asked of the model is what is checked
    for message in seen[0]:
        content = message.content if hasattr(message, "content") else message.get("content")
        try:
            data = json.loads(content)
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict) and "rules" in data:
            return data["rules"], {tool["name"] for tool in data["available_tools"]}
    raise AssertionError("no planning prompt with rules was sent")


def test_a_derivation_is_offered_python_and_told_to_compute_it_in_a_program(tmp_path):
    planner = _planner(tmp_path)
    rules, tools = _prompt_rules(planner, W14)
    assert "python_execute_code" in tools
    assert Planner._DERIVE_RULE in rules
    assert not any("with the calculate tool" in rule for rule in rules), "one way to compute, not two"


def test_a_derivation_has_one_way_to_compute_and_is_told_which_way_to_sort(tmp_path):
    planner = _planner(tmp_path)
    for goal in (W11, W09):
        tools = set(planner._candidate_tools(goal))
        assert "python_execute_code" in tools and "calculate" not in tools, goal
    assert "'highest first', 'largest first' or 'descending' puts the biggest value first" in Planner._DERIVE_RULE


def test_other_local_work_keeps_its_rules(tmp_path):
    planner = _planner(tmp_path)
    rules, tools = _prompt_rules(planner, "Create rt/x/notes.txt containing hello")
    assert Planner._DERIVE_RULE not in rules and "python_execute_code" not in tools


def test_a_program_written_for_file_work_that_fails_is_fixed_not_the_end(tmp_path):
    from app.agent.core import Agent
    from app.agent.executor import Executor
    from app.agent.planner import PlanStep
    from app.agent.verifier import Verifier
    from app.memory.database import MemoryDatabase

    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    agent = Agent(_planner(tmp_path), Executor(None), Verifier(), memory)
    ran = SimpleNamespace(success=True)
    generated, owners = PlanStep("compute", "python_execute_code", {}), PlanStep("run", "python_execute_file", {})
    assert agent._ran_and_failed(generated, ran, W14), "its own program: rewrite it from the error"
    assert not agent._ran_and_failed(owners, ran, W14), "the owner's program outside code work is not rewritten"
    assert agent._ran_and_failed(owners, ran, W08), "code work: any run is evidence"
    assert not agent._ran_and_failed(generated, SimpleNamespace(success=False), W14)


# ------------------------------------------------------------------------- the number a file holds, done exactly


@pytest.mark.parametrize("text, spec", [
    ("Add 41 to the number in rt/W11/counter.txt and save it.", {"path": "rt/W11/counter.txt", "op": "+",
                                                                  "operand": "41"}),
    ("subtract 5 from the value in data/score.txt", {"path": "data/score.txt", "op": "-", "operand": "5"}),
    ("increase the count in c.txt by 3", {"path": "c.txt", "op": "+", "operand": "3"}),
    ("multiply the number in d.txt by 2.5", {"path": "d.txt", "op": "*", "operand": "2.5"}),
    ("Divide the total in e.txt by 4.", {"path": "e.txt", "op": "/", "operand": "4"}),
    ("double the number in f.txt", {"path": "f.txt", "op": "*", "operand": "2"}),
    ("halve the value in g.txt", {"path": "g.txt", "op": "/", "operand": "2"}),
])
def test_arithmetic_on_a_files_number_is_read(text, spec):
    from app.intent.local_files import file_arithmetic

    assert file_arithmetic(text) == spec


@pytest.mark.parametrize("text", ["What is 41 plus the number in counter.txt?", "add 41 to notes.txt",
                                  "add 41 to the number in counter.txt without saving", "Add 41 to my savings",
                                  "Tell me what doubling the number in f.txt would give"])
def test_questions_and_unclear_targets_are_not_done(text):
    from app.intent.local_files import file_arithmetic

    assert file_arithmetic(text) is None


def _run_arithmetic(tmp_path, before: bytes, spec):
    """Run the program as python_execute_code does: in the sandbox's environment, which sets PYTHONUTF8."""
    import subprocess
    import sys

    from app.intent.local_files import file_arithmetic_program
    from app.safety.sandbox import ProcessSandbox

    (tmp_path / "counter.txt").write_bytes(before)
    return subprocess.run([sys.executable, "-c", file_arithmetic_program({"path": "counter.txt", **spec})],
                          cwd=tmp_path, capture_output=True, text=True, encoding="utf-8",
                          env=ProcessSandbox().environment())


@pytest.mark.parametrize("before, spec, after, printed", [
    (b"1", {"op": "+", "operand": "41"}, b"42", "counter.txt: 1 + 41 = 42 (saved)"),
    (b"7", {"op": "/", "operand": "2"}, b"3.5", "counter.txt: 7 ÷ 2 = 3.5 (saved)"),
    (b"0.1", {"op": "+", "operand": "0.2"}, b"0.3", "counter.txt: 0.1 + 0.2 = 0.3 (saved)"),   # not 0.30000000000000004
    (b"123456789012345678901234567890", {"op": "+", "operand": "1"}, b"123456789012345678901234567891",
     "counter.txt: 123456789012345678901234567890 + 1 = 123456789012345678901234567891 (saved)"),
    (b"10", {"op": "/", "operand": "3"}, b"3.33333333333333",
     "counter.txt: 10 ÷ 3 = 3.33333333333333 (rounded to 15 significant digits; saved)"),
    # The file keeps its own layout: the spaces and line ending around the number, a byte-order mark.
    (b" 10\n", {"op": "*", "operand": "1.5"}, b" 15\n", "counter.txt: 10 × 1.5 = 15 (saved)"),
    (b"1\r\n", {"op": "+", "operand": "41"}, b"42\r\n", "counter.txt: 1 + 41 = 42 (saved)"),
    (b"\xef\xbb\xbf5", {"op": "-", "operand": "7"}, b"\xef\xbb\xbf-2", "counter.txt: 5 − 7 = -2 (saved)"),
])
def test_the_program_does_it_exactly_and_saves_it(tmp_path, before, spec, after, printed):
    ran = _run_arithmetic(tmp_path, before, spec)
    assert ran.returncode == 0, ran.stderr
    assert (tmp_path / "counter.txt").read_bytes() == after and ran.stdout.strip() == printed


@pytest.mark.parametrize("before, spec, message", [
    (b"hello", {"op": "+", "operand": "1"}, "does not hold a single number"),
    (b"count: 5", {"op": "+", "operand": "1"}, "does not hold a single number"),
    (b"\xff\xfe\x00\x31", {"op": "+", "operand": "1"}, "does not hold a single number"),      # not UTF-8 text
    (b"9", {"op": "/", "operand": "0"}, "Dividing by zero has no answer"),
])
def test_a_file_that_cannot_be_done_is_left_as_it_was(tmp_path, before, spec, message):
    ran = _run_arithmetic(tmp_path, before, spec)
    assert ran.returncode != 0 and message in ran.stderr and "Traceback" not in ran.stderr
    assert (tmp_path / "counter.txt").read_bytes() == before


def test_the_router_and_planner_do_it_without_the_brain(tmp_path):
    from app.intent.router import IntentRouter

    intent = IntentRouter(None).route("Add 41 to the number in rt/W11/counter.txt and save it.")
    assert intent.entities["file_arithmetic"] == {"path": "rt/W11/counter.txt", "op": "+", "operand": "41"}
    planner = _planner(tmp_path)
    plan = planner._deterministic_plan(intent.goal, intent, None)
    assert [step.tool for step in plan] == ["python_execute_code"]
    assert "Path('rt/W11/counter.txt')" in plan[0].arguments["code"]


def test_that_file_in_the_second_turn_is_done_the_same_way(tmp_path):
    # W11 is two turns: "Create rt/W11/counter.txt containing 1." then "Now add 41 to the number in that file and save
    # it." The router puts the file the conversation last worked on in place of "that file" first.
    from app.intent.router import IntentRouter
    from app.session import SessionState

    router = IntentRouter(None)
    router.files_root = lambda: tmp_path
    (tmp_path / "rt" / "W11").mkdir(parents=True)
    (tmp_path / "rt" / "W11" / "counter.txt").write_text("1", encoding="utf-8")
    state = SessionState()
    state.last_file = str(tmp_path / "rt" / "W11" / "counter.txt")
    follow = router.route("Now add 41 to the number in that file and save it.", state)
    assert follow.entities["file_arithmetic"] == {"path": "rt/W11/counter.txt", "op": "+", "operand": "41"}


# --------------------------------------------------------------------- a save that never happened is not "done"


def test_a_task_asked_to_save_that_only_read_is_not_done():
    from app.agent.core import Agent

    reads = SimpleNamespace(history=[{"tool": "read_editable_file", "result": {"success": True}},
                                     {"tool": "calculate", "result": {"success": True}}])
    goal = "Add 41 to the number in rt/W11/counter.txt and save it."
    assert Agent._unsaved(goal, reads)
    wrote = SimpleNamespace(history=[*reads.history, {"tool": "write_file", "result": {"success": True}}])
    assert not Agent._unsaved(goal, wrote)
    assert not Agent._unsaved("What is the number in rt/W11/counter.txt?", reads), "a question saves nothing"


@pytest.mark.parametrize("goal, asks_to_save", [
    (W14, True),                                                          # "write their sum to sum.txt"
    ("Read rt/x/notes.txt and write a summary into rt/x/summary.md", True),
    ("Update rt/x/version.txt to the next minor version", True),
    ("Read rt/x/notes.txt and write me a summary", False),                # an answer, not a file
    ("Read rt/x/notes.txt and make a list of the names in it", False),
    ("Check whether rt/x/report.py would pass its test, and tell me", False),
])
def test_only_a_request_to_save_is_held_to_it(goal, asks_to_save):
    from app.agent.core import Agent

    reads = SimpleNamespace(history=[{"tool": "read_file", "result": {"success": True}}])
    assert Agent._unsaved(goal, reads) is asks_to_save


def _agent_with(tmp_path, tool, error, risk="medium", permission="filesystem_write_project"):
    """An agent whose one tool fails with `error` on its first call and works on the second, and the calls made."""
    from app.agent.core import Agent
    from app.agent.executor import Executor
    from app.agent.planner import PlanStep
    from app.agent.verifier import Verifier
    from app.memory.database import MemoryDatabase
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    calls = []

    def handler(path, old_text):
        calls.append(old_text)
        if old_text == "wrong":
            raise ValueError(error)
        return {"path": path}

    registry.register(tool, "A stand-in.", {"type": "object", "properties": {
        "path": {"type": "string"}, "old_text": {"type": "string"}}, "required": ["path", "old_text"],
        "additionalProperties": False}, risk, permission, handler)

    class Planner:
        def create_plan(self, goal, context):
            return [PlanStep("first", tool, {"path": "report.py", "old_text": "wrong"}, max_retries=0)]

        def replan(self, goal, step, error, context):
            return [PlanStep("again", tool, {"path": "report.py", "old_text": "right"}, max_retries=0)]

    agent = Agent(Planner(), Executor(registry), Verifier(), memory)
    agent.parallel_steps = False
    return agent, calls


def test_an_edit_that_changed_nothing_is_planned_again_not_the_end(tmp_path):
    # W08 on 2026-11-29: an edit whose old text did not match ended a rename across files at the first try.
    agent, calls = _agent_with(tmp_path, "edit_file", "Match count differs from expected_matches; no changes made.")
    outcome = agent.run("rename it in report.py")
    assert calls == ["wrong", "right"] and outcome.complete, outcome.summary


@pytest.mark.parametrize("old_text, expected, said", [
    # W08h, live 2026-11-29: the whole text occurs once; the name inside it twice.
    ("from shop import get_total\n\ndef summary(p):\n    return f'total={get_total(p)}'", 2,
     "old_text occurs 1 time in report.py, not 2: set expected_matches to 1: it counts the whole old_text, not a name "
     "inside it; no changes made."),
    ("get_total", 1, "old_text occurs 2 times in report.py, not 1: set expected_matches to 2 to change all of them, or "
                     "make old_text longer so it matches only the one you mean; no changes made."),
    ("from shop import  get_total", 1, "old_text occurs 0 times in report.py, not 1: copy old_text exactly as the file "
                                       "reads (spaces, indentation and line breaks included); no changes made."),
])
def test_an_edit_that_matched_wrongly_says_how_often_it_matched(tmp_path, old_text, expected, said):
    from app.safety.permissions import PermissionManager
    from app.tools.file_editing import FileEditing
    from app.tools.filesystem import FilesystemTools

    source = b"from shop import get_total\n\ndef summary(p):\n    return f'total={get_total(p)}'\n"
    (tmp_path / "report.py").write_bytes(source)
    editor = FileEditing(FilesystemTools(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path)))
    read = editor.read_editable_file(str(tmp_path / "report.py"))
    with pytest.raises(ValueError) as refused:
        editor.edit_file(str(tmp_path / "report.py"), old_text, "x", read["sha256"], expected)
    assert str(refused.value) == said
    assert (tmp_path / "report.py").read_bytes() == source
    from app.agent.core import _NOTHING_CHANGED

    assert _NOTHING_CHANGED.search(said), "still re-planned, not the end of the task"


def test_a_file_with_windows_line_endings_is_edited_with_plain_new_lines_and_keeps_its_own(tmp_path):
    from app.safety.permissions import PermissionManager
    from app.tools.file_editing import FileEditing
    from app.tools.filesystem import FilesystemTools

    (tmp_path / "report.py").write_bytes(b"from shop import get_total\r\n\r\ndef summary(p):\r\n    return get_total(p)\r\n")
    editor = FileEditing(FilesystemTools(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path)))
    read = editor.read_editable_file(str(tmp_path / "report.py"))
    editor.edit_file(str(tmp_path / "report.py"), "def summary(p):\n    return get_total(p)",
                     "def summary(p):\n    return compute_total(p)", read["sha256"])
    assert (tmp_path / "report.py").read_bytes() == (b"from shop import get_total\r\n\r\ndef summary(p):\r\n"
                                                     b"    return compute_total(p)\r\n")


@pytest.mark.parametrize("tool, error, risk, permission", [
    # Any other tool's failure may have done something first, whatever its words: it is checked, not re-planned.
    ("record_sale", "Transaction reference already exists with different amounts; no changes made.", "medium",
     "business_write"),
    ("append_file", "Disk full; no changes made.", "medium", "filesystem_write_project"),
    # HAYAT's own editor, but the words are not its own ending: a quoted "no changes made" in the middle of an error.
    ("edit_file", "PermissionError: [Errno 13] Permission denied: 'no changes made.txt'", "medium",
     "filesystem_write_project"),
])
def test_any_other_failure_after_a_write_began_still_stops_for_a_check(tmp_path, tool, error, risk, permission):
    agent, calls = _agent_with(tmp_path, tool, error, risk, permission)
    outcome = agent.run("do it in report.py")
    assert calls == ["wrong"] and not outcome.complete


def _event(tool, arguments, output):
    return {"tool": tool, "arguments": arguments, "result": {"success": True, "output": output},
            "verification": {"passed": True}}


def test_a_code_fix_says_what_it_changed_and_how_the_test_ran():
    from app.assistant import AssistantService

    outcome = SimpleNamespace(history=[
        _event("read_editable_file", {"path": "rt/W02/calc.py"},
               {"path": "D:/w/rt/W02/calc.py", "content": "def average(values):\n    return sum(values) / (len(values) - 1)\n"}),
        _event("edit_file", {"path": "rt/W02/calc.py", "old_text": "return sum(values) / (len(values) - 1)",
                             "new_text": "return sum(values) / len(values)"}, {"path": "D:/w/rt/W02/calc.py"}),
        _event("python_execute_file", {"path": "rt/W02/test_calc.py"},
               {"exit_code": 0, "stdout": "passed\n", "stderr": "", "script": "D:/w/rt/W02/test_calc.py"}),
    ])
    said = AssistantService._changes_reply(outcome)
    assert said == ("Edited calc.py: “return sum(values) / (len(values) - 1)” → “return sum(values) / len(values)”.\n"
                    "Ran test_calc.py: exit code 0, and it printed “passed”.")
    assert "def average" not in said, "the file as first read is not quoted back"


def test_a_program_that_wrote_files_names_them_and_its_output():
    from app.assistant import AssistantService

    outcome = SimpleNamespace(history=[
        _event("python_execute_code", {"code": "..."}, {"exit_code": 0, "stdout": "wrote evens.txt and sum.txt",
                                                        "stderr": "", "script": None}),
        _event("write_file", {"path": "rt/W14/notes.txt", "content": "x"}, {"path": "D:/w/rt/W14/notes.txt", "bytes": 1}),
    ])
    said = AssistantService._changes_reply(outcome)
    assert said.endswith("Ran the program: exit code 0, and it printed “wrote evens.txt and sum.txt”.")
    assert "notes.txt" in said


def test_nothing_changed_and_nothing_ran_leaves_the_reply_to_the_rest():
    from app.assistant import AssistantService

    reads = SimpleNamespace(history=[_event("read_file", {"path": "a.txt"}, {"path": "a.txt", "content": "hi"})])
    assert AssistantService._changes_reply(reads) is None


def test_a_new_program_written_with_its_tests_is_checked_and_fixed_when_they_fail(tmp_path):
    # Live probes, 2026-12-16: "Write a Python function ..., add tests and run them" stopped at its first failing run,
    # and tests that expected "bcdf" from "abcdef" reported right code as failing.
    from app.agent.core import Agent
    from app.agent.executor import Executor
    from app.agent.planner import PlanStep
    from app.agent.verifier import Verifier
    from app.memory.database import MemoryDatabase

    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    agent = Agent(_planner(tmp_path), Executor(None), Verifier(), memory)
    ran = SimpleNamespace(success=True)
    run = PlanStep("run the tests", "python_execute_file", {})
    assert agent._ran_and_failed(run, ran, "Write a Python function longest_common_substring(a, b) that returns a "
                                           "longest substring common to both strings, add tests and run them")
    assert not agent._ran_and_failed(run, ran, "Write a Python function that reverses a string"), "no tests asked for"


@pytest.mark.parametrize("goal, runs", [
    ("Without changing anything in demo/plan_1: what does summary(days, needs) return for days = {'order': 2} and needs = {'order': []}?", True),
    ("Without changing anything in demo/shop_2: if I put 1 x pad at 2589 cents and 2 x ink at 1211 cents in the cart with the code CRATE, what is the total?", True),
    ("Without changing anything in demo/plan_1: which file defines the function summary, and who wrote it?", False),
    ("Fix demo/plan_1/report.py and run demo/plan_1/test_plan.py", False)])
def test_what_existing_code_returns_is_found_by_running_it(tmp_path, goal, runs):
    """Worked out by reading, the critical path came out as "design" alone (sealed exam, 28 December 2026)."""
    rules, tools = _prompt_rules(_planner(tmp_path), goal)
    assert (Planner._CALL_RULE in rules) is runs
    if runs:
        assert "python_execute_code" in tools and not tools & {"write_file", "edit_file"}
