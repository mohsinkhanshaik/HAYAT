"""Fifth gods-eye-view wave (2026-12-19): European seas, German water levels and gamma dose rates, tectonic plates,
power plants, the rocks under a place, travel reach, USGS river cameras and credited aircraft photos."""
import json
import os
import urllib.request
from types import SimpleNamespace

import pytest

from app.intelligence import geology, plates, power_plants, radiation, reach, seas, waterways
from app.intelligence.explore import EXPLORE_FIRST, EXPLORE_TOOLS, WAVE5_TOOLS, derived, explore_request

PLACES = {"here": (52.52, 13.405), "aberdeen": (57.1497, -2.0943), "cologne": (50.9375, 6.9603), "munich": (48.1351, 11.582),
          "tokyo": (35.6762, 139.6503), "leipzig": (51.3397, 12.3731), "edinburgh": (55.9533, -3.1883), "berlin": (52.52, 13.405),
          "honolulu": (21.3069, -157.8583), "potsdam": (52.3906, 13.0645), "france": (46.6, 2.4), "reykjavik": (64.1466, -21.9426),
          "kiel": (54.3233, 10.1228), "brest": (48.3904, -4.4861)}


def resolve(name):
    latitude, longitude = PLACES[name.lower()]
    return {"name": name.title(), "latitude": latitude, "longitude": longitude, "country_code": ""}


class FakeExplore:
    """The parts of Explore the new modules use: JSON documents and raw files, matched by URL prefix or substring."""

    def __init__(self, documents=None, files=None, folder=None):
        self.documents, self.files, self.asked, self.fetched = documents or {}, files or {}, [], []
        self.fetcher = self
        if folder is not None:
            self.folder = folder

    def _place(self, place):
        found = resolve(place)
        return {"name": found["name"], "latitude": found["latitude"], "longitude": found["longitude"], "country_code": ""}

    def _json(self, key, url, ttl, max_bytes=0, disk=False):
        self.asked.append(url)
        for needle, value in self.documents.items():
            if needle in url:
                if isinstance(value, Exception):
                    raise value
                return value(url) if callable(value) else value
        raise ValueError(f"unexpected {url}")

    def fetch(self, url, max_bytes, accept, headers=None):
        self.fetched.append((url, headers))
        for needle, content in self.files.items():
            if needle in url:
                data = content(url) if callable(content) else content
                return SimpleNamespace(content=data.encode() if isinstance(data, str) else data)
        raise ValueError("Client error '404 Not Found' for url " + url)


def point(lon, lat, **props):
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": props}


def collection(*features):
    return {"type": "FeatureCollection", "features": list(features)}


# ------------------------------------------------------------------ EMODnet: European seas
def sea_documents():
    return {
        "emodnet%3Awindfarms&": collection(point(-1.98, 57.18, name="ABERDEEN OFFSHORE WIND FARM", country="United Kingdom",
                                                 n_turbines=11, power_mw=93.2, status="Production", year="2018", type_inst="Grounded"),
                                           point(1.9, 54.0, name="Far Away Field", country="United Kingdom", power_mw=500, status="Planned")),
        "emodnet%3Aplatforms&": collection(point(-1.85, 57.3, name="CRUDEN BAY TANKS", country="United Kingdom",
                                                 current_status="Operational", category="Terminal", function="Cruden bay tanks",
                                                 operator=None, primary_production="Oil", water_depth=None)),
        "emodnet%3Aheritageshipwrecks&": collection(point(-2.05, 57.12, name="SS EXAMPLE", country="United Kingdom", sink_yr="1916",
                                                          obj_type="Steamship", depth_info="12-15", statutory="Protected wreck",
                                                          source_inf="Historic England", sink_context="The captain and two crew drowned")),
        "emodnet%3Amunitions&": collection(point(-2.0, 57.2, munition_type="Conventional", description="Mine. Neutralised. Blasted",
                                                 thedate="2022"),
                                           point(-2.0, 57.21, munition_type="Unknown", description="Unknown description", thedate="2019")),
    }


def test_offshore_sites_near_a_place_by_kind_with_their_credits():
    explore = FakeExplore(sea_documents())
    value = seas.EuropeanSeas(explore).around("aberdeen", 50)
    groups = {group["kind"]: group for group in value["groups"]}
    assert value["covered"] and set(groups) == set(seas.KINDS)
    farm = groups["wind_farms"]["items"][0]
    assert groups["wind_farms"]["count"] == 1 and farm["name"] == "Aberdeen Offshore Wind Farm" and farm["power_mw"] == 93.2
    # A function that only repeats the name is not shown as the installation's kind.
    platform = seas.label(groups["platforms"]["items"][0])
    assert platform.startswith("Cruden Bay Tanks · terminal · operational") and platform.lower().count("cruden bay tanks") == 1
    wreck = groups["wrecks"]["items"][0]
    # Wreck accounts can name people: only the vessel's own facts are kept.
    assert wreck["vessel"] == "Steamship" and wreck["sunk"] == "1916" and "captain" not in json.dumps(wreck).lower()
    assert [row["description"] for row in groups["munitions"]["items"]] == ["Mine. Neutralised. Blasted", ""]
    lines = seas.report_lines(value)
    assert any("Aberdeen Offshore Wind Farm" in line and "93.2 MW" in line and "11 turbines" in line for line in lines)
    assert any("CETMAR" in line and "CC BY 4.0" in line for line in lines) and "Not for navigation" in lines[-1]
    one = seas.EuropeanSeas(explore).around("aberdeen", 50, kind="wrecks")
    assert [group["kind"] for group in one["groups"]] == ["wrecks"]
    with pytest.raises(ValueError, match="wind_farms"):
        seas.EuropeanSeas(explore).around("aberdeen", kind="pipelines")


def test_offshore_sites_outside_europe_and_a_layer_that_cannot_be_read():
    documents = sea_documents()
    documents["emodnet%3Amunitions&"] = ValueError("HTTP 503")
    explore = FakeExplore(documents)
    far = seas.EuropeanSeas(explore).around("honolulu", 100)
    assert not far["covered"] and "European seas only" in seas.report_lines(far)[0]
    near = seas.EuropeanSeas(explore).around("aberdeen", 50)
    assert near["unavailable"] == ["dumped munitions sites (ValueError)"]
    assert any(line.startswith("Not read now: dumped munitions") for line in seas.report_lines(near))
    layer = seas.EuropeanSeas(explore).layer(56, -3, 58, 0)
    assert layer["in_view"] == {"wind_farms": 1, "platforms": 1, "wrecks": 1} and layer["count"] == 3
    assert {item["kind"] for item in layer["items"]} == {"wind_farms", "platforms", "wrecks"}
    with pytest.raises(ValueError, match="upside down"):
        seas.EuropeanSeas(explore).layer(58, -3, 56, 0)


