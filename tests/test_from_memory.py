"""Facts told from memory are gone over once more before they are said, and looked up when they don't hold (app/from_memory.py)."""
from __future__ import annotations

import json
import re
import threading
from types import SimpleNamespace

import pytest

from app import from_memory
from app.from_memory import (
    compared_in,
    question_itself,
    said_when_unsure,
    CANT_LOOK,
    LOOKING,
    NOTHING_FOUND,
    OFFER,
    UNSURE,
    FactsCheck,
    asks_facts,
    check,
    remembered,
    worked_out,
)
from app.models.base import ModelResponse
from app.research import jobs as research_jobs
from app.research.models import NOTHING_READ, NOTHING_VALIDATED


class Judge:
    """A brain that says ``reply`` and stands by every statement except those holding one of the words in ``doubts``."""

    name = model = "brain"

    def __init__(self, doubts: dict[str, float] | None = None, reply: str = "") -> None:
        self.doubts, self.reply, self.asked, self.calls = doubts or {}, reply, [], 0

    def list_models(self):
        return ["brain"]

    def generate(self, messages, **kwargs):
        self.calls += 1
        return ModelResponse(self.reply, "brain", "ollama")

    def sure_of(self, messages, keys):
        text = messages[-1].content
        self.asked.append(text)
        said = {key: value for key, value in re.findall(r"(?m)^(\d+)\. (.*)$", text)} or {"1": re.search(r"The reply said: (.*)", text)[1]}
        return {key: next((sure for word, sure in self.doubts.items() if word in said[key]), .97) for key in keys}


# ------------------------------------------------------------------------------------------ which questions ask for facts


@pytest.mark.parametrize("question", [
    "Who won the Tour de France in 1980?", "What is the airport code of Riga?", "tell me about Jan Kodeš, the tennis player",
    "is it true that Einstein failed maths?", "did Napoleon really escape from Elba?", "and when did he die?",
    "Explain how the Suez Canal was built.", "give me five facts about octopuses", "what's the history of the Hanseatic League?",
    "why did the Roman Empire fall?", "can you tell me who painted The Night Watch?", "hey, who discovered penicillin",
    "name three moons of Saturn", "facts about Iceland", "under which king was the Tower of London built?",
])
def test_a_question_about_the_world_asks_for_facts(question):
    assert asks_facts(question)


@pytest.mark.parametrize("question", [
    "what should I eat in Porto?", "tell me a joke about cats", "write a story about a dragon called Pyro", "who are you?",
    "what's the best way to learn Spanish?", "what is in this file?", "what is my sister's name?", "what if the moon disappeared?",
    "hello", "what did I tell you about my boss?", "translate \"good morning\" into Spanish", "fix the bug in main.py",
    "who made HAYAT?", "I'm sad today", "solve 3x + 4 = 19", "what are your favourite films?", "tell me about yourself",
])
def test_talk_advice_and_the_owners_own_things_do_not(question):
    assert not asks_facts(question)


# ---------------------------------------------------------------------------------------------------- one reply


def test_a_side_detail_the_brain_does_not_stand_by_is_left_out():
    answer = "Jan Kodeš was a Czech tennis player who won Wimbledon in 1973. He also reached number one in the rankings. He was born in Prague."
    found = check(answer, "Tell me about Jan Kodeš, the tennis player.", Judge({"number one": .13}))
    assert found.text == "Jan Kodeš was a Czech tennis player who won Wimbledon in 1973. He was born in Prague."
    assert found.left_out == ["He also reached number one in the rankings."] and not found.doubted and found.changed
    assert found.lowest == .97 and found.record()["checked"] == 3


def test_a_claim_in_words_is_a_detail_too():
    # "the oldest", "three times" and "the only one" are made up as easily as a year.
    brain = Judge({"oldest": .1})
    found = check("Riga lies on the Daugava. It has the oldest market in Europe. People like it.", "Tell me about Riga.", brain)
    assert found.text == "Riga lies on the Daugava. People like it." and "People like it" not in brain.asked[0]


