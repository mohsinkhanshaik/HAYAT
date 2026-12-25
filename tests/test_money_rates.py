"""Exchange rates, raw materials, share indexes and their alerts (app/money_rates.py). No network: the sources are written here."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from app.intent.router import IntentRouter
from app.markets import MarketData, register_market_tools
from app.money_rates import MoneyRates, alert_key, alert_request, alert_words, currency, rate_figure, rates_request, register_money_rates_tools, report_lines
from app.session import SessionState

TODAY = date(2026, 12, 22)
#: One US dollar on that day, and how much more it bought than a year before.
DOLLAR = {"INR": (92.40, .03), "EUR": (.926, .02), "AED": (3.6725, 0.0), "GBP": (.79, .01), "JPY": (158.0, .05), "AUD": (1.51, 0.0), "CAD": (1.38, 0.0), "CHF": (.88, 0.0), "CNY": (7.05, 0.0), "SGD": (1.29, 0.0), "PKR": (279.0, 0.0), "BRL": (5.4, .02), "USD": (1.0, 0.0), "XAU": (1 / 3600, -.10), "XAG": (1 / 40, 0.0),
          "XPT": (1 / 1500, 0.0), "XPD": (1 / 1400, 0.0)}


def _worth(code: str, day: date) -> float:
    now, year = DOLLAR[code]
    return now * (1 - year * (TODAY - day).days / 365)


class Sources:
    """Frankfurter, gold-api.com, the EIA's list, the St. Louis Fed and the second source for rates; ``down`` names those that fail."""

    def __init__(self, *down: str) -> None:
        self.down, self.asked = down, []

    def fetch(self, url, max_bytes=0, accept=None, timeout=None):
        self.asked.append(url)
        if any(part in url for part in self.down):
            raise OSError("no answer")
        parts, query = urlsplit(url), {key: found[0] for key, found in parse_qs(urlsplit(url).query).items()}
        if "frankfurter" in url:
            base, start, end = query["base"].upper(), date.fromisoformat(query["from"]), date.fromisoformat(query.get("to") or str(TODAY))
            days = [start + timedelta(days=number) for number in range((min(end, TODAY) - start).days + 1)]
            days = [day for day in days if day.weekday() < 5 and ("group" not in query or day.day <= 7 and day.weekday() == 0)]
            answer = json.dumps([{"date": str(day.replace(day=1) if "group" in query else day), "base": base, "quote": quote, "rate": _worth(quote, day) / _worth(base, day)} for day in days for quote in query["quotes"].upper().split(",")])
        elif "gold-api" in url:
            answer = json.dumps({"price": {"XAU": 3600.0, "XAG": 40.0, "XPT": 1500.0, "XPD": 1400.0, "HG": 5.4}[parts.path.rsplit("/", 1)[1]], "updatedAt": "2026-12-22T10:15:00Z"})
        elif "eia.gov" in url:
            answer = "<h2>Wholesale Spot Petroleum Prices, 12/21/26 Close</h2><table><tr><td>Brent</td><td>92.01</td><td>+1.8</td></tr><tr><td>WTI</td><td>84.47</td><td>+1.0</td></tr></table>"
        elif "stlouisfed" in url:
            series, start = query["id"], date.fromisoformat(query["cosd"])
            monthly = series.startswith("P")
            top = {"SP500": 7349.16, "DJIA": 49799.83, "NASDAQCOM": 25017.28, "VIXCLS": 17.0, "NIKKEI225": 61013.6, "DCOILBRENTEU": 92.0, "DCOILWTICO": 84.0, "PWHEAMTUSDM": 196.35, "PCOPPUSDM": 11900.0}[series]
            until = TODAY - timedelta(days=8 if series.startswith("DCOIL") else 1)
            days = [start + timedelta(days=number) for number in range((until - start).days + 1)]
            days = [day for day in days if (day.day == 1 and day < date(2026, 12, 1) if monthly else day.weekday() < 5)]
            answer = "observation_date," + series + "\n" + "\n".join(f"{day},{'.' if day.day == 25 and not monthly else round(top * (1 - .1 * (until - day).days / 365), 4)}" for day in days)
        elif "er-api" in url:
            answer = json.dumps({"time_last_update_unix": 1798070400, "rates": {code: found[0] for code, found in DOLLAR.items()}})
        else:
            raise OSError(f"Host could not be resolved: {url}")
        return SimpleNamespace(status_code=200, content=answer.encode())


