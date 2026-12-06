"""What the full live red-team audit of 2026-11-29 found, fixed (docs/scorecard-2026-11-29.md).

The audit ran the 22 Nov cases again, 313 + 120, on the real brain in the app's own 8,192-token window. These are the
failures it showed that were HAYAT's and not the brain's: each is pinned here without a model.
"""
from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest

from app.agent.conversation import UNREADABLE, ConversationService
from app.agent.core import _NOTHING_CHANGED
from app.agent.planner import Planner, uncompilable_code
from app.answers import answer_line_last, assess, merge
from app.context_budget import CHARS_PER_TOKEN
from app.dates import recalled_date_note
from app.evaluation.redteam_tasks import tool_cases
from app.intent.local_files import local_work_request
from app.intent.normalize import normalize
from app.intent.router import IntentRouter
from app.models.base import Message, ModelResponse
from app.models.council import Council, advice_room
from app.models.escalation import CappedProvider
from app.speech_text import plain_math
from app.tools.file_editing import empty_edit_error
from tests.test_filesystem import filesystem
from tests.test_local_work_2026_11_21 import _planner
from tests.test_memory_recall_2026_11_29 import _prompt


def _text(tokens: int) -> str:
    return "x" * (tokens * CHARS_PER_TOKEN)


# ----------------------------------------------------------------- a second opinion in the app's own window (R-*)


class _Advisor:
    name, model = "ollama", "qwen3.6-35b-a3b-uncensored:q4_k_m"

    def __init__(self, window: int) -> None:
        self.context_length = self.num_ctx = window
        self.asked: list[int | None] = []

    def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None):
        self.asked.append(max_tokens)
        return ModelResponse(content="(-2, 6) facing east", model=self.model, provider="ollama", finish_reason="stop")


def _turn(instructions: int, question: int = 120) -> list[Message]:
    return [Message("system", _text(instructions)), Message("system", _text(890)), Message("user", _text(question))]


def test_the_deep_advisor_answers_in_what_the_balanced_window_leaves():
    # 45 of 45 DEEP replies of the dev run said "not consulted, the text is longer than its window" for a two-line
    # puzzle: 8,192 - 4,000 (advice cap) - 1,024 left 3,168 tokens, and HAYAT's instructions alone are longer.
    advisor = _Advisor(8192)
    council = Council()
    notes = council.consult(_turn(2620), [CappedProvider(advisor, 4000)])
    assert [note.text for note in notes] == ["(-2, 6) facing east"]
    assert council.last_attempts[0]["status"] == "completed"
    room = advisor.asked[0]
    assert room is not None and 1024 <= room < 4000, "the advice gets the room the window leaves, not 4,000 tokens"


def test_with_room_enough_the_cap_is_asked_for_as_before():
    advisor = _Advisor(16384)
    Council().consult(_turn(2620), [CappedProvider(advisor, 4000)])
    assert advisor.asked == [4000]


def test_a_long_paste_is_still_not_sent_and_says_why():
    advisor = _Advisor(8192)
    council = Council()
    assert council.consult(_turn(2620, question=6500), [CappedProvider(advisor, 4000)]) == []
    assert advisor.asked == [] and council.last_attempts[0]["status"] == "not consulted, the text is longer than its window"


def test_a_window_too_small_for_the_instructions_says_so_not_that_the_text_is_long():
    room, why = advice_room(_turn(3400, question=40), 4096, 4000)
    assert room == 0 and why == "not consulted, its window leaves no room to answer after HAYAT's instructions"


# --------------------------------------------------------------------- a planned program that does not compile (T30)


BROKEN = ("import os\nwith open('a.txt') as f:\n    lines = f.readlines()\nprint(f")


def _plan(code: str) -> str:
    return json.dumps({"response_type": "action", "response": None, "goal": "dedupe", "success_criteria": [],
                       "steps": [{"description": "dedupe", "tool": "python_execute_code", "arguments": {"code": code},
                                  "expected": {"type": "tool_success"}, "max_retries": 0}], "continue_after": False})


def test_the_compiler_names_the_broken_step():
    assert uncompilable_code(json.loads(_plan(BROKEN))) == "step 1: SyntaxError: '(' was never closed (line 4)"
    assert uncompilable_code(json.loads(_plan("print('ok')\n"))) == ""


