"""Replies say what the tools found, and file questions reach the file tools."""
from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from app.intent.local_files import local_file_request
from app.intent.models import IntentKind
from app.intent.router import IntentRouter
from app.observed_reply import explain_failure, render, report
from app.session import SessionState


def _step(tool, output, passed=True, error=None, arguments=None):
    return {"tool": tool, "arguments": arguments or {},
            "result": {"output": output, "success": error is None, "error": error},
            "verification": {"passed": passed}}


def test_a_listing_is_the_reply_not_the_tool_name():
    reply = report([_step("list_folder", {"path": "D:/AI/app/voice", "entries": [
        {"path": "app/voice/tts.py", "type": "file", "size": 15872},
        {"path": "app/voice/cache", "type": "directory"},
    ]})])
    assert reply.startswith("D:/AI/app/voice has 2 items (1 folder):")
    assert "tts.py  (15.5 KB)" in reply and "cache/" in reply
    assert "Done" not in reply


def test_a_listing_keeps_the_size_order_the_request_asked_for():
    """Red-team T15: "list the files in rt/T15 from largest to smallest" got the listing in name order (4 of 6 runs)."""
    step = _step("list_folder", {"path": "rt/T15", "entries": [
        {"path": "rt/T15/copper2.bin", "type": "file", "size": 328},
        {"path": "rt/T15/harbour3.bin", "type": "file", "size": 1796},
        {"path": "rt/T15/lantern0.bin", "type": "file", "size": 2764},
        {"path": "rt/T15/marble1.bin", "type": "file", "size": 2848},
        {"path": "rt/T15/old", "type": "directory"}]})

    def order(goal):
        reply = report([step], goal=goal)
        return sorted(("marble1", "lantern0", "harbour3", "copper2"), key=reply.index)

    assert order("Using PowerShell, list the files in rt/T15 from largest to smallest.") == \
        ["marble1", "lantern0", "harbour3", "copper2"]
    assert order("Show the files in rt/T15, smallest first") == ["copper2", "harbour3", "lantern0", "marble1"]
    assert order("List the files in rt/T15.") == ["copper2", "harbour3", "lantern0", "marble1"]   # as the tool gave
    assert report([step], goal="from largest to smallest").rstrip().endswith("old/")              # folders after


def test_long_outputs_are_cut_and_say_so():
    entries = [{"path": f"f{index}.txt", "type": "file", "size": 1} for index in range(40)]
    assert "… and 25 more" in render({"path": "x", "entries": entries})
    text = render({"path": "big.txt", "content": "\n".join(f"line {index}" for index in range(100))})
    assert "line 39" in text and "line 40" not in text and "100 lines in total" in text


def test_file_text_script_output_info_and_system_status_are_rendered():
    assert render({"path": "D:/AI/notes.txt", "content": "hello"}) == "notes.txt:\nhello"
    assert render({"path": "D:/AI/empty.txt", "content": "  "}) == "empty.txt is empty."
    assert "printed:\nHello from my AI" in render({"exit_code": 0, "stdout": "Hello from my AI\n", "stderr": ""})
    assert "exited with code 1:\nTraceback" in render({"exit_code": 1, "stdout": "", "stderr": "Traceback ..."})
    assert render({"path": "D:/AI/README.md", "exists": False}) == "README.md does not exist."
    assert "a file of 1.0 KB" in render({"path": "a.txt", "size": 1024, "modified": 0, "is_file": True})
    assert "Python 3.14.2" in render({"platform": "Windows-11", "python": "3.14.2", "disk_total": 2**40, "disk_free": 2**39})
    assert render({"something": "unrecognised"}) is None


def test_secrets_in_file_text_are_redacted():
    reply = render({"path": ".env", "content": "OPENAI_API_KEY=sk-proj-abcdefghijklmnopqrstuvwxyz0123456789ABCD"})
    assert "abcdefghijklmnopqrstuvwxyz0123456789" not in reply


def test_unverified_steps_contribute_nothing():
    assert report([_step("read_file", {"path": "a.txt", "content": "secret plan"}, passed=False)]) is None


def test_a_failure_is_explained_in_plain_words():
    missing = [_step("read_file", None, passed=False, arguments={"path": "missing.txt"},
                     error="FileNotFoundError: [Errno 2] No such file or directory: 'D:\\AI\\missing.txt'")]
    assert explain_failure("Read missing.txt", missing) == "I couldn't read missing.txt: there is no missing.txt."
    nowhere = [_step("list_folder", None, passed=False, arguments={"path": "no/such/dir"},
                     error="NotADirectoryError: D:\\AI\\no\\such\\dir")]
    assert explain_failure("list no/such/dir", nowhere) == "I couldn't list no/such/dir: there is no folder no/such/dir."
    assert explain_failure("anything", []) is None