# ------------------------------------------------------------------ PEGELONLINE: German water levels
def station(uuid, name, water, lat, lon, value, km=None, unit="cm", zero=35.0, zero_unit="m. ü. NHN", state="normal", extra=()):
    series = [{"shortname": "W", "unit": unit, "currentMeasurement": {"timestamp": "2026-12-19T16:45:00+01:00", "value": value,
                                                                      "stateMnwMhw": state, "stateNswHsw": "unknown"},
               "gaugeZero": {"unit": zero_unit, "value": zero}}]
    series += [{"shortname": key, "unit": "", "currentMeasurement": {"value": reading}} for key, reading in extra]
    return {"uuid": uuid, "number": "1", "longname": name, "km": km, "agency": "DUISBURG", "latitude": lat, "longitude": lon,
            "water": {"shortname": water[:8], "longname": water}, "timeseries": series}


UUID = "a6ee8177-107b-47dd-bcfd-30960ccc6e9c"


def pegel_documents():
    stations = [station(UUID, "KÖLN", "RHEIN", 50.937, 6.963, 262.0, km=688.0, zero=35.04, extra=(("Q", 1640.0), ("WT", 5.5))),
                station("b6ee8177-107b-47dd-bcfd-30960ccc6e9c", "BONN", "RHEIN", 50.736, 7.106, 251.0, km=654.8),
                station("c6ee8177-107b-47dd-bcfd-30960ccc6e9c", "DUISBURG-MEIDERICH SCHLEUSE OW", "RHEIN-HERNE-KANAL", 51.46, 6.78,
                        24.93, km=0.9, unit="m+NN", zero=None, zero_unit=None),
                station("d6ee8177-107b-47dd-bcfd-30960ccc6e9c", "POTSDAM", "POTSDAMER HAVEL", 52.40, 13.07, 97.0, km=26.6),
                station("e6ee8177-107b-47dd-bcfd-30960ccc6e9c", "ZERBEN OP", "ELBE-HAVEL-KANAL", 52.33, 12.07, 305.0, km=344.7),
                station("f6ee8177-107b-47dd-bcfd-30960ccc6e9c", "DRESDEN", "ELBE", 51.054, 13.739, 120.0, km=55.6, state="low"),
                {"uuid": "x", "longname": "NO POSITION", "water": {"longname": "RHEIN"}, "timeseries": []}]
    measurements = [{"timestamp": "2026-12-19T13:45:00+01:00", "value": 271.0}, {"timestamp": "2026-12-19T16:45:00+01:00", "value": 262.0}]
    return {"stations.json": stations, "/W/measurements.json": measurements}


def test_water_levels_near_a_place_on_a_river_with_trend_and_state():
    explore = FakeExplore(pegel_documents())
    value = waterways.Waterways(explore).levels("cologne", "Rhine")
    first = value["gauges"][0]
    assert value["river"] == "Rhein" and first["name"] == "Köln" and first["level_cm"] == 262.0
    assert first["above_sea_m"] == 37.66 and first["discharge_m3s"] == 1640.0 and first["water_temperature_c"] == 5.5
    assert first["trend"] == {"change_cm": -9.0, "hours": 3.0, "direction": "falling"}
    # A canal named after the Rhine is not the Rhine.
    assert all(item["water"] == "Rhein" for item in value["gauges"])
    lines = waterways.report_lines(value)
    assert "Köln, Rhein km 688" in lines[1] and "falling 9 cm in 3 h" in lines[1] and "flow 1640 m³/s" in lines[1]
    assert "between mean low and mean high water" in lines[1] and "not water depth" in lines[-1]
    nearby = waterways.Waterways(explore).levels("cologne", radius_km=80)
    lock = next(item for item in nearby["gauges"] if "Schleuse" in item["name"])
    assert lock["name"] == "Duisburg-Meiderich Schleuse OW" and lock["level_cm"] is None and lock["above_sea_m"] == 24.93
    assert "surface 24.93 m above sea level" in waterways.gauge_line(lock)


def test_water_levels_in_the_united_states_come_from_usgs_gauges():
    class Live:
        def __init__(self):
            self.asked = []

        def gauges(self, lat, lon, radius_km):
            self.asked.append((lat, lon, radius_km))
            return [{"site": "SACRAMENTO R A I STREET BRIDGE", "gauge_height_ft": 12.4, "discharge_cfs": 8130.0,
                     "observed_at": "2026-12-19T08:15:00.000-08:00", "distance_km": 1.2}]

    explore = FakeExplore(pegel_documents())
    explore.live = Live()
    explore._place = lambda place: {"name": "Sacramento", "latitude": 38.58, "longitude": -121.49, "country_code": "US"}
    value = waterways.Waterways(explore).levels("sacramento")
    lines = waterways.report_lines(value)
    assert explore.live.asked == [(38.58, -121.49, 40.0)] and not value["gauges"]
    assert lines[0] == "USGS river gauges near Sacramento (PEGELONLINE covers Germany only):"
    assert lines[1] == "• SACRAMENTO R A I STREET BRIDGE · 12.4 ft · flow 8,130 cfs · at 08:15 · 1.2 km away"
    # Outside Germany and the United States, the reply says where to look instead.
    elsewhere = waterways.report_lines(waterways.Waterways(FakeExplore(pegel_documents())).levels("honolulu"))
    assert "ask me to search for that country's own gauges" in elsewhere[-1]


def test_water_levels_along_a_river_and_rivers_outside_the_network():
    explore = FakeExplore(pegel_documents())
    elbe = waterways.Waterways(explore).levels("", "elbe")
    assert [item["name"] for item in elbe["gauges"]] == ["Dresden"] and elbe["gauges"][0]["state"] == "below mean low water"
    havel = waterways.Waterways(explore).levels("potsdam", "the Havel river")
    assert [item["name"] for item in havel["gauges"]] == ["Potsdam"]
    assert waterways.report_lines(waterways.Waterways(explore).levels("", "Lippe"))[0].startswith("PEGELONLINE has no gauge on the Lippe")
    with pytest.raises(ValueError, match="not one of Germany's federal waterways"):
        waterways.Waterways(explore).levels("cologne", "Thames")
    far = waterways.Waterways(explore).levels("honolulu")
    assert not far["gauges"] and not far["covered"] and "federal waterways only" in " ".join(waterways.report_lines(far))
    assert waterways.trend([{"timestamp": "2026-12-19T10:00:00+01:00", "value": 100}, {"timestamp": "2026-12-19T13:00:00+01:00", "value": 101}])["direction"] == "steady"
    assert waterways.river_key("Kiel Canal") == "NORD-OSTSEE-KANAL" and waterways.river_key("Donau") == "DONAU"


