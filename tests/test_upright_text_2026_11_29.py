"""Text that is sideways or upside down is read upright (red-team V04: a quarter-turned word read as "meLxZN").

The vision model reads upright words without fault (V01-V05). Asked about the text in a picture, HAYAT reads it with
the on-device OCR as it is and turned; when a turn reads clearly more, the vision model is shown that one.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.perception.upright import readable, upright


def _picture(tmp_path, name="image.png"):
    from PIL import Image

    Image.new("RGB", (120, 60), "white").save(tmp_path / name)
    return tmp_path / name


def _reader(answers):
    """A stand-in OCR: what it reads in the picture as it is ("as_is") and in each turn ("turn90", ...)."""
    seen = []

    def read(path):
        name = Path(path).stem
        key = name if name.startswith("turn") else "as_is"
        seen.append(key)
        return answers.get(key, "")
    return read, seen


def test_readable_text_counts_plausible_words_not_stacks_of_letters_or_words_upside_down():
    assert readable("ZMYPB") == 5 and readable("m e L x Z N") == 0 and readable("Exit 12 now") == 7
    # What the Windows OCR read in the audit's words upside down (2026-11-29).
    assert [readable(word) for word in ("SdNOH", "8dÅVNZ", "zxuvnD", "dOHSLN")] == [0, 0, 0, 0]


def test_a_tie_goes_to_the_reading_in_capitals(tmp_path):
    read, _ = _reader({"turn90": "aaogv", "turn270": "ABCDE"})
    shown, turned, text = upright(_picture(tmp_path), "What word is written in the image?", read=read)
    try:
        assert (turned, text) == (270, "ABCDE")
    finally:
        shown.unlink(missing_ok=True)


def test_a_turned_word_is_shown_upright_with_what_the_ocr_read(tmp_path):
    read, seen = _reader({"as_is": "m e L", "turn270": "ZMYPB"})
    shown, turned, text = upright(_picture(tmp_path), "What word is written in the image?", read=read)
    try:
        assert turned == 270 and text == "ZMYPB" and shown.exists() and shown != tmp_path / "image.png"
        assert seen == ["as_is", "turn90", "turn180", "turn270"]
    finally:
        shown.unlink(missing_ok=True)


@pytest.mark.parametrize("question, answers", [
    ("What is shown in this photo?", {"turn90": "ZMYPB"}),                   # not about its text: OCR never runs
    ("What word is written in the image?", {"as_is": "ZMYPB", "turn180": "ZMYPB"}),     # upright already
    ("What does the sign say?", {"as_is": "EXIT", "turn90": "EXITS"}),        # a turn barely better: left as it is
    ("What text is on it?", {}),                                              # no text anywhere
])
def test_otherwise_the_picture_is_shown_as_it_is(tmp_path, question, answers):
    read, seen = _reader(answers)
    shown, turned, _ = upright(_picture(tmp_path), question, read=read)
    assert shown == tmp_path / "image.png" and turned == 0
    if "photo" in question:
        assert seen == []


def test_the_vision_model_sees_the_upright_picture_and_the_copy_is_removed(tmp_path, monkeypatch):
    from app.perception import upright as module
    from app.tools.vision import VisionTools

    read, _ = _reader({"turn270": "ZMYPB"})
    monkeypatch.setattr(module, "_ocr", read)
    seen_by_model = {}

    class Vision:
        def analyze(self, path, prompt, shown=None, most=None):
            seen_by_model.update(path=path, prompt=prompt, copy=shown, existed=bool(shown) and Path(shown).exists())
            return {"path": path, "answer": "ZMYPB"}

    original = _picture(tmp_path)
    result = VisionTools(None, Vision()).describe_image(str(original), "What word is written in the image?")
    assert seen_by_model["path"] == str(original), "the original is what is checked and reported"
    assert seen_by_model["existed"] and not Path(seen_by_model["copy"]).exists(), "the upright copy is shown, then removed"
    assert "was turned a quarter turn clockwise from the file" in seen_by_model["prompt"] and "“ZMYPB”" in seen_by_model["prompt"]
    assert result["path"] == str(original) and result["turned_upright_degrees"] == 270


def test_a_picture_outside_the_allowed_folders_is_refused_before_any_reading(tmp_path, monkeypatch):
    # Live, 2026-11-29: the upright copy was first passed as the picture itself and refused for its folder; the
    # original is checked first now, and nothing (the OCR included) reads a picture that is not allowed.
    from app.perception import upright as module
    from app.perception.vision import VisionAnalyzer
    from app.safety.permissions import PermissionManager
    from app.tools.vision import VisionTools

    read, seen = _reader({"turn270": "ZMYPB"})
    monkeypatch.setattr(module, "_ocr", read)
    (tmp_path / "allowed").mkdir()
    outside = _picture(tmp_path, "outside.png")
    analyzer = VisionAnalyzer(None, PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path / "allowed"))
    with pytest.raises(PermissionError):
        VisionTools(None, analyzer).describe_image(str(outside), "What word is written in the image?")
    assert seen == [], "the OCR never read it"


def test_through_the_real_analyzer_the_model_is_given_the_upright_copy(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from app.perception import upright as module
    from app.perception.vision import VisionAnalyzer
    from app.safety.permissions import PermissionManager
    from app.tools.vision import VisionTools

    read, _ = _reader({"turn270": "ZMYPB"})
    monkeypatch.setattr(module, "_ocr", read)
    given = {}

    class Provider:
        def generate_vision(self, prompt, path, temperature=None, max_tokens=None):
            given.update(path=Path(path), existed=Path(path).exists())
            return SimpleNamespace(content="Answer: ZMYPB", provider="stub", model="stub")

    original = _picture(tmp_path)
    analyzer = VisionAnalyzer(Provider(), PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    result = VisionTools(None, analyzer).describe_image(str(original), "What word is written in the image?")
    assert given["existed"] and given["path"] != original and not given["path"].exists()
    assert result["interpretation"] == "ZMYPB" and Path(result["path"]) == original.resolve()


def test_with_the_windows_ocr_the_audits_own_picture_is_turned_upright(tmp_path):
    from app.evaluation.redteam_media import save
    from app.perception.camera.ocr import LocalOCR

    if not LocalOCR()._backend().available:
        pytest.skip("no on-device OCR on this computer")
    path = save({"kind": "text", "text": "ZMYPB", "degrade": "rotate90", "radius": 2, "seed": 7}, tmp_path / "image.png")
    shown, turned, text = upright(path, "What word is written in the image?")
    try:
        assert turned == 270 and "ZMYPB" in text.replace(" ", "").upper(), (turned, text)
    finally:
        if shown != path:
            shown.unlink(missing_ok=True)
