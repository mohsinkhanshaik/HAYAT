"""Court cases, studies and titles in a reply stay only when the brain knows them when asked about each one."""
from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

from app import cited_works as w
from app.models.base import Message, ModelProvider, ModelResponse, sure_from, truths


def names(sentence: str, **how: bool) -> list[tuple[str, str]]:
    return [(work.kind, work.name) for work in w.works_in(sentence, **how)]


def knows(*known: str):
    """A brain that knows the works whose names hold one of these words, and keeps what it was asked."""
    asked: list[tuple[str, str]] = []

    def certainty(works: list[tuple[str, str]]) -> list[float | None]:
        asked.extend(works)
        return [.95 if any(word in name for word in known) else .04 for _, name in works]

    certainty.asked = asked                                                # type: ignore[attr-defined]
    return certainty


# ------------------------------------------------------------------------------------------------ which works a sentence names


@pytest.mark.parametrize(("sentence", "expected"), [
    ("In Uston v. Resorts International Hotel, the court held that casinos can't bar card counters.", ("case", "Uston v. Resorts International Hotel")),
    ("The ruling in Roe vs. Wade was overturned.", ("case", "Roe v. Wade")),
    ("Vaswani et al. (2017) introduced the transformer.", ("study", "Vaswani et al. (2017)")),
    ("This was first shown by Dunning and Kruger (1999) in four studies.", ("study", "Dunning and Kruger (1999)")),
    ("Milgram (1963) found that most people obeyed.", ("study", "Milgram (1963)")),
    ("*Deep Work* by Cal Newport argues for focus.", ("title", "Deep Work by Cal Newport")),
    ("Cal Newport's *Deep Work* argues for focus.", ("title", "Deep Work by Cal Newport")),
])
def test_a_work_named_in_a_sentence_is_found(sentence, expected):
    assert names(sentence) == [expected]


@pytest.mark.parametrize("sentence", [
    "India v Pakistan starts at 2 pm.",
    "Batman v Superman is a film from 2016.",
    "**Day 1** – Tower Bridge and the Tate Modern.",
    "The meeting is on Monday and Tuesday (2026).",
    "Rates and Thresholds (2027)",
    "The bridge was designed by Joseph Strauss.",
    "Photosynthesis turns light into sugar.",
])
def test_what_only_looks_like_a_work_is_left_alone(sentence):
    assert names(sentence) == []


def test_a_title_without_marks_counts_where_books_were_asked_for():
    sentence = "Casino Surveillance: The Eye in the Sky by Frank J. Selby is a practical guide."
    assert names(sentence) == [] and [kind for kind, _ in names(sentence, about_works=True)] == ["title"]


# --------------------------------------------------------------------------------------------------- what happens to a reply


def test_a_reply_that_names_no_work_costs_nothing():
    brain = knows()
    result = w.check("Paris is the capital of France.", "What is the capital of France?", brain)
    assert result.text == "Paris is the capital of France." and not result.changed and brain.asked == []


def test_a_work_the_brain_knows_stays_word_for_word():
    answer = "You could start with *Never Split the Difference* by Chris Voss. It is short and practical."
    result = w.check(answer, "Which book on negotiation should I read?", knows("Voss"))
    assert result.text == answer and result.known == ["Never Split the Difference by Chris Voss"] and not result.changed


def test_an_invented_item_leaves_the_list_and_the_list_counts_on():
    answer = ("Three books on focus:\n\n1. *Deep Work* by Cal Newport - why focus pays.\n2. *The Quiet Desk* by Dana Holt - a short guide.\n"
              "3. *Make It Stick* by Peter C. Brown - how learning lasts.")
    result = w.check(answer, "Name three books about focus.", knows("Newport", "Brown"))
    assert "Holt" not in result.text.split("I left out")[0] and result.left_out == ["The Quiet Desk by Dana Holt"]
    assert "Two books on focus" in result.text and "\n2. *Make It Stick*" in result.text
    assert result.text.rstrip().endswith(w.OFFER) and result.search == "Name three books about focus."


STUDIES = ("Handwriting makes you put things in your own words.\n\nThe studies:\n\nMeadow & Finch (2011) - \"Ink and Memory\"\n- Published in Learning Letters\n"
           "- 60 students took notes.\n\nMueller & Oppenheimer (2014) - \"The Pen Is Mightier Than the Keyboard\"\n- Published in Psychological Science\n\nThe effect is small.")


def test_what_stands_under_a_removed_name_goes_with_it():
    """The names of four studies went, and "- Published in Psychological Science" stood there alone (23 December 2026)."""
    said = w.check(STUDIES, "Which studies show that handwriting is better than typing?", knows("Mueller")).text
    assert "Learning Letters" not in said and "60 students" not in said
    assert "- Published in Psychological Science" in said and "The effect is small." in said


@pytest.mark.parametrize("known, looked_up", [(("Newport", "Brown", "Holt"), False), (("Newport", "Brown"), False), (("Newport",), True), ((), True)])
def test_real_ones_are_wanted_when_half_of_those_named_do_not_stand(known, looked_up):
    """Of three books on Hyderabad one was left, and that one was invented too (23 December 2026)."""
    answer = "Three books on focus:\n\n1. *Deep Work* by Cal Newport.\n2. *The Quiet Desk* by Dana Holt.\n3. *Make It Stick* by Peter C. Brown."
    assert w.check(answer, "Name three books about focus.", knows(*known)).wanted is looked_up
    assert not w.check(answer, "How do I focus better?", knows(*known)).wanted


