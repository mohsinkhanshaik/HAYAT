"""Finding and pressing a control by looking at its window, where the program names nothing (app/perception/by_sight.py). No real window is touched."""
from __future__ import annotations

import pytest
from PIL import Image, ImageDraw, ImageFont

from app.perception.by_sight import (
    Found, NotSeen, SeveralSeen, Sight, boxed, by_brain, changed, field_beside, find, labels, named, plain, read_words,
)
from app.tools.ui_automation import UIAutomation, literal_keys, told
from tests.test_ui_automation import Control, Window, automation


def row(*words, top=100, high=14):
    """A line of text as the recogniser gives it: (words, left edge) pairs."""
    line = []
    for text, left in words:
        for word in text.split():
            line.append((word, (left, top, left + 8 * len(word), top + high)))
            left += 8 * len(word) + 6
    return line


def test_words_that_stand_together_are_one_label_and_a_wide_gap_parts_them():
    found = labels([row(("Save as", 20), ("Cancel", 160), ("Help", 300))])
    assert [place.text for place in found] == ["Save as", "Cancel", "Help"] and found[0].box == (20, 100, 74, 114) and found[1].middle == (184, 107)


def test_a_name_is_met_through_misread_letters_and_a_drawn_icon_before_it():
    assert plain("Log in…") == plain("L0G  1N") and plain("Modern") == plain("Modem")
    lines = [row(("@ Save & test", 20), ("Rem0ve", 200), ("O Wallet", 320))]
    assert [place.text for place in named(lines, "save & test")] == ["Save & test"] and named(lines, "Remove")[0].text == "Rem0ve" and named(lines, "Wallet")[0].text == "Wallet"
    assert not named(lines, "Reset") and not named(lines, "?!") and named([row(("Prefcrences", 20))], "Preferences")     # one letter misread in a long word


def test_part_of_a_longer_label_counts_only_when_nothing_is_named_so():
    lines = [row(("Open the last file", 20)), row(("Open", 300), top=140)]
    assert [place.box[0] for place in named(lines, "open")] == [300]
    assert [place.text for place in named(lines, "last file")] == ["last file"]


def test_of_several_the_one_written_so_and_the_one_on_a_button_are_taken():
    assert [place.text for place in named([row(("Zoom +", 20), ("Zoom —", 160))], "Zoom -")] == ["Zoom —"]
    assert [place.text for place in named([row(("Settings", 20)), row(("settings", 300), top=160)], "settings")] == ["Settings"]   # labels begin with a capital
    assert [place.text for place in named([row(("Invoice(s)", 20)), row(("Invoices", 300), top=160)], "Invoices")] == ["Invoices"]
    picture = Image.new("RGB", (600, 260), (20, 24, 32))
    ImageDraw.Draw(picture).rectangle((280, 146, 400, 190), fill=(45, 60, 90))
    heading, button = row(("Business ideas", 20)), row(("Business ideas", 285), top=160)
    assert boxed(picture, (285, 160, 390, 174)) and not boxed(picture, (20, 100, 140, 114))
    assert find(picture, "Business ideas", lines=[heading, button]).box[0] == 285
    with pytest.raises(SeveralSeen, match="2 places in the window say 'Remove': 1. Remove .*2. Remove .*“the second one”"):
        find(picture, "Remove", lines=[row(("Remove", 20)), row(("Remove", 20), top=160)])
    assert find(picture, "the Remove button", index=2, lines=[row(("Remove", 20)), row(("Remove", 20), top=160)]).box[1] == 160
    assert find(picture, "Remove", index=-1, lines=[row(("Remove", 20)), row(("Remove", 20), top=160), row(("Remove", 20), top=200)]).box[1] == 200


def test_the_same_words_read_twice_are_one_place():
    lines = [row(("Close", 100)), [("Close", (101, 101, 139, 113))]]
    assert len(named(lines, "Close")) == 1


# ------------------------------------------------------------------ what has no words
class Eyes:
    """A brain that gives these places, and says yes from close up to the ones in ``right``."""

    def __init__(self, places, right=()):
        self.places, self.right, self.asked, self.closer = places, set(right), [], 0

    def __call__(self, prompt, picture, most):
        self.asked.append(prompt)
        if "bbox_2d" in prompt:
            return "```json\n[" + ", ".join('{"bbox_2d": [%d, %d, %d, %d]}' % place for place in self.places) + "]\n```"
        self.closer += 1
        return "YES" if self.closer - 1 in self.right else "NO."


