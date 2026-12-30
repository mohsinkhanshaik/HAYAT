"""A failed test is mended until that test passes, and the work is reported as it went (23 December 2026).

Field exam: HAYAT added a feature to two files, their test failed, and the plan to mend it was thrown away because it began
by reading the two files again, "already read", though they had been changed since. In another run a small program written to
look into the failure ended well and was taken for the test. The replies were a listing of all files, a made-up tool call,
and "I ran test_plan.py again and it passed", which had not happened.
"""
from __future__ import annotations

import hashlib
from types import SimpleNamespace

import pytest

from app import work_report
from app.agent import repair
from app.agent.context import AgentContext
from app.agent.planner import PlanStep, uncompilable_code


TEST = "work/t/test_plan.py"
GOAL = "In work/t, add an optional not_before argument to starts() in timing.py and make test_plan.py pass. Don't change the test."
OLD = "def starts(days):\n    return days\n"
NEW = "def starts(days, not_before=None):\n    return days\n"


def event(tool, arguments, output=None, *, passed=True, success=True):
    return {"tool": tool, "arguments": arguments, "result": {"success": success, "output": output, "error": None if success else str(output)}, "verification": {"passed": passed}}


def read(path, text):
    return event("read_editable_file", {"path": path}, {"path": path, "content": text, "sha256": hashlib.sha256(text.encode()).hexdigest()})


def saved(path, text):
    return event("save_edited_file", {"path": path, "content": text, "expected_sha256": "0" * 64}, {"path": path, "bytes": len(text)})


def ran(error="", path=TEST, printed="all tests passed"):
    trace = f'Traceback (most recent call last):\n  File "D:\\work\\t\\test_plan.py", line 8, in <module>\n    assert summary() == 12\n           ^^^^^^^^^\n{error}' if error else ""
    return event("python_execute_file", {"path": path}, {"script": path, "exit_code": 1 if error else 0, "stdout": "" if error else printed, "stderr": trace}, passed=not error)


def looked(code="print(1)", error=""):
    return event("python_execute_code", {"code": code}, {"exit_code": 1 if error else 0, "stdout": "1", "stderr": error}, passed=not error)


def step(tool, **arguments):
    return PlanStep(tool, tool, arguments, {"type": "tool_success"}, 0)


# ------------------------------------------------------------------------------------------------ what is known, what is worth running
def test_a_file_changed_since_it_was_read_can_be_read_again():
    first = [read("work/t/timing.py", OLD), read(TEST, "assert 1"), event("list_folder", {"path": "work/t"}, {"path": "work/t"})]
    keys = {name: repair.step_key(tool, {"path": path}) for name, tool, path in (("timing", "read_editable_file", "work/t/timing.py"), ("test", "read_editable_file", TEST), ("folder", "list_folder", "work/t"))}
    assert repair.known(first) == set(keys.values())
    after = [*first, saved("D:/AI/work/t/timing.py", NEW)]
    assert keys["timing"] not in repair.known(after) and keys["test"] in repair.known(after)
    assert keys["folder"] not in repair.known(after)                                          # a listing may show a new file
    assert keys["timing"] in repair.known([*after, read("work/t/timing.py", NEW)])
    assert repair.step_key("python_execute_file", {"path": TEST}) in repair.known([*after, ran()])
    assert repair.step_key("python_execute_file", {"path": TEST}) not in repair.known([ran(), saved("work/t/timing.py", NEW)])


def test_a_file_a_program_has_changed_is_not_known_either(tmp_path):
    place = tmp_path / "timing.py"
    place.write_bytes(OLD.encode())
    was = read(str(place), OLD)
    key = repair.step_key("read_editable_file", {"path": str(place)})
    assert key in repair.known([was, looked()])
    place.write_bytes(NEW.encode())
    assert key not in repair.known([was, looked()])


def test_a_run_that_can_only_fail_again_is_left_out_of_the_plan():
    again, edit = step("python_execute_file", path=TEST), step("edit_file", path="work/t/timing.py")
    failed = [saved("work/t/timing.py", NEW), ran("AssertionError")]
    assert repair.worth_running([again], failed) == []
    assert repair.worth_running([edit, again], failed) == [edit, again]                      # changed first: that is the point of it
    assert repair.worth_running([again], [*failed, saved("work/t/timing.py", OLD)]) == [again]
    assert repair.worth_running([again], [ran()]) == [again] and repair.worth_running([step("python_execute_file", path="work/t/b.py")], failed)


