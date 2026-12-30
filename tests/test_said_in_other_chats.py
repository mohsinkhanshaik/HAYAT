"""What the owner said in earlier conversations is found by what it means (app/memory/statements.py, conversation.py)."""
from __future__ import annotations

import pytest

from app.agent.conversation import ConversationService, replaced_here, said_anew
from app.memory.database import MemoryDatabase
from app.memory.statements import forget_orders, statement_in
from app.topics import goes_on_here
from tests.test_recall_by_meaning import Embedder


@pytest.fixture
def chat(tmp_path):
    memory = MemoryDatabase(tmp_path / "m.db")
    memory.initialize()
    memory.embedding_provider = Embedder()
    service = ConversationService.__new__(ConversationService)
    service.memory, service.session_id = memory, "now"
    return service


def test_what_counts_as_a_statement():
    assert statement_in("I moved to Porto last week. Any gift ideas?") == "I moved to Porto last week."
    for nothing in ("Which gym do I go to?", "Write a poem about my dog.", "Please open my mail.", "Suggest a snack; keep my allergy in mind.",
                    "If you are not sure, say so.", "", None, "x" * 2000):
        assert statement_in(nothing) == ""
    # A long message brings its own material: only what the owner says of themselves in it is theirs.
    puzzle = "4 houses stand in a row, numbered 1 to 4 from left to right. " * 8 + "My sister wrote this one. What is the answer?"
    assert statement_in(puzzle) == "My sister wrote this one."


def test_a_question_finds_what_he_said_in_other_words(chat):
    memory = chat.memory
    memory.record_message("old", "user", "I park the car on level 3 of the Elm Street garage.")
    for index in range(60):
        memory.record_message("tasks", "user", f"The invoice of supplier {index} is late again.")
    assert chat._said_elsewhere("Where did I leave my vehicle?") == ["I park the car on level 3 of the Elm Street garage."]
    # Nothing was ever said about a puppy; and a question about nobody in particular brings up nothing of theirs.
    assert chat._said_elsewhere("What is our puppy called?") == [] == chat._said_elsewhere("What is the capital of France?")
    # What the owner says from now on is read when a question comes; what is said in this chat is in the chat already.
    memory.record_message("later", "user", "We named the puppy Biscuit.")
    memory.record_message("now", "user", "The dog is asleep.")
    assert chat._said_elsewhere("What is our puppy called? ") == ["We named the puppy Biscuit."]


def test_the_nearest_statements_are_kept_not_the_newest(chat):
    memory = chat.memory
    memory.record_message("old", "user", "I park the car on level 3 of the Elm Street garage.")
    for index in range(30):
        memory.record_message("tasks", "user", f"My supplier number {index} left an invoice on the vehicle desk.")
    found = chat._said_elsewhere("Where is my car?")
    assert "I park the car on level 3 of the Elm Street garage." in found and len(found) == 8


def test_without_the_embedding_model_words_still_find_it(chat):
    chat.memory.embedding_provider = None
    chat.memory.record_message("old", "user", "My gym is called FitLab.")
    assert chat._said_elsewhere("Which gym do I go to?") == ["My gym is called FitLab."] and chat._said_elsewhere("Where do I train?") == []


def test_only_an_order_to_forget_forgets(chat):
    memory = chat.memory
    memory.record_message("a", "user", "My car is in the Elm Street garage.")
    # A message that only holds the word took every statement sharing a word with it.
    memory.record_message("b", "user", "I keep forgetting what my car and the garage on Elm Street cost.")
    memory.record_message("b", "user", "Don't forget to delete the old garage report.")
    assert "My car is in the Elm Street garage." in chat._said_elsewhere("Where is my car?")
    memory.record_message("c", "user", "Thanks. Please forget where my car is, the Elm Street garage.")
    assert not any("Elm" in line for line in chat._said_elsewhere("Where is my car? "))
    assert forget_orders("Can you wipe my address from your memory?") and forget_orders("Forget my locker code.")
    assert not forget_orders("Delete the old report.") and not forget_orders("I forget things all the time.")


def test_vectors_are_made_once_and_again_for_another_model(chat):
    memory, embedder = chat.memory, chat.memory.embedding_provider
    for text in ("My car is red.", "What time is it?", "Our dog is old."):
        memory.record_message("a", "user", text)
    memory.record_message("a", "assistant", "Your car is red.")
    assert memory.statements.fill() == 3 and memory.statements.fill() == 0 and embedder.asked == ["Our dog is old.", "My car is red."]
    embedder.identifier = "fake/another"
    assert memory.statements.fill() == 2 and memory.statements.fill() == 0       # what holds no statement is not read again


def test_an_early_statement_of_this_chat_about_the_question_is_kept(chat):
    memory = chat.memory
    memory.record_message("now", "user", "I park the car on level 3 of the Elm Street garage.")
    for index in range(12):
        memory.record_message("now", "user", f"I have an invoice from supplier {index}.")
    kept = chat._earlier_statements(2, shown=[], question="Where did I leave my vehicle?")
    assert kept[0] == "I park the car on level 3 of the Elm Street garage." and len(kept) == 8 and kept[-1].endswith("supplier 11.")
    assert "Elm" not in " ".join(chat._earlier_statements(2, shown=[]))


OLDER = "So my sister's swim meet is on Friday at 7:30 pm, and the art show is Thursday at 4:15 pm."
NEWER = "So my sister's swim meet is on Wednesday at 4:45 pm, and the debate is Friday at 2:15 pm. I'm trying to plan the week around both."