def test_an_icon_is_found_by_the_brain_only_when_it_recognises_it_again_from_close_up():
    picture = Image.new("RGB", (1000, 500), "white")
    eyes = Eyes([(100, 100, 130, 160), (500, 100, 530, 160)], right={1})
    assert find(picture, "the gear", see=eyes, lines=[]) == Found((500, 50, 530, 80), "the gear", "picture")
    assert "gear button or icon" in eyes.asked[0] and "the gear" in eyes.asked[1]
    with pytest.raises(NotSeen, match="don't see 'printer'"):
        find(picture, "printer", see=Eyes([(100, 100, 130, 160)]), lines=[])
    with pytest.raises(NotSeen):
        find(picture, "printer", see=None, lines=[])                                   # no model that sees: words only
    assert by_brain(picture, "logo", Eyes([(0, 0, 900, 900)], right={0})) == []          # nearly the whole window is no control
    with pytest.raises(SeveralSeen, match="2 places"):
        find(picture, "star icon", see=Eyes([(100, 100, 130, 160), (500, 100, 530, 160)], right={0, 1}), lines=[])


# ------------------------------------------------------------------ pressing
def sight(picture=None, after="same", place=(300.0, 200.0, 2.0), lines=(), brain=None):
    """A Sight on a drawn window: which points were pressed is kept in ``pressed``."""
    picture = picture or Image.new("RGB", (400, 300), "white")
    pressed, looks = [], []

    class Words:
        available = True

        def words(self, path):
            return [] if len(looks) > 1 and after == "blank" else [[(text, box) for text, box in line] for line in lines]

    def look(handle):
        looks.append(handle)
        if len(looks) == 1 or after == "same":
            return picture, place
        return None if after == "gone" else (after if after != "blank" else picture, place)
    eyes = Sight(lambda: brain, look=look, press=lambda handle, x, y, how: pressed.append((handle, x, y, how)), in_front=lambda handle: True, recogniser=Words(), pause=lambda seconds: None)
    eyes.pressed = pressed
    return eyes


def doubled(line, times=2):
    """A line as the recogniser sees it in the enlarged copy it is given."""
    return [(text, tuple(edge * times for edge in box)) for text, box in line]


def test_the_point_that_is_pressed_is_where_the_word_stands_on_the_screen(monkeypatch):
    monkeypatch.setattr("app.perception.by_sight.SIZES", (2,))
    eyes = sight(lines=[doubled(row(("Save", 100), top=50, high=20))])
    done = eyes.press(7, "save", how="double")
    assert eyes.pressed == [(7, 300 + 116 / 2, 200 + 60 / 2, "double")]                    # the picture is twice the window's size
    assert done == {"clicked": "Save", "found_by": "words", "at": [358, 230], "changed": False, "window_gone": False}
    lit = Image.new("RGB", (400, 300), "white")
    ImageDraw.Draw(lit).rectangle((0, 0, 60, 60), fill="black")
    assert sight(after=lit, lines=[doubled(row(("Save", 100)))]).press(7, "Save")["changed"] is True
    assert sight(after="gone", lines=[doubled(row(("Close", 100)))]).press(7, "Close") | {"at": 0} == {"clicked": "Close", "found_by": "words", "at": 0, "changed": None, "window_gone": True}


def test_a_window_that_shows_nothing_is_said_and_nothing_is_pressed():
    eyes = Sight(look=lambda handle: None, press=lambda *point: pytest.fail("pressed"))
    with pytest.raises(NotSeen, match="minimised"):
        eyes.press(7, "Save")
    assert eyes.words(7) == "" and eyes.labels(7) == [] and eyes.see() is None


def test_a_blinking_cursor_is_no_change():
    before = Image.new("RGB", (300, 200), "white")
    blink, bigger = before.copy(), Image.new("RGB", (320, 200), "white")
    ImageDraw.Draw(blink).rectangle((50, 50, 51, 66), fill="black")
    assert changed(before, blink) is False and changed(before, bigger) is True and changed(before, None) is None


