"""World prices: the table and its charts (app/world_prices.py) and the Trade Center's page (app/gui_markets_world.py). No network."""
from __future__ import annotations

import time
from datetime import date, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from app.gui_markets_world import FIRST, SPANS, LineChart, alert_name, change_text, day_text, question, row_of, writer
from app.gui_theme import Palette
from app.money_rates import _INDEXES, MoneyRates, alert_key
from app.world_prices import MONEY, history, table
from tests.test_money_rates import TODAY, Market, Sources

#: The newest figure of every series of the St. Louis Fed, in the unit the series has.
NEWEST = {"SP500": 7349.16, "DJIA": 49799.83, "NASDAQCOM": 25017.28, "NASDAQ100": 27100.5, "VIXCLS": 17.0, "NIKKEI225": 61013.6, "DCOILBRENTEU": 92.0, "DCOILWTICO": 84.0, "DHHNGSP": 3.42,
          "PCOPPUSDM": 11900.0, "PWHEAMTUSDM": 196.35, "PCOFFOTMUSDM": 385.0}


class World(Sources):
    """The other sources, and the St. Louis Fed giving several series in one answer, each from its own first day on. A series it does
    not know is simply not in the answer, as in the real one; ``down`` can name such a series."""

    def fetch(self, url, max_bytes=0, accept=None, timeout=None):
        if "stlouisfed" not in url:
            return super().fetch(url, max_bytes, accept, timeout)
        self.asked.append(url)
        query = parse_qs(urlsplit(url).query)
        series, starts = query["id"][0].split(","), query["cosd"][0].split(",")
        if any(part in url for part in self.down if part not in series):
            raise OSError("no answer")
        assert len(series) == len(starts), "one first day for all: the whole history comes"
        series, starts = zip(*((name, start) for name, start in zip(series, starts) if name not in self.down))
        rows: dict[date, dict[str, str]] = {}
        for name, start in zip(series, starts):
            monthly = name.startswith("P")
            until = TODAY - timedelta(days=1)
            for number in range((until - date.fromisoformat(start)).days + 1):
                day = date.fromisoformat(start) + timedelta(days=number)
                if day.day == 1 and day < date(2026, 12, 1) if monthly else day.weekday() < 5:
                    figure = "." if day.day == 25 and not monthly else str(round(NEWEST.get(name, 100.0) * (1 - .1 * (until - day).days / 365), 4))
                    rows.setdefault(day, {})[name] = figure
        text = "\n".join([",".join(["observation_date", *series]), *(",".join([str(day), *(rows[day].get(name, "") for name in series)]) for day in sorted(rows))])
        return SimpleNamespace(status_code=200, content=text.encode())


def rates(*down: str) -> MoneyRates:
    sources = World(*down)
    found = MoneyRates(lambda: sources, lambda: Market(), today=lambda: TODAY)
    found.sources = sources
    return found


def rows_of(value) -> dict[str, dict]:
    return {row["key"]: row for group in value["groups"] for row in group["rows"]}


# ---------------------------------------------------------------------- the table
def test_every_price_stands_in_its_group():
    value = table(rates())
    rows = rows_of(value)
    assert [group["title"] for group in value["groups"]] == ["Metals", "Energy", "Farm goods", "Currencies, for 1 US dollar", "Share indexes"]
    assert len(rows) == 45 and value["missing"] == [] and set(_INDEXES) == {row["name"] for key, row in rows.items() if key.startswith("index:")}
    gold, wheat, coffee = rows["metal:gold"], rows["goods:wheat"], rows["goods:coffee"]
    assert (gold["shown"], gold["unit"], gold["at"], gold["monthly"]) == ("$3,600.00", "per troy ounce", "2026-12-22", False)
    assert gold["changes"]["year"] == pytest.approx(10, abs=.2) and gold["changes"]["day"] is not None
    # A monthly average has no yesterday and no last week.
    assert wheat["monthly"] and wheat["at"] == "2026-11-01" and wheat["changes"]["day"] is wheat["changes"]["week"] is None and wheat["changes"]["year"] == pytest.approx(11, abs=1.5)
    assert wheat["unit"] == "per tonne" and coffee["unit"] == "per pound" and coffee["price"] < 4                # cents in the source, dollars in the table
    assert rows["money:INR"]["name"] == "Indian rupees" and rows["money:INR"]["unit"] == "INR" and rows["money:INR"]["price"] == pytest.approx(92.4)
    assert rows["oil:brent"]["changes"]["day"] == 1.8 and rows["index:S&P 500"]["shown"] == "7,349.16"
    assert "gold-api.com" in value["source"] and "St. Louis Fed" in value["source"]


