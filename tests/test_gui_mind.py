"""The Mind window: status that follows the tab, topic buttons that need a selection, and a way to each stage's help.

2026-12-20: the window opened on Topics under the Development tab's "A stage counts only when ..." line, offered
"Make current" and "Merge into the current topic" with nothing selected, and said what moves a stage without a way
to get there.
"""
from __future__ import annotations

import queue
import time
from types import SimpleNamespace

import pytest


class Topics:
    def __init__(self, items=()):
        self.items = list(items)

    def stats(self):
        return {"decisions": 0, "topics": len(self.items), "conversations": 1, "anchored_follow_ups": 0,
                "topics_returned_to": 0, "flagged_wrong": 0, "owner_checked_accuracy": None}

    def topics(self, _session, _limit):
        return self.items

    def recent_decisions(self, _session, _limit):
        return []

    def messages(self, _topic, _limit):
        return []


def _stage(number, name, passed, threshold=10.0, value=4.0):
    return {"number": number, "name": name, "measure": f"{name.lower()} measure", "value": value,
            "threshold": threshold, "passed": passed, "detail": f"{name} detail", "source": "records",
            "next_step": f"Do more {name.lower()}. Still needed: {value:g} of the {threshold:g} it needs."}


class Development:
    def assess(self):
        stages = [_stage(1, "Observation", True, 100, 120), *(_stage(n, f"Stage {n}", True) for n in range(2, 8)),
                  _stage(8, "Prediction", False), *(_stage(n, f"Stage {n}", False) for n in range(9, 13))]
        return {"stages": stages, "stage_reached": 7, "stage_name": "Stage 7", "working_on": "Prediction",
                "rule": "A stage counts only when it and every earlier stage pass their measured threshold."}


@pytest.fixture
def mind(shared_tk):
    from app.gui_mind import MindWindow
    from app.gui_theme import Palette
    from tests.conftest import close_window, open_window

    owner = open_window(shared_tk, "1100x780-4000-4000")
    posted, shown = queue.Queue(), []

    class GUI(Palette):
        pass

    gui = GUI()
    gui.root = owner
    gui.runtime = SimpleNamespace(topics=Topics([{"topic_id": "t1", "current": False, "title": "Solar suppliers",
                                                  "messages": 3, "status": "open", "open_task": False,
                                                  "updated_at": "2026-12-20T10:00:00", "words": ["solar"]}]),
                                  development=Development())
    gui._post = lambda function, *arguments: posted.put((function, arguments))
    gui.show_view = shown.append
    window = MindWindow(gui)

    def settle(done, seconds=6.0):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            while not posted.empty():
                function, arguments = posted.get()
                function(*arguments)
            window.update()
            if done():
                return
            time.sleep(.01)
        raise AssertionError("the Mind window did not settle")

    window.geometry("1100x780-4000-4000")
    try:
        yield SimpleNamespace(window=window, settle=settle, shown=shown)
    finally:
        window.close()
        close_window(owner)


def _tab(window, name):
    window.tabs.select(window.pages[name])
    window.update()


def test_the_status_line_follows_the_tab(mind):
    window = mind.window
    mind.settle(lambda: window.stages)
    _tab(window, "Topics")
    assert window.status.cget("text").startswith("Select a topic")
    _tab(window, "Development")
    assert window.status.cget("text").startswith("A stage counts only when") and "Select a stage" in window.status.cget("text")
    _tab(window, "Forecasts")
    assert "Predictions HAYAT made" in window.status.cget("text")


def test_topic_buttons_wait_for_a_selection(mind):
    window = mind.window
    assert str(window.make_button.cget("state")) == "disabled" and str(window.merge_button.cget("state")) == "disabled"
    assert str(window.separate_button.cget("state")) == "disabled"
    window.topic_tree.selection_set("t1")
    window.update()
    assert str(window.make_button.cget("state")) == "normal" and str(window.merge_button.cget("state")) == "normal"
    assert str(window.separate_button.cget("state")) == "disabled"  # no message chosen
    empty = getattr(window.decision_tree, "_hayat_empty", None)
    assert empty is not None and empty.winfo_manager() == "place" and "Your messages appear here" in empty.cget("text")


def test_the_stage_being_worked_on_opens_with_a_way_to_help_it(mind):
    window = mind.window
    mind.settle(lambda: window.stages and window.stage_tree.selection())
    assert window.stage_tree.selection() == ("8",)  # the first stage not passed
    detail = window.stage_detail.get("1.0", "end")
    assert "What moves it: Do more prediction" in detail and "Still needed" in detail
    assert window.help_button.cget("text") == "Open Forecasts" and str(window.help_button.cget("state")) == "normal"
    window.help_button.invoke()
    window.update()
    assert window.tabs.tab(window.tabs.select(), "text") == "Forecasts"

    _tab(window, "Development")
    window.stage_tree.selection_set("1")
    window.update()
    window._show_stage()
    assert window.help_button.cget("text") == "Talk in chat"
    window.help_button.invoke()
    assert mind.shown == ["chat"]
    assert set(window.STAGE_HELP) == set(range(1, 13))


def test_round_the_clock_learning_is_switched_and_shown_here(shared_tk, tmp_path):
    from app.gui_mind import MindWindow
    from app.gui_theme import Palette
    from app.learning.always import LearningSwitch
    from app.learning.continuous import ContinuousLearner
    from tests.conftest import close_window, open_window

    owner = open_window(shared_tk, "1100x780-4000-4000")
    posted = queue.Queue()

    class GUI(Palette):
        pass

    gui = GUI()
    gui.root = owner
    learner = ContinuousLearner(root=tmp_path / "learning", cycle=lambda topic: None)
    gui.runtime = SimpleNamespace(topics=Topics(), development=Development(), learner=learner, authority=None)
    gui.runtime.learning_switch = switch = LearningSwitch(gui.runtime, interval=60)
    gui._post = lambda function, *arguments: posted.put((function, arguments))
    gui.show_view = lambda key: None
    window = MindWindow(gui)

    def until(done, seconds=15.0):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and not done():
            while not posted.empty():
                function, arguments = posted.get()
                function(*arguments)
            window.update()
            time.sleep(.01)
        assert done()

    try:
        _tab(window, "Memory & learning")
        assert window.always_button.cget("text") == "Learn 24/7: off" and window.learning_button.cget("text") == "Start learning now"
        assert "off." in window.learner_text.get("1.0", "2.0")
        learner.enqueue("how do tides form in the Bay of Fundy", source="open_question", priority=55)
        window.show_curiosity()
        until(lambda: "Bay of Fundy (research left it open)" in window.memory_detail.get("1.0", "end"))
        window.toggle_always()
        until(lambda: window.always_button.cget("text") == "Learn 24/7: on")
        assert switch.always and learner.running and window.learning_button.cget("text") == "Stop learning"
        assert "starts with HAYAT every time" in window.learner_text.get("1.0", "2.0") and "Round-the-clock" in window.status.cget("text")
        window.toggle_learning()                                   # stops now; the owner's word for the next start stays
        until(lambda: window.learning_button.cget("text") == "Start learning now")
        assert switch.always and "off for now; it starts with HAYAT" in window.learner_text.get("1.0", "2.0")
        window.toggle_always()
        until(lambda: window.always_button.cget("text") == "Learn 24/7: off")
        assert not switch.always and not learner.running
    finally:
        learner.stop(timeout=10)
        window.close()
        close_window(owner)