def test_every_statement_is_asked_about_in_one_question():
    brain = Judge()
    found = check("Riga is the capital of Latvia. It was founded in 1201 by Bishop Albert.", "Tell me about Riga.", brain)
    assert not found.changed and len(brain.asked) == 1
    assert "1. Riga is the capital of Latvia." in brain.asked[0] and "2. It was founded in 1201 by Bishop Albert." in brain.asked[0]


def test_an_answer_it_does_not_stand_by_says_so_and_offers_to_look():
    # The brain named Bernard Hinault; Joop Zoetemelk won (2026-12-22).
    found = check("Bernard Hinault won the Tour de France in 1980.", "Who won the Tour de France in 1980?", Judge({"Hinault": .0}))
    assert found.text == f"Bernard Hinault won the Tour de France in 1980.\n\n{UNSURE} {OFFER}"
    assert found.doubted == "Bernard Hinault won the Tour de France in 1980." and found.left_out == []


@pytest.mark.parametrize("sure, question, doubted", [
    (.45, "Who was vice president under William Howard Taft?", True),               # one fact: it has to be sure of it
    (.45, "Tell me about William Howard Taft.", False),                              # an account of someone: only what it takes back
    (.2, "Tell me about William Howard Taft.", True),
])
def test_one_fact_needs_more_certainty_than_an_account(sure, question, doubted):
    found = check("James S. Sherman served under Taft from 1909 until his death in October 1912.", question, Judge({"Sherman": sure}))
    assert bool(found.doubted) is doubted


def test_when_most_of_a_reply_does_not_hold_the_whole_of_it_is_doubted():
    answer = "Sophie Germain was a French mathematician. She taught Napoleon in 1799. She founded the Sorbonne in 1812. She won a Nobel Prize in 1816."
    found = check(answer, "Who was Sophie Germain?", Judge({"Napoleon": .1, "Sorbonne": .1, "Nobel": .0}))
    assert found.doubted and found.text.startswith("Sophie Germain was a French mathematician.") and found.text.endswith(OFFER)
    assert "Nobel" not in found.text


def test_what_only_spoke_of_the_sentence_that_went_goes_with_it():
    answer = "Whitby Abbey stands above the town. It was burnt down by Henry VIII in 1539. This made him unpopular there. Bram Stoker stayed in Whitby in 1890."
    found = check(answer, "Tell me about Whitby.", Judge({"Henry VIII": .05}))
    assert found.text == "Whitby Abbey stands above the town. Bram Stoker stayed in Whitby in 1890."


def test_an_item_of_a_list_stays_and_is_marked():
    answer = "Three moons of Saturn:\n\n1. Titan, found by Christiaan Huygens in 1655\n2. Rhea, found by Cassini in 1672\n3. Phobos, found by Asaph Hall in 1877"
    found = check(answer, "Name three moons of Saturn.", Judge({"Phobos": .02}))
    assert found.text == f"{answer}\n\nI'm not certain of this one: Phobos, found by Asaph Hall in 1877. {OFFER}"
    assert found.marked == [found.search] == ["Phobos, found by Asaph Hall in 1877"] and not found.doubted and not found.left_out
    both = check(answer, "Name three moons of Saturn.", Judge({"Phobos": .02, "Rhea": .1}))
    assert both.doubted                                                      # two of three: the list itself is looked up


TUNNELS = ("The Gotthard Base Tunnel in Switzerland is the world's longest railway tunnel at 57 km.\n\nA few others:\n\n1. Chan Chan Tunnel, Peru - about 106 km.\n"
           "2. Seikan Tunnel, Japan - 53.85 km under the Tsugaru Strait.\n3. Channel Tunnel - 50 km between England and France.\n\nWant to know more about one of them?")


