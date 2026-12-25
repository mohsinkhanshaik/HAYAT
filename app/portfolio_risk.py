"""How much the recorded portfolio could move: today's holdings, carried back over their own daily prices.

The portfolio (app/portfolio.py) says what is held and what it is worth now. This asks what the same amounts would have
done on every day both sides have a price for (up to 720 days, Kraken's daily closes): the worst day, week and month, the
deepest fall from a high and how long it lasted, what one day in twenty costs, and which holding makes the ups and downs.
It is a description of those days, not a forecast and not advice: the next fall can be deeper than any in the record.

"What happens to my portfolio if bitcoin halves?" is worked out too: what that move alone does to the recorded amounts,
and what the other holdings did in weeks when that coin or share moved.
"""
from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Any

import numpy as np

from app.logging import log_swallowed
from app.portfolio import _COINS, _LEAD, usd

#: Fewer daily closes than this say nothing about a bad month; such a holding is named and left out.
FEWEST_DAYS = 90
TOOL_NAME = "portfolio_risk"
_log = logging.getLogger(__name__)


def _day(stamp: float) -> str:
    return datetime.fromtimestamp(stamp, UTC).date().isoformat()


def _worst(values: np.ndarray, days: list[str], span: int) -> dict[str, Any]:
    """The worst change over ``span`` days, and the day it ended."""
    changes = values[span:] / values[:-span] - 1
    index = int(np.argmin(changes))
    return {"pct": round(float(changes[index]) * 100, 1), "from": days[index], "to": days[index + span]}


def _deepest_fall(values: np.ndarray, days: list[str]) -> dict[str, Any]:
    highs = np.maximum.accumulate(values)
    falls = values / highs - 1
    bottom = int(np.argmin(falls))
    top = int(np.nonzero(values[:bottom + 1] == highs[bottom])[0][-1])             # the last day at the high it fell from
    after = np.nonzero(values[bottom:] >= values[top])[0]
    return {"pct": round(float(falls[bottom]) * 100, 1), "from": days[top], "to": days[bottom], "days_down": bottom - top,
            "recovered_after": int(after[0]) if len(after) and falls[bottom] < 0 else None, "now_pct": round(float(falls[-1]) * 100, 1)}