# ------------------------------------------------------------------ typing
def form():
    """Three fields: beside their labels, below one, and one that already holds text."""
    picture = Image.new("RGB", (700, 300), (240, 240, 240))
    draw = ImageDraw.Draw(picture)
    for left, top, right, bottom in ((160, 36, 640, 62), (160, 90, 640, 116), (20, 196, 640, 222)):
        draw.rectangle((left, top, right, bottom), fill="white", outline=(120, 120, 120))
    draw.text((166, 96), "already here", fill="black")
    draw.text((26, 202), "also here", fill="black")
    return picture


def test_the_box_that_belongs_to_a_label_is_beside_it_or_below():
    picture = form()
    assert field_beside(picture, (20, 42, 60, 54)) == (161, 37, 640, 62) and field_beside(picture, (20, 96, 60, 108)) == (161, 91, 640, 116)
    assert field_beside(picture, (20, 176, 60, 188)) == (21, 197, 640, 222) and field_beside(Image.new("RGB", (700, 300), "white"), (20, 42, 60, 54)) is None


def test_typing_goes_into_the_labelled_box_and_is_read_back(monkeypatch):
    monkeypatch.setattr("app.perception.by_sight.SIZES", (2,))
    sent = []
    eyes = sight(form(), place=(0.0, 0.0, 1.0), lines=[doubled(row(("City:", 20), top=42, high=12))])
    done = eyes.type(7, "the city box", "Leeds", True, sent.append)
    assert eyes.pressed == [(7, 400, 49, "")] and sent == ["{HOME}+{END}", "Leeds"] and done == {"typed_into": "City:", "found_by": "words", "verified": False}
    eyes.in_front = lambda handle: False
    with pytest.raises(RuntimeError, match="nothing was typed"):
        eyes.type(7, "City", "Leeds", True, sent.append)
    assert len(sent) == 2
    with pytest.raises(NotSeen, match="text box for 'Street'"):
        eyes.type(7, "Street", "Leeds", True, sent.append)


def test_text_is_typed_as_it_stands_never_as_keys():
    assert literal_keys("50% (a + b)~") == "50{%} {(}a {+} b{)}{~}" and literal_keys("%{F4}") == "{%}{{}F4{}}"
    assert literal_keys("one\r\ntwo\tx") == "one{ENTER}two{TAB}x" and literal_keys("né 你") == "né 你"
    assert [ord(unit) for unit in literal_keys("😀")] == [0xD83D, 0xDE00]
    editor = Control("Text editor", "Document", value="")
    automation(Window("notes.txt - Notepad", [editor])).type("", "50% (a + b)")
    assert editor.keys == ["50{%} {(}a {+} b{)}"]


# ------------------------------------------------------------------ the tools
class Looked:
    """A stand-in for Sight that remembers what it was asked."""

    def __init__(self, **answers):
        self.answers, self.asked = answers, []

    def press(self, handle, name, index=0, how=""):
        self.asked.append((handle, name, index, how))
        if isinstance(self.answers.get("press"), Exception):
            raise self.answers["press"]
        return {"clicked": name, "found_by": "words", "at": [1, 2], "changed": True, "window_gone": False}

    def words(self, handle):
        return self.answers.get("words", "")

    def labels(self, handle):
        return self.answers.get("labels", [])

    def type(self, handle, name, text, replace, send):
        self.asked.append((handle, name, text, replace))
        return {"typed_into": name, "found_by": "words", "verified": True}


class Drawn(Window):
    handle = 42


def test_only_what_the_program_does_not_name_is_looked_for():
    eyes = Looked()
    ui = automation(Drawn("Editor", [Control("Save", "Button"), Control("Print", "Button", enabled=False), Control("Copy one", "Button"), Control("Copy two", "Button")]), sight=eyes)
    assert ui.click("Save", window="editor")["method"] == "invoke" and not eyes.asked
    with pytest.raises(PermissionError):
        ui.click("Print")
    with pytest.raises(LookupError, match="2 controls match 'Copy'"):
        ui.click("Copy")
    assert not eyes.asked
    pressed = ui.click("the gear", window="editor", how="right")
    assert eyes.asked == [(42, "the gear", 0, "right")] and pressed["method"] == "by sight" and pressed["changed"] and pressed["window_after"] == "Editor"
    ui.sight = Looked(press=NotSeen("I looked at the window's picture and don't see 'Undo' in it."))
    with pytest.raises(LookupError, match="No control named 'Undo' in 'Editor'.*It has: .*I looked at the window's picture"):
        ui.click("Undo")
    ui.sight = None
    with pytest.raises(LookupError, match="No control named 'Undo'"):
        ui.click("Undo")