# ------------------------------------------------------------------ BfS ODL: gamma dose rates
def odl_documents():
    def probe(name, kenn, lat, lon, value, status=1):
        return point(lon, lat, id="DEZ" + kenn[-4:], kenn=kenn, name=name, site_status=status,
                     site_status_text="in Betrieb" if status == 1 else "defekt", height_above_sea=515, value=value,
                     value_cosmic=0.049, value_terrestrial=round(value - 0.049, 3), end_measure="2026-12-19T15:00:00Z",
                     validated=1)
    latest = collection(probe("München-Neuhausen", "091620001", 48.16, 11.53, 0.113), probe("Hamburg", "020000001", 53.55, 9.99, 0.080),
                        probe("Berlin", "110000001", 52.52, 13.40, 0.090), probe("Feldberg", "083150001", 47.87, 8.0, 0.160),
                        probe("Broken", "091620009", 48.20, 11.60, 0.500, status=2))
    week = collection(*[point(11.53, 48.16, value=0.100 + hour / 1000) for hour in range(24)])
    return {"odlinfo_odl_1h_latest": latest, "viewparams=kenn:091620001": week}


def test_gamma_dose_rate_near_munich_with_its_week_and_germany_now():
    value = radiation.Radiation(FakeExplore(odl_documents())).dose_rate("munich", 50)
    first = value["stations"][0]
    # A probe out of operation is listed after the working ones.
    assert first["name"] == "München-Neuhausen" and value["stations"][-1]["status"] == "defekt"
    assert first["week"] == {"hours": 24, "median_usv_h": 0.112, "low_usv_h": 0.1, "high_usv_h": 0.123}
    assert first["mSv_per_year"] == 0.99 and first["percentile"] == 50
    assert value["germany"] == {"stations": 4, "median_usv_h": 0.102, "low_usv_h": 0.08, "high_usv_h": 0.16}
    lines = radiation.report_lines(value)
    assert "0.113 µSv/h" in lines[1] and "ground 0.064 + cosmic 0.049" in lines[1]
    assert any("past week (24 hours): 0.100 to 0.123" in line for line in lines)
    assert any("about 0.99 mSv" in line and "external gamma radiation only" in line for line in lines)
    assert "dl-de/by-2-0" in lines[-1] and "Rain or snow" in lines[-1]


def test_gamma_dose_rate_outside_germany_names_the_nearest_probe():
    value = radiation.Radiation(FakeExplore(odl_documents())).dose_rate("reykjavik", 50)
    lines = radiation.report_lines(value)
    assert not value["stations"] and value["nearest"]["name"] == "Hamburg"
    assert lines[0] == "No BfS gamma probe within 50 km of Reykjavik." and lines[-1].startswith("The BfS network measures in Germany only.")
    assert "ask me to search for that country's own monitoring network" in lines[-1]


# ------------------------------------------------------------------ PB2002: tectonic plates
def square(code, name, west, south, east, north):
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    return {"type": "Feature", "properties": {"Code": code, "PlateName": name}, "geometry": {"type": "Polygon", "coordinates": [ring]}}


def steps_file():
    def step(lon1, lat1, lon2, lat2, kind, bound, speed, opening, sideways):
        return {"type": "Feature", "properties": {"STARTLONG": lon1, "STARTLAT": lat1, "FINALLONG": lon2, "FINALLAT": lat2,
                                                  "STEPCLASS": kind, "PLATEBOUND": bound, "VELOCITYLE": speed,
                                                  "VELOCITYDI": opening, "VELOCITYRI": sideways},
                "geometry": {"type": "LineString", "coordinates": [[lon1, lat1], [lon2, lat2]]}}
    return json.dumps(collection(step(10.0, 0.0, 10.0, 1.0, "OSR", "AA-BB", 20.0, 19.0, 3.0),
                                 step(10.0, 1.0, 10.0, 2.0, "OSR", "AA-BB", 20.0, 19.0, 3.0),
                                 step(20.0, 0.0, 20.0, 2.0, "SUB", "BB\\CC", 70.0, -65.0, 20.0),
                                 step(179.5, 5.0, -179.5, 5.2, "OTF", "AA-CC", 5.0, 0.0, -5.0),
                                 {"type": "Feature", "properties": {"STEPCLASS": "SUB"}, "geometry": None}))


def plate_explore(folder=None):
    plates_doc = collection(square("AA", "Alpha", 0, -10, 10, 10), square("BB", "Beta", 10, -10, 20, 10))
    orogens = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"Name": "Test Belt"},
                                                          "geometry": {"type": "Polygon", "coordinates": [[[8, 0], [9, 0], [9, 1], [8, 1], [8, 0]]]}}]}
    return FakeExplore({"PB2002_plates": plates_doc, "PB2002_orogens": orogens}, {"PB2002_steps": steps_file()}, folder=folder)


def test_plate_at_a_point_and_the_nearest_boundaries_in_words(monkeypatch):
    PLACES["test point"] = (0.5, 8.5)
    try:
        value = plates.TectonicPlates(plate_explore()).at("test point")
    finally:
        PLACES.pop("test point")
    assert value["plate"] == {"code": "AA", "name": "Alpha"} and value["orogen"] == "Test Belt"
    first, second = value["boundaries"][:2]
    assert first["kind"] == "oceanic spreading ridge" and first["plates"] == ["Alpha", "Beta"] and first["type"] == "divergent"
    assert 160 < first["distance_km"] < 170 and first["direction"] == "E"
    assert first["motion"] == "moving 20 mm a year relative to each other: 19 mm a year apart, 3 mm a year sideways (right-lateral)"
    assert second["kind"] == "subduction zone" and second["plates"] == ["Beta", "CC"] and "65 mm a year together" in second["motion"]
    lines = plates.report_lines(value)
    assert lines[0].startswith("Test Point is on the Alpha plate, inside the Test Belt deforming zone")
    assert "an oceanic spreading ridge between Alpha and Beta" in lines[1] and "smaller faults" in lines[-2]
    assert "ODC-By 1.0" in lines[-1]


def test_plate_lines_for_the_atlas_join_steps_and_split_at_the_date_line(tmp_path):
    explore = plate_explore(tmp_path)
    layer = plates.TectonicPlates(explore).layer()
    ridge = next(line for line in layer["lines"] if line["kind"] == "OSR")
    assert ridge["points"] == [[10.0, 0.0], [10.0, 1.0], [10.0, 2.0]] and layer["names"]["BB"] == "Beta"
    crossing = next(line for line in layer["lines"] if line["kind"] == "OTF")
    assert crossing["points"] == [[179.5, 5.0], [180.5, 5.2]]
    # The 10 MB steps file is read once and kept only in its condensed form.
    plates.TectonicPlates(explore).layer()
    assert [url for url, _headers in explore.fetched].count(plates.STEPS) == 1
    assert (tmp_path / "cache" / "pb2002-steps.json").exists()
    again = plate_explore(tmp_path)
    plates.TectonicPlates(again).layer()
    assert again.fetched == []


