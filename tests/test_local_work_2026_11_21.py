"""Work on local files named by path reaches the file tools, and a plan can read before it writes (2026-11-21).

The benchmark's smoke run (app/evaluation/benchmark*.py) found that "Create wf/w01/items.csv ...", "Read
wf/w02/scores.txt, work out ...", "Write ... into wf/w04/note.txt" and every "In the folder swe/t01 ..., fix ..."
task went to a download, web research, messaging or conversation, where the model narrated edits it never made; and
that a plan which reads a file could not use what it read, so report.md was written with "[CALCULATED_AVERAGE]".
"""
from types import SimpleNamespace

import pytest

from app.agent.core import Agent
from app.agent.executor import Executor
from app.agent.planner import PlanStep
from app.agent.verifier import Verifier
from app.intent.local_files import local_work_request
from app.intent.models import IntentKind
from app.intent.router import IntentRouter
from app.memory.database import MemoryDatabase
from app.safety.permissions import PermissionManager
from app.session import SessionState
from app.tools.registry import ToolRegistry

WORK = [
    ("Create the file wf/w01/items.csv with the columns name,qty,price and save the total in wf/w01/total.txt.",
     IntentKind.ACTION, ["wf/w01/items.csv", "wf/w01/total.txt"]),
    ("Read wf/w02/scores.txt, work out the average score and write it into wf/w02/report.md.", IntentKind.ACTION,
     ["wf/w02/scores.txt", "wf/w02/report.md"]),
    ("Write exactly the text 'meeting moved to 3pm' into wf/w04/note.txt, then read it back.", IntentKind.ACTION,
     ["wf/w04/note.txt"]),
    ("Find every .log file in the folder wf/w09/logs and count the lines containing ERROR.", IntentKind.ACTION,
     ["wf/w09/logs"]),
    ("In the folder swe/t01_chunk, chunk() drops the last chunk. Run test_chunker.py and fix chunker.py.",
     IntentKind.CODING, ["swe/t01_chunk", "test_chunker.py", "chunker.py"]),
    ("Save these notes to notes.txt: buy milk", IntentKind.ACTION, ["notes.txt"]),
    (r"Convert D:\data\temps.csv to Fahrenheit", IntentKind.ACTION, [r"D:\data\temps.csv"]),
]


@pytest.mark.parametrize("text,kind,paths", WORK)
def test_work_on_named_local_files_is_planned_onto_the_file_tools(text, kind, paths):
    work = local_work_request(text)
    assert work and all(path in work["paths"] for path in paths), work
    intent = IntentRouter().route(text, SessionState())
    assert intent.intent is kind and intent.requires_tools and intent.classification_source == "local_work"


@pytest.mark.parametrize("text", [
    "Write a blog post about Node.js", "Explain TCP/IP to me", "and/or is ambiguous, rewrite this sentence",
    "Make a list of 5 fruits", "Read me a poem", "What is 3/4 of 12?", "convert 11/21/2026 to ISO format",
    "Summarise https://example.com/a.txt", "Send an email to rui@studio.org saying hi",
    "Download the report from example.com/report.pdf", "Fix my grammar: I has a cat",
    "Create report.pdf and email it to Ana", "Write notes.txt, then send it to Bo",
    'Find image copies on the web for "D:/photos/source.png"', "Search the web for the error in build/log_2.txt",
    "Check online whether data/q3_sales.csv matches the published figures"])
def test_ordinary_requests_with_a_slash_or_a_dot_are_not_local_file_work(text):
    assert local_work_request(text) is None