class Market:
    """The live prices HAYAT reads from Kraken."""

    def quote(self, symbol, quote="USD", asset="auto"):
        return {"symbol": symbol, "price": {"BTC": 45000.0, "ETH": 1500.0, "SPY": 727.93, "QQQ": 620.0}[symbol], "change_today_pct": -.7}


def _rates(*down: str) -> MoneyRates:
    return MoneyRates(lambda sources=Sources(*down): sources, lambda: Market(), today=lambda: TODAY)


def _say(text: str, *down: str) -> str:
    found = rates_request(text, today=TODAY)
    assert found, text
    rates = _rates(*down)
    return report_lines({"currency_convert": rates.convert, "commodity_price": lambda name="all", currency="USD", **rest: rates.commodity(name, currency, **rest), "stock_index": rates.index}[found[0]](**found[1]))


# ---------------------------------------------------------------------- how people ask
@pytest.mark.parametrize(("text", "tool", "arguments"), [
    ("convert 100 usd to inr", "currency_convert", {"amount": 100.0, "base": "usd", "target": "inr"}), ("100 dollars in euros", "currency_convert", {"amount": 100.0, "base": "dollars", "target": "euros"}),
    ("how much is 250 euros in rupees?", "currency_convert", {"amount": 250.0, "base": "euros", "target": "rupees"}), ("$1,250.50 to yen", "currency_convert", {"amount": 1250.5, "base": "$", "target": "yen"}),
    ("convert 1 lakh rupees to dollars", "currency_convert", {"amount": 100000.0, "base": "rupees", "target": "dollars"}), ("5k usd to eur", "currency_convert", {"amount": 5000.0, "base": "usd", "target": "eur"}),
    ("how many rupees is 100 dollars?", "currency_convert", {"amount": 100.0, "base": "dollars", "target": "rupees"}), ("usd to inr", "currency_convert", {"base": "usd", "target": "inr"}), ("eur/usd", "currency_convert", {"base": "eur", "target": "usd"}),
    ("is the euro up today?", "currency_convert", {"base": "euro", "asked": "up", "span": "day"}), ("usd to inr on 5 march 2024", "currency_convert", {"base": "usd", "target": "inr", "date": "2024-03-05"}),
    ("gold price in dubai", "commodity_price", {"name": "gold", "currency": "AED"}), ("22 carat gold rate", "commodity_price", {"name": "gold", "carat": 22}), ("10 grams of gold in rupees", "commodity_price", {"name": "gold", "currency": "INR", "unit": "grams", "amount": 10.0}),
    ("22 carat gold in dubai", "commodity_price", {"name": "gold", "carat": 22, "currency": "AED"}), ("what is 24 carat gold per gram?", "commodity_price", {"name": "gold", "carat": 24, "unit": "gram", "amount": 1.0}),
    ("brent price", "commodity_price", {"name": "brent"}), ("has oil fallen this month?", "commodity_price", {"name": "oil", "asked": "down", "span": "month"}), ("wheat price", "commodity_price", {"name": "wheat"}), ("commodity prices", "commodity_price", {"name": "all"}),
    ("show me the exchange rates", "currency_convert", {"base": "USD"}), ("show me the gold chart for the year", "commodity_price", {"name": "gold", "asked": "chart", "span": "year"}),
    ("gold chart in rupees per gram for the last 5 years", "commodity_price", {"name": "gold", "currency": "INR", "unit": "gram", "amount": 1.0, "asked": "chart", "span": "5 years"}),
    ("graph of the dollar against the rupee", "currency_convert", {"base": "dollar", "target": "rupee", "asked": "chart", "span": "year"}), ("euro to dollar chart for the last 5 years", "currency_convert", {"base": "euro", "target": "dollar", "asked": "chart", "span": "5 years"}),
    ("how is the stock market doing?", "stock_index", {"name": "market", "asked": "move", "span": "day"}), ("is the market up today?", "stock_index", {"name": "market", "asked": "up", "span": "day"}), ("how is the stock market today?", "stock_index", {"name": "market", "asked": "move", "span": "day"}),
    ("where is the nikkei?", "stock_index", {"name": "Nikkei 225", "asked": "move", "span": "day"}), ("s&p 500 chart for the last 10 years", "stock_index", {"name": "S&P 500", "asked": "chart", "span": "10 years"}),
    ("can you show me the euro rate", "currency_convert", {"base": "euro"}), ("dollar rate in pakistan today", "currency_convert", {"base": "dollar", "target": "PKR"}), ("chf rate", "currency_convert", {"base": "chf"}),
    ("how much is one euro?", "currency_convert", {"base": "euro"}), ("exchange rate", "currency_convert", {"base": "USD"}), ("euro dollar chart", "currency_convert", {"base": "euro", "target": "dollar", "asked": "chart", "span": "year"}),
    ("how did the dow do this week?", "stock_index", {"name": "Dow Jones", "asked": "move", "span": "week"}), ("what's the vix at?", "stock_index", {"name": "VIX", "asked": "move", "span": "day"}),
])
def test_how_people_ask(text, tool, arguments):
    assert rates_request(text, today=TODAY) == (tool, arguments)
    assert IntentRouter(None).route(text, SessionState()).entities["plain_steps"][0][0] == tool


