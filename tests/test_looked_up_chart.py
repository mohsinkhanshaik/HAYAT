"""A chart whose figures are looked up (app/looked_up_chart.py): read from a page's table by a program, never written by the brain.
No network and no brain: a small web and scripted answers stand in here."""
from __future__ import annotations

import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import charts
from app import looked_up_chart as module
from app.intent.router import IntentRouter
from app.looked_up_chart import LookedUpChart, NothingToDraw, _cleaned, _name, checked, figures_standing_in, period, register_looked_up_chart_tools, report_lines, said, wanted, when
from app.session import SessionState
from app.world_data import NoStatistic

TOWERS = [("Burj Khalifa", "Dubai", 828, 2010), ("Merdeka 118", "Kuala Lumpur", 679, 2023), ("Shanghai Tower", "Shanghai", 632, 2015), ("Abraj Al-Bait", "Mecca", 601, 2012), ("Ping An Finance Center", "Shenzhen", 599, 2017)]


@pytest.fixture(autouse=True)
def _own_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(charts, "ROOT", tmp_path / "charts")


def page(title: str, head: tuple[str, ...], rows, before: str = "", caption: str = "") -> str:
    line = lambda cells, tag: "<tr>" + "".join(f"<{tag}>{cell}</{tag}>" for cell in cells) + "</tr>"
    return (f"<html><head><title>{title}</title></head><body><main><h1>{title}</h1><p>{before}</p><table>{f'<caption>{caption}</caption>' if caption else ''}<thead>{line(head, 'th')}</thead>"
            f"<tbody>{''.join(line(row, 'td') for row in rows)}</tbody></table></main></body></html>")


def text_page(title: str, *paragraphs: str) -> str:
    return f"<html><head><title>{title}</title></head><body><main><h1>{title}</h1>{''.join(f'<p>{text}</p>' for text in paragraphs)}</main></body></html>"


class Web:
    """The search and the pages: {address: HTML, an error, or a number of seconds to wait and then the HTML}."""

    def __init__(self, pages: dict) -> None:
        self.pages, self.searched, self.fetched = pages, [], []

    def search(self, query, limit=8):
        self.searched.append(query)
        return [SimpleNamespace(url=address, title=address, rank=place) for place, address in enumerate(self.pages, 1)][:limit]

    def fetch(self, address, _most=0, accept=None, timeout=None):
        self.fetched.append(address)
        found = self.pages[address]
        if isinstance(found, tuple):
            time.sleep(found[0])
            found = found[1]
        if isinstance(found, Exception):
            raise found
        return SimpleNamespace(content=found.encode(), final_url=address, headers={"content-type": "text/html; charset=utf-8"}, status_code=200)


class Brain:
    """Words the search, chooses a table and takes figures out of a text, as told: ``table``, ``names`` and ``figures`` are the columns' headings."""

    def __init__(self, page: str = "", figures: str = "", names: str = "", unit: str = "", title: str = "", search: str = "", rows=None, words: tuple[str, str] = ("", "")) -> None:
        self.page, self.figures, self.names, self.unit, self.title, self.search, self.rows, self.words, self.asked = page, figures, names, unit, title, search, rows or [], words, []

    def generate(self, messages, **options):
        instruction, asked = messages[0].content, messages[1].content
        self.asked.append(asked)
        assert options["temperature"] == 0.0
        if instruction.startswith("You word"):
            return SimpleNamespace(content=json.dumps({"search": self.search, "measure": self.figures}))
        if instruction.startswith("You take"):
            return SimpleNamespace(content=json.dumps({"title": self.words[0], "unit": self.words[1], "rows": self.rows}))
        for table in re.split(r"\n\n(?=Table \d)", asked.split("\n\n", 1)[1]):
            if self.page and self.page in table.splitlines()[0]:
                columns = {name.strip(): int(number) for number, name in re.findall(r"(\d+) ([^;]*?)(?: \([^)]*\))? \[(?:names|figures)\]", table.splitlines()[1])}
                return SimpleNamespace(content=json.dumps({"table": int(re.match(r"Table (\d+)", table)[1]), "names": columns.get(self.names, 0), "figures": columns.get(self.figures, 0), "unit": self.unit, "title": self.title}))
        return SimpleNamespace(content=json.dumps({"table": 0, "names": 0, "figures": 0, "unit": "", "title": ""}))


