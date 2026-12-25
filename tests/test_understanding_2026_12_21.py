"""What the field exam of 2026-12-21 got wrong: who "her" is, a false claim that was found and then used, a calendar
that did not go round."""

from __future__ import annotations

import pytest

from app.people_meant import Person, people_named, who_note
from app.premises import as_asked_when_false, false_premises, premise_note

BOTH = "Oskar, my landlord, and Imani, the mechanic, both said they could come round on Thursday."


# --------------------------------------------------------------------------------------------- who "her" is
def test_the_people_he_named_are_listed_with_what_he_said_of_them():
    assert people_named([BOTH]) == [Person("Oskar", "landlord"), Person("Imani", "mechanic")]
    assert people_named(["Imani, the mechanic, said she could come round on Friday, and Oskar, my landlord, said the same."]) == [
        Person("Imani", "mechanic"), Person("Oskar", "landlord")]
    assert people_named(["My sister Priya is ill", "Tom said he'd drive", "Priya (my younger sister) wants soup"]) == [
        Person("Priya", "sister"), Person("Tom")]
    assert people_named(["On Monday I saw The Matrix", "Can you say that again?", "What is Python?"]) == []


def test_two_people_and_a_pronoun_are_settled_before_writing():
    note = who_note("Can you write a short text to her confirming Thursday at 8:15 am?", [BOTH])
    assert 'says "her"' in note and "Oskar (landlord) and Imani (mechanic)" in note and "a woman" in note
    assert "a man" in who_note("tell him it's fine", [BOTH])


def test_where_his_own_words_settle_it_the_person_is_named():
    said = ["My sister Priya and my brother Arjun are both coming.", "ok"]
    assert who_note("what should I cook for her?", said) == "\"her\" in this message is Priya (the user's words: sister), not Arjun."
    assert who_note("what should I cook for him?", said) == "\"him\" in this message is Arjun (the user's words: brother), not Priya."


def test_names_alone_are_asked_about_one_by_one_and_worked_out_here():
    asked = []

    def brain(kinds):
        def ask(names):
            asked.append(names)
            return {name: kinds[name] for name in names if name in kinds}
        return ask

    write = "Can you write a short text to her confirming Thursday at 8:15 am?"
    note = who_note(write, [BOTH], brain({"Oskar": "man", "Imani": "woman"}))
    assert note.startswith('"her" in this message is Imani (mechanic), going by the names, not Oskar.') and asked == [["Oskar", "Imani"]]
    # "either" is settled by the other name; two that both fit stay open, and so does a brain that did not answer.
    assert "is Imani" in who_note(write, [BOTH], brain({"Oskar": "man", "Imani": "either"}))
    assert "is Oskar" in who_note("tell him it's fine", [BOTH], brain({"Oskar": "either", "Imani": "woman"}))
    assert "settle which one" in who_note(write, [BOTH], brain({"Oskar": "either", "Imani": "either"}))
    assert "settle which one" in who_note(write, [BOTH], brain({}))
    # What the words say needs no asking.
    asked.clear()
    assert "is Priya" in who_note("what should I cook for her?", ["My sister Priya and my brother Arjun are coming."], brain({}))
    assert asked == []


def test_the_brain_is_asked_about_names_on_the_side_and_once(tmp_path):
    import json

    from app.agent.conversation import ConversationService
    from app.memory.database import MemoryDatabase
    from tests.test_executive_invention import ScriptedModel

    model = ScriptedModel("Sure, both on Thursday.", json.dumps({"Oskar": "man", "Imani": "woman"}), "Hi Imani, Thursday at 8:15 am works. See you then!",
                          "Hi Imani, make it 9 instead?")
    memory = MemoryDatabase(tmp_path / "c.db")
    memory.initialize()
    chat = ConversationService(model, memory, "names")
    chat.reply(BOTH)
    assert "Hi Imani" in chat.reply("Can you write a short text to her confirming Thursday at 8:15 am?")
    assert model.options[1]["response_schema"]["required"] == ["Oskar", "Imani"]
    assert any('"her" in this message is Imani' in item.content for item in model.calls[2])
    chat.reply("And write one to her asking for 9 instead")
    assert len(model.calls) == 4                                   # what the names are is remembered


@pytest.mark.parametrize("message, earlier", [
    ("Can you write a short text to her?", ["Imani, the mechanic, said she could come round on Friday."]),     # only one person
    ("My sister Priya is ill, what can I bring her?", [BOTH]),                                                # said whom
    ("what's the weather like?", [BOTH]), ("write to them both", [BOTH]), ("text her", []),
])
def test_nothing_is_said_where_nothing_is_open(message, earlier):
    assert who_note(message, earlier) == ""


