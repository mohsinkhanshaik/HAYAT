"""What the owner said in earlier conversations is found by what it means (app/memory/statements.py, conversation.py)."""
from __future__ import annotations

import pytest

from app.agent.conversation import ConversationService
from app.memory.database import MemoryDatabase
from app.memory.statements import forget_orders, statement_in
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