def looked(pages: dict, brain: Brain | None = None, world=None) -> LookedUpChart:
    web, brain = Web(pages), brain or Brain()
    found = LookedUpChart(lambda: web, lambda: web, lambda: brain, lambda: datetime(2026, 12, 22, tzinfo=UTC), world=world)
    found.web, found.brain = web, brain                                  # type: ignore[attr-defined]
    return found


def drawn(value: dict) -> list[tuple[str, float]]:
    assert value["drawn_chart"] and Path(value["picture"]).is_file()
    return [(row["label"], row["value"]) for row in value["rows"]]


@pytest.mark.parametrize(("text", "found"), [
    ("draw a chart of global smartphone sales by brand", {"subject": "global smartphone sales by brand", "kind": ""}),
    ("create a pie chart of world religions", {"subject": "world religions", "kind": "pie"}),
    ("Can you make me a simple bar chart showing the tallest buildings in the world, please?", {"subject": "the tallest buildings in the world", "kind": "bar"}),
    ("I want a chart of house prices in London", {"subject": "house prices in London", "kind": ""}),
    ("chart of the most spoken languages", {"subject": "the most spoken languages", "kind": ""}),
    ("draw a column chart of olympic medals", {"subject": "olympic medals", "kind": "bar"}),
])
def test_what_is_looked_up(text, found):
    assert wanted(text) == found


@pytest.mark.parametrize(("text", "start"), [("draw a chart", "What shall I draw?"), ("make a pie chart", "What shall I draw?"), ("make a chart of my expenses", "I have no figures for that."), ("show me a graph of a quadratic function", "Which function?")])
def test_what_is_missing_is_said(text, start):
    assert wanted(text)["say"].startswith(start)
    assert IntentRouter(None).route(text, SessionState()).response.startswith(start)


@pytest.mark.parametrize("text", ["draw a diagram of the water cycle", "give me a flow chart of the login process", "draw an org chart of my company", "write a story about a chart", "chart that", "what is a pie chart?", "charts", "draw a cat", "how do I make a chart in Excel?"])
def test_other_requests_are_left_alone(text):
    assert wanted(text) is None


def test_the_router_looks_it_up_instead_of_painting_it():
    route = IntentRouter(None).route("draw a chart of the tallest buildings in the world", SessionState())
    assert route.entities["plain_steps"] == [("chart_from_web", {"subject": "the tallest buildings in the world", "kind": ""})]
    assert "chart_from_web" not in str(IntentRouter(None).route("draw a picture of a chart on a wall", SessionState()).entities)


def test_the_figures_of_a_table_and_a_second_page():
    tool = looked({
        "https://www.towers.example/list": page("The tallest buildings", ("Rank", "Building", "City", "Height (m)", "Completed"), [(place, name, city, f"{metres} m", year) for place, (name, city, metres, year) in enumerate(TOWERS, 1)]),
        "https://atlas.example/tall": page("Tallest buildings in the world", ("Name", "Height"), [(name, f"{metres} m") for name, _city, metres, _year in TOWERS[:4]]),
    }, Brain("The tallest buildings", "Height (m)", "Building", "m", "Tallest buildings in the world", search="tallest buildings list height"))
    value = tool.draw("the tallest buildings in the world")
    assert drawn(value) == [(name, float(metres)) for name, _city, metres, _year in TOWERS] and value["kind"] == "bar" and value["unit"] == "m"
    assert tool.web.searched == ["the tallest buildings in the world list", "tallest buildings list height"] or tool.web.searched == ["tallest buildings list height", "the tallest buildings in the world list"]
    lines = report_lines(value).splitlines()
    assert lines[0] == "**Tallest buildings in the world**: Burj Khalifa 828 m, Merdeka 118 679 m, Shanghai Tower 632 m, and 2 more." and lines[1] == value["picture"]
    assert lines[2] == "The figures are from [The tallest buildings](https://www.towers.example/list)." and lines[3] == "[atlas.example](https://atlas.example/tall) has the same figures for 4 of the 4 names that stand on both pages."


