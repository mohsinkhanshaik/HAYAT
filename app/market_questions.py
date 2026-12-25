"""The measured market views of app/market_intelligence.py, asked for in chat and answered in sentences.

"Give me a full bitcoin brief" and "How are big funds positioned in bitcoin futures?" stood in HAYAT's own list of examples, and no
rule led from them to their tools: they reached the bare model, which would have made the numbers up (catalog check, 2026-12-22).
"""
from __future__ import annotations

import re
from typing import Any

from app.markets import _ASSET, _END, _LEAD, _STOCKWORD, _TICKERS, STOCK_NAMES, _asset_symbol, _compile, _is_market
from app.money_rates import asked_way, chart_span, charts_of, moves, span_of

_WHOLE = r"(?:(?:full|complete|quick|short|whole|detailed|market)\s+)*"
_BRIEF = (
    _compile(_LEAD + r"(?:(?:give|show|write|make|get)(?:\s+me)?\s+|i(?:'d|\s+would)?\s+(?:want|need|like)\s+)?(?:a\s+|the\s+|your\s+)?" + _WHOLE + _ASSET + _STOCKWORD
             + r"\s+(?:market\s+)?(?:brief(?:ing)?|rundown)" + _END),
    _compile(_LEAD + r"(?:(?:give|show|write|make|get)(?:\s+me)?\s+)?(?:a\s+|the\s+|your\s+)?" + _WHOLE + r"(?:brief(?:ing)?|rundown)\s+(?:me\s+)?(?:on|about|of|for)\s+(?:the\s+)?"
             + _ASSET + _STOCKWORD + r"(?:\s+market)?" + _END),
    _compile(_LEAD + r"(?:tell\s+me\s+)?(?:everything|all)\s+you\s+(?:know|can\s+say|have|can\s+tell\s+me)\s+(?:about|on)\s+(?:the\s+)?" + _ASSET
             + r"\s+(?:stock|shares?|price|market)" + _END),
)
_CALLS = r"(?:predictions?|odds|forecasts?|scenarios?|calls|chances)"
_TRACK = (
    _compile(_LEAD + r"how\s+(?:good|accurate|reliable|right|well)\s+(?:have|has|are|were|is|did|do)\s+(?:your|hayat's)\s+(?:own\s+)?(?:market|price|stock|crypto|trading)\s+"
             + _CALLS + r"(?:\s+(?:been|done|do|turn(?:ed)?\s+out|so\s+far|lately|really))*(?:\s+(?:for|on|about)\s+" + _ASSET + _STOCKWORD + r")?" + _END),
    _compile(_LEAD + r"how\s+(?:good|accurate|reliable|right)\s+(?:have|has|are|were|is)\s+(?:your|hayat's)\s+(?:own\s+)?" + _ASSET + _STOCKWORD + r"\s+" + _CALLS
             + r"(?:\s+(?:been|so\s+far|lately|really))*" + _END),
    _compile(_LEAD + r"how\s+often\s+(?:have|are|were)\s+(?:your|hayat's)\s+(?:market|price|stock|crypto)\s+" + _CALLS + r"\s+(?:been\s+)?(?:right|correct|wrong)" + _END),
    _compile(_LEAD + r"(?:what(?:'s|\s+is)\s+|show(?:\s+me)?\s+)?(?:your|hayat's)\s+(?:market|trading|price|stock|crypto)\s+(?:track\s+record|score\s*card)"
             r"(?:\s+(?:for|on|with)\s+" + _ASSET + _STOCKWORD + r")?" + _END),
)
#: The futures whose weekly positions the CFTC publishes and HAYAT reads.
_FUTURES = {"bitcoin": "BTC", "btc": "BTC", "ether": "ETH", "ethereum": "ETH", "eth": "ETH", "s&p 500": "SPX", "s&p": "SPX", "sp500": "SPX", "stock market": "SPX", "us stocks": "SPX",
            "nasdaq 100": "NDX", "nasdaq-100": "NDX", "nasdaq": "NDX", "euro": "EUR", "eur": "EUR", "yen": "JPY", "japanese yen": "JPY", "jpy": "JPY", "vix": "VIX", "volatility": "VIX"}
_FUTURE = r"(?:the\s+)?(?P<future>" + "|".join(sorted(map(re.escape, _FUTURES), key=len, reverse=True)) + r")(?:\s+(?:futures?|market))*"
_BIG = (r"(?:the\s+)?(?:(?:big|large|biggest)\s+)?(?:hedge\s+funds?|funds?|institutions?|institutional\s+(?:investors?|money|traders?)|asset\s+managers?|leveraged\s+funds?|dealers?|"
        r"(?:big|large)\s+(?:players?|traders?|speculators?|money|investors?)|speculators?|smart\s+money)")