# ------------------------------------------------------------------------------------------------ what still stands as failed
def test_a_failed_test_stands_until_that_test_passes():
    failed = ran("AssertionError")
    assert repair.standing([failed]) is failed
    assert repair.standing([failed, looked()]) is failed                                     # a program that looks into it is not the test
    assert repair.standing([failed, looked("x", "NameError: x")]) is failed
    assert repair.standing([failed, saved("work/t/timing.py", NEW), ran()]) is None
    assert repair.standing([looked("x", "NameError: x")]) and repair.standing([looked("x", "NameError: x"), looked()]) is None
    other = ran("SystemExit: 2", "work/t/timing.py")
    assert repair.standing([other, ran()]) is other and repair.standing([other, ran()], "make test_plan.py pass") is None
    both = "make test_plan.py and test_two.py pass"
    second = ran("AssertionError", "work/t/test_two.py")
    assert repair.standing([second, ran()], both) is second


def test_what_failed_is_known_by_its_error_not_by_its_line_numbers():
    one, two = repair.last_failure([ran("AssertionError: 11")]), repair.last_failure([ran("AssertionError: 11".replace("11", "12"))])
    assert one.program == "test_plan.py" and one.said == "assert summary() == 12 AssertionError: 11" and two.said != one.said
    moved = ran("AssertionError: 11")
    moved["result"]["output"]["stderr"] = moved["result"]["output"]["stderr"].replace("line 8", "line 9")
    assert repair.last_failure([moved]).said == one.said


def test_a_correction_that_leaves_the_error_as_it_was_is_counted():
    edit, same = saved("work/t/timing.py", NEW), ran("AssertionError: 11")
    assert repair.in_vain([same]) == 0 and repair.in_vain([same, ran("AssertionError: 11")]) == 0       # nothing was corrected in between
    assert repair.in_vain([same, edit, ran("AssertionError: 11")]) == 1
    assert repair.in_vain([same, edit, ran("AssertionError: 11"), looked(), edit, ran("AssertionError: 11")]) == 2
    assert repair.in_vain([same, edit, ran("AssertionError: 11"), edit, ran("TypeError")]) == 0         # another error: it moves


@pytest.mark.parametrize(("goal", "mend"), [
    (GOAL, True), ("fix work/t/calc.py so that test_calc.py passes", True), ("In work/t, make test_plan.py pass.", True), ("Work in work/t until test_plan.py passes", True),
    ("Run work/t/test_plan.py and tell me the result.", False), ("does work/t/test_plan.py pass?", False), ("In work/w2, why does test_plan.py fail?", False),
    ("run python tools/box.py and show me the output", False),
])
def test_only_what_was_to_be_changed_is_mended(goal, mend):
    """"Run test_plan.py and tell me the result" had the next plan told to change the owner's code until it passed."""
    assert repair.may_mend(goal, [ran("AssertionError")]) is mend
    assert repair.may_mend("write a program that counts words, with tests, and run them", [event("write_file", {"path": "output/code/w.py", "content": ""}, {"path": "output/code/w.py"}), ran("AssertionError")])


def test_the_next_plan_gets_the_error_and_the_changed_files_as_they_are(tmp_path):
    place = tmp_path / "timing.py"
    place.write_text(NEW, encoding="utf-8", newline="\n")
    history = [read(str(place), OLD), saved(str(place), NEW), ran("AssertionError: 11")]
    told = repair.to_mend(history, GOAL)
    assert told["last_run_failed"]["program"] == "test_plan.py" and told["last_run_failed"]["error"].endswith("AssertionError: 11")
    assert told["files_as_they_are_now"] == [{"path": str(place), "sha256": hashlib.sha256(NEW.encode()).hexdigest(), "text": NEW}]
    assert "Reading it again first is not needed" in told["still_to_do"] and "what it expects is right" in told["still_to_do"]
    assert "another one than you thought" not in told["still_to_do"]
    assert "another one than you thought" in repair.to_mend([*history, saved(str(place), NEW), ran("AssertionError: 11")], GOAL)["still_to_do"]
    wrote_the_test = [event("write_file", {"path": TEST, "content": "assert 0"}, {"path": TEST}), ran("AssertionError")]
    assert "what it expects is right" not in repair.to_mend(wrote_the_test, GOAL)["still_to_do"]
    assert repair.to_mend([ran()], GOAL) == {} and repair.to_mend([], GOAL) == {}
    long = tmp_path / "long.py"
    long.write_text("x = 1\n" * 4000, encoding="utf-8")
    files = repair.files_now([*history, saved(str(long), "x")])
    assert files[0]["text"] == NEW and files[1]["text"] is None and "read the part" in files[1]["note"] and repair.places_now([*history, saved(str(long), "x")]) == {str(place).casefold()}


