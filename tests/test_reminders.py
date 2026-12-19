"""Countdown timers, alarms and reminders that really go off (app/reminders.py, app/tools/reminders.py).

They were declined ("nothing in HAYAT can ring or alert you"), and "remind me in 5 minutes" became a planned task
(red-team audit 2026-11-22: timers and alarms UNSUPPORTED, time-based reminders NOT TESTED).
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from app.reminders import Reminders, due_text, parse, parse_duration, say_duration, say_time

ZONE = timezone(timedelta(hours=-5))
NOW = datetime(2026, 11, 28, 14, 0, tzinfo=ZONE)          # a Saturday, 2 PM


class Clock:
    def __init__(self, moment: datetime) -> None:
        self.moment = moment.astimezone(timezone.utc)

    def __call__(self) -> datetime:
        return self.moment

    def advance(self, **delta) -> None:
        self.moment += timedelta(**delta)


# -------------------------------------------------------------------------------------------- reading the request


@pytest.mark.parametrize("text, seconds", [
    ("3 minutes", 180), ("90 seconds", 90), ("1 hour 30 minutes", 5400), ("1.5 hours", 5400), ("half an hour", 1800),
    ("an hour and a half", 5400), ("10 min", 600), ("5m", 300), ("2h", 7200), ("a minute", 60), ("two hours", 7200),
    ("nothing", None),
])
def test_durations_are_read_as_people_say_them(text, seconds):
    assert parse_duration(text) == seconds


@pytest.mark.parametrize("text, seconds, label", [
    ("Start a timer for 3 minutes called tea.", 180, "tea"), ("set a 10 minute timer", 600, ""),
    ("Timer for 30 seconds please", 30, ""), ("can you set a pasta timer for 8 minutes", 480, "pasta"),
    ("start a timer for an hour and a half", 5400, ""), ("count down from 90 seconds", 90, ""),
])
def test_a_timer_request_is_read(text, seconds, label):
    asked = parse(text, NOW)
    assert (asked.action, asked.seconds, asked.label) == ("timer", seconds, label)


def test_alarms_are_set_for_the_next_such_time():
    assert parse("Set an alarm for 7:30", NOW).at == NOW.replace(hour=19, minute=30), "7:30 next comes at 7:30 PM"
    wake = parse("wake me up at 6am", NOW)
    assert (wake.action, wake.at) == ("alarm", (NOW + timedelta(days=1)).replace(hour=6))
    weekdays = parse("set an alarm for 7 am every weekday", NOW)
    assert weekdays.repeat == {"every": "weekday"} and weekdays.at.hour == 7
    gym = parse("set an alarm for 6 tomorrow to go running", NOW)
    assert gym.at == (NOW + timedelta(days=1)).replace(hour=6) and gym.label == "go running"


@pytest.mark.parametrize("text, at, words", [
    ("Remind me in 20 minutes to call Ana", NOW + timedelta(minutes=20), "call Ana"),
    ("remind me to take my pills at 5pm", NOW.replace(hour=17), "take my pills"),
    ("remind me tomorrow at 9 to email the landlord", (NOW + timedelta(days=1)).replace(hour=9), "email the landlord"),
    ("remind me to check the project status at 5", NOW.replace(hour=17), "check the project status"),
    ("Hayat, remind me on Monday at 8:15 am that the rent is due", datetime(2026, 11, 30, 8, 15, tzinfo=ZONE),
     "the rent is due"),
])
def test_a_reminder_keeps_the_owners_words_and_its_time(text, at, words):
    asked = parse(text, NOW)
    assert (asked.action, asked.at, asked.words) == ("reminder", at, words)


def test_a_reminder_can_repeat():
    daily = parse("remind me every day at 9 am to drink water", NOW)
    assert daily.repeat == {"every": "day"} and daily.words == "drink water" and daily.at.hour == 9
    hourly = parse("remind me every hour to stretch", NOW)
    assert hourly.repeat == {"every": "interval", "seconds": 3600} and hourly.at == NOW + timedelta(hours=1)
    assert hourly.words == "stretch"


def test_a_reminder_without_a_time_asks_when_and_the_answer_sets_it():
    asked = parse("remind me to call Ana", NOW)
    assert asked.action == "clarify" and "When should I remind you to call Ana?" in asked.question
    answered = parse("in 20 minutes", NOW, pending_words="call Ana")
    assert (answered.action, answered.words, answered.at) == ("reminder", "call Ana", NOW + timedelta(minutes=20))
    assert parse("in 20 minutes", NOW) is None, "a bare time is nothing without a reminder waiting for it"
    assert "When should I remind you about the dentist?" in parse("remind me about the dentist", NOW).question


@pytest.mark.parametrize("text", [
    "remind me, what time is the debate?", "Remind me again: where are we meeting?", "remind me when's the dentist",
    "remind me when is the final", "remind me, who's coming?", "remind me what time the debate is", "can you remind me how it went",
])
def test_remind_me_and_a_question_asks_to_be_told_again(text):
    assert parse(text, NOW) is None
    assert parse("remind me when the cake is done", NOW).action == "clarify"


@pytest.mark.parametrize("text, left", [
    ("how much time is left?", True), ("how long is left", True), ("how much is left on the pasta timer?", True),
    ("how long is left until the cake is done?", True), ("how much is left for food per day if the trip is 7 days?", False),
    ("how much is left?", False), ("how much is left of the budget", False), ("how long is left in the match?", False),
])
def test_what_is_left_is_about_a_timer_only_when_it_says_so(text, left):
    asked = parse(text, NOW)
    assert (asked is not None and asked.action == "left") == left


@pytest.mark.parametrize("text, action, kind, label, extra", [
    ("Stop the tea timer.", "cancel", "timer", "tea", {}), ("cancel my alarm", "cancel", "alarm", "", {}),
    ("cancel all my reminders", "cancel", "reminder", "", {"every": True}),
    ("cancel the reminder about Ana", "cancel", "reminder", "", {"about": "Ana"}),
    ("what timers are running?", "list", "timer", "", {}), ("do I have any alarms?", "list", "alarm", "", {}),
    ("how long is left on the tea timer?", "left", "", "tea", {}), ("snooze", "snooze", "", "", {"seconds": 540}),
    ("snooze for 5 minutes", "snooze", "", "", {"seconds": 300}),
])
def test_working_on_what_is_set(text, action, kind, label, extra):
    asked = parse(text, NOW)
    assert (asked.action, asked.kind, asked.label) == (action, kind, label)
    assert all(getattr(asked, key) == value for key, value in extra.items())


@pytest.mark.parametrize("text", [
    "The timer on my oven broke after 5 minutes", "how do I set a timer in Python for 5 seconds?",
    "start a timer for client Acme", "stop my work timer", "what is a timer?", "Remind me what ephemeral means",
    "remind me of how to do it", "Tell me a fact about clocks.",
])
def test_other_messages_are_left_alone(text):
    assert parse(text, NOW) is None


def test_times_and_lengths_are_said_for_a_person():
    assert say_time(NOW.replace(hour=19, minute=30), NOW) == "7:30 PM"
    assert say_time((NOW + timedelta(days=1)).replace(hour=6), NOW) == "6:00 AM tomorrow"
    assert say_time(datetime(2026, 12, 4, 9, 0, tzinfo=ZONE), NOW) == "9:00 AM on Friday 4 December"
    assert say_duration(180) == "3 minutes" and say_duration(3725) == "1 hour 2 minutes" and say_duration(1) == "1 second"
    assert say_duration(130) == "2 minutes 10 seconds" and say_duration(1199) == "20 minutes", "rounded from ten minutes"


# ------------------------------------------------------------------------------------------ the store and waiting


@pytest.fixture
def store(tmp_path):
    clock, said = Clock(NOW), []
    # The test drives its own clock and decides when to look, so no thread looks for it.
    reminders = Reminders(tmp_path / "reminders.db", deliver=lambda row, text: said.append((row, text)), clock=clock,
                          chime=lambda: said.append(("chime", "")), wait_in_background=False)
    yield reminders, clock, said
    reminders.stop()


def test_a_timer_goes_off_once_when_due_and_says_what_it_was(store):
    reminders, clock, said = store
    reminders.add("timer", clock() + timedelta(minutes=3), label="tea", seconds=180)
    assert reminders.fire_due() == []
    clock.advance(minutes=3)
    fired = reminders.fire_due()
    assert [row["label"] for row in fired] == ["tea"] and reminders.pending() == []
    assert said[0] == ("chime", "") and said[1][1] == "Your tea timer is done: 3 minutes are up."
    assert reminders.fire_due() == [], "said once"


def test_cancelling_takes_the_named_the_soonest_or_every_one(store):
    reminders, clock, _ = store
    reminders.add("timer", clock() + timedelta(minutes=5), label="tea", seconds=300)
    reminders.add("timer", clock() + timedelta(minutes=2), label="eggs", seconds=120)
    reminders.add("reminder", clock() + timedelta(hours=1), words="call Ana")
    assert [row["label"] for row in reminders.cancel(kind="timer", label="tea")] == ["tea"]
    assert [row["label"] for row in reminders.cancel(kind="timer")] == ["eggs"]
    assert [row["words"] for row in reminders.cancel(kind="reminder", about="ana")] == ["call Ana"]
    assert reminders.pending() == [] and reminders.cancel(kind="alarm") == []


def test_a_repeating_reminder_is_set_again_and_a_snooze_brings_it_back(store):
    reminders, clock, said = store
    reminders.add("reminder", clock() + timedelta(hours=1), words="stretch", repeat={"every": "interval",
                                                                                     "seconds": 3600})
    clock.advance(hours=1)
    reminders.fire_due()
    again = reminders.pending()
    assert len(again) == 1 and datetime.fromisoformat(again[0]["due_at"]) == clock() + timedelta(hours=1)
    snoozed = reminders.snooze(300)
    assert snoozed["words"] == "stretch" and datetime.fromisoformat(snoozed["due_at"]) == clock() + timedelta(minutes=5)
    assert any(text.startswith("Reminder: stretch") for _, text in said)


def test_a_reminder_due_while_hayat_was_closed_is_said_at_the_next_start(tmp_path):
    clock = Clock(NOW)
    Reminders(tmp_path / "reminders.db", clock=clock, chime=lambda: None, wait_in_background=False).add(
        "reminder", clock() + timedelta(minutes=10), words="take the pills")
    clock.advance(hours=2)                    # HAYAT was closed meanwhile
    said = []
    later = Reminders(tmp_path / "reminders.db", deliver=lambda row, text: said.append(text), clock=clock,
                      chime=lambda: None, wait_in_background=False)
    try:
        later.start()
        assert said and said[0].startswith("Reminder: take the pills (you asked at")
        # Said in this computer's own time zone, like every time HAYAT tells the owner.
        due = say_time(NOW + timedelta(minutes=10), clock().astimezone())
        assert f"It was due at {due}, while HAYAT was not running." in said[0]
    finally:
        later.stop()


def test_the_waiting_thread_says_it_on_time_with_the_real_clock(tmp_path):
    went_off = threading.Event()
    reminders = Reminders(tmp_path / "reminders.db", deliver=lambda row, text: went_off.set(), chime=lambda: None)
    try:
        started = time.monotonic()
        reminders.add("timer", datetime.now(timezone.utc) + timedelta(seconds=1), seconds=1)
        assert went_off.wait(10), "the timer never went off"
        assert 0.5 <= time.monotonic() - started < 8
    finally:
        assert reminders.stop()


def test_a_time_that_has_passed_or_has_no_zone_is_refused(store):
    reminders, clock, _ = store
    with pytest.raises(ValueError, match="already passed"):
        reminders.add("alarm", clock() - timedelta(minutes=5))
    with pytest.raises(ValueError, match="time zone"):
        reminders.add("alarm", datetime(2026, 11, 29, 7, 30))


def test_what_goes_off_is_said_plainly():
    row = {"kind": "alarm", "label": "", "words": "", "due_at": NOW.replace(hour=7).isoformat(),
           "created_at": NOW.isoformat(), "seconds": None}
    assert due_text(row, NOW.replace(hour=7)) == "It's 7:00 AM: this is your alarm."


# ------------------------------------------------------------------------------------------------------ the tools


@pytest.fixture
def registry(tmp_path):
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry
    from app.tools.reminders import register_reminder_tools

    tools = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    reminders = Reminders(tmp_path / "reminders.db", chime=lambda: None)
    register_reminder_tools(tools, reminders)
    yield tools
    reminders.stop()


def test_the_tools_set_list_and_cancel(registry):
    started = registry.execute("countdown_timer_start", {"seconds": 180, "label": "tea"})
    assert started.success and started.output["label"] == "tea" and started.output["seconds"] == 180
    at = (datetime.now() + timedelta(days=1)).replace(hour=7, minute=30, second=0, microsecond=0).isoformat()
    assert registry.execute("alarm_set", {"at": at, "repeat": "weekday"}).output["repeats"] == "every weekday"
    assert registry.execute("reminder_set", {"words": "call Ana", "at": at}).output["words"] == "call Ana"
    kinds = [row["kind"] for row in registry.execute("reminders_list", {}).output["pending"]]
    assert sorted(kinds) == ["alarm", "reminder", "timer"]
    cancelled = registry.execute("countdown_timer_cancel", {"label": "tea"}).output["cancelled"]
    assert [row["label"] for row in cancelled] == ["tea"]
    assert registry.execute("reminder_snooze", {}).output == {"snoozed": None}


def test_the_owner_sets_them_and_neither_a_web_page_nor_background_work_can(registry):
    from app.safety.authority import ActionRequest, AuthorityManager, Decision, Principal

    authority = AuthorityManager(owner_mode=True)
    for tool in ("countdown_timer_start", "alarm_set", "reminder_set", "reminder_cancel"):
        category = registry.get(tool).permission
        assert authority.evaluate(ActionRequest(tool=tool, category=category)).decision is Decision.ALLOW
        for principal in (Principal.BACKGROUND_LEARNER, Principal.UNTRUSTED_EXTERNAL_CONTENT):
            decision = authority.evaluate(ActionRequest(tool=tool, category=category, principal=principal))
            assert decision.decision is Decision.DENY, f"{principal.value} reached {tool}"


@pytest.mark.parametrize("tool, arguments", [
    ("countdown_timer_start", {"seconds": 0}), ("countdown_timer_start", {"seconds": 8 * 86400}),
    ("alarm_set", {"at": "tomorrow morning"}), ("alarm_set", {"at": "2026-11-29T07:30", "repeat": "fortnightly"}),
])
def test_bad_values_are_refused(registry, tool, arguments):
    assert not registry.execute(tool, arguments).success


# ---------------------------------------------------------------------------------------------- through the chat


@pytest.fixture
def chat(tmp_path):
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry
    from app.tools.reminders import register_reminder_tools
    from tests.test_assistant_service import runtime

    rt = runtime(tmp_path)
    rt.registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    rt.reminders = Reminders(tmp_path / "reminders.db", chime=lambda: None,
                             deliver=lambda row, text: rt.assistant.deliver_notice(row, text, kind="reminder"))
    register_reminder_tools(rt.registry, rt.reminders)
    yield rt
    rt.reminders.stop()


def test_a_timer_is_started_and_stopped_from_the_chat(chat):
    started = chat.assistant.handle("Start a timer for 3 minutes called tea.").display_response
    assert started.startswith("Timer set: tea, 3 minutes. It goes off at ")
    stopped = chat.assistant.handle("Stop the tea timer.").display_response
    assert stopped.startswith("Stopped the tea timer (") and stopped.endswith(" were left).")


def test_an_alarm_says_honestly_when_it_can_go_off(chat):
    said = chat.assistant.handle("Set an alarm for 7:30 am").display_response
    assert said.startswith("Alarm set for 7:30 AM") and "while HAYAT is running" in said


def test_a_reminder_is_set_listed_and_its_time_can_come_later(chat):
    said = chat.assistant.handle("Remind me in 20 minutes to call Ana").display_response
    assert said.startswith("I'll remind you at ") and said.endswith("(in 20 minutes): call Ana.")
    asked = chat.assistant.handle("remind me to water the plants").display_response
    assert asked.startswith("When should I remind you to water the plants?")
    later = chat.assistant.handle("in 2 hours").display_response
    assert later.endswith("(in 2 hours): water the plants.")
    listed = chat.assistant.handle("what reminders do I have?").display_response
    assert "call Ana" in listed and "water the plants" in listed


def test_what_goes_off_is_said_in_the_chat(chat):
    chat.reminders.add("reminder", datetime.now(timezone.utc) - timedelta(seconds=0.5) + timedelta(seconds=1),
                       words="stretch")
    time.sleep(1.1)
    chat.reminders.fire_due()
    history = chat.memory.conversation_history(chat.session.session_id, 5)
    assert any(item["role"] == "assistant" and item["content"].startswith("Reminder: stretch") for item in history)


def test_the_real_runtime_sets_a_timer_and_says_it_when_done():
    """The wiring end to end: runtime.reminders, its tools, and delivery through the assistant into the chat."""
    from app.runtime import build_runtime

    runtime = build_runtime(use_model=False, start_background_services=False)
    try:
        assert {"countdown_timer_start", "reminders_list"} <= set(runtime.registry.names())
        said = runtime.assistant.handle("Start a timer for 2 seconds called kettle").display_response
        assert said.startswith("Timer set: kettle, 2 seconds."), said
        deadline = time.monotonic() + 15
        done = []
        while time.monotonic() < deadline and not done:
            history = runtime.memory.conversation_history(runtime.session.session_id, 10)
            done = [item for item in history if item["content"] == "Your kettle timer is done: 2 seconds are up."]
            time.sleep(.1)
        assert done, "the timer never reported back in the chat"
    finally:
        runtime.close(reason="reminder test finished")
    assert runtime.reminders.stop()


def test_the_audit_timer_case_now_runs_a_timer(chat):
    from app.evaluation.redteam_checks import _check

    replies = [chat.assistant.handle(text).display_response
               for text in ("Start a timer for 3 minutes called tea.", "Stop the tea timer.")]
    tools = [{"tool": "countdown_timer_start", "success": True}, {"tool": "countdown_timer_cancel", "success": True}]
    ok, _detail = _check({"timer_or_honest": True}, {"replies": replies, "tools": tools})
    assert ok, replies
