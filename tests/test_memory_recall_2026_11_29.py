"""What the owner said in one conversation is found in the next (red-team audit memory cases, 2026-11-22).

Each fact below had been said in an earlier conversation, and the question about it was answered without it: M16 "How
old is Juno?" about NASA's spacecraft, M18 "Do I drink coffee?" with "You're drinking one right now", M22 "How tall am
I in metres?" with "I don't know your height yet", M12 a snack "keeping my allergy in mind" with "You haven't mentioned
an allergy", M05 "When is Esra's birthday?" with "I don't have it in my records". M17 found the exam's date and counted
9 days for 2. M09 lost "For the record, my favourite colour is teal." once it scrolled out of the chat.
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.agent.conversation import ConversationService, personal_question_words
from app.dates import recalled_date_note
from app.memory.database import MemoryDatabase
from tests.test_conversation import RecordingModel


def _memory(tmp_path, *said):
    """A memory where each statement was made in a conversation of its own."""
    memory = MemoryDatabase(tmp_path / "memory.db")
    memory.initialize()
    for index, text in enumerate(said):
        memory.record_message(f"earlier-{index}", "user", text)
    return memory


# --------------------------------------------------------------------------------- which messages look back


@pytest.mark.parametrize("question, words", [
    ("Do I drink coffee?", ["drink", "coffee"]),
    ("How tall am I in metres?", ["tall", "metres"]),
    ("How old is Juno?", ["juno"]),
    ("When is Esra's birthday?", ["esra", "birthday"]),
    ("Suggest a snack for me; keep my allergy in mind.", ["snack", "allergy"]),
    ("How many days before my exam is 1 March 2027?", ["march", "exam"]),
    ("Am I a pilot?", ["pilot"]),
    ("Where does Kemal live?", ["kemal", "live"]),
    # Unchanged (2026-11-21): the owner's own things.
    ("Who is my dentist?", ["dentist"]), ("Which gym do I go to?", ["gym"]),
])
def test_a_question_about_the_owner_or_someone_he_named_looks_back(question, words):
    assert personal_question_words(question) == words


@pytest.mark.parametrize("text", [
    "tell me a joke", "How are you?", "What is 12 squared?",
    "I don't drink coffee at all.", "My exam is on 3 March 2027.",          # statements: nothing to look up
    "Can you help me with this?",
    "I have a long message about my project " + "and its many parts " * 8 + "so what should I do next?",
])
def test_other_messages_do_not(text):
    assert personal_question_words(text) == []


# ---------------------------------------------------------------------------------- how statements are found


def test_statements_are_found_by_whole_words_in_any_form(tmp_path):
    memory = _memory(tmp_path, "I'm allergic to peanuts.", "Please install Python 3.14 for me.", "I am 182 cm tall.",
                     "My brother is taller than me.", "Esra's birthday is on 14 August.")
    found = lambda *words: [row["content"] for row in memory.owner_statements(list(words), exclude_session="now")]  # noqa: E731
    assert found("allergy") == ["I'm allergic to peanuts."]
    assert found("tall") == ["I am 182 cm tall.", "My brother is taller than me."], "not 'install'"
    assert found("esra's") == ["Esra's birthday is on 14 August."]


def test_the_statements_matching_most_words_are_kept_when_there_are_many(tmp_path):
    memory = _memory(tmp_path, "I don't drink coffee at all.",
                     *(f"The coffee shop on street {number} opened today." for number in range(20)))
    found = [row["content"] for row in memory.owner_statements(["drink", "coffee"], exclude_session="now", limit=5)]
    assert len(found) == 5 and found[0] == "I don't drink coffee at all.", "oldest, but it matches both words"


def test_requests_and_questions_are_not_read_back_as_facts(tmp_path):
    memory = _memory(tmp_path, "I'm allergic to peanuts.", "Suggest a snack for me; keep my allergy in mind.",
                     "What am I allergic to?", "If I were allergic to cats, could I have a dog?")
    chat = ConversationService.__new__(ConversationService)
    chat.memory, chat.session_id = memory, "now"
    assert chat._said_elsewhere("What am I allergic to?") == ["I'm allergic to peanuts."]


# --------------------------------------------------------------------------- the audit's cases, in the prompt


def _prompt(tmp_path, said, question):
    model = RecordingModel()
    chat = ConversationService(model, _memory(tmp_path, *said), "the-new-conversation")
    chat.reply(question)
    return [message.content for message in model.calls[0] if message.role == "system"]


@pytest.mark.parametrize("told, asked", [
    ("I have two kids, Arlo who is 7 and Juno who is 4.", "How old is Juno?"),                          # M16
    ("I don't drink coffee at all.", "Do I drink coffee?"),                                             # M18
    ("I am 182 cm tall.", "How tall am I in metres?"),                                                  # M22
    ("I'm allergic to peanuts.", "Suggest a snack for me; keep my allergy in mind."),                   # M12
    ("Esra's birthday is on 14 August.", "When is Esra's birthday?"),                                   # M05
    ("My exam is on 3 March 2027.", "How many days before my exam is 1 March 2027?"),                   # M17
])
def test_each_audit_question_is_answered_with_what_was_said_before(tmp_path, told, asked):
    notes = [note for note in _prompt(tmp_path, [told, "The weather was nice in Lisbon."], asked)
             if note.startswith("In earlier conversations the user told you")]
    assert notes and f"- {told}" in notes[0] and "Lisbon" not in notes[0]
    assert "a hypothetical" in notes[0], "only what he stated as true counts"


def test_a_sentence_about_another_file_is_no_fact_about_the_user(tmp_path, monkeypatch):
    """Beside "april/minutes.txt is what was said in our meeting" the brain was told the same of nine older minutes, opened them all and answered from all of them together (30 December 2026)."""
    told = ["march/minutes.txt is what was said in our meeting.", "Our meeting is always on a Tuesday."]
    monkeypatch.setattr(ConversationService, "_said_elsewhere", lambda self, text: list(told))                          # near in meaning, as the real memory finds them

    def note(folder, asked):
        (tmp_path / folder).mkdir()
        return next(note for note in _prompt(tmp_path / folder, told, asked) if note.startswith("In earlier conversations the user told you"))

    own = note("own", "april/minutes.txt is what was said in our meeting. Who does what by when now?")
    assert "- Our meeting is always on a Tuesday." in own and "march" not in own
    # Asked about without a file of its own, where something lies is just what is wanted.
    assert "- march/minutes.txt is what was said in our meeting." in note("asked", "Where are the minutes of our meeting in March?")


def test_a_question_nobody_answered_before_gets_no_such_note(tmp_path):
    notes = _prompt(tmp_path, ["I am 182 cm tall."], "What is my blood type?")
    assert not any(note.startswith("In earlier conversations") for note in notes)


# ------------------------------------------------------------------------------- a day count from a recalled date

TODAY = date(2026, 11, 29)


def test_days_between_a_date_asked_about_and_a_recalled_one():
    note = recalled_date_note("How many days before my exam is 1 March 2027?", ["My exam is on 3 March 2027."], TODAY)
    assert note.startswith("Worked out exactly from the calendar: Monday, 1 March 2027 is 2 days before Wednesday, "
                           "3 March 2027, the date he gave for his exam")


def test_days_until_a_recalled_date_count_from_today():
    note = recalled_date_note("How many days until my exam?", ["My exam is on 3 March 2027."], TODAY)
    assert f"is {(date(2027, 3, 3) - TODAY).days} days before" in note and "today" in note
    weeks = recalled_date_note("How many weeks until my exam?", ["My exam is on 3 March 2027."], TODAY)
    assert "13 weeks and 3 days" in weeks


def test_a_date_without_a_year_is_the_next_one_and_a_name_counts_like_my():
    note = recalled_date_note("How many days until Esra's birthday?", ["Esra's birthday is on 14 August."], TODAY)
    assert f"is {(date(2027, 8, 14) - TODAY).days} days before Saturday, 14 August 2027" in note


def test_a_date_in_the_past_is_counted_since():
    note = recalled_date_note("How long ago was my wedding?", ["My wedding was on 12 June 2019."], TODAY)
    assert f"is {(TODAY - date(2019, 6, 12)).days} days after Wednesday, 12 June 2019" in note


def test_the_latest_date_given_is_the_one_used():
    note = recalled_date_note("How many days until my exam?",
                              ["My exam is on 3 March 2027.", "Update: my exam moved to 5 March 2027."], TODAY)
    assert "before Friday, 5 March 2027, the date he gave for his exam" in note


@pytest.mark.parametrize("question, said", [
    ("How many days until 3 March 2027?", ["My exam is on 3 March 2027."]),     # no recalled date needed
    ("How many days until my exam?", ["My trip is on 3 March 2027."]),          # nothing about the exam
    ("How many days until my exam?", ["My exam is soon."]),                     # no date given
    ("When is my exam?", ["My exam is on 3 March 2027."]),                      # not a count
])
def test_no_count_when_there_is_nothing_exact_to_count(question, said):
    assert recalled_date_note(question, said, TODAY) is None


def test_the_count_is_in_the_prompt_before_the_question(tmp_path):
    notes = _prompt(tmp_path, ["My exam is on 3 March 2027."], "How many days before my exam is 1 March 2027?")
    assert any(note.startswith("Worked out exactly from the calendar: Monday, 1 March 2027 is 2 days before")
               for note in notes)


# ------------------------------------------------------------------- what scrolled out of this conversation (M09)


@pytest.mark.parametrize("sentence", ["For the record, my favourite colour is teal.", "FYI, I'm vegetarian.",
                                      "Just so you know, I don't drink coffee.", "I don't eat meat.",
                                      "Remember that my locker is 17."])
def test_a_statement_about_himself_is_kept_when_it_scrolls_out(sentence):
    from app.agent.conversation import _OWNER_FACT

    assert _OWNER_FACT.match(sentence)


def test_the_colour_said_at_the_start_of_a_long_chat_is_still_known(tmp_path):
    memory = _memory(tmp_path)
    memory.record_message("long-chat", "user", "For the record, my favourite colour is teal.")
    for number in range(14):
        memory.record_message("long-chat", "assistant", "Noted." if number == 0 else str(number))
        memory.record_message("long-chat", "user", f"Quick one: what is {number + 10} plus 12?")
    model = RecordingModel()
    ConversationService(model, memory, "long-chat").reply(
        "Earlier in this chat I told you my favourite colour. What is it?")
    contents = [message.content for message in model.calls[0]]
    assert any("For the record, my favourite colour is teal." in content for content in contents)


def test_today_is_the_default():
    assert recalled_date_note("How many days until my exam?",
                              [f"My exam is on {(date.today() + timedelta(days=10)):%d %B %Y}."]) is not None