_POSITION = (
    _compile(_LEAD + r"how\s+(?:are|is)\s+" + _BIG + r"\s+(?:currently\s+|now\s+)?position(?:ed|ing)\s+(?:in|on|for|about|with)\s+" + _FUTURE + r"(?:\s+(?:right\s+)?now)?" + _END),
    _compile(_LEAD + r"(?:(?:show|give)(?:\s+me)?\s+|what(?:'s|\s+is|\s+are)\s+)?(?:the\s+)?(?:institutional|futures|hedge\s+fund|big\s+money)\s+positions?(?:ing)?\s+(?:in|on|for|of)\s+" + _FUTURE + _END),
    _compile(_LEAD + r"(?:(?:show|give)(?:\s+me)?\s+|what(?:'s|\s+is)\s+|what\s+does\s+)?(?:the\s+)?(?:cot|commitments?\s+of\s+traders)(?:\s+(?:report|data))?(?:\s+say)?\s+(?:for|on|about|of)\s+" + _FUTURE + _END),
    _compile(_LEAD + r"(?:are|is)\s+" + _BIG + r"\s+(?:net\s+)?(?:long|short|betting\s+(?:on|against)|buying|selling)\s+(?:on\s+)?" + _FUTURE + r"(?:\s+(?:right\s+)?now)?" + _END),
)
_KINDS = (("earthquakes", r"(?:big\s+|strong\s+)?(?:earth)?quakes?"), ("volcanoes", r"volcan(?:o|oes|os|ic\s+eruptions?)|eruptions?"), ("wildfires", r"wild\s*fires?|forest\s+fires?"),
          ("space_weather", r"(?:solar|geomagnetic)\s+(?:storms?|flares?)|space\s+weather"), ("severe_weather", r"storms?|hurricanes?|typhoons?|cyclones?|tornado(?:e?s)?|severe\s+weather|extreme\s+weather"),
          ("floods", r"floods?|flooding"), ("cyber", r"(?:cyber[\s-]*attacks?|hacks?|hackings?|data\s+breach(?:es)?)"), ("maritime", r"(?:attacks?\s+on\s+ships|ship\s+attacks?|piracy)"),
          ("conflict", r"wars?|(?:armed\s+)?conflicts?|fighting|invasions?|military\s+(?:strikes|action)"), ("attack", r"(?:terror(?:ist)?\s+)?attacks?|explosions?|bombings?"),
          ("tsunami", r"tsunamis?"), ("health", r"(?:disease\s+)?outbreaks?|epidemics?|pandemics?"))