def test_another_page_with_other_figures_is_named():
    richest = [("Ada Stone", "$900 B"), ("Ben Hill", "$300 B"), ("Cara Wood", "$200 B"), ("Dan Lake", "$100 B")]
    value = looked({"https://one.example/": page("Richest people", ("Name", "Net worth"), richest), "https://two.example/": page("Rich list", ("Name", "Net worth"), [(name, worth.replace("900", "700").replace("300", "360").replace("200", "240")) for name, worth in richest])},
                   Brain("Richest people", "Net worth", "Name", "$")).draw("the richest people")
    assert drawn(value)[0] == ("Ada Stone", 900e9)
    assert report_lines(value).splitlines()[-1] == "[two.example](https://two.example/) gives other figures, for example Ada Stone $700 billion instead of $900 billion."


def test_a_long_table_is_cut_and_says_so():
    rows = [(f"Tower {letter}{number}", f"{900 - 10 * number} m") for letter in "A" for number in range(1, 41)]
    tool = looked({"https://towers.example/": page("Towers", ("Building", "Height"), rows)}, Brain("Towers", "Height", "Building", "m"))
    value = tool.draw("the tallest buildings")
    assert len(value["rows"]) == 40 and "the 16 largest of 40 rows" in report_lines(value)
    assert [name for name, _value in drawn(tool.draw("the five tallest buildings"))] == [f"Tower A{number}" for number in range(1, 6)]
    smallest = tool.draw("the 3 shortest buildings")
    assert drawn(smallest)[0] == ("Tower A40", 500.0) and "the smallest first: Tower A40 500 m" in report_lines(smallest) and "the 3 smallest of 40 rows" in report_lines(smallest)


def test_shares_become_a_pie_only_when_they_are_one_whole():
    shares = {"https://shares.example/": page("Browser market share", ("Browser", "Share"), [("Chrome", "65%"), ("Safari", "18%"), ("Edge", "5%"), ("Firefox", "3%")]), }
    value = looked(shares, Brain("Browser market share", "Share", "Browser", "%")).draw("browser market share", "pie")
    assert value["kind"] == "pie" and drawn(value)[-1] == ("All others", 9.0)
    many = {"https://use.example/": page("Apps people use", ("App", "Use"), [("Mail", "80%"), ("Maps", "70%"), ("Music", "60%")])}
    value = looked(many, Brain("Apps people use", "Use", "App", "%")).draw("apps people use", "pie")
    assert value["kind"] == "bar" and "These shares add up to 210%, so they are not parts of one whole. I drew bars instead of a pie." in report_lines(value)
    assert looked(shares, Brain("Browser market share", "Share", "Browser", "%")).draw("browser market share", "line")["kind"] == "bar"


def test_what_is_left_over_is_no_bar_of_its_own():
    value = looked({"https://phones.example/": page("Phone sales", ("Brand", "Units (million)"), [("Samsung", "61.8"), ("Apple", "57.8"), ("Xiaomi", "42.1"), ("Others", "98.3"), ("Total", "260")])}, Brain("Phone sales", "Units (million)", "Brand", "million units")).draw("phone sales by brand")
    assert drawn(value) == [("Samsung", 61.8e6), ("Apple", 57.8e6), ("Xiaomi", 42.1e6)] and "All others together: 98.3 million units." in report_lines(value)


