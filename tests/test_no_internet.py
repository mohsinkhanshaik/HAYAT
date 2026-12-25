"""What HAYAT says when the internet is gone or a public service has trouble: the reason in plain words, once, and what it knows itself marked as such."""
from __future__ import annotations

import httpx
import pytest

from app.observed_reply import _plain_error, explain_failure

GONE = "[Errno 11001] getaddrinfo failed"


@pytest.mark.parametrize(("error", "said"), [
    (f"ConnectError: {GONE}", "I can't reach the internet from this computer at the moment. Check the Wi-Fi or the router, then ask me again"),
    ("OSError: [WinError 10051] A socket operation was attempted to an unreachable network", "I can't reach the internet from this computer at the moment. Check the Wi-Fi or the router, then ask me again"),
    ("ReadTimeout: The read operation timed out", "the service it asks did not answer in time. Try again in a minute"),
    ("HTTPStatusError: Server error '503 Service Unavailable' for url 'https://api.worldbank.org/v2'", "the service it asks has trouble at the moment (503 Service Unavailable). Try again in a few minutes"),
    ("HTTPStatusError: Client error '429 Too Many Requests' for url 'https://x.org'", "the service it asks wants a pause after too many requests (429 Too Many Requests). Try again in a few minutes"),
    ("HTTPStatusError: Client error '404 Not Found' for url 'https://x.org'", "the service it asks answered with an error (404 Not Found)"),
    ("ValueError: Give as many labels as figures.", "draw chart failed: Give as many labels as figures."),
])
def test_connection_errors_in_plain_words(error, said):
    assert _plain_error("draw_chart", {}, error) == said


def test_a_question_and_a_request():
    history = [{"step": 1, "tool": "country_figures", "arguments": {}, "result": {"success": False, "error": f"ConnectError: {GONE}"}, "verification": {"passed": False}}]
    assert explain_failure("what is India's GDP?", history) == "I couldn't find that out: I can't reach the internet from this computer at the moment. Check the Wi-Fi or the router, then ask me again."


@pytest.fixture
def offline(monkeypatch):
    """A whole HAYAT without a connection: ``say(text)`` gives its reply, ``knows`` is what the brain says when it is asked."""
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)

    def gone(*_words, **_options):
        raise httpx.ConnectError(GONE)

    monkeypatch.setattr("app.intelligence.manager.internet_reachable", lambda: False)
    monkeypatch.setattr(runtime.research.fetcher, "fetch", gone)
    monkeypatch.setattr(runtime.research, "search", type("NoSearch", (), {"search": staticmethod(gone)})())
    try:
        yield runtime
    finally:
        runtime.close()


def test_without_a_connection(offline, monkeypatch):
    delivered = []
    monkeypatch.setattr(offline.research_jobs, "deliver", lambda job, text, **_options: delivered.append(text))
    say = lambda text: offline.assistant.handle(text).response.display_text
    away = "I can't reach the internet from this computer at the moment, so I couldn't look that up. Check the Wi-Fi or the router"
    assert say("what is India's GDP?") == say("how many people die of malaria each year?") == away + ", then ask me again."
    chart = say("draw a chart of the tallest buildings in the world")
    assert "I can't reach the internet from this computer" in chart and "Want me to look into it?" not in chart and "Errno" not in chart
    # With the brain there, what it knows is given and marked as not looked up; today's news is not guessed at.
    monkeypatch.setattr(offline, "model", object())
    monkeypatch.setattr(offline.assistant, "_conversation_reply", lambda text, **_options: f"[{text}] About 600,000.")
    assert say("how many people die of malaria each year?") == away + ".\n\nThis is what I know without looking it up:\n\n[how many people die of malaria each year?] About 600,000."
    assert say("who is the president of France at the moment?") == away + ", then ask me again."
    assert delivered == []                                               # one message, not a second one with the reason


def test_the_web_when_the_world_bank_has_no_figure(offline, monkeypatch):
    from types import SimpleNamespace

    from app.country_figures import CountryFigures, register_country_figures_tools

    offline.registry._tools.pop("country_figures")
    empty = SimpleNamespace(fetch=lambda url, *_most, **_options: SimpleNamespace(content=b'[{"lastupdated": "2026-12-16"}, []]'))
    register_country_figures_tools(offline.registry, CountryFigures(lambda: empty))
    searched = []
    monkeypatch.setattr(offline.assistant, "_research_in_background", lambda text, query="", **_options: searched.append(query) or "About $30 billion [1].")
    say = lambda text: offline.assistant.handle(text).response.display_text
    assert say("what is the GDP of North Korea?") == "The World Bank has no figure on GDP for North Korea. I searched the web instead.\n\nAbout $30 billion [1]."
    assert searched == ["what is the GDP of North Korea?"]
