"""The day's news (app/intelligence/headlines.py): asked for in a word, read from two outlets' feeds, and never a search for what was said before.

On 2026-12-24 "yaar aaj bahut thak gaya hoon" was followed by "news": eight web searches went out for the private remark, and "what's in the news today?"
took 20 seconds."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.intelligence.headlines import OUTLETS, Headlines, ago, asks_for_headlines, chosen_story, headlines_request, report_lines, same_story
from app.intent.live_web import needs_live_web
from app.research.subject import is_a_remark, resolve_query, subject_from_history

NOW = datetime(2026, 12, 24, 18, 0, tzinfo=UTC)


@pytest.mark.parametrize("text", [
    "news", "News?", "headlines", "the news", "latest news", "today's headlines", "what's in the news today?", "What is the latest news?", "show me the news", "read me the headlines please",
    "any news today?", "breaking news", "top stories", "top 5 headlines", "world news", "What's happening in the world?", "what is going on in the world right now", "What happened in the world today?",
    "hey hayat, what's on the news", "give me a news update", "catch me up on the news", "What is happening around the world?", "is there any news today",
])
def test_the_news_is_asked_for(text):
    assert headlines_request(text)["tool"] == "news_headlines", text


@pytest.mark.parametrize("text", [
    "any news?", "good news!", "Good news, I got the job", "bad news", "any news from the dentist?", "news about Tesla", "tech news", "news from Kenya", "what is happening in Sudan?", "what's happening?",
    "write a news article", "cancel the news", "analyze the world situation", "what's new?", "is the news true?", "what does headline inflation mean?", "", "the headline of my article",
])
def test_these_are_no_request_for_the_day(text):
    assert not asks_for_headlines(text), text


def test_the_number_asked_for():
    assert headlines_request("top 5 headlines")["arguments"] == {"count": 5} and headlines_request("news")["arguments"] == {}


def _row(title, hours, number):
    return {"title": title, "url": f"https://news.example/{number}", "observed_at": (NOW - timedelta(hours=hours)).isoformat()}


def _manager(rows, **fetched):
    kept = {feed: {"events": {str(i): row for i, row in enumerate(found)}} for feed, found in zip(OUTLETS, rows, strict=True)}
    return SimpleNamespace(store=SimpleNamespace(latest=lambda feed: kept.get(feed)), refresh=lambda feeds: {"sources": [], **fetched})


STORIES = (
    [_row("Ferry sinks off the coast of Norland", 1, 1), _row("Parliament of Norland passes budget", 3, 2), _row("Old story about a lighthouse", 80, 3)],
    [_row("Dozens rescued as ferry sinks off Norland coast", 0.5, 4), _row("Vaccines reach remote islands", 20, 6), _row("Farmers block roads in Southmark [updated]", 5, 5)],
)


def test_each_outlets_main_stories_in_turn_and_each_story_once():
    value = Headlines(_manager(STORIES), clock=lambda: NOW).read(count=4)
    assert [row["title"][:12] for row in value["headlines"]] == ["Ferry sinks ", "Parliament o", "Vaccines rea", "Farmers bloc"]
    assert value["headlines"][0]["outlets"] == ["BBC News", "Al Jazeera"] and same_story(STORIES[0][0]["title"], STORIES[1][0]["title"])
    said = report_lines(value)
    assert said[0] == "In the news now (6:00 PM):" and said[2] == "1. [Ferry sinks off the coast of Norland](https://news.example/1) — BBC News and Al Jazeera, 60 minutes ago"
    assert said[4].endswith("— Al Jazeera, 20 hours ago") and "Southmark (updated)" in said[5]
    more = Headlines(_manager(STORIES), clock=lambda: NOW).read(count=8)
    assert more["headlines"][-1]["title"].startswith("Old story")                    # an old one only when the new ones don't fill the list
    assert value["source"].startswith("BBC News and Al Jazeera, their public")


def test_a_link_has_no_tracking_tail():
    """Al Jazeera's robots.txt closes "?traffic_source=" to readers, the page itself is open ("more about 2", live, 2026-12-24)."""
    rows = ([{**_row("Parliament of Norland passes budget", 3, 2), "url": "https://www.bbc.com/news/articles/c1?at_medium=RSS&at_campaign=rss"}],
            [{**_row("Vaccines reach remote islands", 2, 6), "url": "https://www.aljazeera.com/news/2026/12/24/vaccines?traffic_source=rss"}])
    value = Headlines(_manager(rows), clock=lambda: NOW).read()
    assert [row["url"] for row in value["headlines"]] == ["https://www.bbc.com/news/articles/c1", "https://www.aljazeera.com/news/2026/12/24/vaccines"]


