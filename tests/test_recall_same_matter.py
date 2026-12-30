"""A task done in another conversation is recalled only when it is about what he asks now (field exam, 9 December 2026).

Asked how many square metres of one membrane he needs, HAYAT added "note [A] says production units are rated at 5 m² per
panel", which stood in another product's changelog: a task record from an earlier conversation, recalled because both
speak of square metres.
"""
from __future__ import annotations

import pytest

from app.agent.conversation import ConversationService, about_another_matter
from app.memory.database import MemoryDatabase
from app.memory.state_policy import conversation_context
from tests.test_executive_invention import ScriptedModel

FOAM = {"source": "task", "session_id": "monday", "content": (
    "Task succeeded. 4 verified steps.\nGoal: Read the notes in the folder lab/notes and explain the Lysvorex foam to me\n"
    "Last result: # Lysvorex changelog: Production units are rated at 5 square metres per panel.")}


@pytest.mark.parametrize("question, another", [
    ("How many square metres of Qualysium membrane would I need to filter 408 litres per hour?", True),
    ("How many panels of Lysvorex foam do I need for 206 square metres?", False),
    ("what did the changelog say about the foam", False),
    ("how much does a litre of milk weigh", True),
    ("which figures should I trust again", False),        # says nothing about a subject of its own
    ("مجھے کتنے مربع میٹر چاہیے", False),                 # another script is compared by meaning only
    ("5 + 5", False),
    ("Why does foam insulation yellow in the sun and does paint protect it", True),                         # one word of nine
    ("how many panels of foam per square metre", False), ("remember the foam? is it safe near a stove", False),
])
def test_a_record_comes_back_when_it_holds_what_the_question_is_about(question, another):
    assert about_another_matter(question, FOAM, "tuesday") is another


def test_this_conversations_own_tasks_and_what_he_said_are_never_left_out():
    question = "How many square metres of Qualysium membrane would I need?"
    assert not about_another_matter(question, FOAM, "monday")
    assert not about_another_matter(question, {**FOAM, "source": "conversation"}, "tuesday")


def test_the_planners_notes_go_by_the_goal_of_their_task():
    notes = {"source": "reflection", "session_id": None, "content": '{"what_worked": ["list_folder", "read_file"]}',
             "metadata_json": '{"goal": "explain the Lysvorex foam to me"}'}
    assert about_another_matter("And this one? green 8, blue 4, red 9", notes, "tuesday")
    assert not about_another_matter("How did reading about the Lysvorex foam go?", notes, "tuesday")


def test_an_indexed_copy_of_a_memory_still_says_where_it_came_from():
    memory = {"id": 7, "memory_type": "episodic", "source": "task", "session_id": "monday", "relevance": 0.3,
              "timestamp": "2026-12-07T09:00:00+00:00", "content": FOAM["content"]}
    indexed = {"id": 90, "object_type": "memory:episodic", "source_id": "7", "title": "task", "relevance": 0.6,
               "project": None, "content": FOAM["content"]}
    for order in ([memory, indexed], [indexed, memory]):
        (one,) = conversation_context(order, session_id="tuesday", limit=8)
        assert one["source"] == "task" and one["session_id"] == "monday" and one["timestamp"].startswith("2026-12-07")
        assert one["source_id"] == "7" and one["relevance"] == 0.6
    (alone,) = conversation_context([indexed], session_id="tuesday", limit=8)
    assert alone["source"] == "task"
    document = {"object_type": "project_document", "title": "README.md", "content": "Start HAYAT.cmd", "relevance": 0.2}
    assert conversation_context([document], session_id="tuesday", limit=8) == [document]


def test_the_best_come_first_and_only_as_many_as_asked():
    rows = [{"content": f"fact {n}", "source": "conversation", "memory_type": "semantic", "relevance": n / 10} for n in range(9)]
    assert [row["content"] for row in conversation_context(rows, session_id="x", limit=2)] == ["fact 8", "fact 7"]


