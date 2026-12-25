"""One figure of every country on a map (app/figure_map.py): in the chat and on the 3D globe. No network."""
from __future__ import annotations

import math
from datetime import date
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from app import charts, figure_map
from app.country_figures import FIGURES, CountryFigures, NotKnown, _countries, figures_request, report_lines
from app.figure_map import Bands, bands, labels
from app.intent.router import IntentRouter
from app.session import SessionState

TODAY = date(2026, 12, 24)


def _figures(values: dict[str, float], year: int = 2025) -> CountryFigures:
    """The World Bank's answer for every country; the lines from HAYAT's own reading are the real ones."""
    figures = CountryFigures(lambda: None, lambda: TODAY)
    figures._updated = "2026-12-16"
    figures._rows = lambda places, code, query, patience=None: ([{"countryiso3code": code, "date": str(year), "value": value} for code, value in values.items()], "2026-12-16")
    return figures


@pytest.fixture(autouse=True)
def _own_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(charts, "ROOT", tmp_path / "charts")


# ---------------------------------------------------------------------- the groups
def test_five_groups_of_about_the_same_size_with_round_borders():
    found = bands([float(number) for number in range(1, 201)])
    assert found == Bands((41.0, 81.0, 120.0, 160.0)) and labels("years", found) == ["under 41", "41 to 81", "81 to 120", "120 to 160", "160 and more"]
    sizes = [sum(found.of(number) == band for number in range(1, 201)) for band in range(5)]
    assert min(sizes) >= 38 and max(sizes) <= 42
    assert labels("usd", bands([1234.0 * 1.2 ** step for step in range(40)])) == ["under $5,300", "$5,300 to $23,000", "$23,000 to $98,000", "$98,000 to $420,000", "$420,000 and more"]


def test_borders_stay_apart_and_a_figure_that_is_the_same_everywhere_has_one_group():
    assert bands([99.91, 99.92, 99.93, 99.94, 99.95, 99.96, 99.97, 99.98, 99.99, 100.0]).edges == (99.93, 99.95, 99.97, 99.99)
    assert bands([100.0] * 9) == Bands(()) and labels("percent", Bands(())) == ["the same everywhere"] and len(Bands(()).colours()) == 1
    some = bands([10.0] * 6 + [100.0] * 30)
    assert some.edges == (100.0,) and [some.of(10.0), some.of(100.0)] == [0, 1] and len(set(some.colours())) == 2


def test_where_some_shrink_zero_is_a_border():
    found = bands([-6.0, -3.0, -2.0, -1.0, -.5, *(number / 10 for number in range(0, 60))])
    assert found.split and found.edges[1] == 0.0 and [found.of(value) for value in (-6.0, -.5, 0.0, 5.9)] == [0, 1, 2, 4]
    assert labels("percent", found)[:2] == ["under −2%", "−2% to 0%"]
    assert not bands([-1.0, *range(50)]).split                                          # one that shrinks is no group


# ---------------------------------------------------------------------- where the countries are
def test_no_country_looks_bigger_than_it_is():
    from app.earth_globe import Earth

    earth = Earth.shared()
    by_code = {country["code"]: country for country in earth.countries}
    for project in (figure_map._equal_earth, figure_map._around(20, 5)):
        ratio = {}
        for code in ("COD", "DZA", "EGY", "FRA", "ZMB"):
            country = by_code[code]
            area = 0.0
            for ring in country["polygons"]:
                lon, lat = np.array(ring, dtype=float).T
                x, y = project(lon, lat)
                area += abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2
            ratio[code] = area * 6371.0 ** 2 / country["area_km2"]
        assert all(abs(value / ratio["COD"] - 1) < .04 for value in ratio.values()), ratio


def test_small_states_have_a_place_and_every_country_its_letters():
    places = figure_map._places()
    assert {code: tuple(round(value) for value in places[code]) for code in ("SGP", "MLT", "BHR")} == {"SGP": (104, 1), "MLT": (15, 36), "BHR": (51, 26)}
    drawn = {code for code, _rings, _holes in figure_map._outlines()}
    assert not set(places) & drawn and len(drawn & set(_countries())) + len(set(places) & set(_countries())) >= 214
    assert {"XKX", "PSE", "SSD"} <= drawn


