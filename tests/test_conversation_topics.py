"""Conversation topics: relations, anchored follow-ups, topic-scoped history, the owner's controls, the benchmark."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.agent.conversation import ConversationService
from app.evaluation.topic_cases import CASES, HOLDOUT_CASES, run_benchmark
from app.intent.models import IntentKind, RequestIntent
from app.memory.database import MemoryDatabase
from app.models.base import ModelProvider, ModelResponse
from app.topics import ConversationTopics, anchor, expand, leans_on_topic, resolve_relative_years, rests_on_this_talk, topics_request

TODAY = date(2026, 11, 9)
START = datetime(2026, 11, 9, 9, 0, tzinfo=UTC)


def _talk(store, messages, session="s", start=START, step=2):
    decisions = []
    for index, text in enumerate(messages):
        moment = start + timedelta(minutes=step * index)
        decision = store.decide(session, text, now=moment, today=TODAY)
        store.observe_reply(decision, f"reply about {decision.title}", session_id=session,
                            now=moment + timedelta(seconds=30))
        decisions.append(decision)
    return decisions


def test_shorthand_and_relative_years_are_arithmetic_not_names():
    assert expand("predict for nxt yr") == "predict for next year"
    assert resolve_relative_years("predict for next year", TODAY) == "predict for 2027"
    assert resolve_relative_years("compare with last year", TODAY) == "compare with 2025"


def test_the_nxt_failure_is_read_as_next_years_forecast_in_its_topic(tmp_path):
    first, follow = _talk(ConversationTopics(tmp_path / "t.db"),
                          ["What is the GDP growth forecast for India in 2026?",
                           "Look at the latest and predict for nxt year"])
    assert first.relation == "new_conversation"
    assert follow.relation == "continue" and follow.topic_id == first.topic_id
    assert "nxt" not in follow.query.lower()
    assert all(word in follow.query for word in ("GDP", "India", "2027", "latest"))
    assert follow.anchored.startswith("Look at the latest and predict for 2027")
    assert "nxt = next" in follow.note()


def test_what_about_swaps_the_named_place_and_keeps_the_subject(tmp_path):
    _, swapped = _talk(ConversationTopics(tmp_path / "t.db"),
                       ["What is the GDP growth forecast for India in 2026?", "what about china"])
    assert swapped.query == "GDP growth forecast for china in 2026"


@pytest.mark.parametrize("text,leans", [
    ("who won Wimbledon this year?", False), ("who won Eurovision this year?", False), ("who won the Tour de France this year?", False),
    ("how much snow falls in Oslo this month?", False),
    ("who won it this year?", True), ("who won the election this year?", True), ("what happened this year?", True), ("how much did it grow this year?", True),
    ("is this one better?", True), ("what is that?", True),
])
def test_this_year_says_when_and_points_at_nothing(text, leans):
    """"who won Wimbledon this year?" was answered about PostgreSQL, the question before it: "this" was read as pointing back (22 December 2026)."""
    assert bool(leans_on_topic(text)) is leans


def test_an_unrelated_question_is_a_new_topic_and_going_back_restores_only_that_topic(tmp_path):
    store = ConversationTopics(tmp_path / "t.db")
    gpu, enough, pasta, back = _talk(store, [
        "Which GPU should I buy for running local LLMs with 8GB VRAM?", "is the RTX 5060 enough?",
        "btw give me a quick pasta recipe for dinner", "back to the gpu question from earlier"])
    assert enough.relation == "continue" and enough.topic_id == gpu.topic_id
    assert pasta.relation == "new_topic" and pasta.topic_id != gpu.topic_id
    assert back.relation == "return" and back.topic_id == gpu.topic_id
    restored = [item["content"] for item in back.restored]
    assert "is the RTX 5060 enough?" in restored and not any("pasta" in item for item in restored)


def test_reply_history_keeps_the_recent_exchanges_and_sets_aside_only_older_other_topics(tmp_path):
    store = ConversationTopics(tmp_path / "t.db")
    texts = ["What is the GDP growth forecast for India in 2026?", "Which GPU should I buy for local LLMs?",
             "how much VRAM does a 35B model need on a GPU?", "is 8 GB of VRAM enough for a 4-bit GPU model?",
             "which GPU gives the most VRAM per dollar?", "does a used GPU with 24 GB VRAM make sense?"]
    decisions = _talk(store, texts)
    history = [{"role": "user", "content": "unseen notice text"}]
    for text, decision in zip(texts, decisions):
        history += [{"role": "user", "content": text}, {"role": "assistant", "content": f"reply about {decision.title}"}]
    history.pop()  # the last message is the one being answered
    kept, aside = store.scope_history("s", history, decisions[-1])
    contents = [item["content"] for item in kept]
    assert all(text in contents for text in texts[1:])  # the last exchanges are always in view
    assert texts[0] not in contents and aside == [decisions[0].title]  # an older, unrelated topic is not
    assert "unseen notice text" in contents  # never-seen messages are kept, not dropped on a guess


def test_an_answer_in_new_words_keeps_the_conversation_it_answers(tmp_path):
    """2026-12-08, the owner's chat (its personal details made up): each message below was filed as a new topic by
    its words, the history of the reply lost the plan it answered, and the brain asked again what he was aiming for
    and whether he knew Linux."""
    store = ConversationTopics(tmp_path / "t.db")
    texts = ["am not at any job and maybe am learning to go for sre or ai infrastructure but i dont know how to start",
             "but i dont have that much time and i need money coming in within a few weeks",
             "am in sample city, moved here from exampleshire last year and i have a car",
             "i know linux python and ubuntu even"]
    decisions = _talk(store, texts)
    replies = ["Six-month SRE plan: Linux, networking, Python, cloud.", "Then cash first: gig work this week.",
               "Got it. Do you already use Linux, write Python, or is that all new?"]
    history = []
    for text, reply in zip(texts, [*replies, None]):
        history.append({"role": "user", "content": text})
        if reply:
            history.append({"role": "assistant", "content": reply})
    kept, _ = store.scope_history("s", history, decisions[-1])
    contents = [item["content"] for item in kept]
    assert all(text in contents for text in texts) and all(reply in contents for reply in replies)
    note = decisions[-1].note().lower()
    assert "new topic" not in note and "new subject" not in note and "were set aside" not in note


def test_saying_the_subject_changed_sets_the_rest_aside(tmp_path):
    store = ConversationTopics(tmp_path / "t.db")
    texts = ["Explain how a heat pump works in winter", "different question: what should I name my new cat?"]
    decisions = _talk(store, texts)
    history = [{"role": "user", "content": texts[0]}, {"role": "assistant", "content": "reply about heat pumps"},
               {"role": "user", "content": texts[1]}]
    kept, aside = store.scope_history("s", history, decisions[1])
    assert decisions[1].said_new_subject and texts[0] not in [item["content"] for item in kept]
    decisions[1].set_aside = aside
    assert "said this is a new subject" in decisions[1].note() and "heat pump" in decisions[1].note().lower()


def test_corrections_status_people_and_small_talk(tmp_path):
    store = ConversationTopics(tmp_path / "t.db")
    news, fix, done = _talk(store, ["search the latest news on NXT", "no I meant the ticker, not wrestling", "is it done?"])
    assert fix.relation == "correction" and fix.topic_id == news.topic_id
    assert done.relation == "task_status"
    other = ConversationTopics(tmp_path / "o.db")
    brother, shifts, thanks = _talk(other, ["my brother Omar works as a nurse in Dubai",
                                            "what shifts does he usually work?", "thanks"])
    assert brother.person == "brother Omar"
    assert shifts.relation == "continue" and not shifts.anchored  # a person is never turned into a web query
    assert thanks.relation == "small_talk" and thanks.topic_id == brother.topic_id


def test_commands_and_answers_about_the_last_reply_are_never_reread(tmp_path):
    assert leans_on_topic("open it") == ""
    assert leans_on_topic("how did you get that?") == ""
    assert leans_on_topic("do it") == ""
    assert leans_on_topic("and for 2028?")


@pytest.mark.parametrize("text, stays", [
    ("draw that as a bar chart", True), ("translate that into Spanish", True), ("put that in a PDF", True), ("make a pie chart of it", True), ("show that as a line chart", True),
    ("save this as an excel file", True), ("chart these figures", True), ("email that to Ana", True), ("read that out loud", True), ("write that as a haiku", True),
    ("can you turn it into a poem?", True), ("ok, plot the numbers as a line", True),
    ("draw a bar chart of rent 800, food 300", False), ("draw a cat", False), ("what is the capital of Peru?", False), ("turn on the light in that room", False),
    ("translate this into Spanish: the bakery is closed on Monday", False), ("that song by Adele, what is it called?", False),
])
def test_an_order_about_the_last_reply_stays_with_it(tmp_path, text, stays):
    """"Draw that as a bar chart" after a table became a subject of its own (on screen, 2026-12-24)."""
    store = ConversationTopics(tmp_path / "t.db")
    first = store.decide("s", "Which town took the most money in the pottery sales table?", now=START)
    then = store.decide("s", text, now=START + timedelta(minutes=1))
    assert (then.topic_id == first.topic_id) is stays, then.reasons


def test_the_words_of_a_topic_are_whole_words(tmp_path):
    store = ConversationTopics(tmp_path / "t.db")
    store.decide("s", "open the world prices and the pottery studies", now=START)
    words = store.topics()[0]["words"]
    assert {"prices", "studies"} <= set(words) and not {"pric", "study"} & set(words)


def test_a_long_gap_starts_a_new_conversation(tmp_path):
    store = ConversationTopics(tmp_path / "t.db")
    first = store.decide("s", "What is the capital of Australia?", now=START)
    later = store.decide("s", "What is the capital of Canada?", now=START + timedelta(hours=9))
    assert later.relation == "new_conversation" and later.conversation_id != first.conversation_id


def test_owner_controls_are_kept_as_measured_routing_errors(tmp_path):
    store = ConversationTopics(tmp_path / "t.db")
    gdp, gpu = _talk(store, ["What is the GDP growth forecast for India in 2026?", "Which GPU should I buy for local LLMs?"])
    joined = store.same_topic(gpu.message_id)
    assert joined["merged"] and joined["topic_id"] == gdp.topic_id
    assert {item["role"] for item in store.messages(gdp.topic_id)} == {"user", "assistant"}
    apart = store.separate(gpu.message_id)
    assert apart["separated"] and apart["topic_id"] != gdp.topic_id
    assert store.reactivate("s", gdp.topic_id)["reactivated"]
    stats = store.stats()
    assert stats["flagged_wrong"] == 2 and "owner_checked_accuracy" not in stats            # what nobody corrected, nobody checked
    assert stats["owner_fixes"] == {"same_topic": 1, "separate": 1, "reactivate": 1}


def test_benchmark_beats_the_one_thread_baseline_in_and_out_of_sample():
    tuned, held_out = run_benchmark(CASES), run_benchmark(HOLDOUT_CASES)
    for result in (tuned, held_out):
        assert result["relation_accuracy"] >= 0.9, result["failures"]
        assert result["relation_accuracy"] > result["baseline"]["relation_accuracy"] + 0.25
        assert result["reference_resolution"] >= 0.9 > result["baseline"]["reference_resolution"]
        # The recent exchanges are always in view (2026-12-08); contamination is what is kept out of that flow.
        assert result["recent_kept"] == 1.0
        assert result["contamination_rate"] <= min(0.1, result["baseline"]["contamination_rate"])
    assert tuned["contamination_turns"] and tuned["contamination_rate"] < tuned["baseline"]["contamination_rate"]


def test_anchor_reads_compare_with_a_year():
    reading, query = anchor("compare it with last year", "GDP growth forecast for India in 2026", today=TODAY)
    assert "2025" in query and "comparison" in query and "2025" in reading


def test_topic_questions_route_to_the_record():
    assert topics_request("what topics have we discussed?")
    assert topics_request("what were we talking about")
    assert not topics_request("what is a topic sentence")


class _Recording(ModelProvider):
    name = "recorder"

    def __init__(self):
        self.calls = []

    def list_models(self):
        return ["recorder"]

    def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None):
        self.calls.append(list(messages))
        return ModelResponse("recorded reply", "recorder", self.name)


def test_the_reply_writer_sees_only_its_topic_and_the_owners_words(tmp_path):
    memory = MemoryDatabase(tmp_path / "m.db")
    memory.initialize()
    store = ConversationTopics(tmp_path / "t.db")
    model = _Recording()
    chat = ConversationService(model, memory, "s")
    chat.topic_scope = store.scope_history
    for text in ("Explain how a heat pump works in winter", "give me a pasta recipe for dinner"):
        chat.topic_decision = store.decide("s", text, today=TODAY)
        chat.reply(text)
    sent = [str(message.content) for message in model.calls[-1]]
    assert "give me a pasta recipe for dinner" in sent
    # New words are not the owner's say-so: the exchange just before stays in view and nothing claims a new topic.
    assert "Explain how a heat pump works in winter" in sent
    assert not any("set aside" in content or "new subject" in content for content in sent)
    chat.topic_decision = decision = store.decide("s", "and what about lasagne", today=TODAY)
    chat.reply(decision.anchored or "and what about lasagne")
    users = [row["content"] for row in memory.conversation_history("s", 20) if row["role"] == "user"]
    assert users[-1] == "and what about lasagne"  # recorded as typed; the reading is a note


@pytest.mark.parametrize("message", ["Look at the latest and predict for nxt year"])
def test_a_real_turn_routes_the_topic_reading_and_records_the_owners_words(tmp_path, monkeypatch, message):
    from tests.test_assistant_service import runtime

    rt = runtime(tmp_path)
    rt.topics = ConversationTopics(tmp_path / "topics.db")
    # The live-web invariant (a forecast question goes to research) is covered elsewhere; here the reading is checked.
    monkeypatch.setattr("app.assistant.needs_live_web", lambda text: None)
    routed = []

    def route(text, session=None):
        routed.append(text)
        if "about the GDP" in text:
            return RequestIntent(IntentKind.CONVERSATION, 1.0, text, response="read in its topic")
        if text.startswith("What is the GDP"):
            return RequestIntent(IntentKind.CONVERSATION, 1.0, text, response="first answer")
        return RequestIntent(IntentKind.ACTION, 0.7, text, True, False, True, classification_source="deterministic")

    monkeypatch.setattr(rt.intent_router, "route", route)
    rt.assistant.handle("What is the GDP growth forecast for India in 2026?")
    reply = rt.assistant.handle(message)
    year = str(date.today().year + 1)
    assert routed[-2] == message and routed[-1].startswith(f"Look at the latest and predict for {year}")
    assert reply.display_response == "read in its topic"
    assert rt.session.last_user_input == message
    topic = reply.response.metadata["topic"]
    assert topic["relation"] == "continue" and year in topic["query"] and topic["title"].startswith("GDP growth")
    assert [item["role"] for item in rt.topics.messages(topic["topic_id"])] == ["user", "assistant"] * 2


def test_a_follow_up_about_his_own_day_is_never_searched_for_the_words_of_his_own_sentence(tmp_path, monkeypatch):
    """Live 2026-12-09: "Which of those meetings is right before lunch?" was re-read as "..., about the I have 3
    meetings today: ..." and searched for the "today" in his own sentence; the reply was articles on stand-up meetings.
    A topic that is the owner telling about himself is read through for a search only when the follow-up itself needs
    one."""
    from tests.test_assistant_service import runtime

    rt = runtime(tmp_path)
    rt.topics = ConversationTopics(tmp_path / "topics.db")
    rt.research = SimpleNamespace(recall_verified=lambda text: None)   # the real "needs a look" gate runs
    searched = []
    monkeypatch.setattr(rt.assistant, "_research_in_background",
                        lambda text, **kw: searched.append(f"{text} | {kw.get('query', '')}") or "searching")
    monkeypatch.setattr(rt.assistant, "_researched", lambda text, *a, **kw: searched.append(text) or "searched")
    rt.assistant.handle("I have 3 meetings today: 9am standup, 11am design review, and a 2pm one-on-one with Sara.")
    for question in ("Which of those meetings is right before lunch?", "What time is my one-on-one?"):
        rt.assistant.handle(question)
        assert rt.session.last_intent.intent in {IntentKind.QUESTION, IntentKind.CONVERSATION}, question
    assert searched == []
    other = runtime(tmp_path / "trip")
    other.topics = ConversationTopics(tmp_path / "trip-topics.db")
    other.research = rt.research
    monkeypatch.setattr(other.assistant, "_research_in_background",
                        lambda text, **kw: searched.append(f"{text} | {kw.get('query', '')}") or "searching")
    other.assistant.handle("I'm planning a trip to Lisbon in May with my two kids.")
    other.assistant.handle("What's the weather there right now?")
    assert len(searched) == 1 and "Lisbon" in searched[0]   # a lookup it asks for itself still reads the topic


def test_someone_joining_the_plan_stays_in_the_plans_topic(tmp_path):
    """Live chat 2026-11-11: "my wife is coming too. How many of us now?" became a topic about the wife, the trip's
    history was set aside, and the answer was two instead of four."""
    store = ConversationTopics(tmp_path / "t.db")
    trip, count, joined = _talk(store, ["I'm planning a trip to Lisbon in May with my two kids.",
                                        "How many people are going on this trip, counting me?",
                                        "Actually, my wife is coming too. How many of us now?"])
    assert joined.relation == "continue" and joined.topic_id == trip.topic_id and not joined.set_aside
    other = ConversationTopics(tmp_path / "o.db")
    _plan, sister = _talk(other, ["Plan a dinner party for six on Saturday.", "My sister is joining us as well."])
    assert sister.relation == "continue"
    # A person named without joining anything is still their own subject.
    third = ConversationTopics(tmp_path / "p.db")
    _first, nurse = _talk(third, ["Plan a dinner party for six on Saturday.", "my brother Omar works as a nurse in Dubai"])
    assert nurse.relation == "other_person"


def test_calendar_and_arithmetic_questions_never_lean_on_the_previous_topic(tmp_path):
    """Live chat 2026-11-11: both questions were re-read as "…, about the exactly five words describing the ocean",
    and the first was sent to a web search for that text."""
    for message in ("What date will it be 45 days from today?", "What day of the week was 1 January 2000?",
                    "How many days are there from March 3, 2026 to July 19, 2026?", "What's 15% of 240?",
                    "what is 17*23 now?"):
        assert leans_on_topic(message) == "", message
    store = ConversationTopics(tmp_path / "t.db")
    decisions = _talk(store, ["Give me exactly five words describing the ocean, separated by commas, nothing else.",
                              "What date will it be 45 days from today?", "What day of the week was 1 January 2000?"])
    assert not any(decision.anchored for decision in decisions)
    # A message that really leans on its topic is still read through it.
    assert leans_on_topic("and for 2028?") and leans_on_topic("what about china?")


def test_a_refinement_stays_with_the_answer_it_refines(tmp_path):
    """Live 2026-11-12: "keep it under 50 dollars" after gift ideas became a new topic and the reply asked "What are
    we buying?"."""
    store = ConversationTopics(tmp_path / "t.db")
    first, ask, refine = _talk(store, ["my sister's birthday is on Saturday and she loves painting",
                                       "what should I get her?", "keep it under 50 dollars"])
    assert refine.relation == "continue" and refine.topic_id == first.topic_id and not refine.set_aside
    other = ConversationTopics(tmp_path / "o.db")
    _plan, cheaper = _talk(other, ["Find me a laptop for coding", "something cheaper"])
    assert cheaper.relation == "continue"


