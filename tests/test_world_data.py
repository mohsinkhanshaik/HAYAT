"""World statistics from Our World in Data (app/world_data.py). No network and no brain: a small service and a scripted choice stand in here."""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from app import charts
from app.intent.router import IntentRouter
from app.session import SessionState
from app.world_data import NoStatistic, WorldData, _search_words, as_question, places_in, register_world_data_tools, report_lines, said_figure, statistics_request

TODAY = date(2026, 12, 22)
WHO = "World Health Organization (2026)"
NAMES = {"OWID_WRL": "World", "IND": "India", "NGA": "Nigeria", "DEU": "Germany", "JPN": "Japan", "FRA": "France", "CAF": "Central African Republic", "USA": "United States", "FIN": "Finland", "TWN": "Taiwan", "OWID_AFR": "Africa"}


def _yearly(first: float, step: float, years: range = range(2000, 2025)) -> dict[str, float]:
    return {str(year): first + step * number for number, year in enumerate(years)}


def _one(unit: str, short: str = "", **places: dict[str, float]) -> dict:
    """A chart with one column."""
    return {"columns": {"Figure": (unit, short)}, "rows": {code: {moment: {"Figure": value} for moment, value in moments.items()} for code, moments in places.items()}}


CHARTS = {
    "malaria-deaths": {"title": "Number of deaths from malaria", "source": WHO, **_one("deaths", OWID_WRL=_yearly(900_000, -10_000), IND=_yearly(32_000, -1_200), NGA=_yearly(226_000, -2_000), CAF=_yearly(8_000, -100), OWID_AFR=_yearly(800_000, -9_000))},
    "malaria-old": {"title": "Number of deaths from malaria", "source": "World Health Organization (2015)", **_one("deaths", OWID_WRL=_yearly(1, 0), IND=_yearly(1, 0))},
    "suicide-rate": {"title": "Suicide rate", "subtitle": "Reported annual death rate from suicide per 100,000 people.", "source": WHO, **_one("deaths per 100,000 people", OWID_WRL=_yearly(12, -.1), JPN=_yearly(25, -.4), IND=_yearly(14, -.05), DEU=_yearly(13, -.1), FRA={"2012": 40.0})},
    "electricity-mix": {"title": "Share of electricity production by source", "source": "Ember (2026); Energy Institute (2026)", "columns": {name: ("%", "%") for name in ("Coal", "Gas", "Hydropower", "Nuclear", "Solar", "Wind", "Oil", "Bioenergy", "Other renewables")},
                        "rows": {code: {year: dict(zip(("Coal", "Gas", "Hydropower", "Nuclear", "Solar", "Wind", "Oil", "Bioenergy", "Other renewables"), shares, strict=True)) for year in ("2024", "2025")}
                                 for code, shares in (("OWID_WRL", (33.0, 21.8, 14.0, 8.9, 8.7, 8.5, 2.7, 2.1, .3)), ("FRA", (.3, 3.1, 11.0, 67.2, 5.3, 8.7, 1.9, 2.2, .3)))}},
    "warming": {"title": "Global warming: annual temperature anomaly", "source": "Met Office (2026)", **_one("degrees Celsius", "°C", OWID_WRL={**{str(year): -.2 + .01 * number for number, year in enumerate(range(1850, 2026))}, "2030": 9.0})},
    "happiness": {"title": "Self-reported life satisfaction", "source": "Wellbeing Research Centre (2026)", **_one("", OWID_WRL=_yearly(5.4, .01), FIN=_yearly(7.4, .02), DEU=_yearly(7.0, 0), IND=_yearly(4.0, .01), JPN=_yearly(6.0, .01), FRA=_yearly(6.6, 0), CAF={"2012": 9.9})},
    "covid": {"title": "Cumulative confirmed COVID-19 deaths", "source": WHO, "day": True, **_one("deaths", OWID_WRL={"2020-01-04": 3.0, "2025-12-07": 7_100_000.0, "2026-12-06": 7_117_000.0}, IND={"2026-12-06": 533_900.0}, DEU={"2026-12-06": 174_900.0}, FRA={"2026-12-06": 168_000.0}, JPN={"2026-12-06": 74_700.0})},
    "births": {"title": "Average age of mothers at childbirth by birth order", "source": "Human Fertility Database (2026)", "columns": {name: ("years", "years") for name in ("1st birth", "2nd birth", "All")},
               "rows": {"DEU": {year: {"1st birth": 30.2, "2nd birth": 32.4, "All": 31.6} for year in ("2012", "2022")}}},
    "democracy": {"title": "People living in democracies and autocracies", "source": "V-Dem (2026)", "columns": {name: ("people", "") for name in ("in electoral autocracies", "People living in closed autocracies", "in electoral democracies", "in liberal democracies", "No regime data")},
                  "rows": {"OWID_WRL": {"2025": {"in electoral autocracies": 3.76e9, "People living in closed autocracies": 2.28e9, "in electoral democracies": 1.56e9, "in liberal democracies": 6.2e8, "No regime data": 6e6}}}},
    "poverty": {"title": "Number of people living in extreme poverty", "source": "World Bank (2026)", "columns": {"Not in extreme poverty": ("people", ""), "Living in extreme poverty": ("people", "")},
                "rows": {"OWID_WRL": {"1990": {"Not in extreme poverty": 3e9, "Living in extreme poverty": 2.3e9}, "2026": {"Not in extreme poverty": 7.4e9, "Living in extreme poverty": 8.1e8}}}},
    "electricity-access": {"title": "Number of people with and without electricity access", "source": "World Bank (2026)", "columns": {"With electricity access": ("people", ""), "Without electricity access": ("people", "")},
                           "rows": {"OWID_WRL": {"2014": {"With electricity access": 6.3e9, "Without electricity access": 1.01e9}, "2024": {"With electricity access": 7.4e9, "Without electricity access": 6.57e8}}}},
    "depression": {"title": "Number of people with depression", "source": "IHME, Global Burden of Disease (2024)", **_one("people", OWID_WRL=_yearly(3e8, 1e6))},
    "population": {"title": "Population", "source": "UN, World Population Prospects (2024)", **_one("people", OWID_WRL={"2013": 7.2e9, "2023": 8.1e9}, TWN={"2013": 23.2e6, "2023": 23.3e6}, JPN={"2013": 127e6, "2023": 124e6})},
    "displaced": {"title": "People displaced by disasters", "source": "IDMC (2026)", **_one("number of cases", OWID_WRL={"2013": 22.1e6, "2023": 26.4e6})},
}