def test_the_picture_colours_a_country_by_its_figure():
    values = {code: 60.0 + number % 25 for number, code in enumerate(sorted(_countries()))} | {"BRA": 50.0, "AUS": 95.0}
    values.pop("MNG")
    path = figure_map.picture("Made-up figure", [{"code": code, "value": value} for code, value in values.items()], "years", subtitle="Years", source="Test")
    image = Image.open(path)
    assert image.width == 2 * charts.WIDTH and 600 < image.height < 1100
    project, (left, bottom, right, top) = figure_map._frame("world")
    scale = (charts.WIDTH - 32) / (right - left)

    def at(lon, lat):
        x, y = project(np.array([float(lon)]), np.array([float(lat)]))
        return image.getpixel((round(2 * (16 + (float(x[0]) - left) * scale)), round(2 * (62 + (top - float(y[0])) * scale))))

    rgb = lambda colour: tuple(int(colour[at:at + 2], 16) for at in (1, 3, 5))
    assert at(-52, -9) == rgb(figure_map._ON_DARK[0]) and at(134, -24) == rgb(figure_map._ON_DARK[4])
    assert at(103, 47) not in map(rgb, figure_map._ON_DARK) and at(-30, 30) == rgb(charts._look["surface"])       # no figure; the sea
    with pytest.raises(charts.NotDrawn):
        figure_map.picture("Nothing", [], "years")


@pytest.mark.parametrize("among", sorted(figure_map._FRAMES))
def test_a_part_of_the_world_fills_its_picture(among):
    from app.country_figures import _members

    members = _members(among)
    path = figure_map.picture("Part", [{"code": code, "value": float(number)} for number, code in enumerate(members)], "percent", among=among, members=members)
    image = Image.open(path).convert("RGB")
    ours = {tuple(int(colour[at:at + 2], 16) for at in (1, 3, 5)) for colour in figure_map._ON_DARK}
    counted = {colour: number for number, colour in image.getcolors(1 << 20)}
    assert sum(number for colour, number in counted.items() if colour in ours) > .04 * image.width * image.height, among


# ---------------------------------------------------------------------- the ways to ask
@pytest.mark.parametrize(("text", "arguments"), [
    ("Show me a world map of life expectancy", {"figure": "life_expectancy", "among": "world"}),
    ("draw a map of children per woman in Africa", {"figure": "fertility", "among": "africa"}),
    ("map of the world's population", {"figure": "population", "among": "world"}),
    ("a coloured map of GDP per person by country", {"figure": "gdp_person", "among": "world"}),
    ("map the literacy rate in Africa", {"figure": "literacy", "among": "africa"}),
    ("show unemployment in Europe on a map", {"figure": "unemployment", "among": "europe"}),
    ("World map coloured by population density", {"figure": "density", "among": "world"}),
    ("give me a map of Europe by GDP per person", {"figure": "gdp_person", "among": "europe"}),
    ("map of inflation in South America in 2020", {"figure": "inflation", "among": "south america", "year": 2020}),
    ("Colour the globe by CO2 per person", {"figure": "co2_person", "among": "world", "asked": "globe"}),
    ("show the murder rate on the atlas", {"figure": "murders", "among": "world", "asked": "globe"}),
    ("colour the countries by life expectancy", {"figure": "life_expectancy", "among": "world"}),
    ("Show life expectancy around the world on a map", {"figure": "life_expectancy", "among": "world"}),
    ("I want to see the population of every country on a map", {"figure": "population", "among": "world"}),
    ("Display birth rates for all countries on a map", {"figure": "birth_rate", "among": "world"}),
    ("Make a heat map of life expectancy around the world", {"figure": "life_expectancy", "among": "world"}),
    ("Colour a world map by life expectancy", {"figure": "life_expectancy", "among": "world"}),
    ("Show inflation around the world", {"figure": "inflation", "among": "world"}),
    ("How does life expectancy vary around the world?", {"figure": "life_expectancy", "among": "world"}),
    ("How does the birth rate differ between countries?", {"figure": "birth_rate", "among": "world"}),
    ("Show me on a map which countries have the most people", {"figure": "population", "among": "world"}),
    ("Which countries have the highest inflation? Show me on a map", {"figure": "inflation", "among": "world"}),
    ("What is the richest country in Africa? Put it on a map", {"figure": "gdp_person", "among": "africa"}),
    ("Which countries have the most people and show it on the globe", {"figure": "population", "among": "world", "asked": "globe"}),
    ("map of European countries by population", None),
])
def test_what_is_asked_for_a_map(text, arguments):
    found = figures_request(text, SessionState(), today=TODAY)
    if arguments is None:
        assert found is None or found.get("chart") == "map"
        return
    assert found == {"chart": "map", **arguments}
    intent = IntentRouter(None).route(text, SessionState())
    assert intent.entities["plain_steps"] == [("country_figures", found)]