def test_the_table_and_the_chat_tell_the_same_figures():
    one = rates()
    rows = rows_of(table(one))
    assert one.commodity("gold")["usd"] == rows["metal:gold"]["price"] and one.commodity("gold")["changes"]["year"]["change_pct"] == rows["metal:gold"]["changes"]["year"]
    assert one._series("wheat")["changes"]["year"]["change_pct"] == rows["goods:wheat"]["changes"]["year"]
    index = one.index("Dow Jones")["rows"][0]
    assert index["level"] == rows["index:Dow Jones"]["price"] and index["changes"]["month"]["change_pct"] == rows["index:Dow Jones"]["changes"]["month"]


def test_few_requests_and_the_next_reading_costs_only_the_metals():
    one = rates()
    table(one)
    asked = len(one.sources.asked)
    assert asked <= 19 and all(len(parse_qs(urlsplit(url).query)["id"][0].split(",")) <= 10 for url in one.sources.asked if "stlouisfed" in url)
    table(one)
    assert len(one.sources.asked) == asked                                      # every source keeps its answer for a while


def test_a_price_that_cannot_be_read_is_named_and_never_filled_in():
    value = table(rates("gold-api", "PALUMUSDM"))
    rows = rows_of(value)
    assert "metal:gold" not in rows and "goods:aluminium" not in rows and "oil:brent" in rows and "money:EUR" in rows
    assert value["missing"] == ["gold", "silver", "platinum", "palladium", "copper", "aluminium"]
    assert all(row["price"] for row in rows.values()) and [group["title"] for group in value["groups"]][0] == "Metals"
    with pytest.raises(ValueError, match="None of the price sources can be reached"):
        table(rates("http"))


@pytest.mark.parametrize(("key", "span", "over", "least"), [
    ("metal:gold", "year", "the last 12 months", 200), ("metal:gold", "10 years", "the last 10 years", 100), ("metal:copper", "year", "the last 12 months", 10), ("oil:brent", "3 months", "the last 3 months", 50),
    ("goods:wheat", "month", "the last 12 months", 10), ("goods:natural gas", "month", "the last 30 days", 15), ("money:INR", "5 years", "the last 5 years", 50), ("money:EUR", "month", "the last 30 days", 18),
    ("index:S&P 500", "year", "the last 12 months", 200),
])
def test_the_line_of_a_row(key, span, over, least):
    """A monthly figure over a month has nothing to draw: it shows its year, and says so."""
    value = history(rates(), key, span)
    days = [day for day, _price in value["points"]]
    assert value["key"] == key and value["span"] == span and value["over"] == over and len(days) >= least
    assert days == sorted(days) and value["low"][1] <= value["points"][-1][1] <= value["high"][1]
    first, last = value["points"][0][1], value["points"][-1][1]
    assert value["change_pct"] == pytest.approx((last - first) / first * 100)


@pytest.mark.parametrize("key", ["metal:gold", "metal:silver", "oil:brent", "goods:wheat", "goods:natural gas", "money:INR", "index:Dow Jones"])
def test_the_chart_and_the_table_tell_the_same_change(key):
    """Gold was down 19.3% in the table and 18.8% above its chart: one counted from the owner's day, one from the source's (2026-12-23)."""
    one = rates()
    assert history(one, key, "year")["change_pct"] == pytest.approx(rows_of(table(one))[key]["changes"]["year"], abs=.05)


def test_a_row_without_a_line():
    with pytest.raises(ValueError, match="no price called"):
        history(rates(), "index:FTSE", "year")
    with pytest.raises(OSError):
        history(rates("stlouisfed"), "goods:wheat", "year")


# ---------------------------------------------------------------------- how the page writes it
def test_a_change_is_told_by_shape_and_a_monthly_average_by_its_month():
    assert [change_text(value) for value in (None, 0.0, .04, 1.24, -12.3)] == ["—", "0.0%", "0.0%", "▲ 1.2%", "▼ 12.3%"]
    assert day_text("2026-12-22") == "22 Dec 2026" and day_text("2026-11-01", True) == "avg Nov 2026"
    assert writer("metal:gold")(3600) == "$3,600.00" and writer("money:JPY")(158) == "158.00 JPY" and writer("index:VIX")(17) == "17.00"