class Service:
    """Our World in Data: its search, the description of a chart and the table behind it."""

    def __init__(self, *, refused: tuple[str, ...] = (), down: bool = False) -> None:
        self.refused, self.down, self.asked = refused, down, []

    def fetch(self, url, max_bytes=0, accept=None, timeout=None):
        self.asked.append(url)
        if self.down:
            raise OSError("no answer")
        parts, query = urlsplit(url), {key: found[0] for key, found in parse_qs(urlsplit(url).query).items()}
        if parts.path == "/api/search":
            words = {word[:5] for word in re.findall(r"\w{4,}", query["q"].casefold())}
            wanted = [name for name in query.get("countries", "").split("~") if name]
            rows = [{"title": chart["title"], "subtitle": chart.get("subtitle", ""), "source": chart["source"], "slug": slug, "availableEntities": [NAMES[code] for code in chart["rows"]], "url": f"https://ourworldindata.org/grapher/{slug}"}
                    for slug, chart in CHARTS.items() if words & {word[:5] for word in re.findall(r"\w{4,}", chart["title"].casefold())} and all(name in [NAMES[code] for code in chart["rows"]] for name in wanted)]
            return SimpleNamespace(content=json.dumps({"results": rows}).encode())
        slug, form = re.fullmatch(r"/grapher/([\w-]+)\.(csv|metadata\.json)", parts.path).groups()
        chart = CHARTS[slug]
        if slug in self.refused and form == "csv":
            raise PermissionError("403")
        if form != "csv":
            return SimpleNamespace(content=json.dumps({"chart": {"title": chart["title"], "subtitle": chart.get("subtitle", ""), "citation": chart["source"]}, "columns": {name: {"unit": unit, "shortUnit": short} for name, (unit, short) in chart["columns"].items()}}).encode())
        names = list(chart["columns"])
        lines = [["Entity", "Code", "Day" if chart.get("day") else "Year", *names, *([f"{names[0]} (Original Year)"] if "tab=map" in url else [])]]
        codes = query["country"].split("~") if "country" in query else list(chart["rows"])
        for code in (code for code in codes if code in chart["rows"]):
            moments = chart["rows"][code]
            if query["tab"] == "map":                                    # every country at its newest moment up to the asked one, under the asked year
                last = max(moment for moment in moments if chart.get("day") or int(moment[:4]) <= int(query["time"]))
                lines.append([NAMES[code], "" if code == "OWID_AFR" else code, last if chart.get("day") else query["time"], *(moments[last].get(name, "") for name in names), "" if chart.get("day") else last])
            else:
                lines += [[NAMES[code], code, moment, *(values.get(name, "") for name in names)] for moment, values in moments.items()]
        if query["stackMode"] == "relative" and slug == "democracy":
            whole = sum(value for value in lines[1][3:])
            lines[1][3:] = [value / whole * 100 for value in lines[1][3:]]
        return SimpleNamespace(content="\n".join(",".join(str(cell) for cell in line) for line in lines).encode())