@pytest.mark.parametrize("text", [
    "convert 20 pounds to kg", "how much is 5 dollars?", "is gold a good investment?", "will gold go up?", "bitcoin price", "1 btc to usd", "gold ring", "i have 100 dollars", "petrol price", "house price", "what is the euro?", "who invented the dollar?",
    "is lead dangerous?", "how much is rice?", "real madrid price", "how do I convert euros to dollars in excel?", "how much is a coffee in rome?", "oil change price", "what is oil?", "how much sugar is in cola?", "gas price", "convert this file to pdf",
    "20 euros", "how much is 50% of 200 dollars?", "send 100 dollars to Ahmed", "buy 100 dollars of gold", "sterling silver price", "what is the stock market?", "where is the market?", "how is the housing market doing?", "is the stock market open today?",
    "show me a real chart", "draw gold", "what is the s&p 500?", "what is 22 carat gold?", "is 22 carat gold better than 18 carat gold?",
    "top rate", "try rate", "heart rate", "my day rate", "what is a dollar?", "what is the real rate of return?", "what is the pound to kilo rate",
])
def test_other_sentences_with_the_same_words(text):
    assert rates_request(text, today=TODAY) is None


# ---------------------------------------------------------------------- what is answered
def test_an_amount_in_another_currency():
    text = _say("convert 100 usd to inr")
    assert text.splitlines()[:2] == ["100 US dollars are 9,240.00 Indian rupees.", "The rate: 1 US dollar = 92.40 Indian rupees."] and "Frankfurter" in text and "22 December 2026" in text
    assert _say("0.5 btc in euros").startswith("0.5 BTC is 20,835.00 euros.") and "the last trade on Kraken" in _say("0.5 btc in euros")
    assert _say("how much was 100 dollars in euros on 5 march 2024?").startswith("On 5 March 2024, 100 US dollars were 87.41 euros.\nNow it is 92.60: the US dollar is up 5.9% since then.")


def test_the_second_source_stands_in_for_the_first():
    text = _say("convert 100 usd to inr", "frankfurter")
    assert text.startswith("100 US dollars are 9,240.00 Indian rupees.") and "Rates By Exchange Rate API" in text
    with pytest.raises(OSError):
        _say("convert 100 usd to inr", "frankfurter", "er-api")
    with pytest.raises(ValueError, match="I don't know a currency called “blorp”"):
        _rates().convert("blorp", "inr")
    assert currency("quid") == "GBP" and currency("rupees") == "INR" and currency("house") == ""