def test_an_alert_and_its_row_find_each_other():
    rows = rows_of(table(rates()))
    able = {key: alert_name(key) for key in rows if alert_name(key)}
    assert len(able) == 5 + 2 + len(MONEY)
    assert all(alert_key(name) == name and row_of(name) == key for key, name in able.items())
    assert row_of("gold@AED/gram") == "metal:gold" and row_of("EUR/INR") == "" and row_of("BTC") == ""


@pytest.mark.parametrize(("key", "name", "change", "asked"), [
    ("metal:gold", "Gold", 34.5, "Why has the price of gold risen over the last 12 months?"), ("oil:brent", "Brent oil", -8.0, "Why has the price of Brent oil fallen over the last 12 months?"),
    ("money:INR", "Indian rupees", 3.0, "Why has the US dollar risen against the Indian rupee over the last 12 months?"), ("money:EUR", "Euros", .2, "What moves the US dollar against the euro?"),
    ("index:S&P 500", "S&P 500", 12.0, "Why has the S&P 500 risen over the last 12 months?"), ("index:VIX", "VIX", -20.0, "Why has VIX fallen over the last 12 months?"),
    ("goods:european gas", "Natural gas, Europe", None, "What moves the price of natural gas, Europe?"),
])
def test_the_question_about_a_move(key, name, change, asked):
    assert question({"key": key, "name": name}, None if change is None else {"change_pct": change, "over": "the last 12 months"}) == asked


# ---------------------------------------------------------------------- the page in the Trade Center
def test_the_line_names_its_end_and_reads_any_day(shared_tk):
    from tests.conftest import close_window, open_window
    window = open_window(shared_tk, "700x240-4000-4000")
    chart = LineChart(window, Palette())
    chart.pack(fill="both", expand=True)
    try:
        value = history(rates(), "metal:gold", "year")
        chart.show(value["points"], writer("metal:gold"))
        window.update()
        texts = lambda tag="all": [chart.itemcget(item, "text") for item in chart.find_withtag(tag) if chart.type(item) == "text"]
        assert "$3,600.00" in texts() and any(text.endswith("2026") for text in texts()) and len(chart.placed) == len(value["points"])
        assert all(0 <= x <= chart.winfo_width() and 0 <= y <= chart.winfo_height() for x, y in chart.placed)
        x, _y = chart.placed[40]
        chart.hover(SimpleNamespace(x=x, y=30))
        day = date.fromisoformat(value["points"][40][0])
        assert texts("hover") == [f"{day.day} {day:%b %Y}  ${value['points'][40][1]:,.2f}"]
        chart.clear("No figures")
        assert texts() == ["No figures"] and chart.placed == []
        chart.hover(SimpleNamespace(x=x, y=30))                                 # nothing to read, and no error
    finally:
        close_window(window)


@pytest.fixture
def center(shared_tk, tmp_path):
    from app.gui_markets import TradeCenter
    from app.markets import MarketData
    from tests.test_markets import Fetcher

    class GUI(Palette):
        def use_example(self, text):
            self.asked.append(text)
    gui = GUI()
    gui.asked = []
    markets = MarketData(Fetcher(), tmp_path / "markets.db")
    markets.rates = rates()
    gui.root, gui.runtime = shared_tk, SimpleNamespace(markets=markets, intelligence=None)
    from tkinter import ttk

    style = ttk.Style(shared_tk)
    before = style.theme_use()
    style.theme_use("clam")                                 # the look HAYAT uses: its rows and buttons are higher than Windows' own
    window = TradeCenter(gui)
    window.geometry("1280x820-4000-4000")
    yield window
    window.close()
    style.theme_use(before)


def until(center, ready, seconds=15):
    end = time.time() + seconds
    while not ready():
        assert time.time() < end, "it never came"
        center.update()
        time.sleep(.02)