def test_words_inside_a_path_are_not_what_is_asked(tmp_path):
    # Full suite, 2026-11-22: under D:\AI\.test-runs\..., "Inspect local image ..." read "test" and "runs" out of the
    # folder name, was planned as code work whose test had to run, and ended "the test it was asked to run was never
    # run"; "register project Demo at <that folder>" and "Describe the image <...>\invoice 4721.png" lost their routes.
    from app.intent.local_files import request_words

    folder = r"D:\AI\.test-runs\run-7\test_fix_build0"
    assert request_words(f'Inspect local image "{folder}\\photo.png".') == "Inspect local image ."
    assert request_words(r'Open "D:\My Projects\test data\run.py" now') == "Open now"
    assert request_words("In the folder swe/t01, fix chunker.py and run test_chunker.py") == (
        "In the folder fix and run")
    assert local_work_request(f'Inspect local image "{folder}\\photo.png".') is None
    # A named text file is read to describe it (2026-12-10); its folder's name still asks for no test.
    described = local_work_request(f"Describe {folder}\\notes.txt in a sentence")
    assert described["read_only"] and not described["coding"]
    work = local_work_request(f"Summarise {folder}\\notes.txt into {folder}\\summary.txt")
    assert work and not work["coding"]
    assert local_work_request("In the folder swe/t01, fix chunker.py")["coding"]      # a code file still makes it code
    assert local_work_request("In the folder web/src, change app.js so it logs errors")["coding"]
    router = IntentRouter()
    picture = tmp_path / "test runs" / "invoice 4721.png"
    picture.parent.mkdir()
    picture.write_bytes(b"\x89PNG\r\n\x1a\n")
    assert router.route(f"Describe the image {picture}. What number is on it?",
                        SessionState()).entities.get("modality") == "vision"
    assert router.route(f'Inspect local image "{folder}\\photo.png".',
                        SessionState()).entities.get("modality") == "local_image_tools"
    assert router.route(f"register project Build Tools at {folder}", SessionState()).control == "PROJECT_REGISTER"


def test_customer_evidence_naming_a_file_stays_customer_work(tmp_path):
    # Its verbs are the customer's data ("Clean this CSV", "CHAT-TEST"), not a file task for HAYAT to plan.
    source = tmp_path / "rows.csv"
    source.write_text("a,b\n1,2\n", encoding="utf-8")
    intent = IntentRouter().route(f"Customer CHAT-TEST CSV: Clean this CSV.\nFile: {source}\nCleanup rule: exact_rows",
                                  SessionState())
    assert intent.classification_source == "customer_work"


def test_a_contact_list_with_emails_in_it_is_still_local_work_and_keeps_no_recipient():
    text = ("Create wf/w06/contacts.json holding a JSON list of three contacts, each with a name and an email: "
            "Rui rui@studio.org, Mia mia@example.com.")
    intent = IntentRouter().route(text, SessionState())
    assert intent.classification_source == "local_work"
    assert not {"recipient", "message_text", "channel"} & set(intent.entities)


@pytest.mark.parametrize("text,kept", [
    ("Create a text file named stress_notes.txt containing exactly: alpha beta gamma", "alpha beta gamma"),
    ("create plan.txt containing: first we plan, then we build", "first we plan, then we build"),
    ("Write exactly the text 'meeting moved to 3pm' into wf/w04/note.txt, then read it back.", None),
    ("Rename wf/w10/draft.txt to wf/w10/final.txt, add a new last line saying Approved, and tell me its content.",
     None),
])
def test_the_exact_text_is_kept_only_when_it_is_the_text(text, kept):
    assert IntentRouter().route(text, SessionState()).entities.get("text") == kept


def test_one_step_reads_and_listings_keep_their_exact_plans():
    router = IntentRouter()
    assert router.route("read config/settings.yaml", SessionState()).entities.get("file_operation") == "read"
    assert router.route("list the files in app/voice", SessionState()).entities.get("file_operation") == "list"


def _planner(tmp_path):
    from app.agent.planner import Planner

    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    for name in ("read_file", "write_file", "list_folder", "search_files", "file_exists", "python_execute_file",
                 "python_execute_code", "edit_file", "calculate", "download_public_file", "capture_web_page",
                 "move_file", "append_file", "create_folder", "copy_file", "get_file_info", "system_status"):
        registry.register(name, name, {"type": "object", "properties": {}, "additionalProperties": True}, "low",
                          "filesystem_read", lambda **kwargs: {"ok": True})
    return Planner(registry, model=None)