def test_years_become_a_line():
    rows = [(str(year), f"{(year - 1900) * .01:.2f}") for year in range(1900, 2026)] + [("2026 so far", "1.31")]
    tool = looked({"https://climate.example/": page("Global temperature anomaly", ("Year", "Anomaly (°C)"), rows)}, Brain("Global temperature anomaly", "Anomaly (°C)", "Year", "°C"))
    value = tool.draw("global temperature since 1950")
    assert value["kind"] == "line" and drawn(value)[0] == ("1950", .5) and drawn(value)[-1] == ("2025", 1.25)
    assert "from 0.5 °C (1950) to 1.25 °C (2025)" in report_lines(value)
    assert drawn(tool.draw("global temperature from 1990 to 2000"))[-1][0] == "2000"


@pytest.mark.parametrize(("label", "moment"), [("2024", (2024, 0)), ("2024*", (2024, 0)), ("FY2024", (2024, 0)), ("Q3 2025", (2025, 3)), ("2025 Q3", (2025, 3)), ("Mar 2025", (2025, 3)), ("2025-03", (2025, 300)), ("1990s", (1990, 0)), ("2024 (est.)", (2024, 0)), ("Merdeka 118", None), ("Tower 2020", None), ("828", None)])
def test_moments(label, moment):
    assert when(label) == moment


@pytest.mark.parametrize(("subject", "years"), [("sales since 1990", (1990, 9999)), ("sales from 1990 to 2020", (1990, 2020)), ("sales over the last ten years", (2016, 9999)), ("sales 2010-2020", (2010, 2020)), ("sales", (0, 9999))])
def test_the_years_of_a_wish(subject, years):
    assert period(subject, 2026) == years


@pytest.mark.parametrize(("names", "clean"), [
    (["US United States", "CN China", "GB Great Britain"], ["United States", "China", "Great Britain"]),
    (["A Apple Inc. AAPL", "N NVIDIA NVDA", "M Microsoft MSFT"], ["Apple Inc.", "NVIDIA", "Microsoft"]),
    (["Saudi Aramco (TADAWUL:2222)", "Apple (NASDAQ:AAPL)", "TSMC (NYSE:TSM)"], ["Saudi Aramco", "Apple", "TSMC"]),
    (["2021 4", "2022 4", "2023 5"], ["2021", "2022", "2023"]),
    (["Burj Khalifa", "Merdeka 118", "Shanghai Tower"], ["Burj Khalifa", "Merdeka 118", "Shanghai Tower"]),
    (["Airbus A320", "Boeing 737", "Embraer E190"], ["Airbus A320", "Boeing 737", "Embraer E190"]),
    (["Tesla Model S", "Tesla Model X", "Tesla Model Y"], ["Tesla Model S", "Tesla Model X", "Tesla Model Y"]),
])
def test_names_without_what_stands_beside_them(names, clean):
    assert _cleaned(names) == clean


def test_one_name():
    assert [_name(cell) for cell in ("1. Nile", "ITA Italy", "Amazon[4]", "<b>Yangtze</b>", "Mississippi*")] == ["Nile", "Italy", "Amazon", "Yangtze", "Mississippi"]


def test_millions_above_the_table_and_a_unit_that_stands_nowhere():
    value = looked({"https://cars.example/": page("Car sales in millions", ("Brand", "Cars"), [("Toyota", "10.8"), ("Volkswagen", "9.0"), ("Hyundai", "7.2")], before="All figures in millions.")}, Brain("Car sales", "Cars", "Brand", "million cars", "Car sales by brand in 2031")).draw("car sales by brand")
    assert drawn(value)[0] == ("Toyota", 10.8e6) and value["unit"] == "cars" and value["title"] == "Car sales by brand"             # 2031 stands on no page
    value = looked({"https://x.example/": page("Points", ("Team", "Points"), [("Reds", "91"), ("Blues", "85"), ("Greens", "77")])}, Brain("Points", "Points", "Team", "euro")).draw("points by team")
    assert value["unit"] == ""


