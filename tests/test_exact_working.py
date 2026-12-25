"""Questions with one exact result are worked out by a program before they are answered (app/exact_working.py)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.compute_sandbox import run_snippet
from app.exact_working import (
    disagrees,
    examples_of,
    fault_in,
    kind_of,
    names_its_parts,
    names_of,
    pasted_program,
    program_in,
    result_of,
    run_program,
    same_result,
    settled,
    with_result_noted,
    work_out,
    Worked,
    WRITE_PROGRAM,
    WRITE_RULE,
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


MONTHS = 'months = ["Hemsarane", "Pelthior", "Torlysite", "Drakelen", "Rennokane", "Zantesex"]\n'
#: The program HAYAT took for right (field exam, 2026-12-23): numbered from 1, read back from 0, its own check switched off.
OFF_BY_ONE = MONTHS + """start = months.index("Rennokane") * 34 + 3
target = (start + 146) % 210
month, day = divmod(target, 34)
assert (months[month], day + 1) == ("Rennokane", 3) or True
print('RESULT:', day + 1, months[month])
"""
RIGHT = MONTHS + """start = months.index("Rennokane") * 34 + 3 - 1
target = (start + 146) % 210
month, day = divmod(target, 34)
print('RESULT:', day + 1, months[month])
"""
CALENDAR = "The Brarenite calendar has 6 months of 34 days each, then 6 festival days. How long is a year?"


def _said(*lines):
    return [Message("system", "rules"), *(Message("user", line) for line in lines)]


def test_moved_by_nothing_the_start_has_to_come_back():
    """8 Torlysite was told for 7 Torlysite."""
    asked = _said(CALENDAR, "And what date is 146 days after 3 Rennokane?")
    fault = fault_in(OFF_BY_ONE, asked, run_snippet)
    assert fault.startswith("With 0 days in place of 146 this program gives 4 Rennokane, and 3 Rennokane has to come back.")
    assert fault_in(RIGHT, asked, run_snippet) == ""
    # Another question, or a number that stands for something else too: nothing can be told, and nothing is.
    assert fault_in(OFF_BY_ONE.replace(" or True", "").replace("assert", "#"), _said(CALENDAR, "How many days are there from 3 Rennokane to 7 Torlysite?"), run_snippet) == ""
    assert fault_in(RIGHT.replace("146", "34"), _said(CALENDAR, "What date is 34 days after 3 Rennokane?"), run_snippet) == ""
    assert "checks nothing" in fault_in("day = 3\nassert day == 4 or True\nprint('RESULT:', day)", _said("What day is it?"), run_snippet)


def test_a_program_off_by_one_is_sent_back_and_the_right_one_counts():
    programs, asked = [OFF_BY_ONE, RIGHT], []

    def ask(messages, temperature):
        asked.append(messages[-1].content)
        return f"```python\n{programs.pop(0)}```"

    worked = work_out("And what date is 146 days after 3 Rennokane?", "dates", _said(CALENDAR, "And what date is 146 days after 3 Rennokane?"), ask)
    assert worked.result == "7 Torlysite" and worked.attempts == 2 and "3 Rennokane has to come back" in asked[1]
    programs = [OFF_BY_ONE] * 3                                             # it never gets it right: no program, no false result
    assert work_out("And what date is 146 days after 3 Rennokane?", "dates", _said(CALENDAR, "And what date is 146 days after 3 Rennokane?"), ask) is None


@pytest.mark.parametrize(("reply", "wrong"), [
    ("Result: 13 Dranokium of the following year.", True), ("Ordinal 38 lands on Dranokium (month index 1), day 13.\n\nSo it is 13 Dranokium.", True),
    ("It falls on 13 Cornokane of the next year.", False), ("The 13th of Cornokane.", False), ("Cornokane, day 13.", False), ("Day 39 falls in Cornokane: 39 - 26 = 13. So 13 Cornokane, before Dranokium.", False),
    ("Cornokane is month 2, so it would seem right, but it is 13 Dranokium.", True), ("It is the 13th day of the second month.", False),
])
def test_another_name_from_the_same_list_is_another_result(reply, wrong):
    """The reply said "13 Dranokium" where the program had printed 13 Cornokane, and both held 13."""
    program = 'months = ["Grirenen", "Cornokane", "Mirlysium", "Dranokium", "Dalfalix"]\nprint("RESULT:", 13, months[1])'
    assert disagrees(Worked("dates", program, "RESULT: 13 Cornokane", "13 Cornokane"), reply) is wrong


def test_two_programs_agree_only_on_the_same_name():
    program = 'months = "Grirenen Cornokane Mirlysium".split()\nlengths = {"Grirenen": 26, "Cornokane": 26}\nprint(1)'
    names = names_of(program)
    assert names == [("Grirenen", "Cornokane", "Mirlysium"), ("Grirenen", "Cornokane")] or set(names) == {("Grirenen", "Cornokane", "Mirlysium"), ("Grirenen", "Cornokane")}
    assert same_result("13 Cornokane", "Cornokane 13", names) and not same_result("13 Cornokane", "13 Mirlysium", names)
    assert same_result("187 days", "187", names) and names_of("x = [1, 2]") == [] and names_of("not python (") == []
    assert names_of('stops = [("Elm Street", 3), ("Oak Road", 5)]') == [("Elm Street", "Oak Road")]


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
    assert "(-3, -4) west" in brain.calls[3][-1].content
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


FARES = ("Transit fares: every trip costs 8 credits plus 4 credits for each zone boundary crossed. A day pass costs 33 credits "
         "and covers every trip that day.\n\nToday I'm taking these trips: zone 3 to zone 4 at 08:00; zone 6 to zone 2 at 14:15. "
         "What do they cost on single fares?")


def test_the_next_program_starts_from_the_one_that_settled_the_last_question(tmp_path):
    """Field exam, 2026-12-21: written afresh, the program for "would the day pass be cheaper?" lost the boundary rule."""
    first = "fares = [8 + 4 * abs(a - b) for a, b in [(3, 4), (6, 2)]]\nprint('RESULT:', sum(fares))"
    brain = Brain([block(first), block("print('RESULT:', 'yes, 3 credits less')")], "The two trips cost 36 credits on single fares.",
                  "Yes: the day pass is 33 credits, 3 credits less than 36.", "Which one do you mean?")
    service, _ = conversation(tmp_path, brain)
    assert "36" in service.reply(FARES)
    assert "3 credits less" in service.reply("Would the day pass be cheaper? By how many credits?")
    asked = next(call for call in brain.calls[1:] if call[-1].content == WRITE_PROGRAM)
    handed = asked[-2].content
    assert handed.startswith("The user's last question was settled by this program") and first in handed and "RESULT: 36" in handed
    assert not any("The user's last question was settled" in str(getattr(m, "content", "")) for m in brain.calls[0])


WALK = ("A walker starts at the point (0, 0) and must reach (5, 7). Each step adds 1 to either the x or the y coordinate. "
        "The walker may never stand on these points: (1, 5), (4, 2), (4, 6). How many different paths are there?")


def test_a_second_program_decides_when_the_writer_insists(tmp_path):
    """The program said 270 and the reply 240, twice (championship, live on 2026-12-09)."""
    insists = "By inclusion and exclusion there are 240 paths."
    agrees = Brain([block("print('RESULT: 270')"), block("print('RESULT:', 27 * 10)")], insists, insists)
    service, memory = conversation(tmp_path, agrees)
    reply = service.reply(WALK)
    assert reply.startswith("270") and "a second one, written separately, gives the same" in reply and "240" not in reply
    assert "RESULT: 270" not in " ".join(str(getattr(m, "content", "")) for m in agrees.calls[2]), "written without the first"
    assert "270" in agrees.calls[3][-1].content and len(agrees.calls) == 4, "only a confirmed result is put to the writer again"
    assert "'second_program': 'agrees'" in str(memory.conversation_history("exact", 1)[-1].get("metadata")).replace('"', "'")

    (tmp_path / "other").mkdir()
    writer_was_right = Brain([block("print('RESULT: 270')"), block("print('RESULT: 240')")], insists, insists)
    service, _ = conversation(tmp_path / "other", writer_was_right)
    assert service.reply(WALK) == insists and len(writer_was_right.calls) == 3, "a reply that is right is not written again"

    (tmp_path / "third").mkdir()
    first_was_odd = Brain([block("print('RESULT: 270')"), block("print('RESULT: 252')"), block("print('RESULT:', 250 + 2)")], insists,
                          "There are 252 paths.")
    service, _ = conversation(tmp_path / "third", first_was_odd)
    assert service.reply(WALK) == "There are 252 paths."
    handed = " ".join(str(getattr(m, "content", "")) for m in first_was_odd.calls[-1])
    assert "252" in handed and "RESULT: 270" not in handed, "the odd program's figures are not left before the writer"

    (tmp_path / "none").mkdir()
    nobody_agrees = Brain([block(f"print('RESULT: {n}')") for n in (270, 252, 260, 244)], insists)
    service, _ = conversation(tmp_path / "none", nobody_agrees)
    assert "240" in service.reply(WALK) and len(nobody_agrees.calls) == 5, "three more programs at most, and no rewriting"


HAND = ("In the card game Corvoror, each card has a colour (red, blue or green) and a value from 1 to 9. A hand scores the sum of "
        "its values, but red cards count double. Every three cards of the same colour add a bonus of 9 (six of one colour add it "
        "twice). A hand that holds both a 9 and a 1 loses 5 points.\n\nUsing those rules: what does this hand score? green 8, "
        "green 1, green 4, green 1")


def test_of_two_programs_that_agree_the_one_with_every_rule_is_carried_on():
    """Field exam, 2026-12-22: the hand had no red card, and the program that left the red rule out was the one kept."""
    without = "print('RESULT:', sum([8, 1, 4, 1]) + 9, 'points')"
    whole = "hand = [('green', 8), ('green', 1), ('green', 4), ('green', 1)]\nred = {'red': 2}\n" \
            "print('RESULT:', sum(v * red.get(c, 1) for c, v in hand) + 9 * (4 // 3), 'points')"
    for order in ((without, whole), (whole, without)):
        programs = iter(order)
        worked = work_out(HAND, "steps", [], lambda *_: block(next(programs)), twice=True)
        assert worked.agreed and worked.result == "23 points" and "red" in worked.program
    assert "may be missing from it" in worked.carried()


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


# ----------------------------------------------------------------------------------------- a round walked along, not counted

YEAR = ('year = Round([("Hemsarane", 34), ("Pelthior", 34), ("Torlysite", 34), ("Drakelen", 34), ("Rennokane", 34), ("Zantesex", 34), '
        '("festival", 6)])\n')


def test_a_round_is_walked_along_and_tells_the_way():
    """The field exam's calendar, which the brain's own programs got wrong in every third try (2026-12-23)."""
    said = run_program(YEAR + 'name, day = year.move(("Rennokane", 3), 146)\nprint("RESULT:", day, name)')
    assert result_of(said) == "7 Torlysite"
    assert "Rennokane 4-34 (31), Zantesex 1-34 (34), festival 1-6 (6), Hemsarane 1-34 (34), Pelthior 1-34 (34), Torlysite 1-7 (7)" in said
    said = run_program(YEAR + 'print("RESULT:", year.steps(("Hemsarane", 17), ("Zantesex", 34)), "days")')
    assert result_of(said) == "187 days"
    assert result_of(run_program(YEAR + 'print("RESULT:", *year.move((3, "Hemsarane"), -10))')) == "Zantesex 33"
    assert result_of(run_program(YEAR + 'print("RESULT:", *year.move(("Drakelen", 5), 2 * len(year) + 1))')) == "Drakelen 6"


def test_a_round_of_plain_names():
    week = 'week = Round(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])\n'
    assert result_of(run_program(week + 'print("RESULT:", week.move("Wed", 45), week.steps("Fri", "Tue"))')) == "Sat 4"


def test_a_plain_name_can_be_taken_apart_like_a_place():
    rota = 'rota = Round(["Emre", "Ana", "Cem", "Farah", "Dilek"])\n'
    assert result_of(run_program(rota + 'name, number = rota.move("Cem", 171)\nprint("RESULT:", name)')) == "Farah"
    assert result_of(run_program(rota + 'print("RESULT:", rota.move("Cem", 171)[0], rota.move(rota.move("Cem", 1), 1))')) == "Farah Dilek"
    assert result_of(run_program(rota + 'who = rota.move("Cem", 171)\nassert who == "Farah" and who in ["Farah"]\nprint(f"RESULT: {who}")')) == "Farah"


def test_a_name_that_comes_again_in_the_round_keeps_its_place():
    shifts = 'shifts = Round(["off", "night", "early", "night", "early", "late", "late", "off"])\n'
    said = run_program(shifts + 'print(shifts.move("night", 1), shifts.move(("night", 2), 1), shifts.move(shifts.move(("night", 2), 1), 1))\nprint("RESULT:", shifts.steps(("late", 2), "off"))')
    assert "early early late" in said and result_of(said) == "2"
    assert "('early', 3) is no place" in run_program(shifts + 'shifts.move(("early", 3), 1)')


@pytest.mark.parametrize(("question", "kind"), [
    ("Our cleaning rota goes round day by day: Emre, Ana, Cem, Farah, Dilek, then Emre again. Cem cleans today. Whose turn is it 171 days from now?", "dates"),
    ("My shifts repeat like this, one per day: early, late, night, off. Today is early. Which shift do I have in 45 days?", "dates"),
    ("Ana, Ben, Cem and Dora take turns to cook, Ana today. Who cooks in 40 days?", "dates"),
    ("Who starts again in 3 days, after the break?", ""), ("What will the weather be in 5 days?", ""),
    ("Which films come out in 3 weeks? I liked the first, the second, and the third, again and again.", ""),
])
def test_a_turn_in_a_rota_is_an_exact_question(question, kind):
    assert kind_of(question) == kind


def test_a_place_the_round_has_not_got_is_said_with_the_line():
    said = run_program(YEAR + 'print(1)\nyear.move(("Pelthior", 35), 4)')
    assert "('Pelthior', 35) is no place of this round: its parts are" in said and said.rstrip().endswith("(line 3)")


def test_a_failing_check_tells_what_it_compared():
    code = 'def back(n):\n    return ["May", "June"][n // 30], n % 30 + 1\nassert back(31)[0] == "May" and back(31)[1] == 2\nprint("RESULT:", 1)'
    assert run_program(code).strip() == "AssertionError: back(31)[0] is 'June'; back(31)[1] is 2 (line 3)"
    # Names of a comprehension mean nothing outside it, and a message of its own stays.
    assert "AssertionError:  (line 1)" in run_program("assert all(one > 3 for one in (1, 2))")
    assert "AssertionError: too small (line 2)" in run_program("n = 2\nassert n > 3, 'too small'")
    assert "x[3] fails with IndexError" in run_program("x = [1]\nassert len(x) > 3 and x[3] == 4")


@pytest.mark.parametrize("before", [
    "from hayat import Round\n", "import Round\n",
    "class Round:\n    def __init__(self, parts):\n        self.parts = parts\n    def move(self, a, n):\n        return 0\n    def steps(self, a, b):\n        return 0\n"])
def test_the_ready_class_need_not_be_written_or_imported(before):
    said = run_program(before + YEAR + 'print("RESULT:", *year.move(("Rennokane", 3), 146))\nassert len(year) == 211')
    assert "RESULT: Torlysite 7" in said and said.rstrip().endswith(f"(line {before.count(chr(10)) + 3})")


def test_its_own_round_does_not_take_the_place_of_the_ready_one():
    program = (
        "from datetime import date, timedelta\n\nclass Round:\n    def __init__(self, parts): self.p = list(parts)\n    def move(self, pos, n):\n"
        "        i = next(i for i,(nm,c) in enumerate(self.p) if nm==pos[0] and c==pos[1])\n        j = (i+n) % len(self.p); return self.p[j][0], self.p[j][1]\n\n"
        'shifts = Round([("late",1),("early",2),("late",1),("night",1),("off",2),("night",1)])\nname, count = shifts.move(("late",1), 77)\nprint("RESULT:", name)')
    assert result_of(run_program(program)) == "off"                                       # 77 days on from the first of eight is the sixth


def test_outside_a_worked_question_there_is_no_ready_class():
    assert "NameError" in run_snippet("print(Round)")


def _writer(*programs):
    """A brain that writes these programs one after the other, and what it was shown for each."""
    seen, left = [], list(programs)

    def ask(messages, temperature):
        seen.append("\n".join(message.content for message in messages))
        return f"```python\n{left.pop(0)}\n```"
    return ask, seen


def test_the_same_failing_program_is_not_asked_for_again():
    failing, right = MONTHS + 'assert months[2] == "Pelthior"\nprint("RESULT:", months[2])', MONTHS + 'print("RESULT:", months[2])'
    ask, seen = _writer(failing, failing, right)
    worked = work_out(CALENDAR, "dates", [Message("user", CALENDAR)], ask)
    assert worked.result == "Torlysite"
    assert "months[2] is 'Torlysite'" in seen[1] and 'assert months[2]' in seen[1]
    assert "months[2] is 'Torlysite'" in seen[2] and 'assert months[2]' not in seen[2] and "another way" in seen[2]


def test_a_figure_from_the_head_does_not_overrule_the_program():
    """"assert steps == 44" stood in a program that rightly gave 42, and threw it away (made-up calendars, 2026-12-23)."""
    question = "Crates hold 6 rows of 7 jars. How many jars are there in one crate?"
    guess = 'rows, jars = 6, 7\nsteps = rows * jars\nassert steps == 44\nassert rows == 6\nprint("RESULT:", steps, "jars")'
    ask, seen = _writer(guess, 'print("RESULT:", sum(7 for _ in range(6)), "jars")')
    worked = work_out(question, "count", [Message("user", question)], ask)
    assert (worked.result, worked.agreed, len(seen)) == ("42 jars", True, 2)                  # a second program decides, not the guess
    assert "assert steps" not in worked.program and "assert steps" not in seen[1]


def test_a_check_against_what_the_question_states_still_counts():
    question = "Crates hold 6 rows of 7 jars. How many jars are there in one crate?"
    ask, seen = _writer('rows, jars = 7, 7\nassert rows == 6\nprint("RESULT:", rows * jars, "jars")', 'print("RESULT:", 6 * 7, "jars")')
    worked = work_out(question, "count", [Message("user", question)], ask)
    assert (worked.result, worked.doubted) == ("42 jars", False) and "rows is 7" in seen[1]


OTHER_CALENDAR = ("The Lindraium calendar has 5 months of 26 days each, in this order: Grirenen, Cornokane, Mirlysium, Dranokium, "
                  "Dalfalix. After the last month come 5 festival days. How many days are there from 19 Cornokane to 22 Dalfalix?")
FIRST_CALENDAR = ("The Brarenite calendar has 6 months of 34 days each, in this order: Hemsarane, Pelthior, Torlysite, Drakelen, "
                  "Rennokane, Zantesex. After the last month come 6 festival days. How long is a year?")


def test_a_program_with_the_names_of_another_question_is_sent_back():
    """Two calendars in one conversation: "20 Mirlysium" was worked out with the months of the other one (field exam, 2026-12-23)."""
    question = "And what date is 102 days after 20 Mirlysium?"
    messages = [Message("user", FIRST_CALENDAR), Message("assistant", "210 days."), Message("user", OTHER_CALENDAR), Message("assistant", "81 days."),
                Message("user", question)]
    ours = ('year = Round([("Grirenen", 26), ("Cornokane", 26), ("Mirlysium", 26), ("Dranokium", 26), ("Dalfalix", 26), ("festival", 5)])\n'
            'name, day = year.move(("Mirlysium", 20), 102)\nprint("RESULT:", day, name)')
    ask, seen = _writer(MONTHS + 'print("RESULT:", 20, months[4])', ours)
    worked = work_out(question, "dates", messages, ask)
    assert worked.result == "13 Cornokane"
    assert "The question is about Mirlysium" in seen[1] and seen[1].count("The Lindraium calendar has 5 months") == 2
    assert fault_in(ours, messages, run_program) == ""


BY_THE_CLOCK = "from datetime import date, timedelta\nprint('RESULT:', f'{date.today() + timedelta(382):%A}')\n"


@pytest.mark.parametrize(("question", "own"), [
    ("Today is a Friday. What day of the week is it 382 days from now?", True), ("If today is 3 March 2031, what date is 90 days later?", True),
    ("Suppose today's date is 1 May 2030. How many days are left until 9 June 2030?", True), ("What day of the week is it 382 days from now?", False),
    ("How many days from today is 3 March 2031?", False), ("Which weekday is 40 days after today?", False),
])
def test_the_today_of_the_question_counts_and_not_the_computers(question, own):
    """Friday plus 382 days was told from the real Wednesday (2026-12-23)."""
    fault = fault_in(BY_THE_CLOCK, [Message("user", question)], run_program)
    assert ("says what day today is" in fault) is own
    week = 'week = Round(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"])\nprint("RESULT:", week.move("Friday", 382))'
    assert fault_in(week, [Message("user", question)], run_program) == ""


SHIFTS = ("My shifts go round like this, one per day: night, off, late, night, early, early, late, off, and then from the start again. "
          "Today is the first night of the round. Which shift do I have in 41 days?")


def test_a_number_worked_out_in_the_head_is_sent_back():
    """40 steps for "in 41 days": today had been taken for the first of them (2026-12-23)."""
    program = 'shifts = Round(["night", "off", "late", "night", "early", "early", "late", "off"])\nname, number = shifts.move(("night", 1), {})\nprint("RESULT:", name)'
    fault = fault_in(program.format(40), [Message("user", SHIFTS)], run_program)
    assert fault.startswith("The question says 41 days, and this program moves 40.") and "41 steps from today's place" in fault
    ask, seen = _writer(program.format(40), program.format(41))
    assert work_out(SHIFTS, "dates", [Message("user", SHIFTS)], ask).result == "off" and "41 itself belongs in" in seen[1]
    # The stated number is there, in whatever way it is used; weeks may be counted in days; a neighbour may be stated too.
    for right, question in ((program.format("41 - 1"), SHIFTS), (program.format(14), "Which shift do I have in 2 weeks?"), (program.format(40), SHIFTS.replace("My shifts", "I am 40. My shifts")),
                            ("from datetime import date, timedelta\nprint('RESULT:', date(2026, 5, 7) + timedelta(days=6))", "What date is 6 days after 7 May 2026?")):
        assert "belongs in" not in fault_in(right, [Message("user", question)], run_program), question


def test_a_walk_that_can_stop_early_needs_a_second_program():
    """It stopped at the first "night" and never took the 41 steps (2026-12-23)."""
    early = ('shifts = ["night", "off", "late", "night", "early", "early", "late", "off"]\nday = 0\nwhile day < 41:\n    day += 1\n'
             '    if shifts[day % 8] == "night":\n        break\nprint("RESULT:", shifts[day % 8])')
    whole = 'shifts = ["night", "off", "late", "night", "early", "early", "late", "off"]\nprint("RESULT:", shifts[41 % 8])'
    ask, seen = _writer(early, whole, whole)
    worked = work_out(SHIFTS, "dates", [Message("user", SHIFTS)], ask)
    assert (worked.result, worked.agreed) == ("off", True) and len(seen) == 3
    ask, seen = _writer(whole)
    assert work_out(SHIFTS, "dates", [Message("user", SHIFTS)], ask).result == "off" and len(seen) == 1


def test_a_name_that_is_no_part_of_any_list_is_no_fault():
    messages = [Message("user", "I live in Leeds and work in York."), Message("user", "How many days until the next Friday in Leeds?")]
    assert fault_in('week = ["Mon", "Tue", "Wed"]\nprint("RESULT:", 2)', messages, run_program) == ""


def test_a_question_about_the_last_programs_names_starts_from_that_program():
    worked = Worked("dates", MONTHS, "", "7 Torlysite")
    assert names_its_parts(worked, "what date is 40 days after 9 Pelthior?")
    assert not names_its_parts(worked, "what date is 40 days after 9 March?")
