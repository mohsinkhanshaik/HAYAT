"""Instructions about a named file reach the file work, questions stay questions, and a change asked for is made
(9 and 10 December 2026).

"Set the port in conf/app.json to 81" went to conversation and "Double every price in data/prices.csv" to web research;
"read lease.pdf and tell me what happens when I move out" was taken for moving files; "read shifts.py, find the bug and
fix it" ran the program once to show the bug and ended there, with nothing fixed.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.intent.local_files import asks_for_change, asks_to_alter, files_to_read, local_file_request, local_work_request
from app.intent.router import IntentRouter


def _kind(text):
    work = local_work_request(text)
    return "" if not work else "reads" if work.get("read_only") else "changes"


@pytest.mark.parametrize("text", [
    "Set the port in conf/app.json to 81", "Double every price in data/prices.csv", "Raise all prices in data/prices.csv by 10%",
    "Correct the spelling mistakes in docs/letter.md", "Clear docs/a.txt", "Rewrite docs/a.md in plain English", "Mark task 3 as done in notes/todo.md",
    "Can you tidy up docs/a.md", "Restore docs/a.txt", "if there is a docs/q9.txt, delete it", "Does docs/a.md have typos? If so, fix them",
    "How many words are in rt/a1.txt and write the number to rt/b.txt", "Why don't you fix docs/a.md", "When you're done, delete docs/a.txt",
])
def test_an_instruction_about_a_named_file_is_file_work_that_changes_it(text):
    assert _kind(text) == "changes" and asks_for_change(text)
    assert IntentRouter().route(text).classification_source == "local_work"


@pytest.mark.parametrize("text", [
    "Read long/lease.pdf and tell me what happens with the deposit when I move out.", "What does notes/plan.md say about the move?",
    "In docs/a.md, what did they change?", "What did the update in docs/a.md change?", "How do I delete the third line of docs/a.txt?",
    "Translate docs/letter.md into French", "Proofread docs/letter.md", "Review docs/a.md and tell me what to improve", "Explain notes.md",
    "Sum the amounts in data/a.csv", "What would you change in docs/a.md?", "don't change docs/a.md, just tell me what's in it",
])
def test_a_question_about_a_named_file_only_reads_it(text):
    assert _kind(text) == "reads" and not asks_for_change(text) and files_to_read(text)


@pytest.mark.parametrize("text", [
    "Explain what a config.yaml is", "What is a package.json?", "Translate this to German: The file docs/a.md is ready.",
    "Restore my networking contacts from C:/Users/me/contacts-export.json", r"reverse engineer D:\apps\thing.exe",
    r"Disable-PnpDevice -InstanceId USB\VID_1234", "Compare Python and/or Java for beginners", "Describe photos/cat.png",
])
def test_what_only_mentions_a_file_is_left_alone(text):
    assert _kind(text) == ""


@pytest.mark.parametrize("text", ["Remind me to sign docs/contract.docx tomorrow", "Remind me at 5 to review docs/a.md"])
def test_a_reminder_about_a_file_is_a_reminder(text):
    assert IntentRouter().route(text).classification_source == "reminders"


def test_code_is_explained_from_the_file_and_a_bug_is_looked_into():
    assert files_to_read("How does app/voice/tts.py work?") == ["app/voice/tts.py"]
    assert files_to_read("Why does src/v2/parser.py crash on empty lines?") == []
    assert local_work_request("Why does src/v2/parser.py crash on empty lines?")["coding"]
    # "But don't fix it" is a question, never a plain read that pastes the file.
    assert local_file_request("Read tools/box.py and tell me why total() crashes, but don't fix it")["file_operation"] == "read"


def test_whether_a_file_should_be_different_afterwards():
    for text in ("Read calc.py, find the bug and fix it", "Fix the typo in docs/a.md and tell me what you changed", "Remove the duplicates from data/a.csv"):
        assert asks_to_alter(text), text
    for text in ("Run scripts/a.py", "Summarise docs/a.md and write it to docs/b.md", "How would you fix src/v2/a.py?", "Update me on docs/a.md",
                 "Remove the duplicates from data/a.csv and tell me how many rows are left"):
        assert not asks_to_alter(text), text


# ---------------------------------------------------------------- the task ends when the file has changed
GOAL = "Read calc.py, find the bug and fix it"


class Plans:
    """Reads the file, then whatever the continuations say."""

    PLAN_PHASES = 3

    def __init__(self, *more, says=""):
        self.more, self.said, self.contexts = list(more), says, []
        self.last_plan_continues, self.last_direct_response = True, ""

    def create_plan(self, goal, context, *rest):
        from app.agent.planner import PlanStep

        return [PlanStep("Read it.", "read_editable_file", {"path": "calc.py"}, {"type": "tool_success"}, 0)]

    def continue_plan(self, goal, context, intent=None):
        self.contexts.append(context.observation)
        self.last_plan_continues = False
        self.last_direct_response = "" if self.more else self.said
        return self.more.pop(0) if self.more else []


def _run(tmp_path, *more, goal=GOAL, says=""):
    from app.agent.core import Agent
    from app.agent.executor import Executor
    from app.agent.planner import PlanStep
    from app.agent.verifier import Verifier
    from app.memory.database import MemoryDatabase
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    (tmp_path / "calc.py").write_text("def total(a, b):\n    return a - b\n", encoding="utf-8")
    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))

    def register(name, work, **names):
        registry.register(name, "A stand-in.", {"type": "object", "properties": {key: {"type": "string"} for key in names}, "required": list(names),
                                                "additionalProperties": False}, "low", "filesystem_read", work)

    register("read_editable_file", lambda path: {"path": path, "content": (tmp_path / path).read_text(encoding="utf-8")}, path=1)
    register("python_execute_code", lambda code: {"exit_code": 0, "stdout": "total(2, 1) = 1", "stderr": ""}, code=1)
    register("write_file", lambda path, content: {"path": path, "written": (tmp_path / path).write_text(content, encoding="utf-8")}, path=1, content=1)
    steps = {"run": PlanStep("Show the bug.", "python_execute_code", {"code": "print(total(2, 1))"}, {"type": "tool_success"}, 0),
             "fix": PlanStep("Fix it.", "write_file", {"path": "calc.py", "content": "def total(a, b):\n    return a + b\n"}, {"type": "tool_success"}, 0)}
    planner = Plans(*[[steps[name] for name in names] for names in more], says=says)
    agent = Agent(planner, Executor(registry), Verifier(), memory)
    agent.parallel_steps = False
    return agent.run(goal), planner, (tmp_path / "calc.py").read_text(encoding="utf-8")


def test_a_run_that_shows_the_bug_is_not_the_end_of_fixing_it(tmp_path):
    outcome, planner, code = _run(tmp_path, ["run"], ["fix"])
    assert outcome.complete and "a + b" in code and [event["tool"] for event in outcome.history][-1] == "write_file"
    assert "calc.py is exactly as before" in planner.contexts[1]["still_to_do"]


def test_a_change_never_made_is_said_with_the_reason(tmp_path):
    outcome, planner, code = _run(tmp_path, ["run"], says="total() subtracts on purpose; I found no bug.")
    assert not outcome.complete and "a - b" in code
    assert "calc.py was not changed: total() subtracts on purpose" in outcome.reason and len(planner.contexts) <= 4


def test_nothing_to_change_is_a_fine_end_when_he_left_it_open(tmp_path):
    outcome, _, code = _run(tmp_path, ["run"], goal="If there is a bug in calc.py, fix it", says="There is none.")
    assert outcome.complete and "a - b" in code


def test_whether_it_changed_is_read_off_the_file(tmp_path):
    from app.agent.core import Agent

    place = tmp_path / "calc.py"
    place.write_text("a", encoding="utf-8")
    agent = Agent.__new__(Agent)
    agent._outputs, agent._before = set(), {place: Agent._fingerprint(place)}
    ran = SimpleNamespace(history=[{"tool": "python_execute_code", "result": {"success": True}}])
    assert agent._unchanged(GOAL, ran) == ["calc.py"]
    place.write_text("b", encoding="utf-8")             # changed by the program itself
    assert agent._unchanged(GOAL, ran) == []