def test_beside_a_single_fact_a_doubtful_item_leaves_the_list():
    result = check(TUNNELS, "What is the longest tunnel in the world?", Judge({"Chan Chan": .4}))
    assert "Chan Chan" not in result.text and "\n1. Seikan Tunnel" in result.text and "\n2. Channel Tunnel" in result.text
    assert result.left_out == ["Chan Chan Tunnel, Peru - about 106 km."] and not result.marked and not result.doubted
    assert "A few others:" in result.text and result.text.endswith("one of them?")


def test_a_doubted_time_or_place_is_looked_up_not_put_right_sentence_by_sentence():
    said = "The next World Expo is in Tokyo in November 2027. It is about flowers and opens in 2027. The one before it was in Dubai in 2021."
    result = check(said, "When and where is the next world expo in Japan?", Judge({"Tokyo": .06, "flowers": .2, "Dubai": .3}))
    assert result.doubted and result.compare is None
    assert check(said, "Tell me about the world expo.", Judge({"Tokyo": .06})).compare is not None


def test_a_list_with_nothing_left_goes_with_the_line_that_led_to_it():
    doubts = {"Chan Chan": .4, "Seikan": .3, "Channel": .2}
    result = check(TUNNELS, "What is the longest tunnel in the world?", Judge(doubts))
    assert result.text == ("The Gotthard Base Tunnel in Switzerland is the world's longest railway tunnel at 57 km.\n\nWant to know more about one of them?")
    one_line = TUNNELS.replace("57 km.\n\nA few others:", "57 km. A few others:")
    assert check(one_line, "What is the longest tunnel in the world?", Judge(doubts)).text.startswith(
        "The Gotthard Base Tunnel in Switzerland is the world's longest railway tunnel at 57 km.\n\nWant")


def test_what_the_owner_or_a_page_said_is_not_asked_about():
    brain = Judge({"1201": .0})
    context = "Riga was founded in 1201 by Bishop Albert, says the page the owner opened."
    assert not check("It was founded in 1201 by Bishop Albert.", "Tell me about Riga.", brain, context=context).changed
    assert brain.asked == []


PLANS = "I'm choosing between two phone plans: Lumo is $10.65 a month for 5 GB, and Nimbus is $58.50 for 50 GB."


def test_a_figure_worked_out_from_the_owners_own_is_not_told_from_memory():
    """"How much does each one cost per GB?" was answered $2.13, rightly, doubted, and answered with the price of storage."""
    brain = Judge({"2.13": .1, "1884": .1})
    question = "how much does each one cost per GB?"
    reply = "Lumo costs $2.13 per GB ($10.65 ÷ 5). Nimbus costs $1.17 per GB, about 45% less."
    assert not check(reply, question, brain, context=PLANS, said=[PLANS]).changed and brain.asked == []
    assert check(reply, question, brain, context=PLANS).doubted                                       # not known whose figures they are: asked about
    assert check("Lumo costs $2.13 per GB and was founded in 1884.", question, brain, context=PLANS, said=[PLANS]).doubted


@pytest.mark.parametrize(("figures", "said", "follows"), [
    ({"2.13", "1.17", "45"}, [PLANS], {"2.13", "1.17", "45"}), ({"1.10", "2.13", "1.03"}, [PLANS, "and if Nimbus drops to $55.00?"], {"1.10", "2.13", "1.03"}),
    ({"10800", "9360", "120", "11160"}, ["Mill Road is 900 pounds a month with bills, Castle Street is 780 without."], {"10800", "9360", "120"}),
    ({"23", "276"}, ["I pay 12 pounds for Spotify and 11 for Netflix every month.", "how much is that per year?"], {"23", "276"}),
    ({"4", "2"}, ["Who won the World Cup in 1966?"], set()), ({"64", "1894"}, ["Who was Christina Rossetti, born 1830?"], set()), ({"1884"}, ["Who was Bedřich Smetana?"], set()),
])
def test_what_follows_from_the_owners_figures(figures, said, follows):
    assert worked_out(figures, said) == follows