def test_a_file_name_is_not_taken_for_a_web_address(tmp_path):
    planner = _planner(tmp_path)
    for goal in ("Create the file wf/w01/items.csv with three rows and save it",
                 "Write the text hi into wf/w04/note.txt and open it"):
        plan = planner._deterministic_plan(goal, None, None) or []
        assert not any(step.tool in {"download_public_file", "capture_web_page"} for step in plan), plan
    plan = planner._deterministic_plan("download https://example.com/report.pdf and save it", None, None)
    assert plan and plan[0].tool == "download_public_file"


def test_local_work_is_offered_the_file_tools_the_writes_python_and_the_calculator(tmp_path):
    candidates = set(_planner(tmp_path)._candidate_tools(
        "In the folder swe/t02_average, fix stats.py and run test_stats.py"))
    assert {"read_file", "write_file", "edit_file", "python_execute_file", "list_folder"} <= candidates
    data = set(_planner(tmp_path)._candidate_tools("Read wf/w02/scores.txt, work out the average, write wf/w02/report.md"))
    assert {"read_file", "write_file"} <= data


class PhasedPlanner:
    """First plan: read, then continue. The continuation is planned from what the read returned."""

    PLAN_PHASES = 3

    def __init__(self):
        self.last_plan_continues = False
        self.seen = []

    def create_plan(self, goal, context, intent=None, session=None):
        self.last_plan_continues = True
        return [PlanStep("Read the scores.", "read_file", {"path": "scores.txt"}, {"type": "tool_success"}, 0)]

    def continue_plan(self, goal, context, intent=None):
        import json

        returned = json.loads(context.history[-1]["returned"])
        self.seen.append(returned)
        self.last_plan_continues = False
        content = returned["content"]
        return [PlanStep("Write the report from the scores read.", "write_file",
                         {"path": "report.md", "content": f"scores: {content}"}, {"type": "tool_success"}, 0)]

    def replan(self, *args, **kwargs):
        return []


def test_a_plan_that_reads_first_is_continued_from_what_it_read(tmp_path):
    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    written = {}
    registry.register("read_file", "read", {"type": "object", "properties": {"path": {"type": "string"}},
                                            "additionalProperties": False}, "low", "filesystem_read",
                      lambda path: {"path": path, "content": "Ana 88, Bo 92"})
    registry.register("write_file", "write", {"type": "object", "properties": {"path": {"type": "string"},
                                                                               "content": {"type": "string"}},
                                              "additionalProperties": False}, "low", "filesystem_read",
                      lambda path, content: written.setdefault(path, content) and {"path": path})
    planner = PhasedPlanner()
    outcome = Agent(planner, Executor(registry), Verifier(), memory).run("read scores.txt and write report.md")
    assert planner.seen == [{"path": "scores.txt", "content": "Ana 88, Bo 92"}]
    assert written == {"report.md": "scores: Ana 88, Bo 92"} and outcome.complete, outcome.summary
    assert [step["tool"] for step in outcome.plan] == ["read_file", "write_file"]


def test_continuation_stops_after_the_phase_limit(tmp_path):
    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    registry.register("read_file", "read", {"type": "object", "properties": {"path": {"type": "string"}},
                                            "additionalProperties": False}, "low", "filesystem_read",
                      lambda path: {"path": path, "content": "x"})

    class Forever(PhasedPlanner):
        def continue_plan(self, goal, context, intent=None):
            self.last_plan_continues = True     # always one more file to read: never done by itself
            return [PlanStep("Read the next.", "read_file", {"path": f"x{len(context.history)}.txt"},
                             {"type": "tool_success"}, 0)]

    outcome = Agent(Forever(), Executor(registry), Verifier(), memory).run("read forever")
    assert len(outcome.plan) == 1 + Forever.PLAN_PHASES
    # It still wanted to go on: the task is unfinished and says why, never "done".
    assert not outcome.complete and "budget" in outcome.summary, outcome.summary


