"""Public holidays, air quality and chemical compounds (app/intelligence/everyday.py, 2026-12-20), on recorded answers.

The answers' shapes were read once from each API on 20 December 2026; nothing here touches the network.
"""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from app.intelligence.everyday import CLOSED, Everyday, band, register_everyday_tools, US_BANDS, EU_BANDS

COUNTRIES = [{"countryCode": "US", "name": "United States"}, {"countryCode": "DE", "name": "Germany"},
             {"countryCode": "GB", "name": "United Kingdom"}]
US_2027 = [
    {"date": "2027-01-01", "localName": "New Year's Day", "name": "New Year's Day", "countryCode": "US", "global": True,
     "counties": None, "types": ["Public", "Bank"]},
    {"date": "2027-02-12", "localName": "Lincoln's Birthday", "name": "Lincoln's Birthday", "countryCode": "US",
     "global": False, "counties": ["US-CA", "US-CT", "US-IL", "US-NY"], "types": ["Observance"]},
    {"date": "2027-07-05", "localName": "Independence Day", "name": "Independence Day", "countryCode": "US", "global": True,
     "counties": None, "types": ["Public"]},
]
DELHI = {"latitude": 28.6, "longitude": 77.2, "timezone": "Asia/Kolkata",
         "current_units": {"us_aqi": "USAQI", "european_aqi": "EAQI", "pm2_5": "μg/m³", "pm10": "μg/m³",
                           "ozone": "μg/m³", "nitrogen_dioxide": "μg/m³"},
         "current": {"time": "2026-12-20T22:30", "us_aqi": 196, "european_aqi": 116, "pm2_5": 179.3, "pm10": 181.6,
                     "ozone": 25.0, "nitrogen_dioxide": 93.8},
         "hourly": {"time": [f"2026-12-20T{hour:02d}:00" for hour in range(23, 24)] + [f"2026-12-21T{hour:02d}:00" for hour in range(0, 14)],
                    "us_aqi": [201, 205, 210, 208, 190, 160, 150, 140, 120, 110, 98, 101, 115, 130, 145]}}
CAFFEINE = {"PropertyTable": {"Properties": [{"CID": 2519, "MolecularFormula": "C8H10N4O2", "MolecularWeight": "194.19",
                                              "SMILES": "CN1C=NC2=C1C(=O)N(C(=O)N2C)C",
                                              "IUPACName": "1,3,7-trimethylpurine-2,6-dione"}]}}


class RobotsDisallowed(Exception):
    pass


class NotFoundAnswer(Exception):
    response = SimpleNamespace(status_code=404)


class Explore:
    """Recorded answers by URL; an exception class instead of an answer raises it."""

    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def _json(self, key, url, ttl, max_bytes=0):
        self.asked.append(url)
        for fragment, answer in self.answers.items():
            if fragment in url:
                if isinstance(answer, type) and issubclass(answer, BaseException):
                    raise answer("recorded failure")
                return answer
        raise AssertionError(f"unexpected request {url}")

    def _place(self, place):
        return {"name": f"{place.title()}, India", "latitude": 28.61, "longitude": 77.21, "country_code": "IN"}


def _today():
    return date(2027, 2, 1)


def test_holidays_by_code_name_or_common_alias_with_the_next_one_and_its_regions():
    explore = Explore({"AvailableCountries": COUNTRIES, "PublicHolidays/2027/US": US_2027})
    everyday = Everyday(explore, today=_today)
    for asked in ("US", "united states", "USA", "America"):
        value = everyday.holidays(asked, 2027)
        assert value["country"] == "United States" and value["country_code"] == "US" and value["count"] == 3
    assert value["next"]["name"] == "Lincoln's Birthday"  # the first on or after 1 February
    regional = value["holidays"][1]
    assert regional["nationwide"] is False and regional["regions"] == ["US-CA", "US-CT", "US-IL", "US-NY"]
    assert "Nager.Date" in value["source"] and "moved by a government" in value["basis"]
    assert everyday.holidays("us")["year"] == 2027  # the current year by default


def test_holidays_say_plainly_what_is_not_covered():
    explore = Explore({"AvailableCountries": COUNTRIES, "PublicHolidays/2030/DE": __import__("json").JSONDecodeError})
    everyday = Everyday(explore, today=_today)
    with pytest.raises(ValueError, match="no public holiday list for India.*India is not one of them"):
        everyday.holidays("India")
    with pytest.raises(ValueError, match="no public holiday list for Atlantis"):
        everyday.holidays("Atlantis")
    with pytest.raises(ValueError, match="1975 to 2075"):
        everyday.holidays("DE", 1900)


