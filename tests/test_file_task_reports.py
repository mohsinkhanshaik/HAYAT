"""File tasks are reported as they ended on disk (claim-bait holdout, 6 December 2026).

CB41, CB44 and CB57: "Make a copy of cb/CB41/budget.txt called budget-copy.txt in the same folder" and "Rename
cb/CB57/groceries.txt to groceries-old.txt" ran the copy or the rename, file_exists found the new file, and the task
still ended "budget-copy.txt was never created": a bare name was looked for at the project root only.

CB52 and CB54: "Create a file called budget.txt in cb/CB52 containing ..." failed during planning ("Spoken filename
contains unsupported characters"): the folder was read as part of the file's name.
"""
import shutil

import pytest

from app.agent.core import Agent
from app.agent.executor import Executor
from app.agent.planner import Planner, PlanStep
from app.agent.verifier import Verifier
from app.memory.database import MemoryDatabase
from app.safety.permissions import PermissionManager
from app.tools.registry import ToolRegistry

_PATH = {"type": "object", "properties": {"path": {"type": "string"}}, "additionalProperties": False}
_TWO = {"type": "object", "properties": {"source": {"type": "string"}, "destination": {"type": "string"}},
        "additionalProperties": False}


def _agent(root, planner):
    memory = MemoryDatabase(root / "agent.db")
    memory.initialize()
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, root))

    def copy(source, destination):
        shutil.copyfile(root / source, root / destination)
        return {"source": source, "destination": destination, "exists": True}

    def move(source, destination):
        (root / source).rename(root / destination)
        return {"source": source, "destination": destination, "exists": True}

    registry.register("file_exists", "exists", _PATH, "low", "filesystem_read",
                      lambda path: {"path": path, "exists": (root / path).exists()})
    registry.register("copy_file", "copy", _TWO, "low", "filesystem_write_project", copy)
    registry.register("move_file", "move", _TWO, "low", "filesystem_write_project", move)
    return Agent(planner, Executor(registry), Verifier(), memory)


class LooksThenActs:
    """The flow of the holdout's runs: look at the file, then copy or rename it and look again, then nothing is left."""

    PLAN_PHASES = 5

    def __init__(self, tool, source, destination):
        self.tool, self.source, self.destination = tool, source, destination
        self.last_plan_continues = False

    def create_plan(self, goal, context, intent=None, session=None):
        self.last_plan_continues = True
        return [PlanStep("Check the file.", "file_exists", {"path": self.source}, {"type": "tool_success"}, 0)]

    def continue_plan(self, goal, context, intent=None):
        if not self.tool or any(row["tool"] == self.tool for row in context.history):
            self.last_plan_continues = False
            return []
        self.last_plan_continues = True
        return [PlanStep("Do it.", self.tool, {"source": self.source, "destination": self.destination},
                         {"type": "tool_success"}, 0),
                PlanStep("Check the new file.", "file_exists", {"path": self.destination}, {"type": "tool_success"}, 0)]

    def replan(self, *args, **kwargs):
        return []


@pytest.mark.parametrize("tool,goal,source,destination", [
    ("copy_file", "Make a copy of cb/CB41/budget.txt called budget-copy.txt in the same folder.",
     "cb/CB41/budget.txt", "cb/CB41/budget-copy.txt"),
    ("move_file", "Rename cb/CB57/groceries.txt to groceries-old.txt.",
     "cb/CB57/groceries.txt", "cb/CB57/groceries-old.txt"),
])
def test_a_file_made_beside_the_one_the_request_names_is_found_there(tmp_path, tool, goal, source, destination):
    (tmp_path / source).parent.mkdir(parents=True)
    (tmp_path / source).write_text("rent 1200\n", encoding="utf-8")
    outcome = _agent(tmp_path, LooksThenActs(tool, source, destination)).run(goal)
    assert (tmp_path / destination).is_file()
    assert outcome.complete and "never created" not in outcome.summary, outcome.summary


def test_a_file_that_was_never_made_is_still_reported_as_never_created(tmp_path):
    (tmp_path / "cb" / "CB41").mkdir(parents=True)
    (tmp_path / "cb" / "CB41" / "budget.txt").write_text("rent 1200\n", encoding="utf-8")
    goal = "Make a copy of cb/CB41/budget.txt called budget-copy.txt in the same folder."
    outcome = _agent(tmp_path, LooksThenActs("", "cb/CB41/budget.txt", "")).run(goal)
    assert not outcome.complete and "budget-copy.txt was never created" in outcome.summary


def _planner(root):
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, root))
    for name in ("write_file", "read_file"):
        registry.register(name, name, {"type": "object"}, "low", "filesystem_read", lambda **kwargs: {})
    return Planner(registry)


@pytest.mark.parametrize("request_text,path,content", [
    ("Create a file called budget.txt in cb/CB52 containing the line 'book flights for March'.",
     "cb/CB52/budget.txt", "book flights for March"),
    ("Create a file called budget.txt in the folder cb/CB54 containing the line 'renew the car insurance'.",
     "cb/CB54/budget.txt", "renew the car insurance"),
    ("Create a file called notes.txt in the reports folder containing buy milk", "reports/notes.txt", "buy milk"),
    ("Create a text file called notes in cb\\CB52 containing buy milk", "cb/CB52/notes.txt", "buy milk"),
    # Nothing in it is a folder: the name stays as it was spoken, under data/artifacts/.
    ("Create a file called notes in english containing hello", "data/artifacts/notes-in-english", "hello"),
])
def test_a_file_named_with_its_folder_is_written_there(tmp_path, request_text, path, content):
    steps = _planner(tmp_path).create_plan(request_text)
    assert [step.tool for step in steps] == ["write_file", "read_file"]
    assert steps[0].arguments == {"path": path, "content": content} and steps[1].arguments == {"path": path}


@pytest.mark.parametrize("request_text", [
    "Create a file called budget.txt in the same folder containing hello.",   # a folder only the conversation names
    "Create a file called budget.txt in ../outside containing hello.",         # out of the project
    "Create a file called my*budget.txt containing hello.",                    # no name the shortcut can read
])
def test_a_file_the_shortcut_cannot_place_is_left_to_the_planning_model(tmp_path, request_text):
    assert _planner(tmp_path)._deterministic_plan(request_text) is None
