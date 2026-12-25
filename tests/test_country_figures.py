"""Official figures about countries (app/country_figures.py). No network: a small World Bank stands in here."""
from __future__ import annotations

import gzip
import json
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from app import charts
from app.country_figures import FIGURES, GROUPS, CountryFigures, NotKnown, figures_request, place_named, _countries, register_country_figures_tools, report_lines, said_value
from app.intent.router import IntentRouter
from app.session import SessionState

TODAY = date(2026, 12, 22)
#: The newest value of each country and by how much it changed per year; GRL is a territory.
SERIES = {
    "SP.POP.TOTL": ({"IND": 1_463_865_525, "CHN": 1_405_000_000, "USA": 341_800_000, "BRA": 212_800_000, "RUS": 143_500_000, "JPN": 123_400_000, "DEU": 83_500_000, "GBR": 69_500_000, "FRA": 68_700_000, "ITA": 58_900_000, "CAN": 41_500_000,
                     "AUS": 27_600_000, "GRL": 56_000, "TUV": 9_500, "NRU": 11_900, "SMR": 33_900, "WLD": 8_222_000_000}, .01),
    "NY.GDP.MKTP.CD": ({"USA": 30.8e12, "CHN": 19.5e12, "DEU": 5.12e12, "JPN": 4.44e12, "GBR": 4.01e12, "IND": 3.909e12, "FRA": 3.38e12, "ITA": 2.56e12, "CAN": 2.32e12}, .05),
    "SP.DYN.LE00.IN": ({"JPN": 84.1, "ITA": 83.7, "FRA": 83.0, "CAN": 81.7, "GBR": 81.3, "DEU": 80.9, "USA": 78.9, "IND": 72.2}, .002),
    "SH.MED.PHYS.ZS": ({"DEU": 4.534, "IND": .723, "FRA": 3.9}, 0.0),
    "SM.POP.TOTL.ZS": ({"DEU": 19.8, "FRA": 13.4}, 0.0), "SM.POP.TOTL": ({"USA": 52.4e6, "DEU": 16.8e6, "FRA": 9.2e6}, .02),
    "BN.CAB.XOKA.GD.ZS": ({"DEU": 4.4, "USA": -3.8}, 0.0), "FI.RES.TOTL.CD": ({"CHN": 3.75e12, "USA": 1.39e12}, .01), "EG.ELC.NUCL.ZS": ({"FRA": 67.2, "SVK": 65.6, "DEU": 0.0}, 0.0),
    "FP.CPI.TOTL.ZG": ({"GBR": 3.9, "TUR": 34.9}, 0.0), "EN.ATM.PM25.MC.M3": ({"CHN": 32.0, "IND": 54.0, "FIN": 4.6}, -.04), "MS.MIL.TOTL.P1": ({"IND": 3_068_000, "DEU": 183_000}, 0.0), "NY.GDP.MKTP.KD.ZG": ({"USA": 2.8}, 0.0),
}


class Bank:
    """The World Bank's service: [meta, rows] for the countries and years that are asked for."""

    def __init__(self, *, down: bool = False, twice: bool = False) -> None:
        self.down, self.twice, self.asked = down, twice, []

    def fetch(self, url, max_bytes=0, timeout=None):
        self.asked.append(url)
        if self.down:
            raise OSError("no answer")
        parts, query = urlsplit(url), {key: found[0] for key, found in parse_qs(urlsplit(url).query).items()}
        _v2, _country, places, _indicator, code = parts.path.strip("/").split("/")
        newest, growth = SERIES[code]
        if "mrnev" in query:
            years = [2025, 2024] if self.twice else [2025]
        else:
            first, _colon, last = query["date"].partition(":")
            years = [year for year in range(int(first), int(last or first) + 1) if 1960 <= year <= 2025]
        wanted = list(newest) if places == "all" else places.split(";")
        rows = [{"countryiso3code": country, "date": str(year), "value": newest[country] * (1 + growth * (year - 2025)) if country in newest else None} for country in wanted for year in years]
        return SimpleNamespace(status_code=200, content=json.dumps([{"lastupdated": "2026-12-16"}, rows]).encode())


