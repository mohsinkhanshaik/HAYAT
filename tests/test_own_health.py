"""How HAYAT is: the real check answers, whoever asks and however (found in the running app, 2026-12-10).

"/doctor" in the chat box went to the brain, which wrote "Running diagnostics now... All 680 tools, zero missing, zero
broken", and "Check that all your systems work" got "I just ran /doctor, everything's clean". Nothing had run. The
command box did run the check, for three minutes, and then showed other tools' log lines instead of the report.
"""
from types import SimpleNamespace

import pytest

from app import cli, doctor, execution_truth
from app.intent.router import IntentRouter
from app.storage.manager import StorageManager
from tests.test_assistant_service import runtime

REPORT = {"ready": False, "summary": {"ready": 2, "degraded": 1, "error": 1}, "attention": ["voice", "jobs"], "checks": {
    "memory": {"status": "ready", "detail": {"rows": 3}},
    "cost_policy": {"status": "ready", "detail": {"mode": "ZERO-COST"}},
    "voice": {"status": "degraded", "detail": {"available": False, "installed": False}},
    "jobs": {"status": "error", "detail": "RuntimeError: the job file   is locked"}}}


@pytest.mark.parametrize("text", [
    "Check that all your systems work.", "run a self check", "run diagnostics", "Run a health check on yourself", "check your health",
    "are all your tools working?", "test all your tools", "are you working properly?", "is anything wrong with you?", "can you check yourself"])
def test_a_question_about_hayats_own_health_goes_to_the_real_check(text):
    assert IntentRouter().route(text).control == "HEALTH_CHECK"


@pytest.mark.parametrize("text", [
    "run a health check on the website", "run diagnostics on my wifi", "check your work", "check your email", "is everything working?",
    "check that all your sources are right", "are your tools better than chatgpt's?", "are you working on something?", "are you ok?"])
def test_other_checks_are_not_about_hayats_own_health(text):
    assert IntentRouter().route(text).control != "HEALTH_CHECK"


def test_the_answer_is_what_the_check_found_and_the_brain_is_not_asked(tmp_path, monkeypatch):
    rt = runtime(tmp_path)
    rt.conversation = SimpleNamespace(session_id="shared-session", reply=lambda *a, **k: pytest.fail("the brain answered for the check"))
    monkeypatch.setattr(doctor, "inspect_runtime", lambda checked: REPORT if checked is rt else pytest.fail("another runtime"))
    said = rt.assistant.handle("Check that all your systems work.").display_response
    assert "I checked 4 of my parts just now. 2 are ready; 2 need a look:" in said
    assert "- voice: not available and not installed" in said and "- jobs: RuntimeError: the job file is locked" in said
    assert "No paid service can be reached" in said and "does not test how good" in said


def test_nothing_is_called_fine_that_was_not():
    fine = {"ready": True, "summary": {"ready": 1, "degraded": 0, "error": 0}, "attention": [], "checks": {"memory": {"status": "ready", "detail": {}}}}
    assert "All of them are ready." in doctor.in_words(fine) and "paid" not in doctor.in_words(fine)
    assert "All of them" not in doctor.in_words(REPORT)


def test_an_invented_run_of_the_check_is_taken_back():
    said = "I just ran /doctor. The memory holds 12 notes."
    text, verdicts = execution_truth.enforce(said, request="how are you feeling?")
    assert "I just ran /doctor" not in text and "The memory holds 12 notes." in text and verdicts
    assert not execution_truth.claims("I haven't run /doctor yet. If I ran /doctor, you would see its report.")


def test_commands_come_back_as_text_for_a_window_and_print_in_the_terminal(capsys):
    rt = SimpleNamespace(status_text=lambda: "AI Ready", memory=SimpleNamespace(stats=lambda: "12 notes"))
    assert cli.command_output(rt, "/status") == "AI Ready" and cli.command_output(rt, "/memory") == "12 notes"
    assert "/doctor" in cli.command_output(rt, "/help")
    assert "not a command I know" in cli.command_output(rt, "/nonsense")
    assert "+ New chat" in cli.command_output(rt, "/newchat")
    assert capsys.readouterr().out == ""
    assert cli.handle_basic_command(rt, "/status") and capsys.readouterr().out == "AI Ready\n"


def test_the_check_does_not_count_every_file_on_the_drive(tmp_path, monkeypatch):
    """Storage alone took three minutes: the project folder held 2.4 million old test files."""
    monkeypatch.setattr(StorageManager, "_scan", lambda self: pytest.fail("counted every file"))
    report = doctor.inspect_runtime(SimpleNamespace(storage=StorageManager({}, tmp_path), registry=SimpleNamespace(names=lambda: [])))
    assert report["checks"]["storage"]["status"] == "ready", report["checks"]["storage"]
