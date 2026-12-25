"""An account told from memory is compared with pages and put right (app/research/details.py).

"Tell me about Jan Kodeš, the tennis player." gave him the French Open of 1973 and 1974 and the first place of the ranking on 22 December 2026.
Leaving out what the brain doubts takes true sentences too, and it was sure of some of the false ones: the pages say which is which.
"""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from app.from_memory import OFFER, UNSURE, check
from app.research import details as d
from app.research import jobs as research_jobs
from app.research.quick_fact import Page
from tests.test_from_memory import Judge, _assistant, _Jobs, _said
from tests.test_quick_fact import Brain
from tests.test_quick_fact import look as look

QUESTION = "Tell me about Jan Kodeš, the tennis player."
OPENING = "Jan Kodeš is a former tennis player from Prague."
REPLY = f"{OPENING} He won the French Open in 1973 and 1974. He was the world number one in 1973. He also won Wimbledon in 1973."
HALL = ("Jan Kodes | Hall of Fame", """Jan Kodes is a former tennis player from Prague who won three major singles titles.
He won the French Open in 1970 and 1971, beating Zeljko Franulovic and Ilie Nastase.
In 1973 he won Wimbledon, beating Alex Metreveli in the final.
The museum sells rackets and is closed on Mondays.
His best place in the ranking was number five in September 1973.""")
CLUB = ("Jan Kodes, a champion", """Jan Kodes won the French Open twice, in 1970 and 1971, and Wimbledon in 1973.
He later led the tennis association of his country and ran the Prague tournament for years.""")
PAGES = {"https://hall.example/jan-kodes": HALL, "https://club.example/jan-kodes": CLUB}
RULES = [(("kodeš",), url, title) for url, (title, _) in PAGES.items()]
RIGHT = ("1. Jan Kodeš is a former tennis player from Prague [1].\n2. He won the French Open in 1970 and 1971 [1][2].\n"
         "3. He was number five in the ranking in 1973 [1].\n4. He also won Wimbledon in 1973 [1][2].")


def told(reply: str = REPLY, question: str = QUESTION, **doubts: float):
    """The account as the self-check hands it over."""
    return check(reply, question, Judge({key.replace("_", " "): sure for key, sure in ({"1974": .2, "number one": .4, "also won": .9} | doubts).items()})).compare


# ---------------------------------------------------------------------------------------------- what goes to the pages
def test_an_account_the_brain_is_not_sure_of_in_places_goes_to_the_pages():
    found = told()
    assert found.subject == "Jan Kodeš, the tennis player" and found.sentences[0] == OPENING and len(found.sentences) == 4
    assert found.sure == (.97, .2, .4, .9) and found.others == ()


def test_what_the_brain_is_nearly_certain_of_stays_out_of_the_comparison():
    found = told(also_won=.97)
    assert len(found.sentences) == 3 and found.others == ("He also won Wimbledon in 1973.",)
    assert found.rebuilt({1: "He won the French Open in 1970 and 1971 [1]."}).endswith("He also won Wimbledon in 1973.")


def test_a_doubtful_sentence_too_many_does_not_come_back():
    """Five are compared at most; the sixth was left out of the reply and returned with the corrected one."""
    more = " ".join(f"He won {event} in 19{year}." for event, year in (("Prague", 65), ("Madrid", 66), ("Cologne", 67), ("Vienna", 68), ("Rome", 69)))
    doubts = {"Prague in": .1, "Madrid": .2, "Cologne": .3, "Vienna": .35, "Rome": .45}
    found = check(f"{OPENING} {more}", QUESTION, Judge(doubts)).compare
    assert len(found.sentences) == 5 and not any("Rome" in sentence for sentence in (*found.sentences, *found.others))
    assert "Rome" not in found.rebuilt({}) and "Vienna" in found.rebuilt({})