class Brain:
    """Names the charts it is told to name: titles, or {"search": other words}."""

    def __init__(self, *picks) -> None:
        self.picks, self.asked = list(picks), []

    def generate(self, messages, **options):
        self.asked.append(messages[-1].content)
        pick = self.picks.pop(0) if len(self.picks) > 1 else self.picks[0]
        if isinstance(pick, dict):
            return SimpleNamespace(content=json.dumps({"charts": [], **pick}))
        numbers = [int(match[1]) for title in ([pick] if isinstance(pick, str) else pick) for match in re.finditer(rf"(?m)^(\d+)\. {re.escape(title)}", self.asked[-1])]
        return SimpleNamespace(content=json.dumps({"charts": numbers[:3], "search": ""}))


@pytest.fixture(autouse=True)
def _own_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(charts, "ROOT", tmp_path / "charts")


def _data(*picks, service: Service | None = None) -> WorldData:
    service = service or Service()
    brain = Brain(*picks)
    data = WorldData(lambda: service, lambda: brain, lambda: TODAY)
    data.brain, data.service = brain, service                            # type: ignore[attr-defined]
    return data


def _said(text: str, *picks, data: WorldData | None = None, session=None) -> str:
    found = statistics_request(text, session, today=TODAY)
    assert found, text
    return report_lines((data or _data(*picks)).look_up(**found))


@pytest.mark.parametrize(("text", "arguments"), [
    ("How many people die of malaria each year?", {}),
    ("How Many People Die Of Alzheimer's In The US?", {"places": ["USA"]}),
    ("how many people are killed by terrorism worldwide?", {"places": ["group:world"]}),
    ("how many people live without electricity?", {}),
    ("how many children are out of school?", {}),
    ("what do people die of in Japan?", {"places": ["JPN"]}),
    ("what are the leading causes of death?", {}),
    ("where does the world's electricity come from?", {"places": ["group:world"]}),
    ("what is the suicide rate in Japan?", {"places": ["JPN"]}),
    ("suicide rate in the UK since 1980", {"places": ["GBR"], "since": 1980}),
    ("how has the share of renewable electricity in Germany changed since 2000?", {"places": ["DEU"], "since": 2000}),
    ("how many people were killed in wars in 2024?", {"year": 2024}),
    ("what percentage of deaths in Germany are from cancer?", {"places": ["DEU"]}),
    ("how much meat do people eat in Spain?", {"places": ["ESP"]}),
    ("how much plastic ends up in the ocean every year?", {}),
    ("how happy are people in Finland?", {"places": ["FIN"]}),
    ("how many countries have the death penalty?", {}),
    ("which countries have the happiest people?", {"order": "highest", "count": 10}),
    ("which African countries have the lowest literacy rate?", {"order": "lowest", "count": 10, "among": "africa"}),
    ("top 5 countries by meat consumption", {"order": "highest", "count": 5}),
    ("suicide rate by country as a chart", {"order": "highest", "count": 10, "chart": "auto"}),
    ("how many people die of malaria each year as a line chart", {"chart": "line"}),
])
def test_what_is_asked(text, arguments):
    found = statistics_request(text, today=TODAY)
    assert found and {key: value for key, value in found.items() if key != "question"} == arguments


