"""A plain background made transparent on this computer (red-team G12, UNSUPPORTED on 2026-11-22).

'Remove the background from the image "...\\product.png" and save it with a transparent background.' was answered
that HAYAT had no such tool. A plain backdrop is now removed by its colour from the picture's edges, into a new PNG;
a busy background is refused with the reason, and the original is never changed.
"""
from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.perception.background_removal import format_background_report, output_for, remove_background
from app.tools.image_tools import background_request, direct_image_tool_plan, local_image_request


def _product(path):
    image = Image.new("RGB", (640, 480), "white")
    pen = ImageDraw.Draw(image)
    pen.ellipse((220, 60, 420, 260), fill=(200, 30, 30))
    pen.polygon([(320, 300), (220, 460), (420, 460)], fill=(30, 60, 200))
    pen.rectangle((40, 40, 160, 160), outline=(0, 0, 0), width=8)       # white inside a frame: enclosed, kept
    image.save(path)
    return path


def test_a_plain_background_becomes_transparent_and_the_subject_stays(tmp_path):
    source = _product(tmp_path / "product.png")
    before = source.read_bytes()
    result = remove_background(source, output_for(source))
    alpha = np.asarray(Image.open(result["path"]))[..., 3]
    assert result["removed"] and result["path"].endswith("product_no_background.png")
    assert alpha[5, 5] == 0 and alpha[160, 320] == 255 and alpha[100, 100] == 255, "outside, the circle, the enclosed area"
    assert result["transparent_share"] >= .5 and result["background_colour"] == "#ffffff"
    assert source.read_bytes() == before, "the original is unchanged"
    assert output_for(source).name == "product_no_background_2.png", "an earlier copy is not overwritten"
    assert format_background_report(result).startswith("Saved product_no_background.png with a transparent background")


def test_a_soft_studio_backdrop_counts_as_plain(tmp_path):
    shade = np.linspace(225, 250, 400)[None, :, None].repeat(300, 0).repeat(3, 2).astype(np.uint8)
    image = Image.fromarray(shade)
    ImageDraw.Draw(image).rectangle((150, 80, 250, 220), fill=(90, 60, 20))
    image.save(tmp_path / "mug.jpg", quality=90)
    result = remove_background(tmp_path / "mug.jpg", tmp_path / "mug.png")
    alpha = np.asarray(Image.open(tmp_path / "mug.png"))[..., 3]
    assert result["removed"] and alpha[150, 200] == 255 and alpha[10, 10] == 0


@pytest.mark.parametrize("name, make, said", [
    ("street.jpg", lambda: Image.fromarray(np.random.default_rng(1).integers(0, 255, (300, 300, 3), dtype=np.uint8)),
     "isn't one plain colour"),
    ("clear.png", lambda: Image.new("RGBA", (50, 50), (0, 0, 0, 0)), "already has a transparent background"),
    ("blank.png", lambda: Image.new("RGB", (50, 50), "white"), "there is nothing in front of it to keep"),
])
def test_what_cannot_be_done_is_said_and_nothing_is_written(tmp_path, name, make, said):
    make().save(tmp_path / name)
    result = remove_background(tmp_path / name, tmp_path / "out.png")
    assert not result["removed"] and said in result["reason"] and not (tmp_path / "out.png").exists()
    assert format_background_report(result) == result["reason"]


def test_the_copy_never_replaces_the_original(tmp_path):
    source = _product(tmp_path / "product.png")
    with pytest.raises(ValueError, match="never changed"):
        remove_background(source, source)


# ------------------------------------------------------------------------------------------------ asked in words


@pytest.mark.parametrize("text, arguments", [
    ('Remove the background from the image "D:\\shop\\product.png" and save it with a transparent background.',
     {"path": "D:\\shop\\product.png"}),                                                                    # G12
    ("remove the background from logo.png", {"path": "logo.png"}),
    ('Can you cut out the background of "C:/pics/cat photo.jpg"? Save it as "cat_cut.png"',
     {"path": "C:/pics/cat photo.jpg", "output": "cat_cut.png"}),
    ("make the background of icons/star.webp transparent", {"path": "icons/star.webp"}),
])
def test_a_request_names_the_image_and_the_copy(text, arguments):
    assert background_request(text) == arguments
    assert local_image_request(text) == ("local_image_remove_background", arguments)


@pytest.mark.parametrize("text", ["remove the background noise from my recording", "close the background apps",
                                  "How do I remove the background from photo.png?", "Remove the background",
                                  "what is a transparent background?"])
def test_other_backgrounds_and_questions_are_not_this(text):
    assert background_request(text) is None


@pytest.mark.parametrize("text", [
    # W04 (live 2026-11-29): the file is to be made, and was taken for a picture to cut out.
    "Using Python, create a 256 by 256 PNG at rt/W04/icon.png showing a solid green circle filling most of it, on a "
    "transparent background.",
    "Draw a logo with a transparent background and save it as logo.png",
    "Make me an icon at icons/app.png on a transparent background",
    "Generate an image of a red fox on a transparent background, saved to fox.png",
])
def test_a_new_picture_on_a_transparent_background_is_made_not_cut_out(text):
    assert background_request(text) is None
    assert local_image_request(text) is None


@pytest.mark.parametrize("text, arguments", [
    ("Give photo.png a transparent background", {"path": "photo.png"}),
    ("Make a copy of shop/product.png with a transparent background", {"path": "shop/product.png"}),
    # Asked in so many words, it is a cut-out even beside "make a new PNG".
    ("Remove the background from x.png and make a new PNG of it", {"path": "x.png"}),
])
def test_a_picture_he_has_still_gets_its_background_removed(text, arguments):
    assert background_request(text) == arguments


def test_the_request_is_planned_without_the_brain():
    plan = direct_image_tool_plan('Remove the background from "D:/shop/product.png"', {"local_image_remove_background"})
    assert [step["tool"] for step in plan] == ["local_image_remove_background"]
    assert plan[0]["arguments"] == {"path": "D:/shop/product.png"} and "original is kept" in plan[0]["description"]


def test_the_tool_writes_only_inside_the_allowed_folders(tmp_path):
    from app.safety.permissions import PermissionManager
    from app.tools.image_tools import register_local_image_tools
    from app.tools.registry import ToolRegistry

    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    register_local_image_tools(registry)
    source = _product(tmp_path / "product.png")
    done = registry.execute("local_image_remove_background", {"path": str(source)})
    assert done.success, done.error
    assert done.output["path"].endswith("product_no_background.png") and (tmp_path / "product_no_background.png").exists()
    elsewhere = registry.execute("local_image_remove_background", {"path": str(source), "output": "C:/Windows/cut.png"})
    assert not elsewhere.success
    jpeg = registry.execute("local_image_remove_background", {"path": str(source), "output": str(tmp_path / "cut.jpg")})
    assert not jpeg.success and "PNG" in jpeg.error


def test_the_reply_says_what_was_saved():
    from app.observed_reply import _local_image_tools

    said = _local_image_tools({"local_image_background_removed": True, "removed": True, "path": "D:/x/a_no_background.png",
                               "source": "D:/x/a.png", "background_colour": "#ffffff", "transparent_share": .62})
    assert said == ("Saved a_no_background.png with a transparent background: 62% of the picture is now transparent "
                    "(the background was the plain colour #ffffff). a.png is unchanged.")
