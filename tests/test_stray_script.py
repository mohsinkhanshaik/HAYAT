"""Letters of another alphabet that slip into a reply are put right, and those that belong there stay (22 December 2026)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.stray_script import repaired, slips

FRENCH = ("Une étude menée au sein des ménages pendant les saisons de grippe 2017-2023 a révélé que 8 pour cent des personnes测试结果 positives à la grippe n'avaient pas de symptômes. "
          "Les vaccins sont mis à jour chaque année.")
PAGE = "A household study found that 8 percent of people who tested positive for flu had no symptoms. Vaccines are updated every year. The language of this page is English."
ASKED = "Translate it into french"


class Brain:
    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def generate(self, messages, **options):
        self.asked.append(messages[-1].content)
        return SimpleNamespace(content=self.replies.pop(0))


def test_the_sentence_is_written_again_and_the_rest_is_untouched():
    better = "Une étude menée au sein des ménages pendant les saisons de grippe 2017-2023 a révélé que 8 pour cent des personnes testées positives à la grippe n'avaient pas de symptômes."
    brain = Brain(better)
    assert repaired(FRENCH, ASKED, brain, material=PAGE) == better + " Les vaccins sont mis à jour chaque année."
    assert len(brain.asked) == 1 and brain.asked[0].startswith("Une étude") and "vaccins" not in brain.asked[0]


@pytest.mark.parametrize("brain", [None, Brain("Une étude测试 a révélé."), Brain("Oui."), Brain("")])
def test_when_that_fails_the_letters_are_taken_out(brain):
    said = repaired(FRENCH, ASKED, brain, material=PAGE)
    assert "8 pour cent des personnes positives à la grippe" in said and said.endswith("chaque année.")


@pytest.mark.parametrize("reply, seen", [
    ("The word for cat is 猫 (māo), and it is one of the first characters many learners meet at school in Beijing.", "how do you say cat in Chinese?"),
    ("The port at the far end of the Trans-Siberian Railway is Vladivostok (Владивосток), which is home to the Pacific Fleet.", "where does the railway end?"),
    ("The lookout tower is named «Останкино» and is one of the tallest free-standing structures in all of Europe today.", "tallest towers in Europe"),
    ("The sum of the angles is π and the ratio Δ is about 0.5 in this case, so the area of the figure is easy to find.", "what is the area?"),
    ("La tienda se llama 猫 y vende café, según la página que me has enviado, que es bastante corta por cierto.", "¿qué dice la página de 猫?"),
    ("It is a short reply 猫.", "hello"),
    ("```python\nname = '猫'\n```\nThis prints the value of the variable, once, and then the program ends without an error message.", "print a variable"),
])
def test_letters_that_belong_there_stay(reply, seen):
    assert repaired(reply, seen, Brain()) == reply


def test_a_reply_in_two_alphabets_is_not_a_slip():
    both = "Привет means hello and пока means bye. До свидания is the formal way to say goodbye, and спасибо means thanks."
    assert slips(both, "say hello politely") == []


def test_a_reply_in_another_alphabet_can_have_a_slip_too():
    said = "یہ صفحہ فلو کے بارے میں ہے اور بتاتا ہے کہ ہر سال ویکسین لگوانا测试 بہتر ہے۔ علامات میں بخار اور کھانسی شامل ہیں اور آرام کرنا چاہیے۔"
    assert "测试" not in repaired(said, "اس صفحے کا خلاصہ بتاؤ", None) and "ویکسین لگوانا بہتر ہے" in repaired(said, "اس صفحے کا خلاصہ بتاؤ", None)


def test_a_name_that_stands_on_the_page_stays():
    said = "La tienda se llama 猫 y vende café, según la página que me has enviado, que es bastante corta por cierto."
    assert repaired(said, "¿qué dice la página?", None, material="猫 · café · Madrid") == said
    assert "猫" not in repaired(said, "¿qué dice la página?", None, material="café · Madrid")
