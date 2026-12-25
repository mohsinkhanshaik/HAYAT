"""A business plan said in one sentence: kept, played through, and changed by "what if".

"My plan: price 450, 20 leads a month, 10 percent buy, 80 hours a month, 6 hours per sale. Save it as my business model" was taken for a question
about the books, and without them for the wish to buy a company. "How likely is it that my business makes money?" got a list of business ideas
(found 2026-12-23). The numbers are read here, app/business_simulation.py plays them, and "what if I charge 500?" changes one number of that
plan. A figure in the sentence that isn't understood is named in the reply and never guessed at. Advice ("how do I get more leads?") stays the
brain's. A shop counts what it sells and has no leads: app/shop_plan.py reads that.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import Any

from app.own_books import _SIGN, _SUM, _amount
from app.shop_plan import A_THING as _A_THING, EACH as _EACH, IS as _IS, N as _N, OPEN_DAYS, SALE as _SALE, THINGS as _THINGS, WEEKS_PER_MONTH, WORDS as _WORDS, ShopWords, fixed_after, number as _number
from app.table_questions import shown

SAVE, PLAY, SHOW = "business_model_save", "business_model_simulate", "business_model"
TOOL_NAMES = frozenset({SAVE, PLAY, SHOW})
_NTH = {"second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "twentieth": 20}
_PART = {"half": 50, "a third": 100 / 3, "one third": 100 / 3, "a quarter": 25, "one quarter": 25, "a fifth": 20, "a tenth": 10, "all": 100}
_PEOPLE = r"(?:leads?|inquir(?:y|ies)|enquir(?:y|ies)|requests?|prospects?|visitors?|contacts?|calls?|people|messages?)"
_PER_MONTH = r"(?:a|per|each|every|/)\s*month"
_BUY = r"(?:buy|buys|convert|converts|say\s+yes|says\s+yes|sign(?:s)?(?:\s+up)?|become(?:s)?\s+(?:clients?|customers?)|book(?:s)?|order(?:s)?|close(?:s)?|accept(?:s)?|hire\s+me|conversion|end\s+up\s+buying)"
_USUALLY = r"(?:(?:will|would|usually|normally|actually|then|really)\s+)*"

#: What is sold, by its own name: "I sell mugs at 24 euros each", "3 hours per shelf". It counts as a sale like the usual ones.
_THING = re.compile(r"(?i)\b(?:(?:sell|sells|selling|make|making|offer|offering)\s+(?:(?:my|our|some|the|handmade|custom|small|big)\s+)*(?P<many>[a-z][a-z'-]+s)\s+(?:at|for)\b"
                    r"|(?:hours?|hrs?|euros?|dollars?|pounds?|\d+)\s*(?:per|for\s+(?:each|every|one|an?))\s+(?!(?:hour|day|week|month|year|night|person|customer)s?\b)(?P<one>[a-z][a-z'-]+)\b"
                    r"|(?:euros?|dollars?|pounds?|\d+)\s+an?\s+(?!(?:hour|day|week|month|year|night|person|customer|piece|half|quarter|third)s?\b)(?P<of>[a-z][a-z'-]+)\b"
                    r"|\d+\s+(?!(?:days|hours|weeks|months|times|euros|dollars|pounds|films|posts)\b)(?P<sold>[a-z][a-z'-]+s)\s+(?:a|per|each|every)\s+(?:day|week|month)\b)"
                    r"|(?:^|[;,.:])\s*(?:(?:my|our|the|fresh|handmade|small|big)\s+)*(?!(?:costs|expenses|materials|supplies|ingredients|wages|rents|sales|leads|prices|fees|ads|hours|days|employees|helpers|workers|staff)\b)(?P<priced>[a-z][a-z'-]+s)\s+(?:at|for)\s+[$€£₹]?\s?\d")

#: (field, how it is said, which kind of number stands in it), the narrow ways of saying it before the wide ones.
_SAID: tuple[tuple[str, str, str], ...] = (
    ("hours_per_sale", rf"{_N}\s*(?:hours?|hrs?|h)\s+(?:of\s+(?:my\s+)?(?:work|time)\s+)?(?:per|for\s+(?:each|every|one|an?)|each|every|an?)\s+{_SALE}\b", "number"),
    ("hours_per_sale", rf"\b(?:hours|time)\s+per\s+{_SALE}{_IS}{_N}(?:\s*(?:hours?|hrs?|h)\b)?", "number"),
    ("hours_per_sale", rf"\b(?:(?:each|every|one|an?)\s+(?:{_SALE}\s+)?|it\s+|they\s+)(?:takes?|needs?)\s+(?:me\s+|us\s+)?(?:about\s+|around\s+|only\s+)*{_N}\s*(?:hours?|hrs?|h)\b(?:\s+each)?", "number"),
    ("hours_per_sale", rf"{_N}\s*(?:hours?|hrs?|h)\s+(?:of\s+work\s+)?(?:each|apiece)\b", "number"),
    ("capacity_hours", rf"{_N}\s*(?:hours?|hrs?|h)\s*(?:(?:of\s+)?(?:work|time)\s+)?(?:a|per|each|every|/|in\s+a|for\s+it\s+a)\s*(?P<per>month|week)\b", "time"),
    ("capacity_hours", rf"\b(?:(?:delivery|working|available|billable|free)\s+hours|capacity)(?:\s+(?:a|per)\s+(?P<per>month|week))?{_IS}{_N}(?:\s*(?:hours?|hrs?|h)\b)?", "time"),
    ("hourly_value", rf"\b(?:my\s+)?(?:own\s+)?(?:time|hours?|hourly\s+value)\s+(?:is\s+|are\s+)?(?:worth|at|:|=){_IS}{_SUM}(?:\s*(?:an?|per|/)\s*hour\b)?", "money"),
    ("hourly_value", rf"\b(?:hourly\s+value){_IS}{_SUM}", "money"),
    ("hourly_value", rf"{_SUM}\s*(?:an?|per|/)\s*hour\s+for\s+my\s+(?:own\s+)?time\b", "money"),
    ("target_profit", rf"\b(?:target|goal)(?:\s+profit)?{_IS}{_SUM}(?:\s*{_PER_MONTH}\b)?", "money"),
    ("target_profit", rf"\b(?:want|need|aim|hope|(?:would|'d)\s+like)\s+to\s+(?:make|earn|clear|keep){_IS}{_SUM}\s*{_PER_MONTH}\b", "money"),
    ("fixed_cost", rf"\b(?:fixed|monthly|running|overhead)\s+(?:costs?|expenses?){_IS}{_SUM}(?:\s*{_PER_MONTH}\b)?", "money"),
    ("fixed_cost", rf"{_SUM}\s*{_PER_MONTH}\s+(?:of\s+|in\s+|for\s+)?(?:my\s+|the\s+)?(?:fixed\s+|running\s+)?(?:costs?|expenses|rent|overheads?|software|tools?|studio|office|hosting)\b", "money"),
    ("fixed_cost", rf"\b(?:rent|overheads?|costs?|expenses|studio|office){_IS}{_SUM}\s*{_PER_MONTH}\b", "money"),
    ("fixed_cost", rf"{_SUM}\s+(?:of\s+|in\s+)?(?:fixed|monthly|running)\s+(?:costs?|expenses?)\b", "money"),
    ("acquisition_cost", rf"\b(?:ads?|advertising|marketing|acquisition(?:\s+costs?)?|winning\s+(?:a|each)\s+(?:customer|client))(?:\s+costs?)?(?:\s+me)?{_IS}{_SUM}{_EACH}?", "money"),
    ("acquisition_cost", rf"{_SUM}\s+(?:of\s+|in\s+|for\s+|on\s+)?(?:ads?|advertising|marketing)\s*(?:per|for\s+(?:each|every)|an?)\s+{_SALE}\b", "money"),
    ("acquisition_cost", rf"{_SUM}\s+to\s+win\s+(?:a|each|every)\s+(?:customer|client)\b", "money"),
    ("direct_cost", rf"\b(?:direct\s+costs?|materials?|prints?|parts|supplies|ingredients)(?:\s+costs?)?(?:\s+me)?{_IS}{_SUM}{_EACH}?", "money"),
    ("direct_cost", rf"{_SUM}\s+(?:of\s+|in\s+|for\s+)?(?:direct\s+)?(?:materials?|costs?|prints?|parts|supplies|ingredients|expenses){_EACH}", "money"),
    ("direct_cost", rf"\b(?:costs?\s+(?:me\s+|us\s+)){_SUM}(?:{_EACH}|\s+to\s+make)", "money"),
    ("direct_cost", rf"\b(?!(?:an?|each|one|every|my|our|the|and|it|they)\b|{_SALE}\b)[\w'-]+(?:\s+(?:and|&)\s+(?!{_SALE}\b)[\w'-]+)?\s+costs?\s+(?:about\s+|around\s+)?{_SUM}(?:{_EACH}|\s+to\s+make)", "money"),
    ("conversion_percent", rf"{_N}\s*(?:%|per\s?cent)\s*(?:of\s+(?:(?:my|the|these|those|all)\s+)?(?:them|those|{_PEOPLE})\s+)?{_USUALLY}{_BUY}\b", "number"),
    ("conversion_percent", rf"\b(?:conversion|closing|close|success|hit)(?:\s+rate)?{_IS}{_N}\s*(?:%|per\s?cent)?", "number"),
    ("conversion_percent", rf"{_N}\s+(?:in|out\s+of)\s+(?:every\s+)?(?P<of>\d+|{'|'.join(_WORDS)})\s*(?:of\s+them\s+|{_PEOPLE}\s+)?{_USUALLY}{_BUY}\b", "share"),
    ("conversion_percent", rf"\bevery\s+(?P<nth>{'|'.join(_NTH)})\s+(?:one\s+|of\s+them\s+|{_PEOPLE}\s+|person\s+)?{_USUALLY}{_BUY}\b", "nth"),
    ("conversion_percent", rf"\b(?P<part>{'|'.join(_PART)})\s+(?:of\s+)?(?:(?:them|those|these|the)\s+)?(?:{_PEOPLE}\s+)?{_USUALLY}{_BUY}\b", "part"),
    ("monthly_leads", rf"{_N}\s+(?:new\s+|more\s+)?{_PEOPLE}\s*(?:(?:ask(?:ing)?|write|writing)\s+(?:me\s+)?)?(?:(?:a|per|each|every|/|in\s+a)\s*(?P<per>month|week)\b)?", "people"),
    ("monthly_leads", rf"\b(?:monthly\s+)?(?:leads|inquiries|enquiries|requests|prospects)(?:\s+(?:a|per)\s+(?P<per>month|week))?{_IS}{_N}", "people"),
    ("price", rf"\b(?:(?:my|the|our|a)\s+)?(?:price|fee)(?:\s+per\s+{_SALE})?{_IS}{_SUM}{_EACH}?", "money"),
    ("price", rf"\b(?:charg(?:e|es|ed|ing)|sell(?:ing)?|sold|offer(?:ing|ed)?|do(?:ing)?|make|making|ask(?:ed|ing)?\s+for|took|got|went\s+(?:up|down)\s+to)\s+(?:[\w'-]+\s+){{0,4}}?(?:(?:for|at)\s+)?{_SUM}{_EACH}?", "money"),
    ("price", rf"{_SUM}{_EACH}", "money"),
    ("price", rf"\b{_SALE}\s+(?:at|for)\s+{_SUM}", "money"),
    ("price", rf"\b(?:an?|each|one)\s+(?:[\w-]+\s+)?{_SALE}\s+(?:costs?|is|sells\s+for|brings(?:\s+me)?){_IS}{_SUM}", "money"),
)
_FIELDS = tuple((field, re.compile(f"(?i){pattern}"), kind) for field, pattern, kind in _SAID)
_PLAN = r"(?:business\s+(?:model|plan|numbers|case|idea)|plan|model)"
_SAVES = re.compile(rf"(?i)\b(?:save|keep|store|remember|note|put|enter|record)\s+(?:(?:it|this|that|these|them)\b|(?:(?:it|this|that|these|them)\s+)?(?:as|in|into|to)?\s*(?:my|our|the|a)\s+(?:new\s+)?{_PLAN}\b)")
_CHANGES = re.compile(rf"(?i)\b(?:change|set|update|raise|lower|correct)\b.*\b(?:my|our|the)\s+(?:saved\s+)?{_PLAN}\b|\bin\s+(?:my|our|the)\s+(?:saved\s+)?{_PLAN}\b\W*$")
_STATES = re.compile(rf"(?i)^\W*(?:(?:hayat|here\s+(?:is|are)|here's|this\s+is)[\s,:]+)*(?:my|our|the|a)\s+(?:(?:new|rough|first|whole)\s+)*(?:{_PLAN}|numbers|figures|assumptions)\s*(?:is|are)?\s*[:,–-]")
_BUSINESS = r"an?\s+(?:[\w'-]+\s+){0,3}(?:shop|store|studio|salon|bakery|caf[eé]|restaurant|bar|stall|stand|truck|cart|van|business|company|service|practice|school|gym|kiosk|bistro|brewery|farm|pottery|workshop|agency)"
#: "I want to open a small bakery: …" with every number a plan needs is a plan, unless they ask for something else in the same breath.
_OPENS = re.compile(r"(?i)\b(?:want|plan(?:ning)?|like|going|thinking|hope|hoping|idea\s+is|dream\s+is)\s+(?:to|of|about)\s+(?:open(?:ing)?|start(?:ing)?|run(?:ning)?|sell(?:ing)?|launch(?:ing)?|set(?:ting)?\s+up)\b")
_ASKS_ELSE = re.compile(r"(?i)\?|\b(?:write|draft|names?|logo|slogan|advice|advise|ideas?|tips?|help|explain|where|when|which|who|why|how|what|list|find|search|compare|draw|chart|save|remember)\b")
#: "How much would I make a month with that?": the sum of an average month, without the odds.
_LEAVES = re.compile(r"(?i)\bhow\s+much\s+(?:(?:money|profit|cash)\s+)?(?:do|would|will|could|can|does|is)\s+(?:i|we|it|that|this|there)\b[^?.]*\b(?:make|earn|bring(?:\s+in)?|have\s+left|left|keep|profit)\b"
                     r"|\bwhat\s+(?:do|would|will|could)\s+(?:i|we|it|that)\s+(?:make|earn|bring(?:\s+in)?|have\s+left|keep)\b|\bwhat(?:'s|\s+is|\s+would\s+be)\s+(?:my|the|our)\s+(?:monthly\s+)?(?:profit|earnings)\b")
_TIMES = re.compile(r"(?i)\b(?:please\s+)?(?:play|simulate|run|go\s+through)\s+(?:it|this|that|the\s+(?:plan|year))\s+(?:through\s+)?(?:about\s+)?[\d,.]*\d\s+times\b")
_ODDS = re.compile(rf"(?i)\bhow\s+(?:likely|probable|realistic|safe|risky|good)\b|\b(?:odds|chances?|probability)\b|\b(?:will|would|does|can|could)\s+(?:that|it|this|(?:my|our|the|this)\s+{_PLAN}|(?:my|our)\s+business|{_BUSINESS})\s+(?:work|make\s+(?:a\s+profit|money)|pay|be\s+(?:profitable|enough|worth)|"
                   rf"break\s+even|cover|add\s+up)|\b(?:is|are)\s+(?:that|it|this|these|(?:my|our|the|this)\s+(?:{_PLAN}|numbers)|{_BUSINESS})\s+(?:realistic|enough|any\s+good|worth|good|viable)|\b(?:simulate|play)\b|\bdoes\s+(?:that|it|this)\s+(?:work|add\s+up|pay)\b")
_WHAT_IF = re.compile(r"(?i)^\W*(?:(?:hayat|ok(?:ay)?|hm+|and|or|but|so|then|now)[\s,]+)*(?:what\s+(?:if|about|happens\s+(?:if|when|with))|how\s+about|suppos(?:e|ing)|assum(?:e|ing)|imagine|say|and\s+if|if|with|at|for|only|and|twice|double|half|three\s+times)\b")
_IN_MY_PLAN = re.compile(rf"(?i)\s+(?:in|of|for)\s+(?:my|our|the)\s+(?:saved\s+)?{_PLAN}\b")
#: Words that belong to a plan and to little else, for a "what if" some messages after it.
_PLANNED = re.compile(r"(?i)\b(?:sell\w*|sold|sales|rents?|wages?|charg\w+|prices?|leads?|inquir\w+|enquir\w+|buy|buyers|convert\w*|conversion|per\s+sale|fixed\s+costs?|target)\b")
#: "Raise the price by 10 percent", "twice as many leads", "half the time per sale": a number of the plan, changed.
_WHICH = (("price", r"prices?|fees?|rates?|charge"), ("monthly_sales", r"sales|sell|sold"), ("monthly_leads", rf"{_PEOPLE}"), ("hours_per_sale", rf"(?:time|hours)\s+(?:per|for)\s+(?:an?\s+|each\s+)?{_SALE}|(?:time|hours)\s+each"), ("fixed_cost", r"fixed\s+costs?|monthly\s+costs?|running\s+costs?|rent|overheads?"),
          ("conversion_percent", r"conversion(?:\s+rate)?|closing\s+rate|buyers|people\s+buy"), ("capacity_hours", r"working\s+hours|delivery\s+hours|hours\s+(?:a|per)\s+month"), ("acquisition_cost", r"ads?|advertising|marketing"), ("direct_cost", r"materials?|ingredients|supplies|parts|prints?|direct\s+costs?"))
_BY = re.compile(r"(?i)(?P<up>rais\w*|increas\w*|put\s+up|higher|more|up|another|grow\w*)|(?P<down>lower\w*|reduc\w*|cut\w*|drop\w*|less|fewer|down|cheaper)")
_NAMES = {"price": "price", "monthly_sales": "sold a month", "monthly_leads": "leads a month", "conversion_percent": "of them buy", "capacity_hours": "hours of work a month", "hours_per_sale": "hours per sale", "fixed_cost": "fixed costs a month", "direct_cost": "direct cost per sale",
          "acquisition_cost": "to win a customer", "hourly_value": "for an hour of your own time", "target_profit": "a month as your target", "start_cost": "spent once at the start"}
_ORDER = tuple(_NAMES)
_SHOP_NEEDS = (("price", "a price"), ("monthly_sales", "how many you sell in a month"))
NEEDED = (("price", "a price"), ("monthly_leads", "how many leads come in a month"), ("conversion_percent", "how many of them buy"), ("capacity_hours", "how many hours a month you can work on orders"))


def _as_said(value: float) -> str:
    return f"{round(value, 4):g}" if value < 1e6 else f"{value:.0f}"


_PLEASE = r"^\W*(?:(?:hayat|hey|please|ok(?:ay)?|so|and|now|then)[\s,]+|(?:can|could|would)\s+you\s+(?:please\s+)?)*"
_LOOKS = re.compile(rf"(?i){_PLEASE}(?:(?:show|tell|read|give)(?:\s+me)?\s+|what(?:'s|\s+is|\s+does|\s+are)\s+(?:in\s+)?|how\s+does\s+)(?:my|our|the)\s+(?:(?:saved|current|whole)\s+)*(?P<what>{_PLAN})(?:\s+(?:look(?:\s+like)?|say|now|so\s+far|again|please))*\W*$")
_DROPS = re.compile(rf"(?i){_PLEASE}(?:delete|remove|clear|forget|reset|empty|erase|scrap|throw\s+away)\s+(?:my|our|the)\s+(?:(?:saved|current|whole|old)\s+)*(?P<what>{_PLAN})(?:\s+(?:please|again|now))*\W*$")


def _filled(plan: dict[str, Any] | None) -> dict[str, Any]:
    """The numbers of a plan that has any; one hour per sale is only the form's default."""
    kept = {key: value for key, value in dict(plan or {}).items() if key in _NAMES and float(value or 0) or key == "currency"}
    return {} if set(kept) <= {"currency", "hours_per_sale"} else kept