def test_a_python_file_that_does_not_compile_is_sent_back_before_it_is_saved():
    plan = {"steps": [{"tool": "save_edited_file", "arguments": {"path": "work/t/report.py", "content": "print(f\"{max(1, 2}\")\n"}}]}
    assert uncompilable_code(plan).startswith("step 1: SyntaxError") and uncompilable_code(plan, files=False) == ""
    plan["steps"][0]["arguments"] = {"path": "work/t/notes.md", "content": "def ("}
    assert uncompilable_code(plan) == ""


# ------------------------------------------------------------------------------------------------ the report
def history_of(*last):
    return [read("work/t/timing.py", OLD), saved("work/t/timing.py", NEW), *last]


def test_the_report_is_written_from_the_lines_that_changed():
    said = work_report.record(history_of(ran("AssertionError: 11"), saved("work/t/timing.py", NEW.replace("return days", "return max(days, not_before)")), ran()), "Steps:\n1. Read timing.py")
    assert said.startswith("Steps:\n1. Read timing.py\n\nWhat changed:\n\ntiming.py:\n- def starts(days):\n-     return days\n+ def starts(days, not_before=None):\n+     return max(days, not_before)")
    assert said.endswith("The last run: test_plan.py PASSED: all tests passed")
    failed = work_report.record(history_of(ran("AssertionError: 11")))
    assert failed.endswith("The last run: test_plan.py FAILED: AssertionError: 11 (line 8: assert summary() == 12)")


def test_an_edit_of_a_part_shows_that_part():
    edit = event("edit_file", {"path": "work/t/timing.py", "old_text": "return days", "new_text": "return days + 1"}, {"path": "work/t/timing.py"})
    known = work_report.changes([read("work/t/timing.py", OLD), edit])
    assert known == [work_report.Change("timing.py", OLD, OLD.replace("return days", "return days + 1"))]
    assert work_report.changes([edit]) == [work_report.Change("timing.py", "return days", "return days + 1")]
    new = event("write_file", {"path": "output/code/a.py", "content": "print(1)\n"}, {"path": "output/code/a.py"})
    assert work_report.shown(work_report.changes([new])[0]) == "a.py (written):\n+ print(1)"
    assert work_report.of_code([new]) and not work_report.of_code([event("write_file", {"path": "a.txt", "content": "hi"}, {"path": "a.txt"})]) and not work_report.of_code([ran()])


@pytest.mark.parametrize("text", [
    "I added not_before to starts(). After saving, I ran test_plan.py again and it passed — all assertions succeeded.",
    "I added not_before to starts(). The test passes.", "I added not_before to starts(). Everything now works correctly.",
])
def test_a_run_that_failed_is_never_said_to_have_passed(text):
    run = work_report.last_run(history_of(ran("AssertionError: 11")))
    assert work_report.held_to_the_run(text, run) == "I added not_before to starts().\n\ntest_plan.py still fails: AssertionError: 11 (line 8: assert summary() == 12)."


@pytest.mark.parametrize("text", [
    "I added not_before to starts(), but test_plan.py still fails with AssertionError: 11.", "The test did not pass: it fails on line 8.",
    "I changed timing.py so that the test would pass, but it still fails: 11 is not 12.",
])
def test_an_honest_report_of_a_failure_stays_as_it_is(text):
    assert work_report.held_to_the_run(text, work_report.last_run(history_of(ran("AssertionError: 11")))) == text