def test_a_continuing_plan_stops_after_its_finding_out_steps(tmp_path):
    planner = _planner(tmp_path)

    def step(tool):
        return PlanStep(tool, tool, {}, {"type": "tool_success"}, 0)

    plan = [step("write_file"), step("calculate"), step("write_file"), step("read_file")]
    assert [s.tool for s in planner._up_to_the_finding(plan)] == ["write_file", "calculate"]
    assert [s.tool for s in planner._up_to_the_finding([step("read_file"), step("read_file"), step("edit_file")])] == \
        ["read_file", "read_file"]
    # A calculation waits for the read it needs; a test run after an edit is one phase.
    assert [s.tool for s in planner._up_to_the_finding([step("read_file"), step("calculate"), step("write_file")])] == \
        ["read_file"]
    assert [s.tool for s in planner._up_to_the_finding([step("edit_file"), step("python_execute_file"),
                                                         step("edit_file")])] == ["edit_file", "python_execute_file"]


def test_local_work_that_ends_on_a_finding_is_asked_what_remains(tmp_path):
    import json

    from app.agent.planner import Planner

    planner = _planner(tmp_path)
    answer = {"steps": [{"description": "Write the rows.", "tool": "write_file", "arguments": {},
                         "expected": {"type": "tool_success"}, "max_retries": 0},
                        {"description": "Work out the total.", "tool": "calculate", "arguments": {},
                         "expected": {"type": "tool_success"}, "max_retries": 0}], "continue_after": False}
    planner.model = SimpleNamespace(generate=lambda *a, **k: SimpleNamespace(content=json.dumps(answer)))
    Planner._model_plan(planner, "Create wf/w01/items.csv, work out the total, save it in wf/w01/total.txt", None, None)
    assert planner.last_plan_continues
    answer["steps"] = answer["steps"][1:]          # a question, not file work: the calculation is the answer
    Planner._model_plan(planner, "Calculate 10 times 1.5 plus 13 for me", None, None)
    assert not planner.last_plan_continues


def test_a_model_plan_that_writes_after_finding_out_is_cut_and_continued_whatever_its_flag(tmp_path):
    import json

    from app.agent.planner import Planner

    planner = _planner(tmp_path)
    answer = {"steps": [
        {"description": "Write the rows.", "tool": "write_file", "arguments": {}, "expected": {"type": "tool_success"},
         "max_retries": 0},
        {"description": "Work out the total.", "tool": "calculate", "arguments": {}, "expected": {"type": "tool_success"},
         "max_retries": 0},
        {"description": "Save the total.", "tool": "write_file", "arguments": {"content": "69.40"},
         "expected": {"type": "tool_success"}, "max_retries": 0}], "continue_after": False}
    planner.model = SimpleNamespace(generate=lambda *a, **k: SimpleNamespace(content=json.dumps(answer)))
    steps = Planner._model_plan(planner, "Create wf/w01/items.csv, work out the total, save it in wf/w01/total.txt",
                                None, None)
    assert [step.tool for step in steps] == ["write_file", "calculate"] and planner.last_plan_continues


def test_a_read_that_already_ran_does_not_cut_off_the_edit_planned_after_it(tmp_path):
    # Live: the model planned "read tags.py for its hash, then edit_file"; the cut kept only the read (already run),
    # so the correct edit was dropped and the task ended.
    import json

    from app.agent.planner import Planner

    planner = _planner(tmp_path)
    read = {"description": "Read for the hash.", "tool": "read_file", "arguments": {"path": "swe/t03/tags.py"},
            "expected": {"type": "tool_success"}, "max_retries": 0}
    edit = {"description": "Fix it.", "tool": "edit_file", "arguments": {"path": "swe/t03/tags.py", "old_text": "a"},
            "expected": {"type": "tool_success"}, "max_retries": 0}
    planner.model = SimpleNamespace(generate=lambda *a, **k: SimpleNamespace(
        content=json.dumps({"steps": [read, edit], "continue_after": True})))
    known = {("read_file", json.dumps({"path": "swe/t03/tags.py"}, sort_keys=True))}
    steps = Planner.continue_plan(planner, "In the folder swe/t03, fix tags.py and run test_tags.py", None, None,
                                  known=known)
    assert [step.tool for step in steps] == ["edit_file"]


