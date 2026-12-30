"""A text has the length somebody asked for: counted after it is written, and written once more when it is far off (app/asked_length.py)."""
from __future__ import annotations

import pytest

from app.agent.conversation import ConversationService
from app.agent.response_guidance import brief_guidance
from app.asked_length import wanted
from app.memory.database import MemoryDatabase
from app.models.base import ModelResponse
from app.response_constraints import word_constraint, word_count
from tests.test_conversation import RecordingModel


@pytest.mark.parametrize("said, least, most", [
    ("Write the opening of a ghost story set in a lighthouse, about 250 words.", 210, 300),
    ("Write a letter to my landlord about the heating, which has been broken for nine days. Firm but polite, about 180 words.", 151, 216),
    ("What were the main causes of the First World War? Explain it like a good history teacher, in about 400 words.", 336, 480),
    ("What is a black hole, in about 100 words?", 84, 120), ("Who was Ibn Battuta, and why should I read about him? About 250 words.", 210, 300),
    ("write me a 500-word essay on the french revolution", 420, 600),
    ("I need a product description, 80 to 100 words, for a wooden toy train", 76, 105),
    ("can you give me a summary of between 150 and 200 words?", 142, 210),
    ("Write at least 300 words about why bees matter.", 300, 480),
    ("My essay has 1,200 words, cut it to about 800 words.", 672, 960),
    ("make it longer, roughly 350 words", 294, 420),
    ("write a cover letter for the job of night porter, 200 words or so", 168, 240),
    ("Draft a blog post, ~400 words, on composting", 336, 480),
    ("Explica con palabras sencillas por qué flotan los barcos de hierro, en unas 200 palabras.", 168, 240),
    ("Écris une lettre à la mairie au sujet d'un lampadaire qui ne marche plus, environ 150 mots.", 126, 180),
    ("Erkläre einem Zehnjährigen, wie ein Flugzeug fliegt, in etwa 200 Wörtern.", 168, 240),
])
def test_a_request_for_a_text_says_how_long_it_should_be(said, least, most):
    length = wanted(said)
    assert (length.least, length.most) == (least, most)


@pytest.mark.parametrize("said", [
    "Teach me 50 words of Italian for the restaurant", "give me about 50 words that rhyme with light", "i need 100 words in spanish for my trip", "Give me 40 words starting with q",
    "I have to write a 500-word essay about Rome, any ideas?", "He was asked to write 500 words on the war; what should he mention?", "How do I write a 250-word abstract?",
    "Hemingway wrote about 500 words a day. What was his method?", "I read about 300 words a minute. Is that slow?", "How long is 500 words?", "how many pages is 800 words?",
    "Is 600 words enough for a speech of five minutes?", "My essay has about 1,200 words, is that too long?", "The report is about 400 words, please translate it.",
    "She wrote about 300 words and stopped. Why do writers get blocked?", "Write a haiku", "write about words and their history", "a 1,500-word article about tea, please",
])
def test_words_to_learn_a_speed_or_somebody_elses_text_are_no_length(said):
    assert wanted(said) is None


def test_a_limit_is_told_from_a_length():
    assert wanted("In at most 200 words: what is inflation?") is None
    assert word_constraint("Write to the council about the bin, 200 words max.").maximum == 200
    assert word_constraint("The form has a 300-word limit. Write my answer.").maximum == 300
    assert word_constraint("A speech of up to 1,200 words, please.").maximum == 1200
    assert word_constraint("Write about 250 words on tea.") is None


def words(count: int) -> str:
    return " ".join(f"word{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(count - 1)) + " end."


class Writer(RecordingModel):
    """Writes texts of the given lengths, one after the other."""

    def __init__(self, *counts, finish="stop"):
        super().__init__()
        self.counts, self.finish, self.room = list(counts), finish, []

    def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None):
        self.calls.append(list(messages))
        self.room.append(max_tokens)
        return ModelResponse(words(self.counts.pop(0)), "recorder", "recorder", finish_reason=self.finish)


def finished(tmp_path, question, first, model):
    memory = MemoryDatabase(tmp_path / "length.db")
    memory.initialize()
    chat = ConversationService(model, memory, "length")
    answer, _ = chat._finish(words(first), ModelResponse(words(first), "recorder", "recorder", finish_reason="stop"), question, [], model, set(), None)
    return answer


STORY = "Write the opening of a ghost story set in a lighthouse, about 250 words."


def test_a_text_that_is_far_off_is_written_once_more_with_its_count(tmp_path):
    model = Writer(262)
    assert word_count(finished(tmp_path, STORY, 327, model)) == 262
    assert len(model.calls) == 1
    told = model.calls[0][-1].content
    assert 'has 327 words; "about 250 words" was asked for' in told and "Leave out what matters least" in told
    model = Writer(240)
    assert word_count(finished(tmp_path, STORY, 150, model)) == 240
    assert "Say more where it helps the reader" in model.calls[0][-1].content and "invent no facts" in model.calls[0][-1].content