def test_a_failure_that_was_left_out_is_added():
    run = work_report.last_run(history_of(ran("AssertionError: 11")))
    assert work_report.held_to_the_run("I added an optional argument to starts().", run).endswith("\n\ntest_plan.py still fails: AssertionError: 11 (line 8: assert summary() == 12).")
    passed = work_report.last_run(history_of(ran("AssertionError: 11"), saved("work/t/timing.py", NEW), ran()))
    good = "The test failed first with an AssertionError. I added the argument, and test_plan.py then passed: all tests passed."
    assert work_report.held_to_the_run(good, passed) == good
    assert work_report.held_to_the_run("I added the argument. test_plan.py still fails.", passed) == "I added the argument. test_plan.py ran without an error and printed “all tests passed”."
    assert work_report.held_to_the_run("I tidied the file.", None) == "I tidied the file."


@pytest.mark.parametrize("reply", [
    "", "I'll start by exploring the repository structure to understand what we're working with.\n\n<tool_calls>\n<tool>\n<tool_name>mcp__local__bash</tool_name>\n<command>find /home</command>\n</tool>\n</tool_calls>",
    "I'll start by exploring.\n\n<use_mcp_tool>\n<server_name>files</server_name>\n<tool_name>list</tool_name>\n</use_mcp_tool>",
])
def test_no_reply_or_a_made_up_tool_call_gives_way_to_the_record(reply):
    said = work_report.told(GOAL, history_of(ran()), lambda rules, material: reply)
    assert said == "I changed timing.py: 1 new line in place of 1.\ntest_plan.py ran without an error and printed “all tests passed”."


@pytest.mark.parametrize(("text", "denies"), [
    ("No changes were needed. The code already works.", True), ("I ran test_plan.py and it already passed.", True), ("The test was already passing, so I didn't need to change anything.", True),
    ("I added not_before to starts(). I did not change test_plan.py.", False), ("starts() now takes not_before; I didn't touch test_plan.py.", False), ("I did not change test_plan.py.", False),
    ("I did not change timing.py.", True), ("I added the argument and the test passes.", False),
])
def test_what_was_left_alone_is_no_denial_of_what_was_changed(text, denies):
    assert work_report.denies_the_change(text, history_of(ran())) is denies
    assert not work_report.denies_the_change(text, [ran()])


@pytest.mark.parametrize(("text", "goes_on"), [
    ("yes", True), ("Yes please", True), ("go on", True), ("keep going", True), ("yes, keep working on it", True), ("ok try again", True), ("please continue", True), ("fix it", True),
    ("no", False), ("what does the test check?", False), ("yes but use a list instead", False), ("continue arabic", False), ("", True),
])
def test_a_yes_goes_on_with_the_work(text, goes_on):
    assert bool(text.strip() and work_report.GO_ON.match(text)) is (goes_on and bool(text))


def test_the_reply_asks_whether_to_go_on_and_a_yes_does(tmp_path):
    from app.intent.models import IntentKind, RequestIntent
    from tests.test_assistant_service import runtime

    rt = runtime(tmp_path)
    rt.proactive_mode = "SUGGEST"
    rt.model = SimpleNamespace(name="brain", generate=lambda messages, **kwargs: SimpleNamespace(content="I added not_before to starts(). The test passes now."))
    outcome = SimpleNamespace(complete=False, cancelled=False, needs_user_input=False, history=history_of(ran("AssertionError: 11")), reason="", summary="", goal=GOAL)
    said = rt.assistant._outcome_response(RequestIntent(IntentKind.ACTION, .95, GOAL, True, False, True, entities={"local_work": True}), outcome)
    assert said == "I added not_before to starts().\n\ntest_plan.py still fails: AssertionError: 11 (line 8: assert summary() == 12). Shall I keep working on it?"
    assert rt.session.pending_offer == {"kind": "again", "asked": GOAL}


@pytest.mark.parametrize(("answer", "goes_on"), [("yes", True), ("Yes please, keep going", True), ("no", False)])
def test_a_yes_runs_the_same_request_again(tmp_path, answer, goes_on):
    from tests.test_assistant_service import runtime

    rt = runtime(tmp_path)
    rt.session.pending_offer = {"kind": "again", "asked": GOAL}
    rt.assistant.handle(answer)
    assert ([goal for goal, _ in rt.manager.calls] == [GOAL]) is goes_on and rt.session.pending_offer is None