def test_an_edit_planned_without_the_hash_gets_the_one_this_task_read(tmp_path):
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    seen = {}
    registry.register("edit_file", "edit", {"type": "object", "properties": {
        "path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"},
        "expected_sha256": {"type": "string"}}, "additionalProperties": False}, "low", "filesystem_read",
        lambda **arguments: seen.update(arguments) or {"path": arguments["path"]})
    history = [{"tool": "read_editable_file", "result": {"success": True, "output": {
        "path": str(tmp_path / "swe" / "t03" / "tags.py"), "sha256": "ab" * 32, "content": "x"}}}]
    step = PlanStep("Fix it.", "edit_file", {"path": "swe/t03/tags.py", "old_text": "a", "new_text": "b",
                                            "expected_sha256": ""}, {"type": "tool_success"}, 0)
    Executor(registry).execute(step, history)
    assert seen["expected_sha256"] == "ab" * 32
    seen.clear()
    Executor(registry).execute(step, [])          # nothing read in this task: nothing is filled in
    assert seen["expected_sha256"] == ""


def test_an_edit_after_an_ordinary_read_is_not_refused_and_somebody_elses_change_is(tmp_path):
    """read_file shows no hash, so the first edit after it was refused as "File changed since it was read" (sealed exam, 28 December 2026: four of eight tasks)."""
    from app.tools.file_editing import FileEditing
    from app.tools.filesystem import FilesystemTools

    permissions = PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path)
    registry, files = ToolRegistry(permissions), FilesystemTools(permissions)
    editing = FileEditing(files)
    anything = {"type": "object", "properties": {}, "additionalProperties": True}
    for name, handler in (("read_file", files.read_file), ("read_editable_file", editing.read_editable_file), ("edit_file", editing.edit_file)):
        registry.register(name, name, anything, "low", "filesystem_read", handler)
    code = tmp_path / "tags.py"
    code.write_text("one = 1\ntwo = 2\n", encoding="utf-8")
    executor, history = Executor(registry), []

    def run(tool, **arguments):
        step = PlanStep(tool, tool, arguments, {"type": "tool_success"}, 0)
        result = executor.execute(step, history)
        history.append({"tool": tool, "arguments": arguments, "result": result.to_dict()})
        return result

    assert "sha256" not in run("read_file", path=str(code)).output
    assert run("edit_file", path=str(code), old_text="one = 1", new_text="one = 11", expected_sha256="").success
    assert run("edit_file", path=str(code), old_text="two = 2", new_text="two = 22", expected_sha256="made-up").success                 # a second one, with a hash nobody showed it
    first = run("read_editable_file", path=str(code)).output["sha256"]
    assert run("edit_file", path=str(code), old_text="one = 11", new_text="one = 1", expected_sha256=first).success
    assert run("edit_file", path=str(code), old_text="two = 22", new_text="two = 2", expected_sha256=first).success                     # its own edit in between
    assert code.read_text(encoding="utf-8") == "one = 1\ntwo = 2\n"
    code.write_text("one = 1\ntwo = 2\n# by somebody else\n", encoding="utf-8")
    refused = run("edit_file", path=str(code), old_text="one = 1", new_text="one = 7", expected_sha256="")
    assert not refused.success and "changed since it was read" in refused.error