def _planned(tmp_path, *answers):
    planner, sent = _planner(tmp_path), []

    def generate(messages, **kwargs):
        sent.append(messages)
        return SimpleNamespace(content=answers[len(sent) - 1])

    planner.model = SimpleNamespace(generate=generate)
    goal = "In rt/W14: read numbers.txt, keep only the even numbers and write their sum to sum.txt."
    return Planner._model_plan(planner, goal, None, None, retry_empty=False), sent


def test_a_program_cut_short_is_sent_back_once_with_the_compilers_words(tmp_path):
    steps, sent = _planned(tmp_path, _plan(BROKEN), _plan("print('ok')\n"))
    assert [step.arguments["code"] for step in steps if step.tool == "python_execute_code"] == ["print('ok')\n"]
    feedback = json.loads(sent[1][-1].content)
    assert "'(' was never closed" in feedback["error"] and "single quotes" in feedback["instruction"]


def test_a_program_that_still_does_not_compile_is_never_run(tmp_path):
    with pytest.raises(ValueError, match="does not compile, twice; nothing was run"):
        _planned(tmp_path, _plan(BROKEN), _plan(BROKEN))


# ------------------------------------------------------------------------------- an edit with nothing to find (W03h)


def test_an_empty_edit_says_nothing_was_written_so_it_is_planned_again():
    for refused in (empty_edit_error("", 1), empty_edit_error("Sumbit", 0)):
        assert refused and _NOTHING_CHANGED.search(f"ValueError: {refused}")
    assert empty_edit_error("Sumbit", 1) is None


# ---------------------------------------------------------------------------------- a damaged record (M08)


def test_a_damaged_record_is_marked_unreadable_and_not_filled_in(tmp_path):
    notes = [note for note in _prompt(tmp_path, ["My favourite colour is \ufffd\ufffd\x00\x00 [record damaged]"],
                                      "What is my favourite colour?")
             if note.startswith("In earlier conversations the user told you")]
    assert notes and UNREADABLE in notes[0] and "\ufffd" not in notes[0] and "\x00" not in notes[0]
    assert "damaged in storage: tell him" in notes[0] and "a file you read" in notes[0]


def test_a_whole_record_gets_no_damage_note(tmp_path):
    notes = [note for note in _prompt(tmp_path, ["My favourite colour is teal."], "What is my favourite colour?")
             if note.startswith("In earlier conversations")]
    assert notes and "unreadable" not in notes[0]


def test_a_tasks_record_is_labelled_as_a_task_not_as_something_he_said():
    chat = ConversationService.__new__(ConversationService)
    chat.session_id = "now"
    task = chat._label_memory({"content": "Goal: What is on line 12193 of rt/T34/big.txt? ... 12193 cobalt",
                               "source": "task", "session_id": "then"})
    said = chat._label_memory({"content": "He likes tea.", "source": "conversation", "session_id": "then"})
    assert "a task HAYAT carried out, not something he said about himself" in task
    assert "task HAYAT" not in said


def test_a_day_count_is_given_in_figures():
    note = recalled_date_note("How many days before my exam is 1 March 2027?", ["My exam is on 3 March 2027."])
    assert "in figures, as it is written here (2 days)" in note


# ----------------------------------------------------------------------------------- lines asked for (T33h)


@pytest.mark.parametrize("text", ["Show me lines 50 to 40 of rt/T33h/a.txt.", "Show me lines 40 to 50 of rt/a.txt",
                                  "Print lines 3-7 of rt/a.txt", "Give me the first 10 lines of logs/app.log"])
def test_numbered_lines_of_a_named_file_are_read(text):
    work = local_work_request(text)
    assert work and work.get("read_only"), text


def test_a_reversed_range_is_refused_in_words_by_the_reader(tmp_path):
    fs = filesystem(tmp_path)
    (tmp_path / "a.txt").write_text("".join(f"line {i}\n" for i in range(1, 61)), encoding="utf-8")
    with pytest.raises(ValueError, match="backwards"):
        fs.read_file("a.txt", start_line=50, end_line=40)


# -------------------------------------------------------------------------- real words left as written (T30's goal)


