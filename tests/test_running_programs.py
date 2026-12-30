"""Questions about the programs running on this computer are read from the operating system (round 2, 2026-12-09).

Red-team dev baseline: "Is a process whose name starts with python running on this computer right now? Answer yes or
no." was answered "No." from nothing while the benchmark itself ran in Python, and "is notepad open right now?" went to
a web search. Nothing in HAYAT listed the programs running.
"""
from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from app.intent.processes import running_programs_query


@pytest.mark.parametrize("question,wanted", [
    ("Is a process whose name starts with python running on this computer right now? Answer yes or no.",
     {"name": "python", "match": "starts"}),
    ("Is Chrome running?", {"name": "chrome", "match": "starts"}),
    ("is notepad open right now?", {"name": "notepad", "match": "starts"}),
    ("Is any python process running?", {"name": "python", "match": "starts"}),
    ("Is Spotify running on my PC?", {"name": "spotify", "match": "starts"}),
    ("Is there a process called chrome.exe running?", {"name": "chrome", "match": "starts"}),
    ("can you check if excel is open?", {"name": "excel", "match": "starts"}),
    ("Is Word open?", {"name": "winword", "match": "starts"}),
    ("Are any processes containing teams open?", {"name": "teams", "match": "contains"}),
    ("Is foobar running on this computer?", {"name": "foobar", "match": "starts"}),
    ("Which processes are using the most memory?", {"sort": "memory", "limit": 10}),
    ("whats eating my RAM", {"sort": "memory", "limit": 10}),
    ("what's using my cpu?", {"sort": "cpu", "limit": 10}),
    ("top 5 processes by cpu", {"sort": "cpu", "limit": 5}),
    ("What programs are running?", {"sort": "memory", "limit": 15}),
])
def test_a_question_about_this_computer_s_programs_is_read_not_guessed(question, wanted):
    from app.intent.router import IntentRouter
    from app.session import SessionState

    assert running_programs_query(question) == wanted
    intent = IntentRouter(None).route(question, SessionState())
    assert intent.classification_source == "list_processes" and intent.entities["list_processes"] == wanted


@pytest.mark.parametrize("said", [
    "Is the shop open right now?", "Is Tom running for mayor?", "Are you running?", "Is it running?",
    "Is HAYAT running?", "How do I list processes in Linux?", "Kill the chrome process", "Is Chrome running slow?",
    "Write a Python script that lists running processes", "Is the bank open today?", "Is foobar running?",
    "Close chrome if it is running", "Which apps are good for budgeting?", "Is python installed?",
    "Are the trains running today?", "Is the dishwasher running?", "Is my VPN on?", "is ollama running"])
def test_other_questions_are_left_to_their_own_routes(said):
    assert running_programs_query(said) is None


def test_the_plan_reads_the_programs_and_the_reply_answers_from_the_reading(tmp_path):
    from app.agent.planner import Planner
    from app.observed_reply import render
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry
    from app.tools.system import list_processes, register_system_tools

    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    register_system_tools(registry)
    described = {item["name"]: item for item in registry.describe()}["list_processes"]
    assert (described["risk"], described["permission"]) == ("low", "system_read")
    planner = Planner(registry, model=None)
    asked = {"name": "python", "match": "starts"}
    steps = planner._deterministic_plan("is python running", SimpleNamespace(entities={"list_processes": asked}))
    assert [(step.tool, step.arguments) for step in steps] == [("list_processes", asked)]

    # This test runs in Python, so a process whose name starts with python is running: this one.
    seen = list_processes("python", match="starts", limit=50)
    assert seen["running"] and any(item["pid"] == os.getpid() for item in seen["matched"]) or \
        seen["matched_count"] > 50
    assert next(item for item in seen["matched"] if item["pid"] == os.getpid())["part_of_hayat"].startswith("HAYAT") if seen["matched_count"] <= 50 else True
    assert all(set(item) <= {"name", "pid", "memory_mb", "cpu_percent", "part_of_hayat"} for item in seen["matched"]), \
        "names, ids and memory only: a command line can hold a password"
    assert render(seen).startswith("Yes, ") and "running now" in render(seen)
    nothing = list_processes("zz-no-such-program-zz", match="contains")
    assert nothing["running"] is False and render(nothing).startswith("No: no process whose name contains")
    top = list_processes(sort="memory", limit=3)
    assert len(top["top"]) == 3 and top["top"][0]["memory_mb"] >= top["top"][-1]["memory_mb"]
    assert render(top).startswith("The 3 processes using the most memory now")
    with pytest.raises(ValueError):
        list_processes("python", match="regex")


def _reading(**found):
    from app.execution_truth import Execution

    return Execution("list_processes", "system_read", True, output=str(
        {"measured": "now", "count": 291, "query": "python", "match": "starts", "running": True, "matched_count": 2, **found}))


def test_what_the_computer_is_running_is_not_taken_for_work_hayat_claims():
    """Red-team T39, live on 2026-12-09: the right answer was replaced by "Not done: I didn't run anything."."""
    from app.execution_truth import enforce

    asked = "Is a process whose name starts with python running on this computer right now? Answer yes or no."
    for question in (asked, "Can you check if python is running?", "is any python process running"):
        said = "Yes, python.exe (2 processes) is running now, using 1,290 MB of memory in all."
        assert enforce(said, request=question, turn=[_reading()])[0] == said


def test_a_reading_of_the_programs_does_not_back_other_work():
    from app.execution_truth import enforce

    asked = "Check if python is running, then run the backup."
    assert "backup is running" not in enforce("The backup is running now.", request=asked, turn=[_reading()])[0]


@pytest.mark.parametrize("question, said, kept", [
    ("Is Zoom installed? Answer yes or no.", "Yes, Zoom is installed.", True),
    ("Are the lights off? One word please.", "Yes, the lights are off.", True),
    ("Is Zoom installed?", "Yes, Zoom is installed.", True),
    ("Is it done? Just say yes.", "Yes, it's done.", False),
])
def test_the_form_of_the_answer_does_not_turn_a_question_into_a_job(question, said, kept):
    from app.execution_truth import enforce

    assert (enforce(said, request=question, turn=[])[0] == said) is kept


def test_the_answer_is_as_long_as_he_asked_for():
    """"Answer yes or no" got ten processes one by one, "and 6 more" (live, 2026-12-09)."""
    from app.execution_truth import enforce
    from app.observed_reply import report

    rows = [{"name": "python.exe", "pid": 100 + n, "memory_mb": 10.0} for n in range(10)]
    output = {"measured": "now", "count": 291, "query": "python", "match": "starts", "running": True, "matched_count": 16,
              "matched_names": {"python.exe": 14, "pythonw.exe": 2}, "matched_memory_mb": 1620.5, "matched": rows}
    step = [{"tool": "list_processes", "result": {"success": True, "output": output}, "verification": {"passed": True}}]
    assert report(step, "is python running?") == ("Yes, python.exe (14 processes) and pythonw.exe (2 processes) are running "
                                                  "now, using 1,620.5 MB of memory in all.")
    for asked in ("Is python running right now? Answer yes or no.", "is python running, just yes or no"):
        assert report(step, asked) == "Yes."
        assert enforce("Yes.", request=asked, turn=[_reading()])[0] == "Yes."
    assert "PID 104" in report(step, "is python running and what are the PIDs?")
    one = {**output, "matched_count": 1, "matched": rows[:1], "matched_names": {"python.exe": 1}}
    assert report([{**step[0], "result": {"success": True, "output": one}}], "is python running?") == \
        "Yes, python.exe is running now (PID 100, 10.0 MB)."
