"""Studios → Research access: the owner's research choices in a window, not only in chat (2026-11-21)."""
import time
from types import SimpleNamespace

import pytest

from app.research import access_routes


@pytest.fixture
def window(shared_tk, monkeypatch, tmp_path):
    from app.gui_research_access import ResearchAccessWindow
    from app.gui_theme import Palette

    monkeypatch.setattr(access_routes, "SETTINGS_FILE", tmp_path / "research-access.json")
    asked = []

    class Approvals:
        answer = True

        def authorize(self, tool, reason, arguments):
            asked.append((tool, arguments))
            return self.answer

    approvals = Approvals()
    research = SimpleNamespace(refresh_identity=lambda: "AI-Research/1.0",
                               knowledge=SimpleNamespace(access_history=lambda limit, host="": []))

    class GUI(Palette):
        pass

    gui = GUI()
    gui.root = shared_tk
    gui.runtime = SimpleNamespace(research=research, registry=SimpleNamespace(approvals=approvals))
    opened = ResearchAccessWindow(gui)
    opened.asked, opened.approvals = asked, approvals
    try:
        yield opened
    finally:
        opened.destroy()


def test_the_window_shows_the_saved_choices_and_saves_a_contact(window):
    assert window.robots.get() == "obey" and window.contact.get() == "" and not window.github.get()
    assert "No page has refused" in window.report.get("1.0", "end")
    window.contact.set("owner@example.org")
    assert window.save_contact() and access_routes.owner_settings()["contact"] == "owner@example.org"
    assert "research contact set" in window.status.get()
    window.contact.set("not a contact (x)")
    assert not window.save_contact() and "web address" in window.status.get()
    assert window.contact.get() == "owner@example.org"           # the saved value is shown again, not the bad one
    assert window.remove_contact() and access_routes.owner_settings()["contact"] == ""


def test_turning_robots_txt_off_asks_for_approval_and_a_no_keeps_it_obeyed(window):
    window.approvals.answer = False
    window.robots.set("skip_for_owner")
    assert not window.choose_robots()
    assert access_routes.owner_settings()["robots"] == "obey" and window.robots.get() == "obey"
    assert "approval" in window.status.get() and window.asked[-1][0] == "research_robots_choice"
    window.approvals.answer = True
    window.robots.set("skip_for_owner")
    assert window.choose_robots() and access_routes.owner_settings()["robots"] == "skip_for_owner"
    asked = len(window.asked)
    window.robots.set("obey")
    assert window.choose_robots() and access_routes.owner_settings()["robots"] == "obey" and len(window.asked) == asked


def test_github_sign_in_and_site_rules(window):
    window.github.set(True)
    assert window.toggle_github() and access_routes.owner_settings()["accounts"] == ["github"]
    window.github.set(False)
    assert window.toggle_github() and access_routes.owner_settings()["accounts"] == []
    window.domain.set("https://www.Example.org/page")
    window.delay.set("5")
    window.skip.set(True)
    assert window.add_rule() and access_routes.owner_settings()["domains"] == {"example.org": {"skip": True, "min_delay": 5.0}}
    assert "example.org" in window.rules.get("1.0", "end")
    window.delay.set("soon")
    assert not window.add_rule() and "number" in window.status.get()
    window.domain.set("example.org")
    assert window.remove_rule() and access_routes.owner_settings()["domains"] == {}


def test_check_runs_in_a_worker_and_shows_the_report(window, monkeypatch, shared_tk):
    monkeypatch.setattr(access_routes, "check_access", lambda research, url: {
        "research_access_view": True, "readable": False, "sentence": f"{url} answered with a Cloudflare check.",
        "robots": {"consulted": True, "allows": True, "rule": "no rule"}, "publisher": None})
    window.address.set("https://blocked.example.org/a")
    window.check()
    for _ in range(200):
        shared_tk.update()
        if "Cloudflare" in window.report.get("1.0", "end"):
            break
        time.sleep(.01)
    assert "https://blocked.example.org/a answered with a Cloudflare check." in window.report.get("1.0", "end")
    assert "robots.txt: allows it" in window.report.get("1.0", "end") and window.status.get() == "Checked just now."