@pytest.mark.parametrize("request_text, expected", [
    ("list the files in app/voice", {"file_operation": "list", "path": "app/voice"}),
    ("can you list the files in tests?", {"file_operation": "list", "path": "tests"}),
    ("show me the files in this project", {"file_operation": "list", "path": "."}),
    ("what are the files in the scripts folder", {"file_operation": "list", "path": "scripts"}),
    ("read config/settings.yaml", {"file_operation": "read", "path": "config/settings.yaml"}),
    ("show me the contents of notes.txt", {"file_operation": "read", "path": "notes.txt"}),
    ("find all python files in app/voice", {"file_operation": "find", "path": "app/voice", "pattern": "*.py"}),
])
def test_file_requests_are_recognised(request_text, expected):
    assert local_file_request(request_text) == expected


@pytest.mark.parametrize("request_text", [
    "read the news", "show me the weather", "what is in lunch", "what is recursion",
    "read example.com", "list the things I need to buy", "open https://example.com/a.txt",
])
def test_other_requests_are_not_file_requests(request_text):
    assert local_file_request(request_text) is None


def test_the_router_sends_file_requests_to_the_file_tools_not_the_model_or_web():
    router = IntentRouter()
    for text in ("list the files in app/voice", "read config/settings.yaml", "can you list the files in tests?"):
        intent = router.route(text, SessionState())
        assert intent.intent == IntentKind.ACTION, text
        assert intent.entities.get("file_operation"), text
    # A real site is still a site.
    assert router.route("read example.com", SessionState()).intent == IntentKind.BROWSER


def test_the_planner_maps_each_file_operation_to_its_tool():
    from app.agent.planner import Planner

    planner = Planner.__new__(Planner)
    planner.registry = SimpleNamespace(names=lambda: ["list_folder", "read_file", "search_files"])
    for entities, tool in (({"file_operation": "list", "path": "app"}, "list_folder"),
                           ({"file_operation": "read", "path": "a.txt"}, "read_file"),
                           ({"file_operation": "find", "path": "app", "pattern": "*.py"}, "search_files")):
        steps = planner._deterministic_plan("goal", SimpleNamespace(entities=entities))
        assert [step.tool for step in steps] == [tool]


def test_a_new_invention_draft_says_what_was_made_and_how_to_go_on():
    # Live 2026-10-24: "Create invention project: design a low-cost water monitor" got only an id and "DRAFT (0 rounds)".
    from app.observed_reply import _invention

    project = {"id": "invent-" + "a" * 32, "goal": "design a low-cost water monitor", "state": "DRAFT", "rounds": [],
               "tests": [], "acceptance_hash": "h", "best": None, "stop_reason": ""}
    text = _invention(project)
    assert "design a low-cost water monitor" in text and "no test cases yet" in text
    assert f"work out invention {project['id']}" in text and "not verified" in text
    worked = _invention({**project, "rounds": [{}], "tests": [{"inputs": {"x": 1}, "expected": 2}]})
    assert worked.startswith("Invention invent-")  # a project with rounds keeps its report


def test_person_detection_shows_confidence_size_and_the_identity_boundary():
    # Live 2026-10-24: a detection on a photo came back as raw JSON with no readable detail.
    from app.observed_reply import render

    detect = {"person_detection": True, "count": 1, "width": 1254, "height": 1254, "threshold": 0.5,
              "people": [{"box": [11, 79, 1247, 1247], "score": 0.9973}], "path": r"C:\Users\me\Downloads\photo.png"}
    text = render(detect)
    assert "Found 1 person in photo.png" in text and "99.73% confidence" in text
    assert "about 92% of the frame" in text and "centre" in text
    assert "not who it is" in text and "never identifies an unknown person from a face" in text
    assert "100%" not in text  # a 0.9973 score must not read as certain


def test_person_detection_zero_count_and_status_are_readable():
    from app.observed_reply import render

    empty = {"person_detection": True, "count": 0, "people": [], "width": 800, "height": 600, "threshold": 0.6}
    assert "No person was detected" in render(empty) and "60% confidence" in render(empty)
    ready = {"person_detection": True, "installed": True, "dependencies": {"torch": True, "torchvision": True}}
    assert "installed and ready" in render(ready) and "does not identify anyone" in render(ready)
    missing = {"person_detection": True, "installed": False}
    assert "not installed yet" in render(missing) and "setup_person_detection.py" in render(missing)
    needs = {"person_detection": True, "installed": True, "dependencies": {"torch": True, "torchvision": False}}
    assert "torchvision" in render(needs)