def test_a_short_reaction_stays_with_what_he_was_just_venting_about(tmp_path):
    """Live 2026-11-12: "idk maybe I should just quit" after two messages about a manager became a new topic (chat
    filler "idk" counted as a subject word), the manager talk was set aside, and the reply asked "Quit what?"."""
    store = ConversationTopics(tmp_path / "t.db")
    first, worst, quit_, nah = _talk(store, ["ugh my manager yelled at me in front of everyone today",
                                             "and the worst part is it wasn't even my fault",
                                             "idk maybe I should just quit",
                                             "nah I'm not actually quitting, just annoyed"])
    assert {worst.topic_id, quit_.topic_id, nah.topic_id} == {first.topic_id}
    assert not quit_.set_aside
    other = ConversationTopics(tmp_path / "o.db")
    _dog, piano = _talk(other, ["I'm thinking of getting a dog", "what's the best way to learn piano as an adult?"])
    assert piano.relation == "new_topic"


def test_a_hinglish_or_elliptical_follow_up_stays_with_what_it_follows(tmp_path):
    """Live 2026-11-12: "aur hindi mein?" ("and in Hindi?") after an Arabic translation became a new topic (Hindi
    function words counted as its subject), and was answered "Hindi mein baat karein?"."""
    store = ConversationTopics(tmp_path / "t.db")
    first, follow = _talk(store, ["translate 'good morning, how are you?' into Arabic", "aur hindi mein?"])
    assert follow.topic_id == first.topic_id and not follow.set_aside
    other = ConversationTopics(tmp_path / "o.db")
    code, change = _talk(other, ["write a python function that checks for a palindrome",
                                 "now make it ignore punctuation too"])
    assert change.topic_id == code.topic_id and change.relation == "continue"