def read(portfolio: Any) -> dict[str, Any]:
    """The risk of today's recorded amounts, from the daily prices of each holding."""
    view = portfolio.view()
    amounts: dict[tuple[str, str], float] = {}
    cash = other = 0.0
    for row in view["holdings"]:
        if row["kind"] == "cash":
            cash += row["value_usd"] or 0.0
        elif row["price_usd"] is not None:
            key = (row["symbol"], row["kind"])
            coins = float(row["quantity"])
            amounts[key] = amounts.get(key, 0.0) + coins
            other += max(0.0, (row["value_usd"] or 0.0) - coins * row["price_usd"])         # priced tokens beside a watched address
    if not amounts:
        return {"portfolio_risk": True, "ready": False, "cash_usd": round(cash, 2),
                "left_out": [{"symbol": symbol, "why": "no price"} for symbol in view["unpriced"]],
                "why": "There is no stock or coin with a price in it" + (", only cash." if cash else ".")}
    closes: dict[tuple[str, str], dict[str, float]] = {}
    left_out = [{"symbol": symbol, "why": "no price"} for symbol in view["unpriced"]]
    for (symbol, kind), _amount in sorted(amounts.items()):
        try:
            _name, _kind, candles = portfolio.markets.candles(symbol, 1440, "crypto" if kind == "crypto" else "stock")
        except Exception as exc:  # an unlisted holding is named, the others are still read
            left_out.append({"symbol": symbol, "why": f"no daily prices ({str(exc)[:80]})"})
            continue
        series = {_day(item["time"]): float(item["close"]) for item in candles if item.get("close")}
        if len(series) < FEWEST_DAYS:
            left_out.append({"symbol": symbol, "why": f"only {len(series)} days of prices"})
            continue
        closes[symbol, kind] = series
    days = sorted(set.intersection(*(set(series) for series in closes.values()))) if closes else []
    if len(days) < FEWEST_DAYS:
        return {"portfolio_risk": True, "ready": False, "cash_usd": round(cash, 2), "left_out": left_out,
                "why": "The holdings have too few days of prices in common." if closes else "None of the holdings has enough daily prices."}
    keys = sorted(closes)
    each = np.array([[amounts[key] * closes[key][day] for day in days] for key in keys])                # holdings x days, in USD
    total = each.sum(axis=0) + cash
    moves = total[1:] / total[:-1] - 1
    now = float(total[-1])
    own = each[:, 1:] / each[:, :-1] - 1
    shares = each[:, -1] / now
    # Each holding's part of the ups and downs of today's mix: its weight times how far it moves with the whole.
    mixed = shares @ own
    spread = float(np.var(mixed))
    # The squared diversification ratio (Choueifaty and Coignard, 2008): two holdings that move as one count as one, two that
    # have nothing to do with each other as two.
    acts_like = float((shares @ own.std(axis=1)) ** 2 / spread) if spread else None
    parts = [float(shares[index] * np.cov(own[index], mixed, bias=True)[0, 1] / spread) if spread else 0.0 for index in range(len(keys))]
    holdings = sorted(({"symbol": key[0], "kind": key[1], "value_usd": round(float(each[index, -1]), 2), "share_of_value": round(float(shares[index]) * 100, 1),
                        "share_of_moves": round(parts[index] * 100, 1), "worst_month_pct": _worst(each[index], days, 30)["pct"],
                        "typical_day_pct": round(float(np.median(np.abs(own[index]))) * 100, 2)} for index, key in enumerate(keys)),
                      key=lambda row: -row["share_of_moves"])
    pairs = []
    for first in range(len(keys)):
        for second in range(first + 1, len(keys)):
            if own[first].std() and own[second].std():
                pairs.append({"pair": [keys[first][0], keys[second][0]], "correlation": round(float(np.corrcoef(own[first], own[second])[0, 1]), 2)})
    bad = np.sort(moves)[:max(1, len(moves) // 20)]
    highs = np.maximum.accumulate(total)
    return {
        "portfolio_risk": True, "ready": True, "days": len(days), "from": days[0], "to": days[-1], "value_usd": round(now, 2), "cash_usd": round(cash, 2),
        "tokens_left_out_usd": round(other, 2), "typical_day_pct": round(float(np.median(np.abs(moves))) * 100, 2),
        "bad_day_pct": round(float(bad[-1]) * 100, 1), "bad_day_average_pct": round(float(bad.mean()) * 100, 1),
        "worst_day": _worst(total, days, 1), "worst_week": _worst(total, days, 7), "worst_month": _worst(total, days, 30),
        "deepest_fall": _deepest_fall(total, days), "holdings": holdings, "pairs": sorted(pairs, key=lambda row: -row["correlation"]),
        "acts_like": round(acts_like, 1) if acts_like else None, "left_out": left_out,
        "fall_path": [[day, round(float(value / high - 1) * 100, 2)] for day, value, high in zip(days, total, highs)],
        "basis": (f"Today's amounts held through {len(days)} days ({days[0]} to {days[-1]}), the days every holding has a price for: Kraken's daily "
                  "closes, for a share its tokenized share. Cash stands still; exchange rates are not followed. What happened, not what will: the "
                  "next fall can be deeper. A description, not advice."),
    }


#: "If the market falls 30%": every coin and share at once.
EVERYTHING = "EVERYTHING"


def what_if(portfolio: Any, symbol: str, change_pct: float) -> dict[str, Any]:
    """What one coin's or share's move would do to the recorded amounts: alone, and with what the others did in its weeks."""
    symbol, change = str(symbol).strip().upper(), max(-100.0, min(float(change_pct), 1000.0)) / 100
    view = portfolio.view()
    held: dict[tuple[str, str], float] = {}
    cash = 0.0
    for row in view["holdings"]:
        if row["kind"] == "cash":
            cash += row["value_usd"] or 0.0
        elif row["value_usd"]:
            held[row["symbol"], row["kind"]] = held.get((row["symbol"], row["kind"]), 0.0) + row["value_usd"]
    left_out = [{"symbol": name, "why": "no price"} for name in view["unpriced"]]
    if not held:
        return {"portfolio_risk": True, "ready": False, "cash_usd": round(cash, 2), "left_out": left_out,
                "why": "There is no stock or coin with a price in it" + (", only cash." if cash else ".")}
    now = cash + sum(held.values())
    moved = {key: change for key in held if symbol in (key[0], EVERYTHING)}
    alone = now + sum(held[key] * part for key, part in moved.items())
    found: dict[str, Any] = {"portfolio_risk": True, "ready": True, "what_if": {"symbol": symbol, "change_pct": round(change * 100, 2)}, "value_usd": round(now, 2),
                             "held": bool(moved), "alone_usd": round(alone, 2), "alone_pct": round((alone / now - 1) * 100, 1), "left_out": left_out, "others": []}
    if symbol == EVERYTHING:
        return found
    weeks = {}
    for key in {*held, next(iter(moved), (symbol, "crypto"))}:
        try:
            _name, _kind, candles = portfolio.markets.candles(key[0], 1440, "crypto" if key[1] == "crypto" else "stock")
            weeks[key[0]] = {_day(item["time"]): float(item["close"]) for item in candles if item.get("close")}
        except Exception:  # without its past, a holding stands still in the second sum, and the reply says so
            log_swallowed(_log, f"reading the daily prices of {key[0]}")
    together = alone
    for key, value in sorted(held.items(), key=lambda item: -item[1]):
        if key in moved:
            continue
        days = sorted(set(weeks.get(key[0], {})) & set(weeks.get(symbol, {})))
        if len(days) < FEWEST_DAYS:
            left_out.append({"symbol": key[0], "why": f"too few days of prices together with {symbol}"})
            continue
        one, other = (np.array([weeks[name][day] for day in days]) for name in (symbol, key[0]))
        led, followed = one[7:] / one[:-7] - 1, other[7:] / other[:-7] - 1
        follows = float(np.cov(led, followed, bias=True)[0, 1] / np.var(led)) if np.var(led) else 0.0
        together += value * max(-1.0, follows * change)
        found["others"].append({"symbol": key[0], "per_ten_pct": round(follows * 10, 1), "days": len(days)})
    if found["others"]:
        found |= {"together_usd": round(together, 2), "together_pct": round((together / now - 1) * 100, 1)}
    return found


# ---------------------------------------------------------------------- in words
def _what_if_lines(value: dict[str, Any], left: str) -> list[str]:
    symbol, change = value["what_if"]["symbol"], value["what_if"]["change_pct"]
    move = {-50.0: "halves", 100.0: "doubles", -100.0: "goes to zero"}.get(change) or ("falls " if change < 0 else "rises ") + f"{abs(change):g}%"
    name = "every coin and share in it" if symbol == EVERYTHING else symbol

    def change_of(after: float, pct: float) -> str:
        return f"**{usd(after)}** ({'+' if pct > 0 else ''}{_pct(pct)}, {usd(abs(after - value['value_usd']))} {'more' if after > value['value_usd'] else 'less'})"

    if value["held"]:
        lines = [f"If {name} {move}" + ("" if symbol == EVERYTHING else " and nothing else moves") + f", your portfolio goes from {usd(value['value_usd'])} to "
                 f"{change_of(value['alone_usd'], value['alone_pct'])}."]
    else:
        lines = [f"You have no {symbol} recorded, so on its own it changes nothing in your {usd(value['value_usd'])}."]
    if value["others"]:
        moves = [f"{item['symbol']} {'losing' if (item['per_ten_pct'] < 0) == (change > 0) else 'gaining'} about {abs(item['per_ten_pct']):g}%" for item in value["others"][:4]]
        lines.append(f"It rarely moves alone: in the past, a week in which {symbol} {'lost' if change < 0 else 'gained'} 10% went with " + ", ".join(moves)
                     + f". Carried over, the whole would stand at {change_of(value['together_usd'], value['together_pct'])}.")
    if left:
        lines.append(f"Not in this: {left}.")
    return [*lines, "A sum with your recorded amounts" + (" and past weeks, not a forecast and not advice: in a real crash the others can fall further."
                                                         if value["others"] else ", not a forecast and not advice.")]


def _pct(value: float) -> str:
    return f"{value:.1f}%".replace("-", "−")


def _loss(value: dict[str, Any], pct: float) -> str:
    return f"{_pct(pct)} ({usd(value['value_usd'] * pct / 100)} on today's value)"


def report_lines(value: dict[str, Any]) -> list[str]:
    left = "; ".join(f"{item['symbol']}: {item['why']}" for item in value.get("left_out") or [])
    if not value.get("ready"):
        return [f"I can't work out how much your portfolio could move: {value.get('why', '')}" + (f" Left out: {left}." if left else ""),
                "Record what you hold elsewhere first, for example “I hold 0.25 BTC at 58000 on Coinbase” or “add 10 AAPL shares at 180”."]
    if value.get("what_if"):
        return _what_if_lines(value, left)
    fall, month = value["deepest_fall"], value["worst_month"]
    lines = [f"With what you hold today ({usd(value['value_usd'])}), over the last {value['days']} days:",
             f"- **A normal day** moves it {value['typical_day_pct']:g}% either way. One day in twenty costs {_loss(value, value['bad_day_pct'])} or more.",
             f"- **The worst:** a day of {_loss(value, value['worst_day']['pct'])}, {value['worst_day']['to']}; a week of {_pct(value['worst_week']['pct'])}; "
             f"a month of {_loss(value, month['pct'])}, {month['from']} to {month['to']}."]
    if fall["pct"] < 0:
        lines.append(f"- **The deepest fall** from a high: {_loss(value, fall['pct'])}, from {fall['from']} to {fall['to']}. "
                     + (f"It was back at the old high {fall['recovered_after']} days later." if fall["recovered_after"] is not None else
                        f"It has not been back at that high since; now it stands {abs(fall['now_pct']):.1f}% under its highest point."))
    makers = [row for row in value["holdings"] if row["share_of_moves"] >= 1][:4]
    if makers:
        lines.append("- **What makes the ups and downs:** " + "; ".join(f"{row['symbol']} {row['share_of_moves']:.0f}% (it is {row['share_of_value']:.0f}% of the value)"
                                                                         for row in makers) + ".")
    if len(value["holdings"]) > 1 and value["pairs"]:
        closest = value["pairs"][0]
        together = ("move almost as one" if closest["correlation"] >= 0.8 else "mostly move together" if closest["correlation"] >= 0.5 else
                    "move together a little" if closest["correlation"] >= 0.2 else "hardly move together")
        linked = f"{closest['correlation']:.2f}".replace("-", "−")
        lines.append(f"- **How spread out it is:** {closest['pair'][0]} and {closest['pair'][1]} {together} (correlation {linked})."
                     + (f" For the ups and downs your {len(value['holdings'])} holdings count as about {value['acts_like']:g} separate ones." if value["acts_like"] else ""))
    if left:
        lines.append(f"Not in this: {left}.")
    if value["tokens_left_out_usd"] >= 1:
        lines.append(f"Also not in this: {usd(value['tokens_left_out_usd'])} in tokens at a watched address.")
    return [*lines, value["basis"]]


# ---------------------------------------------------------------------- tool and chat
def register(registry: Any, portfolio: Any) -> None:
    registry.register(TOOL_NAME, "How much the owner's recorded portfolio could move: today's holdings carried back over up to 720 days of their own "
                      "daily prices. Worst day, week and month, the deepest fall and how long it lasted, what one day in twenty costs, which holding "
                      "makes the ups and downs, and how far the holdings move together. With symbol and change_pct instead: what the portfolio would be "
                      "worth if that coin or share moved by so much (EVERYTHING for all of them). Describes the past; no forecast, no advice, no trading.",
                      {"type": "object", "properties": {"symbol": {"type": "string", "maxLength": 12}, "change_pct": {"type": "number", "minimum": -100, "maximum": 1000}},
                       "required": [], "additionalProperties": False}, "low", "public_api_get",
                      lambda symbol="", change_pct=None: what_if(portfolio, symbol, change_pct) if symbol and change_pct is not None else read(portfolio))


_MINE = r"(?:my|the|our)\s+(?:whole\s+|entire\s+)?(?:portfolio|holdings|investments?|stocks?(?:\s+and\s+(?:crypto|coins))?|crypto(?:\s+holdings)?|coins|positions?)"
_SPAN = r"(?:day|week|month|year)"
_ASKS = re.compile(
    _LEAD + r"(?:"
    rf"how\s+(?:risky|volatile|safe|diversified|spread\s+out)\s+(?:is|are)\s+{_MINE}"
    rf"|(?:is|are)\s+{_MINE}\s+(?:too\s+|very\s+|that\s+|really\s+|at\s+all\s+)?(?:risky|volatile|safe|dangerous)(?:\s+(?:enough|at\s+all|now|right\s+now))?"
    rf"|(?:show|check|analy[sz]e|calculate|work\s+out)\s+(?:me\s+)?(?:the\s+)?risks?\s+(?:of|in|for)\s+{_MINE}"
    rf"|what(?:'s|\s+is|\s+are)\s+the\s+risks?\s+(?:of|in|with|for)\s+{_MINE}"
    rf"|how\s+bad\s+(?:can|could|might)\s+(?:it|things)\s+get\s+(?:for|with|in)\s+{_MINE}"
    rf"|which\s+(?:one\s+)?of\s+{_MINE}\s+(?:is|are)\s+(?:the\s+)?(?:riskiest|most\s+(?:risky|volatile)|wildest|safest)"
    rf"|(?:what(?:'s|\s+is)|which(?:\s+one)?\s+is)\s+my\s+(?:riskiest|most\s+(?:risky|volatile)|safest)\s+(?:holding|coin|stock|share|investment|position)"
    rf"|(?:would|could|will|can)\s+{_MINE}\s+(?:survive|get\s+through|withstand|stand|take)\s+(?:a|another)\s+(?:market\s+)?(?:crash|bear\s+market|downturn|recession)"
    rf"|what(?:'s|\s+is|\s+was)\s+(?:the\s+)?worst\s+{_SPAN}\s+(?:for\s+|of\s+)?(?:{_MINE})(?:\s+(?:ever\s+)?(?:had|has\s+(?:ever\s+)?had))?"
    r"|what(?:'s|\s+is|\s+was)\s+my\s+(?:portfolio|crypto|holdings)(?:'s|s')?\s+worst\s+" + _SPAN +
    rf"|what\s+(?:could|can|might|would)\s+i\s+lose\s+(?:on|with|from)\s+{_MINE}(?:\s+in\s+(?:a|one)\s+(?:bad\s+)?(?:{_SPAN}|crash))?"
    rf"|(?:show\s+(?:me\s+)?)?(?:my\s+)?portfolio\s+risks?(?:\s+(?:analysis|check|report))?"
    rf"|how\s+much\s+(?:could|can|might|would)\s+(?:i|{_MINE})\s+lose(?:\s+(?:on|with|from)\s+{_MINE})?(?:\s+in\s+(?:a|one)\s+(?:bad\s+)?(?:{_SPAN}|crash))?"
    rf"|what(?:'s|\s+is)\s+(?:the\s+)?worst(?:[\s-]+case)?\s+(?:for|of|with|on|in)\s+{_MINE}"
    rf"|(?:am\s+i|(?:is|are)\s+{_MINE})\s+(?:well\s+)?(?:diversified|spread\s+out)(?:\s+enough)?"
    rf"|which\s+(?:holding|coin|stock|position)\s+(?:moves|drives|makes)\s+{_MINE}(?:\s+(?:the\s+)?most)?"
    rf"|how\s+(?:far|much)\s+(?:could|can|might|would|did|has)\s+{_MINE}\s+(?:fall|fell|fallen|drop|dropped|crash|sink|go\s+down)(?:\s+in\s+(?:a|one)\s+(?:bad\s+)?(?:{_SPAN}|crash))?"
    r")\s*[?.!]*$", re.I)
_DOWN = r"(?:falls?|fell|drops?|dropped|crash(?:es|ed)?|loses?|lost|goes\s+down|went\s+down|sinks?|sank|tanks?|tanked)"
_UP = r"(?:rises?|rose|goes\s+up|went\s+up|gains?|gained|climbs?|climbed|jumps?|jumped)"
_IF = re.compile(
    r"\bif\s+(?P<what>the\s+(?:whole\s+|crypto\s+|stock\s+)?market|everything|crypto|all\s+(?:of\s+)?(?:it|them|my\s+coins)|(?:the\s+price\s+of\s+)?[A-Za-z][\w.]{1,11})\s+"
    r"(?:would\s+|were\s+to\s+|should\s+|suddenly\s+)?(?:(?P<half>halves|halved|halve|(?:falls?|drops?|goes\s+down)\s+by\s+half)|(?P<double>doubles?|doubled)|"
    r"(?P<zero>(?:goes|went|go|falls?|drops?)\s+to\s+(?:zero|0|nothing))|"
    rf"(?:(?P<down>{_DOWN})|(?P<up>{_UP}))\s+(?:by\s+)?(?:another\s+)?(?P<pct>\d{{1,3}}(?:\.\d+)?)\s*(?:%|per\s*cent))", re.I)
#: The rest of the sentence has to be about the owner's own money: "what if bitcoin halves?" alone is a question about bitcoin.
_OWN_MONEY = re.compile(rf"{_MINE}|\b(?:do|would|will|could|did)\s+i\s+(?:lose|still\s+have|have\s+left|have|gain|make|be\s+left\s+with)\b|\bi(?:'d|\s+would)\s+(?:lose|have\s+left)\b", re.I)


def _supposed(text: str) -> dict[str, Any] | None:
    """"What happens to my portfolio if bitcoin falls 30%?": which coin or share, and by how much."""
    if (found := _IF.search(text)) is None or _OWN_MONEY.search(text[:found.start()] + " " + text[found.end():]) is None:
        return None
    from app.markets import STOCK_ALIASES

    words = re.sub(r"(?i)^the\s+price\s+of\s+", "", found["what"]).lower()
    if words.startswith(("the ", "all ")) or words in ("everything", "crypto"):
        symbol = EVERYTHING
    elif words in _COINS:
        symbol = _COINS[words]
    elif words in STOCK_ALIASES:
        symbol = STOCK_ALIASES[words]
    elif found["what"].isupper():
        symbol = found["what"]
    else:
        return None                                                       # "if she loses 20%" names no coin
    change = -50.0 if found["half"] else 100.0 if found["double"] else -100.0 if found["zero"] else float(found["pct"]) * (-1 if found["down"] else 1)
    return {"symbol": symbol, "change_pct": change} if -100 <= change <= 1000 else None


def risk_request(text: str) -> dict[str, Any] | None:
    value = " ".join(str(text or "").split())
    if not value or len(value) > 160:
        return None
    if supposed := _supposed(value):
        return {"tool": TOOL_NAME, "arguments": supposed}
    return {"tool": TOOL_NAME, "arguments": {}} if _ASKS.match(value) else None
