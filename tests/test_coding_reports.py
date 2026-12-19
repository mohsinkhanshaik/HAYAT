"""A file task that edits and runs code is reported from what happened, in order (round 2, 2026-12-09).

Master's SWE benchmark (2026-12-09): "fix the code in counting.py until the test passes, and tell me what you changed"
ran the test (it failed), edited counting.py, ran it again (it passed), and the reply said "I ran the test and it
already passed ... here's what I would change", and for matrix.py "No changes were needed." The writer had been shown
the file as first read and the last run, never the failure or the edit.
"""
from __future__ import annotations

from types import SimpleNamespace

OLD = "    return dict(Counter(text.split()))"
NEW = "    return dict(Counter(re.findall(r\"[a-z']+\", text.lower())))"


def _history():
    def step(tool, arguments, output, success=True):
        return {"tool": tool, "arguments": arguments, "result": {"success": success, "output": output},
                "verification": {"passed": success}}

    run = {"path": "swe/t08/test_counting.py"}
    return [
        step("read_editable_file", {"path": "swe/t08/counting.py"},
             {"path": "swe/t08/counting.py", "content": "from collections import Counter\n\ndef word_count(text):\n" + OLD}),
        step("python_execute_file", run, {"script": "swe/t08/test_counting.py", "exit_code": 1, "stdout": "",
                                          "stderr": "Traceback ...\nAssertionError"}),
        step("edit_file", {"path": "swe/t08/counting.py", "old_text": OLD, "new_text": NEW},
             {"path": "swe/t08/counting.py", "sha256": "f" * 64}),
        step("python_execute_file", run, {"script": "swe/t08/test_counting.py", "exit_code": 0,
                                          "stdout": "all tests passed", "stderr": ""}),
    ]


def _service(answer):
    from app.assistant import AssistantService

    prompts = []

    class Writer:
        def generate(self, messages, **kwargs):
            prompts.append(messages)
            return SimpleNamespace(content=answer)

    service = AssistantService.__new__(AssistantService)
    service.runtime = SimpleNamespace(model=Writer())
    return service, prompts


INTENT = SimpleNamespace(goal="In the folder swe/t08, fix the code in counting.py until the test passes, and tell me "
                              "what you changed.", entities={"local_work": True})


def test_the_writer_is_shown_every_step_in_order_with_the_failure_and_the_edit():
    from app.assistant import AssistantService

    steps = AssistantService._task_steps(SimpleNamespace(history=_history()))
    assert steps.splitlines() == [
        "1. Read counting.py (as it was before the edit below)",
        "2. Ran test_counting.py: exit code 1: Traceback ... AssertionError",
        f"3. Edited counting.py: replaced “{' '.join(OLD.split())}” with “{' '.join(NEW.split())}”",
        "4. Ran test_counting.py: exit code 0: all tests passed",
    ]
    told = ("The test failed first with an AssertionError. I changed word_count in counting.py to lowercase the text "
            "and count only words, and the test then passed: all tests passed.")
    service, prompts = _service(told)
    assert service._answer_from_observations(INTENT, SimpleNamespace(history=_history())) == told
    system, user = prompts[0][0]["content"], prompts[0][1]["content"]
    assert "Steps, in the order they ran:\n1. Read counting.py" in user and "what failed first" in system
    # A task that only read has no steps to list.
    assert AssistantService._task_steps(SimpleNamespace(history=_history()[:1])) == ""


def test_a_reply_that_denies_an_edit_that_happened_gives_way_to_the_record():
    for denial in ("I ran python swe/t08/test_counting.py and it already passed: all tests passed.",
                   "No changes were needed. The existing code already works.",
                   "The test was already passing, so I didn't need to change anything."):
        service, _ = _service(denial)
        reply = service._answer_from_observations(INTENT, SimpleNamespace(history=_history()))
        assert reply.startswith("Edited counting.py: “") and "exit code 0" in reply, denial
    # Without an edit in the record, "it already passed" may well be true.
    service, _ = _service("It already passed: all tests passed.")
    only_ran = [event for event in _history() if event["tool"] != "edit_file"]
    assert service._answer_from_observations(INTENT, SimpleNamespace(history=only_ran)).startswith("It already")


def test_a_code_fix_is_planned_for_every_input_the_requirement_covers(tmp_path):
    """Both of master's SWE misses passed the visible test and failed on inputs the requirement covers: an empty matrix
    and "Don't" (2026-12-09)."""
    from tests.test_derived_work import _prompt_rules
    from tests.test_local_work_2026_11_21 import _planner

    planner = _planner(tmp_path)
    fix = ("In the folder swe/t25, transpose() breaks on matrices that are not square. Run python "
           "swe/t25/test_matrix.py, fix the code in matrix.py until the test passes, and tell me what you changed.")
    rules, tools = _prompt_rules(planner, fix)
    assert "edit_file" in tools
    assert any("every input the stated requirement covers" in rule and "empty" in rule for rule in rules)
    rules, _ = _prompt_rules(planner, "Create rt/x/notes.txt containing hello")
    assert not any("every input the stated requirement covers" in rule for rule in rules)