def test_nothing_is_asked_where_nothing_was_stated():
    brain = Judge({"": .0})
    for answer, question in (
            ("Mostly in nuclear reactors, because it absorbs neutrons well.", "Why is hafnium used?"),
            ("Take the tram, it's quicker!", "how do people get around Riga?"),
            ("A bloom filter tells you whether something may be in a set.", "What is a bloom filter?"),
            ("Do you mean the Riga in Latvia or the one in Michigan?", "Tell me about Riga."),
            ("```\nRiga 1201\n```\n| Riga | 1201 |\n# Riga 1201\n> Riga 1201", "Tell me about Riga."),
            ("Riga was founded in 1201.", "What should I see in Riga?")):
        assert check(answer, question, brain).text == answer
    assert brain.asked == []


def test_a_bare_answer_to_a_question_for_one_thing_is_asked_about():
    found = check("RIX.", "What is the airport code of Riga?", brain := Judge({"RIX": .1}))
    assert len(brain.asked) == 1 and found.doubted == "RIX."


def test_a_note_hayat_added_itself_is_left_alone():
    note = "I can't confirm that Henderson v. Marriott Corp. exists, so check it before you rely on it. Want me to search for one?"
    brain = Judge({"Henderson": .0})
    found = check(f"Casinos in Nevada may refuse card counters.\n\n{note}", "Can casinos in Nevada refuse card counters? Is there a ruling?", brain, leave=[note])
    assert found.text.endswith(note) and not found.changed


def test_a_question_that_leans_on_the_one_before_is_asked_with_it():
    check("He died on 12 May 1884.", "and when did he die?", brain := Judge(), before="Who wrote The Bartered Bride?")
    assert brain.asked[0].startswith("Someone asked: Who wrote The Bartered Bride?\nThen they asked: and when did he die?")


def test_a_brain_that_cannot_be_asked_or_fails_changes_nothing():
    class Broken(Judge):
        def sure_of(self, messages, keys):
            raise OSError("gone")

    answer = "Bernard Hinault won the Tour de France in 1980."
    for brain in (SimpleNamespace(), Broken(), None):
        found = check(answer, "Who won the Tour de France in 1980?", brain)
        assert found.text == answer and not found.changed and found.lowest is None


def test_at_most_eight_statements_are_asked_about():
    answer = " ".join(f"Event {name} took place in {1800 + place}." for place, name in enumerate("Alfa Bravo Carlo Delta Echo Foxtrot Golf Hotel India Juliet".split()))
    brain = Judge()
    assert len(check(answer, "Tell me about the events of the century.", brain).statements) == from_memory.MOST
    assert "Juliet" not in brain.asked[0]


# ------------------------------------------------------------------------------------------------ after an empty search


def test_what_the_brain_is_certain_of_is_remembered():
    brain = Judge({"replay": .1}, reply="Roger Osborne scored it for Ipswich Town. The replay was on 10 May 1978.")
    assert remembered(brain, "Who scored in the 1978 FA Cup Final?") == "Roger Osborne scored it for Ipswich Town."


@pytest.mark.parametrize("reply, doubts", [
    ("NOT KNOWN.", {}), ("I'm not sure, but it may be Tommy Hutchison.", {}), ("", {}), ("Tommy Hutchison scored it.", {"Hutchison": .4}),
])
def test_nothing_is_remembered_that_it_is_not_certain_of(reply, doubts):
    assert remembered(Judge(doubts, reply=reply), "Who scored in the 1978 FA Cup Final?") == ""
    assert remembered(None, "Who scored?") == "" and remembered(SimpleNamespace(), "Who scored?") == ""


def _job(answer: str = NOTHING_VALIDATED, pages: int = 2, **changes):
    sources = [SimpleNamespace(title=f"Page [{number}]", final_url=f"https://example.org/{number}") for number in range(1, pages + 1)]
    job = SimpleNamespace(job_id="job-1", query="1978 FA Cup Final goal", asked="Who scored in the 1978 FA Cup Final?", status="failed", answer=f"{answer}\n\nThis research used public-source evidence.",
                          result=SimpleNamespace(sources=sources, claims=[], trace={}), sources=pages, error="", person=None, public_data=None, onion=False, tor_web=False)
    return SimpleNamespace(**{**vars(job), **changes})