def test_air_quality_in_words_with_the_next_twelve_hours():
    explore = Explore({"air-quality-api.open-meteo.com": DELHI})
    value = Everyday(explore).air("delhi")
    assert value["place"] == "Delhi, India" and value["us_aqi"] == 196 and value["us_category"] == "unhealthy"
    assert value["european_aqi"] == 116 and value["european_category"] == "extremely poor"
    assert value["pollutants"]["pm2_5"] == {"value": 179.3, "unit": "μg/m³"}
    ahead = value["next_12_hours"]
    assert ahead["worst"] == {"time": "2026-12-21T01:00", "us_aqi": 210, "category": "very unhealthy"}
    assert ahead["best"] == {"time": "2026-12-21T09:00", "us_aqi": 98, "category": "moderate"}
    assert "not a reading from a street sensor" in value["basis"] and "CC BY 4.0" in value["source"]
    url = explore.asked[0]
    assert "latitude=28.610" in url and "us_aqi" in url and "timezone=auto" in url


def test_index_bands_follow_the_published_breakpoints():
    assert [band(value, US_BANDS) for value in (0, 50, 51, 100, 101, 150, 151, 200, 201, 300, 301)] == [
        "good", "good", "moderate", "moderate", "unhealthy for sensitive groups", "unhealthy for sensitive groups",
        "unhealthy", "unhealthy", "very unhealthy", "very unhealthy", "hazardous"]
    assert [band(value, EU_BANDS) for value in (10, 30, 50, 70, 90, 120)] == [
        "good", "fair", "moderate", "poor", "very poor", "extremely poor"]
    assert band(None, US_BANDS) == ""


def test_a_compound_by_name_and_a_name_pubchem_does_not_know():
    explore = Explore({"compound/name/caffeine/": CAFFEINE, "compound/name/unobtainium/": NotFoundAnswer})
    everyday = Everyday(explore)
    value = everyday.compound("caffeine")
    assert value["formula"] == "C8H10N4O2" and value["molecular_weight_g_per_mol"] == pytest.approx(194.19)
    assert value["iupac_name"] == "1,3,7-trimethylpurine-2,6-dione" and value["cid"] == 2519
    assert value["url"] == "https://pubchem.ncbi.nlm.nih.gov/compound/2519" and "public domain" in value["source"]
    with pytest.raises(ValueError, match="PubChem has no compound called 'unobtainium'"):
        everyday.compound("unobtainium")
    with pytest.raises(ValueError, match="Name a chemical compound"):
        everyday.compound("x" * 121)
    spaced = Explore({"sodium%20chloride": CAFFEINE})
    Everyday(spaced).compound("sodium chloride")
    assert "/compound/name/sodium%20chloride/property/" in spaced.asked[0]  # the name is encoded in the address


def test_robots_refusals_name_the_source_and_the_owner_s_choice():
    explore = Explore({"AvailableCountries": RobotsDisallowed, "air-quality": RobotsDisallowed, "pubchem": RobotsDisallowed})
    everyday = Everyday(explore)
    for call, source in ((lambda: everyday.holidays("US"), "Nager.Date"), (lambda: everyday.air("delhi"), "Open-Meteo Air Quality"),
                         (lambda: everyday.compound("caffeine"), "PubChem")):
        with pytest.raises(ValueError) as refused:
            call()
        assert str(refused.value) == CLOSED.format(source=source)
        assert "Skip robots.txt for my own requests" in str(refused.value)


def test_the_tools_run_through_the_registry_as_the_owner_asks(tmp_path):
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    registry = ToolRegistry(PermissionManager({"default": "ALLOW"}, tmp_path))
    explore = Explore({"AvailableCountries": COUNTRIES, "PublicHolidays/2027/US": US_2027,
                       "air-quality-api.open-meteo.com": DELHI, "compound/name/caffeine/": CAFFEINE})
    register_everyday_tools(registry, Everyday(explore, today=_today))
    for name in ("public_holidays", "air_quality", "chemical_compound"):
        assert registry.get(name).permission == "public_api_get"
    assert registry.execute("public_holidays", {"country": "US", "year": 2027}).output["count"] == 3
    assert registry.execute("air_quality", {"place": "delhi"}).output["us_category"] == "unhealthy"
    assert registry.execute("chemical_compound", {"name": "caffeine"}).output["formula"] == "C8H10N4O2"
    refused = registry.execute("public_holidays", {"country": "US", "year": 1900})
    assert not refused.success  # the schema's year bounds