@pytest.mark.parametrize("text", ["show me a map of Leeds", "Show me a map of the area", "open the map", "map of hospitals near me", "map of the pollution in Delhi", "draw a map of my garden",
                                  "Where is Mongolia on the map?", "show me Kenya on a map", "map of earthquakes today", "what is a heat map?", "map of the London underground"])
def test_other_maps_are_left_alone(text):
    assert figures_request(text, SessionState(), today=TODAY) is None


# ---------------------------------------------------------------------- the reply
def _values() -> dict[str, float]:
    return {code: 55.0 + number * 30 / len(_countries()) for number, code in enumerate(sorted(_countries()))}


def test_the_reply_names_both_ends_and_the_middle():
    found = _figures(_values()).look_up("life_expectancy", among="world", chart="map")
    said = report_lines(found)
    assert found["map"] and "every" not in found and said.startswith("Life expectancy on a map: the newest figure of each country, mostly 2025.")
    assert "Longest: Zimbabwe with 84.9 years, then Zambia (84.7) and South Africa (84.6)." in said and "Shortest: Afghanistan with 55.1 years" in said
    assert "countries have more than 70" in said and "Aruba" not in said                                   # a territory is on the map, not in the list
    line = next(line for line in said.splitlines() if line.endswith(".png"))
    assert Image.open(line).width == 2 * charts.WIDTH and "Source: World Bank, series SP.DYN.LE00.IN" in said
    part = report_lines(_figures(_values()).look_up("life_expectancy", among="europe", chart="map", asked="globe"))
    assert part.startswith("Life expectancy in Europe on a map") and "Russia is counted in Europe" in part and "On the 3D globe: Global intelligence" in part


def test_countries_by_name_get_bars_and_a_group_without_a_list_is_explained():
    found = _figures(_values()).look_up("life_expectancy", countries=["group:africa"], chart="map")
    assert found["map"] and found["among"] == "africa"
    with pytest.raises(NotKnown, match="no list"):
        _figures(_values()).look_up("life_expectancy", among="latin america", chart="map")


def test_going_on_from_a_ranking_and_from_a_map():
    said = [{"role": "assistant", "content": "…\nSource: World Bank, series SP.DYN.LE00.IN"}]
    ranked = SimpleNamespace(last_figures={"figure": "life_expectancy", "among": "world", "order": "lowest", "count": 10, "countries": []})
    ask = lambda text, session: figures_request(text, session, said, today=TODAY)
    assert ask("show that on a map", ranked) == ask("as a map please", ranked) == {"figure": "life_expectancy", "among": "world", "chart": "map"}
    assert ask("and in Africa?", ranked) == {"figure": "life_expectancy", "among": "africa", "order": "lowest", "count": 10}
    drawn = SimpleNamespace(last_figures={"figure": "life_expectancy", "among": "world", "chart": "map", "countries": []})
    assert ask("and in 1990?", drawn) == {"figure": "life_expectancy", "among": "world", "chart": "map", "year": 1990}
    assert ask("what about Europe?", drawn) == {"figure": "life_expectancy", "among": "europe", "chart": "map"}
    # "which country has the lowest there?" was answered from the brain's memory with other figures (2026-12-24)
    there = SimpleNamespace(last_figures={"figure": "life_expectancy", "among": "africa", "chart": "map", "year": 1990, "countries": []})
    assert ask("which country has the lowest there?", there) == ask("and the shortest?", there) == {"figure": "life_expectancy", "among": "africa", "order": "lowest", "count": 5, "asked": "one", "year": 1990}
    assert ask("who has the highest?", drawn) == {"figure": "life_expectancy", "among": "world", "order": "highest", "count": 5, "asked": "one"}
    assert ask("show me the bottom five", drawn) == {"figure": "life_expectancy", "among": "world", "order": "lowest", "count": 5}
    assert ask("which countries have the lowest in Europe?", drawn) == {"figure": "life_expectancy", "among": "europe", "order": "lowest", "count": 10}
    assert ask("which is the highest mountain there?", drawn) is None and ask("what is the most important thing?", drawn) is None
    one = SimpleNamespace(last_figures={"figure": "gdp", "countries": ["IND"]})
    assert ask("which country has the highest?", one)["among"] == "world" and ask("which one is the highest?", SimpleNamespace(last_figures={"figure": "gdp", "countries": ["IND", "CHN"]})) is None
    assert ask("on a world map", one) == {"figure": "gdp", "among": "world", "chart": "map"}
    assert ask("and China?", one)["countries"] == ["CHN"]