def test_an_outlet_that_could_not_be_read_is_named():
    failed = _manager(STORIES, sources=[{"feed": "news_aljazeera", "status": "failed"}, {"feed": "news_bbc_world", "status": "ok"}])
    assert "Al Jazeera could not be read just now." in report_lines(Headlines(failed, clock=lambda: NOW).read())
    for fetched, why in (({"offline": True}, "offline"), ({"refresh_in_progress": True}, "at this moment"), ({}, "none of them")):
        with pytest.raises(LookupError, match=why):
            Headlines(_manager(([], []), **fetched), clock=lambda: NOW).read()


def test_how_long_ago():
    assert [ago((NOW - timedelta(minutes=minutes)).isoformat(), NOW) for minutes in (0.5, 12, 60 * 5, 60 * 50)] == ["just now", "12 minutes ago", "5 hours ago", "2 days ago"]
    assert ago("", NOW) == "" == ago((NOW + timedelta(days=1)).isoformat(), NOW)


def test_the_story_that_is_meant():
    reply = "\n".join(report_lines(Headlines(_manager(STORIES), clock=lambda: NOW).read(count=4)))
    meant = {"more about 2": 2, "tell me more about the third one": 6, "2": 2, "open the first story": 1, "the last one": 5, "What about number 4?": 5, "Tell me more about the Southmark story": 5, "more on vaccines": 6}
    assert {text: chosen_story(text, reply) for text in meant} == {text: f"https://news.example/{number}" for text, number in meant.items()}
    for text in ("more about 9", "more about cats", "thanks", "what's the weather in Oslo?", "more about Norland"):          # two stories speak of Norland
        assert chosen_story(text, reply) == "", text
    assert chosen_story("more about 2", "1. [One](https://a.example/1)\n2. [Two](https://a.example/2)") == ""                    # not a list of headlines


# ------------------------------------------------------------------------------------------------ a private remark is never searched
def test_a_remark_is_no_subject():
    history = [{"role": "user", "content": "Who won the chess world cup in 2025?"}, {"role": "assistant", "content": "…"}, {"role": "user", "content": "yaar aaj bahut thak gaya hoon"}]
    assert is_a_remark("yaar aaj bahut thak gaya hoon") and is_a_remark("I'm so tired today") and is_a_remark("thanks a lot")
    assert not is_a_remark("Tesla ka share price kya hai") and not is_a_remark("the war in Sudan") and not is_a_remark("Am I allowed to park there?")
    assert resolve_query("news", history) == "world news today"
    assert "thak" not in subject_from_history(history, "search the web") and "chess" in subject_from_history(history, "search the web")


@pytest.mark.parametrize("text", [
    "Good news! I got the job", "bad news: my car broke down", "great news", "I have good news for you", "We've got some exciting news, we're having a baby", "no news is good news", "any news from my boss?",
    "Any news from the landlord?", "is there any word from the dentist?",
])
def test_told_news_is_not_searched(text):
    assert needs_live_web(text) is None, text


@pytest.mark.parametrize("text", [
    "any news on the strike in France?", "Is there any good news about the ozone layer?", "news about the merger of Kraft and Heinz", "tech news", "Good news! What's the weather in Oslo right now?", "latest news from Kenya",
])
def test_asked_news_still_is(text):
    assert needs_live_web(text) is not None, text


def test_the_whole_chat(monkeypatch):
    from app.runtime import build_runtime

    read = Headlines.read
    monkeypatch.setattr(Headlines, "read", lambda self, count=8: read(Headlines(_manager(STORIES), clock=lambda: NOW), count))
    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        searched = []
        monkeypatch.setattr(type(runtime.assistant), "_research_in_background", lambda self, text, **more: searched.append(text) or "searching")
        say = lambda text: runtime.assistant.handle(text).response.display_text
        say("I'm so tired today")
        assert "1. [Ferry sinks" in say("news") and "Source: BBC News" in say("what's in the news today?") and not searched
        chosen = runtime.assistant._read_in_topic(runtime.intent_router.route("more about 2", runtime.session), SimpleNamespace(original="more about 2", anchored="", query=""))
        assert chosen.goal == "Summarize https://news.example/2" and chosen.intent.name == "BROWSER"
    finally:
        runtime.close()