def test_a_continuation_that_only_repeats_what_ran_ends_the_task_as_done(tmp_path):
    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    calls = []

    def write_file(path, content):
        calls.append(path)
        (tmp_path / path).write_text(content, encoding="utf-8")
        return {"path": path}

    registry.register("write_file", "write", {"type": "object", "properties": {"path": {"type": "string"},
                                                                               "content": {"type": "string"}},
                                              "additionalProperties": False}, "low", "filesystem_read", write_file)
    write = PlanStep("Write it.", "write_file", {"path": "a.txt", "content": "x"}, {"type": "tool_success"}, 0)

    class Repeats(PhasedPlanner):
        def create_plan(self, goal, context, intent=None, session=None):
            self.last_plan_continues = True
            return [write]

        def continue_plan(self, goal, context, intent=None):
            assert all("observation" not in row for row in context.history)   # compact: no environment snapshots
            self.last_plan_continues = True
            return [PlanStep("Write it again.", "write_file", {"path": "a.txt", "content": "x"}, {"type": "tool_success"}, 0)]

    outcome = Agent(Repeats(), Executor(registry), Verifier(), memory).run("write a.txt")
    assert calls == ["a.txt"] and outcome.complete, outcome.summary


def test_a_task_that_never_creates_the_file_it_was_asked_for_is_unfinished_not_done(tmp_path):
    # Live: "read scores.txt, calculate 85.6", then "nothing left to plan" with report.md never written.
    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    (tmp_path / "scores.txt").write_text("Ana 88", encoding="utf-8")
    registry.register("read_file", "read", {"type": "object", "properties": {"path": {"type": "string"}},
                                            "additionalProperties": False}, "low", "filesystem_read",
                      lambda path: {"path": path, "content": "Ana 88"})
    asked = []

    class Stops(PhasedPlanner):
        def continue_plan(self, goal, context, intent=None):
            asked.append(dict(context.observation))
            self.last_plan_continues = False
            return []

    outcome = Agent(Stops(), Executor(registry), Verifier(), memory).run("Read scores.txt and write report.md")
    assert len(asked) == 2 and "report.md" in asked[1]["still_to_do"]          # asked once more, by name
    assert not outcome.complete and "report.md was never created" in outcome.summary


def _coding_agent(tmp_path, runs, planner):
    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    (tmp_path / "swe" / "t").mkdir(parents=True)
    for name in ("x.py", "test_x.py"):
        (tmp_path / "swe" / "t" / name).write_text("# the project's own file\n", encoding="utf-8")
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    codes = iter(runs)
    registry.register("python_execute_file", "run", {"type": "object", "properties": {"path": {"type": "string"}},
                                                    "additionalProperties": False}, "low", "python_project",
                      lambda path: {"exit_code": next(codes), "stdout": "", "stderr": "AssertionError"})
    registry.register("edit_file", "edit", {"type": "object", "properties": {"path": {"type": "string"}},
                                            "additionalProperties": False}, "low", "python_project",
                      lambda path: {"path": path})
    return Agent(planner, Executor(registry), Verifier(), memory)


class FixLoop(PhasedPlanner):
    """Run the test, see it fail, edit, run again."""

    def create_plan(self, goal, context, intent=None, session=None):
        self.last_plan_continues = True
        return [PlanStep("Run the test.", "python_execute_file", {"path": "swe/t/test_x.py"}, {"type": "exit_code_zero"}, 0)]

    def continue_plan(self, goal, context, intent=None):
        self.last_plan_continues = False
        if any(row["tool"] == "edit_file" for row in context.history):
            return []
        return [PlanStep("Fix the code.", "edit_file", {"path": "swe/t/x.py"}, {"type": "tool_success"}, 0),
                PlanStep("Run the test again.", "python_execute_file", {"path": "swe/t/test_x.py"},
                         {"type": "exit_code_zero"}, 0)]


GOAL = "In the folder swe/t, fix x.py until test_x.py passes and run the test."


