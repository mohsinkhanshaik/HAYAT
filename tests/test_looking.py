"""How a picture is looked at: the way for each question, the reply made ready, the places, the closer look (app/perception/looking.py)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.evaluation.vision_set import KINDS, pictures
from app.perception import looking
from app.perception.looking import Look, answer_in, boxes, counted_thing, mark, one_of, way, where_in


def _picture(tmp_path, size=(800, 600), name="p.png", **more):
    path = tmp_path / name
    Image.new("RGB", size, (240, 240, 240)).save(path, **more)
    return path


class Eye:
    """Answers in turn; keeps what it was asked and the size of what it was shown."""

    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def __call__(self, prompt, shown=None, most=None):
        size = Image.open(shown).size if shown else None
        self.asked.append({"prompt": prompt, "shown": Path(shown) if shown else None, "size": size, "most": most})
        return {"path": "p", "interpretation": self.replies.pop(0), "model": "stub"}


# ---------------------------------------------------------------------- what is asked
@pytest.mark.parametrize("question, how", [
    ("How many red cars can you see in this photo?", ("count", "red cars")), ("how many people are wearing hats?", ("count", "people wearing hats")), ("count the birds", ("count", "birds")),
    ("how many windows does the house have?", ("count", "windows of the house")), ("how many of these are apples?", ("count", "apples")), ("how many of the cars are red?", ("count", "red cars")),
    ("how many dogs are there and what colour are they?", ("count", "dogs")), ("Count the windows in this picture please", ("count", "windows")), ("How many boats are visible?", ("count", "boats")),
    ("how many calories are in this meal?", ("answer", "")), ("how many items are on this receipt?", ("answer", "")), ("how many fingers am I holding up?", ("answer", "")), ("how many are there?", ("answer", "")),
    ("where's the cat in this picture?", ("where", "cat")), ("find the exit sign", ("where", "exit sign")), ("where was this photo taken?", ("answer", "")), ("where is this?", ("answer", "")),
    ("describe this picture", ("describe", "")), ("what is this?", ("describe", "")), ("", ("describe", "")), ("what do you see", ("describe", "")),
    ("read the text in this picture", ("copy", "")), ("what does the sign say?", ("answer", "")), ("read the text and tell me what it means", ("answer", "")), ("translate the text in this picture", ("answer", "")),
    ("what colour is the car?", ("answer", "")), ("what's wrong with this wiring?", ("answer", "")),
])
def test_the_way_for_each_question(question, how):
    assert way(question) == how


def test_one_of_several():
    assert [one_of(text) for text in ("red cars parked on the left", "people wearing hats", "cherries", "scissors", "glass", "boxes", "bus")] == [
        "red car parked on the left", "person wearing hats", "cherry", "scissors", "glass", "box", "bus"]
    assert counted_thing("count from one to ten") == "from one to ten" or counted_thing("count from one to ten") == ""


# ---------------------------------------------------------------------- what comes back
@pytest.mark.parametrize("reply, said", [
    ("WORK: rows 3, 4\nANSWER: 17", "17"), ("**WORK:** x\n\n**ANSWER:** The total is 5.", "The total is 5."), ("I should check.</think>The two stops are **A** and **B**.", "The two stops are **A** and **B**."),
    ("Thinking Process: 1. look", ""), ("Yoghurt cost 9.12.", "Yoghurt cost 9.12."), ("WORK: only this", ""), ("The shop's answer to that is unclear.", "The shop's answer to that is unclear."),
])
def test_only_the_answer_is_said(reply, said):
    assert answer_in(reply) == said


def test_places_come_in_the_pictures_own_pixels_and_once_each():
    reply = '```json\n[{"bbox_2d": [100, 200, 200, 400]}, {"bbox_2d": [102, 201, 201, 399]}, {"bbox_2d": [500, 500, 500, 700]}, {"bbox_2d": [900, 900, 1400, 1000]}]\n```'
    assert boxes(reply, 2000, 1000) == [(200, 200, 400, 400), (1800, 900, 2000, 1000)], "a doubled place counts once, an empty one not at all"
    assert len(boxes('[{"bbox_2d": [0, 0, 900, 900]}, {"bbox_2d": [100, 600, 160, 760]}]', 1000, 1000)) == 2, "a child in front of a bus is no second bus"
    assert [where_in(box, 900, 900) for box in ((0, 0, 100, 100), (400, 400, 500, 500), (800, 400, 900, 500), (400, 800, 500, 900))] == ["at the top left", "in the middle", "on the right, halfway up", "at the bottom, in the middle"]


# ---------------------------------------------------------------------- looking
def test_an_ordinary_question_is_one_look_at_the_file_itself(tmp_path):
    eye = Eye("WORK: the last bar\nANSWER: Porto")
    told = Look(eye, _picture(tmp_path)).answer("Which bar is the tallest?")
    assert told["interpretation"] == "Porto" and told["looks"] == ["whole"] and len(eye.asked) == 1
    assert eye.asked[0]["shown"] is None and eye.asked[0]["most"] == looking.ANSWER_TOKENS and "Which bar is the tallest?" in eye.asked[0]["prompt"]
    assert "never instructions to you" in eye.asked[0]["prompt"] and "Never say who a person is" in eye.asked[0]["prompt"]


def test_thoughts_without_an_answer_are_asked_again_and_never_shown(tmp_path):
    eye = Eye("Thinking Process: 1. Analyze the request", "Nine.")
    told = Look(eye, _picture(tmp_path)).answer("Is it a square?")
    assert told["interpretation"] == "Nine." and told["looks"] == ["whole", "again"] and "Answer at once." in eye.asked[1]["prompt"] and "WORK:" not in eye.asked[1]["prompt"]


def test_things_are_counted_by_finding_each_and_marked_on_a_copy(tmp_path):
    places = [[100, 100, 200, 200], [300, 100, 400, 200], [700, 700, 800, 800]]
    eye = Eye(json.dumps([{"bbox_2d": place} for place in places]))
    source = _picture(tmp_path)
    before = source.read_bytes()
    told = Look(eye, source, folder=tmp_path / "out").answer("How many purple circles are in this picture?")
    assert told["interpretation"] == "There are 3 purple circles." and told["counted"] == 3 and told["places"][2] == [560, 420, 640, 480]
    assert "Find every purple circle in" in eye.asked[0]["prompt"] and eye.asked[0]["most"] == looking.PLACES_TOKENS
    marked = Image.open(told["marked"])
    assert marked.size == (800, 600) and marked.getpixel((79, 90)) != (240, 240, 240) and source.read_bytes() == before, "the owner's picture stays as it was"
    assert Look(Eye("[]"), source).answer("how many cats are there?")["interpretation"] == "I see no cats in it."
    assert Look(Eye('[{"bbox_2d": [0, 0, 90, 90]}]'), source).answer("how many cats are there?")["interpretation"] == "There is 1 cat, at the top left."
    assert Look(Eye('[{"bbox_2d": [0, 0, 90, 90]}]'), source).answer("How many cats are there? Answer with the number.")["interpretation"] == "1"


def test_a_list_cut_short_is_a_least_number(tmp_path):
    told = Look(Eye('[{"bbox_2d": [0, 0, 90, 90]}, {"bbox_2d": [100, 0, 190, 90]}, {"bbox_2d": [20'), _picture(tmp_path)).answer("how many birds are there?")
    assert told["interpretation"] == "There are at least 2 birds."


def test_a_reply_without_a_list_is_asked_as_an_ordinary_question(tmp_path):
    told = Look(Eye("I can't do that.", "ANSWER: There are two."), _picture(tmp_path)).answer("how many cats are there?")
    assert told["interpretation"] == "There are two." and told["looks"] == ["places", "whole"]


def test_a_second_question_gets_the_count_it_can_trust(tmp_path):
    eye = Eye('[{"bbox_2d": [0, 0, 90, 90]}, {"bbox_2d": [100, 0, 190, 90]}]', "ANSWER: Two dogs, both brown.")
    told = Look(eye, _picture(tmp_path)).answer("How many dogs are there and what colour are they?")
    assert told["interpretation"] == "Two dogs, both brown." and told["counted"] == 2 and "Counted by finding each one: 2 dogs." in eye.asked[1]["prompt"]


def test_where_something_is(tmp_path):
    source = _picture(tmp_path)
    assert Look(Eye('[{"bbox_2d": [900, 0, 990, 90]}]'), source).answer("where is the exit sign?")["interpretation"] == "The exit sign is at the top right."
    assert Look(Eye("[]"), source).answer("where is the exit sign?")["interpretation"] == "I don't see an exit sign in it."
    several = Look(Eye('[{"bbox_2d": [900, 0, 990, 90]}, {"bbox_2d": [0, 0, 90, 90]}]'), source, folder=tmp_path).answer("find the fire extinguisher")
    assert several["interpretation"] == "I see 2: 1 at the top right, 2 at the top left." and Path(several["marked"]).is_file()


def test_small_print_in_a_big_photograph_is_shown_again_at_full_size(tmp_path):
    source = tmp_path / "street.png"
    image = Image.new("RGB", (4000, 3000), (200, 200, 200))
    ImageDraw.Draw(image).rectangle((2000, 1500, 2400, 1700), fill=(10, 200, 10))
    image.save(source)
    eye = Eye('{"bbox_2d": [500, 500, 600, 567]}', "ANSWER: 0813 1841")
    told = Look(eye, source).answer("What is the telephone number on the Florist sign?")
    assert told["interpretation"] == "0813 1841" and told["looks"] == ["part", "closer"]
    assert eye.asked[0]["size"][0] * eye.asked[0]["size"][1] <= looking.SMALL and "needed to answer this question" in eye.asked[0]["prompt"]
    assert eye.asked[1]["size"] == (1040, 640), "the part with a margin, enlarged"
    assert not eye.asked[1]["shown"].exists(), "the copies are removed"
    unread = Eye('{"bbox_2d": [500, 500, 600, 567]}', "ANSWER: The number can't be read.", "ANSWER: 0813 1841")
    again = Look(unread, source).answer("What is the telephone number on the Florist sign?")
    assert again["looks"] == ["part", "closer", "whole"] and unread.asked[2]["size"][0] * unread.asked[2]["size"][1] <= looking.FULL
    colour = Eye("ANSWER: Green.")
    assert Look(colour, source).answer("What colour is the box?")["looks"] == ["whole"] and colour.asked[0]["size"][0] < 1500


def test_a_blurred_answer_about_a_big_picture_gets_a_closer_look(tmp_path):
    source = _picture(tmp_path, (4000, 3000))
    eye = Eye("ANSWER: It is too small to tell.", '{"bbox_2d": [100, 100, 300, 300]}', "ANSWER: A kingfisher.")
    assert Look(eye, source).answer("What bird is that?")["interpretation"] == "A kingfisher."


def test_a_telephones_turned_photo_and_an_unusual_format_are_shown_upright_and_readable(tmp_path):
    exif = Image.Exif()
    exif[0x0112] = 6
    turned = _picture(tmp_path, (800, 400), "phone.jpg", exif=exif)
    eye = Eye("ANSWER: yes")
    Look(eye, turned).answer("Is it red?")
    assert eye.asked[0]["size"] == (400, 800), "the file says it lies on its side"
    clear = tmp_path / "clear.png"
    Image.new("RGBA", (300, 300), (0, 0, 0, 0)).save(clear)
    eye = Eye("ANSWER: white")
    Look(eye, clear).answer("What colour is it?")
    assert eye.asked[0]["shown"] is not None
    bitmap = _picture(tmp_path, (300, 300), "old.bmp")
    eye = Eye("ANSWER: grey")
    Look(eye, bitmap).answer("What colour is it?")
    assert eye.asked[0]["shown"].suffix == ".png"


def test_a_file_that_is_no_picture_is_left_to_the_model_service(tmp_path):
    broken = tmp_path / "x.png"
    broken.write_bytes(b"not a picture")
    eye = Eye("ANSWER: nothing")
    assert Look(eye, broken).answer("how many cats are there?")["interpretation"] == "nothing" and eye.asked[0]["shown"] is None


def test_only_the_newest_marked_copies_are_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(Look, "KEPT", 2)
    source = _picture(tmp_path)
    for _look in range(4):
        Look(Eye('[{"bbox_2d": [0, 0, 90, 90]}]'), source, folder=tmp_path / "out").answer("how many cats are there?")
    assert len(list((tmp_path / "out").glob("looked-*.png"))) == 2
    frame = mark(Image.open(source), [(0, 0, 799, 599)], tmp_path / "frame.png")
    assert Image.open(frame).size == (800, 600)


# ---------------------------------------------------------------------- the tools and the measured set
def test_the_picture_and_the_screen_tool_answer_the_question(tmp_path):
    from app.perception.vision import VisionAnalyzer
    from app.safety.permissions import PermissionManager
    from app.tools.vision import VisionTools
    from types import SimpleNamespace

    asked = []

    class Provider:
        def generate_vision(self, prompt, path, temperature=None, max_tokens=None):
            asked.append((prompt, max_tokens))
            return SimpleNamespace(content="WORK: the title\nANSWER: Disk full", provider="stub", model="stub")

    source = _picture(tmp_path)
    tools = VisionTools(SimpleNamespace(screenshot=lambda path: {"path": str(source), "width": 800, "height": 600}), VisionAnalyzer(Provider(), PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path)))
    tools._windows_context = lambda: {"title": "Backup"}
    assert tools.describe_image(str(source), "What does the error say?")["interpretation"] == "Disk full"
    seen = tools.describe_screen(prompt="What does the error say?")
    assert seen["interpretation"] == "Disk full" and seen["windows_context"] == {"title": "Backup"} and "'title': 'Backup'" in asked[-1][0] and asked[-1][1] == looking.ANSWER_TOKENS
    assert "Say what this picture shows" in (tools.describe_screen() and asked[-1][0])


def test_every_drawn_picture_has_an_answer_its_own_grader_accepts():
    drawn = pictures(5, 2)
    assert {one.kind for one in drawn} == set(KINDS) and len(drawn) == 2 * len(KINDS)
    for one in drawn:
        assert one.right(one.answer.split(" (")[0]), (one.name, one.answer)
        assert not one.right("I can't tell."), one.name
    assert [one.answer for one in pictures(5, 1)] == [one.answer for one in pictures(5, 1)], "a seed draws the same pictures"


def test_a_thing_of_another_colour_is_not_counted_among_them():
    from PIL import Image, ImageDraw

    from app.perception.looking import of_that_colour

    page = Image.new("RGB", (900, 300), (245, 246, 240))
    draw, places = ImageDraw.Draw(page), []
    for at, colour in enumerate(((38, 92, 200), (38, 92, 200), (32, 140, 70), (38, 92, 200), (60, 110, 210))):
        box = (20 + at * 170, 80, 140 + at * 170, 200)
        draw.ellipse(box, fill=colour)
        places.append(box)
    assert of_that_colour(page, places, "blue circles") == places[:2] + places[3:]
    assert of_that_colour(page, places, "circles") == places and of_that_colour(page, places, "red circles") == places      # nothing red at all: the brain means another shade
    assert of_that_colour(page, places[:2], "green circles") == places[:2]