@pytest.mark.parametrize("question, doubts, compared", [
    (QUESTION, {}, False), (QUESTION, {"1974": .59}, True), (QUESTION, {"1974": .89}, True), (QUESTION, {"1974": .91}, False), ("Which titles did Jan Kodeš win?", {"1974": .1}, True),
    ("Who won the French Open in 1973?", {"1974": .1}, False)])
def test_a_sure_account_and_a_question_for_one_fact_do_not(question, doubts, compared):
    assert (check(REPLY, question, Judge(doubts)).compare is not None) is compared


def test_a_list_keeps_its_items_and_its_note():
    checked = check("Three champions of those years:\n- Jan Kodeš, Wimbledon 1973\n- John Newcombe, Wimbledon 1974\n- Ken Rosewall, Wimbledon 1972", "Tell me about the Wimbledon champions of the 1970s.",
                    Judge({"1972": .1, "1974": .4}))
    assert checked.compare is None and checked.marked


def test_the_account_is_put_together_again_from_its_own_lines():
    found = told(f"{OPENING}\n\nHe won the French Open in 1973 and 1974. That made him famous.\n\nHe also won Wimbledon in 1973.")
    assert found.rebuilt({}) == f"{OPENING}\n\nHe won the French Open in 1973 and 1974. That made him famous.\n\nHe also won Wimbledon in 1973."
    assert found.rebuilt({1: "He won the French Open in 1970 and 1971 [1]."}) == (
        f"{OPENING}\n\nHe won the French Open in 1970 and 1971 [1]. That made him famous.\n\nHe also won Wimbledon in 1973.")
    assert "famous" not in found.rebuilt({1: ""})                                             # it only spoke of the sentence that went


@pytest.mark.parametrize("question, subject", [
    (QUESTION, "Jan Kodeš, the tennis player"), ("Who was Emmy Noether?", "Emmy Noether"), ("What is the Antikythera mechanism?", "Antikythera mechanism"),
    ("What was the Hanseatic League?", "Hanseatic League"), ("hey HAYAT, tell me about the island of Gotland", "island of Gotland"),
])
def test_the_subject_is_searched_without_the_words_of_the_question(question, subject):
    assert d.subject_of(question) == subject


def test_the_second_search_takes_words_of_the_sentences_and_no_figures():
    first, second = d._searches("Jan Kodeš", told().sentences)
    assert first == "Jan Kodeš" and second.startswith("Jan Kodeš ") and "French" in second and "Wimbledon" in second
    assert not any(letter.isdigit() for letter in second)


def test_the_lines_that_speak_of_the_sentences_are_shown_and_the_rest_is_not():
    lines = d.lines_for(HALL[1], HALL[0], "Jan Kodeš", told().sentences[1:])
    assert lines[0].startswith("Jan Kodes is a former") and any("1970 and 1971" in line for line in lines) and any("number five" in line for line in lines)
    assert not any("museum" in line for line in lines) and "…" in lines


def test_a_new_sentence_does_not_say_what_another_one_says():
    """Plovdiv was the European Capital of Culture twice in one reply (22 December 2026)."""
    others = ["Plovdiv was the European Capital of Culture in 2019, which led to a wave of restoration.", "It is Bulgaria's second-largest city."]
    old, new = "The economy has a growing tech sector.", "Plovdiv grew as an industrial city and served as European Capital of Culture 2019 [2]."
    assert d.said_already(new, old, others, "city of Plovdiv") == "European Capital of Culture"
    assert d.said_already(new, "It was the European Capital of Culture once.", others, "city of Plovdiv") == ""            # its own subject
    assert d.said_already("It was the European Capital of Culture for a year [2].", old, others, "city of Plovdiv") == ""  # nothing said twice but a name
    assert d.said_already("The Old Town has houses of the 19th century [2].", old, others, "city of Plovdiv") == ""


