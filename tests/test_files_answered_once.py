"""A question about several files is answered once, from all of them (field exam, 9 December 2026).

"Read the notes in this folder and explain the foam" was answered well from its three files, and then once more from the
changelog alone: "The notes you've provided are only a changelog and don't contain the core details you're asking about."
The step that answers "..., then summarise it" ran after the question had already been answered, on the last file read.
"""
from __future__ import annotations

from types import SimpleNamespace

from app.assistant import AssistantService, _answer_material
from app.intent.models import IntentKind, RequestIntent
from app.models.base import ModelResponse


def _read(path, content):
    return {"tool": "read_file", "verification": {"passed": True}, "arguments": {"path": path},
            "result": {"success": True, "output": {"path": path, "content": content}}}


def _wrote(path, content):
    return {"tool": "write_file", "verification": {"passed": True}, "arguments": {"path": path, "content": content},
            "result": {"success": True, "output": {"path": path, "bytes": len(content)}}}


SHEET, REVIEW, CHANGES = "Each panel covers 5 square metres.", "The prototype covers 15.", "Rev C: 5 square metres."


class Brain:
    def __init__(self):
        self.asked = []

    def generate(self, messages, **kwargs):
        self.asked.append((messages, kwargs))
        return ModelResponse("Trust 5 square metres.", "stub", "stub")


def _service(brain):
    service = AssistantService.__new__(AssistantService)
    service.runtime = SimpleNamespace(
        model=brain, conversation=SimpleNamespace(model_selector=lambda capability, modes: brain),
        session=SimpleNamespace(effective_modes=[]))
    return service


ASKED = "Read the notes in the folder lab/notes and explain the foam to me: how it works and which figures to trust."


def test_an_answer_from_all_the_files_is_not_followed_by_one_from_the_last():
    brain, done = Brain(), SimpleNamespace(
        complete=True, history=[_read("sheet.md", SHEET), _read("review.md", REVIEW), _read("changes.md", CHANGES)])
    service = _service(brain)
    intent = RequestIntent(IntentKind.ACTION, .95, ASKED, True, False, True)
    assert service._answer_from_observations(intent, done) == "Trust 5 square metres."
    evidence = brain.asked[0][0][-1]["content"]
    assert SHEET in evidence and REVIEW in evidence and CHANGES in evidence
    assert service._answered_task is done
    assert service._answer_after_action(ASKED, done, answered=True) == ""
    assert len(brain.asked) == 1


def test_asked_after_the_task_the_question_is_about_every_file_it_read():
    brain, done = Brain(), SimpleNamespace(
        complete=True, history=[_read("sheet.md", SHEET), _read("review.md", REVIEW), _read("sheet.md", SHEET)])
    assert _service(brain)._answer_after_action(ASKED, done) == "Trust 5 square metres."
    sent = brain.asked[0][0][-1].content
    assert SHEET in sent and REVIEW in sent and sent.count(SHEET) == 1


def test_text_the_task_wrote_is_still_told_about():
    text = "Create q3.txt containing: Q3 revenue was up 9 percent. Then summarise it in one sentence."
    brain, done = Brain(), SimpleNamespace(complete=True, history=[_wrote("q3.txt", "Q3 revenue was up 9 percent.")])
    assert _service(brain)._answer_after_action(text, done, answered=True) == "Trust 5 square metres."
    assert "up 9 percent" in brain.asked[0][0][-1].content


def test_what_the_material_is():
    wrote, read = _wrote("a.txt", "alpha"), _read("a.txt", "alpha")
    assert _answer_material([wrote]) == "alpha" == _answer_material([wrote], written_only=True)
    assert _answer_material([wrote, read], written_only=True) == ""            # read back: the answer had it
    assert _answer_material([_read("b.txt", "beta"), wrote]) == "alpha"         # "write it, then summarise it"
    assert _answer_material([wrote, _read("b.txt", "beta")]) == "beta"
    assert _answer_material([_read("b.txt", "beta")], written_only=True) == "" == _answer_material([])


def test_an_explanation_gets_more_room_than_a_count():
    brain, done = Brain(), SimpleNamespace(complete=True, history=[_read("sheet.md", SHEET)])
    service = _service(brain)
    for request in (ASKED, "How many lines are in lab/sheet.md? Tell me the number."):
        service._answer_from_observations(RequestIntent(IntentKind.ACTION, .95, request, True, False, True), done)
    assert [kwargs["max_tokens"] for _, kwargs in brain.asked] == [1000, 500]