#: The owner's 2026-12-08 conversation (its personal details made up), with the questions HAYAT asked in that
#: day's live run.
SRE_NIGHT = [
    ("am not at any job and maybe am learning to go for sre or ai infrastructure but i dont know how to start",
     "Here's the honest path: Linux, one cloud, containers. What's your current comfort level with Linux and command line?"),
    ("but i dont have that much time thats the problem and i need money coming in within a few weeks",
     "Then cash first. How much time per day can you realistically give? And do you have a laptop and internet right now?"),
    ("am in sample city and am new here and am from exampleshire and i have a car",
     "With a car in Sample City you have options. Do you already have any tech skills (even basic Python, Excel, anything)?"),
    ("i know linux python and ubuntu even",
     "Then skip the Linux basics. What Python have you done: web apps, data scripts, or something else?"),
]


def test_an_answer_to_what_hayat_asked_stays_in_its_conversation(tmp_path):
    store = ConversationTopics(tmp_path / "t.db")
    decisions = []
    for index, (text, reply) in enumerate(SRE_NIGHT):
        decision = store.decide("s", text, now=START + timedelta(minutes=2 * index))
        store.observe_reply(decision, reply, session_id="s", now=START + timedelta(minutes=2 * index, seconds=40))
        decisions.append(decision)
    assert [decision.relation for decision in decisions[1:]] == ["continue"] * 3
    assert len({decision.topic_id for decision in decisions}) == 1
    assert "answers what HAYAT just asked" in decisions[-1].reasons
    # Not every message after a question is its answer: a request about something else is still a new subject.
    pasta = store.decide("s", "give me a quick pasta recipe for dinner", now=START + timedelta(minutes=9))
    assert pasta.relation == "new_topic" and pasta.topic_id != decisions[0].topic_id