_KIND = "|".join(f"(?P<{name}>{pattern})" for name, pattern in _KINDS)
_STUDY = (
    _compile(_LEAD + r"how\s+(?:does|do|did|has|have)\s+(?:the\s+)?" + _ASSET + _STOCKWORD + r"\s+(?:usually\s+|normally\s+)?(?:react(?:ed)?|respond(?:ed)?|move[ds]?|behave[ds]?|do|done|perform(?:ed)?)\s+"
             r"(?:to|after|during|in|on|when\s+there(?:'s|\s+is|\s+are))\s+(?:an?\s+|the\s+|big\s+|past\s+)*(?:" + _KIND + r")" + _END),
    _compile(_LEAD + r"what\s+happen(?:s|ed)\s+to\s+(?:the\s+)?" + _ASSET + _STOCKWORD + r"\s+(?:after|during|in|on|when\s+there(?:'s|\s+is|\s+are))\s+(?:an?\s+|the\s+|big\s+|past\s+)*(?:" + _KIND + r")" + _END),
    _compile(_LEAD + r"(?:does|do|did)\s+(?:the\s+)?" + _ASSET + _STOCKWORD + r"\s+(?:usually\s+|normally\s+)?(?:react|rise|fall|drop|go\s+(?:up|down)|move|crash|gain|lose)\s+(?:to|after|during|on|when\s+there(?:'s|\s+is|\s+are))\s+"
             r"(?:an?\s+|the\s+|big\s+|past\s+)*(?:" + _KIND + r")" + _END),
    _compile(_LEAD + r"(?:what(?:'s|\s+is)\s+|show(?:\s+me)?\s+)?(?:the\s+)?(?:effect|impact|influence)\s+of\s+(?:an?\s+|the\s+|big\s+|past\s+)*(?:" + _KIND + r")\s+on\s+(?:the\s+)?" + _ASSET + _STOCKWORD
             + r"(?:\s+prices?)?" + _END),
)
_MEDIA = r"(?:news|press|media)(?:\s+coverage)?|coverage|headlines"
_MOOD = r"(?:mostly\s+|more\s+|very\s+|too\s+|generally\s+|getting\s+|turning\s+)?(?:negative|positive|good|bad|bullish|bearish|better|worse)(?:\s+or\s+(?:negative|positive|good|bad|bullish|bearish))?"
_TONE = (
    _compile(_LEAD + r"(?:is|are|was|were)\s+(?:the\s+)?(?:latest\s+|recent\s+|current\s+)?(?:" + _MEDIA + r")\s+(?:about|on|around|of|for)\s+" + _ASSET + _STOCKWORD + r"\s+" + _MOOD
             + r"(?:\s+(?:today|now|right\s+now|lately|this\s+week|at\s+the\s+moment))?" + _END),
    _compile(_LEAD + r"how\s+(?:negative|positive|good|bad)\s+(?:is|are)\s+(?:the\s+)?(?:" + _MEDIA + r")\s+(?:about|on|around|of|for)\s+" + _ASSET + _STOCKWORD
             + r"(?:\s+(?:today|now|right\s+now|lately|this\s+week))?" + _END),
    _compile(_LEAD + r"(?:what(?:'s|\s+is)\s+|show(?:\s+me)?\s+|how\s+is\s+)?(?:the\s+)?(?:(?:news|press|media|market)\s+)?(?:tone|sentiment|mood)\s+(?:on|about|around|of|for|towards?)\s+" + _ASSET + _STOCKWORD
             + r"(?:\s+(?:in\s+the\s+(?:news|press|media)|today|now|right\s+now|lately|this\s+week))*" + _END),
    _compile(_LEAD + r"(?:what(?:'s|\s+is)\s+|show(?:\s+me)?\s+|check\s+)?(?:the\s+)?" + _ASSET + _STOCKWORD + r"\s+(?:news\s+|market\s+)?(?:tone|sentiment)" + _END),
)


#: "Is bitcoin up today?", "how did Tesla do this week?", "how is the stock market doing?".
_MOVES = moves(r"(?:the\s+)?(?:price\s+of\s+)?" + _ASSET + _STOCKWORD)
#: "Chart of Nvidia stock this month", "show me the apple chart for the year".
_CHART_ASKS = charts_of(r"(?:the\s+)?(?:price\s+of\s+)?" + _ASSET + _STOCKWORD)
#: "Tesla today", "bitcoin right now": its price and how the day went.
_TODAY = _compile(_LEAD + r"(?:how(?:'s|\s+is)\s+)?" + _ASSET + _STOCKWORD + r"\s+(?P<span>today|this\s+(?:week|month|year)|right\s+now|now)" + _END)
_AT = _compile(_LEAD + r"what(?:'s|\s+is)\s+" + _ASSET + _STOCKWORD + r"\s+(?:trading\s+)?at(?:\s+(?:now|right\s+now|today|the\s+moment))?" + _END)
_CHARTS = {"week": "1W", "month": "1M", "year": "1Y"}
_CHART_SPANS = {**_CHARTS, "day": "1D", "3 months": "3M", "6 months": "1Y", "5 years": "1Y", "10 years": "1Y"}


def _movement(value: str) -> dict[str, Any] | None:
    for pattern in _CHART_ASKS:
        if (match := pattern.match(value)) and _is_market(match, value):
            symbol, asset = _asset_symbol(match)
            return {"tool": "market_chart", "arguments": {"symbol": symbol, **({"asset": asset} if asset != "auto" else {}), "span": _CHART_SPANS[chart_span(match["span"], "day")], "asked": "chart"}}
    for pattern in (*_MOVES, _AT, _TODAY):
        if not (match := pattern.match(value)):
            continue
        symbol, asset = _asset_symbol(match)
        priced = re.search(r"(?i)\b(?:stock|shares?|price)\b", value)
        # "How did I do this week?" and "how is the US doing?" are about no share: an unknown name in capitals counts with "stock" or "price".
        if asset == "auto" and not (priced and match["coin"].isupper()) and symbol not in STOCK_NAMES and symbol.casefold() not in _TICKERS:
            continue
        # "How is Apple doing?" is about the company, "is Meta down right now?" about its site; with "today", "this week", "stock" or "shares" it is about its price.
        if asset != "crypto" and pattern is not _AT and not priced and symbol not in ("SPY", "QQQ") and not re.search(r"(?i)today|yesterday|day|week|month|year|hours|lately|recently", match["span"] or ""):
            return None
        given = {"asset": asset} if asset != "auto" else {}
        if pattern is _AT:
            return {"tool": "market_quote", "arguments": {"symbol": symbol, **given}}
        span = span_of(match["span"])
        if span in _CHARTS:
            return {"tool": "market_chart", "arguments": {"symbol": symbol, **given, "span": _CHARTS[span], "asked": asked_way(match, value)}}
        return {"tool": "market_quote", "arguments": {"symbol": symbol, **given, "asked": asked_way(match, value)}}
    return None


