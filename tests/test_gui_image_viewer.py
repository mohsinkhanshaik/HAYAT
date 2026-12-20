"""HAYAT's own viewer for the pictures in a conversation (2026-12-19)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.gui_theme import Palette


@pytest.fixture
def pictures(tmp_path):
    from PIL import Image
    paths = []
    for name, size, colour in (("street.png", (400, 300), "red"), ("tall.jpg", (300, 600), "blue"), ("icon.png", (50, 50), "green")):
        path = tmp_path / name
        Image.new("RGB", size, colour).save(path)
        paths.append(path)
    return [*paths, tmp_path / "gone.png"]


class Gui(Palette):
    def __init__(self, root):
        self.root, self.opened = root, []

    def _open_file(self, path):
        self.opened.append(path)


def test_the_viewer_steps_through_the_conversations_pictures_and_says_when_one_cannot_be_shown(shared_tk, pictures):
    from app.gui_image_viewer import open_viewer
    gui = Gui(shared_tk)
    viewer = open_viewer(gui, pictures, pictures[1])
    try:
        shared_tk.update()
        assert viewer.position.cget("text") == "2 of 4" and viewer.caption.cget("text") == "tall.jpg"
        assert "300 × 600 px" in viewer.detail.cget("text")
        viewer.next()
        assert viewer.position.cget("text") == "3 of 4"
        viewer.next()  # the missing file: said in place, the others still open
        texts = [viewer.canvas.itemcget(item, "text") for item in viewer.canvas.find_all() if viewer.canvas.type(item) == "text"]
        assert any("can't be shown" in text and "no longer there" in text for text in texts)
        viewer.next()
        assert viewer.position.cget("text") == "1 of 4"  # wraps round
        viewer.previous()
        assert viewer.position.cget("text") == "4 of 4"
        viewer.previous()
        viewer.previous()
        assert viewer.caption.cget("text") == "tall.jpg"

        viewer.toggle_size()  # actual size
        assert viewer.buttons["size"].cget("text") == "Fit to window" and "shown at 100 %" in viewer.detail.cget("text")
        viewer.toggle_size()
        assert viewer.buttons["size"].cget("text") == "Actual size"

        viewer.open_system()
        viewer.show_folder()
        assert gui.opened == [pictures[1], pictures[1].parent]

        # Clicking another picture in the chat brings the same window back at that picture.
        again = open_viewer(gui, pictures, pictures[0])
        assert again is viewer and viewer.position.cget("text") == "1 of 4"
        # A picture not yet in the list is added at the end.
        extra = pictures[0].with_name("street.png")
        assert open_viewer(gui, pictures[:2], extra).position.cget("text") == "1 of 2"
    finally:
        if viewer.winfo_exists():
            viewer.event_generate("<Escape>")
            shared_tk.update()
    assert not viewer.winfo_exists()  # Escape closes it


def test_one_picture_disables_previous_and_next(shared_tk, pictures):
    from app.gui_image_viewer import ImageViewer
    viewer = ImageViewer(Gui(shared_tk), pictures[:1], 0)
    try:
        shared_tk.update()
        assert viewer.position.cget("text") == "1 of 1"
        assert viewer.buttons["previous"].instate(["disabled"]) and viewer.buttons["next"].instate(["disabled"])
        viewer.next()
        assert viewer.position.cget("text") == "1 of 1"
    finally:
        viewer.destroy()


def test_a_chat_picture_opens_the_viewer_with_every_picture_shown_so_far(monkeypatch, tmp_path):
    from app.gui import HayatGUI
    calls = []
    monkeypatch.setattr("app.gui_image_viewer.open_viewer", lambda gui, paths, clicked: calls.append((paths, clicked)))
    first, second = tmp_path / "a.png", tmp_path / "b.png"
    owner = SimpleNamespace(_chat_images=[first, second], _record_failure=lambda *a, **k: None,
                            _open_file=lambda path: calls.append(("system", path)))
    HayatGUI._open_image_viewer(owner, second)
    assert calls == [([first, second], second)]