def test_without_a_question_from_hayat_new_words_are_judged_as_before(tmp_path):
    store = ConversationTopics(tmp_path / "t.db")
    first = store.decide("s", "Explain how a heat pump works in winter", now=START)
    store.observe_reply(first, "A heat pump moves heat; it does not make it.", session_id="s",
                        now=START + timedelta(seconds=30))
    later = store.decide("s", "i want to learn spanish this year", now=START + timedelta(minutes=2))
    assert later.relation == "new_topic"


def test_a_follow_up_that_leans_on_its_topic_is_still_read_through_it_after_a_question(tmp_path):
    store = ConversationTopics(tmp_path / "t.db")
    first = store.decide("s", "What is the GDP growth forecast for India in 2026?", now=START, today=TODAY)
    store.observe_reply(first, "About 6.5%. Do you want the 2027 forecast too?", session_id="s",
                        now=START + timedelta(seconds=30))
    follow = store.decide("s", "yes, and for 2028?", now=START + timedelta(minutes=1), today=TODAY)
    assert follow.relation == "continue" and follow.topic_id == first.topic_id
    assert "gdp" in follow.anchored.lower() and "answers what HAYAT just asked" not in follow.reasons


def test_the_word_after_a_person_is_a_name_only_when_it_is_written_like_one():
    """"Can you call my mum and tell her I'll be late?" showed "About your mum and: kept apart from facts about you" (on screen, 2026-12-24)."""
    from app.topics import _PERSON

    for text, name in (("Can you call my mum and tell her I'll be late?", None), ("tell my wife that I am late", None), ("my friend who lives in Rome", None), ("message my son when he lands", None), ("My brother Omar likes tea", "Omar"),
                       ("my cousin Lena and I", "Lena")):
        assert _PERSON.search(text)["name"] == name, text


