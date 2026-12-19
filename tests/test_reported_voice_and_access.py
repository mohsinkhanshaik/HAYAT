"""Regressions from the owner's listening, inbox, and Brain-panel report."""
import sqlite3
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from app.accounts import AccountManager
from app.accounts_chat import account_request, direct_plan, TOOL_NAMES
from app.gui_voice import voice_summary
from app.intent.live_web import needs_live_web


@pytest.mark.parametrize("text", ["read the latest mail", "read the lastest mail", "check my email",
                                  "show my unread emails", "read my inbox"])
def test_inbox_request_never_becomes_public_web_search(text):
    assert account_request(text) == {"tool": "account_read", "arguments": {"provider": "auto_mail", "operation": "inbox"}}
    assert direct_plan(text, TOOL_NAMES)["tool"] == "account_read"
    assert needs_live_web(text) is None


@pytest.mark.parametrize("text, tool", [
    ("u are connected with gmail", "account_check"),
    ("u have the acess of gmail look mail instead of giving me something elses", "account_read"),
    ("u have api connect so check out", "account_status"),
])
def test_access_corrections_inspect_the_real_connector(text, tool):
    assert account_request(text)["tool"] == tool
    assert needs_live_web(text) is None


def test_generic_mail_resolves_only_one_connected_inbox(tmp_path, monkeypatch):
    manager = AccountManager(None, tmp_path / "accounts.json")
    records, calls = {}, []
    monkeypatch.setattr(manager, "_records", lambda: records)
    monkeypatch.setattr(manager, "_read_google", lambda operation, params: calls.append(operation) or [])
    with pytest.raises(PermissionError, match="never type your password in chat"):
        manager.read("auto_mail", "inbox")
    records["google"] = {"connected": True}
    assert manager.read("auto_mail", "inbox")["provider"] == "google"
    assert calls == ["gmail_inbox"]
    records["microsoft"] = {"connected": True}
    with pytest.raises(ValueError, match="Both Gmail and Outlook"):
        manager.read("auto_mail", "inbox")
    assert calls == ["gmail_inbox"]
    with pytest.raises(ValueError):
        manager.read("auto_mail", "send")


def test_voice_status_distinguishes_waiting_recording_work_and_rejection():
    state = {"enabled": True, "mode": "push_to_talk", "state": "ready"}
    assert "Hold Ctrl+Space" in voice_summary(state)
    assert "release Ctrl+Space" in voice_summary(state | {"state": "listening"})
    assert "Preparing reply" in voice_summary(state | {"state": "thinking"})
    assert "Reply in progress" in voice_summary(state | {"task_running": True})
    assert "Listening paused" in voice_summary(state | {"paused_for": ["meeting"]})
    assert "saved speaker" in voice_summary(state | {"mode": "continuous", "last_decision": {
        "accepted": False, "speaker": "other", "reason": "someone else talking"}})


def test_named_call_focus_recovers_from_stale_enrollment_without_changing_owner(tmp_path, monkeypatch):
    from app.voice import speakers
    from app.voice.manager import VoiceManager
    from app.voice.models import AudioData

    owner, caller = np.eye(512, dtype=np.float32)[:2]
    prints = speakers.VoicePrints(tmp_path / "voices.json")
    prints.learn_owner([owner, owner])
    monkeypatch.setattr(speakers, "voiceprint", lambda *args: caller)
    assert prints.read(None)[0].who == "other"
    assert prints.read(None, focus=caller)[0].who == "owner"
    assert np.allclose(prints.owner(), owner)
    manager = VoiceManager.__new__(VoiceManager)
    manager.config = {}
    monkeypatch.setattr(speakers, "available", lambda: True)
    manager.voiceprints = prints
    manager.floor = SimpleNamespace(only_owner=True, focus=caller)
    assert manager._who_spoke(AudioData(np.ones(16000, dtype=np.float32), 16000))[0] == "other"


