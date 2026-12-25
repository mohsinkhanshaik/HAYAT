"""The day's headlines, straight from two of the news feeds HAYAT reads: BBC News and Al Jazeera.

"What's in the news today?" was a web search of 20 seconds, "what's happening in the world?" answered "0 event reports match World"
while the monitor was paused, and the single word "news" searched the web for whatever had been said before it (live, 2026-12-24).
The feeds are read as the Global intelligence monitor reads them (with their waiting times), so the stories stand on the map too. UN News closed
its feed to automated readers ("Disallow: */news/" in its robots.txt), so it is not one of them.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.research.deduplication import canonicalize_url

TOOL = "news_headlines"
#: Feed -> the outlet as people call it. The order of a feed is its editors' order: the main stories stand first.
OUTLETS = {"news_bbc_world": "BBC News", "news_aljazeera": "Al Jazeera"}
USUAL, MOST = 8, 20
_TITLE = "In the news now"
#: Older stories are left out as long as enough newer ones are there.
FRESH_HOURS = 36.0

_KIND = (r"(?:(?:the|a|some|any|my|all|latest|newest|today'?s|todays|current|recent|breaking|top|main|biggest|major|important|world|global|international|"
         r"morning(?:'s)?|evening(?:'s)?|daily|general|\d{1,2})\s+)*")
_NOUN = r"(?:news(?:\s+(?:headlines?|update|updates|briefing|summary|overview|stories|today))?|headlines?|(?:top|main|biggest|big)\s+stories)"
_WORLD = r"(?:in|from|around|across|of|all\s+(?:over|around))\s+(?:the\s+)?(?:whole\s+)?(?:world|globe)"
_WHEN = r"(?:today|now|right\s+now|just\s+now|this\s+(?:morning|afternoon|evening)|tonight|at\s+the\s+moment|currently|so\s+far|lately|these\s+days|recently)"
_TAIL = rf"(?:\s+{_WORLD})?(?:\s+{_WHEN})?(?:\s+please)?"
_ASKS = re.compile(
    r"(?i)^(?:(?:hey|hi|ok(?:ay)?|so|and|now|please|hayat)[\s,]+)*(?:(?:can|could|will|would)\s+you\s+(?:please\s+)?)?(?:"
    rf"(?:(?:show|give|tell|read|get|bring|fetch|list)\s+(?:me\s+|us\s+)?(?:about\s+)?|(?:what(?:'s|\s+is|\s+are)|whats)\s+|(?:is|are)\s+there\s+|"
    rf"i(?:'d\s+like|\s+want)\s+(?:to\s+(?:see|hear|read|know)\s+)?|let\s+me\s+(?:see|hear)\s+|(?:catch|update)\s+me\s+(?:up\s+)?on\s+)?{_KIND}{_NOUN}{_TAIL}"
    rf"|(?:what(?:'s|\s+is)|whats)\s+(?:(?:new|happening|going\s+on|up)\s+)?(?:in|on)\s+(?:the\s+)?(?:world\s+)?(?:news|headlines){_TAIL}"
    rf"|(?:what(?:'s|\s+is)|whats)\s+(?:new|happening|going\s+on|up)\s+(?:today\s+)?{_WORLD}(?:\s+{_WHEN})?"
    rf"|what\s+(?:has\s+)?happened\s+{_WORLD}(?:\s+{_WHEN})?"
    rf"|(?:is\s+there\s+|has\s+)?anything\s+(?:new|important|big)\s+(?:happen(?:ed|ing)\s+)?{_WORLD}(?:\s+{_WHEN})?"
    r")[\s.!?]*$")
#: "Good news!", "any news?" to somebody who waits for something, and "news" as an answer are no request for headlines.
_NOT_THE_DAY = re.compile(r"(?i)^\W*(?:any|some)\s+(?:good\s+|bad\s+)?(?:news|updates?)\W*$|\b(?:good|bad|great|sad|fake)\s+news\b")


def asks_for_headlines(text: str) -> bool:
    said = " ".join(str(text or "").replace("’", "'").split())
    return 0 < len(said) <= 120 and bool(_ASKS.match(said)) and not _NOT_THE_DAY.search(said)


def headlines_request(text: str) -> dict[str, Any] | None:
    """{"tool", "arguments"} for a plain question about the day's news, or None."""
    if not asks_for_headlines(text):
        return None
    count = re.search(r"\b(?:top|main|biggest|latest)\s+(\d{1,2})\b", str(text).casefold())
    return {"tool": TOOL, "arguments": {"count": max(3, min(int(count[1]), MOST))} if count else {}}


