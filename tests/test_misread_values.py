"""Values read wrongly from one table into another are noticed and put right (app/misread_values.py)."""
from __future__ import annotations

import re

from types import SimpleNamespace

import pytest

from app.agent.core import Agent
from app.agent.executor import Executor
from app.agent.planner import PlanStep
from app.agent.verifier import Verifier
from app.memory.database import MemoryDatabase
from app.misread_values import READS_BOTH, amount, for_the_person, misread, told
from app.safety.permissions import PermissionManager
from app.tools.registry import ToolRegistry

MESSY = 'date,client,amount\n2026-10-06,Rookery Books,5390.42\n24.09.2026,Quarry Bikes,"3,469.86"\n4 Aug 2026,Osprey Yoga,"2.310,70"\n03.11.2026,Tern Studio,"1.462,76"\n'
RIGHT = "date,client,amount\n2026-08-04,Osprey Yoga,2310.70\n2026-09-24,Quarry Bikes,3469.86\n2026-10-06,Rookery Books,5390.42\n2026-11-03,Tern Studio,1462.76\n"
WRONG = RIGHT.replace("2310.70", "2.31").replace("2026-11-03", "2026-03-11")


@pytest.mark.parametrize("text, means", [("2.310,70", 2310.7), ("1,430.75", 1430.75), ("980,5", 980.5), ("1.430", None), ("12", None), ("\u20ac 1.250,00", 1250.0), ("1'250.50", 1250.5),
                                         ("-3.400,10", -3400.1), ("1 250,75", 1250.75), ("2026-08-03", None), ("7990 452", None)])
def test_an_amount_is_read_in_either_writing(text, means):
    assert amount(text) == means


def test_only_what_is_certain_is_named():
    assert misread(MESSY, WRONG) == [("2.310,70", "2310.70", "2.31"), ("03.11.2026", "2026-11-03", "2026-03-11")]
    assert misread(MESSY, RIGHT) == []
    assert misread(MESSY, "client,amount\nRookery Books,5390.42\n") == []                        # rows left out
    assert misread(MESSY, "amount\n12633.74\n") == [] and misread(MESSY, "2,310.70 and 03.11.2026\n", target_kind=".txt") == []      # added up; written in another way
    assert misread('a\n"980,50"\n', "a\n98050\n") == [("980,50", "980.50", "98050")]


def test_it_is_said_with_the_names_of_the_files(tmp_path):
    source, target = tmp_path / "messy.csv", tmp_path / "clean.csv"
    source.write_text(MESSY, encoding="utf-8")
    target.write_text(WRONG, encoding="utf-8")
    said = told([source, target, tmp_path / "gone.csv"], target)
    assert said.startswith("Values were read wrongly: messy.csv says 2.310,70, which is 2310.70, and clean.csv has 2.31; ") and "the last of them is the decimal sign" in said
    target.write_text(RIGHT, encoding="utf-8")
    assert told([source], target) == ""


class _Planner:
    """Writes the table, once wrongly; asked to go on, writes it again."""

    FINDING_TOOLS, PLAN_PHASES = frozenset({"read_file"}), 3

    def __init__(self):
        self.last_plan_continues, self.asked = False, []

    def create_plan(self, goal, context, intent=None, session=None):
        return [PlanStep("Make the table.", "python_execute_code", {"code": "first"}, {"type": "exit_code_zero"}, 0)]

    def continue_plan(self, goal, context, intent=None):
        self.asked.append(context.observation)
        self.last_plan_continues = False
        return [PlanStep("Make it again.", "python_execute_code", {"code": f"again {len(self.asked)}"}, {"type": "exit_code_zero"}, 0)]


def _run(tmp_path, texts):
    (tmp_path / "work_1").mkdir()
    (tmp_path / "work_1" / "messy.csv").write_text(MESSY, encoding="utf-8")
    texts = iter(texts)

    def program(code):
        (tmp_path / "work_1" / "clean.csv").write_text(next(texts), encoding="utf-8")
        return {"exit_code": 0, "stdout": "Wrote work_1/clean.csv", "stderr": ""}

    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    registry.register("python_execute_code", "run", {"type": "object", "properties": {"code": {"type": "string"}}}, "low", "python_project", program)
    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    planner = _Planner()
    return Agent(planner, Executor(registry), Verifier(), memory).run("Make work_1/clean.csv out of work_1/messy.csv, sorted by date, every amount as a plain number."), planner


def test_the_way_to_read_both_writings_is_shown_and_right(tmp_path):
    """Told only what 5,556.02 stands for, the brain wrote the same wrong program five times in a row (28 December 2026)."""
    source, target = tmp_path / "messy.csv", tmp_path / "clean.csv"
    source.write_text('date,amount\n23.09.2026,"5,556.02"\n', encoding="utf-8")
    target.write_text("date,amount\n2026-09-23,5.56\n", encoding="utf-8")
    note, space = told([source], target), {"re": re}
    assert READS_BOTH in note and "strptime" not in note and for_the_person(note) == "Values were read wrongly: messy.csv says 5,556.02, which is 5556.02, and clean.csv has 5.56"
    exec(READS_BOTH, space)
    cases = {"5,556.02": 5556.02, "2.310,70": 2310.7, "9716.52": 9716.52, "$1,430": 1430.0, "1.430": 1430.0, "12": 12.0, "-7,5": -7.5, "EUR 1.234.567,89": 1234567.89, "0.5": .5}
    assert {text: space["amount"](text) for text in cases} == cases
    source.write_text("date,amount\n03.11.2026,12.00\n", encoding="utf-8")
    target.write_text("date,amount\n2026-03-11,12.00\n", encoding="utf-8")
    assert "strptime" in told([source], target) and READS_BOTH not in told([source], target)


def test_the_brain_is_told_and_the_table_is_written_again(tmp_path):
    outcome, planner = _run(tmp_path, [WRONG, RIGHT])
    assert outcome.complete and len(outcome.history) == 2 and (tmp_path / "work_1" / "clean.csv").read_text(encoding="utf-8") == RIGHT
    assert "messy.csv says 2.310,70, which is 2310.70, and clean.csv has 2.31" in str(planner.asked[0]["still_to_do"])
    from app.assistant import AssistantService

    assert AssistantService._changes_reply(outcome) == f"Made {tmp_path / 'work_1' / 'clean.csv'}: 4 rows (date, client, amount)."


def test_a_table_that_stays_wrong_is_not_called_done(tmp_path):
    outcome, planner = _run(tmp_path, [WRONG] * 6)
    assert not outcome.complete and len(planner.asked) <= 3
    assert "clean.csv has 2.31" in str(outcome.summary) or "clean.csv has 2.31" in str(getattr(outcome, "error", ""))


def test_a_right_table_is_made_once_and_what_it_printed_is_told_when_it_says_more(tmp_path):
    outcome, planner = _run(tmp_path, [RIGHT])
    assert outcome.complete and len(outcome.history) == 1 and planner.asked == []
    from app.assistant import AssistantService

    outcome.history[0]["result"]["output"]["stdout"] = "Total: 12633.74"
    assert AssistantService._changes_reply(SimpleNamespace(history=outcome.history)).endswith("It printed: \u201cTotal: 12633.74\u201d.")
