"""A file that is not where he says it is: said at once, with the closest name there (app/missing_file.py)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.intent.models import IntentKind
from app.missing_file import answered, check
from app.safety.permissions import PermissionManager
from app.tools.filesystem import FilesystemTools
from tests.test_save_reply import talking


@pytest.fixture
def files(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (tmp_path / "empty").mkdir()
    for name, text in (("q3_summary.txt", "a\nb\n"), ("march_invoices.txt", "x\n"), ("notes.md", "y\n")):
        (docs / name).write_text(text, encoding="utf-8")
    return FilesystemTools(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))


@pytest.mark.parametrize("text, name, near", [
    ("Copy q3_summery.txt from docs into backup and tell me how many lines it has.", "q3_summery.txt", "q3_summary.txt"),
    ("delete docs/nots.md", "nots.md", "notes.md"),
    ("Read docs/q3-summary.txt and summarise it", "q3-summary.txt", "q3_summary.txt"),
    ("summarise summary_q3.txt from the folder docs", "summary_q3.txt", "q3_summary.txt"),
    ("move march_invoices_final.txt from docs to old", "march_invoices_final.txt", "march_invoices.txt"),
])
def test_the_closest_name_there_is_offered(files, text, name, near):
    found = check(text, files)
    assert (found.name, found.near) == (name, (near,))
    assert found.sentence() == f"There's no {name} in docs. The closest name there is {near}. Is that the one you mean?"


def test_with_nothing_close_he_hears_what_is_there(files):
    assert check("how many lines are in docs/report.txt?", files).sentence() == (
        "There's no report.txt in docs. It holds march_invoices.txt, notes.md, q3_summary.txt. Which one do you mean?")
    assert "has no files in it" in check("read empty/a.txt", files).sentence()


@pytest.mark.parametrize("text", [
    "Copy q3_summary.txt from docs into backup",                                     # it is there
    "Create docs/new.txt containing hi, then copy docs/new.txt to docs/new2.txt",    # made first
    "Does docs/q9.txt exist?", "if there is a docs/q9.txt, delete it",               # that is the question
    "write a poem to docs/poem.txt",                                                 # an output
    "Read q3_summery.txt",                                                           # no folder named: searched for by name
    "read C:/Windows/nothere.txt", "fix the bug in other/parse.py",                  # not ours to look in, or no such folder
    "open https://example.com/docs/q9.txt",
])
def test_everything_else_is_left_to_the_tools(files, text):
    assert check(text, files) is None


def test_one_of_that_name_elsewhere_is_left_to_the_tools(files, tmp_path):
    (tmp_path / "old").mkdir()
    (tmp_path / "old" / "budget.csv").write_text("1\n", encoding="utf-8")
    assert check("read docs/budget.csv", files) is None


@pytest.mark.parametrize("said, runs", [
    ("yes", "copy q3_summary.txt from docs to old"), ("yep, that one", "copy q3_summary.txt from docs to old"),
    ("no, notes.md", "copy notes.md from docs to old"), ("no", ""), ("what's the weather?", ""),
])
def test_his_answer_runs_the_request_with_the_right_name(files, said, runs):
    offer = check("copy q3_summery.txt from docs to old", files).offer()
    assert answered(said, offer) == runs


class CopyPlanner:
    """The brain planning: copies the file the request names."""

    def __init__(self):
        self.goals = []

    def generate(self, messages, **kwargs):
        import json

        goal = json.loads(messages[-1].content)["goal"] if messages[-1].content.startswith("{") else ""
        self.goals.append(goal)
        return SimpleNamespace(content=json.dumps({"steps": [{
            "description": "Copy it.", "tool": "copy_file", "max_retries": 0, "expected": {"type": "tool_success"},
            "arguments": {"source": "docs/q3_summary.txt", "destination": "backup/q3_summary.txt"}}]}))


def test_a_change_is_asked_about_first_and_the_yes_does_it(files, tmp_path):
    brain = CopyPlanner()
    rt = talking(tmp_path, planner_model=brain)
    asked = rt.assistant.handle("Copy q3_summery.txt from docs into backup.")
    assert asked.display_response.endswith("The closest name there is q3_summary.txt. Is that the one you mean?")
    assert not (tmp_path / "backup").exists() and brain.goals == []
    rt.assistant.handle("yes")
    assert brain.goals and "q3_summary.txt" in brain.goals[0] and "summery" not in brain.goals[0]
    assert (tmp_path / "backup" / "q3_summary.txt").read_text(encoding="utf-8") == "a\nb\n"


def test_reading_goes_on_with_the_closest_name_and_says_so(files, tmp_path):
    rt = talking(tmp_path)
    reply = rt.assistant.handle("Read docs/q3-summary.txt")
    assert reply.display_response.startswith("There's no q3-summary.txt in docs, so I used q3_summary.txt, the closest name there.")
    assert "a\nb" in reply.display_response and reply.intent.intent is not IntentKind.CONVERSATION


def test_a_file_that_moved_is_looked_for_before_anyone_is_asked(tmp_path):
    """The folder's README said where the figures had gone, and HAYAT asked "Which one do you mean?" (discovery exam, 28 December 2026)."""
    from types import SimpleNamespace

    (tmp_path / "april").mkdir()
    (tmp_path / "april" / "README.txt").write_text("The figures moved to ../archive.", encoding="utf-8")
    (tmp_path / "april" / "costs_2025.csv").write_text("a,b\n", encoding="utf-8")
    permissions = SimpleNamespace(project_root=tmp_path, allowed_roots=lambda: [tmp_path], validate_project_path=lambda path: path)
    files = SimpleNamespace(permissions=permissions, find=lambda name: [])
    gone = check("Open april/figures.csv and tell me what we spent in total", files)
    assert gone is not None and "README.txt" in gone.look_around() and gone.look_around().startswith("There is no figures.csv in april")
    assert check("Open april/cost_2025.csv and tell me the total", files).look_around() == ""                  # a name close by: asked, or read right away
    assert check("Delete april/figures.csv", files).look_around() == ""                                        # something is to be changed: asked first
