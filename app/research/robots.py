"""robots.txt read the way RFC 9309 says, which Python's urllib.robotparser does not.

urllib.robotparser applies the *first* rule in file order and reads `*` and `$` literally. So with

    User-agent: *
    Allow: /
    Disallow: /private/

it fetched /private/ (RFC 9309: the most specific rule wins, so /private/ is closed), and `Disallow: /*.pdf$`
never matched anything. Every HAYAT fetcher used it, so pages a publisher had closed to automated readers could be
read. This parser follows the RFC: the matching groups combined, the longest matching rule deciding, Allow winning a
tie, `*` and `$` as wildcards, percent-encoding normalised, and a verdict for a file that could not be read --
4xx means "no rules" (RFC 9309 2.3.1.3) and a server or network failure means "assume complete disallow" until it
can be read (2.3.1.4).
"""
from __future__ import annotations

import re
import math
from dataclasses import dataclass, field
from urllib.parse import quote, urlsplit

#: RFC 9309 2.5: a crawler must parse at least 500 KiB.
MAX_BYTES = 512 * 1024
#: A Crawl-delay longer than this is still obeyed, but only as "come back later", never as a minute-long sleep.
MAX_CRAWL_DELAY = 60.0

_SAFE = "/?=&*$%:@!,;+~-._()'[]"


def _normalise(path: str) -> str:
    """Percent-encode what RFC 3986 requires and upper-case existing escapes, so both sides compare alike."""
    # RFC 9309 2.2.2: unreserved ASCII escapes compare as their decoded byte.
    # Reserved escapes stay escaped: /a%2Fb must not become /a/b.
    def escape(match):
        char = chr(int(match.group(0)[1:], 16))
        return char if char.isascii() and (char.isalnum() or char in "-._~") else match.group(0).upper()
    path = re.sub(r"%[0-9a-fA-F]{2}", escape, path)
    return quote(path, safe=_SAFE)


@dataclass(frozen=True, slots=True)
class Rule:
    allow: bool
    pattern: str        # normalised
    written: str        # as the file has it, for explanations

    @property
    def text(self) -> str:
        return f"{'Allow' if self.allow else 'Disallow'}: {self.written}"

    def matches(self, path: str) -> bool:
        anchored = self.pattern.endswith("$")
        body = self.pattern[:-1] if anchored else self.pattern
        expression = ".*".join(re.escape(part) for part in body.split("*"))
        return re.match(expression + ("$" if anchored else ""), path, re.DOTALL) is not None


@dataclass(slots=True)
class Group:
    agents: list[str]
    rules: list[Rule] = field(default_factory=list)
    crawl_delay: float | None = None


def product_token(user_agent: str) -> str:
    """"AI-Research/1.0 (+local personal assistant)" -> "ai-research": the part robots.txt groups are matched on."""
    return (user_agent.split("/", 1)[0].split()[0] if user_agent.strip() else "").strip().lower()


class RobotsRules:
    """One origin's robots.txt, parsed, with the state it was read in.

    `state` is "parsed" (rules apply), "unavailable" (4xx, or too many redirects: no rules apply) or "unreachable"
    (server or network failure: everything is disallowed until the file can be read)."""

    def __init__(self, groups: list[Group] | None = None, sitemaps: list[str] | None = None, *,
                 state: str = "parsed", detail: str = "") -> None:
        self.groups = groups or []
        self.sitemaps = sitemaps or []
        self.state = state
        self.detail = detail

    @classmethod
    def unavailable(cls, detail: str = "") -> RobotsRules:
        return cls(state="unavailable", detail=detail)

    @classmethod
    def unreachable(cls, detail: str = "") -> RobotsRules:
        return cls(state="unreachable", detail=detail)

    @classmethod
    def parse(cls, text: str | bytes) -> RobotsRules:
        if isinstance(text, bytes):
            text = text[:MAX_BYTES].decode("utf-8", "replace")
        text = text[:MAX_BYTES].lstrip("﻿")
        groups: list[Group] = []
        sitemaps: list[str] = []
        current: Group | None = None
        last_was_agent = False
        for raw in re.split(r"\r\n|\r|\n", text):
            line = raw.split("#", 1)[0].strip()
            name, colon, value = line.partition(":")
            if not colon:
                continue
            name, value = name.strip().lower(), value.strip()
            if name == "user-agent":
                if current is None or not last_was_agent:
                    current = Group([])
                    groups.append(current)
                current.agents.append(value.lower())
                last_was_agent = True
                continue
            last_was_agent = False
            if name == "sitemap":
                if value:
                    sitemaps.append(value)
            elif current is None:
                continue                      # rules before any user-agent line belong to no group
            elif name in {"allow", "disallow"}:
                if not value:
                    continue                  # "Disallow:" with nothing after it closes nothing
                written = value
                if not value.startswith(("/", "*")):
                    value = "/" + value
                current.rules.append(Rule(name == "allow", _normalise(value), written))
            elif name == "crawl-delay":
                try:
                    delay = float(value)
                except ValueError:
                    continue
                if math.isfinite(delay) and delay >= 0:
                    current.crawl_delay = max(current.crawl_delay or 0.0, delay)
        return cls(groups, sitemaps)

    def groups_for(self, user_agent: str) -> list[Group]:
        """The groups naming this agent (all of them, combined), else the "*" group (RFC 9309 2.2.1).

        The product token must match exactly, ignoring case. A looser "the name appears in our token" match (what
        urllib.robotparser does) would let a group written for some other bot, say "research", open what "*" closed."""
        token = product_token(user_agent)
        named = [group for group in self.groups if any(agent != "*" and agent == token for agent in group.agents)]
        if named:
            return named
        return [group for group in self.groups if "*" in group.agents]

    def verdict(self, user_agent: str, url: str) -> tuple[bool, str]:
        """(allowed, why): the deciding rule as written, or the state that decided."""
        parts = urlsplit(url)
        path = parts.path or "/"
        if path == "/robots.txt":
            return True, "robots.txt itself is always readable"
        if self.state == "unreachable":
            return False, f"robots.txt could not be read ({self.detail or 'no answer'})"
        if self.state == "unavailable":
            return True, f"no robots.txt rules ({self.detail or 'not found'})"
        target = _normalise(path + (f"?{parts.query}" if parts.query else ""))
        best: Rule | None = None
        for group in self.groups_for(user_agent):
            for rule in group.rules:
                if not rule.matches(target):
                    continue
                if best is None or len(rule.pattern) > len(best.pattern) or (
                        len(rule.pattern) == len(best.pattern) and rule.allow and not best.allow):
                    best = rule
        if best is None:
            return True, "no rule applies"
        return best.allow, best.text

    def crawl_delay(self, user_agent: str) -> float | None:
        delays = [group.crawl_delay for group in self.groups_for(user_agent) if group.crawl_delay is not None]
        return max(delays) if delays else None
