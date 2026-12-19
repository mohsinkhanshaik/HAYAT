"""Questions with one exact result are worked out by a program before they are answered (app/exact_working.py)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.exact_working import (
    WRITE_PROGRAM, WRITE_RULE, Worked, disagrees, examples_of, kind_of, pasted_program, program_in, result_of,
    same_result, settled, with_result_noted, work_out,
)
from app.models.base import Message, ModelResponse

ROBOT = ("A robot starts at (0, 0) facing north on a grid; going north increases y and going east increases x. "
         "It follows these commands in order: turn around; forward 5; turn left 90 degrees; turn around; turn "
         "left 90 degrees; turn around; forward 1; turn left 90 degrees; forward 3. Where does it end up?")
RULE = ("Each list becomes its output by the same hidden rule.\n\n[4, 4, 7, 4, 1] -> [4, 7, 1]\n"
        "[2, 9, 9, 3] -> [9, 3]\n[5, 1, 5, 8, 8] -> [1, 5, 8]\n\nWhat is the output for [6, 0, 3, 0, 3]?")
PROGRAM = '''What exactly does this program print?

```python
s = "harbour"
r = ""
for i, ch in enumerate(s):
    r = ch.upper() + r if ch in "aeiou" else r + ch
print(r)
```'''


@pytest.mark.parametrize("kind, question", [
    ("steps", ROBOT),
    ("steps", "A 3 by 3 grid reads row 1: M S Q; row 2: Y E T; row 3: A U J. It is rotated 90 degrees clockwise. Which "
              "letter is now in the top-left corner?"),
    ("steps", "Day 1: 4 crates were received. Day 2: 3 crates were shipped. Day 3: 6 crates were received. The store "
              "started with 20 crates. How many crates are there now?"),
    ("steps", "My account starts at 500. I deposit 120, withdraw 40, transfer 60 to savings, then deposit 15 and withdraw "
              "30. What is left in the account?"),
    ("count", "How many different ways can 6 people be seated in a row if two of them refuse to sit together?"),
    ("count", "A fair die is rolled 5 times. What is the probability of getting at least 2 sixes, as a percentage?"),
    ("numbers", "What's the sum of all the prime numbers below 2000?"),
    ("numbers", "How many whole numbers from 1 to 5000 are divisible by 7 but not by 9?"),
    ("numbers", "what is the 100th prime number"),
    ("fewest", "You have a 3-litre jug and a 5-litre jug, both empty, and a tap. What is the smallest number of steps that "
               "leaves exactly 4 litres in one of them?"),
    ("fewest", "A knight moves on an 8x8 chessboard but may never land on b3 or d5. What is the smallest number of moves it "
               "needs to go from a1 to c4?"),
    ("logic", "Anna says Ben lies, Ben says Cara lies and Cara says both of them lie. Exactly one of them is telling the "
              "truth. Who is it?"),
    ("schedule", "Task A takes 4 days. Task B takes 6 days and can start only after A. Task C takes 3 days after A. How "
                 "long does the whole project take?"),
    ("dates", "And what date is 67 days after 18 Renfalium?"),
    ("rule", RULE),
    ("trace", PROGRAM),
])
def test_an_exact_question_is_recognised(kind, question):
    assert kind_of(question) == kind


@pytest.mark.parametrize("question", [
    "", "hi", "Turn left here?", "Explain how a fridge works and why it needs a compressor in the first place, please.",
    "Write a function that rotates a 3 by 3 grid 90 degrees clockwise and returns the new rows.",
    "I have 3 meetings today: 9am standup, 11am design review, and a 2pm one-on-one with Sara.",
    "lol same. any good songs 2 listen 2?", "How many ways are there to improve my sleep when I work nights, honestly?",
    "What's the fastest way to learn Spanish if I can only study at night after work?",
    "How many countries are there in Africa?", "How many prime ministers has Britain had since the second world war?",
    "What is the probability it rains tomorrow in Boston, roughly, going by the forecast you can see?",
    "The flow is: login -> token -> dashboard. What does the token step do and why is it needed here?",
    "What are the steps to get a passport renewed in 2026, and how long does it usually take these days?",
    "What does this function do?\n```python\ndef f(x):\n    return x + 1\n```",
    "Why does this print nothing? Fix it.\n```python\nfor i in []:\n    print(i)\n```",
])
def test_ordinary_talk_is_not(question):
    assert kind_of(question) == ""


def test_examples_are_read_as_values_or_as_plain_text():
    pairs, asked = examples_of(RULE)
    assert pairs[0] == ([4, 4, 7, 4, 1], [4, 7, 1]) and len(pairs) == 3 and asked == [6, 0, 3, 0, 3]
    pairs, asked = examples_of("1. cat -> tac\n2. stone -> enots\nWhat does 'lamp' become?")
    assert pairs == [("cat", "tac"), ("stone", "enots")] and asked == "lamp"
    pairs, asked = examples_of("Input: 3 -> Output: 9\nInput: 5 -> Output: 25\n12 -> ?")
    assert pairs == [(3, 9), (5, 25)] and asked == 12
    assert examples_of("no examples here") == ([], None)


def test_only_a_plain_program_is_run_for_him():
    assert "enumerate" in pasted_program(PROGRAM)
    for code in ("import os\nprint(os.getcwd())", "print(open('x').read())", "print(().__class__)",
                 "import sys\nprint(sys.maxsize.bit_length.evil)", "x = 1"):
        assert pasted_program(f"What does this print?\n```python\n{code}\n```") == "", code
    assert pasted_program(PROGRAM + "\nThere is a bug, please fix it.") == ""


def test_the_program_is_taken_out_of_the_reply():
    assert program_in("Sure:\n```python\nprint('RESULT:', 3)\n```\nDone.") == "print('RESULT:', 3)"
    assert program_in("```python\nprint('RESULT:', 3)") == "print('RESULT:', 3)"         # the fence was never closed
    assert program_in("print('RESULT:', 3)") == "print('RESULT:', 3)"
    assert program_in("NO PROGRAM") == "" and program_in("It depends on the weather.") == ""
    assert result_of("step 1\nRESULT: 79 committees\n") == "79 committees"
    assert result_of("RESULT: 3\nNameError: name 'x' is not defined (line 4)") == "" and result_of("79") == ""


class Scripted:
    """The brain, saying the next thing each time; what it was asked is kept."""

    def __init__(self, *said: str) -> None:
        self.said, self.asked = list(said), []

    def __call__(self, messages: list, temperature: float) -> str:
        self.asked.append((messages, temperature))
        return self.said.pop(0)


def block(code: str) -> str:
    return f"```python\n{code}\n```"


def test_a_program_runs_and_its_result_is_kept():
    ask = Scripted(block("from itertools import permutations\nrows = [p for p in permutations('ABCDEF') "
                         "if abs(p.index('A') - p.index('B')) > 1]\nprint('RESULT:', len(rows))"))
    worked = work_out("How many ways ...", "count", [Message("user", "How many ways ...")], ask)
    assert worked.result == "480" and worked.attempts == 1 and "permutations" in worked.program
    assert ask.asked[0][0][-1].content == WRITE_PROGRAM
    note = worked.note()
    assert "480" in note and "permutations" in note and "RESULT" in note
    assert worked.record()["result"] == "480"


def test_an_error_goes_back_for_another_try():
    ask = Scripted(block("print('RESULT:', totl)"), block("print('RESULT:', 7)"))
    worked = work_out("q", "count", [Message("user", "q")], ask)
    assert worked.result == "7" and worked.attempts == 2
    again = ask.asked[1][0]
    assert "NameError" in again[-1].content and "(line 1)" in again[-1].content and "totl" in again[-2].content


def test_no_answer_found_is_doubted_once_and_then_believed():
    ask = Scripted(block("print('RESULT:', None)"), block("print('RESULT:', None)"))
    worked = work_out("q", "fewest", [Message("user", "q")], ask)
    assert worked.result == "None" and worked.attempts == 2 and "modelled wrongly" in ask.asked[1][0][-1].content


def test_a_question_no_program_can_settle_is_left_to_the_brain():
    assert work_out("q", "count", [Message("user", "q")], Scripted("NO PROGRAM")) is None
    broken = block("print(1 / 0)")
    assert work_out("q", "count", [Message("user", "q")], Scripted(broken, broken, broken)) is None
    slow = iter([0.0, 500.0, 500.0, 500.0])
    ask = Scripted(broken)
    assert work_out("q", "count", [Message("user", "q")], ask, clock=lambda: next(slow)) is None and len(ask.asked) == 1


def test_a_rule_of_ordinary_steps_is_searched_for_and_the_brain_is_not_asked():
    worked = work_out(RULE, "rule", [Message("user", RULE)], Scripted())
    assert worked.result == "[0, 3]" and worked.rule == "drop the first item, then drop repeats, keeping the first of each"
    note = worked.note()
    assert "[6, 0, 3, 0, 3] -> [0, 3, 0, 3] -> [0, 3]" in note and "no trying out" in note
    assert worked.record()["rule"] == worked.rule


def test_two_rules_that_fit_are_both_said():
    question = "3 -> 9\n5 -> 25\nWhat does 12 become?"
    worked = work_out(question, "rule", [Message("user", question)], Scripted())
    assert worked.result == "144" and "add up the squares of its digits, which gives 5" in worked.note()


#: How many letters the English word for each number has: no sequence of list operations says that.
LETTERS = ("Each list becomes its output by the same hidden rule.\n[1, 2, 3] -> [3, 3, 5]\n[4, 6, 8] -> [4, 3, 5]\n"
           "[7, 10, 9] -> [5, 3, 4]\nWhat is the output for [5, 3]?")


def test_a_rule_the_search_does_not_know_is_written_by_the_brain_and_has_to_fit_every_example():
    wrong = block("def rule(x):\n    return [v + 2 for v in x]")
    right = block("def rule(x):\n    words = 'zero one two three four five six seven eight nine ten'.split()\n"
                  "    return [len(words[v]) for v in x]")
    ask = Scripted(wrong, right)
    worked = work_out(LETTERS, "rule", [Message("user", LETTERS)], ask)
    assert worked.solved and worked.result == "[4, 5]" and worked.attempts == 2 and not worked.rule
    assert ask.asked[0][0][-1].content == WRITE_RULE and ask.asked[1][1] > ask.asked[0][1]
    told = ask.asked[1][0][-1].content
    assert "(wrong: the example says [3, 3, 5])" in told and "not the rule" in told
    assert "fits every example" in worked.note()


def test_a_rule_that_copies_the_examples_is_no_rule_and_none_found_is_said():
    copied = block("def rule(x):\n    return {3: [3, 3, 5]}.get(len(x), x)")
    worked = work_out(LETTERS, "rule", [Message("user", LETTERS)], Scripted(*[copied] * 3))
    assert not worked.solved and len(worked.tried) == 3
    assert "no rule that fits" in worked.note() and not disagrees(worked, "It is [1, 2].")


def test_a_pasted_program_is_simply_run():
    worked = work_out(PROGRAM, "trace", [Message("user", PROGRAM)], Scripted())
    assert worked.result == "UOAhrbr" and "prints, run just now" in worked.note()
    assert "i=1, ch='a', r='Ah'" in worked.note()                       # what each pass of the loop left


def test_the_passes_of_a_loop_are_shown_without_touching_what_it_prints():
    code = "seen = []\nfor n in range(3):\n    if n == 1:\n        continue\n    seen.append(n * n)\nprint(seen)"
    worked = work_out(f"What does this print?\n```python\n{code}\n```", "trace", [], Scripted())
    assert worked.result == "[0, 4]"
    assert "n=0, seen=[0]\nn=1, seen=[0]\nn=2, seen=[0, 4]" in worked.printed
    long = "total = 0\nfor n in range(1000):\n    total += n\nprint(total)"
    worked = work_out(f"What does this print?\n```python\n{long}\n```", "trace", [], Scripted())
    assert worked.result == "499500" and worked.printed.count("\nn=") == 40 and worked.printed.endswith("...")
    plain = work_out("What does this print?\n```python\nprint(3 * 4)\n```", "trace", [], Scripted())
    assert plain.printed.strip() == "12"


def test_a_careful_turn_has_two_programs_agree():
    ask = Scripted(block("print('RESULT:', 79)"), block("print('RESULT: 79 committees')"))
    worked = work_out("q", "count", [Message("user", "q")], ask, twice=True)
    assert worked.agreed and "gives the same" in worked.note() and worked.record()["second_program"] == "agrees"
    ask = Scripted(block("print('RESULT:', 79)"), block("print('RESULT:', 119)"), block("print('RESULT:', 119)"))
    assert work_out("q", "count", [Message("user", "q")], ask, twice=True).result == "119"     # two against one
    ask = Scripted(block("print('RESULT:', 2)"), block("print('RESULT:', 3)"), "NO PROGRAM", block("print('RESULT:', 3)"))
    assert work_out("q", "count", [Message("user", "q")], ask, twice=True).result == "3"       # one gave up: one more
    ask = Scripted(*[block(f"print('RESULT:', {n})") for n in (1, 2, 3, 4, 5)])
    split = work_out("q", "count", [Message("user", "q")], ask, twice=True)
    assert split.others == ("2", "3", "4", "5") and "gave 2 and 3" in split.note() and not disagrees(split, "It is 2.")


@pytest.mark.parametrize("result, reply, wrong", [
    ("79", "There are 79 possible committees.", False),
    ("79", "49 + 35 + 35 = 119.\n\nANSWER: 119\nCONFIDENCE: 98", True),
    ("79", "165 − 9 − 84 + 7 = 79\n\n**Answer: 79**", False),
    ("605877", "The sum is 605,877.", False),
    ("9/116", "The probability is 9/116, about 7.8%.", False),
    ("0.196245", "About 19.6%.", False),
    ("0.196245", "About 21%.", True),
    ("[0, 6, 9, 1, 8]", "ANSWER: [0,6,9,1,8]", False),
    ("[0, 6, 9, 1, 8]", "ANSWER: [9, 0, 6, 1, 8]", False),         # the same numbers: left to the reader, not "wrong"
    ("[0, 6, 9, 1, 8]", "ANSWER: [9, 0, 6]", True),
    ("(-3, -4) west", "It ends at (−3, −4), facing west.", False),
    ("(-3, -4) west", "Answer: (3, -4) facing east", True),
    ("P", "Answer: P", False), ("P", "Answer: J", True),
    ("True", "Yes, it is.", False), ("Monday", "That was a Monday.", False), ("Monday", "It was a Tuesday.", True),
])
def test_the_reply_is_held_to_the_result(result, reply, wrong):
    assert disagrees(Worked("count", "p", f"RESULT: {result}", result), reply) is wrong


def test_results_worded_differently_are_the_same():
    assert same_result("79", "79 committees") and same_result("0.5", "1/2") and not same_result("79", "119")
    assert same_result("Monday", "monday") and not same_result("Monday", "Tuesday")


class Brain:
    """A provider that writes a program when asked for one (the next of several) and otherwise gives the next reply."""

    name = model = "brain"

    def __init__(self, program: str | list[str], *replies: str) -> None:
        self.programs = [program] if isinstance(program, str) else list(program)
        self.replies, self.calls = list(replies), []

    def list_models(self):
        return ["brain"]

    def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None):
        self.calls.append(list(messages))
        last = getattr(messages[-1], "content", "")
        if last != WRITE_PROGRAM:
            said = self.replies.pop(0)
        else:
            said = self.programs.pop(0) if len(self.programs) > 1 else self.programs[0]
        return ModelResponse(content=said, model="brain", provider="ollama")


def test_a_stubborn_wrong_reply_is_replaced_where_the_result_is_certain():
    worked = work_out(PROGRAM, "trace", [], Scripted())
    reply = settled(worked, "The vowels reset r, so it ends as:\n\n```\nUr\n```\n\nANSWER: Ur\nCONFIDENCE: 97")
    assert reply.startswith("It prints:\n\n```\nUOAhrbr\n```") and reply.endswith("ANSWER: UOAhrbr\nCONFIDENCE: 97")
    assert "reset" not in reply and "i=0, ch='h'" in reply
    rule = work_out(RULE, "rule", [], Scripted())
    reply = settled(rule, "It keeps unique values.\n\n**Answer: [6, 0]**")
    assert "drop the first item" in reply and reply.endswith("**Answer: [0, 3]**") and "unique values" not in reply


def test_what_the_program_gives_is_noted_above_the_answer_lines():
    worked = Worked("count", "p", "RESULT: 79", "79")
    noted = with_result_noted(worked, "49 + 35 + 35 = 119.\n\nANSWER: 119\nCONFIDENCE: 98")
    assert noted == "49 + 35 + 35 = 119.\n\nThe program I ran for this gives: 79\n\nANSWER: 119\nCONFIDENCE: 98"
    assert with_result_noted(worked, "It is 119.").endswith("The program I ran for this gives: 79")


def conversation(tmp_path, brain, compute=True):
    from app.agent.conversation import ConversationService
    from app.memory.database import MemoryDatabase

    memory = MemoryDatabase(tmp_path / f"m{id(brain)}.db")
    memory.initialize()
    service = ConversationService(brain, memory, "exact")

    def no_advice(*_):
        raise AssertionError("no second opinion is asked for on a calculation")

    service.council = SimpleNamespace(escalation=SimpleNamespace(compute=compute), last_attempts=[],
                                      advisors=no_advice if compute else (lambda *a: []))
    return service, memory


def test_the_reply_is_written_from_the_program(tmp_path):
    brain = Brain(block("print('facing west')\nprint('RESULT: (-3, -4) west')"),
                  "Turning around twice cancels out, so it walks south 5, north 1, then west 3 and ends at (-3, -4), "
                  "facing west.")
    service, memory = conversation(tmp_path, brain)
    assert "(-3, -4)" in service.reply(ROBOT)
    assert len(brain.calls) == 2
    assert "RESULT: (-3, -4) west" in brain.calls[1][-1].content          # the last thing read before writing
    row = memory.conversation_history("exact", 1)[-1]
    assert "worked_out" in str(row.get("metadata"))


def test_a_reply_that_says_something_else_is_written_again(tmp_path):
    brain = Brain(block("print('RESULT: (-3, -4) west')"), "It ends at (3, -4), facing east.",
                  "It ends at (-3, -4), facing west.")
    service, _ = conversation(tmp_path, brain)
    reply = service.reply(ROBOT)
    assert "(-3, -4)" in reply and "(3, -4), facing east" not in reply
    assert "(-3, -4) west" in brain.calls[2][-1].content
    stubborn = Brain([block("print('RESULT: (-3, -4) west')"), "NO PROGRAM"], "It ends at (3, -4), facing east.",
                     "It ends at (3, -4), facing east.")
    service, _ = conversation(tmp_path, stubborn)
    assert "The program I ran for this gives: (-3, -4) west" in service.reply(ROBOT)


def test_saying_that_the_program_checked_it_is_no_false_claim(tmp_path):
    brain = Brain(block("print('RESULT: (-3, -4) west')"),
                  "I checked every step with a short program: it ends at (-3, -4), facing west.")
    service, _ = conversation(tmp_path, brain)
    assert service.reply(ROBOT).startswith("I checked every step with a short program") and len(brain.calls) == 2


def test_without_the_calculation_setting_nothing_changes(tmp_path):
    brain = Brain("", "It ends at (-3, -4), facing west.")
    service, _ = conversation(tmp_path, brain, compute=False)
    service.reply(ROBOT)
    assert len(brain.calls) == 1 and not any(WRITE_PROGRAM in str(getattr(m, "content", "")) for m in brain.calls[0])


WALK = ("A walker starts at the point (0, 0) and must reach (5, 7). Each step adds 1 to either the x or the y coordinate. "
        "The walker may never stand on these points: (1, 5), (4, 2), (4, 6). How many different paths are there?")


def test_a_second_program_decides_when_the_writer_insists(tmp_path):
    """The program said 270 and the reply 240, twice (championship, live on 2026-12-09)."""
    insists = "By inclusion and exclusion there are 240 paths."
    agrees = Brain([block("print('RESULT: 270')"), block("print('RESULT:', 27 * 10)")], insists, insists)
    service, memory = conversation(tmp_path, agrees)
    reply = service.reply(WALK)
    assert reply.startswith("270") and "a second one, written separately, gives the same" in reply and "240" not in reply
    assert "RESULT: 270" not in " ".join(str(getattr(m, "content", "")) for m in agrees.calls[3]), "written without the first"
    assert "'second_program': 'agrees'" in str(memory.conversation_history("exact", 1)[-1].get("metadata")).replace('"', "'")

    (tmp_path / "other").mkdir()
    writer_was_right = Brain([block("print('RESULT: 270')"), block("print('RESULT: 240')")], insists, insists)
    service, _ = conversation(tmp_path / "other", writer_was_right)
    assert service.reply(WALK) == insists


def test_a_result_a_program_worked_out_outlives_a_repair_of_the_sums(tmp_path):
    slip = "There are 270 paths: 792 in all, and 90 + 90 + 420 = 610 of them touch a blocked point."
    drifts = Brain(block("print('RESULT: 270')"), slip, "There are 240 paths: 792 - 600 + 48 = 240.")
    service, _ = conversation(tmp_path, drifts)
    reply = service.reply(WALK)
    assert reply.startswith("270") and "240" not in reply and "610" not in reply
    assert "The final answer stays 270" in drifts.calls[2][-1].content

    (tmp_path / "good").mkdir()
    repaired = "There are 270 paths, after leaving out those through a blocked point: 792 - 522 = 270."
    service, _ = conversation(tmp_path / "good", Brain(block("print('RESULT: 270')"), slip, repaired))
    assert service.reply(WALK) == repaired


def test_a_plainly_said_result_claims_a_second_program_only_when_one_ran():
    from dataclasses import replace

    one = Worked("count", "print(1)", "RESULT: 270\n", "270")
    assert "second" not in settled(one, "240 paths") and settled(one, "240 paths").startswith("270.")
    assert "a second one, written separately" in settled(replace(one, agreed=True), "240 paths")