def test_a_window_that_names_nothing_is_read_and_listed_from_its_picture():
    bare = Drawn("Score board", [Control("Minimize", "Button"), Control("Close", "Button"), Control("Score board", "Pane")])
    ui = automation(bare, sight=Looked(words="Home 3\nAway 1", labels=[Found((0, 0, 5, 5), "New game", "words")]))
    read = ui.read("score")
    assert read["text"] == "Home 3\nAway 1" and read["method"] == "read from the window's picture" and read["content_lines"] == 2
    listed = ui.elements("score")
    assert [item["name"] for item in listed["elements"]] == ["New game"] and "names none of its controls" in listed["basis"]
    assert ui.type("Player", "Ana", "score")["method"] == "by sight" and ui.sight.asked == [(42, "Player", "Ana", True)]
    full = Drawn("Editor", [Control("Hello", "Text"), Control("Save", "Button"), Control("Open", "Button"), Control("Help", "Button"), Control("Name", "Edit", value="")])
    ui = automation(full, sight=Looked(words="other", labels=[Found((0, 0, 5, 5), "Other", "words")]))
    assert ui.read()["method"] == "Windows UI Automation" and len(ui.elements()["elements"]) == 4 and ui.type("Name", "Ana")["verified"] and not ui.sight.asked


def test_a_name_is_matched_by_whole_words():
    ui = automation(Window("App", [Control("Shared folders", "Button"), Control("Settings", "Button"), Control("Save draft", "Button")]))
    with pytest.raises(LookupError, match="No control named 'red'"):
        ui.click("red")
    assert ui.click("setting")["clicked"] == "Settings" and ui.click("draft")["clicked"] == "Save draft"


def test_a_checkbox_is_set_not_flipped():
    class Box(Control):
        on = 1

        def get_toggle_state(self):
            return self.on

        def toggle(self):
            self.on = 1 - self.on
            self.pressed.append("toggle")
    box = Box("Remember me", "CheckBox")
    ui = automation(Window("Login", [box]))
    assert ui.click("remember me", to="on")["already"] == "on" and box.pressed == []
    assert ui.click("remember me", to="off")["to"] == "off" and box.pressed == ["toggle"] and box.on == 0


def event(tool, output, **arguments):
    return {"tool": tool, "arguments": arguments, "result": {"success": True, "output": output}, "verification": {"passed": True}}


def test_what_is_said_after_pressing_typing_and_reading():
    base = {"clicked": "Save", "window": "Editor", "window_after": "Editor", "method": "invoke"}
    assert told([event("ui_click", base), event("ui_read", {"window": "Editor", "text": "File\nEdit"})]) == "I pressed **Save** in Editor."
    assert told([event("ui_click", base | {"window_after": "(the window closed)", "method": "double click"})]) == "I double-clicked **Save** in Editor. The window closed."
    seen = base | {"method": "by sight", "found_by": "picture", "clicked": "the gear"}
    assert told([event("ui_click", seen | {"changed": True})]) == ("I pressed **the gear** in Editor. The program doesn't name it, so I found it by what it looks like in the window's picture. "
                                                                    "The window changed after that.")
    assert "looks the same as before, so it may not have reacted" in told([event("ui_click", seen | {"changed": False})])
    assert told([event("ui_click", base | {"clicked": "Remember me", "to": "off"})]) == "**Remember me** in Editor is not ticked any more."
    assert told([event("ui_click", base | {"clicked": "Remember me", "already": "on"})]) == "**Remember me** in Editor was already ticked, so I left it as it is."
    assert "please check" in told([event("ui_type", {"typed_into": "City", "window": "Form", "verified": False})])
    assert told([event("ui_read", {"window": "Score", "text": "Home 3\n\nAway 1", "method": "read from the window's picture"})]) == "**Score** shows (read from its picture, so a letter may be wrong):\n\nHome 3\nAway 1"
    listed = told([event("ui_elements", {"window": "Editor", "elements": [{"name": "File", "kind": "MenuItem"}, {"name": "Save", "kind": "Button", "enabled": False}, {"name": "Help", "kind": "Button"}]})])
    assert "- **Menus:** File" in listed and "- **Buttons:** Save (greyed out), Help" in listed
    assert told([event("ui_click", base), event("launch_application", {"window": "x"})]) == "" and told([]) == ""