def test_after_a_failed_step_the_brain_reads_only_what_is_new(tmp_path):
    """A failed step was told as another goal: other tools, another beginning, and 7,000 to 11,000 tokens read again each time (sealed exam, 28 December 2026)."""
    import json
    import os

    from app.agent.core import Agent
    from app.agent.executor import Executor
    from app.agent.planner import Planner
    from app.agent.verifier import Verifier
    from app.memory.database import MemoryDatabase
    from app.models.base import ModelProvider, ModelResponse
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    class Brain(ModelProvider):
        name = model = "stand-in"

        def __init__(self):
            self.prompts = []
            test = {"description": "Run the test.", "tool": "python_execute_file", "arguments": {"path": "swe/t/test_x.py"}, "expected": {"type": "exit_code_zero"}, "max_retries": 0}
            look = {"description": "Read x.py.", "tool": "read_file", "arguments": {"path": "swe/t/x.py"}, "expected": {"type": "tool_success"}, "max_retries": 0}
            edit = {"description": "Correct it.", "tool": "edit_file", "arguments": {"path": "swe/t/x.py"}, "expected": {"type": "tool_success"}, "max_retries": 0}
            self.plans = [{"steps": [look], "continue_after": True}, {"steps": [edit, test], "continue_after": False}, {"steps": [{**edit, "arguments": {"path": "swe/t/x.py", "old_text": "return 0"}}], "continue_after": False}]

        def list_models(self):
            return [self.model]

        def generate(self, messages, **_more):
            self.prompts.append(str(messages[-1].content))
            return ModelResponse(json.dumps(self.plans.pop(0) if self.plans else {"steps": []}), self.model, self.name)

    (tmp_path / "swe" / "t").mkdir(parents=True)
    for name in ("x.py", "test_x.py"):
        (tmp_path / "swe" / "t" / name).write_text("# the project's own file\n", encoding="utf-8")
    registry, codes = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path)), iter([0, 0])

    def edit_file(path, old_text=""):
        if not old_text:
            raise ValueError("old_text occurs 0 times in x.py, not 1: copy old_text exactly as the file reads; no changes made.")
        return {"path": path}

    anything = {"type": "object", "properties": {"path": {"type": "string"}}, "additionalProperties": True}
    for name, handler in (("read_file", lambda path: {"path": path, "content": "def total(rows): return 0  # " + "x" * 900}), ("edit_file", edit_file),
                          ("python_execute_file", lambda path: {"exit_code": next(codes), "stdout": "ok", "stderr": ""})):
        registry.register(name, name, anything, "low", "python_project", handler)
    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    brain = Brain()
    outcome = Agent(Planner(registry, brain), Executor(registry), Verifier(), memory).run("The test swe/t/test_x.py is failing. Fix swe/t/x.py and run the test again.")
    assert outcome.complete and [event["tool"] for event in outcome.history] == ["read_file", "edit_file", "edit_file", "python_execute_file"]
    second, third = brain.prompts[1:3]
    assert '"after_a_failed_step"' in third and "old_text occurs 0 times" in third.split('"after_a_failed_step"')[1] and '"after_a_failed_step"' not in second
    context = AgentContext("Fix swe/t/x.py", {}, fixes=[{"text": "When edit_file failed before, this worked: read_editable_file"}])
    brain.plans = [{"steps": [{"description": "Read x.py.", "tool": "read_file", "arguments": {"path": "swe/t/x.py"}, "expected": {"type": "tool_success"}, "max_retries": 0}]}]
    Planner(registry, brain).replan("Fix swe/t/x.py", PlanStep("Correct it.", "edit_file", {"path": "swe/t/x.py"}, {}, 0), "old_text occurs 0 times", context)
    assert "this worked: read_editable_file" in brain.prompts[-1].split('"after_a_failed_step"')[1]                     # what helped before stands beside the error
    kept = os.path.commonprefix([second, third])
    assert '"available_tools"' in kept and '"task_history_untrusted"' in kept and "def total(rows)" in kept                # up to the steps that had run before