def needs(plan: dict[str, Any]) -> list[str]:
    """What a plan still lacks before it can be played: a shop needs a price and what it sells, others their leads and hours."""
    return [words for field, words in (_SHOP_NEEDS if float(plan.get("monthly_sales") or 0) else NEEDED) if not float(plan.get(field) or 0)]


def read(text: str) -> tuple[dict[str, str], str, list[str]]:
    """(the numbers of a plan in the sentence, their currency, the pieces with a figure in them that weren't understood)."""
    return _read(text)[:3]


def _read(text: str) -> tuple[dict[str, str], str, list[str], ShopWords]:
    rest = _IN_MY_PLAN.sub("", " ".join(_TIMES.sub(" ; ", str(text or "").replace("’", "'")).split()))
    named = list(_THING.finditer(rest)) if len(rest.split()) > 6 else []
    plural = next((said for match in named if (said := match["many"] or match["sold"] or match["priced"]) and (match["many"] or not re.fullmatch(rf"(?i){_SALE}|{_PEOPLE}", said))), "")
    thing = next((match["one"] or match["of"] for match in named if match["one"] or match["of"]), "") or (plural[:-2] if re.search(r"(?i)(?:ch|sh|s|x|z)es$", plural) else plural[:-1])
    if thing and re.fullmatch(rf"(?i){_SALE}|{_PEOPLE}", thing) is None:
        several = {plural.lower(), f"{thing}s".lower(), f"{thing}es".lower(), re.sub(r"fe?$", "ves", thing.lower())} - {"", thing.lower()}
        rest = re.sub(rf"(?i)\b(?:{'|'.join(re.escape(one) for one in sorted({*several, thing.lower()}, key=len, reverse=True))})\b", lambda match: _THINGS if match[0].lower() in several else _A_THING, rest)
    shop = ShopWords(rest, any(field == "conversion_percent" and pattern.search(rest) for field, pattern, _ in _FIELDS))
    rest, currency, found = shop.rest, shop.currency, {field: _as_said(value) for field, value in shop.found.items()}
    came_by = None if shop.counts else found.pop("monthly_sales", None)
    for field, pattern, kind in _FIELDS:
        if field in found or shop.counts and field in ("monthly_leads", "conversion_percent") or (match := pattern.search(rest)) is None:
            continue
        said = match.groupdict()
        if kind == "money":
            amount, unit = _amount(match)
            currency, value = currency or unit, float(amount)
        elif kind == "share":
            many = _number(said["of"])
            if not many:
                continue
            value = 100 * _number(said["n"]) / many
        elif kind == "nth":
            value = 100 / _NTH[said["nth"].lower()]
        elif kind == "part":
            value = _PART[" ".join(said["part"].lower().split())]
        else:
            value = _number(said["n"]) * (WEEKS_PER_MONTH if said.get("per") and said["per"].lower() == "week" else 1)
            value = float(round(value)) if kind == "people" else round(value, 1) if kind == "time" else value
        if field == "conversion_percent" and not 0 < value <= 100 or field == "hours_per_sale" and value <= 0:
            continue
        found[field] = _as_said(value)
        rest = f"{rest[:match.start()]} ; {rest[match.end():]}"
    if came_by:
        found.setdefault("monthly_leads", came_by)
    if shop.counts:
        rest, currency = shop.finish(found, rest, _as_said), currency or shop.currency
    rest = rest.replace(_THINGS, plural or f"{thing}s").replace(_A_THING, thing)
    left = [_STATES.sub("", piece).strip(" ,.;:-–") for piece in re.split(r"[;,.!?](?=\s|$)|\band\b", rest) if re.search(r"\d", piece)]
    return found, currency, left, shop