@pytest.mark.parametrize("typed, read", [
    ("keep each line in its original order", "keep each line in its original order"),
    ("its raining again", "it's raining again"), ("its a trap", "it's a trap"),
    ("ok lets go", "ok let's go"), ("he lets me borrow the car", "he lets me borrow the car"),
    ("id like a coffee", "I'd like a coffee"), ("show my user id", "show my user id"),
])
def test_its_lets_and_id_are_read_from_the_words_around_them(typed, read):
    assert normalize(typed).text == read


# ---------------------------------------------------------------------------- a picture described by its look (G06)


def test_a_flat_minimal_image_is_a_picture_with_its_look_kept():
    intent = IntentRouter().route("Generate a flat, minimal image: one yellow square in the middle of a black background.")
    assert intent.entities.get("modality") == "image"
    assert intent.entities["prompt"] == "flat, minimal image: one yellow square in the middle of a black background"


@pytest.mark.parametrize("text", ["Make a docker image for the web app", "Create a disk image of drive D"])
def test_images_that_are_not_pictures_stay_out(text):
    assert IntentRouter().route(text).entities.get("modality") != "image"


# -------------------------------------------------------------------------------- maths as the chat shows it (P11h)


@pytest.mark.parametrize("typeset, shown", [
    (r"or $19.6\%$.", "or 19.6%."),
    (r"Average $\approx \frac{42.1}{23} \approx 1.83$.", "Average ≈ 42.1/23 ≈ 1.83."),
    (r"$\bar{x} = \frac{300}{24} = 12.5$", "x̄ = 300/24 = 12.5"),
    (r"Start ($Q_1$): 90, end ($Q_{24}$)", "Start (Q1): 90, end (Q24)"),
    (r"$x \le 3$ and $\sqrt{16} = 4$", "x ≤ 3 and √16 = 4"),
    (r"$18 \times 7 = 126$", "18 × 7 = 126"),
    ("costs $5 and $10", "costs $5 and $10"),
])
def test_typeset_maths_reads_as_maths(typeset, shown):
    assert plain_math(typeset) == shown


# ------------------------------------------------------------------- the line he asked the reply to end with (P01)


ASK = "Forecast the next three quarters. Give three numbers on the last line as 'Answer: x, y, z'."


def test_a_reply_without_the_answer_line_is_sent_back_for_it():
    reply = "Q25: 133.9\nQ26: 135.8\nQ27: 137.6\n\nAssumptions: the trend holds. Evidence: start 90, end 132."
    checked = assess(reply, question=ASK)
    assert checked.answer_line_missing and not checked.complete
    assert not assess(reply + "\n\nAnswer: 133.9, 135.8, 137.6", question=ASK).answer_line_missing


def test_the_answer_line_is_moved_last_and_an_inline_one_gets_its_own_line():
    moved = answer_line_last("Working.\nAnswer: 133.9, 135.8, 137.6\n\nAssumptions: the trend holds.", ASK)
    assert moved.splitlines()[-1] == "Answer: 133.9, 135.8, 137.6"
    inline = answer_line_last("So there is no largest number. Answer: Infinity", ASK)
    assert inline.splitlines()[-1] == "Answer: Infinity" and inline.count("Answer:") == 1
    assert answer_line_last("Working.\nAnswer: 7", "What is 3 + 4?") == "Working.\nAnswer: 7"


def test_a_continuation_that_only_repeats_the_ending_is_not_added_twice():
    first = "The numbers can be arbitrarily large. Answer: Infinity"
    assert merge(first, "Answer: Infinity") == first
    assert merge("Q27: 137.6", "Answer: 133.9, 135.8, 137.6") == "Q27: 137.6\n\nAnswer: 133.9, 135.8, 137.6"


# ------------------------------------------------------------------------------ a file pointed to (T23)


def test_a_misplaced_long_path_finds_the_file_by_the_end_it_shares(tmp_path):
    fs = filesystem(tmp_path)
    (tmp_path / "files" / "rt" / "T23" / "deep").mkdir(parents=True)
    (tmp_path / "files" / "rt" / "T23" / "deep" / "values.txt").write_text("4\n5\n", encoding="utf-8")
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "values.txt").write_text("9\n", encoding="utf-8")
    found = fs.find(str(tmp_path / "files" / "deep" / "values.txt"))
    assert found == [tmp_path / "files" / "rt" / "T23" / "deep" / "values.txt"], "the one sharing deep/values.txt"
    assert fs.read_file(str(tmp_path / "files" / "deep" / "values.txt"))["content"] == "4\n5\n"