def _words(title: str) -> set[str]:
    """What a title is about, so that two outlets' titles for one story are recognised."""
    return {word[:5] for word in re.findall(r"[^\W\d_]{4,}", title.casefold())} - {
        "after", "again", "about", "what", "when", "which", "while", "with", "from", "over", "into", "says", "said", "their", "they", "this", "that", "have", "been",
        "will", "more", "than", "amid", "first", "years", "could", "where", "live", "video", "watch", "peopl", "news", "world", "were", "being", "major"}


def same_story(one: str, other: str) -> bool:
    first, second = _words(one), _words(other)
    shared = len(first & second)
    return shared >= 3 and shared >= 0.5 * min(len(first), len(second))


def ago(moment: str, now: datetime) -> str:
    """"40 minutes ago"; empty when the feed gave no time."""
    try:
        minutes = (now - datetime.fromisoformat(str(moment).replace("Z", "+00:00"))).total_seconds() / 60
    except (TypeError, ValueError):
        return ""
    if minutes < 0:
        return "just now" if minutes > -90 else ""
    if minutes < 1.5:
        return "just now"
    if minutes < 90:
        return f"{round(minutes)} minutes ago"
    hours = minutes / 60
    if hours < 36:
        return f"{round(hours)} hours ago"
    return f"{round(hours / 24)} days ago"


_ORDINALS = {word: number for number, word in enumerate(("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"), 1)}
_PICK = r"(?:(?:please|ok(?:ay)?|and|now|hayat)[\s,]+)*(?:(?:tell|give|show|read)\s+(?:me\s+|us\s+)?|open\s+|explain\s+|summari[sz]e\s+)?(?:(?:some\s+|a\s+(?:bit|little)\s+)?more\s+(?:about|on)\s+|details\s+(?:on|of|about)\s+|(?:what(?:'s|\s+is|\s+about)|about)\s+)?"
_BY_NUMBER = re.compile(rf"(?i)^{_PICK}(?:the\s+)?(?:(?:number|no\.?|story|headline|news|item|#)\s*)?(?P<which>\d{{1,2}}|{'|'.join(_ORDINALS)}|last)(?:st|nd|rd|th)?"
                        r"(?:\s+(?:one|story|headline|news|item|article))?(?:\s+about)?(?:\s+please)?[\s.!?]*$")
_BY_WORDS = re.compile(r"(?i)^(?:(?:please|ok(?:ay)?|and|now|hayat)[\s,]+)*(?:(?:tell|give|show|read)\s+(?:me\s+|us\s+)?)?(?:(?:some\s+|a\s+(?:bit|little)\s+)?more|details)\s+(?:about|on|of)\s+(?P<words>[^.!?]{3,80})[\s.!?]*$")
_A_STORY = re.compile(r"(?m)^\s*(\d{1,2})\.\s+\[(?P<title>[^\]\n]+)\]\((?P<url>https?://[^)\s]+)\)")


def chosen_story(text: str, reply: str) -> str:
    """The page of the story that is meant right after the headlines: "more about 2", "the third one", "tell me more about the Sudan story"; "" otherwise."""
    if not str(reply or "").startswith(_TITLE):
        return ""
    stories = [(match["title"], match["url"]) for match in _A_STORY.finditer(reply)]
    said = " ".join(str(text or "").replace("’", "'").split())
    if match := _BY_NUMBER.match(said):
        which = match["which"].casefold()
        number = len(stories) if which == "last" else _ORDINALS.get(which) or int(which)
        return stories[number - 1][1] if 0 < number <= len(stories) else ""
    if match := _BY_WORDS.match(said):
        wanted = _words(match["words"]) - {"story", "headl", "artic", "thing", "piece"}
        found = [url for title, url in stories if wanted and wanted <= _words(title)]
        return found[0] if len(found) == 1 else ""
    return ""