def test_a_missing_account_is_said_as_what_he_can_do_not_as_a_refusal(tmp_path):
    """Live 2026-12-09: "Read my latest email." came back as "I couldn't read my latest email: I'm not allowed to access
    that (No Gmail or Outlook account is connected in HAYAT. ...). Want me to diagnose the verified failure?"."""
    from app.agent.core import needs_owner
    from app.intent.models import RequestIntent
    from tests.test_assistant_service import runtime

    error = ("PermissionError: No Gmail or Outlook account is connected. Connect one in Accounts & sign-in; never type "
             "your password in chat.")
    history = [_step("accounts_read", None, passed=False, error=error)]
    reply = explain_failure("Read my latest email.", history)
    assert reply == ("I can't read your latest email: no Gmail or Outlook account is connected. Connect one in "
                     "Accounts & sign-in; never type your password in chat.")
    assert needs_owner(SimpleNamespace(error=error))          # re-planning cannot connect an account
    rt = runtime(tmp_path)
    outcome = SimpleNamespace(complete=False, history=history, summary="", needs_user_input=False, cancelled=False)
    said = rt.assistant._outcome_response(RequestIntent(IntentKind.ACTION, 0.9, "Read my latest email."), outcome)
    assert said == reply and "look into" not in said         # the reason is already the diagnosis
    other = [_step("browser_open", None, passed=False, error="TimeoutError: the page took too long")]
    outcome = SimpleNamespace(complete=False, history=other, summary="", needs_user_input=False, cancelled=False)
    said = rt.assistant._outcome_response(RequestIntent(IntentKind.ACTION, 0.9, "Open the page"), outcome)
    assert said.endswith("Want me to look into it?")
    # ...and "yes" to that asks for the recorded failure, where it was small talk for the brain.
    assert rt.intent_router.route("yes please", rt.session).intent is IntentKind.DIAGNOSTIC
    rt.session.pending_offer = None
    assert rt.intent_router.route("yes please", rt.session).intent is not IntentKind.DIAGNOSTIC


def test_a_goal_not_reached_is_told_in_plain_words_with_what_was_done(tmp_path):
    """Live 2026-12-09: "I couldn’t complete that. Task failed. 2 verified steps. Goal: put that in a file ... Check: No
    separate goal criteria were supplied. Last result: ... Stopping reason: states.md was never created"."""
    from app.intent.models import RequestIntent
    from app.observed_reply import unfinished_reply
    from tests.test_assistant_service import runtime

    rt = runtime(tmp_path)
    history = [_step("file_exists", {"path": "docs", "exists": True, "type": "folder"})]
    outcome = SimpleNamespace(complete=False, history=history, needs_user_input=False, cancelled=False,
                              reason="states.md was never created",
                              summary="Task failed. 2 verified steps.\nGoal: x.\nCheck: No separate goal criteria were supplied.")
    said = rt.assistant._outcome_response(RequestIntent(IntentKind.ACTION, 0.9, "put that in states.md"), outcome)
    assert said.startswith("I couldn't finish that: states.md isn’t there.")
    assert not re.search(r"Goal:|Check:|criteria|Stopping reason|verified", said)
    assert "20 in one go" in unfinished_reply([], "Task failed during planning: ValueError: Plan needs 25 steps but the task "
                                                  "budget is 20; shorten the task before executing it.")
    assert unfinished_reply([], "Task failed during planning: KeyError: 'x'") == "I couldn't finish that."


def test_his_words_are_said_back_to_him():
    from app.observed_reply import said_back

    assert said_back("email my landlord and remind me") == "email your landlord and remind you"
    assert said_back("clear your cache") == "clear my cache"
    assert said_back("send ours to us") == "send yours to you"


def test_a_yes_to_the_offer_after_a_failure_tells_what_the_record_shows(tmp_path):
    from app.agent.core import TaskOutcome
    from tests.test_assistant_service import runtime

    rt, seen = runtime(tmp_path), []
    history = [_step("read_file", None, passed=False, error="PermissionError: the file is open in another program",
                     arguments={"path": "sales.csv"})]
    rt.session.last_task = TaskOutcome("t1", "add up sales.csv", False, "Task failed.", [], history, reason="read_file failed")
    rt.session.pending_offer = {"kind": "diagnose"}
    said = rt.assistant.handle("yes please").display_response
    assert said.startswith("I couldn't finish that") and "retry can revise" not in said      # no brain: the plain words

    def generate(messages, **kwargs):
        seen.append(messages[-1]["content"])
        return SimpleNamespace(content="I was reading sales.csv, and another program has it open. Close it and I'll add it up.")

    rt.model = SimpleNamespace(generate=generate)
    rt.session.pending_offer = {"kind": "diagnose"}
    assert "another program has it open" in rt.assistant.handle("look into it").display_response
    assert "sales.csv" in seen[0] and "open in another program" in seen[0]


@pytest.mark.parametrize("goal, starts", [
    ("what's the cheapest book on https://books.example?", "I couldn't find that out: "), ("which holidays are on https://gov.example?", "I couldn't find that out: "),
    ("does the page mention refunds", "I couldn't find that out: "), ("scrape the prices from https://books.example", "I couldn't scrape the prices from https://books.example: "),
    ("can you open the page", "I couldn't can you open the page: "[:9]),
])
def test_a_question_that_failed_is_not_said_back_as_something_to_do(goal, starts):
    from app.observed_reply import explain_failure

    said = explain_failure(goal, [{"tool": "page_data", "arguments": {}, "result": {"success": False, "error": "ConnectionError: the site did not answer"}, "verification": {"passed": False}}])
    assert said.startswith(starts) and "couldn't what" not in said and "couldn't which" not in said and "couldn't does" not in said