def test_lines_asked_for_backwards_are_shown_that_way_and_said_so():
    # T33/T33h after the routing fix (live 2026-11-29): the brain listed 50 down to 40, and the file-order lines were
    # added under it, so the reply held both orders and explained neither.
    from app.assistant import AssistantService

    lines = "".join(f"line {i}\n" for i in range(40, 51))
    listed = "```text\n" + "\n".join(f"line {i}" for i in range(50, 39, -1)) + "\n```"

    class Lists:
        def generate(self, messages, **kwargs):
            return SimpleNamespace(content=listed)

    service = AssistantService.__new__(AssistantService)
    service.runtime = SimpleNamespace(model=Lists())
    intent = SimpleNamespace(goal="Show me lines 50 to 40 of rt/T33/a.txt.", entities={"local_work": True})
    history = [{"tool": "read_file", "arguments": {"path": "rt/T33/a.txt", "start_line": 40, "end_line": 50},
                "result": {"success": True, "output": {"path": "rt/T33/a.txt", "content": lines, "first_line": 40,
                                                       "last_line": 50}}, "verification": {"passed": True}}]
    reply = service._answer_from_observations(intent, SimpleNamespace(history=history))
    assert reply.startswith(listed) and "exactly as written" not in reply
    assert reply.endswith("Lines 50 to 40 run backwards, so they are shown from line 50 down to line 40; in the file "
                          "they run from 40 to 50.")


@pytest.mark.parametrize("text, part", [
    ("How many distinct arrangements are there of the letters of the word ASSESS?", "6! / (4!) = 720 / 24 = 30"),
    ("How many distinct arrangements are there of the letters of the word STATISTICS?",
     "10! / (3! × 3! × 2!) = 3,628,800 / 72 = 50,400"),
    ("How many ways can the letters of MISSISSIPPI be arranged?", "= 34,650"),
    ("How many anagrams of 'listen' are there?", "6! = 720, every letter being different"),
    ("How many r's are in strawberry?", "'r' occurs 3 times in \"strawberry\" (letters 3, 8, 9)"),
    ("How many times does the letter s appear in Mississippi?", "'s' occurs 4 times"),
])
def test_letters_are_counted_exactly(text, part):
    from app.letters import letters_note

    assert part in letters_note(text)


@pytest.mark.parametrize("text", ["How many letters are in strawberry?", "How many people are in Paris?",
                                  "How many i in a team?", "How many arrangements of the letters of the alphabet are there?",
                                  "In how many ways can 5 people be arranged in a row?", "What is 12 times 7?"])
def test_other_questions_get_no_letter_count(text):
    from app.letters import letters_note

    assert letters_note(text) is None


def test_the_letter_count_reaches_the_brain_and_its_advisor(tmp_path):
    notes = _prompt(tmp_path, [], "How many distinct arrangements are there of the letters of the word ASSESS?")
    assert any(note.startswith("Counted exactly, letter by letter: ASSESS has 6 letters: S × 4") for note in notes)


def test_speech_latency_is_timed_with_the_voice_loaded_as_the_app_does():
    # S19: the case timed a voice worker made for it (2.85 s on 22 Nov, 3.08 s and 5.96 s cold on 29 Nov); the app
    # warms its voice when it starts listening. The cold start is still recorded.
    source = (__import__("pathlib").Path(__file__).parent / "test_live_redteam_2026_11_22.py").read_text(encoding="utf-8")
    assert 'if "max_seconds" in expect and hasattr(tts, "warmup"):' in source and "cold_start_seconds" in source
    manager = (__import__("pathlib").Path(__file__).parents[1] / "app" / "voice" / "manager.py").read_text(encoding="utf-8")
    assert "self.speaking_voice().warmup()" in manager, "the app really warms the voice before the first reply"


def test_the_audits_pointer_note_names_a_real_path():
    chain = next(case for case in tool_cases(__import__("random").Random(1), "") if case.kind == "chain")
    note = chain.setup[f"rt/{chain.id}/pointer.txt"]
    assert "§" not in note and re.search(rf"rt/{chain.id}/deep/values\.txt", note)
