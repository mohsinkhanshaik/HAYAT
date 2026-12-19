"""A task that stopped part-way says what it had already changed (9 December 2026).

"I couldn't make the plan and read b.csv: there is no b.csv" said nothing of the plan it had written and the file it had
edited by then.
"""
from __future__ import annotations

from types import SimpleNamespace

from app.assistant import AssistantService
from app.intent.models import IntentKind, RequestIntent

PASSED = {"passed": True}
WROTE = {"tool": "write_file", "description": "Write the plan", "arguments": {"path": "plan.md"}, "verification": PASSED,
         "result": {"success": True, "output": {"path": "plan.md", "bytes": 120}}}
EDITED = {"tool": "edit_file", "description": "Fix the name", "arguments": {"path": "a.py", "old_text": "x", "new_text": "y"},
          "verification": PASSED, "result": {"success": True, "output": {"path": "a.py", "replacements": 1}}}
REMINDED = {"tool": "set_reminder", "description": "Remind him on Friday.", "arguments": {}, "verification": PASSED,
            "result": {"success": True, "output": {"id": 4}}}
LOOKED = {"tool": "list_folder", "description": "List the folder", "arguments": {"path": "."}, "verification": PASSED,
          "result": {"success": True, "output": {"path": ".", "entries": [], "count": 0}}}
NOT_WRITTEN = {**WROTE, "result": {"success": False, "error": "OSError: disk full"}, "verification": {"passed": False}}
MISSING = {"tool": "read_file", "description": "Read b.csv", "arguments": {"path": "b.csv"},
           "verification": {"passed": False, "reason": "missing"},
           "result": {"success": False, "error": "FileNotFoundError: No file named b.csv"}}
PERMISSIONS = {"write_file": "filesystem_write_project", "edit_file": "filesystem_write_project",
               "set_reminder": "automation_manage", "list_folder": "filesystem_read", "read_file": "filesystem_read"}


def _reply(*history, reason=""):
    service = AssistantService.__new__(AssistantService)
    service.runtime = SimpleNamespace(
        proactive_mode="SUGGEST", session=SimpleNamespace(pending_offer=None),
        registry=SimpleNamespace(get=lambda name: SimpleNamespace(permission=PERMISSIONS[name])))
    outcome = SimpleNamespace(complete=False, cancelled=False, needs_user_input=False, history=list(history), reason=reason,
                              summary="")
    intent = RequestIntent(IntentKind.ACTION, .95, "Make a plan, fix a.py and read b.csv", True, False, True)
    return service._changed_before_stopping(outcome), service._outcome_response(intent, outcome)


def test_what_was_changed_before_a_step_failed_is_said_with_the_failure():
    changed, reply = _reply(WROTE, EDITED, REMINDED, LOOKED, MISSING)
    assert changed.splitlines() == ["- Wrote file: plan.md (120 bytes)", "- Edited: a.py", "- Done: Remind him on Friday"]
    assert reply.startswith("I couldn't make a plan, fix a.py and read b.csv: there is no b.csv.")
    assert reply.index("What did get done:") < reply.index("plan.md") < reply.index("Want me to look into it?")


def test_nothing_is_added_when_it_had_only_looked_or_the_write_failed():
    for history in ((LOOKED, MISSING), (NOT_WRITTEN, MISSING)):
        changed, reply = _reply(*history)
        assert changed == "" and "What did get done" not in reply
        assert reply == "I couldn't make a plan, fix a.py and read b.csv: there is no b.csv. Want me to look into it?"


def test_a_goal_not_reached_though_no_step_failed_names_the_files_written_too():
    _, reply = _reply(WROTE, reason="the program was asked to run was never run")
    assert "What did get done:\n- Wrote file: plan.md (120 bytes)" in reply