def test_voice_json_paths_are_isolated_from_owner_data():
    from app.config import PROJECT_ROOT
    from app.voice.preferences import VoicePreferences
    from app.voice.speakers import VoicePrints

    for cls, filename in ((VoicePrints, "voiceprints.json"), (VoicePreferences, "voice-preferences.json")):
        original = PROJECT_ROOT / "data" / "memory" / filename
        assert cls(original).path.resolve() != original.resolve()


def test_enrollment_waits_for_listener_and_keeps_old_profile_when_stopped(tmp_path, monkeypatch):
    from tests.test_voice_manager import make_runtime, config, FakeSTT, FakeTTS
    from app.voice.manager import VoiceManager

    manager = VoiceManager(make_runtime(tmp_path), config(), FakeSTT(), FakeTTS(), SimpleNamespace())
    manager._runner_thread = SimpleNamespace(is_alive=lambda: True)
    manager._capture_lock.acquire()
    finished = threading.Event()
    assert manager.enroll_voice(done=lambda _: finished.set())
    assert manager.status()["enrolling"]
    assert not manager.enroll_voice()
    assert manager.mode_changed.is_set()
    assert manager.tts.messages == []  # listener still owns the capture lock
    manager.cancellation.shutdown.set()
    manager._capture_lock.release()
    assert finished.wait(3)
    assert not manager.voiceprints.enrolled()


def test_mode_change_cancels_capture_before_old_audio_is_submitted(tmp_path, monkeypatch):
    from tests.test_voice_manager import make_runtime, config, FakeSTT, FakeTTS
    from app.voice.manager import VoiceManager
    from app.voice.models import AudioData

    manager = VoiceManager(make_runtime(tmp_path), config(), FakeSTT(), FakeTTS(), SimpleNamespace())
    submitted = []
    def record(cancel, *args, **kwargs):
        manager.mode_changed.set()
        assert cancel.is_set()
        return AudioData(np.ones(16000, dtype=np.float32), 16000)
    manager.recorder.record_until_silence = record
    monkeypatch.setattr(manager, "submit_transcript", submitted.append)
    manager._continuous_cycle()
    assert submitted == []


def test_brain_vision_does_not_inherit_chat_failures(tmp_path):
    from app import brain_components as bc
    from tests.test_brain_components import full_components, summarize, USAGE_ROWS, stamp

    path = tmp_path / "router.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE model_task_outcomes(id INTEGER PRIMARY KEY, timestamp TEXT, task_type TEXT, "
                   "model TEXT, verified INTEGER, success INTEGER, corrected INTEGER)")
        db.executemany("INSERT INTO model_task_outcomes VALUES (?,?,?,?,?,?,?)", [
            (1, stamp(1), "chat", "hayat:latest", 1, 0, 0),
            (2, stamp(2), "chat", "hayat:latest", 1, 1, 1),
        ])
    models = bc.model_outcomes(path)
    assert models["hayat:latest"].last_ok is False
    components = full_components()
    vision = next(c for c in components if c.component_id == "model:vision_model")
    from dataclasses import replace
    vision = replace(vision, detail="ollama / hayat:latest")
    state = bc.states([vision], summarize(USAGE_ROWS), models=models)[vision.component_id]
    assert state.calls == 0 and state.failures == 0
    assert "Historical records" in bc.describe(vision, state)


@pytest.mark.parametrize("failure", ["failed", "incomplete", "unavailable"])
def test_deep_answer_discloses_missing_advice(tmp_path, failure):
    from tests.test_escalation import Named, deep
    from app.agent.conversation import ConversationService
    from app.memory.database import MemoryDatabase
    from app.models.base import ModelResponse
    from app.models.council import Council

    memory = MemoryDatabase(tmp_path / "chat.db")
    memory.initialize()
    writer, advisor = Named("hayat:latest"), Named("big:27b", fail=failure == "failed")
    if failure == "incomplete":
        advisor.generate = lambda *a, **kw: ModelResponse("unfinished", "big:27b", "local", finish_reason="length")
    escalation = deep(advisor, admission=lambda _: failure != "unavailable")
    chat = ConversationService(writer, memory, "test", state_supplier=lambda: {})
    chat.council = Council(escalation)
    answer = chat.reply("Explain how photosynthesis turns light into sugar", ["DEEP"])
    assert f"big:27b: {failure}" in answer
    assert "without the requested second opinion" in answer
    assert writer.calls >= 1
    chat.reply("thanks", ["DEEP"])
    assert chat.council.last_attempts == []


