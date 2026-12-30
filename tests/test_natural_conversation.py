"""The owner's own conversation of 2026-12-08, failure by failure, and what each now does.

Each message here is one he really sent. Its root cause is in the module named by the test; app/topics.py's history
rule (the last exchanges always stay in view) is tested in tests/test_conversation_topics.py.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.assistant import AssistantService
from app.dual_brain import DualBrain
from app.intent.live_web import about_hayat_itself, needs_live_web
from app.topics import leans_on_topic
from app.unfinished import unfinished


@pytest.mark.parametrize("text", ["are you sad right now?", "so which model is running right now.",
                                  "was around 96% right now.", "how do you feel right now?"])
def test_a_question_about_hayat_itself_or_naming_nothing_is_not_a_web_search(text):
    # Each was sent to a background web search: "are you sad right now?" as "latest everything going in the
    # background sad".
    assert needs_live_web(text) is None


@pytest.mark.parametrize("text", ["what is the price of bitcoin right now?", "what's the weather in mumbai right now?",
                                  "who is the prime minister of the UK right now?",
                                  "do you know the latest price of gold?",
                                  "how are you finding the latest jobs today?"])
def test_a_question_about_the_world_right_now_still_looks(text):
    assert needs_live_web(text) is not None


def test_about_hayat_itself_needs_hayat_as_the_subject():
    assert about_hayat_itself("what's running in the background?")
    assert about_hayat_itself("are you sad right now?")
    assert about_hayat_itself("is hayat okay now?")
    assert not about_hayat_itself("can you check the latest news about the election?")
    assert not about_hayat_itself("do you know the latest price of gold?")
    # "are you" asks about HAYAT only with a state after it; here HAYAT is the one asked to look at the world.
    assert not about_hayat_itself("how are you finding the latest jobs today?")
    assert not about_hayat_itself("are you aware of the latest news today?")


def test_a_person_as_the_subject_does_not_lean_on_the_topic():
    assert leans_on_topic("are you sad right now?") == ""
    assert leans_on_topic("what's the price now?")  # a view of the topic's subject still leans
    assert leans_on_topic("and for 2028?")


@pytest.mark.parametrize("text, world", [("what do u mean?", False), ("what's running in the background?", False),
                                         ("why?", False), ("how do vaccines work?", True),
                                         ("what is photosynthesis?", True)])
def test_stored_research_answers_only_questions_about_the_world(text, world):
    # "what do u mean?" was answered with a stored paragraph about writing scientific papers.
    assert AssistantService._asks_about_the_world(text) is world


def test_a_question_mark_finishes_a_message():
    assert not unfinished("okay and?")  # was asked "…and what? Send the rest"
    assert unfinished("compare bitcoin and")


def test_starting_from_somewhere_is_not_a_download():
    claims = AssistantService._CLAIMS_DOWNLOAD
    assert not claims.search("My question was about where you're starting from right now.")
    assert claims.search("Starting the download now.")
    assert claims.search("I'm starting the install of Python.")
    assert claims.search("Downloading the model now")


def test_a_revision_that_answers_something_else_is_not_used():
    question = "which is tech job that have high scope and good survival and potential and high money"
    draft = ("If you're looking at tech jobs with real longevity and serious money: AI/ML engineering, platform and "
             "infrastructure engineering, data engineering and security engineering. Senior ML engineers earn the "
             "most; platform engineers keep the systems those models run on.")
    off_subject = ("The Value Gap. Business is simply buying something for less than it's worth to someone else. "
                   "If I buy a lemonade mix for $0.50 and sell the cup of juice for $2.00, my value gap is $1.50.")
    corrected = ("If you're looking at tech jobs with longevity and good money: AI/ML engineering, platform and "
                 "infrastructure engineering and data engineering. Salaries vary by company and city; treat any "
                 "figure as a range to check for your city.")
    assert DualBrain.changes_subject(question, draft, off_subject)
    assert not DualBrain.changes_subject(question, draft, corrected)


def _speaker(selected, reply):
    runtime = SimpleNamespace(conversation=SimpleNamespace(model_selector=lambda capability, modes: selected),
                              session=SimpleNamespace(effective_modes={"AUTO"}))
    return SimpleNamespace(runtime=runtime, _conversation_reply=lambda text, capability: reply)


def test_small_talk_is_the_brains_when_it_can_answer():
    # "thanks" got "Course." from a rotation of set lines; the set line is now only the fallback.
    assert AssistantService._brain_reply(_speaker(object(), "Anytime. Good luck with the SRE prep."), "thanks") \
        == "Anytime. Good luck with the SRE prep."
    assert AssistantService._brain_reply(_speaker(None, "unused"), "thanks") == ""
    unavailable = "HAYAT's main model is currently unavailable. Other models can advise."
    assert AssistantService._brain_reply(_speaker(object(), unavailable), "thanks") == ""


def _own_session(runtime) -> None:
    """A session of its own: the sandbox's default session already holds earlier tests' messages."""
    import uuid

    from app.session import SessionState

    session = f"test-{uuid.uuid4().hex[:12]}"
    runtime.session = SessionState(session)
    runtime.conversation.session_id = session


def test_a_brain_that_fails_mid_reply_leaves_the_set_reply_recorded_once(monkeypatch):
    from app.runtime import build_runtime

    class Broken:  # a model that fails partway through the reply, after the owner's message is on record
        def __getattr__(self, name):
            raise TimeoutError("the brain took too long")

    runtime = build_runtime(use_model=False, start_background_services=False)
    try:
        _own_session(runtime)
        monkeypatch.setattr(runtime.conversation, "model_selector", lambda capability, modes: Broken())
        shown = runtime.assistant.handle("thanks").response.display_text.strip()
        assert shown
        # The conversation service recorded "thanks" before the model failed; the set reply must not add it again.
        rows = runtime.memory.conversation_history(runtime.session.session_id, 10)
        assert [row["content"] for row in rows if row["role"] == "user"] == ["thanks"]
        assert [str(row["content"]).strip() for row in rows if row["role"] == "assistant"] == [shown]
    finally:
        runtime.close()


def test_what_happened_meanwhile_is_recorded_under_the_brains_greeting(monkeypatch):
    import app.away
    from app.runtime import build_runtime

    runtime = build_runtime(use_model=False, start_background_services=False)
    try:
        _own_session(runtime)
        monkeypatch.setattr(app.away, "note", lambda runtime, seen: "While you were away: the tulip search finished.")
        monkeypatch.setattr(runtime.assistant, "_brain_reply", lambda text: "Hey, good to see you.")
        shown = runtime.assistant.handle("hi").response.display_text
        assert "good to see you" in shown and "tulip" in shown
        rows = runtime.memory.conversation_history(runtime.session.session_id, 10)
        # The next reply reads this history: without the note it could not tell what "that search" was.
        assert any("tulip" in str(row["content"]) for row in rows if row["role"] == "assistant")
    finally:
        runtime.close()


def test_an_offer_is_answered_by_the_next_message_or_not_at_all(monkeypatch):
    from app.runtime import build_runtime

    runtime = build_runtime(use_model=False, start_background_services=False)
    searched: list[tuple] = []
    monkeypatch.setattr(runtime.assistant, "_research_in_background",
                        lambda *args, **kwargs: searched.append(args) or "searching")
    try:
        runtime.session.pending_offer = {"kind": "research", "asked": "an old message about money for food"}
        runtime.assistant.handle("i already have python and even vs code")
        assert runtime.session.pending_offer is None
        runtime.assistant.handle("go ahead")
        assert searched == []  # was: a search for the old message, ten exchanges later
        runtime.session.pending_offer = {"kind": "research", "asked": "tulip festivals in the netherlands"}
        runtime.assistant.handle("yes")
        assert searched and "tulip" in str(searched[-1][0])
    finally:
        runtime.close()

DETAILS_OFFER = ("Here are your four weekly headings: Linux, containers, observability, system design. "
                 "Want me to fill in the day-by-day details and resources for each week?")


@pytest.mark.parametrize("text", ["go ahead", "ok go ahead", "go on", "go for it", "yes", "do it"])
def test_a_yes_to_an_offered_explanation_is_the_conversations(text):
    # "go ahead" was planned as a computer task with nothing to act on and answered with the system status.
    from app.intent.router import IntentRouter
    from app.session import SessionState

    session = SessionState()
    session.last_response = DETAILS_OFFER
    intent = IntentRouter().route(text, session)
    assert intent.intent.value == "CONVERSATION" and not intent.requires_tools


def test_a_yes_to_an_offered_action_on_something_named_is_that_action():
    from app.intent.router import IntentRouter
    from app.session import SessionState

    session = SessionState()
    session.last_response = "I drafted the plan. Want me to open it in Notepad?"
    intent = IntentRouter().route("go ahead", session)
    assert intent.goal == "open it in Notepad" and intent.entities.get("application") == "notepad"


def test_a_pending_search_offer_is_still_accepted_first():
    from app.intent.router import IntentRouter
    from app.session import SessionState

    session = SessionState()
    session.last_response = "Want me to search the web for that?"
    session.pending_offer = {"kind": "research", "asked": "tulip festivals"}
    assert IntentRouter().route("go ahead", session).control == "OFFER_ACCEPT"


@pytest.mark.parametrize("text", ["go for it", "keep going", "sure, go ahead", "please do"])
def test_more_ways_of_saying_yes_get_the_follow_up_note(text):
    from app.agent.conversation import refers_to_previous_reply

    assert refers_to_previous_reply(text)


@pytest.mark.parametrize("text", ["what do u mean?", "wdym", "what did you mean?", "what did u mean by that?"])
def test_asking_what_hayat_meant_is_about_its_last_reply_however_it_is_spelled(text):
    # "what do u mean?" was not recognised as being about the last reply, and stored research answered it.
    from app.agent.conversation import refers_to_previous_reply

    assert refers_to_previous_reply(text)
    assert not AssistantService._asks_about_the_world(text)


def test_a_failed_brain_call_leaves_the_set_reply_and_stop_still_stops():
    from app.models.streaming import GenerationCancelled

    def failing(error):
        def reply(text, capability):
            raise error
        return reply

    speaker = _speaker(object(), "unused")
    speaker._conversation_reply = failing(TimeoutError("the brain took too long"))
    assert AssistantService._brain_reply(speaker, "thanks") == ""  # "thanks" never became an error
    speaker._conversation_reply = failing(GenerationCancelled("Response cancelled"))
    with pytest.raises(GenerationCancelled):
        AssistantService._brain_reply(speaker, "thanks")


def test_a_verdict_about_the_law_that_nobody_asked_for_goes():
    """"Is it safe to charge my phone overnight?" was answered "Legal. Yes, ..." (on screen, 2026-12-24)."""
    from app.agent.conversation import without_unasked_verdict

    asked = "is it safe to charge my phone overnight?"
    assert without_unasked_verdict("Legal. Yes, charging it overnight is safe.", asked) == "Yes, charging it overnight is safe."
    assert without_unasked_verdict("**Legal.** Sí, es seguro.", asked + " translate that into Spanish") == "Sí, es seguro."
    for about_the_law in ("Is it legal to record a call in New York?", "can I be fined for this? and in Texas?", "is it allowed to park here", "is it wrong to lie about it?"):
        assert without_unasked_verdict("Legal. One party has to know.", about_the_law) == "Legal. One party has to know."
    assert without_unasked_verdict("Legal advice costs about 200 an hour.", asked) == "Legal advice costs about 200 an hour."


def test_a_number_and_a_preposition_or_an_announcement_stop_halfway():
    from app.unfinished import combine, ending_question, unfinished

    for text in ("1135 euros in total and I already spent 680 on flights and 260 on", "can you add these up for me:", "translate this:", "it costs 5 for"):
        assert unfinished(text), text
    for text in ("turn it on", "set the volume to 30", "remind me at 5:", "note: buy milk", "what is this for", "translate this: good morning", "add these up:\n3\n4"):
        assert not unfinished(text), text
    assert ending_question("can you add these up for me:").startswith("Sure, send it over.")
    assert combine("can you add these up for me:", "11.24 for olives, 11.98 for lemons") == "can you add these up for me: 11.24 for olives, 11.98 for lemons"


def test_a_message_that_may_break_off_is_left_to_the_brain():
    """ "I don't see any previous conversation about a trip budget in our chat history" was the reply to half a sentence (sealed exam, 28 December 2026)."""
    from app.unfinished import breaks_off, unfinished

    for text in ("ok so for the trip budget I have", "for my flat I need", "ok so the thing is", "in the first week we already spent"):
        assert breaks_off(text) and not unfinished(text), text
    for text in ("tell me what you have", "use the money that I have", "I think that's all I need", "do you know where she is", "that is how they are", "yes I have", "it was cheaper than I wanted",
                 "I have two dogs and a cat", "what time is it"):
        assert not breaks_off(text), text


def test_paragraphs_of_a_casual_reply_stay():
    from app.agent.conversation import casual_finish

    assert casual_finish("631669\n\nI computed it with a small program.", "", "Mohsin") == "631669\n\nI computed it with a small program."
    assert casual_finish("Nice.  A Sunday flight.\n\n\nWhere to?", "", "Mohsin") == "Nice. A Sunday flight.\n\nWhere to?"
    talk = casual_finish("Leave at ten.\n\nWant me to set a reminder for that? The drive takes an hour.", "", "Mohsin")
    assert talk.startswith("Leave at ten.\n\n") and "  " not in talk


def test_a_yes_that_turns_into_a_no_is_written_again():
    from app.agent.conversation import changes_its_mind

    assert changes_its_mind("Yes — the day pass would be cheaper by 6 credits.\n\nSingle fares total: 16 credits.\n\nSo single fares are actually cheaper here, not the day pass.")
    assert changes_its_mind("The arrangement places Linnea in house 5, Viggo in house 3... wait, let me use the verified solution.")
    assert changes_its_mind("Take the 9:10 — wait, that one doesn't run on Sundays.")
    assert not changes_its_mind("Yes, by 6 credits. The day pass pays off from the fourth trip on.")
    assert not changes_its_mind("It opens at 9. If there's a queue, wait, it moves fast.")