def test_the_page_opens_and_a_row_shows_its_chart(center):
    center.open_page("world")
    panel = center.world_panel
    until(center, lambda: panel.line is not None)
    assert panel.frame.winfo_ismapped() and not center.body.winfo_ismapped() and "St. Louis Fed" in center.footer.cget("text") and not center.layout_choice.winfo_manager()
    assert len(panel.rows) == 45 and panel.tree.selection() == (FIRST,) and panel.head.cget("text").startswith("45 prices.")
    assert panel.title.cget("text").startswith("Gold, the last 12 months: up") and "Highest $3,6" in panel.facts.cget("text") and center.status.get().startswith("World prices")
    center.update()
    assert all(label.winfo_reqwidth() <= label.winfo_width() + 2 for label in (panel.title, panel.facts))        # the period buttons covered both (2026-12-24)
    assert panel.tree.set("metal:gold", "price") == "$3,600.00" and panel.tree.set("metal:gold", "year").startswith("▲ 1") and panel.tree.set("goods:wheat", "day") == "—"
    # Another row and another span: the chart follows, and what was asked before is not drawn over it.
    panel.tree.selection_set("goods:wheat")
    until(center, lambda: panel.line and panel.line["key"] == "goods:wheat")
    assert str(panel.alert_button.cget("state")) == "disabled" and panel.title.cget("text").startswith("Wheat, the last 12 months")
    panel.select("money:INR")
    until(center, lambda: panel.line and panel.line["key"] == "money:INR")
    key = lambda char: center.shortcut(SimpleNamespace(char=char, widget=panel.tree, state=0))
    assert key("4") == "break" and panel.span.get() == "5 years" == SPANS[3][1]
    until(center, lambda: panel.line["span"] == "5 years")
    assert "the last 5 years" in panel.title.cget("text") and "INR" in panel.facts.cget("text")
    panel.ask()
    assert center.gui.asked == ["Why has the US dollar risen against the Indian rupee over the last 5 years?"]
    # W is a key of the other page. H and P lead back to it.
    assert key("w") is None and center.page.get() == "world"
    assert key("h") == "break" and center.page.get() == "markets" and center.heatmap.winfo_manager() and not panel.frame.winfo_manager()
    assert key("p") == "break" and center.page.get() == "world" and key("p") == "break" and center.page.get() == "markets"
    center.update()
    assert center.body.winfo_ismapped() and "Kraken" in center.footer.cget("text") and center.layout_choice.winfo_ismapped()


def test_the_other_page_is_not_read_while_nobody_sees_it(center):
    until(center, lambda: center.rows and not center._pending)
    center.open_page("world")
    until(center, lambda: center.world_panel.line is not None)
    seen = []
    submit, center._submit = center._submit, lambda kind, call: (seen.append(kind), submit(kind, call))
    center.refresh_all()
    until(center, lambda: "world" in seen and not center._pending)
    assert set(seen) == {"world"}


def test_what_could_not_be_read_is_said_in_plain_words_in_its_own_place(center):
    """"chain: ValueError: Neither blockchain source answered: Bitcoin (mempool.space): RobotsDisallowed ..." stood in red over the sources, on this page too (live, 2026-12-24)."""
    until(center, lambda: center.rows and not center._pending)

    def failed(kind, error):
        context = center._job_context(kind)
        center._pending_context[kind] = (0, context)
        center._arrived(kind, 0, context, None, error)
    sources = center.footer.cget("text")
    failed("chain", "ValueError: No blockchain figures now. Bitcoin: mempool.space does not allow automated reading. Ethereum: Blockscout refused the request.")
    assert center.chain.cget("text").startswith("No blockchain figures now. Bitcoin: mempool.space does not allow") and center.footer.cget("text") == sources
    failed("list", "ConnectError: [WinError 10061] No connection could be made because the target machine actively refused it")
    said = center.footer.cget("text")
    assert said.startswith("The market list could not be read now. The connection was refused") and "WinError" not in said and "ConnectError" not in said
    # The other page names its own sources, whatever fails behind it; the next reading that works takes the failure away.
    center.open_page("world")
    failed("list", "ReadTimeout: timed out")
    assert "St. Louis Fed" in center.footer.cget("text")
    center.open_page("markets")
    failed("list", "ReadTimeout: timed out")
    assert "The market list could not be read now. It took too long to answer." in center.footer.cget("text")
    center.refresh_all()
    until(center, lambda: center.footer.cget("text") == sources)