class Headlines:
    def __init__(self, manager: Any, clock: Any = None) -> None:
        self.manager = manager
        self.clock = clock or (lambda: datetime.now().astimezone())

    def _stories(self, feed: str, now: datetime) -> list[dict[str, Any]]:
        """The stored stories of one outlet, in its own order; old ones last."""
        kept = self.manager.store.latest(feed)
        rows = []
        for row in ((kept or {}).get("events") or {}).values():
            title, url = " ".join(str(row.get("title") or "").split()), str(row.get("url") or "")
            if not title or not url.startswith(("https://", "http://")):
                continue
            try:
                hours = (now - datetime.fromisoformat(str(row.get("observed_at")).replace("Z", "+00:00"))).total_seconds() / 3600
            except (TypeError, ValueError):
                hours = FRESH_HOURS + 1
            url = canonicalize_url(url)                                 # without "?traffic_source=rss", which Al Jazeera's robots.txt closes to readers
            rows.append({"title": title, "url": url, "outlets": [OUTLETS[feed]], "published_at": row.get("observed_at") or "", "old": hours > FRESH_HOURS})
        return [row for row in rows if not row["old"]] + [row for row in rows if row["old"]]

    def read(self, count: int = USUAL) -> dict[str, Any]:
        """The outlets' main stories in turn, each story once."""
        count = max(3, min(int(count), MOST))
        fetched = self.manager.refresh(list(OUTLETS))
        problems = [f"{OUTLETS[row['feed']]} could not be read just now" for row in fetched.get("sources") or []
                    if row.get("feed") in OUTLETS and row.get("status") in {"failed", "skipped_offline", "not_reached", "still_fetching", "waiting_after_failure", "waiting_after_outage"}]
        now = self.clock()
        waiting = {feed: self._stories(feed, now) for feed in OUTLETS}
        stories: list[dict[str, Any]] = []
        for old in (False, True):                                       # yesterday's only when today's don't fill the list
            queues = {feed: [row for row in rows if row["old"] is old] for feed, rows in waiting.items()}
            while len(stories) < count and any(queues.values()):
                for queue in queues.values():
                    if not queue or len(stories) >= count:
                        continue
                    story = queue.pop(0)
                    if twin := next((kept for kept in stories if same_story(kept["title"], story["title"])), None):
                        twin["outlets"] += [name for name in story["outlets"] if name not in twin["outlets"]]
                        continue
                    stories.append(story)
        if not stories:
            reason = "this computer is offline" if fetched.get("offline") else "the feeds are being read at this moment" if fetched.get("refresh_in_progress") else "none of them could be read"
            raise LookupError(f"I have no headlines yet: {reason}. Ask me again in a minute.")
        names = [name for name in OUTLETS.values() if any(name in story["outlets"] for story in stories)]
        return {"explore": "headlines", "headlines": [{key: value for key, value in story.items() if key != "old"} for story in stories], "read_at": now.isoformat(timespec="seconds"),
                "problems": problems, "source": _joined(names) + ", their public news feeds",
                "basis": "These are the outlets' own titles; I haven't checked the stories."}


def _joined(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""


def report_lines(value: dict[str, Any]) -> list[str]:
    now = datetime.fromisoformat(value["read_at"])
    lines = [f"{_TITLE} ({now.strftime('%I:%M %p').lstrip('0')}):", ""]
    for number, story in enumerate(value["headlines"], 1):
        title = story["title"].replace("[", "(").replace("]", ")")
        when = ago(story["published_at"], now)
        lines.append(f"{number}. [{title}]({story['url']}) — {_joined(story['outlets'])}{f', {when}' if when else ''}")
    lines.append("")
    if value.get("problems"):
        lines.append(_joined(value["problems"]) + ".")
    lines.append("Say “more about 2” for one of them, or “what's happening in Sudan?” for a place.")
    return lines


def register_headlines_tool(registry: Any, manager: Any) -> None:
    registry.register(
        TOOL,
        "The day's headlines from BBC News and Al Jazeera: the main stories of each outlet, newest first, with outlet, age and link. For \"what's in the news?\", "
        "\"any headlines today?\", \"what's happening in the world?\"; not for news about one company, person or topic.",
        {"type": "object", "properties": {"count": {"type": "integer", "minimum": 3, "maximum": MOST, "description": "How many headlines"}}, "additionalProperties": False},
        "low", "public_web_read", Headlines(manager).read)
