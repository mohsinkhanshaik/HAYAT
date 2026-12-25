"""What the live test of 15 December 2026 found in the running app (conversation, code runs, the window, background checks).

The app was started through HAYAT.lnk and driven through its window. Each test here holds one finding: a follow-up
about the form of an answer filed as a new topic, a request to run tests answered in chat with invented results, a
plan drawn as code, background checks refused by the chat's call budget, the radar failing for want of a location,
the first question cut off while the brain loaded, and raw UTC times in the task list.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx

from app.execution_truth import claims
from app.gui_explorer import local_time
from app.gui_rich import reads_as_data, turn_activities
from app.intent.models import IntentKind
from app.intent.router import IntentRouter
from app.safety.permissions import PermissionManager
from app.tools.registry import ToolRegistry, own_budget
from app.topics import ConversationTopics, reshapes_answer, subject_phrase
from tests.test_capabilities import runtime as runtime  # noqa: F401 (the fixture)

START = datetime(2026, 12, 15, 17, 20, tzinfo=UTC)

PLAN = ("A solid one-month plan looks like this:\n\n"
        "Week 1 — Foundations: Work through The Rust Programming Language (the official book, free online). Do every "
        "exercise. Focus on ownership, borrowing, and lifetimes.\n\n"
        "Week 2 — Practice by building: Build small CLI tools. Use `cargo` to scaffold each one. You'll hit real "
        "errors and learn how to read compiler messages.")


# ------------------------------------------------------------------ conversation


def test_asking_for_the_last_answer_in_another_form_stays_in_its_topic_and_the_next_follow_up_reads_right(tmp_path):
    store = ConversationTopics(tmp_path / "t.db")
    rust = store.decide("s", "what's a good way to learn Rust in a month?", now=START)
    store.observe_reply(rust, PLAN, session_id="s", now=START + timedelta(seconds=40))
    shorter = store.decide("s", "too long, give me just the first week as 3 bullet points",
                           now=START + timedelta(minutes=2))
    assert shorter.relation == "continue" and shorter.topic_id == rust.topic_id
    assert "refines the last answer" in shorter.reasons
    store.observe_reply(shorter, "- Read chapters 1-6\n- Do the exercises\n- Build one tiny CLI tool", session_id="s",
                        now=START + timedelta(minutes=2, seconds=30))
    python = store.decide("s", "and for python?", now=START + timedelta(minutes=4))
    assert python.topic_id == rust.topic_id
    assert python.query == "a good way to learn python in a month"
    assert python.anchored == "what's a good way to learn python in a month?"
    assert "too long" not in python.anchored


def test_form_words_alone_reshape_the_answer_but_a_named_subject_does_not():
    for text in ("too long, give me just the first week as 3 bullet points", "summarise that in 2 lines",
                 "give me an example", "explain step by step"):
        assert reshapes_answer(text), text
    for text in ("list the planets", "what is the longest river?", "show me the first 10 primes", "and for python?",
                 "short story about a dragon", "let's talk about something else: the shortest route to Paris"):
        assert not reshapes_answer(text), text


def test_a_check_request_is_titled_by_what_it_checks():
    assert subject_phrase("Check that all your systems work") == "all your systems work"
    assert subject_phrase("what is the GDP forecast for India?") == "GDP forecast for India"


# ------------------------------------------------------------------ code that is to be run


def test_asking_for_the_tests_to_be_run_is_work_to_do_and_writing_code_alone_is_an_answer():
    router = IntentRouter()
    run = ("Write a Python function longest_palindrome(s) that runs in O(n) time using Manacher's algorithm, add 6 "
           "unit tests including edge cases, then run the tests and tell me the result.")
    assert router.route(run).intent == IntentKind.CODING
    assert router.route("write a sort function and execute the tests").intent == IntentKind.CODING
    written = router.route("Write a Python function that checks if a number is prime")
    assert written.intent == IntentKind.QUESTION and written.classification_source == "code_answer"


def test_a_test_report_in_headline_form_is_a_claim_that_tests_ran():
    request = "write it and run the tests"
    for text in ("Test results: All 6 passed ✅", "Ran 6 tests in 0.001s", "5 passed, 1 failed", "Results: 6/6 passed"):
        assert [claim.kind for claim in claims(text, request)] == ["run"], text
    for text in ("The algorithm runs in linear time.", "Here are 6 tests that cover the edge cases."):
        assert claims(text, request) == [], text


# ------------------------------------------------------------------ the window


def test_a_plan_under_a_heading_is_prose_and_a_listing_is_data():
    assert not reads_as_data(PLAN.partition("\n")[2])
    assert reads_as_data("  - tts.py\n  - vad.py")
    assert reads_as_data("report.pdf  2.1 MB\nnotes.txt  4 KB")
    assert not reads_as_data("```python\nprint(1)\n```")


def test_only_the_turns_own_work_is_shown_as_its_steps():
    running = [{"activity_id": "a", "label": "network_guard", "turn_id": None, "task_id": None},
               {"activity_id": "b", "label": "thinking", "turn_id": "turn-1", "task_id": None},
               {"activity_id": "c", "label": "research", "turn_id": None, "task_id": "task-7"}]
    assert [item["activity_id"] for item in turn_activities(running)] == ["b", "c"]


def test_task_times_are_shown_as_local_clock_times():
    stamp = "2026-12-16T01:39:00.902438+00:00"
    shown = local_time(stamp)
    moment = datetime.fromisoformat(stamp).astimezone()
    assert shown == f"{moment:%b} {moment.day}, {moment:%I:%M %p}".replace(" 0", " ")
    assert "T01:39" not in shown and "+00:00" not in shown
    assert local_time("not a time") == "not a time"


# ------------------------------------------------------------------ background work and the call budget


def _registry(tmp_path):
    registry = ToolRegistry(PermissionManager({"default": "ALLOW"}, tmp_path))
    registry.budget.max_calls_per_tool = 2
    return registry


def test_the_windows_network_check_keeps_running_after_the_chat_budget_is_spent(tmp_path, monkeypatch):
    from app import gui_network

    registry = _registry(tmp_path)
    calls = []
    registry.register("network_guard", "guard", {"type": "object"}, "low", "system_read",
                      lambda: calls.append(1) or {"new": []})
    for _ in range(2):
        assert registry.execute("network_guard").success
    assert not registry.execute("network_guard").success          # the chat's budget for it is spent
    gui = SimpleNamespace(runtime=SimpleNamespace(registry=registry, authority=SimpleNamespace(privacy_mode=False)),
                          _append=lambda *args: None)
    monkeypatch.setattr(gui_network.concurrency, "thread", lambda target, **_kw: SimpleNamespace(start=target))
    monkeypatch.setattr(gui_network.time, "monotonic", lambda: 10_000.0)
    gui._network_guard = {"next": 0.0, "busy": False, "results": __import__("queue").Queue()}
    for _ in range(5):
        gui._network_guard["next"] = 0.0
        gui_network.guard_tick(gui)
        gui_network.guard_tick(gui)                               # takes the result, frees the next run
    assert len(calls) == 2 + 5
    assert registry.budget.counts["network_guard"] == 2           # the chat's budget is neither used nor reset


def test_own_budget_works_for_a_registry_without_scopes():
    with own_budget(SimpleNamespace()):
        pass


class _Located:
    """A registry with the location tool and the radar, recording what ran."""

    def __init__(self, location):
        self.location, self.ran = location, []

    def names(self):
        return {"device_location", "intelligence_radar"}

    @contextmanager
    def budget_scope(self):
        self.ran.append("scope")
        yield

    def execute(self, name, arguments=None):
        self.ran.append(name)
        if name == "device_location":
            return SimpleNamespace(success=True, output=self.location, error="")
        return SimpleNamespace(success=True, error="", output={
            "home": {"latitude": 12.5, "longitude": 45.5, "name": "Sample City"}, "hazards": [], "total": 0,
            "radius_km": 500})


def test_an_unknown_location_is_shown_as_such_and_the_radar_is_not_run(monkeypatch):
    from app import gui_radar

    monkeypatch.setattr(gui_radar.concurrency, "thread", lambda target, **_kw: SimpleNamespace(start=target))
    registry = _Located({"available": False, "summary": "No position from Windows."})
    reader = gui_radar.RadarReader(registry)
    reader.read()
    view = reader.take()
    assert view["unlocated"] and "not known" in view["error"]
    assert registry.ran == ["scope", "device_location"]           # no radar call, so no failure to record
    located = _Located({"latitude": 12.5, "longitude": 45.5})
    reader = gui_radar.RadarReader(located)
    reader.read()
    assert reader.take()["home"]["name"] == "Sample City"
    assert located.ran == ["scope", "device_location", "intelligence_radar"]
    reader.read()                                                  # "here" is known now: no second location read
    reader.take()
    assert located.ran[-2:] == ["scope", "intelligence_radar"]


# ------------------------------------------------------------------ the first question after a start


def test_a_request_waits_for_a_model_that_is_still_loading_but_not_for_one_that_is_loaded(monkeypatch):
    from app.models import local
    from app.models import streaming

    provider = local.OllamaProvider("http://127.0.0.1:11435", "hayat:latest")
    seen = []
    monkeypatch.setattr(streaming, "post_cancellable", lambda endpoint, payload, timeout: seen.append(timeout) or {})
    loaded = {"models": []}

    def get(url, **_kw):
        return httpx.Response(200, json=loaded, request=httpx.Request("GET", url))

    monkeypatch.setattr(local.httpx, "get", get)
    provider._post_recovering("http://127.0.0.1:11435/api/chat", {})
    loaded["models"] = [{"name": "hayat:latest"}]
    provider._post_recovering("http://127.0.0.1:11435/api/chat", {})
    assert seen == [local.OllamaProvider.COLD_LOAD_TIMEOUT, provider.timeout]
    monkeypatch.setattr(local.httpx, "get", lambda url, **_kw: (_ for _ in ()).throw(httpx.ConnectError("down")))
    provider._post_recovering("http://127.0.0.1:11435/api/chat", {})
    assert seen[-1] == provider.timeout                            # unknown: the usual limit


# ------------------------------------------------------------------ the network guard on another network


def test_the_first_look_at_another_network_is_a_baseline_and_later_newcomers_are_reported(tmp_path):
    from app.network import DeviceBook

    book = DeviceBook(tmp_path)
    home = [{"mac": "aa:aa:aa:aa:aa:01", "ip": "192.0.2.1", "role": "router"},
            {"mac": "aa:aa:aa:aa:aa:02", "ip": "192.0.2.20", "role": "device"}]
    assert book.observe(home, "192.0.2.10", "t1", router="aa:aa:aa:aa:aa:01")["baseline"]
    away = [{"mac": "bb:bb:bb:bb:bb:01", "ip": "198.51.100.1", "role": "router"},
            {"mac": "bb:bb:bb:bb:bb:02", "ip": "198.51.100.38", "role": "device"},
            {"mac": "bb:bb:bb:bb:bb:03", "ip": "198.51.100.45", "role": "device"}]
    first_away = book.observe(away, "198.51.100.10", "t2", router="bb:bb:bb:bb:bb:01")
    assert first_away["baseline"] and first_away["new"] == []
    later = book.observe([*away, {"mac": "bb:bb:bb:bb:bb:04", "ip": "198.51.100.62", "role": "device"}],
                         "198.51.100.10", "t3", router="bb:bb:bb:bb:bb:01")
    assert not later["baseline"] and [row["ip"] for row in later["new"]] == ["198.51.100.62"]
    newcomer_at_home = book.observe([*home, {"mac": "aa:aa:aa:aa:aa:03", "ip": "192.0.2.30", "role": "device"}],
                                    "192.0.2.10", "t4", router="aa:aa:aa:aa:aa:01")
    assert [row["ip"] for row in newcomer_at_home["new"]] == ["192.0.2.30"]


# ------------------------------------------------------------------ the hard probe of the same day


def test_pasted_code_with_a_fix_and_run_request_is_coding_work_and_without_run_an_answer():
    router = IntentRouter()
    pasted = ("This has a bug: def median(xs): xs.sort(); return xs[len(xs)//2] -- fix it for even lengths and empty "
              "lists, write tests, run them and tell me the result.")
    decision = router.route(pasted)
    assert decision.intent == IntentKind.CODING and decision.classification_source == "code_run"
    fix_only = router.route("This has a bug: def median(xs): xs.sort(); return xs[len(xs)//2] -- fix it for even lengths")
    assert fix_only.intent == IntentKind.QUESTION and fix_only.classification_source == "code_answer"


def test_a_word_inside_pasted_code_is_no_request():
    from app.code_completion import code_task

    assert not code_task("```python\nimport subprocess\nprint(subprocess.run(['ollama', 'ps']).stdout)\n```")
    assert code_task("Why does this fail? ```python\nprint(1/0)\n``` fix it")


def test_a_request_that_only_refers_back_is_read_with_the_conversation_not_as_a_capability_question():
    router = IntentRouter()
    vague = router.route("can you make it work with the other one?")
    assert vague.intent == IntentKind.CONVERSATION and vague.classification_source == "refers_back"
    for question in ("is it possible for you to search the web?", "can you read PDFs?", "can you scrape websites?"):
        decision = router.route(question)
        assert decision.intent == IntentKind.CONTROL and decision.control == "CAPABILITY", question


def test_a_finished_translation_in_other_scripts_is_not_sent_back_and_a_cut_off_sentence_still_is():
    from app.answers import _ends_finished

    translation = ("Telugu: సమావేశం గురువారం మధ్యాహ్నానికి మార్చబడింది\n"
                   "Urdu: میٹنگ جمعرات دوپہر کو منتقل کر دی گئی")
    assert _ends_finished(translation)
    assert _ends_finished("बैठक गुरुवार दोपहर तक स्थानांतरित कर दी गई है और सभी को इसकी सूचना दे दी गई है।")
    assert _ends_finished("Here are the steps you need to follow for the setup:\n- Install the tools\n- Run the script")
    assert not _ends_finished("The meeting was moved because the team needed more time to prepare the quarterly "
                              "figures and also because the")
    assert not _ends_finished("This is a long explanation that keeps going and going without any final mark at its end")


def test_a_continuation_that_only_says_the_answer_was_whole_is_not_added_to_it(tmp_path):
    from app.agent.conversation import ConversationService
    from app.memory.database import MemoryDatabase
    from tests.test_executive_invention import ScriptedModel

    memory = MemoryDatabase(tmp_path / "c.db")
    memory.initialize()
    first = ("The meeting moved to Thursday afternoon because the venue was booked on Wednesday, and everyone on "
             "the team agreed that the new time works better for the people who travel in from the other office and")
    chat = ConversationService(ScriptedModel(first, "Both translations are complete — nothing was cut off.",
                                             "Both answers are complete.", first), memory, "whole")
    reply = chat.reply("why was the meeting moved?")
    shown = getattr(reply, "display_text", None) or getattr(reply, "content", "")
    assert "nothing was cut off" not in shown and "complete" not in shown.split("office and")[-1]


# ------------------------------------------------------------------ the live conversation sets of the same day


def test_a_true_limit_with_its_reason_is_not_corrected_into_a_dangling_reply(runtime, monkeypatch):
    """chat_hard, "no calendar access": "I can't check your calendar right now — no account is connected yet." was
    treated as a false denial and asked again; the second reply began "Once you link one ..." (live, 2026-12-15)."""
    from app.tools import introspection

    question = "what's on my calendar tomorrow?"
    answer = ("I can't check your calendar right now — no account is connected yet. Connect Google or Microsoft in "
              "Accounts & sign-in and ask again.")
    # Where calendar tools are registered (the owner's runtime), the detector calls this a denial.
    monkeypatch.setattr(introspection, "denies_a_real_capability", lambda registry, text: "check your calendar")
    monkeypatch.setattr(runtime.accounts, "status", lambda key="": {"connected": []})
    assert runtime.assistant._correct_capability_denial(question, answer, capability="conversation") == answer
    monkeypatch.setattr(runtime.accounts, "status", lambda key="": {"connected": ["Google"]})
    assert runtime.assistant._correct_capability_denial(question, answer, capability="conversation") != answer


# ------------------------------------------------------------------ the second hard probe


_TESTS_RAN = {"stdout": "", "stderr": "........\n" + "-" * 70 + "\nRan 8 tests in 0.001s\n\nOK\n", "exit_code": 0,
              "timed_out": False, "stdout_truncated": False, "stderr_truncated": False, "script": "D:/x/median.py"}


def _written_and_run():
    return [{"tool": "write_file", "description": "Write median.py with its tests",
             "result": {"success": True, "output": {"path": "D:/x/median.py", "bytes": 1592, "exists": True}},
             "verification": {"passed": True}},
            {"tool": "python_execute_file", "description": "Run the tests",
             "result": {"success": True, "output": dict(_TESTS_RAN)}, "verification": {"passed": True}}]


def test_a_test_run_reported_on_stderr_is_shown_and_a_write_is_no_existence_check():
    from app.observed_reply import report

    shown = report(_written_and_run(), goal="fix it, write tests and run them")
    assert "Ran 8 tests" in shown and "OK" in shown
    assert "printed nothing" not in shown and "exists" not in shown


def test_a_task_that_ran_a_program_is_answered_with_what_it_ran_not_only_the_file_it_wrote():
    from app.assistant import AssistantService

    service = AssistantService.__new__(AssistantService)
    service.runtime = SimpleNamespace(model=None)
    outcome = SimpleNamespace(complete=True, needs_user_input=False, history=_written_and_run())
    for goal in ("Write a median function with tests, and run them.",
                 "This has a bug: def median(xs): ... -- fix it, write tests, run them and tell me the result."):
        intent = SimpleNamespace(success_criteria=[], entities={}, goal=goal, intent=IntentKind.CODING, is_action=True)
        answer = service._outcome_response(intent, outcome)
        assert "Ran 8 tests" in answer, goal
        assert "median.py" in answer, goal


def test_a_translation_under_its_label_line_is_finished():
    from app.answers import _ends_finished

    assert _ends_finished("Here are the translations for \"the meeting moved to Thursday afternoon\":\nTelugu:\n"
                          "సమావేశం గురువారం మధ్యాహ్నానికి మార్చబడింది\nUrdu:\nمیٹنگ جمعرات دوپہر کو منتقل ہو گئی")


def test_work_asked_for_inside_the_calculator_keeps_its_controls_and_the_rule_to_use_them(runtime):
    from app.agent.planner import Planner

    planner = Planner(runtime.registry)
    found = set(planner._candidate_tools("open the calculator and work out 1234 times 5678"))
    assert {"ui_read", "ui_type", "ui_click"} <= found and "computer_type" in found
    assert not {"ui_read", "ui_type"} & set(planner._candidate_tools("open the calculator"))


def test_a_new_program_the_request_does_not_place_is_planned_into_output_code(runtime):
    import json

    from app.agent.planner import Planner
    from app.models.base import ModelProvider, ModelResponse

    seen = []

    class Capturing(ModelProvider):
        name = "capture"

        def list_models(self):
            return ["capture"]

        def generate(self, messages, **kwargs):
            seen.append(json.loads(messages[-1].content)["rules"])
            return ModelResponse('{"steps":[]}', "capture", "capture")

    planner = Planner(runtime.registry, Capturing())
    try:
        planner.create_plan("This has a bug: def median(xs): xs.sort(); return xs[len(xs)//2] -- fix it, write tests, "
                            "run them and tell me the result.")
    except Exception:  # an empty plan may be refused; the prompt is what is checked
        pass
    assert seen and any("output/code/" in rule for rule in seen[0])


def test_a_reply_kept_with_its_topic_keeps_its_lines(tmp_path):
    """A restored exchange goes back to the brain: stored as one line, the next day's answer copied it as one paragraph
    (live, 2026-12-16)."""
    store = ConversationTopics(tmp_path / "t.db")
    decision = store.decide("s", "what's a good way to learn Rust in a month?", now=START)
    store.observe_reply(decision, PLAN + "\n\n\n\nThe key is daily practice.", session_id="s",
                        now=START + timedelta(seconds=30))
    kept = [row["text"] for row in store.messages(decision.topic_id) if row["role"] == "assistant"][-1]
    assert "\n\nWeek 1 — Foundations" in kept and "\n\nWeek 2" in kept
    assert "\n\n\n" not in kept and "  " not in kept


def test_a_named_window_that_appears_a_moment_after_launch_is_found(monkeypatch):
    from app.tools import ui_automation

    class Window:
        def __init__(self, title):
            self.title = title

        def window_text(self):
            return self.title

    calls = []

    class Desktop:
        def windows(self, **_kw):
            calls.append(1)
            return [Window("Calculator")] if len(calls) >= 3 else [Window("Untitled - Notepad")]

    monkeypatch.setattr(ui_automation.time, "sleep", lambda seconds: None)
    found = ui_automation.UIAutomation(Desktop).window("calculator")
    assert found.window_text() == "Calculator" and len(calls) == 3


def test_windows_are_listed_through_win32_and_only_the_chosen_one_is_opened_for_ui_automation(monkeypatch):
    """From a worker thread, UI Automation asked of every window also asked this process's own, which only the GUI
    thread answers: the list came back empty with Calculator in front (live, 2026-12-16)."""
    import os

    from app.tools import ui_automation

    monkeypatch.setattr(ui_automation, "_top_level_windows", lambda: [
        (11, "HAYAT · Private Local AI", os.getpid()), (12, "Tk helper", os.getpid()),
        (21, "Untitled - Notepad", 1001), (22, "Calculator", 1002)])
    opened = []

    class Desktop:
        def windows(self, **_kw):
            raise AssertionError("every window was asked through UI Automation")

        def window(self, handle):
            opened.append(handle)
            return SimpleNamespace(wrapper_object=lambda: f"wrapper {handle}")

    automation = ui_automation.UIAutomation()
    monkeypatch.setattr(automation, "desktop", lambda: Desktop())
    assert automation.window("calculator") == "wrapper 22" and opened == [22]
    assert automation.window() == "wrapper 21"          # the front window that is not HAYAT's own


def test_an_applications_windows_are_listed_through_win32_without_hayats_own(monkeypatch):
    import os

    from app.windows import top_windows
    from app.windows.applications import WindowsApplicationController

    monkeypatch.setattr(top_windows, "top_level_windows", lambda: [
        (11, "HAYAT · Private Local AI", os.getpid()), (12, "Calculator", os.getpid()),
        (21, "Calculator", 1002), (22, "Untitled - Notepad", 1003)])
    monkeypatch.setattr(top_windows, "window_enabled", lambda handle: True)
    found = WindowsApplicationController().windows("calculator")
    assert [(row["handle"], row["title"], row["visible"]) for row in found] == [(21, "Calculator", True)]
    state = WindowsApplicationController().state("calculator")
    assert state["running"] is True and state["window"]["title"] == "Calculator"


def test_a_program_read_back_is_the_answer_not_that_its_window_is_open():
    from app.assistant import AssistantService

    read = {"window": "Calculator", "text": "System\nCalculator\nExpression is 1234 × 5678=\nDisplay is 7,006,652\n"
                                            "Memory controls"}
    outcome = SimpleNamespace(complete=True, needs_user_input=False, history=[
        {"tool": "launch_application", "result": {"success": True, "output": {"application": "calculator",
                                                                               "running": True}},
         "verification": {"passed": True}},
        {"tool": "computer_type", "result": {"success": True, "output": {"typed_characters": 10}},
         "verification": {"passed": True}},
        {"tool": "ui_read", "result": {"success": True, "output": read}, "verification": {"passed": True}}])
    intent = SimpleNamespace(success_criteria=[SimpleNamespace(type="application_window_exists")],
                             entities={"application": "calculator"}, goal="open the calculator and work out 1234 times 5678",
                             intent=IntentKind.COMPUTER_CONTROL, is_action=True)
    service = AssistantService.__new__(AssistantService)
    service.runtime = SimpleNamespace(model=None)
    assert service._outcome_response(intent, outcome) == "Calculator shows 1234 × 5678 = 7,006,652."


def test_key_names_are_read_as_people_and_models_write_them():
    import pytest

    from app.tools.computer import ComputerTools

    sent = []
    backend = SimpleNamespace(KEYBOARD_KEYS={"enter", "esc", "ctrl", "c", "pageup"},
                              press=lambda key: sent.append(("press", key)),
                              hotkey=lambda *keys: sent.append(("hotkey", keys)))
    tools = ComputerTools.__new__(ComputerTools)
    tools._backend = lambda: backend
    assert tools.press_key("Enter")["key"] == "enter"
    tools.press_key("{ESCAPE}")
    tools.hotkey(["Ctrl", "C"])
    assert sent == [("press", "enter"), ("press", "esc"), ("hotkey", ("ctrl", "c"))]
    with pytest.raises(ValueError):
        tools.press_key("Launch Rockets")


def _planner_with_rea(tmp_path, monkeypatch, meant):
    from app.agent.planner import Planner
    from app.reverse_engineer import register_reverse_engineer_tools
    from tests.test_planner import registry

    tools = registry(tmp_path)
    register_reverse_engineer_tools(tools)
    # As the local embedding model matched it live: "function" is near the engine's "procedure" and "pseudo code".
    monkeypatch.setattr("app.tools.relevance.semantic_matches", lambda registry, goal, limit=6: list(meant))
    return Planner(tools)


def test_a_question_about_a_function_is_offered_reading_and_running_it_not_reverse_engineering(tmp_path, monkeypatch):
    # Live probe, 2026-12-16: "let's go back to the palindrome function - does it handle an empty string?" was planned
    # with serena_symbols, then mcp_read_tool on a made-up server, then reverse_engineer_read; none can answer it.
    planner = _planner_with_rea(tmp_path, monkeypatch, ["reverse_engineer_read"])
    candidates = planner._candidate_tools("let's go back to the palindrome function - does it handle an empty string?")
    assert "python_execute_code" in candidates and "read_file" in candidates
    assert not any(name.startswith("reverse_engineer_") for name in candidates)
    assert "write_file" not in candidates  # asked about, not asked to write


def test_reverse_engineering_tools_stay_for_programs_without_their_source(tmp_path, monkeypatch):
    planner = _planner_with_rea(tmp_path, monkeypatch, ["reverse_engineer_read"])
    assert "reverse_engineer_read" in planner._candidate_tools("decompile the check_licence function in tool.exe")
    for asked in ("what's in this apk", "disassemble the firmware", "show the pseudo code of main", "reverse engineer it"):
        assert planner._reverse_engineering_asked(asked.lower()), asked
    for not_asked in ("does it handle an empty string?", "explain this python function", "binary search in python"):
        assert planner._reverse_engineering_asked(not_asked.lower()) == ("binar" in not_asked), not_asked


RUN = {"exit_code": 1, "script": "output/code/palindrome.py", "stdout": "",
       "stderr": "test_empty_string (__main__.TestLongestPalindrome.test_empty_string) ... ok\n"
                 "test_palindrome_at_end (__main__.TestLongestPalindrome.test_palindrome_at_end) ... FAIL\n"
                 "AssertionError: 'cabac' not found in ['aca', 'aba']\n\nRan 14 tests in 0.001s\n\nFAILED (failures=1)"}


def _answering_service(answer: str):
    from app.assistant import AssistantService

    asked = []

    class Brain:
        def generate(self, messages, **kwargs):
            asked.append(messages[-1]["content"])
            return SimpleNamespace(content=answer)

    service = AssistantService.__new__(AssistantService)
    service.runtime = SimpleNamespace(model=Brain(), session=SimpleNamespace(pending_offer=None),
                                      proactive_mode="SUGGEST")
    return service, asked


def _run_outcome(*events):
    return SimpleNamespace(complete=False, needs_user_input=False, cancelled=False, history=list(events))


def _intent(goal: str):
    return SimpleNamespace(goal=goal, entities={}, success_criteria=[], intent=IntentKind.CODING, is_action=True)


def test_a_question_answered_by_running_code_is_answered_from_the_run_even_when_it_exited_with_an_error():
    # Live probe, 2026-12-16: "does it handle an empty string?" ran the tests; its own test passed, one the brain had
    # got wrong failed, and the reply was the raw run, "The script palindrome.py exited with code 1: ...".
    answer = "Yes: test_empty_string passed. One other test failed: it expected 'aca' or 'aba' and got 'cabac'."
    service, asked = _answering_service(answer)
    # As a run that exited with an error is recorded: the tool ran, its check failed.
    outcome = _run_outcome({"tool": "python_execute_file", "result": {"success": True, "output": RUN},
                            "verification": {"passed": False}})
    reply = service._outcome_response(_intent("let's go back to the palindrome function - does it handle an empty "
                                              "string?"), outcome)
    assert reply.startswith(answer) and reply.endswith("Want me to look into it?")
    assert asked and "test_empty_string" in asked[0] and "does it handle an empty string?" in asked[0]


def test_a_run_that_was_not_asked_about_and_a_step_that_could_not_run_are_still_reported_as_they_were():
    service, asked = _answering_service("should not be used")
    failed_run = {"tool": "python_execute_file", "result": {"success": True, "output": RUN},
                  "verification": {"passed": False}}
    reply = service._outcome_response(_intent("Write a Python function longest_palindrome(s), add tests and run them"),
                                      _run_outcome(failed_run))
    assert "exited with code 1" in reply and not asked
    missing = {"tool": "read_file", "result": {"success": False, "error": "FileNotFoundError: palindrome.py"}}
    service._outcome_response(_intent("does the palindrome function handle an empty string?"),
                              _run_outcome(missing, failed_run))
    assert not asked, "a step that could not run is a failure to report, not evidence to answer from"


def _rules_for(runtime, goal: str) -> list[str]:
    import json

    from app.agent.planner import Planner
    from app.models.base import ModelProvider, ModelResponse

    seen = []

    class Capturing(ModelProvider):
        name = "capture"

        def list_models(self):
            return ["capture"]

        def generate(self, messages, **kwargs):
            seen.append(json.loads(messages[-1].content)["rules"])
            return ModelResponse('{"steps":[]}', "capture", "capture")

    try:
        Planner(runtime.registry, Capturing()).create_plan(goal)
    except Exception:  # an empty plan may be refused; the prompt is what is checked
        pass
    return seen[0] if seen else []


def test_tests_that_are_written_must_accept_every_right_answer(runtime):
    from app.agent.planner import Planner

    rules = _rules_for(runtime, "Write a Python function longest_palindrome(s) that returns the longest palindromic "
                                "substring, add tests and run them")
    assert Planner._TEST_RULE in rules
    assert "accept every right answer" in Planner._TEST_RULE and "brute force" in Planner._TEST_RULE
    assert Planner._TEST_RULE not in _rules_for(runtime, "Write a Python function that reverses a string")


def _event(tool: str, passed: bool, output=None):
    return {"tool": tool, "result": {"success": True, "output": output if output is not None else {}},
            "verification": {"passed": passed}}


def test_a_run_that_failed_then_passed_after_a_change_is_told_as_it_happened():
    from app.assistant import AssistantService

    corrected = [_event("write_file", True, {"path": "output/code/lcs.py", "bytes": 900}),
                 _event("python_execute_file", False, RUN), _event("edit_file", True, {"path": "output/code/lcs.py"}),
                 _event("python_execute_file", True, {"exit_code": 0, "script": "output/code/lcs.py", "stdout": "",
                                                       "stderr": "Ran 14 tests in 0.001s\n\nOK"})]
    assert AssistantService._corrected_itself(SimpleNamespace(history=corrected))
    assert not AssistantService._corrected_itself(SimpleNamespace(history=[corrected[1], corrected[3]]))  # only re-run
    assert not AssistantService._corrected_itself(SimpleNamespace(history=corrected[:3]))  # changed, never passed
    told = "A test expected 'bcdf', which is not in 'abcdef'; I corrected it and all 14 tests pass."
    service, asked = _answering_service(told)
    outcome = SimpleNamespace(complete=True, needs_user_input=False, cancelled=False, history=corrected)
    # Asked for nothing back: still told with the steps, because a test was changed on the way.
    reply = service._outcome_response(_intent("Write a Python function longest_common_substring(a, b), add tests and "
                                              "run them"), outcome)
    assert reply.startswith(told) and "output/code/lcs.py" in reply  # and where the program is
    assert "Steps, in the order they ran" in asked[0] and "AssertionError" in asked[0]


def test_a_failing_test_run_is_checked_before_the_task_stops(runtime):
    import json

    from app.agent.context import AgentContext
    from app.agent.planner import Planner
    from app.models.base import ModelProvider, ModelResponse

    seen = []

    class Capturing(ModelProvider):
        name = "capture"

        def list_models(self):
            return ["capture"]

        def generate(self, messages, **kwargs):
            seen.append(json.loads(messages[-1].content)["rules_for_this_round"])
            return ModelResponse('{"steps":[]}', "capture", "capture")

    goal = "Write a Python function longest_common_substring(a, b), add tests and run them"
    try:
        Planner(runtime.registry, Capturing()).continue_plan(goal, AgentContext(goal, {}))
    except Exception:  # an empty continuation may be refused; the prompt is what is checked
        pass
    assert seen and Planner._FAILED_TEST_RULE in seen[0]