# ------------------------------------------------------------------ WRI: power plants
HEADER = ("country,country_long,name,gppd_idnr,capacity_mw,latitude,longitude,primary_fuel,other_fuel1,other_fuel2,other_fuel3,"
          "commissioning_year,owner,source,url,geolocation_source,wepp_id,year_of_capacity_data,generation_gwh_2013,"
          "generation_gwh_2014,generation_gwh_2015,generation_gwh_2016,generation_gwh_2017,generation_gwh_2018,generation_gwh_2019,"
          "generation_data_source,estimated_generation_gwh_2013,estimated_generation_gwh_2014,estimated_generation_gwh_2015,"
          "estimated_generation_gwh_2016,estimated_generation_gwh_2017,estimated_generation_note_2013,estimated_generation_note_2014,"
          "estimated_generation_note_2015,estimated_generation_note_2016,estimated_generation_note_2017")


def plant_row(iso, country, name, megawatts, lat, lon, fuel, year="", owner="", reported="", estimated=""):
    cells = [iso, country, name, "X1", str(megawatts), str(lat), str(lon), fuel, "", "", "", str(year), owner, "S", "", "", "", "",
             "", "", "", "", reported, "", "", "", "", "", "", "", estimated, "", "", "", "", ""]
    return ",".join(cells)


def power_csv():
    rows = [plant_row("DEU", "Germany", "Lippendorf power station", 875, 51.18, 12.37, "Coal", 2000, "Vattenfall", reported="11912"),
            plant_row("DEU", "Germany", "Leipzig Solar", 50, 51.30, 12.40, "Solar", 2010, estimated="48.5"),
            plant_row("FRA", "France", "GRAVELINES", 5460, 51.01, 2.13, "Nuclear", reported="31471"),
            plant_row("FRA", "France", "PALUEL", 5320, 49.86, 0.63, "Nuclear"),
            plant_row("FRA", "France", "Small hydro", 10, 45.0, 6.0, "Hydro"),
            plant_row("PRK", "North Korea", "Pyongyang", 500, 39.0, 125.7, "Coal"),
            plant_row("KOR", "South Korea", "Kori", 6000, 35.32, 129.29, "Nuclear")]
    rows += [plant_row("BRA", "Brazil", f"Filler {index}", 1, -10.0, -50.0, "Solar") for index in range(1000)]
    return HEADER + "\n" + "\n".join(rows) + "\n"


def test_power_plants_near_a_place_in_a_country_and_by_fuel():
    explore = FakeExplore(files={"global_power_plant_database.csv": power_csv()})
    finder = power_plants.PowerPlants(explore)
    near = finder.find("leipzig", radius_km=50)
    assert [item["name"] for item in near["plants"]] == ["Lippendorf power station", "Leipzig Solar"]
    assert near["count"] == 2 and near["capacity_mw"] == 925.0 and near["mix"][0] == {"fuel": "Coal", "capacity_mw": 875.0, "plants": 1}
    assert near["plants"][0]["generation_gwh"] == 11912.0 and not near["plants"][0]["generation_estimated"]
    assert near["plants"][1]["generation_estimated"] and near["plants"][1]["generation_year"] == 2017
    lines = power_plants.report_lines(near)
    assert lines[0] == "2 power plants within 50 km of Leipzig, 925 MW in all (WRI, 2021):"
    assert "By fuel: coal 875 MW, solar 50 MW." == lines[1] and "about 48 GWh in 2017 (WRI estimate)" in lines[3]
    assert "stopped updating this database in early 2022" in lines[-2]
    # A place that is a whole country searches the country, not 100 km around its centre.
    nuclear = finder.find("France", fuel="nuclear power")
    assert nuclear["country"] == "France" and [item["name"] for item in nuclear["plants"]] == ["GRAVELINES", "PALUEL"]
    with pytest.raises(ValueError, match="could be North Korea, South Korea"):
        finder.find(country="Korea")
    with pytest.raises(ValueError, match="not one of the database's fuels"):
        finder.find("leipzig", fuel="unobtainium")
    assert power_plants.fuel_name("natural gas") == "Gas" and power_plants.fuel_name("hydroelectric") == "Hydro"
    layer = finder.layer(49, 0, 52, 3)
    assert [item["name"] for item in layer["items"]] == ["GRAVELINES", "PALUEL"] and layer["in_view"] == 2
    assert finder.layer(49, 0, 52, 3, fuel="hydro")["items"] == []
    assert len(explore.fetched) == 1  # the table is read once and condensed


def test_a_request_that_cannot_be_answered_downloads_nothing():
    """power_plants and water_levels check what was asked before reading their sources (2026-12-19): an empty or
    impossible request used to download WRI's 12 MB table, or PEGELONLINE's 790 gauges, and only then refuse."""
    explore = FakeExplore(files={"global_power_plant_database.csv": power_csv()})
    with pytest.raises(ValueError, match="Name a place or a country"):
        power_plants.PowerPlants(explore).find()
    with pytest.raises(ValueError, match="not one of the database's fuels"):
        power_plants.PowerPlants(explore).find("leipzig", fuel="unobtainium")
    assert explore.fetched == []
    water = FakeExplore(pegel_documents())
    with pytest.raises(ValueError, match="Name a place or one of the federal waterways"):
        waterways.Waterways(water).levels()
    with pytest.raises(ValueError, match="not one of Germany's federal waterways"):
        waterways.Waterways(water).levels("cologne", "Thames")
    assert water.asked == []


# ------------------------------------------------------------------ Macrostrat: the rocks under a place
MACROSTRAT = {"success": {"v": 2, "license": "CC-BY 4.0", "data": [
    {"map_id": 1, "source_id": 154, "name": "Crystalline metamorphic rocks", "lith": "metamorphic", "descrip": "", "comments": "",
     "t_int_name": "Cambrian", "b_int_name": "Proterozoic", "t_age": 485.4, "b_age": 2500, "best_int_name": None, "scale": "tiny"},
    {"map_id": 2, "source_id": 7, "name": "Arthur's Seat Volcanic Formation", "lith": "basalt, tuff",
     "descrip": "Lavas and tuffs of an extinct volcano.", "t_int_name": "Visean", "b_int_name": "Visean", "t_age": 330.9,
     "b_age": 346.7, "best_int_name": "Visean", "scale": "large"},
    {"map_id": 3, "source_id": 9, "name": "Glacial till", "lith": "till", "t_age": 0, "b_age": 0.0117, "t_int_name": "Holocene",
     "b_int_name": "Pleistocene", "best_int_name": None, "scale": "small"}],
    "refs": {"7": "British Geological Survey, 1:50k bedrock", "9": "Quaternary map", "154": "World geology"}}}