@pytest.fixture
def towns(tmp_path, monkeypatch):
    """The list of towns HAYAT's setup can bring, in small: real towns that are named like everyday words, and two that are not."""
    from app.jobs.places import country_for

    rows = [("Are", "Jaemtland", "SE"), ("Is", "Chuvashia", "RU"), ("Were", "East Nusa Tenggara", "ID"), ("Die", "Auvergne-Rhone-Alpes", "FR"), ("Per", "Pest", "HU"),
            ("Berlin", "Land Berlin", "DE"), ("Chemnitz", "Saxony", "DE")]
    listed = tmp_path / "places.csv"
    listed.write_text("lat,lon,name,admin1,admin2,cc\n" + "".join(f"1.0,1.0,{name},{region},,{code}\n" for name, region, code in rows), encoding="utf-8")
    monkeypatch.setattr("app.location_privacy.PLACES_FILE", listed)
    country_for.cache_clear()
    assert country_for("are") == "Sweden" and country_for("die") == "France", "the stand-in list is read"
    yield
    country_for.cache_clear()


@pytest.mark.parametrize(("text", "arguments"), [
    ("what percentage of deaths in Germany are from cancer?", {"places": ["DEU"]}),
    ("what percentage of deaths in sweden are from cancer?", {"places": ["SWE"]}),
    ("what percentage of deaths in Japan were from cancer in 1990?", {"places": ["JPN"], "year": 1990}),
    ("what percentage of electricity in France is from nuclear?", {"places": ["FRA"]}),
    ("how many people in India die each year?", {"places": ["IND"]}),
    ("how many people in France die?", {"places": ["FRA"]}),
    ("how many people in the world die every year?", {"places": ["group:world"]}),
    ("life expectancy in usa", {"places": ["USA"]}),
    ("suicide rate in uk since 1980", {"places": ["GBR"], "since": 1980}),
])
def test_a_country_is_not_the_town_the_next_word_names(towns, text, arguments):
    """Are is a town in Sweden, and "in Germany are from cancer" was read as "in Are": 144 of 527 such questions were not answered from the charts (2026-12-25)."""
    test_what_is_asked(text, arguments)


@pytest.mark.parametrize("text", [
    "what percentage of deaths in chemnitz are from cancer?", "cancer deaths in chemnitz germany", "cancer deaths in germany chemnitz", "cancer deaths in berlin germany since 1990",
    "how many people die of cancer in Chemnitz, Germany?", "cancer deaths in chemnitz",
])
def test_a_town_stays_a_town(towns, text):
    assert statistics_request(text, today=TODAY) is None


@pytest.mark.parametrize("text", [
    "how many people died in World War 2?", "how many people died on the Titanic?", "how many people died in the battle of Stalingrad?", "what is the crime rate in Chicago?", "how many people live in poverty in London?", "suicide rate in Texas",
    "what is the exchange rate of the dollar?", "how many people are coming to my party?", "how much water should I drink a day?", "how much of this file is empty?", "what is the current unemployment rate in Spain?", "what is the latest inflation rate in the UK?",
    "how many people did Stalin kill?", "which countries does Germany import the most from?", "what is the best football team in the world?", "draw a chart of suicide rates by country", "why do people die of malaria?", "how can I reduce my electricity use?",
    "what share of the project is done?", "hello", "how many hours are in a year?", "what is the smoking age in Germany?",
])
def test_other_questions_are_left_alone(text):
    assert statistics_request(text, today=TODAY) is None