def test_what_stays_of_the_reply_is_shown_and_not_told_again():
    brain = Brain("1. Plovdiv grew as an industrial city and was the European Capital of Culture in 2019 [1].", "1. Plovdiv grew as an industrial city [1].")
    page = Page(SimpleNamespace(title="Plovdiv", final_url="https://plovdiv.example"), ["Plovdiv grew as an industrial city and was the European Capital of Culture in 2019."])
    stays = ("Plovdiv was the European Capital of Culture in 2019.",)
    said, problems = d.compared(brain, "Tell me about Plovdiv.", ["The economy of Plovdiv has a growing tech sector."], [page], date(2026, 12, 22), others=stays)
    asked = brain.asked[0][0][1].content
    assert "The rest of the reply" in asked and stays[0] in asked and asked.index(stays[0]) < asked.index("Sentences to check")
    assert said == {0: "Plovdiv grew as an industrial city [1]."} and "in another sentence already" in problems[0]


# ---------------------------------------------------------------------------------------------- the sentences as the pages have them
def _pages() -> list[Page]:
    return [Page(SimpleNamespace(title=title, final_url=url), text.splitlines()) for url, (title, text) in PAGES.items()]


def _compared(*answers):
    brain = Brain(*answers)
    return *d.compared(brain, QUESTION, told().sentences, _pages(), date(2026, 12, 22)), brain


def test_each_sentence_comes_back_as_the_pages_have_it():
    said, problems, brain = _compared(RIGHT)
    assert said[1] == "He won the French Open in 1970 and 1971 [1][2]." and said[2] == "He was number five in the ranking in 1973 [1]." and problems == [] and len(brain.asked) == 1


def test_a_sentence_with_something_no_page_has_is_written_once_more():
    said, problems, brain = _compared(RIGHT.replace("1970 and 1971 [1][2]", "1970 and 1974 [1][2]"), "2. He won the French Open in 1970 [1].")
    assert said[1] == "He won the French Open in 1970 [1]." and len(problems) == 1 and "1974" in problems[0]
    again, options = brain.asked[1]
    assert [message.role for message in again] == ["system", "user", "assistant", "user"] and "Sentence 2" in again[-1].content and "1974" in again[-1].content
    assert options["max_tokens"] < brain.asked[0][1]["max_tokens"]


def test_a_sentence_that_stays_wrong_is_not_taken():
    said, problems, brain = _compared(RIGHT.replace("1970 and 1971 [1][2]", "1970 and 1974 [1][2]"), "2. He won the French Open in 1974 [1].")
    assert said[1] == "" and said[2] and len(problems) == 2 and len(brain.asked) == 2


class Editor(Brain):
    """Says which of its own sentences give to one thing what the pages say of another."""

    def __init__(self, *answers, wrong):
        super().__init__(*answers)
        self.wrong, self.checked = wrong, []

    def sure_of(self, messages, keys):
        self.checked.append((messages, keys))
        said = dict(line.split(". ", 1) for line in messages[-2].content.splitlines())
        return {key: .1 if self.wrong in said[key] else .98 for key in keys}


JOINED = RIGHT.replace("4. He also won Wimbledon in 1973 [1][2].", "4. He also won Wimbledon in September 1973 [1].")


def test_a_sentence_that_joins_two_things_the_pages_tell_apart_is_written_once_more():
    brain = Editor(JOINED, "4. He also won Wimbledon in 1973 [1].", wrong="Wimbledon in September")
    said, problems = d.compared(brain, QUESTION, told().sentences, _pages(), date(2026, 12, 22))
    assert said[3] == "He also won Wimbledon in 1973 [1]." and said[1] and len(problems) == 1 and "another person" in problems[0]
    assert [keys for _, keys in brain.checked] == [["1", "2", "3", "4"], ["4"]]
    assert [message.role for message in brain.asked[1][0]] == ["system", "user", "assistant", "user", "assistant", "user"]     # one conversation that only grows


