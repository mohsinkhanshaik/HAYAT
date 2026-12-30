"""A reply comes in the language it was asked for in (app/asked_language.py)."""
from __future__ import annotations

import pytest

from app.agent.conversation import ConversationService
from app.asked_language import is_in, wanted
from app.memory.database import MemoryDatabase
from app.models.base import ModelResponse
from tests.test_conversation import RecordingModel

ARABIC = ("تحدث الفصول لأن محور الأرض مائل. عندما يميل نصف الأرض نحو الشمس يكون الصيف فيه، وعندما يبتعد عنها يأتي الشتاء. "
          "لذلك تختلف مدة النهار ودرجة الحرارة على مدار السنة، فتكون الأيام طويلة ودافئة في الصيف وقصيرة وباردة في الشتاء، وبينهما الربيع والخريف. وعندما يكون الصيف في الشمال يكون الشتاء في الجنوب.")
ENGLISH = ("Seasons exist because the axis of the Earth is tilted. When one half leans towards the Sun it has summer, and when it leans away it has winter. That is why days are long and warm in one "
           "part of the year and short and cold in another, with spring and autumn between them, and why it is winter in the south while it is summer in the north.")
GERMAN = "Die Jahreszeiten gibt es, weil die Achse der Erde schief steht. Neigt sich eine Hälfte zur Sonne, ist dort Sommer, und neigt sie sich weg, ist Winter."


@pytest.mark.parametrize("said, code", [
    ("Explain in simple words why we have seasons. Answer in Arabic only.", "ar"), ("why do leaves fall? reply in german please", "de"), ("What is a black hole? In Urdu only.", "ur"),
    ("Tell me about tea, only in Hindi", "hi"), ("Respond briefly in Telugu: how do I boil rice?", "te"),
])
def test_the_language_of_one_reply_is_read_from_the_request(said, code):
    assert wanted(said) == code


@pytest.mark.parametrize("said", [
    "How do I say good morning in Swahili?", "My customer only answers in French. What should I write to him?", "How do I reply in Spanish to this mail?", "Translate this into Arabic: good morning", "What is the capital of Arabia?",
    "I want to learn to write in Hindi",
])
def test_other_talk_about_languages_asks_for_no_language(said):
    assert wanted(said) == ""


def test_what_language_a_reply_is_in():
    assert is_in(ARABIC, "ar") and not is_in(ENGLISH, "ar") and not is_in(ARABIC, "en") and is_in(ARABIC, "ur")      # the same letters: in doubt it is
    assert not is_in(ENGLISH, "de") and is_in(GERMAN, "de") and is_in("OK.", "ar")
    assert is_in(ARABIC + "\n\n```python\nprint('seasons and more seasons and even more seasons of the year')\nprint('nothing but Latin letters in this block of code')\n```", "ar")


class Speaker(RecordingModel):
    def __init__(self, *replies):
        super().__init__()
        self.replies = list(replies)

    def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None):
        self.calls.append(list(messages))
        return ModelResponse(self.replies.pop(0), "recorder", "recorder", finish_reason="stop")


@pytest.mark.parametrize("second, kept", [(ARABIC, ARABIC), (ENGLISH, ENGLISH)])
def test_a_reply_in_the_wrong_language_is_written_once_more(tmp_path, second, kept):
    memory = MemoryDatabase(tmp_path / "language.db")
    memory.initialize()
    model = Speaker(second)
    chat = ConversationService(model, memory, "language")
    asked = "Why do we have seasons? Answer in Arabic only."
    answer, _ = chat._finish(ENGLISH, ModelResponse(ENGLISH, "recorder", "recorder", finish_reason="stop"), asked, [], model, set(), None)
    assert answer == kept and len(model.calls) == 1 and "asked for in Arabic" in model.calls[0][-1].content
    model = Speaker()
    assert chat._finish(ARABIC, ModelResponse(ARABIC, "recorder", "recorder", finish_reason="stop"), asked, [], model, set(), None)[0] == ARABIC and not model.calls