def test_long_advice_discloses_the_context_excerpt():
    from tests.test_escalation import Named
    from app.models.base import ModelResponse
    from app.models.council import Council, MAX_ADVICE_CHARS
    advisor = Named("big:27b")
    advisor.generate = lambda *a, **kw: ModelResponse("a" * (MAX_ADVICE_CHARS + 1), "big:27b", "local")
    council = Council()
    notes = council.consult([], [advisor])
    assert council.last_attempts[0]["status"] == "shortened"
    assert "remainder was not included" in notes[0].text


def test_conversion_followup_replaces_the_quantity_instead_of_adding_a_topic():
    from app.topics import anchor
    from app.answers import required_topics
    reading, _ = anchor("And in five hours?", "how many minutes are in three and a half hours?")
    assert reading == "How many minutes are in five hours?"
    assert required_topics(reading) == []


@pytest.mark.parametrize('followup', ['aur hindi mein?', 'and in Hindi?', 'in Hindi?'])
def test_translation_followup_replaces_the_language(followup):
    from app.topics import anchor
    reading, _ = anchor(followup, "translate 'good morning, how are you?' into Arabic")
    assert reading == "translate 'good morning, how are you?' into Hindi"


def test_deep_prime_proof_requires_correct_factors_not_a_word_count():
    from app.answers import assess, Depth
    question = "think harder: is 1001 a prime number?"
    assert assess("No, 1001 is not prime: 7 × 11 × 13 = 1001.", question=question, depth=Depth.DEEP).complete
    assert assess("No, it’s not. It breaks down into three primes: 7 × 11 × 13.", question=question, depth=Depth.DEEP).complete
    assert assess("**No**, it’s not. **7** × **11** × **13** = 1001.", question=question, depth=Depth.DEEP).complete
    assert assess("__No__, it’s not. __7__ * __11__ * __13__ = 1001.", question=question, depth=Depth.DEEP).complete
    assert assess("No, 1001 is not prime: 7 × 11 × 12 = 1001.", question=question, depth=Depth.DEEP).too_shallow
    assert assess("No, 1001 is not prime: 1 × 1001 = 1001.", question=question, depth=Depth.DEEP).too_shallow


def test_code_revision_is_not_deleted_by_casual_prose_cleanup():
    from app.agent.conversation import casual_finish
    previous = "```python\ndef palindrome(s):\n    clean = s.lower().replace(' ', '')\n    return clean == clean[::-1]\n```"
    revised = "```python\ndef palindrome(s):\n    clean = ''.join(c for c in s.lower() if c.isalnum())\n    return clean == clean[::-1]\n```\n\nSimple and robust."
    assert casual_finish(revised, previous, "Mohsin") == revised


def test_literal_file_creation_has_a_direct_plan_and_preserves_content(tmp_path):
    from app.agent.planner import Planner
    from tests.test_planner import registry
    plan = Planner(registry(tmp_path)).create_plan("create a file called Notes.txt with the text: Milk, eggs.\nBread!")
    assert [step.tool for step in plan] == ["write_file", "read_file"]
    assert plan[0].arguments == {"path": "Notes.txt", "content": "Milk, eggs.\nBread!"}
    assert plan[1].expected["value"] == plan[0].arguments["content"]


def test_study_plan_is_written_in_chat_without_operating_job_tools():
    from app.intent.router import IntentRouter
    from app.intent.models import IntentKind
    request = IntentRouter().route("Make a step-by-step 3-day plan to learn SQL basics, with a goal for each day.")
    assert request.intent == IntentKind.QUESTION
    assert not request.requires_tools
