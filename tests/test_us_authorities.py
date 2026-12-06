"""US tax and immigration research starts from US agencies only when the question is about the United States.

Before 2026-11-20 the pronoun "us" counted as the country ("help us understand income tax in Germany" had IRS pages
read first and the IRS listed as its agency) and "the U.S." never matched: a word boundary after the final dot needs
a letter after it. Both the official starting pages (app/research/us_authorities.py) and the tax agency picker
(app/research/tax_sources.py) use one test, names_united_states.
"""
import pytest

from app.research.tax_sources import authorities_for, names_united_states
from app.research.us_authorities import leads, sections

NOT_THE_COUNTRY = [
    "Can you help us understand how income tax works in Germany?",
    "Tell us the tax rules for freelancers in India",
    "Let us compare tax rates between France and Spain",
    "show us how VAT works in the UK",
    "what does it cost for us to file taxes in Canada",
    "How does federal income tax work in Canada?",
    "Explain German federal taxes",
    "tax systems in Latin America",
]
THE_COUNTRY = [
    "What are the US tax filing requirements for an H-1B worker?",
    "what is the income tax filing threshold in the U.S.",
    "what is the income tax filing threshold in the U.S",
    "do I need to file us taxes as a student",
    "income tax filing rules in the united states",
    "What is the IRS standard deduction for 2026?",
    "federal income tax brackets",
    "tax filing requirements in the USA",
    "do I owe taxes in the us?",
    "American income tax filing rules",
]


@pytest.mark.parametrize("question", NOT_THE_COUNTRY)
def test_the_pronoun_us_and_other_federations_are_not_the_united_states(question):
    assert not names_united_states(question)
    assert leads(question) == []
    assert "US" not in {row["code"] for row in authorities_for(question)}


@pytest.mark.parametrize("question", THE_COUNTRY)
def test_united_states_questions_start_from_the_irs(question):
    assert names_united_states(question)
    found = leads(question)
    assert found and found[0].domain == "www.irs.gov"
    assert "US" in {row["code"] for row in authorities_for(question)}


def test_shouted_text_is_read_by_its_words_not_its_capitals():
    assert not names_united_states("LET US KNOW THE TAX RULES IN SPAIN")
    assert names_united_states("US TAX RULES FOR STUDENTS")


@pytest.mark.parametrize("question", ["how do I opt out of social security tax in the US",
                                      "can I opt out of federal tax withholding", "OPT OUT OF TAX WITHHOLDING",
                                      "should I opt in to the state retirement plan"])
def test_opting_out_or_in_is_not_optional_practical_training(question):
    # Before 2026-11-20 a bare "opt" seeded twelve immigration pages for a tax question.
    assert not any(row.domain in {"www.uscis.gov", "www.dol.gov"} for row in leads(question))


@pytest.mark.parametrize("question", ["what is OPT for international students", "STEM OPT extension rules",
                                      "optional practical training eligibility", "can I work on opt after graduation"])
def test_optional_practical_training_is_still_recognised(question):
    assert any(row.domain == "www.uscis.gov" for row in leads(question))


def test_a_state_name_still_counts_for_its_own_tax_pages():
    assert [row.domain for row in leads("California tax filing requirements")][:2] == ["www.irs.gov", "www.ftb.ca.gov"]


def test_immigration_pathways_and_answer_sections_follow_the_same_rule():
    assert leads("H-1B and O-1 requirements")          # the named pathways are US programmes on their own
    assert leads("us immigration rules for students")
    assert sections("US tax obligations and immigration pathways for students")
    assert sections("help us with tax obligations and immigration pathways in Canada") == []
    assert leads("help us with tax obligations and immigration pathways in Canada") == []