def asked(value: str) -> dict[str, Any] | None:
    """{"tool", "arguments"} for one of these questions, or None."""
    if found := _movement(value):
        return found
    for pattern in _TRACK:
        if match := pattern.match(value):
            symbol = _asset_symbol(match)[0] if match.groupdict().get("coin") else ""
            return {"tool": "market_track_record", "arguments": {"symbol": symbol} if symbol else {}}
    for pattern in _POSITION:
        if match := pattern.match(value):
            return {"tool": "market_positioning", "arguments": {"market": _FUTURES[" ".join(match["future"].lower().split())]}}
    for tool, patterns in (("market_event_study", _STUDY), ("market_sentiment", _TONE), ("market_brief", _BRIEF)):
        for pattern in patterns:
            if not (match := pattern.match(value)):
                continue
            symbol, asset = _asset_symbol(match)
            # A bare word is a ticker only in capitals, as everywhere in the market questions: "a full it brief" is about no market.
            if asset == "auto" and not match["coin"].isupper():
                break
            arguments: dict[str, Any] = {"symbol": symbol}
            if tool == "market_event_study":
                arguments["category"] = next(name for name, _pattern in _KINDS if match.groupdict().get(name))
            if tool != "market_sentiment" and asset != "auto":
                arguments["asset"] = asset
            return {"tool": tool, "arguments": arguments}
    return None


def told(value: dict[str, Any]) -> list[str]:
    """What one of these views found, in sentences; [] when it is another view."""
    if value.get("brief_view"):
        return [str(value["text"])]
    if value.get("positioning_view"):
        lines = [f"{value['contract']}, as of {value['report_date']}:"]
        for group in value["groups"].values():
            net, change = group["net_contracts"], group["weekly_change_contracts"]
            side = "neither long nor short" if not net else f"net {'long' if net > 0 else 'short'} {abs(net):,} contracts"
            lines.append(f"- {group['who'][:1].upper()}{group['who'][1:]}: {side} ({abs(group['net_share_of_open_interest_pct']):g}% of all open contracts), {group['reading']}; "
                         + ("unchanged in a week." if not change else f"{abs(change):,} {'more to the long' if change > 0 else 'more to the short'} side than a week before."))
        lines.append("Net long means they gain when the price rises, net short when it falls. Leveraged funds are mostly hedge funds.")
        if value.get("leads_next_week"):
            lines.append("Did it tell the next week's move so far? " + str(value["leads_next_week"]["verdict"]))
        return [*lines, f"Source: {value['source']}. {value['basis']}"]
    if value.get("track_record_view"):
        lines = [f"My odds for {value['symbol']}, scored against what then happened:"]
        for card in value["cards"]:
            days = card["horizon_days"]
            lines.append(f"- {card['model'][:1].upper()}{card['model'][1:]}, {'a day' if days == 1 else 'a week' if days == 7 else f'{days} days'} ahead ({card['scored']} scored): {card['verdict']}")
        waiting = value["pending"]
        if not value["cards"]:
            return [f"There is no record to judge yet: {waiting} of my market odds {'waits' if waiting == 1 else 'wait'} for {'its' if waiting == 1 else 'their'} day or week to be up." if waiting else
                    "There is no record to judge yet: I have given no market odds so far. Ask me for the odds of a coin or a share, and they are recorded and scored when their day or week is up."]
        return [*lines, f"{waiting} more {'is' if waiting == 1 else 'are'} not due yet."]
    if value.get("sentiment_view"):
        return [value["summary"], f"Source: {value['source']}. {value['basis']}"]
    if value.get("event_study"):
        return [value["verdict"], f"Source: {value['source']}. {value['basis']}"]
    return []
