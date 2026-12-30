"""What a program changes in a file the task had read is on the record (app/agent/core.py, app/work_report.py).

"report.py stops with an error. Find out why and make it work": a small program turned "19O" into 190, the report ran, and the reply said that no error had occurred and the file had perhaps
been fixed before (sealed exam, 28 December 2026). Nothing on the record said who had changed it.
"""
from __future__ import annotations

from app import work_report
from app.agent.core import Agent
from app.agent.executor import Executor
from app.agent.planner import PlanStep
from app.agent.verifier import Verifier
from app.assistant import AssistantService
from app.memory.database import MemoryDatabase
from app.safety.permissions import PermissionManager
from app.tools.registry import ToolRegistry

SALES = "day,sold\nTue,269\nWed,19O\nThu,126\n"


class _Planner:
    FINDING_TOOLS, PLAN_PHASES, last_plan_continues = frozenset({"read_file"}), 1, False

    def create_plan(self, goal, context, intent=None, session=None):
        return [PlanStep("Read the sales.", "read_file", {"path": "sales.csv"}, {"type": "tool_success"}, 0),
                PlanStep("Repair the figure.", "python_execute_code", {"code": "repair"}, {"type": "exit_code_zero"}, 0),
                PlanStep("Run the report.", "python_execute_file", {"path": "report.py"}, {"type": "exit_code_zero"}, 0)]


def _run(tmp_path, program):
    path = tmp_path / "sales.csv"
    path.write_text(SALES, encoding="utf-8")
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    text = {"type": "string"}
    registry.register("read_file", "read", {"type": "object", "properties": {"path": text}}, "low", "filesystem_read", lambda path: {"path": str(tmp_path / path), "content": (tmp_path / path).read_text(encoding="utf-8")})
    registry.register("python_execute_code", "run", {"type": "object", "properties": {"code": text}}, "low", "python_project", lambda code: (program(path), {"exit_code": 0, "stdout": "", "stderr": ""})[1])
    registry.register("python_execute_file", "run", {"type": "object", "properties": {"path": text}}, "low", "python_project", lambda path: {"path": path, "exit_code": 0, "stdout": "TOTAL 7322", "stderr": ""})
    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    return Agent(_Planner(), Executor(registry), Verifier(), memory).run("python report.py stops with an error. Find out why and make it work, then tell me the total.")


def test_a_repair_by_a_program_is_told(tmp_path):
    outcome = _run(tmp_path, lambda path: path.write_text(SALES.replace("19O", "190"), encoding="utf-8"))
    assert [event.get("changed") for event in outcome.history] == [None, [{"path": str(tmp_path / "sales.csv"), "before": "Wed,19O", "after": "Wed,190"}], None]
    steps = AssistantService._task_steps(outcome)
    assert "It changed sales.csv: \u201cWed,19O\u201d became \u201cWed,190\u201d" in steps and steps.index("It changed") < steps.index("TOTAL 7322")
    change, = work_report.changes(outcome.history)
    assert (change.name, change.before, change.after) == ("sales.csv", "Wed,19O", "Wed,190")
    assert "Changed sales.csv: \u201cWed,19O\u201d \u2192 \u201cWed,190\u201d." in AssistantService._changes_reply(outcome)


def test_a_program_that_only_looks_changes_nothing(tmp_path):
    outcome = _run(tmp_path, lambda path: path.read_text(encoding="utf-8"))
    assert all("changed" not in event for event in outcome.history) and work_report.changes(outcome.history) == [] and "It changed" not in AssistantService._task_steps(outcome)
