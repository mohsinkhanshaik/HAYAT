from types import SimpleNamespace

from app.image_scenes import interpret, night_sky_mismatch
from app.session import SessionState


def test_edits_address_a_verified_image_after_other_tools_open_files():
    session = SessionState()
    session.select_images(["attached.jpg"])
    def remember(tool, output, passed=True):
        session.update_from_outcome(SimpleNamespace(history=[{
            "tool": tool, "result": {"success": True, "output": output}, "verification": {"passed": passed}}]))
    remember("generate_image", {"ok": True, "path": "b.png", "outputs": [{"path": "a.png"}, {"path": "b.png"}]})
    remember("open_file", {"path": "report.txt"})
    remember("generate_image", {"ok": True, "path": "failed.png"}, passed=False)
    assert interpret("Edit the first image to show rain", session)["reference"] == "a.png"
    assert interpret("Edit this photo: show rain", session)["reference"] == "b.png"
    assert not interpret("Edit the sixth image: show rain", session)["reference"]


def test_plan_scene_count_and_reject_a_missing_scene():
    session = SessionState()
    plan = interpret("Generate two images of a tree: first in summer; then in winter", session)
    assert plan["scenes"] == ["a tree, in summer", "a tree, in winter"]
    assert "error" in interpret("Generate three images of a tree: first in summer; then in winter", session)


def test_check_explicit_night_sky_exposure(tmp_path):
    from PIL import Image
    path = tmp_path / "scene.png"
    for color, should_retry in [("white", True), ("navy", False)]:
        Image.new("RGB", (12, 9), color).save(path)
        assert night_sky_mismatch("a dark blue night sky", path) is should_retry
        assert not night_sky_mismatch("a blue day sky", path)