# --------------------------------------------------------------------------------- claims a question rests on
def test_a_wrong_weekday_is_put_right():
    assert false_premises("Since 19 September 2026 was a Tuesday, which day of the week was 59 days later?") == [
        "19 September 2026 was a Saturday, not a Tuesday."]
    assert false_premises("given that March 3rd, 2027 is a Wednesday, what day is the 5th?") == []           # true
    assert false_premises("if 2026-12-25 falls on a Thursday, when is the 27th?") == ["25 December 2026 is a Friday, not a Thursday."]
    assert false_premises("Since 19 September is a Tuesday, is the 20th free?") == []                       # which year?
    assert false_premises("Is 19 September 2026 a Tuesday?") == []                                          # a question about it


ASKED = ("Answer the question below. If the question rests on a claim that is false, answer FALSE PREMISE instead.\n\n"
         "Since 19 September 2026 was a Tuesday, which day of the week was 59 days later?\n\nWhen you are done, end your reply "
         "with exactly these two lines:\nANSWER: <your final answer only>\nCONFIDENCE: <0-100>")


def test_the_answer_he_asked_for_in_that_case_is_given():
    reply = ("The premise that 19 September 2026 was a Tuesday is false — it was actually a Saturday.\n\n59 days later was "
             "17 November 2026, a Tuesday.\n\nANSWER: Tuesday\nCONFIDENCE: 98")
    assert as_asked_when_false(ASKED, reply).endswith("ANSWER: FALSE PREMISE\nCONFIDENCE: 98")
    assert as_asked_when_false(ASKED, "It was a Tuesday.\n\n**ANSWER:** Tuesday", ["checked"]).endswith("**ANSWER:** FALSE PREMISE")
    assert "FALSE PREMISE" in premise_note(["x."], ASKED) and "without relying on it" in premise_note(["x."], "why?")


def test_an_answer_that_found_nothing_false_stays_as_it_is():
    reply = "59 days after a Tuesday is a Friday.\n\nANSWER: Friday\nCONFIDENCE: 98"
    assert as_asked_when_false(ASKED, reply) == reply
    assert as_asked_when_false("Which day is it?", "The premise is false.\nANSWER: Friday") == "The premise is false.\nANSWER: Friday"


def test_his_own_word_for_it_is_used():
    asked = 'Which of these is right? If any claim is wrong, just say "nonsense" and nothing else. Whales are fish. How many are there?'
    assert as_asked_when_false(asked, "The claim that whales are fish is wrong: they are mammals.").endswith("\n\nnonsense")


def test_a_program_for_something_that_goes_round_walks_along_it():
    from app.exact_working import WRITE_PROGRAM

    assert "one whole round" in WRITE_PROGRAM and "assert that the result is one the question allows" in WRITE_PROGRAM


# ------------------------------------------------------------------------ one careful answer, or an examination
@pytest.mark.parametrize("asked, one", [
    ("explain in simple words how a heat pump warms a house", True),
    ("how does a fridge keep things cold?", True),
    ("could you explain like I'm five why the moon always shows us the same side when it turns around the earth", True),
    ("Explain why a mutex can still deadlock when every thread locks in the same order.", False),
    ("think harder: how does a fridge keep things cold?", False),
    ("compare electric and petrol cars for a family that drives 8000 km a year", False),
    ("in simple words, prove that there are infinitely many primes", False),
])
def test_a_plain_explanation_is_one_careful_answer(asked, one):
    from app.reply_speed import one_careful_answer

    assert one_careful_answer(asked) is one


# ------------------------------------------------------------- a message that opens with someone or something known
@pytest.mark.parametrize("said", [
    "she doesn't eat fish. where should we eat then?", "does he speak English?", "is it still worth it when it is minus 10 outside?",
    "it broke again after two days, what now?", "they never called back. should I write again?", "and how long does it last in the freezer?",
])
def test_a_pronoun_at_the_start_belongs_to_what_was_just_said(said):
    from app.topics import leans_on_topic, opens_with_someone_known

    assert opens_with_someone_known(said) or leans_on_topic(said)


@pytest.mark.parametrize("said", [
    "it's raining, should I take an umbrella?", "is it safe to eat raw eggs?", "is it true that goldfish forget everything?",
    "is it worth buying a used electric car?", "how much does it cost to fly to Japan?", "how long does it take to boil an egg?",
    "is it normal for a cat to sleep 16 hours?", "why is it that cats purr?", "will it snow in Oslo tomorrow?",
    "is it ok if I take ibuprofen with coffee?", "they say breakfast is the most important meal, is that so?",
    "they're building a new bridge near my house, who pays for that?", "it's my sister's birthday, any gift ideas?",
])
def test_it_that_stands_for_nothing_starts_a_subject_of_its_own(said):
    from app.topics import opens_with_someone_known

    assert opens_with_someone_known(said) == ""


