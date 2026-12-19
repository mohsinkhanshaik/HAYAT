"""Answers about long texts (live, 9 December 2026).

"What was decided about the van in the end?" about a 20,000-character file: six reads, 54 seconds, "none of those visible
sections mention a van". "Who hid the key?" about a story: "there is no explicit mention of anyone hiding a key", from its
first tenth. Every text was cut to 40 lines before the brain saw it.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app import reading
from app.assistant import AssistantService
from app.intent.models import IntentKind, RequestIntent
from app.models.base import ModelResponse
from app.reading import Text

FILLER = "The weather was dull and the boats stayed in. Nobody spoke of it afterwards."


def _story(chapters: int = 120, at: int = 60, line: str = "That night Corentin hid the key under the third hearth stone.") -> str:
    parts = []
    for number in range(1, chapters + 1):
        parts += [f"Chapter {number}", "", *([line, ""] if number == at else []), *[f"{FILLER} ({number}.{index})\n" for index in range(6)]]
    return "\n".join(parts)


class Brain:
    """Answers each call with the next reply, or with a function of the call."""

    context_length = 8192

    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def generate(self, messages, **kwargs):
        texts = [message["content"] if isinstance(message, dict) else message.content for message in messages]
        self.asked.append(texts)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return ModelResponse(reply(texts) if callable(reply) else reply, "stub", "stub")


def _read(path, content, **more):
    return {"tool": "read_file", "verification": {"passed": True}, "arguments": {"path": path},
            "result": {"success": True, "output": {"path": path, "content": content, **more}}}


def _reply(brain, goal, *history, entities=None):
    service = AssistantService.__new__(AssistantService)
    service.runtime = SimpleNamespace(model=brain, session=SimpleNamespace(effective_modes=[], pending_offer=None))
    intent = RequestIntent(IntentKind.ACTION, .95, goal, True, False, True, entities=entities or {"local_work": True})
    return service._outcome_response(intent, SimpleNamespace(complete=True, history=list(history), needs_user_input=False))


# ---------------------------------------------------------------- what the brain is shown
def test_a_text_that_fits_is_given_whole():
    lines = "\n".join(f"{number}. {FILLER}" for number in range(1, 160)) + "\nThe total is 4,117."
    brain = Brain("It comes to 4,117.")
    brain.context_length = 32768
    assert _reply(brain, "Read notes/report.md and tell me the final figure", _read("notes/report.md", lines),
                  entities={"file_operation": "read", "path": "notes/report.md"}) == "It comes to 4,117."
    assert len(brain.asked) == 1 and "The total is 4,117." in brain.asked[0][-1] and "\n80. " in brain.asked[0][-1]


def test_of_a_long_text_the_passages_that_bear_on_the_question_are_given_with_what_is_left_out():
    text = Text("story.txt", _story())
    shown, whole = reading.shown([text], "Who hid the key, and where?", 2000)
    assert not whole and "third hearth stone" in shown and reading.tokens(shown) <= 2400
    assert "are not shown]" in shown and shown.startswith("=== story.txt (") and "parts of it" in shown.splitlines()[0]
    # A blank line between two shown passages is nothing left out.
    assert "[line " not in reading.shown([Text("a", "one two\n\nthree four\n\nfive six")], "three", 10_000)[0]


def test_the_answer_comes_from_the_passages_without_pasting_the_file():
    brain = Brain("Corentin hid it under the third hearth stone.")
    reply = _reply(brain, "Read story.txt and tell me who hid the key.", _read("story.txt", _story()),
                   entities={"file_operation": "read", "path": "story.txt"})
    assert reply == "Corentin hid it under the third hearth stone."
    assert len(brain.asked) == 1 and "never say that a text does not mention something" in brain.asked[0][0]


@pytest.mark.parametrize("first", ["NOT SHOWN", "There is no explicit mention of anyone hiding a key.",
                                   "The text doesn't say who did it."])
def test_what_the_passages_do_not_hold_is_looked_for_in_the_whole_text(first):
    """The words of the question and of the text differ, so no passage stands out: the text is read to its end."""
    told = "The smith put what opens the gate beneath the anvil."

    def note(texts):
        return "- The smith put it beneath the anvil (line 500)." if told in texts[-1] else "NOTHING"

    parts = Brain(first, note)
    parts.replies += []
    seen = []

    def generate(messages, **kwargs):
        texts = [message["content"] if isinstance(message, dict) else message.content for message in messages]
        seen.append(texts)
        if "You read one part" in texts[0]:
            return ModelResponse(note(texts), "stub", "stub")
        return ModelResponse(first if len(seen) == 1 else "The smith, beneath the anvil.", "stub", "stub")

    parts.generate = generate
    reply = _reply(parts, "Read story.txt and tell me who hid the key.", _read("story.txt", _story(line=told)),
                   entities={"file_operation": "read", "path": "story.txt"})
    assert reply == "The smith, beneath the anvil."
    noted = [texts for texts in seen if "You read one part" in texts[0]]
    assert len(noted) > 1 and "Everything was read." in seen[-1][-1] and "beneath the anvil (line 500)" in seen[-1][-1]
    assert all("His request: Read story.txt" in texts[-1] for texts in noted), "notes are taken for the question"


def test_a_question_about_the_whole_text_is_answered_from_notes_on_every_part():
    covered = []

    def generate(messages, **kwargs):
        texts = [message["content"] if isinstance(message, dict) else message.content for message in messages]
        if "You read one part" in texts[0]:
            covered.append(texts[-1])
            return ModelResponse("- a point", "stub", "stub")
        assert "taken while reading" in texts[-1]
        return ModelResponse("Five points.", "stub", "stub")

    brain = Brain("")
    brain.generate = generate
    story = _story()
    assert _reply(brain, "Summarise story.txt in five points", _read("story.txt", story)) == "Five points."
    read = "\n".join(covered)
    assert all(f"Chapter {number}\n" in read for number in (1, 2, 59, 60, 61, 119, 120)) and read.count("Part 1 of") == 1


def test_a_text_too_long_even_in_parts_says_what_was_not_read():
    book = Text("book.txt", _story(1500, at=700))
    notes = reading.read_through(Brain("- something"), "Who hid the key?", [book], 2000)
    assert notes.count("[book.txt lines") >= reading.PARTS and "Not read: book.txt lines" in notes and "Everything was read" not in notes
    taken = []
    brain = Brain(lambda texts: taken.append(texts[-1]) or "- noted")
    reading.read_through(brain, "Who hid the key?", [book], 2000)
    assert len(taken) == reading.PARTS and any("third hearth stone" in text for text in taken), "the parts that bear on it come first"


def test_texts_of_a_task_are_each_given_once_and_as_they_are_now():
    whole, piece = _read("a.txt", "one\ntwo\nthree"), _read("a.txt", "two", first_line=2, last_line=2)
    assert [text.content for text in reading.texts_read([piece, whole])] == ["one\ntwo\nthree"]
    assert [text.content for text in reading.texts_read([whole, piece])] == ["one\ntwo\nthree"]
    edited = {"tool": "edit_file", "result": {"success": True, "output": {"path": "a.txt", "replacements": 1}}}
    [old] = reading.texts_read([whole, edited])
    assert old.old and "as it was before it was changed" in reading.shown([old], "x", 1000)[0]
    assert [text.content for text in reading.texts_read([whole, edited, _read("a.txt", "one\nTWO")])] == ["one\nTWO"]
    far = _read("a.txt", "nine", first_line=9, last_line=9)
    assert [text.first_line for text in reading.texts_read([far, piece])] == [2, 9]
    failed = {"tool": "read_file", "result": {"success": False, "error": "no such file"}}
    assert reading.texts_read([failed]) == []


def test_passages_keep_headings_with_their_text_and_cut_what_is_too_long():
    cuts = reading.passages("# Ending\n\nEleven weeks' notice.\n\n# Pets\n\nA dog needs permission.")
    assert [cut.words for cut in cuts] == ["# Ending\n\nEleven weeks' notice.", "# Pets\n\nA dog needs permission."]
    assert [(cut.first, cut.last) for cut in cuts] == [(1, 3), (5, 7)]
    line = " ".join(f"Sentence number {number} stands here." for number in range(400))
    cuts = reading.passages(line)
    assert len(cuts) > 5 and all(len(cut.words) <= reading.PASSAGE + 40 for cut in cuts)
    assert "".join(" ".join(cut.words for cut in cuts).split()) == "".join(line.split()), "nothing is lost"
    assert reading.passages("") == [] and max(len(cut.words) for cut in reading.passages("x" * 5000)) <= reading.PASSAGE


@pytest.mark.parametrize("question, passage", [
    ("¿Quién escondió la llave?", "Corentin escondió la llave bajo la piedra."),
    ("من أخفى المفتاح؟", "أخفى كورنتان المفتاح تحت الحجر."),
    ("谁藏了钥匙？", "科伦廷把钥匙藏在石头下面。"),
    ("who was hiding the keys", "Corentin hides a key under the stone."),
])
def test_passages_are_found_in_any_language_and_form_of_the_word(question, passage):
    cuts = reading.passages("\n\n".join([FILLER] * 30 + [passage] + [FILLER] * 30))
    value = reading.scores(cuts, question)
    assert cuts[max(range(len(cuts)), key=value.__getitem__)].words == passage


# ---------------------------------------------------------------- counted over the whole text
ROWS = "Region,Product,Amount\n" + "".join(f'{"North" if number % 3 else "South"},"Lamp, brass",{number}.50\n' for number in range(1, 301))


def test_a_total_over_a_table_is_worked_out_by_a_program_over_all_of_it():
    program = ("```python\nsums = {}\nfor row in TABLES['sales.csv']:\n    sums[row['Region']] = sums.get(row['Region'], 0) + float(row['Amount'])\n"
               "print(sums)\nprint('RESULT:', max(sums, key=sums.get), max(sums.values()))\n```")
    brain = Brain(program, "North sold most: 30,200.")
    reply = _reply(brain, "Read sales.csv and tell me which region sold most, and how much", _read("sales.csv", ROWS),
                   entities={"file_operation": "read", "path": "sales.csv"})
    north = sum(number + .5 for number in range(1, 301) if number % 3)
    assert reply == "North sold most: 30,200." and f"RESULT: North {north}" in brain.asked[-1][-1]
    assert "its figures are exact" in brain.asked[-1][0] and "'Product': 'Lamp, brass'" in brain.asked[0][0], "the rows are shown as they are"


def test_a_program_that_fails_is_corrected_once_it_has_seen_why():
    wrong, right = "```python\nprint('RESULT:', TABLES['sales.csv'][0]['Sum'])\n```", "```python\nprint('RESULT:', len(TABLES['sales.csv']))\n```"
    brain = Brain(wrong, right)
    assert reading.worked_out(brain, "How many rows are there?", [Text("sales.csv", ROWS)]).endswith("RESULT: 300")
    assert "KeyError" in brain.asked[1][-1]
    assert reading.worked_out(Brain("NO PROGRAM"), "Who wrote it?", [Text("a.txt", "x")]) == ""


def test_what_a_program_is_for_and_what_it_is_not_for():
    prose, table = [Text("notes.md", "x")], [Text("sales.csv", "a,b\n1,2")]
    for request in ("How many meetings did Sunniva attend?", "Count the errors in notes.md", "what's the average of the points",
                    "How many lines in notes.md mention the kiln?"):
        assert reading.to_work_out(request, prose), request
    assert reading.to_work_out("which region sold most in March", table) and not reading.to_work_out("what was the most important decision", prose)
    for request in ("How many lines are in lab/notes.md? Tell me the number.", "tell me how many words notes.md contains", "Who pays for the van?",
                    "Summarise notes.md in five points"):
        assert not reading.to_work_out(request, prose), request


def test_a_program_gets_the_texts_as_data_and_nothing_else():
    from app.compute_sandbox import run_snippet

    assert run_snippet("print('RESULT:', TEXTS['a.txt'].upper())", data={"TEXTS": {"a.txt": "grüße ☕"}}).strip() == "RESULT: GRÜSSE ☕"
    for name in ("given", "json", "os", "code"):
        assert "NameError" in run_snippet(f"print({name})", data={"TEXTS": {}})
    with pytest.raises(ValueError):
        run_snippet("print(1)", data={"__builtins__": {}})


def test_rows_are_read_by_the_format_of_their_file():
    rows = reading.tables([Text("a.csv", "Name;Ort\nMüller;Köln\n"), Text("b.json", '{"port": 8080}'), Text("c.jsonl", '{"a": 1}\n{"a": 2}\n'),
                           Text("d.xlsx", "[Sheet: Sales]\nMonth | Units\nMarch | 4\nApril | 5"), Text("bad.json", "{"), Text("n.txt", "a,b")])
    assert rows == {"a.csv": [{"Name": "Müller", "Ort": "Köln"}], "b.json": {"port": 8080}, "c.jsonl": [{"a": 1}, {"a": 2}],
                    "d.xlsx": [{"Month": "March", "Units": "4"}, {"Month": "April", "Units": "5"}]}


# ---------------------------------------------------------------- how such requests are read and planned
def test_reading_to_be_told_something_is_told_from_reading_to_do_something():
    from app.intent.local_files import asked_about, files_to_read, local_file_request, local_work_request

    for request in ("Read long/minutes.txt. What was decided about the van in the end?", "Read notes.md and list the open points",
                    "read lease.md, then tell me who pays", "Look at sales.csv and find the best month"):
        assert local_file_request(request)["file_operation"] == "read" and asked_about(request), request
    for request in ("Read note.txt", "Read note.txt and show me the contents"):
        assert local_file_request(request)["file_operation"] == "read" and asked_about(request) is None, request
    # "Read calc.py, find the bug and fix it" pasted the file into the chat and fixed nothing.
    for request in ("Read calc.py, find the bug and fix it", "Read test_calc.py and check it passes", "Read run.py and tell me what it prints"):
        assert local_file_request(request) is None and local_work_request(request)["coding"], request
    assert files_to_read("Compare a.md and b.md: which is cheaper?") == ["a.md", "b.md"]
    assert files_to_read("What port is set in conf/app.json?") == ["conf/app.json"]
    for request in ("How big is docs/plan.txt?", "Which files in src/v2 contain TODO?", "Show me lines 40 to 50 of rt/a.txt",
                    "Does docs/plan.txt exist?", "Change the port in conf/app.json to 81", "In the folder docs, what does plan.md say?"):
        assert files_to_read(request) == [], request


def test_named_files_are_read_without_asking_the_brain_for_a_plan():
    from app.agent.planner import Planner
    from app.intent.local_files import local_work_request

    planner = Planner.__new__(Planner)
    planner.registry = SimpleNamespace(names=lambda: ["read_file", "list_folder"])
    request = "Compare a.md and b.md: which is cheaper?"
    intent = RequestIntent(IntentKind.ACTION, .95, request, entities=local_work_request(request))
    steps = planner._deterministic_plan(request, intent)
    assert [(step.tool, step.arguments) for step in steps] == [("read_file", {"path": "a.md"}), ("read_file", {"path": "b.md"})]


def test_the_planner_sees_what_bears_on_the_goal_of_a_long_text_and_the_end_of_a_failing_run():
    from app.agent.core import _compact_history

    ran = {"tool": "python_execute_file", "verification": {"passed": False}, "arguments": {"path": "test_a.py"},
           "result": {"success": True, "output": {"exit_code": 1, "stdout": "x" * 5000 + " AssertionError: 4 != 5"}}}
    rows = _compact_history([_read("story.txt", _story()), ran], goal="Who hid the key?", room=1500)
    told = json.loads(rows[0]["returned"])
    assert "third hearth stone" in told["text"] and "the reply is written from all of it" in told["kept"] and "are not shown]" in told["text"]
    assert "AssertionError: 4 != 5" in rows[1]["returned"] and len(rows[1]["returned"]) < 1700
    twice = _compact_history([_read("story.txt", _story()), _read("story.txt", _story())], goal="Who hid the key?")
    assert twice[0]["returned"] == "(the whole file was read again later)" and "third hearth stone" in twice[1]["returned"]
    short = _compact_history([_read("a.txt", "only this")], goal="x")
    assert json.loads(short[0]["returned"]) == {"path": "a.txt", "content": "only this"}


# ---------------------------------------------------------------- the next question about the same file
def test_the_next_question_is_answered_from_the_file_as_it_is_now(tmp_path):
    """"What is the timeout in there?" was answered with a host and a log level the file does not have (2026-12-10)."""
    place = tmp_path / "app.json"
    place.write_text('{"host": "127.0.0.1", "port": 81, "timeout": 30}', encoding="utf-8")
    history = [_read(str(place), '{"host": "127.0.0.1", "port": 8080, "timeout": 30}'),
               {"tool": "edit_file", "result": {"success": True, "output": {"path": str(place), "replacements": 1}}}]
    given = reading.in_hand(history, "What is the timeout in there?", "Set the port in app.json to 81")
    assert '"timeout": 30' in given and '"port": 81' in given and "8080" not in given and "answer from this text alone" in given
    assert reading.in_hand(history, "Thanks!", "x") == "" and reading.in_hand([], "And the timeout?", "x") == ""
    place.unlink()
    assert reading.in_hand(history, "What is the timeout in there?", "x") == ""


def test_of_a_long_file_the_next_question_gets_the_parts_about_it(tmp_path):
    place = tmp_path / "story.txt"
    place.write_text(_story(), encoding="utf-8")
    given = reading.in_hand([_read(str(place), "x")], "And where is the key now?", "Read story.txt and tell me who hid the key")
    assert "third hearth stone" in given and "Only parts of it are shown" in given and reading.tokens(given) < 2900


def test_the_file_is_at_hand_for_a_few_messages_and_then_set_aside(tmp_path):
    place = tmp_path / "a.txt"
    place.write_text("The pond is 2.4 metres wide.", encoding="utf-8")
    service = AssistantService.__new__(AssistantService)
    service.runtime = SimpleNamespace(session=SimpleNamespace(last_task=SimpleNamespace(history=[_read(str(place), "x")], goal="Read a.txt")))
    given = [bool(service._file_in_hand("How wide is it?")) for _ in range(6)]
    assert given == [True] * 4 + [False] * 2
    service.runtime.session.last_task = None
    assert service._file_in_hand("How wide is it?") == ""


def test_the_writer_sees_the_file_just_before_the_question(tmp_path):
    from app.agent.conversation import ConversationService
    from app.memory.database import MemoryDatabase

    memory = MemoryDatabase(tmp_path / "chat.db")
    memory.initialize()
    brain = Brain("It is 30.")
    chat = ConversationService(brain, memory, "follow")
    chat.file_in_hand = "The file he asked about just before: timeout 30"
    chat.reply("What is the timeout in there?", modes=["BALANCED"])
    assert "timeout 30" in brain.asked[-1][-2] and brain.asked[-1][-1].endswith("What is the timeout in there?")


def test_nothing_found_in_any_part_is_not_told_as_never_mentioned():
    notes = reading.read_through(Brain("NOTHING"), "What colour is the ferryman's boat?", [Text("story.txt", _story())], 6000)
    assert "Everything was read" in notes and "boat 720" in notes and "ferryman 0" in notes and "colour 0" in notes