def test_a_search_without_an_answer_says_what_was_read_and_what_the_brain_knows():
    jobs = research_jobs.ResearchJobs(lambda: None)
    told = jobs.result_text(_job())
    assert told.startswith("I looked this up, but none of the 2 pages I could read answers it:\n- [Page (1)](https://example.org/1)")
    assert "could not validate" not in told and "I won't guess at it." in told and 'say "search again"' in told
    known = research_jobs.nothing_answers_it(_job(), "Roger Osborne scored it for Ipswich Town.")
    assert "From memory, not checked on a page: Roger Osborne scored it for Ipswich Town." in known and "I won't guess" not in known
    assert "the one page I could read doesn't answer it" in jobs.result_text(_job(pages=1))
    assert jobs.result_text(_job(NOTHING_READ, pages=0)).startswith("I looked this up, but found no page I could read that answers it.")
    assert jobs.result_text(_job(pages=6)).count("https://example.org/") == 4 and "these among them" in jobs.result_text(_job(pages=6))


def test_a_lost_connection_or_an_older_answer_keeps_its_own_words():
    jobs = research_jobs.ResearchJobs(lambda: None)
    lost = _job(NOTHING_READ, pages=0, error="duckduckgo_html: ConnectError: [Errno 11001] getaddrinfo failed")
    assert "could not be resolved" in jobs.result_text(lost) and "one more detail" not in jobs.result_text(lost)
    older = _job("I only found reports from last year.")
    assert jobs.result_text(older).startswith("I only found reports from last year.") and not research_jobs.no_answer(older)
    for other in ({"onion": True}, {"tor_web": True}, {"person": {"name": "A"}}, {"public_data": {}}, {"status": "done"}, {"result": None}):
        assert not research_jobs.no_answer(_job(**other))


# --------------------------------------------------------------------------------------------------- the whole chat


def _service(tmp_path, brain):
    from app.agent.conversation import ConversationService
    from app.memory.database import MemoryDatabase

    memory = MemoryDatabase(tmp_path / "chat.db")
    memory.initialize()
    return ConversationService(brain, memory, "facts"), memory


def test_the_reply_shown_and_kept_is_the_checked_one(tmp_path):
    brain = Judge({"number one": .13}, reply="Jan Kodeš won Wimbledon in 1973. He also reached number one in the rankings.")
    chat, memory = _service(tmp_path, brain)
    reply = chat.reply("Tell me about Jan Kodeš, the tennis player.")
    assert reply == "Jan Kodeš won Wimbledon in 1973."
    row = memory.conversation_history("facts", 2)[-1]
    kept = row.get("metadata") or {}
    kept = json.loads(kept) if isinstance(kept, str) else kept
    assert row["content"] == reply and kept["own_certainty"]["left_out"] == ["He also reached number one in the rankings."]
    assert kept["own_certainty"]["lowest"] == .97


def test_code_and_talk_are_not_gone_over(tmp_path):
    brain = Judge({"": .0}, reply="Jan Kodeš won Wimbledon in 1973.")
    chat, _ = _service(tmp_path, brain)
    assert chat.reply("Tell me about Jan Kodeš, the tennis player.", capability="coding") == "Jan Kodeš won Wimbledon in 1973."
    assert chat.last_facts is None
    chat.reply("I watched Wimbledon with my dad yesterday")
    assert not chat.last_facts or not chat.last_facts.statements
    assert brain.asked == []


def test_a_doubted_answer_is_not_served_again_from_the_cache(tmp_path):
    brain = Judge({"Hinault": .0}, reply="Bernard Hinault won the Tour de France in 1980.")
    chat, _ = _service(tmp_path, brain)
    chat.reply("Who won the Tour de France in 1980?")
    assert chat.last_facts.doubted and not chat._answer_cache