def test_the_search_gets_the_subject():
    words = lambda text: _search_words(text, places_in(text))
    assert words("How many people die of malaria in India each year?") == "deaths of malaria"
    assert words("how much sugar do people eat in Brazil?") == "sugar consumption per person"
    assert words("where does the world's electricity come from?") == "electricity mix by source"
    assert words("what do people die of in Japan?") == "causes of death"
    assert words("what percentage of energy in Africa is renewable?") == "share of energy renewable"


def test_one_figure_with_its_year_its_change_and_its_source():
    assert _said("how many people die of malaria each year?", "Number of deaths from malaria").splitlines() == [
        "Number of deaths from malaria in the world: **660,000 deaths** (2024), down 13% from 760,000 in 2014.",
        "Source: World Health Organization (2026), through [Our World in Data](https://ourworldindata.org/grapher/malaria-deaths) (CC BY 4.0).",
    ]
    assert _said("how many people die of malaria in India?", "Number of deaths from malaria").startswith("Number of deaths from malaria in India: **3,200 deaths** (2024), down 79% from 15,200 in 2014.")


def test_a_rate_stands_beside_the_world_s():
    lines = _said("what is the suicide rate in Japan?", "Suicide rate").splitlines()
    assert lines[0] == "Suicide rate in Japan: **15.4 deaths per 100,000 people** (2024), down 21% from 19.4 in 2014." and lines[1] == "In the whole world it is 9.6 deaths per 100,000 people (2024)."


def test_a_year_and_a_stretch_of_years():
    assert _said("how many people died of malaria in 2010?", "Number of deaths from malaria").startswith("Number of deaths from malaria in the world: **800,000 deaths** (2010).")
    said = _said("suicide rate in Japan since 2005", "Suicide rate").splitlines()
    assert said[0] == "Suicide rate in Japan: from 23 deaths per 100,000 people (2005) to **15.4 deaths per 100,000 people** (2024), down 33%."
    before = _said("how many people died of malaria in 1950?", "Number of deaths from malaria").splitlines()
    assert before[0].endswith("(2000).") and before[1] == "There is no figure for 1950; this is the nearest one."


def test_figures_to_come_are_left_out_and_degrees_are_not_a_per_cent():
    said = _said("how has the global temperature changed since 1850?", "Global warming: annual temperature anomaly")
    assert "2030" not in said and "from -0.2 °C (1850) to **1.55 °C** (2025), up 1.75 °C." in said


def test_a_ranking_leaves_old_figures_and_regions_out():
    lines = _said("which countries have the happiest people?", "Self-reported life satisfaction").splitlines()
    assert lines[:3] == ["**Self-reported life satisfaction**, highest first, 2024.", "1. Finland: 7.88", "2. Germany: 7"]
    assert not any("Central African" in line or "World" in line for line in lines[1:6])                  # 9.9 in 2012 says nothing about today
    lowest = _said("which countries have the lowest suicide rate?", "Suicide rate").splitlines()
    assert lowest[0] == "**Suicide rate**, lowest first, 2024." and lowest[1].startswith("1. Germany: 10.6 deaths per 100,000 people")


def test_the_parts_of_a_whole():
    lines = _said("where does the world's electricity come from?", "Share of electricity production by source").splitlines()
    assert lines[:3] == ["**Share of electricity production by source**, the world, 2025:", "- Coal: 33%", "- Gas: 21.8%"] and "- Nuclear: 8.9%" in lines
    assert "Nuclear: 67.2%" in _said("where does France's electricity come from?", "Share of electricity production by source")