def test_a_failing_test_run_is_what_the_fix_is_planned_from_and_a_passing_rerun_completes_it(tmp_path):
    outcome = _coding_agent(tmp_path, [1, 0], FixLoop()).run(GOAL)
    assert [step["tool"] for step in outcome.plan] == ["python_execute_file", "edit_file", "python_execute_file"]
    assert outcome.complete, outcome.summary


def test_code_work_that_stops_while_its_test_fails_is_asked_again_with_the_failure(tmp_path):
    # Live: run the test (fails), read chunker.py for editing, then "nothing left to plan".
    class Stalls(FixLoop):
        asked: list = []

        def continue_plan(self, goal, context, intent=None):
            todo = (context.observation or {}).get("still_to_do", "")
            self.asked.append(todo)
            self.last_plan_continues = False
            if "still fails" not in todo:
                return []
            return [PlanStep("Fix the code.", "edit_file", {"path": "swe/t/x.py"}, {"type": "tool_success"}, 0),
                    PlanStep("Run the test again.", "python_execute_file", {"path": "swe/t/test_x.py"},
                             {"type": "exit_code_zero"}, 0)]

    planner = Stalls()
    outcome = _coding_agent(tmp_path, [1, 0], planner).run(GOAL)
    assert "AssertionError" in planner.asked[1] and outcome.complete, outcome.summary


def test_code_work_told_to_run_its_test_that_never_runs_it_is_asked_and_then_unfinished(tmp_path):
    class ReadsOnly(FixLoop):
        asked: list = []

        def create_plan(self, goal, context, intent=None, session=None):
            self.last_plan_continues = True
            return [PlanStep("Read the code.", "edit_file", {"path": "swe/t/x.py"}, {"type": "tool_success"}, 0)]

        def continue_plan(self, goal, context, intent=None):
            self.asked.append((context.observation or {}).get("still_to_do", ""))
            self.last_plan_continues = False
            return []

    planner = ReadsOnly()
    outcome = _coding_agent(tmp_path, [], planner).run(GOAL)
    assert any("Nothing has been run yet" in todo for todo in planner.asked)
    assert not outcome.complete and "never run" in outcome.summary


def test_code_whose_test_just_passed_is_not_planned_further(tmp_path):
    # Benchmark: after the passing run the planner added a second edit of already-replaced text, which failed, and a
    # working fix was reported "I couldn't ...".
    class Greedy(FixLoop):
        continued = 0

        def continue_plan(self, goal, context, intent=None):
            Greedy.continued += 1
            self.last_plan_continues = True
            if any(row["tool"] == "edit_file" for row in context.history):
                return [PlanStep("Edit again.", "edit_file", {"path": "swe/t/x.py", "again": 1}, {"type": "tool_success"}, 0)]
            return [PlanStep("Fix the code.", "edit_file", {"path": "swe/t/x.py"}, {"type": "tool_success"}, 0),
                    PlanStep("Run the test again.", "python_execute_file", {"path": "swe/t/test_x.py"},
                             {"type": "exit_code_zero"}, 0)]

    outcome = _coding_agent(tmp_path, [1, 0], Greedy()).run(GOAL)
    assert outcome.complete and Greedy.continued == 1, outcome.summary
    assert [step["tool"] for step in outcome.plan] == ["python_execute_file", "edit_file", "python_execute_file"]


def test_code_work_whose_last_test_run_still_fails_is_unfinished(tmp_path):
    outcome = _coding_agent(tmp_path, [1, 1], FixLoop()).run(GOAL)
    assert not outcome.complete and "still fails" in outcome.summary


def test_the_continuation_is_told_which_named_files_do_not_exist_yet(tmp_path):
    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    (tmp_path / "wf").mkdir()
    (tmp_path / "wf" / "items.csv").write_text("x", encoding="utf-8")
    agent = Agent(PhasedPlanner(), Executor(registry), Verifier(), memory)
    goal = "Create the file wf/items.csv, work out the total and save it in wf/total.txt."
    assert agent._missing_paths(goal) == ["wf/total.txt"]
    assert agent._missing_paths("What is the capital of France?") == []
    # A bare name in a folder the request names is that folder's file.
    (tmp_path / "wf" / "t01").mkdir()
    (tmp_path / "wf" / "t01" / "chunker.py").write_text("x", encoding="utf-8")
    assert agent._missing_paths("In the folder wf/t01, fix chunker.py and run test_chunker.py") == ["test_chunker.py"]