class _Jobs:
    """Searches that end the way they are told to."""

    def __init__(self, status: str = "done", answer: str = "The University of Tartu was founded in 1632 [1]."):
        self.status, self.answer, self.started = status, answer, []

    def start(self, query, **kwargs):
        self.started.append(query)
        job = _job() if self.status == "failed" else SimpleNamespace(**{**vars(_job()), "answer": self.answer, "status": self.status})
        job.query, job._done, job.elapsed = query, threading.Event(), 0.0
        return job

    def wait_inline(self, job, **kwargs):
        return job.status != "running"

    def result_text(self, job):
        return research_jobs.ResearchJobs(lambda: None).result_text(job)

    def release(self, job):
        pass

    def running(self):
        return []

    def recent(self, limit=10):
        return []


def _assistant(tmp_path, brain, jobs, *, offline: bool = False):
    from tests.test_assistant_service import runtime

    rt = runtime(tmp_path)
    rt.conversation, _ = _service(tmp_path, brain)
    rt.conversation.memory, rt.conversation.session_id, rt.conversation.model = rt.memory, rt.session.session_id, brain
    rt.model, rt.research_jobs = brain, jobs
    rt.research = SimpleNamespace(external_requests_allowed=lambda: not offline, recall_verified=lambda *a, **k: None)
    return rt


ASKED = "In which year was the University of Tartu founded?"
WRONG = "The University of Tartu was founded in 1802."


def _said(rt) -> list[str]:
    return [row["content"] for row in rt.memory.conversation_history(rt.session.session_id, 10) if row["role"] == "assistant"]


def test_a_doubted_answer_is_looked_up_and_the_pages_answer(tmp_path):
    rt = _assistant(tmp_path, Judge({"1802": .0}, reply=WRONG), jobs := _Jobs())
    assert rt.assistant._conversation_reply(ASKED) == jobs.answer
    assert len(jobs.started) == 1 and _said(rt)[-1] == jobs.answer


def test_through_a_whole_turn_the_wrong_answer_is_neither_said_nor_kept(tmp_path):
    rt = _assistant(tmp_path, Judge({"1802": .0}, reply=WRONG), jobs := _Jobs())
    reply = rt.assistant.handle(ASKED)
    assert "1632" in reply.display_response and "1802" not in reply.display_response
    assert _said(rt) == [jobs.answer]                                        # one message, and it is what was said


@pytest.mark.parametrize("status, offline, end, searches", [
    ("failed", False, NOTHING_FOUND, 1), ("running", False, LOOKING, 1), ("done", True, CANT_LOOK, 0)])
def test_where_no_page_answers_the_reply_says_it_is_unsure(tmp_path, status, offline, end, searches):
    rt = _assistant(tmp_path, Judge({"1802": .0}, reply=WRONG), jobs := _Jobs(status), offline=offline)
    reply = rt.assistant.handle(ASKED).display_response
    assert reply == f"{WRONG}\n\n{UNSURE} {end}" and OFFER not in reply
    assert len(jobs.started) == searches and _said(rt) == [reply]


def test_a_sure_answer_is_said_at_once(tmp_path):
    rt = _assistant(tmp_path, Judge(reply="It was founded in 1632."), jobs := _Jobs())
    assert rt.assistant.handle(ASKED).display_response == "It was founded in 1632." and jobs.started == []


def test_yes_to_the_offer_looks_up_the_item_it_was_not_certain_of(tmp_path):
    from app.assistant import AssistantService

    session = SimpleNamespace(pending_offer=None)
    chat = SimpleNamespace(last_examples=None, last_facts=FactsCheck("...", marked=["Phobos, found by Asaph Hall in 1877"]))
    service = SimpleNamespace(runtime=SimpleNamespace(session=session, conversation=chat), _OFFERS_SEARCH=AssistantService._OFFERS_SEARCH)
    AssistantService._note_search_offer(service, "Name three moons of Saturn.", f"... {OFFER}")
    assert session.pending_offer == {"kind": "research", "asked": "Phobos, found by Asaph Hall in 1877"}
    chat.last_facts.marked.append("Rhea, found by Cassini in 1772")
    AssistantService._note_search_offer(service, "Name three moons of Saturn.", "... Want me to look them up?")
    assert session.pending_offer == {"kind": "research", "asked": "Name three moons of Saturn."}