def test_the_one_part_that_is_asked_for():
    assert _said("how much of France's electricity is nuclear?", "Share of electricity production by source").startswith("Share of electricity production by source, nuclear in France: **67.2%** (2025)")
    assert "1st birth in Germany: **30.2 years**" in _said("what is the average age of mothers at first birth in Germany?", "Average age of mothers at childbirth by birth order")
    assert "in Germany: **31.6 years**" in _said("what is the average age of mothers in Germany?", "Average age of mothers at childbirth by birth order")
    assert "**657 million people** (2024), down 35% from 1.01 billion" in _said("how many people live without electricity?", "Number of people with and without electricity access")
    assert "**810 million people** (2026)" in _said("how many people live in extreme poverty?", "Number of people living in extreme poverty")


def test_parts_that_belong_together_are_added_up():
    lines = _said("how many people live in democracies?", "People living in democracies and autocracies").splitlines()
    assert "- Electoral democracies: 1.56 billion (19%)" in lines and "- Closed autocracies: 2.28 billion (27.7%)" in lines
    assert "Democracies together: **2.18 billion people** (26.5%)." in lines and "Together: 8.23 billion people." in lines


def test_a_chart_by_day():
    said = _said("how many people have died of covid worldwide?", "Cumulative confirmed COVID-19 deaths")
    assert "**7.12 million deaths** (6 December 2026)" in said
    ranked = _said("which countries have the most covid deaths?", "Cumulative confirmed COVID-19 deaths").splitlines()
    assert ranked[1] == "1. India: 533,900 deaths" and "6 December 2026" in ranked[0]


def test_the_newest_source_goes_first_and_a_forbidden_one_is_never_offered():
    data = _data("Number of deaths from malaria")
    assert "660,000" in _said("how many people die of malaria each year?", data=data) and "2015" not in data.look_up("deaths from malaria")["source"]
    data = _data("Number of people with depression")
    with pytest.raises(NoStatistic, match="no figures for exactly that"):
        data.look_up("how many people have depression?")
    assert "depression" not in data.brain.asked[0].split("The charts:")[1]


def test_a_refused_table_leads_to_the_next_chart():
    data = _data("Number of deaths from malaria", service=Service(refused=("malaria-deaths",)))
    assert "World Health Organization (2015)" in _said("how many people die of malaria each year?", data=data)


def test_no_chart_and_no_place_are_said():
    with pytest.raises(NoStatistic, match="no figures for Scandinavia as a whole"):
        _data("Suicide rate").look_up("suicide rate in Scandinavia", ["group:scandinavia"])
    data = _data({"search": "suicide rate"}, "Suicide rate")
    assert data.look_up("how many people end their lives per 100,000?")["title"] == "Suicide rate" and len(data.brain.asked) == 2                      # the brain's words found it
    assert NoStatistic.for_owner and _refusal(_data({"search": ""}), "how many people like tea?") == "Our World in Data has no figures for exactly that."
    assert _refusal(_data("Suicide rate", service=Service(down=True)), "suicide rate worldwide")                      # nothing invented when the service is away


def _refusal(data: WorldData, question: str) -> str:
    with pytest.raises(Exception) as caught:
        data.look_up(question)
    return str(caught.value)


