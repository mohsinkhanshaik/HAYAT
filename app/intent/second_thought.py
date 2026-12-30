"""A second thought about the tool a rule has chosen, from what the trained chooser knows about such messages.

HAYAT's rules (app/intent/router.py) are quick and exact for the sentences they were written for. Beyond those they guess by single
words, and a guess ran as if it were certain: "i need to earn 600 extra next month, i can paint walls ..." was answered from the business
books ("Your books are empty so far"), "how old is my newest file?" with web pages about finding old files, "find me a second-hand bike
shop in Utrecht" by the tool that looks for business customers (app/evaluation/real_use.py, 28 December 2026).

``doubt`` compares: is another tool, or none at all, far likelier for this message than the one the rule chose? Only then the brain gets
the message instead, with its tools and the whole conversation in front of it, and with the rule's tool among the suggestions. Nothing
is refused here and no tool is started; a rule keeps every message the chooser is not sure about.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

#: Tools that go to the web for an answer; "research" is what a rule means when it sends a question there itself.
WEB = frozenset({"research_topic", "web_search", "wide_web_search", "page_read", "public_web_fetch", "browser_read_page", "paper_research", "public_person_research",
                 "tor_web_research", "onion_research", "mcp_zero_cost_web_research", "research_service", "research_browser_handoff", "news_headlines", "price_comparison_engine"})
#: The person says where to look: no second thought about that.
SEARCH_ASKED = re.compile(r"(?i)\b(?:search(?:\s+for)?|look(?:ing)?\s+(?:it|this|that|them)?\s*up|google|research|on\s+the\s+(?:web|internet)|online|sources?|cite|links?|websites?|wikipedia)\b")

#: Tools that rules reach by single words ("how much", "camera", "my file", an address in the text). On 5,271 messages written for one tool each,
#: which no rule had seen, a rule planned something for 1,265: the right tool for 17 %, one from another area altogether for 61 %, and these made
#: most of the mistakes ("research_topic" 447 times, right for 1 %). On sentences the rules were written with they are right 96 % of the time.
GUESSED = frozenset({"research_topic", "page_read", "camera_status", "camera_observe", "table_question", "books_question", "capture_web_page", "business_ideas",
                     "download_public_file", "ui_click", "network_router", "page_data", "read_file", "incident_snapshot", "play_video", "search_play_video"})
#: (how likely the other tool has to be, how many times likelier than the rule's) before a rule is doubted: for those tools, and for every other one.
#: Measured: 69 % of the choices from another area are doubted, and 2 % of the right ones (docs/core-brain-2026-12-28.md).
LOOSE, STRICT = (.25, 5.0), (.95, 200.0)
#: Messages of this many words or fewer are commands the rules were written for ("mute", "show my wallet").
SHORT = 3


def doubt(text: str, chosen: Iterable[str], likely: Mapping[str, float]) -> str:
    """The tool that fits the message far better than those the rule chose ("(talk)": none at all), "" when there is no good reason to doubt."""
    chosen = set(chosen)
    if not likely or not chosen or len(str(text or "").split()) <= SHORT:
        return ""
    to_the_web = bool(chosen & WEB)
    if to_the_web and SEARCH_ASKED.search(text):
        return ""
    known = [name for name in chosen if name in likely]
    if not known and not to_the_web:
        return ""                                           # a tool the chooser has never seen: it cannot compare
    rule = sum(likely.get(name, 0.0) for name in (chosen | WEB if to_the_web else chosen))
    best = max(likely, key=likely.__getitem__)
    if best in chosen or to_the_web and best in WEB:
        return ""
    sure, times = LOOSE if chosen & (GUESSED | WEB) else STRICT
    return best if likely[best] >= sure and rule * times <= likely[best] else ""
