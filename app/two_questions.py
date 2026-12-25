"""Two questions in one message: "What's the time in Nairobi and how many people live there?"

Read as one sentence it fitted no rule, so the whole of it went to a web search: 24 seconds, and neither answer (live,
2026-12-24). Each half is routed on its own. When both can be answered at once (the clock, the calendar, a sum, an
official figure, a price, the weather, his own books), the reply gives both, in the order they were asked; when one of
them can't be found out, it says so and still gives the other. Everything else stays one message for the brain.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

_ASKS = (r"(?:what(?:['’]?s|\s+(?:is|are|was|were|time|day|date|will|does|do|did|about))?|which|who(?:['’]?s)?|when(?:['’]?s)?|where(?:['’]?s)?|how(?:['’]?s)?|"
         r"is|are|was|were|does|do|did|can\s+you\s+(?:tell|show)|will|tell\s+me|show\s+me)\b")
_BREAK = re.compile(rf"(?:\s*\?+\s*(?:(?:and|also|oh)[\s,]+)*|\s*,?\s+(?:and|plus|but)\s+(?:also\s+)?|\s*;\s*(?:and\s+)?(?:also\s+)?)(?={_ASKS})", re.I)
#: "What time is it in Tokyo and in London?": one question about two places.
_TWO_PLACES = re.compile(r"^(?P<head>.+?\b(?P<at>in|for|of|at)\s+)(?P<first>[^\W\d_][\w'’. -]{1,30}?),?\s+and\s+(?:also\s+)?(?:in|for|of|at)\s+(?P<second>[^\W\d_][\w'’. -]{1,30}?)\s*[?.!]*$", re.I)
#: "What's the weather in Oslo and London?", but not "in Trinidad and Tobago".
_THE_SAME = re.compile(r"^(?P<head>.*?\b(?:time|weather|temperature|rain\w*|snow\w*|sunny|hot|cold|warm|sun\s+(?:rises?|sets?)|sunrise|sunset|people|inhabitants|population)\b.*?\s(?P<at>in|of|at)\s+)(?P<first>[^\W\d_][\w'’. -]{1,30}?)\s+and\s+(?P<second>[^\W\d_][\w'’. -]{1,30}?)(?P<when>\s+(?:today|tomorrow|tonight|now|right\s+now|at\s+the\s+moment|this\s+week(?:end)?))?\s*[?.!]*$", re.I)
ONE_PLACE = re.compile(r"(?i)\b(?:trinidad\s+and\s+tobago|antigua\s+and\s+barbuda|bosnia\s+and\s+herzegovina|(?:saint|st\.?)\s+kitts\s+and\s+nevis|s[aã]o\s+tom[eé]\s+and\s+pr[ií]ncipe|turks\s+and\s+caicos|the\s+grenadines|wallis\s+and\s+futuna|"
                       r"brighton\s+and\s+hove|newfoundland\s+and\s+labrador|jammu\s+and\s+kashmir|andaman\s+and\s+nicobar|tyne\s+and\s+wear|hammersmith\s+and\s+fulham|kensington\s+and\s+chelsea|perth\s+and\s+kinross|dumfries\s+and\s+galloway|bath\s+and\s+north\s+east)\b")
_PLACE = re.compile(r"\b(?:in|at|for|of|to)\s+(?P<place>(?:the\s+)?[A-Z][\w'’-]*(?:[\s-](?:[A-Z][\w'’-]*|of|and|the|de|da|do|la|el|al)){0,4})(?=\s*(?:$|[?.!,]|\b(?:now|today|tomorrow|tonight|right|this|currently|at)\b))")
_THERE = re.compile(r"(?i)\s+(?:over\s+)?there\b(?!\s+(?:is|are|was|were|any|a|an|been|be)\b)")
_HOW_MANY_IN = re.compile(r"(?i)^how\s+(?:many|much)\s+(?:(?:is|are|live)\s+(?:there\s+)?)?in\s+(?P<place>[^\W\d_][\w'’. -]{1,40}?)[?.!]*$")
_HOW_MANY_LIVE = re.compile(r"(?i)^(?P<head>how\s+(?:many|much)\s+\S+.*?\bin\s+)[^\W\d_][\w'’. -]{1,40}$")
#: Words in the second question that stand for something the first one's answer names: the brain reads those together.
_LEANS = re.compile(r"(?i)\b(?:it|its|it['’]s|that|this|these|those|they|them|their|theirs|he|him|his|she|her|hers|one|ones|same|both|either|former|latter|instead|else|then|so|why)\b")
_NO_LEAN = re.compile(r"(?i)\b(?:what\s+(?:time|day|date)\s+(?:is|was|will)\s+it(?:\s+be)?|(?:is|will|was)\s+it\s+(?:going\s+to\s+)?(?:be\s+)?(?:rain\w*|snow\w*|sunny|cloudy|windy|hot|cold|warm|dark|light|day|night|foggy|storm\w*)|this\s+(?:week|month|year|morning|evening|weekend|quarter))\b")


#: "What's 18% of 2450 dollars, and how much is that in euros?"; "is 7919 a prime number and what is its square root?"
_THAT_IN = re.compile(r"(?i)^(?:how\s+much\s+is|what(?:['’]?s|\s+is))\s+(?:that|it|this)\s+(?:worth\s+)?in\s+(?P<to>[a-z][a-z ]{1,24}?)(?:,?\s+if\s+(?:it|that|they)(?:['’]?s|\s+(?:is|are|was|were))\s+(?:in\s+)?(?P<of>[a-z][a-z ]{1,24}?))?[?.!]*$")
_ITS = re.compile(r"(?i)^(?P<ask>what(?:['’]?s|\s+is))\s+its\s+(?P<what>square\s+root|cube\s+root|square|cube|double|half)[?.!]*$")
_ITS_SUM = {"square": "{0} squared", "cube": "{0} cubed", "double": "{0} times 2", "half": "{0} divided by 2"}
_A_NUMBER = re.compile(r"(?<![\w.,])\d[\d,]*(?:\.\d+)?(?![\w%]|\.\d)")


def _carried(first: str, second: str) -> str:
    """The second question with what it takes from the first one's sum or number put in."""
    if its := _ITS.match(second):
        numbers = _A_NUMBER.findall(first)
        what = " ".join(its["what"].casefold().split())
        return f"{its['ask']} " + (_ITS_SUM[what].format(numbers[0]) if what in _ITS_SUM else f"the {what} of {numbers[0]}") if len(numbers) == 1 else second
    if that := _THAT_IN.match(second):
        from app.answer_format import exact_local_answer
        from app.money_rates import CURRENCIES, currency

        result = re.search(r"= (?P<value>\d[\d,]*(?:\.\d+)?)", exact_local_answer(first + "?") or "")
        code = currency(that["of"] or "") or next((found for word in re.findall(r"[$£€₹]|[A-Za-z]+", first) if (found := currency(word)) and word.casefold() not in ("all", "try", "top")), "")
        if result and code in CURRENCIES and currency(that["to"]):
            return f"how much is {result['value']} {code} in {that['to']}"
    return second