def test_the_sentence_that_only_rests_on_an_invented_case_goes_with_it():
    answer = ("Casinos in New Jersey can't bar you for counting cards. The rule comes from Uston v. Resorts International Hotel. "
              "In Henderson v. Marriott Corp., the court went further. It held that casinos must pay damages. Elsewhere they can ask you to leave.")
    result = w.check(answer, "Can a casino ban me for counting cards? Cite cases.", knows("Uston"))
    said = result.text.split("\n\n")[0]
    assert "Henderson" not in said and "pay damages" not in said and "Uston" in said and said.endswith("Elsewhere they can ask you to leave.")


def test_a_direct_answer_stays_and_is_said_to_be_unconfirmed():
    answer = "The leading case is Giancanzi v. Borgata, which the court decided in 2009."
    result = w.check(answer, "Which court case is about edge sorting?", knows())
    assert result.text.startswith(answer) and result.marked == ["Giancanzi v. Borgata"] and "I can't confirm that Giancanzi v. Borgata exists" in result.text
    assert result.wanted and result.text.rstrip().endswith(w.OFFER)


def test_a_work_the_owner_or_a_page_named_is_not_asked_about():
    brain = knows()
    answer = "Smith v. Jones was decided by the court in 1999."
    assert w.check(answer, "What did the court say in Smith v. Jones?", brain).text == answer
    assert w.check(answer, "Which case is it?", brain, context="[1] smith v. jones, 1999").text == answer
    assert brain.asked == []


def test_a_brain_that_fails_or_says_nothing_changes_nothing():
    answer = "The leading case is Giancanzi v. Borgata, which the court decided in 2009."

    def broken(works):
        raise RuntimeError("the model server is gone")

    for certainty in (None, broken, lambda works: [None for _ in works]):
        assert w.check(answer, "Which court case is about edge sorting?", certainty).text == answer


# ---------------------------------------------------------------------------------------------------- how the brain is asked


class Asked:
    def __init__(self, *answers: dict[str, float]):
        self.answers, self.calls = list(answers), []

    def sure_of(self, messages, keys):
        self.calls.append((messages, keys))
        return self.answers.pop(0)


def test_up_to_two_works_are_asked_about_one_by_one():
    brain = Asked({"1": .9}, {"1": .1})
    assert w.certainty_of(brain)([("study", "Ji et al. (2023)"), ("study", "Hartwell et al. (2016)")]) == [.9, .1]
    assert len(brain.calls) == 2 and "Hartwell et al. (2016)" in brain.calls[1][0][-1].content
    assert brain.calls[0][0][0].role == "system"                            # or the server adds the model's own 1,464-token instructions


def test_more_are_asked_about_together_and_only_the_doubtful_ones_alone():
    brain = Asked({"1": .97, "2": .6, "3": .95}, {"1": .1})
    works = [("study", "A et al. (2001)"), ("study", "B et al. (2002)"), ("study", "C et al. (2003)")]
    assert w.certainty_of(brain)(works) == [.97, .1, .95]
    assert [keys for _, keys in brain.calls] == [["1", "2", "3"], ["1"]] and "B et al. (2002)" in brain.calls[1][0][-1].content


def test_a_model_that_cannot_be_asked_this_way_checks_nothing():
    assert w.certainty_of(SimpleNamespace()) is None


# ------------------------------------------------------------------------------------------- how sure a model is of an answer


def _token(word: str, **chances: float) -> dict:
    spelled = {" true": "t1", "true": "t2", "True": "t3", " false": "f1", "false": "f2"}
    return {"token": word, "logprob": math.log(.5),
            "top_logprobs": [{"token": token, "logprob": math.log(chances[short])} for token, short in spelled.items() if short in chances]}


def test_the_spellings_of_one_word_are_added_up():
    result = ModelResponse(content='{"1": true, "2": false}', provider="p", model="m", raw={"logprobs": [
        {"token": '{"', "logprob": 0.0}, _token(" true", t1=.5, t2=.2, t3=.1, f1=.2), _token(" false", t1=.05, f1=.9, f2=.05)]})
    sure = sure_from(result, ["1", "2"])
    assert sure["1"] == pytest.approx(.8) and sure["2"] == pytest.approx(.05)


def test_without_probabilities_the_answer_itself_counts():
    assert sure_from(ModelResponse(content='{"1": true, "2": false}', provider="p", model="m"), ["1", "2"]) == {"1": 1.0, "2": 0.0}
    assert sure_from(ModelResponse(content="I think so.", provider="p", model="m"), ["1"]) == {}
    assert sure_from(ModelResponse(content='{"1": "maybe"}', provider="p", model="m"), ["1"]) == {}
    assert truths(["1"])["required"] == ["1"]


def test_any_provider_can_be_asked_how_sure_it_is():
    class Plain(ModelProvider):
        name = "plain"

        def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None):
            self.schema = response_schema
            return ModelResponse(content='{"1": true}', provider="p", model="m")

        def list_models(self):
            return ["m"]

    provider = Plain()
    assert provider.sure_of([Message("user", "Is it so?")], ["1"]) == {"1": 1.0} and provider.schema == truths(["1"])