@pytest.mark.parametrize("there", [215, 250, 298])
def test_a_text_near_the_length_stays_as_it_is(tmp_path, there):
    model = Writer()
    assert word_count(finished(tmp_path, STORY, there, model)) == there and not model.calls


def test_a_second_text_that_is_no_nearer_or_breaks_off_is_not_taken(tmp_path):
    assert word_count(finished(tmp_path, STORY, 327, Writer(120))) == 327
    assert word_count(finished(tmp_path, STORY, 327, Writer(255, finish="length"))) == 327


def test_a_text_with_a_limit_is_shortened_whole(tmp_path):
    """The second version was allowed 256 word parts: every text with a limit above that broke off and was thrown away."""
    model = Writer(280)
    asked = "Write to the council about the bin, 300 words max."
    assert word_count(finished(tmp_path, asked, 390, model)) == 280
    assert model.room[0] >= 900 and "It has 390 words now" in model.calls[0][-1].content
    guidance = brief_guidance(asked)
    assert "at most 300 words" in guidance and "sign-off" not in guidance             # a letter keeps its greeting and its end
    assert "No heading, emoji or sign-off" in brief_guidance("Answer in under 20 words: why is the sky blue?")


@pytest.mark.parametrize("asked", [
    "Explain to a twelve-year-old how a vaccine works, in about 200 words.", "Explain how a vaccine works, in at most 200 words.", "Describe the French Revolution, 300 words or so, for a school magazine.",
    "What were the main causes of the First World War? Explain it like a good history teacher, in about 400 words.", "Explain how tides work, in three short paragraphs.",
    "Explain how a vaccine works, for a presentation, with an example.", "Explain how a mortgage works, in plain English, for somebody buying their first home.", "Tell me how a black hole forms, as if I were five.",
    "Explain photosynthesis to me, step by step, without jargon.", "Describe how bees make honey, on one page, for my daughter's class.", "Explain how inflation works, between 150 and 200 words, with two examples.",
    "Explain how a car engine works, in a fun way, with a comparison.", "Write a dialogue of about 200 words between a father and his daughter, who wants to give up her studies.",
    "Write a scene about two brothers, who have not met for ten years, in their late father's garage.", "Explain in depth how a refrigerator keeps things cold. I want to understand it, not just the names of the parts.",
    "Plan a running programme for somebody who has not run for ten years and wants to manage five kilometres.", "What happens in the body when we sleep? Give me the full picture, stage by stage.",
    "Explain how compound interest works, with an example over thirty years, for somebody who has never saved money.",
])
def test_how_something_is_to_be_told_is_no_topic_the_answer_has_to_cover(asked):
    """ "In about 200 words" was one, and no reply names it: it was asked for twice more, and three versions stood one below the other (29 December 2026)."""
    from app.answers import required_topics

    assert required_topics(asked) == []


@pytest.mark.parametrize("asked, parts", [
    ("Explain how a heat pump works and what it costs, in about 200 words.", 2), ("Tell me about the weather in Paris, in London, and in Rome.", 3), ("What do I need for a visa, for a passport and for a driving licence?", 3),
    ("Explain what inflation is, how it is measured, and who sets the interest rate.", 3), ("Write a letter to my landlord, and tell me what else I should do.", 2), ("Who was Ibn Battuta, and why should I read about him? About 250 words.", 2), ("Tell me about solar panels, heat pumps and insulation, with an example for each.", 3),
])
def test_the_things_somebody_asks_about_stay_topics(asked, parts):
    from app.answers import required_topics

    assert len(required_topics(asked)) == parts


def test_a_text_of_the_asked_length_is_not_continued(tmp_path):
    asked = "Explain to a twelve-year-old how a vaccine works, in about 200 words."
    model = Writer()
    assert word_count(finished(tmp_path, asked, 190, model)) == 190 and not model.calls
    model = Writer(205)
    said = finished(tmp_path, asked, 120, model)
    assert word_count(said) == 205 and len(model.calls) == 1 and "could not properly cover" not in said


@pytest.mark.parametrize("asked", [
    "What is the output for [3, 2, 6, 4, 8, 8, 9]? Give the whole output list in square brackets, like [4, 0, 7].",
    "What is the total revenue (quantity times unit price, summed) from orders of clocks placed by customers whose names start with a letter from A to M?\n\nWhen you are done, end your reply with exactly these two lines:\nANSWER: <your final answer only>\nCONFIDENCE: <0-100>",
    "Answer from your own knowledge, without any tools. Question: What is the atomic number of the chemical element morvanium?",
])
def test_brackets_and_the_end_that_was_asked_for_make_no_topics(asked):
    """Such replies ended "I could not properly cover: 9]? Give the whole output list", or "... When you are done"."""
    from app.answers import required_topics, without_closing_lines

    assert required_topics(without_closing_lines(asked)) == []