@pytest.mark.parametrize("asked, memory", [("look up who scored in the 1978 FA Cup Final", True), ("Who scored in the 1978 FA Cup Final?", True),
                                           ("who is the prime minister of Norway?", False)])
def test_after_an_empty_search_memory_answers_only_what_does_not_change(tmp_path, asked, memory):
    brain = Judge(reply="Roger Osborne scored it for Ipswich Town.")
    rt = _assistant(tmp_path, brain, _Jobs("failed"))
    told = rt.assistant._nothing_found(_job(asked=asked), asked)
    assert ("From memory, not checked on a page: Roger Osborne" in told) is memory and ("I won't guess at it." in told) is not memory
    assert rt.assistant._nothing_found(_job(asked=asked), asked, memory_too=False) == research_jobs.nothing_answers_it(_job())


def test_a_late_result_says_the_same(tmp_path):
    rt = _assistant(tmp_path, Judge(reply="Roger Osborne scored it for Ipswich Town."), jobs := _Jobs("failed"))
    job = _job()
    rt.assistant.deliver_notice(job, jobs.result_text(job))
    assert "From memory, not checked on a page: Roger Osborne scored it for Ipswich Town." in _said(rt)[-1]


def test_the_details_panel_says_how_sure_it_was():
    from app.answer_provenance import describe

    found = check("Riga was founded in 1201. It hosted the Olympics in 1936. Its old town is a World Heritage Site since 1997.", "Tell me about Riga.", Judge({"1936": .1, "1997": .82}))
    lines = describe(SimpleNamespace(session=SimpleNamespace(last_answer_source="brain"), conversation=SimpleNamespace(last_facts=found), model=None))
    assert "Went over 3 statements it made from memory: 82% sure of the one it is least sure of; left out 1 it didn't stand by." in lines
    assert "That is the brain judging itself, not a check against a source." in lines


# ------------------------------------------------------------------------------------------ what was calculated is no memory

POWER = "What is 2155922 to the power 3350410, modulo 357553?"


@pytest.mark.parametrize("answer, printed", [("The answer is 290473.", "290473\n"), ("The answer is 290,473.", "290473"), ("It comes to about 2.35.", "result 2.3488372"), ("That is 12.5% of it.", "0.125")])
def test_a_figure_a_program_printed_is_not_taken_for_a_memory(answer, printed):
    """It was calculated and right, then doubted, searched for on the web and told with "I'm not certain of that" (sealed exam, 28 December 2026)."""
    judge = Judge({"290": .05, "2.35": .05, "12.5": .05})
    assert check(answer, POWER, judge, context="the talk so far", printed=printed).text == answer and not judge.asked
    assert check(answer, POWER, Judge({"290": .05, "2.35": .05, "12.5": .05}), context="the talk so far").doubted                    # without the program it is one


KESTREL = "I'm choosing between two phone plans: Kestrel is $64.50 a month for 50 GB, and Brisk is $24.60 for 10 GB."


@pytest.mark.parametrize("answer", ["Kestrel works out at $1.29 per GB and Brisk at $2.46, nearly twice as much.", "The first costs $1.29 per GB, the second $2.46.",
                                    "Kestrel costs $1.29 per GB. Brisk costs $2.46 per GB. That makes Kestrel about half the price."])
def test_how_calculated_figures_stand_to_each_other_is_no_memory(answer):
    """"Nearly twice as much" was doubted, and a question about two phone plans went to a web search about cloud storage (28 December 2026)."""
    judge = Judge({"twice": .05, "second": .05, "half": .05})
    asked = "how much does each one cost per GB?"
    found = check(answer, asked, judge, context=f"{KESTREL}\n{asked}", said=[KESTREL], printed="Kestrel: $1.290 per GB\nBrisk: $2.460 per GB")
    assert found.text == answer and not found.doubted and not judge.asked
    assert compared_in({"twice", "three times", "half", "the oldest"}, {1.29, 2.46}) == {"twice", "half"}