def test_the_prompt_does_not_carry_another_products_task(tmp_path):
    memory = MemoryDatabase(tmp_path / "recall.db")
    memory.initialize()
    chat = ConversationService(ScriptedModel("About 9.1 square metres.", "42 panels, at 5 square metres each."), memory, "tuesday",
                               context_retriever=lambda *args, **kwargs: [dict(FOAM)])
    chat.reply("How many square metres of Qualysium membrane would I need to filter 408 litres per hour at 45 each?")
    assert chat.last_recalled == []
    chat.reply("How many panels of Lysvorex foam do I need for 206 square metres of wall?")
    assert [item["content"] for item in chat.last_recalled] == [FOAM["content"]]


# ------------------------------------------------------------------- what is no help for a request (29 December 2026)
OTHER_INVOICE = {"source": "task", "session_id": "monday", "content": "Task succeeded. 1 verified step.\nGoal: Check the invoice in invoices/83.txt before we pay it.\nLast result:\nQuarry Bikes\nSubtotal 656.96"}
WENT_WELL = {"source": "reflection", "session_id": "monday", "content": '{"what_worked": ["read_file"], "what_failed": [], "why": "Tool evidence and explicit verification determined the outcome."}'}
WENT_WRONG = {"source": "reflection", "session_id": "monday", "content": '{"what_worked": [], "what_failed": ["read_file"], "why": "The invoice was locked by another program."}'}


@pytest.mark.parametrize("said", ["Is the Quarry report finished?", "is the invoice check done", "what came out of the invoice check?", "how far are you with the invoices", "did you check the invoices?",
                                  "what did you find in the invoices last week?", "what's the status of the invoice check"])
def test_a_question_about_earlier_work_still_gets_the_record_of_it(said):
    from app.agent.conversation import says_nothing_here

    assert not about_another_matter(said, OTHER_INVOICE, "tuesday") and not says_nothing_here(said, OTHER_INVOICE, "tuesday")


def test_another_invoice_is_not_shown_beside_the_one_that_is_asked_about():
    """Lines and totals of three other invoices stood in the prompt (practice, 29 December 2026)."""
    from app.agent.conversation import says_nothing_here

    ask = "Check the invoice in invoices/84.txt before we pay it. Is everything right?"
    assert says_nothing_here(ask, OTHER_INVOICE, "tuesday") and says_nothing_here(ask, WENT_WELL, "tuesday")
    assert not says_nothing_here(ask, OTHER_INVOICE, "monday")                                                        # read two messages ago
    assert not says_nothing_here("Check the invoice in invoices/84.txt the same way as yesterday.", OTHER_INVOICE, "tuesday")
    assert not says_nothing_here("What was the subtotal of the invoice from Quarry Bikes?", OTHER_INVOICE, "tuesday")            # no file of its own: the record may be the answer
    assert not says_nothing_here("What was the subtotal of the invoice from Quarry Bikes?", WENT_WRONG, "tuesday")
    assert not says_nothing_here(ask, {**OTHER_INVOICE, "source": "conversation"}, "tuesday")
    code = "This invoice test fails, find the bug. Do not change what is already right.\n```python\ndef total(rows):\n    return sum(rows)\n```"
    assert says_nothing_here(code, OTHER_INVOICE, "tuesday")


def test_a_request_with_its_own_material_gets_no_picture_of_the_owners_situation(tmp_path):
    from tests.test_code_examples import _chat

    chat, model, _memory = _chat(tmp_path, "All right.", "All right.", "All right.")
    chat.situation_supplier = lambda: {"owner_focus": "Austin solar leads (4)"}
    for said, wanted in (("What is due first in work/bills.csv?", False), ("What should I do next?", True), ("What is due first in work/bills.csv, like last time?", True)):
        model.calls.clear()
        chat.reply(said)
        assert any("Austin solar leads" in str(message.content) for message in model.calls[0]) is wanted, said


def test_what_points_back_is_seen_as_that():
    """A second pattern of the same name had taken the place of this one: "remember ..." got no memories in quick talk (1.6.0, 24 to 29 December 2026)."""
    from app.agent import conversation

    for said in ("remember what I told you about the car?", "do it like last time", "what did I say about Lisbon?", "Who is my dentist?"):
        assert conversation._POINTS_BACK.search(said), said
    assert not conversation._POINTS_BACK.search("Want me to do any of those?") and conversation._ONE_OF_THOSE.search("Want me to do any of those?")