# ------------------------------------------------------------------ two talks about the same thing

def _plans(kestrel, brisk, lower):
    return [f"I'm choosing between two phone plans: Kestrel is ${kestrel} a month for 50 GB, and Brisk is ${brisk} for 10 GB.", "how much does each one cost per GB?",
            f"ok and if Brisk drops to ${lower}, what's the difference per GB between them then?"]


def test_a_second_talk_about_the_same_thing_stays_with_itself(tmp_path):
    """The third message went back to the first talk, because "drops" and "difference" had been said there, and was worked out with its price (28 December 2026)."""
    store = ConversationTopics(tmp_path / "t.db")
    old = _talk(store, _plans("97.00", "9.70", "9.20"), session="first")
    new = _talk(store, _plans("64.50", "24.60", "16.70"), session="second", start=START + timedelta(minutes=20))
    assert len({one.topic_id for one in new}) == 1 and new[0].topic_id != old[0].topic_id
    assert [one.relation for one in new[1:]] == ["continue", "continue"]


def test_what_only_the_earlier_talk_is_about_still_leads_back(tmp_path):
    store = ConversationTopics(tmp_path / "t.db")
    old = _talk(store, ["How do I kill a stuck Python process on Windows?"], session="first")[0]
    here, back = _talk(store, ["How do I sort a list of names in Python?", "how do I kill that stuck Python process again?"], session="second", start=START + timedelta(minutes=10))
    assert here.topic_id != old.topic_id and back.topic_id == old.topic_id and back.relation == "return"


