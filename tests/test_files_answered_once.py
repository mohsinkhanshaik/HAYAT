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


SERIES = "Create out/series.txt with the multiples of 8 from 8 up to 312, one per line, then tell me what they add up to."
LINES = "\n".join(str(number) for number in range(8, 313, 8))


def test_a_figure_the_task_worked_out_is_not_added_up_again_in_the_head():
    """6240 came from the calculation and stood in the reply; under it stood 6200, added up by looking at the file (practice, 2026-12-28)."""
    worked = {"tool": "calculate", "verification": {"passed": True}, "arguments": {"expression": "sum(range(8, 313, 8))"},
              "result": {"success": True, "output": {"expression": "sum(range(8, 313, 8))", "value": 6240}}}
    brain = Brain()
    assert _service(brain)._answer_after_action(SERIES, SimpleNamespace(complete=True, history=[worked, _wrote("out/series.txt", LINES)]), answered=True) == ""
    assert brain.asked == []


def test_a_figure_nobody_worked_out_comes_from_a_program():
    said = ["```python\nprint('RESULT:', sum(int(line) for line in TEXTS['the text'].split()))\n```", "They add up to 6240."]

    class Writer(Brain):
        def generate(self, messages, **kwargs):
            self.asked.append((messages, kwargs))
            return ModelResponse(said[len(self.asked) - 1], "stub", "stub")

    brain = Writer()
    done = SimpleNamespace(complete=True, history=[_wrote("out/series.txt", LINES)])
    assert _service(brain)._answer_after_action(SERIES, done, answered=True) == "They add up to 6240."
    assert "6240" in brain.asked[1][0][-1].content and "count nothing yourself" in brain.asked[1][0][0].content


def test_a_file_the_reply_names_is_not_announced_once_more():
    """"The file out/steps.txt was written (47 bytes)" and below it "Wrote file: ... (47 bytes)" (sealed exam, 2026-12-28)."""
    path = r"D:\\files\\out\\steps.txt"
    below = AssistantService._where_it_lies
    assert below("The file `out/steps.txt` was written. It adds up to 816.", f"Wrote file: {path} (47 bytes)") == f"\n\n{path}"
    assert below(f"I wrote {path}.", f"Wrote file: {path} (47 bytes)") == ""
    assert below("Done, it adds up to 816.", f"Wrote file: {path} (47 bytes)") == f"\n\nWrote file: {path} (47 bytes)"
    two = "Here is what I created:\n  - Wrote file: D:\\\\a.txt (3 bytes)\n  - Created folder: D:\\\\b"
    assert below("a.txt is in the new folder b.", two) == "\n\nD:\\\\a.txt\nD:\\\\b" and below("a.txt is there.", two) == "\n\n" + two