def _changed(text: str, plan: dict[str, Any]) -> dict[str, str]:
    """"10 percent higher prices", "twice as many leads", "half the time per sale": the numbers of ``plan`` after it."""
    said = " ".join(str(text or "").split())
    field = next((name for name, words in _WHICH if re.search(rf"(?i)\b(?:{words})\b", said)), "")
    now = float(plan.get(field) or 0) if field else 0.0
    if not now:
        return {}
    if match := re.search(rf"(?i){_N}\s*(?:%|per\s?cent)", said):
        way = _BY.search(said)
        if way is None:
            return {}
        factor = 1 + (_number(match["n"]) / 100) * (1 if way["up"] else -1)
    elif match := re.search(r"(?i)\b(?P<how>twice|double[ds]?|half|halve[ds]?|three\s+times|triple[ds]?|a\s+third)\b", said):
        how = match["how"].lower()
        factor = 0.5 if how.startswith("hal") else 1 / 3 if how == "a third" else 3 if how.startswith("t") and how != "twice" else 2
    else:
        return {}
    value = max(0.0, now * factor)
    return {field: _as_said(float(round(value)) if field in ("monthly_leads", "monthly_sales") else min(value, 100.0) if field == "conversion_percent" else round(value, 2))}


def asked(text: str, last: dict[str, Any] | None = None, saved: Callable[[], dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """What a sentence with a plan in it asks for: {"steps": [(tool, arguments)…]} or {"say": …}; None when it is about something else.

    ``last``: the plan the message before was about ({"assumptions"}), for "save it" and "what if I charge 500?". ``saved`` reads the plan that is kept."""
    said = " ".join(str(text or "").replace("’", "'").split())
    if not said or len(said) > 700:
        return None
    plan = _filled((last or {}).get("assumptions"))
    if (match := _LOOKS.match(said) or _DROPS.match(said)) and (plan or re.search(r"(?i)^business\s+(?:plan|model|numbers)$", match["what"])):
        if not _filled(saved() if saved else {}):                        # nothing is kept here: "my business plan" may be a file
            return None
        return {"steps": [(SHOW, {}), (SAVE, {"assumptions": {**dict.fromkeys(_ORDER, "0"), "hours_per_sale": "1"}})] if _DROPS.match(said) else [(SHOW, {})]}
    if plan and re.fullmatch(rf"(?i)\W*(?:(?:yes|ok(?:ay)?|good|great|please|now|then|and|can\s+you|could\s+you)[\s,.!]+)*{_SAVES.pattern.removeprefix('(?i)')}(?:\s+(?:as|in)\s+(?:my\s+)?{_PLAN})?(?:\s+please)?\W*", said):
        return {"steps": [(SAVE, {"assumptions": plan})]}
    numbers, currency, left, shop = _read(said)
    noted = [f"I counted {OPEN_DAYS} open days in a month; tell me if it's another number."] if shop.counts and shop.guessed_days else []
    wonders, short = _WHAT_IF.match(said) is not None, len(said.split()) <= 24
    # "What if I charge 500?", "with 30 leads a month?", "twice as many leads?" right after the odds of a plan.
    if plan and short and (wonders or _CHANGES.search(said)):
        if shop.parts and "fixed_cost" in numbers:
            numbers["fixed_cost"] = _as_said(fixed_after(plan, dict((last or {}).get("parts") or {}), shop.parts))
        if changed := numbers or _changed(said, plan):
            whole = {**plan, **changed, **({"currency": currency} if currency else {})}
            return {"steps": [(PLAY, {"assumptions": whole, "instead_of": plan})] if wonders else [(SAVE, {"assumptions": whole})], **({"noted": noted} if noted else {})}
    if plan and short and not numbers and not left and _ODDS.search(said) and re.search(rf"(?i)\b(?:it|that|this|these|{_PLAN}|business|odds|chances?)\b", said):
        return {"steps": [(PLAY, {"assumptions": plan})]}
    named = re.search(r"(?i)\bbusiness\s+(?:model|plan)\b|\b(?:my|our)\s+(?:plan|model)\b", said) is not None
    assumptions = {**numbers, **({"currency": currency} if currency else {})}
    if numbers and named and wonders and short:                          # "what if I charge 500 in my plan?": against the plan that is saved
        return {"steps": [(PLAY, {"assumptions": assumptions, "instead_of": {}})]}
    if not numbers or len(numbers) < (1 if named and (_SAVES.search(said) or _CHANGES.search(said)) else 3):
        return None
    # Told and not asked to keep: played through, with the offer to save it. A saved plan is never replaced unasked.
    keeps = bool(_SAVES.search(said) or _CHANGES.search(said))
    opens = _OPENS.search(said) is not None and not _ASKS_ELSE.search(said) and not needs(assumptions)
    odds = bool(_ODDS.search(said) or (_STATES.match(said) or opens) and not keeps)
    if re.search(r"(?i)\b(?:don't|do\s+not|without)\s+sav", said):
        keeps = False
    steps: list[tuple[str, dict[str, Any]]] = []
    if keeps:
        steps.append((SAVE, {"assumptions": assumptions}))
    if odds:
        steps.append((PLAY, {} if keeps else {"assumptions": assumptions}))
    if not steps and _LEAVES.search(said) and not needs(assumptions):         # "how much would I make with 90 loaves a day at 3 euros?"
        steps.append((SHOW, {"assumptions": assumptions}))
    return {"steps": steps, **({"left": left} if left else {}), **({"noted": noted} if noted else {})} if steps else None


def parts_after(last: dict[str, Any], text: str) -> dict[str, float]:
    """The monthly costs by name once ``text`` is part of the plan: a new plan starts over, "what if the rent is 900?" changes one."""
    numbers, _, _, shop = _read(text)
    return shop.parts if len(numbers) >= 3 else {**dict((last or {}).get("parts") or {}), **shop.parts}


def fresh(session: Any, text: str) -> dict[str, Any]:
    """The plan of the message before, or of the last quarter of an hour when the sentence speaks of prices or leads."""
    last = dict(getattr(session, "last_plan", None) or {})
    if last and last.get("asked") != " ".join(str(getattr(session, "last_user_input", "") or "").split()) and not (time.time() - float(last.get("at") or 0) < 900 and _PLANNED.search(str(text or ""))):
        return {}
    return last


# ------------------------------------------------------------------------------------------------ in words
def in_words(plan: dict[str, Any], only: Callable[[str], bool] = lambda _field: True) -> str:
    """"price £450, 20 leads a month, 10% of them buy, 6 hours per sale"."""
    sign = _SIGN.get(str(plan.get("currency") or ""), str(plan.get("currency") or ""))
    parts = []
    for field in _ORDER:
        value = float(plan.get(field) or 0)
        if not value or not only(field):
            continue
        if field == "price":
            parts.append(f"price {shown(value, sign)}")
        elif field in ("monthly_sales", "monthly_leads", "capacity_hours", "hours_per_sale"):
            name = "hour per sale" if field == "hours_per_sale" and value == 1 else _NAMES[field]
            parts.append(f"{shown(value)} {name}")
        elif field == "conversion_percent":
            parts.append(f"{shown(round(value, 1), '%')} {_NAMES[field]}")
        else:
            parts.append(f"{shown(value, sign)} {_NAMES[field]}")
    return ", ".join(parts)


def told(events: list[dict[str, Any]]) -> str:
    """What the plan tools did, in sentences."""
    parts, stood = [], ""
    for event in events:
        value = event["result"]["output"]
        if event.get("tool") == SHOW:
            stood = in_words(_filled(value.get("assumptions")))
            if not any(other.get("tool") == SAVE for other in events):
                parts.append(saved_lines(value, "Your figures" if (event.get("arguments") or {}).get("assumptions") else "Your business plan"))
        elif event.get("tool") == SAVE:
            parts.append(saved_lines(value) if _filled(value.get("assumptions")) else f"Your business plan is empty again. It was: {stood}. Tell me these numbers again if you want it back.")
        elif event.get("tool") == PLAY:
            parts.append(played_lines(value))
    return "\n\n".join(parts)


def saved_lines(value: dict[str, Any], head: str = "Saved as your business plan") -> str:
    plan = value.get("assumptions") or {}
    sign = _SIGN.get(str(plan.get("currency") or ""), str(plan.get("currency") or ""))
    lines = [f"{head}: {in_words(plan)}."]
    missing, shop = needs(plan), float(plan.get("monthly_sales") or 0)
    base = next((one for one in value.get("scenarios") or [] if one.get("name") == "Base"), None)
    if missing:
        lines.append(f"To play it through I still need {' and '.join([', '.join(missing[:-1]), missing[-1]] if len(missing) > 1 else missing)}.")
    elif base:
        leads, buyers = float(plan["monthly_leads"]), shop or float(plan["monthly_leads"]) * float(plan["conversion_percent"]) / 100
        room = buyers if base["capacity"] is None else float(base["capacity"])
        sold = min(buyers, room)
        costs = float(plan["direct_cost"]) + float(plan["acquisition_cost"])
        month = sold * (float(plan["price"]) - costs) - float(plan["fixed_cost"])
        full = " (your hours allow no more)" if buyers > room else ""
        own = (sold * float(plan["hours_per_sale"]) or float(plan.get("capacity_hours") or 0)) * float(plan.get("hourly_value") or 0)
        how = f"With these numbers {shown(round(sold, 1))} are sold in an average month" if shop else f"With these numbers about {shown(round(sold, 1))} of {shown(leads)} leads buy in an average month"
        counted = f", {shown(round(month - own, 2), sign)} when your own hours are paid too" if own else ""
        lines.append(f"{how}{full}: {shown(round(sold * float(plan['price']), 2), sign)} comes in"
                     + ((f", and {shown(round(month, 2), sign)} is left after the costs in the plan{counted}." if month >= 0 else f", and the costs in the plan are {shown(abs(round(month, 2)), sign)} more than that.") if costs or float(plan["fixed_cost"]) else ". No costs are in it yet: tell me your fixed costs a month to make it honest."))
        if spent := float(plan.get("start_cost") or 0):
            months = base.get("payback_months")
            lines.append(f"The {shown(spent, sign)} of the start {'are back after about ' + shown(months) + (' month' if months == 1 else ' months') if months else 'never come back like this: an average month leaves nothing'}.")
        lines.append("Ask “how likely is it that my business makes money?” and I play the year through, or “what if I charge more?” with a figure.")
    return "\n".join(lines)


def left_out(pieces: list[str]) -> str:
    """What stood in the sentence and isn't in the plan."""
    return f"I didn't understand “{'” and “'.join(pieces[:4])}”, so it isn't in there." if pieces else ""


def picture(value: dict[str, Any]) -> str:
    """The money of the plan after each month: the middle year, and the years that go worse or better than eight in ten."""
    from app.charts import Charts, NotDrawn

    path = value.get("path") or []
    if not value.get("ready") or len(path) < 3:
        return ""
    begins = [value["start"]] if value.get("start_cost") else []
    low, middle, high = (list(line) for line in zip(*begins, *path, strict=True))
    unit = _SIGN.get(str(value.get("currency") or ""), str(value.get("currency") or ""))
    try:
        return str(Charts().draw(kind="line", title="Money from your plan, month after month", labels=[*(["Start"] if begins else []), *(f"Month {number}" for number in range(1, len(path) + 1))],
                                 series=[{"name": "A good year", "values": high}, {"name": "The middle", "values": middle}, {"name": "A bad year", "values": low}], unit=unit,
                                 source=f"{value.get('runs', 0):,} played years of your plan; good and bad: one year in ten goes further")["picture"])
    except (NotDrawn, ValueError):
        return ""


def _instead(fields: list[str], now: dict[str, Any], was: dict[str, Any], sign: str) -> str:
    """"a price of $500 instead of $450 and 40 leads a month instead of 20"."""
    said = []
    for field in fields:
        new, old = float(now.get(field) or 0), float(was.get(field) or 0)
        name = {"monthly_sales": "sold a month", "monthly_leads": "leads a month", "capacity_hours": "hours of work a month", "hours_per_sale": "hours per sale"}.get(field, "")
        if field == "price":
            said.append(f"a price of {shown(new, sign)} instead of {shown(old, sign)}")
        elif field == "conversion_percent":
            said.append(f"{shown(round(new, 1), '%')} of them buying instead of {shown(round(old, 1), '%')}")
        elif name:
            said.append(f"{shown(new)} {name} instead of {shown(old)}")
        else:
            said.append(f"{shown(new, sign) if new else 'no'} {_NAMES[field]}" + (f" instead of {shown(old, sign)}" if old else " in it"))
    return " and ".join([", ".join(said[:-1]), said[-1]] if len(said) > 1 else said)


def played_lines(value: dict[str, Any]) -> str:
    """The odds in sentences, what changed against the plan before, and the picture of the year."""
    from app.business_simulation import odds, report_lines

    lines = report_lines(value)
    before, plan = value.get("before") or {}, value.get("assumptions") or {}
    if value.get("ready") and before:
        sign = _SIGN.get(str(value.get("currency") or ""), str(value.get("currency") or ""))
        other = [field for field in _ORDER if float(plan.get(field) or 0) != float((before.get("assumptions") or {}).get(field) or 0)]
        same = in_words(plan, lambda field: field not in other)
        middle, now = before["profit"][1], value["profit"][1]
        more = f"{shown(abs(round(now - middle)), sign)} {'more' if now > middle else 'less'}" if round(now - middle) else "the same"
        if other:
            lines.insert(0, f"With {_instead(other, plan, before['assumptions'], sign)}, the middle month brings {more}: {shown(round(now), sign)}, before {shown(round(middle), sign)}. "
                            f"A month that covers everything: {odds(value['covers_costs'])}, before {odds(before['covers_costs'])}." + (f" The rest stays: {same}." if same else "") + "\n")
    if value.get("unsaved") and not before:
        lines.append("These numbers aren't saved: say “save it as my business model” to keep them.")
    drawn = str(value.get("picture") or "")
    return "\n".join([*lines, *([f"\n{drawn}"] if drawn else [])])