@pytest.fixture(autouse=True)
def _own_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(charts, "ROOT", tmp_path / "charts")


def _said(text: str, bank: Bank | None = None, session=None, messages=None) -> str:
    found = figures_request(text, session, messages, today=TODAY)
    assert found, text
    bank = bank or Bank()
    return report_lines(CountryFigures(lambda: bank, lambda: TODAY).look_up(**found))


@pytest.mark.parametrize(("text", "arguments"), [
    ("What is India's GDP?", {"figure": "gdp", "countries": ["IND"]}),
    ("How many people live in the UK?", {"figure": "population", "countries": ["GBR"]}),
    ("How has Germany's population changed since 1990?", {"figure": "population", "countries": ["DEU"], "since": 1990}),
    ("Has the population of Japan fallen since 2010?", {"figure": "population", "countries": ["JPN"], "since": 2010, "asked": "less"}),
    ("what was the population of France in 1990?", {"figure": "population", "countries": ["FRA"], "year": 1990}),
    ("Russia population 2000 to 2020", {"figure": "population", "countries": ["RUS"], "since": 2000, "until": 2020}),
    ("Compare the GDP of India and China", {"figure": "gdp", "countries": ["IND", "CHN"]}),
    ("India vs China GDP", {"figure": "gdp", "countries": ["IND", "CHN"]}),
    ("Which countries have the most people?", {"figure": "population", "among": "world", "order": "highest", "count": 10}),
    ("which country has the most people?", {"figure": "population", "among": "world", "order": "highest", "count": 5, "asked": "one"}),
    ("top 10 economies in the world", {"figure": "gdp", "among": "world", "order": "highest", "count": 10}),
    ("the poorest countries in the world", {"figure": "gdp_person", "among": "world", "order": "lowest", "count": 10}),
    ("which European country has the highest unemployment rate?", {"figure": "unemployment", "among": "europe", "order": "highest", "count": 5, "asked": "one"}),
    ("what is the smallest country in Africa?", {"figure": "area", "among": "africa", "order": "lowest", "count": 5, "asked": "one"}),
    ("bar chart of population by country", {"figure": "population", "among": "world", "order": "highest", "count": 10, "chart": "bar"}),
    ("show me a chart of the world population by country", {"figure": "population", "among": "world", "order": "highest", "count": 10, "chart": "bar"}),
    ("draw a chart of the population of Europe", {"figure": "population", "countries": ["group:europe"], "since": 1960, "chart": "line"}),
    ("is Brazil bigger than Australia?", {"figure": "area", "countries": ["BRA", "AUS"], "asked": "more"}),
    ("is Nigeria poorer than Ghana?", {"figure": "gdp_person", "countries": ["NGA", "GHA"], "asked": "less"}),
    ("who has the bigger economy, India or the UK?", {"figure": "gdp", "countries": ["IND", "GBR"], "asked": "which more"}),
    ("does France have more people than Italy?", {"figure": "population", "countries": ["FRA", "ITA"], "asked": "more"}),
    ("how fast is Nigeria's population growing?", {"figure": "population_growth", "countries": ["NGA"]}),
    ("how much does Germany spend on defence?", {"figure": "military", "countries": ["DEU"]}),
    ("how much does Germany spend on research and development?", {"figure": "research", "countries": ["DEU"]}),
    ("how much electricity does Iceland use?", {"figure": "electricity", "countries": ["ISL"]}),
    ("how is the US economy doing?", {"figure": "gdp_growth", "countries": ["USA"], "since": 2020}),
    ("compare life expectancy in Bosnia and Herzegovina, Trinidad and Tobago and Spain", {"figure": "life_expectancy", "countries": ["BIH", "TTO", "ESP"]}),
    ("who has the largest army?", {"figure": "soldiers", "among": "world", "order": "highest", "count": 5, "asked": "one"}),
    ("how many doctors are there in India?", {"figure": "doctors", "countries": ["IND"], "asked": "many"}),
    ("how many people smoke in France?", {"figure": "smoking", "countries": ["FRA"]}),
    ("how many people in India live in cities?", {"figure": "urban", "countries": ["IND"], "asked": "many"}),
    ("do people in Chad have clean water?", {"figure": "water", "countries": ["TCD"]}),
    ("which country drinks the most alcohol?", {"figure": "alcohol", "among": "world", "order": "highest", "count": 5, "asked": "one"}),
    ("which country spends the least on education?", {"figure": "education", "among": "world", "order": "lowest", "count": 5, "asked": "one"}),
    ("how much of France's electricity comes from nuclear power?", {"figure": "nuclear", "countries": ["FRA"]}),
    ("which country has the most immigrants?", {"figure": "immigrants_number", "among": "world", "order": "highest", "count": 5, "asked": "one"}),
    ("what is the most polluted country in the world?", {"figure": "air", "among": "world", "order": "highest", "count": 5, "asked": "one"}),
    ("which countries have the cleanest air?", {"figure": "air", "among": "world", "order": "lowest", "count": 10}),
    ("is the air in China getting better?", {"figure": "air", "countries": ["CHN"], "since": 2013, "asked": "less"}),
    ("does Germany have a current account surplus?", {"figure": "current_account", "countries": ["DEU"], "asked": "surplus"}),
])
def test_what_is_asked(text, arguments):
    assert figures_request(text, today=TODAY) == arguments