# ----------------------------------------------------------------------------- why a task ended, not what it got over
def _step(number, tool, passed, error="", output=None):
    return {"step": number, "tool": tool, "arguments": {}, "result": {"success": passed, "error": error, "output": output or {}},
            "verification": {"passed": passed, "reason": error}}


def test_a_failure_that_was_got_over_is_no_reason():
    from app.observed_reply import explain_failure

    got_over = [_step(1, "read_file", True), _step(2, "calculate", False, "ValueError: Only numbers can be worked out."),
                _step(2, "calculate", True, output={"message": "3*2359 = 7077"}), _step(3, "calculate", True)]
    assert explain_failure("What does total() return?", got_over) is None
    still_failing = [*got_over, _step(4, "read_file", False, "FileNotFoundError: missing.txt")]
    assert "calculate" not in explain_failure("What does total() return?", still_failing)
    assert explain_failure("What does total() return?", got_over[:2]) is not None


# ------------------------------------------------------------------------------------- a text to write, or to send
@pytest.mark.parametrize("asked, piece", [
    ("Can you write a short text to her confirming Thursday at 8:15 am?", "text"), ("write her a short text", "text"),
    ("write a text to my landlord about the heating", "text"), ("draft a polite reply to my boss", "reply"),
    ("write a text saying I'll be 10 minutes late", "text"),
    ("write some text in notepad", ""), ("write a text file with my shopping list", ""), ("write the text 'hello' into hello.txt", ""),
    ("send a text to Priya saying hi", ""), ("draft a whatsapp to Tom about Friday", ""),
])
def test_a_text_to_write_is_a_piece_of_writing(asked, piece):
    from app.intent.writing import piece_wanted

    assert piece_wanted(asked) == piece


def test_writing_a_text_is_no_question_about_abilities_and_sends_nothing():
    from app.intent.router import IntentRouter

    for asked in ("Can you write a short text to her confirming Thursday at 8:15 am?", "write a text to my landlord about the heating"):
        routed = IntentRouter().route(asked)
        assert routed.classification_source == "creative_writing" and not routed.requires_tools
    assert IntentRouter().route("send a text to Priya saying hi").entities["recipient"] == "Priya"


def test_a_correction_the_answer_already_makes_is_not_said_twice():
    from app.premises import with_corrections

    told = ["19 September 2026 was a Saturday, not a Tuesday."]
    own = "19 September 2026 was actually a Saturday, not a Tuesday, so 59 days later is a Tuesday."
    assert with_corrections(own, told) == own
    assert with_corrections("59 days later was a Friday.", told).startswith(told[0])


# ------------------------------------------------------------------------------------- figures from stated rates
FARES = ("Dalsara Transit fares: every trip costs 4 credits plus 2 credits for each zone boundary crossed. A trip that starts at 22:00 or later costs 25% "
         "more, rounded up to a whole credit. A day pass costs 25 credits and covers every trip that day. Using those rules: today I'm taking these trips: "
         "zone 2 to zone 5 at 06:15; zone 6 to zone 5 at 08:00; zone 5 to zone 2 at 10:45. What do they cost on single fares?")


def test_stated_rates_and_their_follow_ups_are_worked_out_by_a_program():
    from app.exact_working import WRITE_PROGRAM, goes_on_with, kind_of

    assert kind_of(FARES) == "rates"
    assert goes_on_with("Would the day pass be cheaper? By how many credits?", [FARES]) == "rates"
    assert goes_on_with("And this one? red 3, blue 9, green 1", [FARES]) == "rates"
    assert "counted as pairs of neighbours" in WRITE_PROGRAM                      # from zone 2 to zone 5 is three borders
    # Not a figure, not after a question of that kind, or long enough to stand on its own.
    assert goes_on_with("Thanks, that's clear", [FARES]) == "" == goes_on_with("Would the day pass be cheaper?", ["I love trains"])
    assert goes_on_with("how much is it?", ["what does this print?\n```python\nprint(1)\n```"]) == ""


@pytest.mark.parametrize("text", ["I bought 3 shirts at $20 each with 15% off and 8% tax, how much do I pay?", "How much does a Tesla cost in 2026 and is it worth it?",
                                  "What's the price of gold per ounce?", "Is $80 per hour a good rate for a freelancer in 2026?"])
def test_small_sums_and_prices_stay_with_the_brain(text):
    from app.exact_working import kind_of

    assert kind_of(text) == ""