def test_geology_reports_the_most_detailed_map_first():
    value = geology.Geology(FakeExplore({"macrostrat.org/api/v2/geologic_units/map": MACROSTRAT})).at("edinburgh")
    assert [unit["scale"] for unit in value["units"]] == ["large", "small", "tiny"]
    first = value["units"][0]
    assert first["age"] == "347 to 331 million years old" and first["map"] == "British Geological Survey, 1:50k bedrock"
    assert value["units"][1]["period"] == "Pleistocene to Holocene" and value["units"][1]["age"] == "younger than 11.7 thousand years"
    lines = geology.report_lines(value)
    assert lines[0] == ("Under Edinburgh (Macrostrat, large-scale map): Arthur's Seat Volcanic Formation (basalt, tuff); Visean, "
                        "347 to 331 million years old.")
    assert lines[1] == "Lavas and tuffs of an extinct volcano." and "Not a site survey" in lines[-2]
    empty = geology.Geology(FakeExplore({"macrostrat.org": {"success": {"data": [], "refs": {}}}})).at("honolulu")
    assert geology.report_lines(empty) == ["Macrostrat has no geologic map unit at Honolulu: open ocean, or not yet mapped there."]
    with pytest.raises(ValueError, match="Macrostrat did not answer: bad point"):
        geology.Geology(FakeExplore({"macrostrat.org": {"error": {"message": "bad point"}}})).at("honolulu")
    assert geology.years(2.5, 2.5) == "about 2.5 million years old" and geology.years(None, None) == ""


# ------------------------------------------------------------------ Valhalla: travel reach
def isochrone(lat=52.52, lon=13.405, half=0.0045):
    ring = [[lon - half * 1.64, lat - half], [lon + half * 1.64, lat - half], [lon + half * 1.64, lat + half],
            [lon - half * 1.64, lat + half], [lon - half * 1.64, lat - half]]
    return {"features": [{"type": "Feature", "properties": {"contour": 15, "metric": "time"},
                          "geometry": {"type": "Polygon", "coordinates": [ring]}}], "type": "FeatureCollection"}


def test_travel_reach_area_farthest_point_and_directions():
    explore = FakeExplore({"valhalla1.openstreetmap.de/isochrone": isochrone()})
    value = reach.Reach(explore).area("berlin", 15, "walking")
    assert value["mode"] == "walk" and value["minutes"] == 15 and 0.95 < value["area_km2"] < 1.05
    assert 0.6 < value["farthest_km"] < 0.75 and set(value["by_direction"]) == {"NE", "SE", "SW", "NW"}
    url = explore.asked[0]
    assert url.startswith(reach.ISOCHRONE) and "%22costing%22%3A%22pedestrian%22" in url and "%22time%22%3A15" in url
    lines = reach.report_lines(value)
    assert lines[0].startswith("In 15 minutes you can walk about") and "fixthemap" in lines[-1] and "FOSSGIS" in lines[-1]
    with pytest.raises(ValueError, match="foot, by bike or by car"):
        reach.Reach(explore).area("berlin", 15, "teleport")
    with pytest.raises(ValueError, match="1 to 60 minutes"):
        reach.Reach(explore).area("berlin", 90, "car")
    with pytest.raises(ValueError, match="off the road and path network"):
        reach.Reach(FakeExplore({"valhalla": {"features": []}})).area("berlin", 15, "bike")


def test_routing_hosts_are_spaced_a_second_apart():
    from app.research.access_routes import host_delay
    assert host_delay("valhalla1.openstreetmap.de") == 1.0 and host_delay("routing.openstreetmap.de") == 1.0


# ------------------------------------------------------------------ the shared download cache
def test_a_derived_download_is_read_once_kept_condensed_and_reused_from_disk(tmp_path):
    calls = []
    explore = FakeExplore(files={"big.csv": lambda url: calls.append(url) or "a,b\n1,2\n"}, folder=tmp_path)
    build = lambda content: {"rows": content.decode().count("\n")}
    assert derived(explore, "test-big", "https://example.org/big.csv", 3600, 1024, None, build) == {"rows": 2}
    assert derived(explore, "test-big", "https://example.org/big.csv", 3600, 1024, None, build) == {"rows": 2}
    assert len(calls) == 1 and json.loads((tmp_path / "cache" / "test-big.json").read_text()) == {"rows": 2}
    other = FakeExplore(files={"big.csv": lambda url: calls.append(url) or "x\n"}, folder=tmp_path)
    assert derived(other, "test-big", "https://example.org/big.csv", 3600, 1024, None, build) == {"rows": 2} and len(calls) == 1


# ------------------------------------------------------------------ USGS HIVIS river cameras
HIVIS = [{"camId": "IL_Lick_Creek_near_Woodside", "nwisId": "05576100", "camName": "Lick Creek near Woodside",
          "camDesc": "Lick Creek near Woodside, IL", "lat": "39.71553889", "lng": "-89.7024444", "stateAbrv": "IL",
          "newestImageDT": "2099-12-19T15:45:24.000Z", "hideCam": False},
         {"camId": "NM_EAGLE_LAKE_(SOUTH_12)", "camName": "Eagle Lake", "lat": "36.1", "lng": "-105.2", "stateAbrv": "NM",
          "newestImageDT": "2026-01-01T00:00:00.000Z"},
         {"camId": "HIDDEN_ONE", "lat": "40", "lng": "-90", "hideCam": True},
         {"camId": "../etc", "lat": "40", "lng": "-90"}]


def test_usgs_river_cameras_join_the_camera_network():
    from app.intelligence import providers
    from app.intelligence.feeds import BY_KEY, OPEN_CAMERA_FEEDS
    feed = BY_KEY["cameras_usgs_rivers"]
    assert feed in OPEN_CAMERA_FEEDS and providers.open_network(feed.key)
    items = providers.open_camera_items(feed, HIVIS)
    cameras = [camera for item in items if (camera := providers.open_camera(feed, item))]
    assert len(cameras) == 2  # the hidden camera and the bad id are left out
    lick, eagle = cameras[0]["details"], cameras[1]["details"]
    assert cameras[0]["title"] == "Lick Creek near Woodside" and cameras[0]["latitude"] == pytest.approx(39.71553889)
    assert lick["image_url"] == ("https://usgs-nims-images.s3.amazonaws.com/720/IL_Lick_Creek_near_Woodside/"
                                 "IL_Lick_Creek_near_Woodside_newest.jpg")
    assert lick["available"] and lick["streamgage"] == "05576100" and lick["state"] == "IL" and lick["refresh_seconds"] == 900
    assert lick["view"] == "Lick Creek near Woodside, IL" and lick["provider"] == "U.S. Geological Survey (HIVIS)"
    assert eagle["image_url"].endswith("/NM_EAGLE_LAKE_(SOUTH_12)_newest.jpg") and not eagle["available"]
    for bad in ("https://usgs-nims-images.s3.amazonaws.com/720/A/B_newest.jpg",
                "https://example.org/720/A/A_newest.jpg", "https://usgs-nims-images.s3.amazonaws.com/720/A/A_newest.jpg?x=1"):
        assert providers.camera_url(bad, feed.key) == ""