def halves(text: str) -> list[list[str]]:
    """The ways to read the message as two questions, each half standing on its own."""
    value = " ".join(str(text or "").split())
    if not 12 <= len(value) <= 220 or value.startswith("/"):
        return []
    found = []
    for cut in list(_BREAK.finditer(value))[:4]:
        first, second = value[:cut.start()].strip(" ,;"), value[cut.end():].strip(" ,;")
        if len(first.split()) < 2 or len(second.split()) < 2:
            continue
        place = next((match["place"] for match in reversed(list(_PLACE.finditer(first)))), "")
        if _THERE.search(second):
            if not place:
                continue
            second = _THERE.sub(f" in {place}", second, count=1)
        if (short := _HOW_MANY_IN.match(second)) and (whole := _HOW_MANY_LIVE.match(first)):
            second = f"{whole['head']}{short['place']}"                     # "and how many in Uganda?"
        second = _carried(first, second)
        if _LEANS.search(_NO_LEAN.sub(" ", second)):
            continue
        found.append([first + "?", second if second.endswith(("?", ".", "!")) else second + "?"])
    if not found and (match := _TWO_PLACES.match(value)):
        found.append([f"{match['head']}{match['first']}?", f"{match['head']}{match['second']}?"])
    if not found and not ONE_PLACE.search(value) and (match := _THE_SAME.match(value)):
        found.append([f"{match['head']}{match[side]}{match['when'] or ''}?" for side in ("first", "second")])
    return found