def test_a_sentence_that_joins_them_again_is_not_taken():
    brain = Editor(JOINED, "4. He won Wimbledon in September 1973 [1].", wrong="Wimbledon in September")
    said, problems = d.compared(brain, QUESTION, told().sentences, _pages(), date(2026, 12, 22))
    assert said[3] == "" and said[1] and said[2] and len(problems) == 2 and len(brain.asked) == 2


def test_half_a_span_of_years_goes():
    """"Sophie Germain (–1831)" was left when no page had the year of birth (22 December 2026)."""
    page = Page(SimpleNamespace(title="Sophie Germain", final_url="https://a.example"), ["Sophie Germain was a French mathematician who died in 1831."])
    old = "Sophie Germain (1776–1831) was a French mathematician."
    said, _ = d.compared(Brain("1. Sophie Germain (–1831) was a French mathematician [1]."), "Who was Sophie Germain?", [old], [page], date(2026, 12, 22))
    assert said == {0: "Sophie Germain was a French mathematician [1]."}
    series = Page(SimpleNamespace(title="The Simpsons", final_url="https://a.example"), ["The Simpsons (1989–) is an American animated series."])
    said, _ = d.compared(Brain("1. The Simpsons (1989–) is an animated series [1]."), "What is The Simpsons?", ["The Simpsons (1989–) is a series."], [series], date(2026, 12, 22))
    assert said == {0: "The Simpsons (1989–) is an animated series [1]."}


def test_what_no_page_has_is_said_to_be_missing():
    said, _, brain = _compared(RIGHT.replace("3. He was number five in the ranking in 1973 [1].", "3. NOT THERE"))
    assert said[2] == "" and len(brain.asked) == 1


# ---------------------------------------------------------------------------------------------- as a search
def test_the_whole_reply_comes_back_with_its_sources_and_is_known_afterwards(look):
    manager = look(PAGES, RULES, RIGHT)
    result = manager.research("Jan Kodeš, the tennis player", _told=told())
    text, _, sources = result.answer.partition("\n\nSources\n")
    assert text == ("Jan Kodeš is a former tennis player from Prague [1]. He won the French Open in 1970 and 1971 [1][2]. He was number five in the ranking in 1973 [1]. "
                    "He also won Wimbledon in 1973 [1][2].")
    assert "hall.example" in sources and "club.example" in sources and result.complete and result.stop_reason == "compared_with_pages"
    assert result.trace["compared"]["now"]["1"].startswith("He won the French Open in 1970") and result.trace["compared"]["sure"] == [.97, .2, .4, .9]
    assert manager.knowledge.answered_before("Jan Kodeš, the tennis player")["content"] == result.answer


def test_a_sentence_no_page_has_stays_only_when_the_brain_is_sure_of_it(look):
    lines = RIGHT.splitlines()
    result = look(PAGES, RULES, "\n".join([lines[0], lines[1], "3. NOT THERE", "4. NOT THERE"])).research("Jan Kodeš, the tennis player", _told=told())
    text = result.answer.split("\n\nSources")[0]
    assert "number one" not in text and text.endswith("He also won Wimbledon in 1973.")


def test_the_opening_stays_when_no_page_has_it_unless_it_was_doubted(look):
    answer = RIGHT.replace("1. Jan Kodeš is a former tennis player from Prague [1].", "1. NOT THERE")
    kept = look(PAGES, RULES, answer).research("Jan Kodeš, the tennis player", _told=told(from_Prague=.4))
    assert kept.complete and kept.answer.startswith(OPENING) and "1970 and 1971 [1][2]" in kept.answer
    doubted = look(PAGES, RULES, answer).research("Jan Kodeš, the tennis player", _told=told(from_Prague=.1))
    assert not doubted.complete and doubted.answer == ""


@pytest.mark.parametrize("pages, rules, answer", [(PAGES, [], RIGHT), (PAGES, RULES, "1. NOT THERE\n2. NOT THERE\n3. NOT THERE\n4. NOT THERE"), (PAGES, RULES, "I can't help with that.")])
def test_without_pages_that_have_it_there_is_no_answer(look, pages, rules, answer):
    result = look(pages, rules, answer).research("Jan Kodeš, the tennis player", _told=told())
    assert not result.complete and result.answer == ""