def test_a_rate_is_written_as_people_write_it():
    assert [rate_figure(value) for value in (92.4, 1.0797, 0.926, 1.2, 0.0108225, 0.00000123)] == ["92.40", "1.0797", "0.926", "1.20", "0.01082", "0.00000123"]


def test_the_movement_comes_first_and_the_picture_says_the_same():
    text = _say("is the dollar up against the rupee this year?")
    assert text.startswith("Yes: the US dollar is up 3.1% over the last 12 months against the Indian rupee.")
    value = _rates().convert("usd", "inr", asked="up", span="year")
    assert value["drawn"]["change_pct"] == pytest.approx(value["rates"]["INR"]["before"]["year"]["change_pct"]) and Path(value["drawn"]["picture"]).is_file() and value["drawn"]["picture"] in report_lines(value)
    assert "drawn" not in _rates().convert("usd", "inr", asked="up", span="day") and "drawn" not in _rates().convert("usd", "inr", 100)


def test_gold_by_the_gram_and_its_chart_in_the_same_money():
    text = _say("22 carat gold price in dubai")
    assert text.startswith("22-carat gold is at AED 389.64 a gram right now.") and "a shop adds its making charge and tax" in text and "1 US dollar = 3.6725 UAE dirhams" in text
    ten = _say("10 grams of gold in rupees")
    assert ten.startswith("10 grams of gold are ₹106,946.24 right now.")
    text = _say("chart of the 22 carat gold price in dubai this year")
    assert text.startswith("22-carat gold over the last 12 months: up 10.0%, from AED 354.22 on 22 December 2025 to AED 389.64 a gram on 22 December 2026.")
    assert "the newest point is the spot price at gold-api.com" in text and ".png" in text


def test_oil_and_a_monthly_price():
    text = _say("oil price")
    assert "- Brent crude oil: $92.01 a barrel, up 1.8% on the day" in text and "- WTI crude oil: $84.47 a barrel" in text and "Closing prices of 21 December 2026" in text and "eia.gov" in text
    wheat = _say("wheat price")
    assert "$193.66 a tonne (November 2026, the newest month published)" in wheat and "not a shop price" in wheat
    chart = _say("wheat price chart")
    assert "up 11.3%, from $174.03 in November 2025 to $193.66 a tonne in November 2026." in chart
    behind = _say("oil price", "eia.gov")                               # the daily list is away: the public series, a week behind
    assert "Closing prices of 14 December 2026" in behind and "St. Louis Fed" in behind
    assert "The chart is in US dollars." in _say("oil chart in rupees")
    with pytest.raises(ValueError, match="I have no price source for “lithium”"):
        _rates().commodity("lithium")


def test_the_chart_of_a_monthly_price_covers_the_months_the_words_count():
    """The first of the twelve months was missing: up 10.3% in the picture, 11.3% in the reply (2026-12-23)."""
    value = _rates().commodity("wheat", "USD", asked="chart", span="year")
    assert value["drawn"]["points"] == 13 and value["drawn"]["first"][0] == "2025-11-01"
    assert value["drawn"]["change_pct"] == pytest.approx(value["changes"]["year"]["change_pct"], abs=.01)


def test_the_market_and_one_index():
    text = _say("how is the stock market doing?")
    lines = text.splitlines()
    assert lines[0].startswith("The S&P 500 is down 0.7% today, going by the fund that follows the S&P 500") and [line.split(":")[0] for line in lines[1:4]] == ["- S&P 500", "- Dow Jones", "- Nasdaq"]
    assert "Closing levels of 21 December 2026. Source: S&P Dow Jones Indices and Nasdaq, published by the St. Louis Fed" in text
    assert _say("is the market up today?").startswith("No: the S&P 500 is down 0.7% today")
    vix = _say("what's the vix at?")
    assert "VIX: 17.00" in vix and "above 30 is fear" in vix and "Source: Cboe, published" in vix and "fund" not in vix
    chart = _say("s&p 500 chart for the last 5 years")
    assert chart.startswith("S&P 500 over the last 5 years: up ") and "to 7,349.16 on 21 December 2026." in chart and ".png" in chart
    with pytest.raises(ValueError, match="I have no open source for the index “sensex”"):
        _rates().index("sensex")
    with pytest.raises(ValueError, match="can't be read at the moment"):
        _rates("stlouisfed").index("market")


