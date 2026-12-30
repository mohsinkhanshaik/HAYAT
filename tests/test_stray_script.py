"""Letters of another alphabet that slip into a reply are put right, and those that belong there stay (22 December 2026)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.stray_script import put_right, repaired, slips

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


@pytest.mark.parametrize("written, right", [
    ("చిన్న చర్మం కాలినప్పుడు ఇంట్లోనే సులభంగా \u099aికిత్సించడానికి మూడు దశలు", "చిన్న చర్మం కాలినప్పుడు ఇంట్లోనే సులభంగా చికిత్సించడానికి మూడు దశలు"),      # a Bengali cha
    ("సూర్యకాంతి చంద్రుని ఒక వైపు మాత్రమే ప్ర\u0915\u093eశిస్తుంది.", "సూర్యకాంతి చంద్రుని ఒక వైపు మాత్రమే ప్రకాశిస్తుంది."),                                 # ka and its vowel from Hindi
    ("రికార్డులు మరియు కాగ\u09c1ళ్ళు, సం\u0927్యా", "రికార్డులు మరియు కాగుళ్ళు, సంధ్యా"),
    ("यह \u0995िताब बहुत अच्छी है।", "यह किताब बहुत अच्छी है।"),                                                                                     # the other way: a Bengali ka in a Hindi word
])
def test_a_letter_from_a_neighbouring_indian_script_is_brought_back_without_the_brain(written, right):
    assert put_right(written) == right
    assert repaired(written + " " + right, "tell me", None).startswith(right)


@pytest.mark.parametrize("said", [
    "హిందీలో 'नमस्ते' అంటారు, తెలుగులో 'నమస్కారం' అంటారు.", "पानी, পানি, నీరు, ನೀರು", "The word is नमस्ते.", "ధర 100 रुपये. చాలు।", "தமிழ் \u0916",
])
def test_words_of_two_scripts_side_by_side_stay(said):
    assert put_right(said) == said


def test_a_sound_the_other_script_has_no_letter_for_stays_for_the_brain():
    assert put_right("தமிழ\u0916ம்") == "தமிழ\u0916ம்"                        # Tamil has no kha


def test_a_request_that_only_names_the_language_of_the_reply_does_not_protect_a_slip():
    said = "گاڑی کی مارکیٹ ویلیو معلوم کرنے کے لیے مختلف ذرائع سے قیمتوں کا موازنہ کریں اور اسی حالت والی دیگر گاڑیوں سے对比 کریں۔"
    better = "گاڑی کی مارکیٹ ویلیو معلوم کرنے کے لیے مختلف ذرائع سے قیمتوں کا موازنہ کریں اور اسی حالت والی دیگر گاڑیوں سے مقابلہ کریں۔"
    assert repaired(said, "What should I look at before I buy a used car? Answer in Urdu only.", Brain(better)) == better
    lesson = "In Telugu, water is నీరు, and people say it with a long first vowel, a little like the English word near without its last letter."
    assert repaired(lesson, "how do you say water in Telugu?", Brain()) == lesson