def _notes_for(tmp_path, *said: str) -> list[str]:
    """What the brain is told about other conversations with the last of these messages, one conversation an earlier day."""
    from tests.test_core_brain import _Brain

    memory = MemoryDatabase(tmp_path / "m.db")
    memory.initialize()
    memory.record_message("last week", "user", OLDER)
    memory.record_message("last week", "assistant", "Noted.")
    brain = _Brain(*["Noted."] * len(said))
    service = ConversationService(brain, memory, "today")
    for message in said:
        service.reply(message)
    return [str(content) for role, content in brain.prompts[-1] if role == "system" and "In earlier conversations the user told you" in str(content)]


def test_what_is_said_in_this_conversation_counts_before_an_older_one(tmp_path):
    """The swim meet of last week, Friday at 7:30 pm, was given for the one just told, Wednesday at 4:45 pm (sealed exam, 28 December 2026)."""
    notes = _notes_for(tmp_path / "a", NEWER, "ok back to that: when does the swim meet start?")
    assert not any("7:30 pm" in note for note in notes)
    # What this conversation does not say still comes from the older one, and the brain is told which of them counts.
    notes = _notes_for(tmp_path / "b", NEWER, "and when is my sister's art show?")
    assert len(notes) == 1 and "4:15 pm" in notes[0] and "newer than all of these and counts before them" in notes[0]


def test_only_a_statement_of_the_same_kind_replaces_an_older_one():

    asked = "ok and if Tidal drops to $35.60, what's the difference per GB between them then?"
    last_week = "I'm choosing between two phone plans: Vela is $31 a month for 25 GB, and Tidal is $36 for 5 GB."
    assert replaced_here(last_week, asked, ["I'm choosing between two phone plans: Orbit is $45.50 a month for 50 GB, and Tidal is $48.80 for 20 GB."])
    assert replaced_here("My gym is called FitLab.", "Which gym do I go to?", ["I changed my gym to Iron House."])
    assert not replaced_here("My gym is called FitLab.", "Which gym do I go to?", ["my gym is so crowded lately."])
    assert not replaced_here(OLDER, "when does the art show start?", [NEWER]) and not replaced_here(OLDER, "when does the swim meet start?", [])


def test_what_was_put_right_a_message_later_comes_with_it(chat):
    """"You're flying to Calgary on Saturday with a 2:10 pm flight" was said in another conversation, where the time had been corrected to 4:40 pm at once."""
    memory = chat.memory
    memory.record_message("trip", "user", "I'm flying to Calgary on Saturday. The flight leaves at 2:10 pm.")
    memory.record_message("trip", "assistant", "Have a good flight.")
    memory.record_message("trip", "user", "correction: the flight is at 4:40 pm. I was looking at the return leg.")
    memory.record_message("trip", "user", "What time should I leave home?")
    memory.record_message("work", "user", "My meeting with Bram is on Saturday at 9:15 am.")
    memory.record_message("work", "user", "Can you remind me of it?")
    found = chat._said_elsewhere("What do I have on Saturday?")
    assert any("2:10 pm" in line and "Then they put it right: correction: the flight is at 4:40 pm" in line for line in found)
    assert "My meeting with Bram is on Saturday at 9:15 am." in found


@pytest.mark.parametrize("said, right", [
    ("no wait, 12:10 pm. 11:00 am was the old booking.", True), ("sorry, scratch that: departure is actually 16:05.", True), ("correction: the flight is at 4:40 pm.", True), ("Oops, I meant Thursday.", True),
    ("Actually it's Gate 14 now.", True), ("no, not Ana, it was Bea.", True), ("wait for me at 9", False), ("actually, can you help me?", False), ("Sorry I'm late!", False), ("The flight is at 4:40 pm.", False)])
def test_a_message_that_puts_the_one_before_it_right(said, right):
    from app.memory.statements import puts_right

    assert puts_right(said) is right


@pytest.mark.parametrize("elsewhere, here, anew", [
    ("1712 pounds in total and I already spent 480 on flights and 1040 on the hotel.", "1601 pounds in total and I already spent 620 on flights and 900 on", True),
    ("Kestrel is $97.00 a month for 50 GB, and Brisk is $9.70 for 10 GB.", "Kestrel is $64.50 a month for 50 GB, and Brisk is $24.60 for 10 GB.", True),
    ("i pay 12 pounds a month for spotify", "i pay 11 pounds a month for netflix", False),                    # two things
    ("1712 pounds in total and I already spent 480 on flights.", "1712 pounds in total and I already spent 480 on flights.", False),   # the same figures: nothing replaced
    ("My rent is 900 pounds a month.", "The gym costs 30 pounds a month.", False),
])
def test_the_same_said_with_other_figures_replaces_the_older_one(elsewhere, here, anew):
    """The budget of another trip stood beside this one's (28 December 2026)."""
    assert said_anew(elsewhere, here) is anew and replaced_here(elsewhere, "how much is left for food?", [here]) is anew


def test_what_only_goes_on_with_a_talk_is_no_statement_about_the_person():
    assert goes_on_here("and 8.41 for bread plus 10.22 for tea.") and goes_on_here("correction: the flight is at 1:10 pm.") and goes_on_here("oh wait, I misread the ticket, it's 20:45, not 19:35.")
    assert not goes_on_here("My wedding was on 12 October 2015.") and not goes_on_here("I live in Leeds and work in York.") and not goes_on_here("It is not easy to park here.")