# ------------------------------------------------------------------ Planespotters photos
def photo_explore(photos):
    from app.intelligence.explore import Explore
    explore = Explore.__new__(Explore)
    explore.fetcher = FakeExplore(files={"api.planespotters.net/pub/photos/": json.dumps({"photos": photos})})
    return explore


def test_aircraft_photos_need_the_owners_research_contact(monkeypatch):
    from app.research import access_routes
    good = {"thumbnail_large": {"src": "https://t.plnspttrs.net/12345/1234567_abc_280.jpg"},
            "link": "https://www.planespotters.net/photo/1234567/a6-eua", "photographer": "A. Spotter"}
    monkeypatch.setattr(access_routes, "research_user_agent", lambda base: base)
    explore = photo_explore([good])
    assert "research contact" in explore.aircraft_photo("896450")["unavailable"] and explore.fetcher.fetched == []
    monkeypatch.setattr(access_routes, "research_user_agent", lambda base: base.split(" ")[0] + " (+https://example.org/contact)")
    explore = photo_explore([good])
    photo = explore.aircraft_photo("896450")
    assert photo == {"thumbnail": good["thumbnail_large"]["src"], "link": good["link"], "photographer": "A. Spotter",
                     "credit": "Planespotters.net"}
    url, headers = explore.fetcher.fetched[0]
    assert url.endswith("/hex/896450") and headers == {"User-Agent": "HAYAT-Explore/1.0 (+https://example.org/contact)"}
    foreign = dict(good, thumbnail_large={"src": "https://evil.example/x.jpg"})
    assert photo_explore([foreign]).aircraft_photo("896450") == {}
    # A bad large thumbnail falls back to the small one; a page off Planespotters is never linked.
    small = dict(foreign, thumbnail={"src": "https://t.plnspttrs.net/12345/1234567_abc_t.jpg"}, photographer="")
    assert photo_explore([small]).aircraft_photo("896450") == {"thumbnail": "https://t.plnspttrs.net/12345/1234567_abc_t.jpg",
                                                               "link": good["link"], "photographer": "", "credit": "Planespotters.net"}
    assert photo_explore([dict(good, link="https://evil.example/photo")]).aircraft_photo("896450") == {}
    from app.intelligence.explore import explore_report
    line = explore_report({"intelligence": True, "explore": "aircraft", "query": "896450", "aircraft": {"type": "A380"},
                           "source": "adsbdb", "basis": "adsbdb's records.",
                           "photo": {"thumbnail": "https://t.plnspttrs.net/x.jpg", "link": good["link"], "photographer": ""}})
    assert f"Photo: https://t.plnspttrs.net/x.jpg · Planespotters.net ({good['link']})" in line
    assert photo_explore([good]).aircraft_photo("", "A6-EUA")["link"] == good["link"]


# ------------------------------------------------------------------ chat routes and the router
@pytest.mark.parametrize("text, tool, arguments", [
    ("offshore wind farms near Aberdeen", "offshore_sites", {"place": "Aberdeen", "kind": "wind_farms"}),
    ("oil rigs off Stavanger", "offshore_sites", {"place": "Stavanger", "kind": "platforms"}),
    ("shipwrecks near Brest", "offshore_sites", {"place": "Brest", "kind": "wrecks"}),
    ("Are there any dumped munitions near Kiel?", "offshore_sites", {"place": "Kiel", "kind": "munitions"}),
    ("what is offshore near Esbjerg", "offshore_sites", {"place": "Esbjerg"}),
    ("water level of the Rhine at Cologne", "water_levels", {"river": "Rhine", "place": "Cologne"}),
    ("Elbe level Dresden", "water_levels", {"river": "Elbe", "place": "Dresden"}),
    ("How high is the Elbe in Dresden?", "water_levels", {"river": "Elbe", "place": "Dresden"}),
    ("What's the water level in Dresden?", "water_levels", {"place": "Dresden"}),
    ("Rhine water level", "water_levels", {"river": "Rhine"}),
    ("pegel Köln", "water_levels", {"place": "Köln"}),
    ("radiation levels in Munich", "radiation_levels", {"place": "Munich"}),
    ("background radiation near Berlin", "radiation_levels", {"place": "Berlin"}),
    ("Is the radiation normal in Hamburg?", "radiation_levels", {"place": "Hamburg"}),
    ("Which tectonic plate is Tokyo on?", "tectonic_plates", {"place": "Tokyo"}),
    ("which plate is Japan on", "tectonic_plates", {"place": "Japan"}),
    ("nearest plate boundary to Lisbon", "tectonic_plates", {"place": "Lisbon"}),
    ("Is Istanbul on a fault line?", "tectonic_plates", {"place": "Istanbul"}),
    ("power plants near Leipzig", "power_plants", {"place": "Leipzig"}),
    ("nuclear power plants in France", "power_plants", {"place": "France", "fuel": "nuclear"}),
    ("coal plants near Cologne", "power_plants", {"place": "Cologne", "fuel": "coal"}),
    ("wind farms near Hamburg", "power_plants", {"place": "Hamburg", "fuel": "wind"}),
    ("What rock is under Edinburgh?", "geology_at", {"place": "Edinburgh"}),
    ("the geology of the Grand Canyon", "geology_at", {"place": "the Grand Canyon"}),
    ("How far can I walk in 15 minutes from Alexanderplatz?", "travel_reach", {"place": "Alexanderplatz", "minutes": 15, "mode": "walk"}),
    ("what is within a 10 minute drive of Munich", "travel_reach", {"place": "Munich", "minutes": 10, "mode": "car"}),
    ("where can I get to in half an hour by car from Leeds", "travel_reach", {"place": "Leeds", "minutes": 30, "mode": "car"}),
    ("show me a photo of plane 896450", "aircraft_info", {"query": "896450", "photo": True}),
    ("picture of A6-EUA", "aircraft_info", {"query": "A6-EUA", "photo": True}),
])
def test_everyday_phrasings_route_to_the_wave5_tools(text, tool, arguments):
    assert explore_request(text) == {"tool": tool, "arguments": arguments}