@pytest.mark.parametrize("before, text, rests", [
    ("Lucia, the locksmith, said she could come round.", "Can you write a short text to her confirming Friday at 9:00 am?", True),
    ("I'm flying to Lisbon on Thursday. The flight is at 19:35.", "oh wait, I misread the ticket, it's 20:45, not 19:35.", True),
    ("I'm flying to Lisbon on Thursday. The flight is at 19:35.", "sorry, scratch that: departure is actually 5:00 pm.", True),
    ("The flight is at 5 pm.", "I want to be at the airport two hours before it leaves, and the drive takes 55 minutes. What time should I leave?", True),
    ("ok so for the trip budget I have", "1601 pounds in total and I already spent 620 on flights and 900 on", True),
    ("1601 pounds in total and I already spent 620 on flights and 900 on", "the hotel. how much is left for food per day if the trip is 3 days?", True),
    ("can you add these up for me:", "18.28 for cheese, 15.35 for bread", True),
    ("Marta a 12 pommes et en mange 3.", "Et si j'en donne 22 ensuite ?", True),
    ("How do I sort a list?", "What did Frida Kahlo say about her painting?", False), ("How do I sort a list?", "Should I call my sister and ask her to come?", False),
    ("How do I sort a list?", "What is the tallest mountain in Peru?", False), ("How do I sort a list?", "Should I water the garden before it rains?", False),
    ("How do I sort a list?", "And you, how are you?", False), ("How do I sort a list?", "Wait times at Heathrow today?", False),
])
def test_only_the_talk_going_on_says_what_some_messages_mean(before, text, rests):
    assert rests_on_this_talk(text, before) is rests


def test_no_message_of_a_conversation_goes_to_another_one_with_the_same_words(tmp_path):
    """Conversations of one kind, one after the other: 41 of 159 messages went back to an earlier one, with its person, its time or its price (28 December 2026)."""
    from app.evaluation.exam import core

    core._registered()
    moment = START
    for family in [name for name, (area, _, _) in core.FAMILIES.items() if area == "conversation"]:
        store = ConversationTopics(tmp_path / f"{family}.db")
        for task in core.generate("dev", 2, seed=777, families=[family]):
            mine = set()
            for text in task.turns:
                decision = store.decide(task.id, text, now=moment, today=TODAY)
                store.observe_reply(decision, "Understood.", session_id=task.id, now=moment + timedelta(seconds=30))
                assert decision.relation != "return" or decision.topic_id in mine, (task.id, text, decision.title)
                mine.add(decision.topic_id)
                moment += timedelta(minutes=1)
            moment += timedelta(minutes=2)