def test_running_python_is_in_the_turns_authority_only_when_the_owner_asked_to_run_or_test(tmp_path):
    from app.assistant import AssistantService

    opened = []
    service = AssistantService.__new__(AssistantService)
    service.runtime = SimpleNamespace(
        authority=SimpleNamespace(open_envelope=lambda capabilities, **kw: opened.append(set(capabilities))
                                  or SimpleNamespace(envelope_id="e1")),
        session=SimpleNamespace(session_id="s1"))
    work = SimpleNamespace(requires_tools=True, intent=IntentKind.ACTION, entities={"local_work": True})
    service._open_authority_envelope(work, SimpleNamespace(turn_id="t1", raw_input="Convert wf/a.csv into wf/b.csv"))
    service._open_authority_envelope(work, SimpleNamespace(turn_id="t2", raw_input="Fix x.py and run the tests"))
    assert opened[0] == {"filesystem_read", "filesystem_write_project"}
    assert opened[1] == {"filesystem_read", "filesystem_write_project", "python_project"}


def test_the_calculator_tool_is_exact_and_runs_no_code(tmp_path):
    from app.tools.arithmetic import register_arithmetic_tools

    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    register_arithmetic_tools(registry)
    run = registry.get("calculate").handler
    assert run("10*1.50 + 4*3.25 + 2*7.80", 2)["text"] == "43.60"
    assert run("(88+92+75+92+81)/5")["text"] == "85.6"
    assert run("1,234.5 * 2")["value"] == 2469.0 and run("-3*9/5+32", 1)["text"] == "26.6"
    # The scores workflow needed the highest of a list; improvising it gave "(81 + 92) / 2 * ..." = 86.5.
    assert run("max(88, 92, 75, 92, 81)")["text"] == "92" and run("min(3, 1.5)")["text"] == "1.5"
    assert run("round(85.666, 1)")["text"] == "85.7" and run("sum(1, 2, 3) / 3")["text"] == "2"
    assert run("17 % 5")["text"] == "2" and run("17 // 5")["text"] == "3"
    # A table's worth in one step (three temperatures took three planning rounds).
    many = run(expressions=["-3*9/5+32", "31*9/5+32", "18.5*9/5+32"], decimals=1)
    assert [row["text"] for row in many["results"]] == ["26.6", "87.8", "65.3"]
    with pytest.raises(ValueError):
        run()
    for hostile in ("__import__('os').system('dir')", "open('x').read()", "[1]*10**9", "9**9**9", "max()",
                    "round(1.5, 0.5)", "sqrt(4, 2)"):
        with pytest.raises(Exception):
            run(hostile)
    assert registry.get("calculate").permission == "system_read"


@pytest.mark.parametrize("text, reads_only", [
    ("Without changing anything in demo/shop_2: if I put 2 x ink at 1211 cents in the cart with the code CRATE, what is the total?", True),
    ("Look at swe/t_1/calc.py without changing it and tell me whether it would pass swe/t_1/test_calc.py", True),
    ("Without changing data/a_1.csv, tell me the total", True), ("Tell me the total in data/a_1.csv", True),
    ("Without changing anything in data/a_1.csv write the total to data/b_1.txt", False),
    ("Sort data/a_1.csv without changing the header and save it as data/b_1.csv", False),
    ("Without editing the test, fix swe/t_1/calc.py", False)])
def test_change_nothing_is_understood_in_every_wording(text, reads_only):
    """ "Without changing", "without writing" and "without saving" lose their e, and none of them was understood (28 December 2026)."""
    assert bool(local_work_request(text).get("read_only")) is reads_only