def test_a_job_that_compares_says_only_the_reply_and_never_comes_late(look):
    late, manager = [], look(PAGES, RULES, RIGHT)
    jobs = research_jobs.ResearchJobs(lambda: manager, deliver=lambda job, text: late.append(text))
    job = jobs.start("Jan Kodeš, the tennis player", asked=QUESTION, told=told())
    assert job._done.wait(10) and job.status == "done" and job.answer.startswith("Jan Kodeš is a former tennis player from Prague [1].")
    jobs.release(job)
    assert late == [] and "told" not in job.to_dict()


# ---------------------------------------------------------------------------------------------- in the chat
class Compares(_Jobs):
    def __init__(self, status: str = "done", answer: str = "Jan Kodeš is a former tennis player from Prague [1]. He won the French Open in 1970 and 1971 [1][2]."):
        super().__init__(status, answer)
        self.given, self.cancelled = [], []

    def start(self, query, **kwargs):
        self.given.append(kwargs)
        return super().start(query, **kwargs)

    def cancel(self, job_id):
        self.cancelled.append(job_id)


DOUBTS = {"1974": .2, "number one": .4}


def test_the_reply_put_right_is_what_is_said_and_kept(tmp_path):
    rt = _assistant(tmp_path, Judge(DOUBTS, reply=REPLY), jobs := Compares())
    assert rt.assistant.handle(QUESTION).display_response == jobs.answer
    assert jobs.started == ["Jan Kodeš, the tennis player"] and jobs.given[0]["told"].sentences[0] == OPENING and jobs.given[0]["level"] == "normal"
    assert _said(rt) == [jobs.answer]


@pytest.mark.parametrize("status", ["running", "failed"])
def test_where_the_pages_do_not_settle_it_the_doubtful_sentences_are_left_out(tmp_path, status):
    rt = _assistant(tmp_path, Judge(DOUBTS, reply=REPLY), jobs := Compares(status))
    reply = rt.assistant.handle(QUESTION).display_response
    assert reply == f"{OPENING} He also won Wimbledon in 1973." and len(jobs.started) == 1
    assert jobs.cancelled == (["job-1"] if status == "running" else [])                         # nothing comes along later


def test_a_doubted_account_is_not_searched_for_twice(tmp_path):
    rt = _assistant(tmp_path, Judge({"former tennis player": .1}, reply=REPLY), jobs := Compares("failed"))
    reply = rt.assistant.handle(QUESTION).display_response
    assert len(jobs.started) == 1 and UNSURE in reply and OFFER not in reply


@pytest.mark.parametrize("speed, sure, searches", [("deep", .8, 1), ("auto", .8, 0), ("auto", .5, 1), ("medium", .5, 1), ("deep", .95, 0)])
def test_the_deep_setting_compares_sooner(tmp_path, speed, sure, searches):
    rt = _assistant(tmp_path, Judge({"1974": sure}, reply=REPLY), jobs := Compares())
    rt.modes.set_reasoning(speed)
    rt.assistant.handle(QUESTION)
    assert len(jobs.started) == searches


def test_offline_nothing_is_searched(tmp_path):
    rt = _assistant(tmp_path, Judge(DOUBTS, reply=REPLY), jobs := Compares(), offline=True)
    assert rt.assistant.handle(QUESTION).display_response == f"{OPENING} He also won Wimbledon in 1973." and jobs.started == []


def test_fast_and_spoken_replies_do_not_wait_for_pages(tmp_path):
    rt = _assistant(tmp_path, Judge(DOUBTS, reply=REPLY), jobs := Compares())
    rt.modes.set_reasoning("fast")
    assert "1974" not in rt.assistant.handle(QUESTION).display_response and jobs.started == []