def test_and_than_another_country():
    said = [{"role": "assistant", "content": "…\nSource: World Bank, series SP.POP.TOTL"}]
    session = SessionState()
    first = figures_request("Is Brazil bigger than Australia?", session, today=TODAY)
    session.update_from_outcome(SimpleNamespace(history=[{"tool": "country_figures", "arguments": first, "result": {"success": True, "output": _figures(_values()).look_up(**first)}}]))
    assert figures_request("and than Canada?", session, said, today=TODAY) == {"figure": "area", "countries": ["BRA", "CAN"], "asked": "more"}
    assert figures_request("is it also bigger than India?", session, said, today=TODAY)["countries"] == ["BRA", "IND"]


def test_the_session_keeps_the_map():
    session = SessionState()
    output = _figures(_values()).look_up("life_expectancy", among="africa", chart="map")
    session.update_from_outcome(SimpleNamespace(history=[{"tool": "country_figures", "arguments": {"figure": "life_expectancy", "among": "africa", "chart": "map"}, "result": {"success": True, "output": output}}]))
    assert session.last_figures["chart"] == "map" and session.last_figures["among"] == "africa"


# ---------------------------------------------------------------------- the globe
def test_the_globe_offers_figures_that_exist():
    assert all(layer.removeprefix("figure:") in FIGURES for layer in figure_map.GLOBE_LAYERS) and len(set(figure_map.GLOBE_LAYERS)) == len(figure_map.GLOBE_LAYERS) >= 45


def test_the_globes_colours_and_legend():
    from app.earth_globe import SEQUENTIAL, SPLIT, Earth

    found = figure_map.globe_layer(_figures(_values()), "figure:life_expectancy")
    assert found["title"] == "Life expectancy" and found["unit"] == "years" and found["years"] == "2025" and len(found["labels"]) == 5
    assert found["words"]["ZWE"].startswith("Life expectancy: 84.9 years (2025), number 1 of ") and found["words"]["ABW"] == "Life expectancy: 55 years (2025)"
    earth = Earth.shared()
    index = {country["code"]: number for number, country in enumerate(earth.countries)}
    try:
        assert earth.layer_table("figure:life_expectancy")[1] is None
        earth.figure_layers["figure:life_expectancy"] = found
        table, legend = earth.layer_table("figure:life_expectancy", selected=index["FRA"])
        assert tuple(table[index["ZWE"] + 1][:3]) == SEQUENTIAL[4] and tuple(table[index["AFG"] + 1][:3]) == SEQUENTIAL[0]
        assert table[index["TWN"] + 1][3] == 0 and table[index["KOS"] + 1][3] > 0
        assert (table[index["FRA"] + 1] == earth.layer_table("figure:life_expectancy")[0][index["FRA"] + 1]).all()      # a chosen country keeps its group's colour
        assert tuple(earth.layer_table("figure:life_expectancy", selected=index["TWN"])[0][index["TWN"] + 1][:3]) == (255, 214, 102)
        assert legend["colours"] == list(SEQUENTIAL) and "SP.DYN.LE00.IN" in legend["basis"]
        growing = {code: number / 10 - 2 for number, code in enumerate(sorted(_countries()))}
        earth.figure_layers["figure:gdp_growth"] = figure_map.globe_layer(_figures(growing), "figure:gdp_growth")
        assert earth.layer_table("figure:gdp_growth")[1]["colours"] == list(SPLIT)
    finally:
        earth.figure_layers.clear()


def test_the_colour_steps_grow_lighter_on_a_dark_surface_and_darker_on_a_light_one():
    light = lambda colour: math.sqrt(sum(weight * int(colour[at:at + 2], 16) ** 2 for at, weight in ((1, .299), (3, .587), (5, .114))))
    assert [light(colour) for colour in figure_map._ON_DARK] == sorted(light(colour) for colour in figure_map._ON_DARK)
    assert [light(colour) for colour in figure_map._ON_LIGHT] == sorted((light(colour) for colour in figure_map._ON_LIGHT), reverse=True)
