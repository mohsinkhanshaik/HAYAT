""""Is GitHub down?" (app/research/site_status.py): tried from here, and the operator's own status page. No network here."""
from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest

from app.intent.router import IntentRouter
from app.research.fetcher import RobotsDisallowed
from app.research.site_status import SERVICES, SiteStatus, known, register_site_status_tools, report_lines, status_request
from app.session import SessionState

QUIET = b'<div class="page-status status-none"><span class="status font-large">All Systems Operational</span></div><div data-component-status="operational"><span class="name">Git</span></div>'
TROUBLE = (b'<div class="unresolved-incidents"><div class="unresolved-incident impact-major"><div class="incident-title"><a class="actual-title" href="/x">Incident with Actions</a></div>'
           b'<div class="updates"><div class="update"><strong>Investigating</strong> - We are looking into failing runs.</div></div></div></div>'
           b'<div data-component-status="major_outage"><span class="name">Actions</span></div><div data-component-status="operational"><span class="name">Pages</span></div>')


class Web:
    """Pages by address; anything else can't be found."""

    def __init__(self, **pages) -> None:
        self.pages, self.asked = {key.replace("__", "."): value for key, value in pages.items()}, []

    def fetch(self, url, max_bytes=0, accept=None, timeout=None):
        self.asked.append(url)
        found = next((value for part, value in self.pages.items() if part in url), OSError(f"Host could not be resolved: {url}"))
        if isinstance(found, Exception):
            raise found
        if isinstance(found, int):
            raise httpx.HTTPStatusError("x", request=httpx.Request("GET", url), response=httpx.Response(found, request=httpx.Request("GET", url)))
        return SimpleNamespace(status_code=200, content=found)


def _say(name: str, web: Web) -> str:
    return report_lines(SiteStatus(lambda: web).check(name))


@pytest.mark.parametrize(("text", "name"), [
    ("Is GitHub down?", "GitHub"), ("is bbc.com down?", "bbc.com"), ("is youtube down for everyone or just me?", "youtube"), ("github status", "github"), ("what's the status of discord?", "discord"), ("is reddit having problems?", "reddit"),
    ("why is spotify not working?", "spotify"), ("why can't I open netflix?", "netflix"), ("does zoom work today?", "zoom"), ("can you check whether gmail is working?", "gmail"), ("discord is down", "discord"), ("is my-shop.co.uk up?", "my-shop.co.uk"),
])
def test_how_people_ask(text, name):
    assert status_request(text) == {"name": name} and IntentRouter(None).route(text, SessionState()).entities["plain_steps"] == [("site_status", {"name": name})]


@pytest.mark.parametrize("text", ["is the lift working?", "is my computer working?", "is it down?", "is bitcoin down today?", "is apple down today?", "order status", "what's the status of my invoice?", "is the camera on?", "is the server down?", "how does zoom work?",
                                  "is my download finished?", "what's your status?"])
def test_other_questions_about_down_and_working(text):
    assert status_request(text) is None


def test_a_site_that_answers_and_a_quiet_status_page():
    web = Web(githubstatus__com=QUIET, github__com=b"<html>")
    assert _say("github", web).startswith("GitHub is up: it answers from here in 0.0 seconds.\n\nIts own status page says: “All Systems Operational”.\nStatus page: https://www.githubstatus.com/")
    assert web.asked == ["https://github.com/", "https://www.githubstatus.com/"]


def test_the_operators_trouble_is_told_also_when_the_site_answers():
    text = _say("GitHub", Web(githubstatus__com=TROUBLE, github__com=b"<html>"))
    assert "Its own status page reports trouble." in text and "- Incident with Actions (Investigating)" in text and "Affected: Actions." in text and "Pages" not in text
    summary = json.dumps({"status": {"indicator": "minor", "description": "Partial System Outage"}, "components": [{"name": "Hub", "status": "partial_outage"}, {"name": "Build", "status": "operational"}],
                          "incidents": [{"name": "Slow pulls", "status": "identified", "incident_updates": [{"body": "Found."}]}]}).encode()
    text = _say("docker hub", Web(dockerstatus__com=summary, docker__com=b"<html>"))
    assert "reports trouble: “Partial System Outage”." in text and "- Slow pulls (Identified)" in text and "Affected: Hub." in text and text.endswith("Status page: https://www.dockerstatus.com/")


def test_what_does_not_answer():
    assert _say("nowhere.example.org", Web(**{"https://example__com/": b"ok"})) == "There is no server under the name nowhere.example.org: it is misspelled, or the address is no longer in use."
    slow = Web(**{"shop__example__org": httpx.ConnectTimeout("timed out"), "https://example__com/": b"ok"})
    assert _say("shop.example.org", slow) == "shop.example.org doesn't answer from here (it took longer than 12 seconds), while other sites do."
    assert _say("bbc.com", Web()).startswith("Nothing answers from this computer at the moment, not bbc.com and not another site I tried. That points to your own connection")
    between = _say("github", Web(githubstatus__com=QUIET, github__com=httpx.ConnectTimeout("timed out")))
    assert between.startswith("GitHub doesn't answer from here") and "so the trouble may lie between you and it." in between


@pytest.mark.parametrize(("answer", "part"), [(503, "answers with an error of its own (HTTP 503), so the trouble is on its side"), (403, "though it turns programs like me away (HTTP 403)"), (404, "that page doesn't exist (HTTP 404)."),
                                              (RobotsDisallowed("robots.txt disallows retrieval"), "is up: its server answers from here")])
def test_every_answer_is_told_for_what_it_is(answer, part):
    assert part in _say("shop.example.org", Web(shop__example__org=answer))


def test_the_list_of_services():
    names = [name for names, *_rest in SERVICES for name in names]
    assert len(names) == len(set(names)) and all(site.startswith("https://") and page.startswith("https://") for _names, site, page in SERVICES)
    assert known("https://www.github.com/x") == ("github.com", "https://www.github.com/x", "https://www.githubstatus.com/") and known("gmail")[2] == "" and known("the lift") is None
    with pytest.raises(ValueError, match="I don't know the web address"):
        SiteStatus(lambda: Web()).check("the lift")


def test_in_the_chat():
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        runtime.registry._tools.pop("site_status")
        register_site_status_tools(runtime.registry, SiteStatus(lambda: Web(githubstatus__com=QUIET, github__com=b"<html>")))
        assert runtime.assistant.handle("Is GitHub down?").response.display_text.startswith("GitHub is up: it answers from here")
    finally:
        runtime.close()