def test_is_it_bigger_gets_a_yes_or_a_no():
    """"Is Taiwan bigger than Belgium?" was answered with two figures in hectares, and "and than Switzerland?" with one (2026-12-24)."""
    place = lambda name, code, hectares: {"name": name, "code": code, "points": [["2023", hectares - 100], ["2024", hectares]]}
    value = {"world_data": True, "question": "Is Taiwan bigger than Belgium?", "title": "Land area in hectares", "unit": "hectares", "short": "ha", "source": "Test", "address": "https://example.org",
             "what": "Total land area, measured in hectares. 100 hectares is one square kilometer. Land area is a country's total area, excluding area under inland water bodies, national claims and zones.",
             "places": [place("Taiwan", "TWN", 3_541_000), place("Belgium", "BEL", 3_053_000)]}
    assert report_lines(value).splitlines()[:4] == ["Yes.", "**Land area**:", "- Taiwan: **35,400 km²** (2024).", "- Belgium: **30,500 km²** (2024)."] and "hectares" not in report_lines(value)
    assert report_lines({**value, "question": "is Taiwan smaller than Belgium?"}).startswith("No.\n") and report_lines({**value, "question": "how big are Taiwan and Belgium?"}).startswith("**Land area**")
    last = SimpleNamespace(last_world={"question": "Is Taiwan bigger than Belgium?", "series": "land-area-hectares", "places": ["TWN", "BEL"]})
    assert statistics_request("and than Switzerland?", last, today=TODAY) == {"question": "Is Taiwan bigger than Switzerland?", "series": "land-area-hectares", "places": ["TWN", "CHE"]}
    assert statistics_request("and is it bigger than Japan", last, today=TODAY)["places"] == ["TWN", "JPN"] and statistics_request("more than that?", last, today=TODAY) is None


def test_follow_ups_stay_with_the_same_chart():
    data, session = _data("Number of deaths from malaria"), SimpleNamespace(last_world={})

    def say(text: str) -> str:
        found = statistics_request(text, session, today=TODAY)
        assert found, text
        value = data.look_up(**found)
        session.last_world = value["asked"]
        return report_lines(value)

    say("how many people die of malaria each year?")
    assert say("and in India?").startswith("Number of deaths from malaria in India: **3,200 deaths** (2024)")
    assert say("compare with Nigeria").splitlines()[1:3] == ["- India: **3,200 deaths** (2024).", "- Nigeria: **178,000 deaths** (2024)."]
    assert say("since 2010?").splitlines()[1] == "- India: from 20,000 deaths (2010) to **3,200 deaths** (2024), down 84%."
    assert re.search(r"(?m)^\S.*\.png$", say("as a chart"))
    assert say("which country has the most?").splitlines()[1] == "1. Nigeria: 178,000 deaths"
    assert len(data.brain.asked) == 1                                    # the chart was chosen once
    assert statistics_request("and in India?", SimpleNamespace(last_world={}), today=TODAY) is None
    assert statistics_request("and in India?", session, [{"role": "assistant", "content": "The weather is fine."}], today=TODAY) is None                       # something else was said since
    assert statistics_request("and my brother?", session, today=TODAY) is None


def test_a_follow_up_in_full_for_the_web():
    assert as_question("and in India?", {"question": "how many people have depression?", "series": "x", "places": ["IND"]}) == "how many people have depression in India"
    assert as_question("how much sugar do people eat in Brazil?", {"question": "how much sugar do people eat in Brazil?", "places": ["BRA"]}) == "how much sugar do people eat in Brazil?"


def test_how_figures_read():
    assert [said_figure(*row) for row in ((609_930, "deaths", ""), (8.22e9, "people", ""), (41.0, "% of adults", ""), (30.44, "deaths per 100,000 people", ""), (1.4123, "degrees Celsius", "°C"), (26.4e6, "number of cases", ""), (12.5, "US dollars", "$"), (0.034, "", ""))] == [
        "609,930 deaths", "8.22 billion people", "41%", "30.4 deaths per 100,000 people", "1.41 °C", "26.4 million cases", "$12.5", "0.034"]


@pytest.mark.parametrize(("text", "title", "kind"), [
    ("suicide rate in Japan since 2005 as a chart", "Suicide rate", "line"),
    ("which countries have the happiest people as a bar chart", "Self-reported life satisfaction", "bar"),
    ("where does the world's electricity come from as a pie chart", "Share of electricity production by source", "pie"),
])
def test_drawn_when_asked(text, title, kind):
    value = _data(title).look_up(**statistics_request(text, today=TODAY))
    assert value["kind"] == kind and Path(value["picture"]).is_file() and value["drawn_chart"] and value["picture"] in report_lines(value).splitlines()


def test_figures_that_are_no_whole_become_bars():
    value = _data("Average age of mothers at childbirth by birth order").look_up("age of mothers by birth order in Germany", ["DEU"], chart="pie")
    assert value["kind"] in ("bar", "line")


