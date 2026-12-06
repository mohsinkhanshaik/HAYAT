"""What the live runs of 2026-11-21 found in real replies, fixed at the root (docs/round-2026-11-21.md)."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.action_claims import unbacked_claims
from app.agent.conversation import _local_now, calm_finish

PACIFIC = timezone(timedelta(hours=-8))


@pytest.mark.parametrize("hour,twelve,part", [(0, "12:35 AM", "night"), (4, "4:35 AM", "night"),
                                              (9, "9:35 AM", "morning"), (12, "12:35 PM", "afternoon"),
                                              (16, "4:35 PM", "afternoon"), (19, "7:35 PM", "evening"),
                                              (23, "11:35 PM", "night")])
def test_the_clock_given_to_the_model_leaves_nothing_to_convert(hour, twelve, part):
    # Given "04:35" alone the brain said "It's 4:35 PM on a Saturday, prime time for low-stakes mischief" before dawn.
    text = _local_now(datetime(2026, 11, 21, hour, 35, tzinfo=PACIFIC))
    assert text.startswith(f"Saturday 21 November 2026, {hour:02d}:35 ({twelve}, {part})"), text


@pytest.mark.parametrize("written,calm", [
    ("I like biryani 🍛.", "I like biryani."),
    ("Wow! 🎉 That is huge!", "Wow. That is huge."),
    ("Really?! No way!!", "Really? No way."),
    ("Use x != y here!", "Use x != y here."),
    ("Wait... let me think!", "Wait... let me think."),
    ("Great! 🎉.", "Great."),
    ("**Done!** Next", "**Done.** Next"),
    ('```py\nprint("hi!")  # 🎉\n```\nAll set!', '```py\nprint("hi!")  # 🎉\n```\nAll set.'),
])
def test_the_calm_style_keeps_no_emoji_and_no_exclamation_whatever_the_model_wrote(written, calm):
    # Live curveball run: right after "be calm and professional", "what's your favourite food?" got "I like biryani 🍛."
    assert calm_finish(written) == calm


def test_the_calm_finish_runs_only_when_he_chose_the_calm_style(tmp_path):
    from app.agent.conversation import ConversationService
    from app.voice.preferences import VoicePreferences

    agent = ConversationService.__new__(ConversationService)
    agent.memory = SimpleNamespace(path=str(tmp_path / "memory.db"))
    assert agent._chosen_style() is None
    VoicePreferences(tmp_path / "voice-preferences.json").save(style="calm")
    assert agent._chosen_style() == "calm"
    assert "no emoji" in agent._expression_note("hello")


@pytest.mark.parametrize("reply", [
    "You got it, Mohsin. I’m digging deeper now—what’s the target?",      # live, "work hARDER", nothing running
    "You got it, Mohsin. I’m digging in now—what’s the target? 🔍",        # the same, on the rerun
    "I'm on it.", "I'm looking into it now.", "I'm working on it — give me a minute.", "I'm digging into it.",
    "I'm getting started now.",
])
def test_work_in_progress_with_nothing_running_is_a_claim(reply):
    assert any("work in progress" in claim for claim in unbacked_claims(reply)), reply


@pytest.mark.parametrize("reply", [
    "Shall I send them?", "I'm looking at your message now.", "I'm working on a reply.",
    "I'm here with you — what do you need?", 'I\'m searching for "Dune". Research job-1 is running.',
    "I'm on it with you all the way.", "Want me to dig deeper — what should I focus on?",
    "I'm happy to dig deeper — what's the target?", "I'm thinking about it — what do you think?",
    "We're checking into the hotel at 5.", "I am running through the list now.", "I could dig deeper if you want.",
    "I'm jumping in with a quick thought: try the second option.", "I'm diving into the history of Rome below.",
])
def test_offers_and_ordinary_sentences_are_not_work_in_progress_claims(reply):
    assert not unbacked_claims(reply), reply


def test_a_recalled_memory_says_how_old_it_is_in_words():
    # "my dog's name is Biscuit", said two turns earlier, came back as "You told me earlier this week".
    from app.agent.conversation import ConversationService, how_long_ago

    now = datetime(2026, 11, 21, 12, 40, tzinfo=timezone.utc)
    assert how_long_ago("2026-11-21T12:39:30+00:00", now).startswith("just now (")
    assert how_long_ago("2026-11-21T12:36:00+00:00", now).startswith("4 minutes ago (")
    assert how_long_ago("2026-11-21T11:40:00+00:00", now).startswith("1 hour ago (")
    assert how_long_ago("2026-11-19T12:00:00Z", now).startswith("2 days ago (")
    assert how_long_ago("2026-11-21 12:39:30", now).startswith("just now (")          # stored without a zone: UTC
    assert how_long_ago("not a time", now) == "not a time"
    agent = ConversationService.__new__(ConversationService)
    agent.session_id = "s1"
    label = agent._label_memory({"content": "The owner's dog is called Biscuit.", "session_id": "s1",
                                 "timestamp": "2026-11-21T12:39:30+00:00"})
    assert label.startswith("- [from this session, recorded ") and ("ago (" in label or "just now (" in label), label


@pytest.mark.parametrize("said,subject", [
    ("I'm reading Dune right now", "Dune"), ("I'm watching Breaking Bad again", "Breaking Bad"),
    ("so I'm learning Rust these days", "Rust"), ("I am working on my thesis", "thesis"),
    ("What is the GDP forecast for India?", "GDP forecast for India"), ("I'm tired", "I'm tired"),
])
def test_what_he_is_doing_gives_the_topic_its_subject(said, subject):
    from app.topics import subject_phrase

    assert subject_phrase(said) == subject


def test_a_follow_up_about_a_book_stays_a_question_about_the_book():
    # "I'm reading Dune right now" + "is it worth finishing?" was re-read as "…, about the I'm reading Dune right now",
    # and "right now" sent it to a 20-second web research job.
    from app.intent.models import IntentKind
    from app.intent.router import IntentRouter
    from app.session import SessionState
    from app.topics import anchor

    reading, query = anchor("is it worth finishing?", "I'm reading Dune right now")
    assert reading == "is it worth finishing, about Dune" and query == "Dune worth finishing"
    assert IntentRouter().route(reading, SessionState()).intent is IntentKind.QUESTION
    # A subject that is not a name keeps its article.
    reading, _ = anchor("Look at the latest and predict for nxt year", "GDP growth forecast for India in 2026",
                        today=datetime(2026, 11, 21).date())
    assert "about the GDP growth forecast for India in 2027" in reading


@pytest.mark.parametrize("question,words", [
    ("Who is my dentist?", ["dentist"]), ("Which gym do I go to?", ["gym"]),
    ("What's on my shopping list?", ["shopping", "list"]), ("Where was I born?", ["born"]),
    ("What is 12 squared?", []), ("How are you?", []), ("tell me a joke", [])])
def test_a_question_about_the_owners_own_things_is_a_memory_question(question, words):
    # Benchmark: "Who is my dentist?" skipped memory as quick talk and got "I don't have your dental records".
    from app.agent.conversation import personal_question_words

    assert personal_question_words(question) == words


def test_what_the_owner_said_in_other_conversations_answers_a_personal_question(tmp_path):
    # Benchmark: "My gym is called FitLab", then elsewhere "I switched gyms; I go to IronHouse now"; later "Which gym
    # do I go to?" got "I don't have your location history".
    from app.agent.conversation import ConversationService
    from app.memory.database import MemoryDatabase

    memory = MemoryDatabase(tmp_path / "memory.db")
    memory.initialize()
    memory.record_message("chat-1", "user", "My gym is called FitLab.")
    memory.record_message("chat-2", "user", "I switched gyms; I go to IronHouse now.")
    memory.record_message("chat-2", "user", "Which gym is best near me?")
    memory.record_message("chat-3", "user", "Which gym do I go to?")
    found = [row["content"] for row in memory.owner_statements(["gym"], exclude_session="chat-3")]
    assert found == ["My gym is called FitLab.", "I switched gyms; I go to IronHouse now.", "Which gym is best near me?"]
    agent = ConversationService.__new__(ConversationService)
    agent.memory, agent.session_id = memory, "chat-3"
    assert agent._said_elsewhere("Which gym do I go to?") == ["My gym is called FitLab.",
                                                              "I switched gyms; I go to IronHouse now."]
    assert agent._said_elsewhere("What is 12 squared?") == []


def test_a_word_problems_data_and_its_answer_format_are_not_topics_to_cover():
    # Benchmark: correct answers ended "I could not properly cover: A train leaves at 05:25 ..." and "... as 'Answer:
    # <answer>'".
    from app.answers import required_topics

    question = ("A train leaves at 05:25 and the journey takes 6 hours 15 minutes. At what time does it arrive? Give "
                "the time on a 24-hour clock as HH:MM. Show your working briefly, then give the final answer on the "
                "last line as 'Answer: <answer>'.")
    assert required_topics(question) == []
    assert required_topics("Explain photosynthesis and then explain respiration in plants") == [
        "photosynthesis", "then explain respiration in plants"]
    assert len(required_topics("Give a short explanation of taxation and tax evasion and tax returns")) == 3


def test_the_typo_fixer_is_cached_and_still_fixes():
    from app.intent import typos

    typos._fix_word.cache_clear()
    assert typos.fix("chek my routr") == "check my router"
    assert typos.fix("chek my routr") == "check my router"
    assert typos._fix_word.cache_info().hits >= 3