@pytest.mark.parametrize("text", ["What is radiation?", "radiation in bananas", "radiation therapy in Munich", "which plate is microwave safe",
                                  "show me the plants in France", "What is a tectonic plate?", "bombs in Gaza", "what is a shipwreck",
                                  "how do power plants work", "how are rocks formed", "what is an isochrone",
                                  "show me a picture of the Eiffel Tower", "photo of my dog"])
def test_questions_about_things_are_not_wave5_lookups(text):
    found = explore_request(text)
    assert found is None or found["tool"] not in WAVE5_TOOLS + ("aircraft_info",)


def test_the_wave5_phrasings_reach_the_tools_through_the_whole_router():
    from app.intelligence.tools import ROUTED_NAMES, direct_plan
    names = list(ROUTED_NAMES)
    for text, tool in (("offshore wind farms near Aberdeen", "offshore_sites"), ("water level of the Rhine at Cologne", "water_levels"),
                       ("radiation levels in Munich", "radiation_levels"), ("Which tectonic plate is Tokyo on?", "tectonic_plates"),
                       ("nuclear power plants in France", "power_plants"), ("What rock is under Edinburgh?", "geology_at"),
                       ("How far can I walk in 15 minutes from Alexanderplatz?", "travel_reach")):
        assert direct_plan(text, names)["tool"] == tool, text
    assert direct_plan("Data centres near Frankfurt", names)["tool"] == "mapped_infrastructure"
    assert set(WAVE5_TOOLS) <= set(EXPLORE_TOOLS) and set(WAVE5_TOOLS) <= set(EXPLORE_FIRST)


def test_registration_and_capability_classification():
    from app.capabilities import CATALOG
    from app.intelligence.explore import register_explore_tools

    class Registry:
        def __init__(self):
            self.names = {}

        def register(self, name, description, schema, risk, category, handler):
            self.names[name] = (schema, handler, category)

    class AnyExplore(FakeExplore):
        def __getattr__(self, name):  # the older tools' handlers are not under test here
            if name.startswith("__"):
                raise AttributeError(name)
            return lambda *args, **kwargs: None

    registry, explore = Registry(), AnyExplore()
    register_explore_tools(registry, explore)
    assert isinstance(explore.seas, seas.EuropeanSeas) and isinstance(explore.reach, reach.Reach)
    assert set(WAVE5_TOOLS) <= set(registry.names) and all(registry.names[name][2] == "public_web_read" for name in WAVE5_TOOLS)
    assert "photo" in registry.names["aircraft_info"][0]["properties"]
    tools = {tool for capability in CATALOG for tool in capability.tools}
    assert set(WAVE5_TOOLS) <= tools
    area = next(capability for capability in CATALOG if capability.key == "public_intelligence")
    assert len(area.summary) <= 220 and "radiation" in area.summary and "research contact" in area.how


def test_the_new_tools_run_through_the_tool_registry(tmp_path):
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    registry = ToolRegistry(PermissionManager({"default": "ALLOW"}, tmp_path))
    documents = {**sea_documents(), **pegel_documents(), **odl_documents(), "macrostrat.org": MACROSTRAT,
                 "valhalla1.openstreetmap.de": isochrone()}
    explore = plate_explore()
    explore.documents.update(documents)
    explore.files["global_power_plant_database.csv"] = power_csv()
    seas.register_sea_tools(registry, seas.EuropeanSeas(explore))
    waterways.register_water_tools(registry, waterways.Waterways(explore))
    radiation.register_radiation_tools(registry, radiation.Radiation(explore))
    plates.register_plate_tools(registry, plates.TectonicPlates(explore))
    power_plants.register_power_tools(registry, power_plants.PowerPlants(explore))
    geology.register_geology_tools(registry, geology.Geology(explore))
    reach.register_reach_tools(registry, reach.Reach(explore))
    PLACES["plate point"] = (0.5, 8.5)
    try:
        results = {"offshore_sites": registry.execute("offshore_sites", {"place": "aberdeen", "kind": "wind_farms"}),
                   "water_levels": registry.execute("water_levels", {"place": "cologne", "river": "Rhine"}),
                   "radiation_levels": registry.execute("radiation_levels", {"place": "munich"}),
                   "tectonic_plates": registry.execute("tectonic_plates", {"place": "plate point"}),
                   "power_plants": registry.execute("power_plants", {"place": "leipzig", "radius_km": 50}),
                   "geology_at": registry.execute("geology_at", {"place": "edinburgh"}),
                   "travel_reach": registry.execute("travel_reach", {"place": "berlin", "minutes": 15, "mode": "walk"})}
    finally:
        PLACES.pop("plate point")
    for name, result in results.items():
        assert result.success, (name, result.error)
    assert results["offshore_sites"].output["groups"][0]["items"][0]["name"] == "Aberdeen Offshore Wind Farm"
    assert results["water_levels"].output["gauges"][0]["name"] == "Köln"
    assert results["radiation_levels"].output["stations"][0]["usv_h"] == 0.113
    assert results["tectonic_plates"].output["plate"]["name"] == "Alpha"
    assert results["power_plants"].output["plants"][0]["name"] == "Lippendorf power station"
    assert results["geology_at"].output["units"][0]["scale"] == "large"
    assert results["travel_reach"].output["mode"] == "walk"
    assert not registry.execute("travel_reach", {"place": "berlin", "minutes": 500}).success  # the schema's bounds hold


# ------------------------------------------------------------------ German sensors on the atlas and around a place
def test_german_gauges_and_probes_join_sensors_and_the_picture_around_a_place():
    from app.intelligence.fusion import Fusion
    from app.intelligence.live import PROVIDERS, LiveData
    pegel, odl = pegel_documents(), odl_documents()

    def get_json(url):
        if "pegelonline" in url:
            return pegel["stations.json"]
        if "odlinfo_odl_1h_latest" in url:
            return odl["odlinfo_odl_1h_latest"]
        if "sensor.community" in url:
            return []
        raise ValueError("unexpected " + url)

    live = LiveData(get_json)
    value = live.sensors(48.14, 11.58, 30)
    kinds = {item["kind"] for item in value["items"]}
    assert kinds == {"radiation probe"} and value["unavailable"] == []
    cologne = live.sensors(50.94, 6.96, 30)
    gauge = next(item for item in cologne["items"] if item["kind"] == "water gauge")
    assert gauge["label"] == "Köln (Rhein)" and gauge["reading"].startswith("water level 262 cm") and "PEGELONLINE" in gauge["source"]
    assert {"pegelonline", "bfs_odl"} <= set(PROVIDERS)
    assert live.gauges_de(50.94, 6.96, 25)[0]["source"] == "PEGELONLINE"
    line = Fusion.interpret({"name": "Cologne", "country_code": "DE"}, 16,
                            {"gauges": [{"site": "Köln (Rhein)", "level_cm": 262.0, "state": "between mean low and mean high water",
                                         "source": "PEGELONLINE"}]}, [], [])
    assert "River: Köln (Rhein) at 262 cm, between mean low and mean high water (PEGELONLINE)." in line
    notes = Fusion._coverage_notes({}, ["stations"], {"country_code": "DE"}, {})
    assert any("PEGELONLINE" in note for note in notes)