def test_figures_out_of_a_text_when_no_page_has_a_table():
    text = "The Burj Khalifa in Dubai is 828 m high. Merdeka 118 in Kuala Lumpur reaches 679 m. The Shanghai Tower follows with 632 m."
    brain = Brain(rows=[{"label": "Burj Khalifa", "value": 828}, {"label": "Merdeka 118", "value": 679}, {"label": "Shanghai Tower", "value": 632}, {"label": "Eiffel Tower", "value": 330}, {"label": "Burj Khalifa", "value": 900}], words=("Tallest buildings", "m"))
    value = looked({"https://news.example/": text_page("The tallest buildings", text)}, brain).draw("the tallest buildings")
    assert drawn(value) == [("Burj Khalifa", 828.0), ("Merdeka 118", 679.0), ("Shanghai Tower", 632.0)]                   # the Eiffel Tower and 900 don't stand there
    assert "taken out of its text because it has no table." in report_lines(value)


def test_only_figures_beside_their_names_are_kept():
    text = "Apple sold 230 million phones in 2025 and Samsung 225 million. Xiaomi followed with 168.5 million, Transsion with 1,060,000."
    assert {230.0, 230e6, 168.5, 1_060_000.0, 2025.0} <= figures_standing_in(text)
    rows = [{"label": "Apple", "value": 230}, {"label": "Samsung", "value": 225e6}, {"label": "Huawei", "value": 225}, {"label": "Xiaomi", "value": 170}, {"label": "Apple", "value": 225}, {"label": "Transsion", "value": True}, {"label": "", "value": 1}]
    assert checked(rows, text) == [("Apple", 230.0), ("Samsung", 225e6)]
    assert checked([{"label": "Nile", "value": 1}, {"label": "Amazon", "value": 2}, {"label": "Yangtze", "value": 3}], "1 Nile 2 Amazon 3 Yangtze") == []                 # they only count the rivers


def test_nothing_is_drawn_without_figures():
    tool = looked({"https://a.example/": text_page("Nothing here", "Nobody publishes these figures."), "https://b.example/": PermissionError("403")})
    with pytest.raises(NothingToDraw, match="I found no figures for “phone sales on Mars” that belong together. I read a.example."):
        tool.draw("phone sales on Mars")
    with pytest.raises(NothingToDraw, match="The search found no page about"):
        looked({}).draw("phone sales on Mars")
    assert not list(charts.ROOT.glob("*.png")) and NothingToDraw.for_owner


def test_a_named_page_is_the_only_one_read():
    pages = {"https://one.example/list": page("Rivers", ("River", "Length"), [("Nile", "6,650 km"), ("Amazon", "6,400 km"), ("Yangtze", "6,300 km")]), "https://two.example/": page("Rivers", ("River", "Length"), [("Nile", "1 km"), ("Amazon", "2 km"), ("Yangtze", "3 km")])}
    tool = looked(pages, Brain("Rivers", "Length", "River", "km"))
    assert drawn(tool.draw("the table on https://one.example/list"))[0] == ("Nile", 6650.0) and tool.web.fetched == ["https://one.example/list"] and not tool.web.searched
    with pytest.raises(NothingToDraw, match="I could not read https://no.example/: its robots.txt says no"):
        looked({"https://no.example/": ValueError("its robots.txt says no")}).draw("the figures on https://no.example/")


def test_a_slow_page_holds_nothing_up(monkeypatch):
    monkeypatch.setattr(module, "ALL_PATIENCE", .3)
    table = page("Rivers", ("River", "Length"), [("Nile", "6,650 km"), ("Amazon", "6,400 km"), ("Yangtze", "6,300 km")])
    started = time.monotonic()
    value = looked({"https://slow.example/": (2.0, table), "https://fast.example/": table}, Brain("Rivers", "Length", "River", "km")).draw("the longest rivers")
    assert value["site"] == "fast.example" and value["pages_read"] == 1 and time.monotonic() - started < 1.8