@pytest.mark.parametrize("text", [
    "what is the capital of Kenya?", "why is India's population growing?", "how many people live in London and Leeds?", "what is GDP?", "population of pandas in China", "GDP of California", "India's GDP forecast for 2030",
    "what is the population of the zoo?", "how big is my file?", "tell me about Germany", "how many countries are there in Africa?", "how big is a turkey?", "how many people live in my house?", "economy", "top countries", "area of Texas",
    "what is the latest inflation rate in the UK?", "what is the current unemployment rate in Spain?", "how many people like football in Brazil?", "how much does a chair in India cost?", "what is Hayat's population?", "how is the economy?",
])
def test_other_questions_are_left_alone(text):
    assert figures_request(text, today=TODAY) is None


def test_one_country():
    lines = _said("What is India's GDP?").splitlines()
    assert lines == ["India's economy (GDP) was $3.91 trillion in 2025.", "India is number 6 of 9 countries, counted from the largest.", "Ten years before, in 2015, it was $1.95 trillion: up 100.0% since then.",
                     "Source: World Bank, series NY.GDP.MKTP.CD (data.worldbank.org, CC BY 4.0), updated 16 December 2026."]
    assert _said("what was the population of France in 1990?").startswith("France had 44.7 million people in 1990.")
    assert "Ten years before, in 2015, it was much the same: 3.9%." in _said("what is the inflation rate in the UK?")
    assert _said("what is the inflation rate in the UK?").splitlines()[3] == "It is the figure for the whole year. For the newest monthly rate, ask me “what is the latest inflation rate in the United Kingdom?” and I search the web."


def test_over_the_years_with_a_picture():
    said = _said("How has Japan's population changed since 2000?")
    first, picture = said.splitlines()[:2]
    assert first == "Population of Japan: 92.5 million people in 2000, 123.4 million people in 2025 (up 33.3%)." and Path(picture).is_file()
    assert _said("Has the population of Japan fallen since 2010?").startswith("No. Population of Japan: 104.9 million")
    assert _said("is the air in China getting better?").startswith("Yes. Fine dust in the air (PM2.5) in China: ")


def test_two_countries():
    said = _said("Compare the GDP of India and China").splitlines()
    assert said[:3] == ["- China: $19.5 trillion (2025)", "- India: $3.91 trillion (2025)", "China has 5.0 times as much."] and Path(said[3]).is_file()
    assert _said("does France have more people than Italy?").startswith("Yes: by population France is ahead of Italy.")
    assert _said("who has the bigger economy, India or the UK?").startswith("The United Kingdom.")


def test_rankings_leave_territories_out():
    said = _said("least populous countries").splitlines()
    assert said[0] == "The 10 countries with the smallest population on the World Bank's list (2025):" and said[2] == "1. Tuvalu: 9,500 people" and not any("Greenland:" in line for line in said)
    assert "Territories are left out, here Greenland." in said and any("Vatican City with less than half a square kilometre" in line for line in said)
    one = _said("which country has the most people?").splitlines()
    assert one[0] == "India, with 1.46 billion people in 2025." and one[3:5] == ["1. India: 1.46 billion people", "2. China: 1.41 billion people"]