def test_the_words_of_a_drawn_window_are_read_where_they_stand():
    from app.perception.camera.ocr import WindowsMediaOcr

    if not WindowsMediaOcr().available:
        pytest.skip("Windows has no text recogniser here")
    picture = Image.new("RGB", (900, 420), (18, 22, 32))
    draw, letters = ImageDraw.Draw(picture), ImageFont.truetype("segoeui.ttf", 15)
    places = {"New project": (40, 60), "Open folder": (220, 60), "Preferences": (400, 60), "Export as PDF": (40, 200), "Close": (700, 330)}
    for text, (left, top) in places.items():
        draw.rectangle((left - 16, top - 9, left + 120, top + 29), fill=(38, 48, 70))
        draw.text((left, top), text, font=letters, fill=(235, 238, 245))
    lines = read_words(picture)
    for text, (left, top) in places.items():
        across, down = find(picture, text, lines=lines).middle
        assert left - 16 <= across <= left + 120 and top - 9 <= down <= top + 29, text
    with pytest.raises(NotSeen):
        find(picture, "Delete account", lines=lines)


def test_without_a_handle_or_eyes_everything_stays_as_it_was():
    ui = UIAutomation(lambda: None)
    assert ui.sight is None and ui._seen(object(), "words") == ""


# ------------------------------------------------------------------ in chat
@pytest.fixture
def chat():
    """HAYAT without a brain, whose control tools see only the windows given here."""
    from app.runtime import build_runtime
    from app.tools.ui_automation import UI_TOOL_NAMES, register_ui_automation_tools

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)

    def windows(*shown, sight=None):
        for name in UI_TOOL_NAMES:
            runtime.registry._tools.pop(name, None)
        register_ui_automation_tools(runtime.registry, automation(*shown, sight=sight))
    try:
        yield lambda words: runtime.assistant.handle(words).response.display_text, windows, runtime
    finally:
        runtime.close()


def test_the_second_one_is_pressed_after_several_were_offered(chat):
    say, windows, runtime = chat
    first, second = Control("Remove", "Button"), Control("Remove", "Button")
    windows(Window("Accounts", [first, second, Control("Add", "Button")]))
    offered = say("click the Remove button in Accounts")
    assert offered == ("“Remove” is there 2 times in Accounts:\n\n- 1. Remove (button)\n- 2. Remove (button)\n\nWhich one do you mean? Say for example “the second one”.") and not first.pressed + second.pressed, offered
    assert say("the second one") == "I pressed **Remove** in Accounts." and second.pressed == ["invoke"] and not first.pressed
    say("the second one")                                                             # the offer is used up: nothing is pressed again
    assert second.pressed == ["invoke"] and not first.pressed
    assert say("click the last Remove button in Accounts") == "I pressed **Remove** in Accounts." and second.pressed == ["invoke", "invoke"]


def test_a_control_without_a_name_is_pressed_by_sight_in_chat(chat):
    say, windows, runtime = chat
    windows(Drawn("Score board", [Control("Close", "Button")]), sight=Looked(words="Home 3\nAway 1"))
    said = say("click the gear icon in Score board")
    assert said == ("I pressed **gear** in Score board. The program doesn't name it, so I found it by its words in the window's picture. The window changed after that."), said
    windows(Drawn("Score board", [Control("Close", "Button"), Control("New", "Button")]), sight=Looked(press=NotSeen("I looked at the window's picture and don't see 'Undo' in it.")))
    assert say("click Undo in Score board") == "I don't see “Undo” in Score board, neither by its name nor in its picture. It has: New."
    assert say("click Save in the ledger window") == "No window of “ledger” is open, so there was nothing to press. Once it is open, ask me again."
    windows(Drawn("Score board", [Control("Close", "Button")]), sight=Looked(words="Home 3\nAway 1"))
    assert say("what does the Score board window say?") == "**Score board** shows (read from its picture, so a letter may be wrong):\n\nHome 3\nAway 1"