# ---------------------------------------------------------------------- price alerts
def test_what_an_alert_is_kept_under():
    assert [alert_key(said) for said in ("gold", "GOLD", "gold@AED/gram", "oil", "wti", "USD/INR", "usd/inr", "USD/USD", "BTC", "AAPL", "silver/kg", "gold@XYZ")] == ["gold", "gold", "gold@AED/gram", "brent", "wti", "USD/INR", "USD/INR", "", "", "", "silver/kg", "gold"]
    name, written = alert_words("gold@AED/gram")
    assert (name, written(440.0)) == ("gold", "AED 440.00 a gram")
    name, written = alert_words("USD/INR")
    assert (name, written(90.0)) == ("1 US dollar", "90.00 Indian rupees")
    assert _rates().value_of("gold") == 3600.0 and _rates().value_of("USD/INR") == pytest.approx(92.4) and _rates().value_of("brent") == 92.01 and _rates().value_of("gold@AED/gram") == pytest.approx(3600 / 31.1034768 * 3.6725)


@pytest.mark.parametrize(("text", "arguments"), [
    ("tell me when gold goes above 3700", {"action": "add", "symbol": "gold", "price": 3700.0, "direction": "above"}), ("let me know if the dollar drops below 90 rupees", {"action": "add", "symbol": "USD/INR", "price": 90.0, "direction": "below"}),
    ("tell me when brent falls under 80", {"action": "add", "symbol": "brent", "price": 80.0, "direction": "below"}), ("tell me when gold reaches 440 dirhams a gram", {"action": "add", "symbol": "gold@AED/gram", "price": 440.0}),
    ("alert me when bitcoin goes above 90000", None), ("tell me when dinner is at 8", None), ("tell me when the train reaches 10", None),
])
def test_how_an_alert_is_asked_for(text, arguments):
    assert alert_request(text) == (("market_alerts", arguments) if arguments else None)


def test_an_alert_on_gold_is_kept_and_fires_once(tmp_path):
    sources = Sources()
    markets = MarketData(sources, tmp_path / "markets.json")
    markets.rates = MoneyRates(lambda: sources, lambda: Market(), today=lambda: TODAY)
    added = markets.alerts("add", "gold", price=3500.0, direction="above")
    assert [row["symbol"] for row in added["alerts"]] == ["gold"]
    fired = markets.alerts("check")
    assert [row["symbol"] for row in fired["triggered"]] == ["gold"] and not markets.alerts("check")["triggered"]


def test_in_the_chat():
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        for name in ("currency_convert", "commodity_price", "stock_index"):
            runtime.registry._tools.pop(name)
        register_money_rates_tools(runtime.registry, _rates())
        say = lambda text: runtime.assistant.handle(text).response.display_text
        assert say("How much is 100 dollars in rupees?").startswith("100 US dollars are 9,240.00 Indian rupees.")
        assert say("Is the stock market up today?").startswith("No: the S&P 500 is down 0.7% today")
        chart = say("Show me the gold chart for the year")
        assert chart.startswith("Gold over the last 12 months: up 10.0%, from $3,272.73 on 22 December 2025") and Path(next(line for line in chart.splitlines() if line.endswith(".png"))).is_file()
    finally:
        runtime.close()


def test_the_tools_accept_only_what_they_know():
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, Path.cwd()))
    register_money_rates_tools(registry, _rates())
    register_market_tools(registry, MarketData(Sources()))
    assert not registry.execute("currency_convert", {"base": "usd", "asked": "sideways"}).success
    assert not registry.execute("stock_index", {"name": "market", "span": "century"}).success
    assert registry.execute("commodity_price", {"name": "gold"}).output["metal"] is True