def test_a_share_says_that_it_is_one():
    assert _said("which country has the most nuclear power?").startswith("By share it is France, with 67.2% in 2025.")
    assert _said("which country has the most immigrants?").startswith("The United States, with 52.4 million people in 2025.")


def test_shares_as_numbers_of_people():
    assert _said("how many doctors are there in India?").startswith("India had 0.7 doctors for every 1,000 people in 2025. That is about 1.06 million doctors.")
    assert _said("how many immigrants are in Germany?").startswith("19.8% of the people in Germany came from another country in 2025. That is about 16.5 million people.")


def test_yes_or_no_to_a_surplus():
    assert _said("does Germany have a current account surplus?").startswith("Yes: Germany had a current account surplus of 4.4% of GDP in 2025.")
    assert _said("does the US have a current account surplus?").startswith("No: the United States had a current account deficit of 3.8% of GDP in 2025.")


def test_areas_come_from_the_list_in_the_program():
    bank = Bank()
    said = _said("how big is Canada?", bank)
    assert said.startswith("Canada covers 9.98 million km².\nCanada is number 2 of") and "It has 41.5 million people." in said and "United Nations" in said
    assert all("SP.POP.TOTL" in url for url in bank.asked)                       # only the people beside it are looked up
    assert _said("which is bigger, Spain or Sweden?", Bank(down=True)).startswith("Spain.")
    assert _said("what is the smallest country in the world?").startswith("Vatican City: less than half a square kilometre, with 882 residents")
    assert _said("what's the biggest country in the world?").startswith("Russia, with 17.1 million km² of land and inland water. By population it is India")


def test_groups():
    assert _said("population of the G7").startswith("The G7 had 787.3 million people in 2025.")
    said = _said("life expectancy in the G7")
    assert said.startswith("There is no single figure for the G7, because life expectancy can't be added up over countries.") and "1. Japan: 84.1 years" in said
    assert _said("what's the world population?").startswith("The world had 8.22 billion people in 2025.")
    assert [place_named(name) for name in ("the Nordic countries", "Scandinavia", "the Baltic states", "the GCC", "south-east Asia", "the eurozone")] == ["group:nordic", "group:scandinavia", "group:baltic", "group:gulf", "group:asean", "group:euro area"]
    assert all(member in ("", *_countries()) for _said, _code, members, _words in GROUPS.values() for member in (members if isinstance(members, (list, tuple, set)) else []))


def test_a_series_with_several_years_counts_each_country_once():
    assert "China is number 1 of 2 countries" in _said("how large are China's foreign reserves?", Bank(twice=True))


def test_what_it_does_not_know():
    look_up = CountryFigures(Bank, lambda: TODAY).look_up
    with pytest.raises(NotKnown, match="publishes nothing for Taiwan"):
        look_up("gdp", ["Taiwan"])
    with pytest.raises(NotKnown, match="Say which country"):
        look_up("gdp")
    with pytest.raises(NotKnown, match="I don't know a figure called “happiness”"):
        look_up("happiness", ["India"])
    said = report_lines(look_up("gdp", ["India"], year=1955))
    assert said.startswith("The World Bank has no figure on GDP for India in 1955.") and NotKnown.for_owner


def test_one_question_a_day_for_a_figure_and_never_about_a_country():
    """The World Bank's server let every question about a single country time out (2026-12-24); the whole series came at once."""
    bank = Bank()
    figures = CountryFigures(lambda: bank, lambda: TODAY)
    figures.look_up("gdp", ["India"])
    figures.look_up("gdp", ["China", "India"], since=1990)
    figures.look_up("gdp", ["Japan"], year=2001)
    figures.look_up("gdp", among="g7")
    assert [url.rsplit("/", 1)[1] for url in bank.asked] == ["NY.GDP.MKTP.CD?format=json&per_page=20000&date=1960:2026"] and "/country/all/" in bank.asked[0]