def at_once(part: str, intent: Any, session: Any = None) -> dict[str, Any] | None:
    """What answers this half without the brain: a text that is ready, or the steps that look it up."""
    entities = getattr(intent, "entities", None) or {}
    if entities.get("offer_request") or entities.get("left_out"):
        return None                                                     # it ends with a question of its own, so it stands alone
    if said := str(getattr(intent, "response", "") or ""):
        return {"asked": part, "say": said} if intent.classification_source in ("plain_request", "world_clock") else None
    if intent.classification_source == "local_calculation":
        from app.answer_format import exact_local_answer

        said = exact_local_answer(part)
        return {"asked": part, "say": said} if said else None
    if entities.get("modality") == "plain_request" and entities.get("plain_steps"):
        return {"asked": part, "steps": [(str(tool), dict(arguments)) for tool, arguments in entities["plain_steps"]], **({"keeps": dict(entities["keeps"])} if entities.get("keeps") else {})}
    if entities.get("modality") == "public_intelligence":
        from app.intelligence.tools import ROUTED_NAMES, direct_plan

        step = direct_plan(part, ROUTED_NAMES, session)
        if isinstance(step, dict) and step.get("tool") == "weather_forecast":
            return {"asked": part, "steps": [(step["tool"], dict(step["arguments"]))]}
    return None


def both(text: str, route: Callable[[str], Any], session: Any = None) -> list[dict[str, Any]] | None:
    """Both halves with what answers them, or None when one of them needs the brain or the web."""
    for first, second in halves(text):
        one = at_once(first, route(first), session)
        two = at_once(second, route(second), session) if one else None
        if one and two and (one.get("say"), one.get("steps")) != (two.get("say"), two.get("steps")):
            return [one, two]
    return None


def reads_both(whole: Any, parts: list[dict[str, Any]]) -> bool:
    """One of HAYAT's own rules reads the whole sentence ("what day is it? what time is it?"): not a rule that sees only one half of it."""
    entities = getattr(whole, "entities", None) or {}
    if getattr(whole, "response", None):
        return True
    tools = {tool for tool, _arguments in entities.get("plain_steps") or []} if entities.get("modality") == "plain_request" else set()
    return bool(tools) and all({tool for tool, _arguments in part.get("steps") or []} == tools for part in parts)


def plan(parts: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    return [step for part in parts for step in part.get("steps") or []]


def told(parts: list[dict[str, Any]], history: list[dict[str, Any]], instead: Callable[[str, list[dict[str, Any]]], str | None] | None = None) -> str:
    """Both answers in the order they were asked; for one that could not be found out, what ``instead`` finds, or why."""
    from app.intelligence.tools import report as intelligence_report
    from app.observed_reply import report
    from app.plain_requests import not_done, told as plain_told

    texts, step = [], 0
    for part in parts:
        if "say" in part:
            texts.append(part["say"])
            continue
        count = len(part["steps"])
        events = [event for event in history or [] if step < int(event.get("step") or 0) <= step + count]
        step += count
        texts.append(plain_told(events) or intelligence_report(events) or report(events, goal=part["asked"]) or (instead(part["asked"], events) if instead and events else None) or not_done(events)
                     or f"I couldn't find an answer to “{part['asked']}” just now.")
    return "\n\n".join(text.strip() for text in texts)