def test_tables_for_the_chart_look_up():
    data = _data("")
    found = data.tables("global temperature anomaly since 1900")
    assert [(table["title"], table["head"], table["unit"], len(table["rows"])) for table in found] == [("Global warming: annual temperature anomaly", "Year", "°C", 176)]
    by_country = data.tables("suicide rate by country")[0]
    assert by_country["head"] == "Country" and ("Japan", 15.4) in [(name, round(value, 1)) for name, value in by_country["rows"]] and "World" not in [name for name, _value in by_country["rows"]]
    parts = data.tables("electricity production by source")[0]
    assert parts["head"].startswith("Part (World, 2025") and parts["rows"][0] == ("Coal", 33.0) and parts["unit"] == "%"


def test_the_memory_of_the_service_stays_small(monkeypatch):
    monkeypatch.setattr("app.world_data._KEPT_MOST", 1000)
    data = _data("Number of deaths from malaria")
    data.look_up("how many people die of malaria each year?")
    assert sum(len(row[1]) for row in data._kept.values()) <= 1000 or len(data._kept) == 1


def test_taiwan_which_the_world_bank_leaves_out():
    """What the country figures answer for every other country comes from these charts; a web search took 58 seconds (2026-12-22)."""
    asked = lambda text: statistics_request(text, today=date(2026, 12, 22))
    assert asked("what is the population of Taiwan?") == {"question": "what is the population of Taiwan?", "places": ["TWN"]}
    assert asked("how has the population of Taiwan changed since 1990?") == {"question": "how has the population of Taiwan changed since 1990?", "places": ["TWN"], "since": 1990}
    assert asked("compare the population of Taiwan and Japan")["places"] == ["TWN", "JPN"] and asked("what is Taiwan's GDP per capita?")["places"] == ["TWN"]
    assert asked("who is the president of Taiwan?") is None and asked("what is the population of Japan?") is None
    assert IntentRouter(None).route("what is the population of Taiwan?", SessionState()).entities["plain_steps"][0][0] == "world_statistics"
    text = _said("what is the population of Taiwan?", "Population")
    assert text.startswith("Population in Taiwan: **23.3 million people** (2023)")
    assert places_in("Taiwanese exports to India") == ["TWN", "IND"]


def test_the_router():
    route = lambda text, session=None: IntentRouter(None).route(text, session or SessionState())
    assert route("how many people die of malaria each year?").entities["plain_steps"] == [("world_statistics", {"question": "how many people die of malaria each year?"})]
    assert route("how many poeple die of malaria each year?").entities["plain_steps"][0][0] == "world_statistics"
    assert route("what is the population of Japan?").entities["plain_steps"][0][0] == "country_figures"
    assert "world_statistics" not in str(route("what is the crime rate in Chicago?").entities)


def test_in_the_chat(monkeypatch):
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        runtime.registry._tools.pop("world_statistics")
        data = _data("Number of deaths from malaria")
        register_world_data_tools(runtime.registry, data)
        say = lambda text: runtime.assistant.handle(text).response.display_text
        assert say("how many people die of malaria each year?").startswith("Number of deaths from malaria in the world: **660,000 deaths** (2024)")
        assert say("and in India?").startswith("Number of deaths from malaria in India: **3,200 deaths** (2024)")
        assert re.search(r"(?m)^\S.*\.png$", say("as a chart"))
        # Without a chart for it the question goes to the web, in full, and nothing else is planned in between.
        searched = []
        monkeypatch.setattr(runtime.assistant, "_research_in_background", lambda text, query="", **_more: searched.append((text, query)) or "Searching the web.")
        data.brain.picks[:] = [{"search": ""}]
        assert say("how much sugar do people eat in Brazil?") == "Searching the web." and searched == [("how much sugar do people eat in Brazil?",) * 2]
        assert [event["tool"] for event in runtime.session.last_task.history] == ["world_statistics"]
    finally:
        runtime.close()