def test_a_copy_on_this_computer_for_days_without_the_world_bank(tmp_path):
    bank = Bank()
    CountryFigures(lambda: bank, lambda: TODAY, tmp_path / "copies").look_up("gdp", ["India"])
    assert [path.name for path in (tmp_path / "copies").iterdir()] == ["NY.GDP.MKTP.CD.json.gz"]
    down = Bank(down=True)
    after_a_restart = CountryFigures(lambda: down, lambda: TODAY, tmp_path / "copies")
    said = report_lines(after_a_restart.look_up("gdp", ["India"]))
    assert "$3.91 trillion" in said and not down.asked and "copy" not in said            # younger than a day: nothing is asked
    held = json.loads(gzip.decompress((tmp_path / "copies" / "NY.GDP.MKTP.CD.json.gz").read_bytes()))
    (tmp_path / "copies" / "NY.GDP.MKTP.CD.json.gz").write_bytes(gzip.compress(json.dumps(held | {"at": held["at"] - 40 * 86400}).encode()))
    later = CountryFigures(lambda: down, lambda: TODAY, tmp_path / "copies")
    said = report_lines(later.look_up("gdp", ["India"]))
    assert "$3.91 trillion" in said and len(down.asked) == 1 and "updated 16 December 2026. The World Bank doesn't answer just now, so this is from the copy on this computer." in said
    (tmp_path / "copies" / "NY.GDP.MKTP.CD.json.gz").write_bytes(b"half a fi")
    with pytest.raises(OSError):
        CountryFigures(lambda: down, lambda: TODAY, tmp_path / "copies").look_up("gdp", ["India"])
    with pytest.raises(OSError):                                                         # a figure that was never read: not waited for again
        later.look_up("population", ["India"])
    assert len(down.asked) == 2 and later.look_up("gdp", ["China"])["older_copy"]


def test_going_on_from_the_last_answer():
    session = SessionState()
    session.last_figures = {"figure": "gdp", "countries": ["IND"]}
    messages = [{"role": "user", "content": "What is India's GDP?"}, {"role": "assistant", "content": _said("What is India's GDP?")}]
    ask = lambda text, said=messages: figures_request(text, session, said, today=TODAY)
    assert ask("and China?") == {"figure": "gdp", "countries": ["CHN"]} and ask("what about in 1990?") == {"figure": "gdp", "countries": ["IND"], "year": 1990}
    assert ask("compare it with Japan") == {"figure": "gdp", "countries": ["IND", "JPN"], "asked": ""} and ask("chart that") == {"figure": "gdp", "countries": ["IND"], "chart": "line", "since": 1960}
    assert ask("and China?", [{"role": "assistant", "content": "The Great Wall is 21,196 km long."}]) is None                  # another subject since then
    session.last_figures = {}
    assert ask("and China?") is None


def test_every_figure_reads_as_a_sentence():
    from app.country_figures import _sentence

    for key, figure in FIGURES.items():
        said = _sentence(key, "Peru", 2024, 12.5)
        assert said.endswith(".") and "Peru" in said and said_value(figure.form, 12.5), key


def test_the_router():
    route = lambda text: IntentRouter(None).route(text, SessionState())
    assert route("What is India's GDP?").entities["plain_steps"] == [("country_figures", {"figure": "gdp", "countries": ["IND"]})]
    assert route("what is the latest inflation rate in the UK?").intent.name == "RESEARCH"


def test_in_the_chat():
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        runtime.registry._tools.pop("country_figures")
        bank = Bank()
        register_country_figures_tools(runtime.registry, CountryFigures(lambda: bank, lambda: TODAY))
        say = lambda text: runtime.assistant.handle(text).response.display_text
        assert say("What is India's GDP?").startswith("India's economy (GDP) was $3.91 trillion in 2025.")
        assert say("and China?").startswith("China's economy (GDP) was $19.5 trillion in 2025.")
        assert re.search(r"(?m)^\S.*\.png$", say("chart that"))
        bank.down = True
        assert "Traceback" not in say("What is the population of Peru?")
    finally:
        runtime.close()