def test_a_table_that_repeats_its_names_leads_to_the_next():
    pages = {"https://a.example/": page("Rivers by year", ("River", "Flow"), [(name, f"{number} km") for number, name in enumerate(("Nile", "Nile", "Nile", "Amazon", "Amazon", "Amazon"), 5)]),
             "https://b.example/": page("Rivers of the world", ("River", "Length"), [("Nile", "6,650 km"), ("Amazon", "6,400 km"), ("Yangtze", "6,300 km")])}

    class Second(Brain):
        def generate(self, messages, **options):
            self.page = "Rivers by year" if "Rivers by year" in messages[1].content else "Rivers of the world"
            self.figures, self.names = ("Flow", "River") if self.page == "Rivers by year" else ("Length", "River")
            return super().generate(messages, **options)

    assert drawn(looked(pages, Second()).draw("rivers"))[0] == ("Nile", 6650.0)


class World:
    """Stands in for app/world_data.WorldData."""

    def __init__(self, statistic=None, tables=()) -> None:
        self.statistic, self.found, self.asked = statistic, list(tables), []

    def look_up(self, **asked):
        self.asked.append(asked)
        if self.statistic is None:
            raise NoStatistic("none")
        return self.statistic

    def tables(self, _subject):
        return self.found


def test_a_statistic_comes_from_its_own_chart():
    world = World({"world_data": True, "drawn_chart": True, "kind": "line"})
    tool = looked({}, world=world)
    assert tool.draw("suicide rate in Japan since 1980")["world_data"] and not tool.web.searched
    assert world.asked == [{"question": "suicide rate in Japan since 1980", "places": ["JPN"], "since": 1980, "chart": "auto"}]
    tool.draw("suicide rate in Japan since 1980", "bar")
    assert world.asked[-1]["chart"] == "bar"
    with pytest.raises(NothingToDraw):
        looked({}, world=World()).draw("suicide rate in Japan since 1980")                       # no chart of it, and no page either


def test_the_tables_of_our_world_in_data_are_offered_too():
    table = {"title": "Global warming", "address": "https://ourworldindata.org/grapher/warming", "source": "Met Office (2026)", "head": "Year", "column": "Anomaly", "unit": "°C", "rows": [(str(year), (year - 1900) * .01) for year in range(1900, 2026)]}
    tool = looked({"https://blog.example/": text_page("A blog", "It gets warmer.")}, Brain("Global warming", "Anomaly", "Year", "°C"), world=World(tables=[table]))
    value = tool.draw("the warming of the oceans in my lifetime since 1950")
    assert drawn(value)[0] == ("1950", .5) and "(https://ourworldindata.org/grapher/warming) (Met Office (2026); CC BY 4.0)." in report_lines(value)


def test_how_a_figure_reads():
    assert [said(*row) for row in ((4.53e12, "$"), (1.49e9, ""), (57.8e6, ""), (828, "m"), (33.4, "%"))] == ["$4.53 trillion", "1.49 billion", "57.8 million", "828 m", "33.4%"]


def test_in_the_chat():
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        runtime.registry._tools.pop("chart_from_web")
        tool = looked({"https://www.towers.example/list": page("The tallest buildings", ("Building", "Height"), [(name, f"{metres} m") for name, _city, metres, _year in TOWERS])}, Brain("The tallest buildings", "Height", "Building", "m", "Tallest buildings"))
        register_looked_up_chart_tools(runtime.registry, tool)
        say = lambda text: runtime.assistant.handle(text).response.display_text
        first = say("draw a chart of the tallest buildings in the world")
        assert first.startswith("**Tallest buildings**: Burj Khalifa 828 m") and re.search(r"(?m)^\S.*\.png$", first) and "Not done" not in first
        fewer = say("only the top 3")
        assert "The highest is 828 m (Burj Khalifa), the lowest 632 m (Shanghai Tower)" in fewer and "The figures are from [The tallest buildings](https://www.towers.example/list)." in fewer
        assert "Burj Khalifa is the largest part" in say("make it a pie chart")
        tool.web.pages = {}
        assert say("draw a chart of phone sales on Mars").startswith("The search found no page about “phone sales on Mars” just now.")
        assert [event["tool"] for event in runtime.session.last_task.history] == ["chart_from_web"]                 # nothing else was planned after it
    finally:
        runtime.close()