def test_an_alert_on_a_world_price(center):
    center.open_page("world", "money:INR")
    panel = center.world_panel
    until(center, lambda: panel.line is not None)
    assert panel.current == "money:INR" and panel.tree.selection() == ("money:INR",)
    panel.alert_button.invoke()
    dialog = next(child for child in center.winfo_children() if child.winfo_class() == "Toplevel")
    words = [child.cget("text") for child in dialog.winfo_children() if child.winfo_class() == "Label"]
    assert dialog.title() == "Price alert · USD/INR" and words[0] == "Tell me when USD/INR reaches" and "92.40 INR" in words[1]
    entry, button = (next(child for child in dialog.winfo_children() if child.winfo_class() == kind) for kind in ("TEntry", "TButton"))
    entry.delete(0, "end")
    entry.insert(0, "95")
    button.invoke()
    assert "USD/INR" in center.footer.cget("text") or "rupees" in center.footer.cget("text")
    kept = center.markets.alerts("list")["alerts"]
    assert [(row["symbol"], row["direction"], row["price"]) for row in kept] == [("USD/INR", "above", 95.0)]
    # From the list of alerts, a double click leads to the row; a wheat price can't have one, and that is said.
    center.open_page("markets")
    center.alerts_dialog()
    center.open_symbol("USD/INR")
    assert center.page.get() == "world" and panel.current == "money:INR"
    panel.select("goods:wheat")
    center.update()
    center.new_alert()
    assert "metals, oil and currencies" in center.alerts_message.cget("text")


def test_a_source_that_fails_is_said_where_the_figure_would_stand(center):
    center.markets.rates = rates("http")
    center.open_page("world")
    panel = center.world_panel
    until(center, lambda: "None of the price sources" in panel.head.cget("text"))
    assert panel.rows == {}
    center.markets.rates = rates("frankfurter")                                  # no currencies, and no past for gold
    center._request("world", force=True)
    until(center, lambda: bool(panel.rows) and "world_history" not in center._pending)
    assert "Not available right now: euro" in panel.head.cget("text") and "money:EUR" not in panel.rows and panel.tree.set("metal:gold", "year") == "—"
    assert panel.chart.placed == [] and panel.chart.message == panel.facts.cget("text") != ""


def test_the_day_of_a_live_price_is_the_owners_day():
    """At 17:07 in Los Angeles the table said that gold's price was of tomorrow (2026-12-23)."""
    from datetime import datetime

    from app.world_prices import _day_here
    late, early = "2026-12-24T00:30:00Z", "2026-12-23T23:30:00Z"
    assert {_day_here(late), _day_here(early)} == {str(datetime.fromisoformat(one).astimezone().date()) for one in (late, early)}
    assert _day_here("2026-11-01") == "2026-11-01" and _day_here("") == ""


def test_the_chart_stands_beside_the_table_where_there_is_room(center):
    center.open_page("world")
    panel = center.world_panel
    until(center, lambda: panel.line is not None and panel.wide)
    assert panel.chart.winfo_rootx() > panel.tree.winfo_rootx() + panel.tree.winfo_width() and panel.tree.winfo_height() > 400
    assert len(panel.tree.cget("displaycolumns")) == 7 and panel.chart.winfo_width() > 350
    panel.select("index:VIX")                                                    # the last row
    center.geometry("860x600-4000-4000")
    until(center, lambda: panel.wide is False and panel.chart.winfo_rooty() > panel.tree.winfo_rooty())
    until(center, lambda: panel.tree.bbox("index:VIX"))                          # still in sight in the smaller table
    until(center, lambda: panel.tree.winfo_height() >= 100)                      # the header of a low window folds a moment later
    assert panel.chart.winfo_height() >= 120 and panel.tree.winfo_height() >= 100


def test_a_narrow_page_leaves_out_the_unit_and_the_week(center):
    center.open_page("world")
    panel = center.world_panel
    panel.fit(500)
    assert panel.tree.cget("displaycolumns") == ("price", "day", "month", "year", "at")
    panel.fit(900)
    assert len(panel.tree.cget("displaycolumns")) == 7


def test_it_opens_by_its_name():
    from app.gui_places import named, target
    assert named("world prices") == ("_open_markets:World prices", "", "Studios → World prices") and named("commodity prices")[0] == "_open_markets:World prices"
    assert named("the world prices page of the trade center") == ("_open_markets", "World prices", "Studios → Trade Center")
    assert target("Studios → World prices") == ("_open_markets:World prices", "") and target("Trade Center → World prices") == ("_open_markets", "World prices")