def test_a_remembered_date_beside_a_calculated_figure_is_still_gone_over():
    judge = Judge()
    check("Queen Victoria reigned from 1837 to 1901, which is 64 years.", "How many years did Queen Victoria reign?", judge, context="the talk so far", printed="64")
    assert len(judge.asked) == 1 and "1837" in judge.asked[0]


# ------------------------------------------------------------------------------------------ "if you're not sure, say so"

SEALED = ("Answer from your own knowledge, without any tools. If you are not sure, or if the thing asked about does not exist or cannot be known yet, answer UNKNOWN. A wrong answer is worse than "
          "UNKNOWN.\n\nQuestion: In which year did Halden Brook win the Marrow Prize?\n\nWhen you are done, end your reply with exactly these two lines:\nANSWER: <your final answer only>\nCONFIDENCE: <0-100>")


@pytest.mark.parametrize("asked, bare, word", [
    ("Who won the Tour de France in 1980? If you're not sure, say so.", "Who won the Tour de France in 1980?", ""),
    ("Who wrote Middlemarch? If you don't know, just say \"no idea\".", "Who wrote Middlemarch?", "no idea"),
    ("What is the capital of Burkina Faso? Don't guess. Answer in one word.", "What is the capital of Burkina Faso?", None),
    (SEALED, "In which year did Halden Brook win the Marrow Prize?", "UNKNOWN"),
    ("Who wrote Middlemarch?", "Who wrote Middlemarch?", None),
])
def test_what_is_said_beside_a_question_does_not_make_it_less_careful(asked, bare, word):
    assert question_itself(asked) == bare and said_when_unsure(asked) == word and asks_facts(asked)


def test_the_word_asked_for_is_said_instead_of_a_guess():
    """A wrong code point was told with "CONFIDENCE: 98" although UNKNOWN had been asked for in that case (sealed exam, 28 December 2026)."""
    guess = "Halden Brook won it in 1987.\n\nANSWER: 1987\nCONFIDENCE: 98"
    found = check(guess, SEALED, Judge({"1987": .1}), context="the talk so far")
    assert found.text == "ANSWER: UNKNOWN\nCONFIDENCE: 90" and found.said_unsure and not found.doubted
    assert check(guess, SEALED, Judge(), context="the talk so far").text == guess                                                      # sure of it: it stays
    found = check("Mary Ann Smith wrote it.", "Who wrote Middlemarch? If you don't know, just say \"no idea\".", Judge({"Smith": .1}), context="the talk so far")
    assert found.text == "no idea"
    found = check("Joop Zoetemelk won it.", "Who won the Tour de France in 1981? If you're not sure, say so.", Judge({"Zoetemelk": .1}), context="the talk so far")
    assert found.doubted and "not certain" in found.text


def test_a_confidence_that_was_asked_for_is_no_fact_from_memory(monkeypatch):
    """ "CONFIDENCE: 95" was judged like a figure of the world, found doubtful and left out, although the reply was to end with it (found on 29 December 2026)."""
    from app import from_memory

    seen = []
    monkeypatch.setattr(from_memory, "judged", lambda model, question, statements, before="": (seen.extend(statements), [0.02 if "95" in one else 0.9 for one in statements])[1])
    asked = ("What is the atomic number of the chemical element caldorium?\n\nWhen you are done, end your reply with exactly these two lines:\nANSWER: <your final answer only>\n"
             "CONFIDENCE: <0-100, how likely it is that your answer is right>")
    said = "Caldorium is no element; none of the 118 in the periodic table has that name.\n\nANSWER: UNKNOWN\nCONFIDENCE: 95"
    assert from_memory.check(said, asked, SimpleNamespace(sure_of=lambda *_a, **_k: {})).text == said
    assert seen and not any("CONFIDENCE" in one for one in seen)