# ------------------------------------------------------------------ the atlas: earth and infrastructure layers
def test_the_atlas_draws_the_earth_and_infrastructure_layers():
    from pathlib import Path
    from app.intelligence.map_server import IntelligenceMapServer
    from app.intelligence.view import ATLAS_LAYERS

    explore = plate_explore()
    explore.documents.update({**sea_documents(), "valhalla1.openstreetmap.de": isochrone()})
    explore.files["global_power_plant_database.csv"] = power_csv()
    explore.seas, explore.plates = seas.EuropeanSeas(explore), plates.TectonicPlates(explore)
    explore.power_plants, explore.reach = power_plants.PowerPlants(explore), reach.Reach(explore)
    server = IntelligenceMapServer(SimpleNamespace(explore=explore))
    try:
        def get(path):
            with urllib.request.urlopen(server.url + path, timeout=10) as response:
                return json.loads(response.read())
        assert get("seas?s=56&w=-3&n=58&e=0")["in_view"]["wind_farms"] == 1
        assert get("plates")["names"]["AA"] == "Alpha"
        assert [item["name"] for item in get("power?s=49&w=0&n=52&e=3")["items"]] == ["GRAVELINES", "PALUEL"]
        assert get("reach?lat=52.52&lon=13.405&minutes=15&mode=walk")["minutes"] == 15
        with urllib.request.urlopen(server.url, timeout=10) as response:
            policy = response.headers["Content-Security-Policy"]
        assert "https://wms.gebco.net" in policy and "https://tiles.macrostrat.org" in policy
    finally:
        server.close()
    root = Path(__file__).parents[1] / "app/assets/intelligence-map"
    page, script = (root / "index.html").read_text(encoding="utf-8"), (root / "map.js").read_text(encoding="utf-8")
    ui = (root / "atlas-ui.js").read_text(encoding="utf-8")
    earth = ("seas", "plates", "power", "gebco", "geology", "reach")
    assert all(f'id="{layer}"' in page for layer in earth) and set(earth) <= set(ATLAS_LAYERS)
    assert 'id="reach-mode"' in page and 'id="reach-minutes"' in page
    assert "json('seas?'" in script and "json('plates'" in script and "json('power?'" in script and "json(`reach?" in script
    assert "wms.gebco.net/mapserv" in script and "tiles.macrostrat.org/carto" in script
    assert "'seas', 'plates', 'power', 'gebco', 'geology', 'reach'" in script
    assert all(f"{layer}: '" in ui for layer in earth)


# ------------------------------------------------------------------ live (opt-in): HAYAT_LIVE_WAVE5=1
@pytest.mark.skipif(os.environ.get("HAYAT_LIVE_WAVE5") != "1", reason="opt-in live check of the wave-5 sources")
def test_live_wave5_sources(tmp_path, monkeypatch):
    from app.intelligence import providers
    from app.intelligence.explore import Explore
    from app.intelligence.feeds import BY_KEY
    from app.research import access_routes
    from app.research.fetcher import PublicFetcher
    fetcher = PublicFetcher("HAYAT-Explore/1.0", timeout=40, delay=.35)
    explore = Explore(fetcher, tmp_path / "explore", resolve)
    offshore = seas.EuropeanSeas(explore).around("aberdeen", 60)
    print("\nLIVE seas", [(group["kind"], group["count"]) for group in offshore["groups"]], offshore["unavailable"])
    assert not offshore["unavailable"] and sum(group["count"] for group in offshore["groups"])
    rhine = waterways.Waterways(explore).levels("cologne", "Rhine")
    print("LIVE water", [(item["name"], item["level_cm"], item.get("trend")) for item in rhine["gauges"][:3]])
    assert rhine["gauges"] and rhine["gauges"][0]["level_cm"] is not None
    dose = radiation.Radiation(explore).dose_rate("munich")
    print("LIVE dose", [(item["name"], item["usv_h"]) for item in dose["stations"][:3]], dose["germany"], dose["stations"][0].get("week"))
    assert dose["stations"] and 0.02 < dose["stations"][0]["usv_h"] < 2 and dose["germany"]["stations"] > 1000
    plate = plates.TectonicPlates(explore).at("tokyo")
    print("LIVE plates", plate["plate"], [(item["kind"], item["distance_km"], item["plates"]) for item in plate["boundaries"]])
    assert plate["plate"] and plate["boundaries"][0]["distance_km"] < 500
    plants = power_plants.PowerPlants(explore).find("leipzig")
    print("LIVE power", plants["count"], plants["capacity_mw"], [item["name"] for item in plants["plants"][:3]])
    assert plants["count"] > 10
    rocks = geology.Geology(explore).at("edinburgh")
    print("LIVE geology", [(unit["name"], unit["scale"]) for unit in rocks["units"]])
    assert rocks["units"]
    area = reach.Reach(explore).area("berlin", 10, "walk")
    print("LIVE reach", area["area_km2"], area["farthest_km"], area["farthest_direction"])
    assert 0.2 < area["area_km2"] < 20
    feed = BY_KEY["cameras_usgs_rivers"]
    listed = json.loads(bytes(fetcher.fetch(feed.url, feed.max_bytes, {"application/json"}).content))
    cameras = [camera for item in providers.open_camera_items(feed, listed) or [] if (camera := providers.open_camera(feed, item))]
    print("LIVE HIVIS", len(listed), "listed,", len(cameras), "kept,", sum(1 for camera in cameras if camera["details"]["available"]),
          "available")
    assert len(cameras) > 500 and cameras[0]["details"]["image_url"]
    monkeypatch.setattr(access_routes, "research_user_agent", lambda base: base)
    assert "research contact" in explore.aircraft_photo("896450")["unavailable"]
    for name, url in (("GEBCO", "https://wms.gebco.net/mapserv?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&LAYERS=GEBCO_LATEST&STYLES="
                                "&CRS=EPSG:3857&BBOX=-2504688.5,4383204.9,-1252344.3,5635549.2&WIDTH=256&HEIGHT=256&FORMAT=image/png"),
                      ("Macrostrat tiles", "https://tiles.macrostrat.org/carto/5/16/11.png")):
        tile = fetcher.fetch(url, 2 * 1024 * 1024, {"image/png"})
        print("LIVE", name, len(tile.content), "bytes")
        assert bytes(tile.content).startswith(b"\x89PNG")
