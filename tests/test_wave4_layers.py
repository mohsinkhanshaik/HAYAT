"""Fourth gods-eye-view wave (2026-12-19): JTWC cyclones, aurora chances, tide times, airport weather, more transit."""
import io
import json
import math
import os
import zipfile
from datetime import UTC, datetime, timedelta

import pytest

from app.intelligence import jtwc
from app.intelligence.aurora import Aurora, g_scale, kp_needed, magnetic_latitude
from app.intelligence.aviation_weather import AviationWeather, category as flight_category, ceiling, weather_words
from app.intelligence.cyclones import TropicalCyclones
from app.intelligence.explore import EXPLORE_TOOLS, WAVE4_TOOLS, explore_report, explore_request
from app.intelligence.tides import Tides, align
from app.intelligence.transit import BY_KEY, FEEDS, WorldTransit
from tests.test_world_layers import feed_message, vehicle_entity

PLACES = {"here": (42.3601, -71.0589), "boston": (42.3601, -71.0589), "manila": (14.5995, 120.9842),
          "guam": (13.4443, 144.7937), "tromsø": (69.6492, 18.9553), "edinburgh": (55.9533, -3.1883),
          "hobart": (-42.8821, 147.3272), "london": (51.5074, -0.1278), "denver": (39.7392, -104.9903),
          "paris": (48.8566, 2.3522)}


def resolve(name):
    latitude, longitude = PLACES[name.lower()]
    return {"name": name.title(), "latitude": latitude, "longitude": longitude, "country_code": ""}


class FakeExplore:
    """The parts of Explore the new modules use: JSON documents and other files, both matched by URL prefix."""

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
        for prefix, value in self.documents.items():
            if url.startswith(prefix):
                return value(url) if callable(value) else value
        raise ValueError(f"unexpected {url}")

    def fetch(self, url, max_bytes, accept):
        self.fetched.append(url)
        for prefix, content in self.files.items():
            if url.startswith(prefix):
                if isinstance(content, Exception):
                    raise content
                data = content(url) if callable(content) else content
                return type("R", (), {"content": data.encode() if isinstance(data, str) else data})()
        raise ValueError("Client error '404 Not Found' for url " + url)


# ------------------------------------------------------------------ JTWC
NOW = datetime(2026, 12, 20, 4, 0, tzinfo=UTC)
# A western North Pacific typhoon in JTWC's JMV 3.0 form (the layout of JTWC's own warnings; values made up here).
TCW = """WTPN31 PGTW 200300
WARNING    ATCG MIL 30W NWP 261220012500
2026122000 30W HANSA      012  02 285 12 SATL 020
T000 143N 1302E 115 R064 035 NE QD 030 SE QD 025 SW QD 030 NW QD
T012 146N 1281E 120 R064 035 NE QD 030 SE QD 025 SW QD 030 NW QD
T024 149N 1262E 110
T048 152N 1223E 085
T072 157N 1188E 060
AMP
SUBJ:  TYPHOON 30W (HANSA) WARNING NR 012
1. TYPHOON 30W (HANSA) WARNING NR 012
   02 ACTIVE TROPICAL CYCLONES IN NORTHWESTPAC
    ---
   WARNING POSITION:
   200000Z --- NEAR 14.3N 130.2E
   MAX SUSTAINED WINDS - 115 KT, GUSTS 140 KT
    ---
   FORECASTS:
   12 HRS, VALID AT:
   201200Z --- 14.6N 128.1E
   MAX SUSTAINED WINDS - 120 KT, GUSTS 145 KT
    ---
   24 HRS, VALID AT:
   210000Z --- 14.9N 126.2E
   MAX SUSTAINED WINDS - 110 KT, GUSTS 135 KT
    ---
REMARKS:
200300Z POSITION NEAR 14.4N 129.7E.
20DEC26. TYPHOON 30W (HANSA), LOCATED APPROXIMATELY 480 NM EAST OF MANILA, HAS TRACKED WESTWARD AT 12 KNOTS OVER THE
PAST SIX HOURS. MINIMUM CENTRAL PRESSURE AT 200000Z IS 935 MB. NEXT WARNINGS AT 200900Z, 201500Z, 202100Z AND 210300Z.
//
NNNN
"""
# The 34-knot danger swath: a box over the Philippine Sea that reaches Manila, as JTWC's KML draws it.
KML = """<?xml version="1.0"?><kml><Document><name>TYPHOON 30W (HANSA) WARNING NR 012</name>
<Placemark><name>34 knot Danger Swath</name><Polygon><outerBoundaryIs><LinearRing><coordinates>
131.5,12.0 120.0,12.5 120.0,17.0 131.5,16.5 131.5,12.0</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>
<Placemark><name>Forecast Track</name><LineString><coordinates>130.2,14.3 118.8,15.7</coordinates></LineString></Placemark>
</Document></kml>"""
# JTWC's significant tropical weather advisory for the Pacific as published on 2026-12-19 (shortened).
ABPW = """ABPW10 PGTW 190600
MSGID/GENADMIN/JOINT TYPHOON WRNCEN PEARL HARBOR HI//
RMKS/
1. WESTERN NORTH PACIFIC AREA (180 TO MALAY PENINSULA):
   A. TROPICAL CYCLONE SUMMARY: NONE.
2. SOUTH PACIFIC AREA (WEST COAST OF SOUTH AMERICA TO 135 EAST):
   B. TROPICAL DISTURBANCE SUMMARY:
      (1) THE AREA OF CONVECTION (INVEST 94P) PREVIOUSLY LOCATED NEAR
6.4S 152.8W IS NOW LOCATED NEAR 8.7S 150.9W, APPROXIMATELY 478 NM NORTH-
NORTHEAST OF BORA BORA. THE POTENTIAL FOR THE DEVELOPMENT OF A SIGNIFICANT
TROPICAL CYCLONE WITHIN THE NEXT 24 HOURS IS LOW.
      (2) NO OTHER SUSPECT AREAS.
   C. SUBTROPICAL SYSTEM SUMMARY: NONE.//
NNNN
"""
NONE_ACTIVE = ("<?xml version='1.0'?><rss version='2.0'><channel><item><title>No Active Tropical Warnings in the Northwest "
               "Pacific, North Indian Ocean, Central Pacific, Eastern Pacific, or Southern Hemisphere</title></item></channel></rss>")


def feed(prefixes):
    links = "".join(f"<li><a href='{jtwc.PRODUCTS}/{prefix}web.txt'>TC Warning Text</a></li>"
                    f"<li><a href='{jtwc.PRODUCTS}/{prefix}.tcw'>JMV 3.0 Data</a></li>" for prefix in prefixes)
    return ("<?xml version='1.0'?><rss version='2.0'><channel><item><guid>NWPAC-NIO-WARNINGS</guid><description><![CDATA["
            + (links or "No Current Tropical Cyclone Warnings.") + "]]></description></item></channel></rss>")


def kmz(kml=KML):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("wp3026.kml", kml)
    return buffer.getvalue()


def jtwc_files(prefixes=("wp3026",), tcw=TCW, overlay=None):
    files = {jtwc.RSS: feed(prefixes), f"{jtwc.PRODUCTS}/abpwweb.txt": ABPW, f"{jtwc.PRODUCTS}/abioweb.txt": "ABIO10 PGTW\n(1) NO OTHER SUSPECT AREAS.\n"}
    for prefix in prefixes:
        files[f"{jtwc.PRODUCTS}/{prefix}.tcw"] = tcw
        files[f"{jtwc.PRODUCTS}/{prefix}.kmz"] = overlay if overlay is not None else kmz()
    return files


def test_jtwc_feed_in_both_forms():
    assert jtwc.feed_prefixes(feed(["wp3026", "sh0427", "ep1226"])) == ["wp3026", "sh0427", "ep1226"]
    assert jtwc.feed_prefixes(NONE_ACTIVE) == []  # the form served when nothing is active anywhere
    assert jtwc.feed_prefixes(feed([])) == []
    with pytest.raises(jtwc.JtwcError):
        jtwc.feed_prefixes("<html>Access Denied</html>")
    with pytest.raises(jtwc.JtwcError):
        jtwc.feed_prefixes("<rss><channel><item><title>Maintenance</title></item></channel></rss>")
    assert jtwc.storm_id("sh0427") == "sh042027"


def test_jtwc_warning_reads_position_motion_forecast_and_gusts():
    storm = jtwc.parse_warning("wp3026", TCW)
    assert (storm["name"], storm["designation"], storm["kind"], storm["advisory"]) == ("Hansa", "30W", "typhoon", "12")
    assert storm["issued"] == "2026-12-20T03:00+00:00" and storm["synoptic"] == "2026-12-20T00:00+00:00"
    assert (storm["latitude"], storm["longitude"]) == (14.4, 129.7)  # the 03Z remarks position, not hour 0
    assert storm["wind_kt"] == 115 and storm["pressure_mb"] == 935 and (storm["moving_deg"], storm["speed_kt"]) == (285, 12)
    assert [point["hours"] for point in storm["forecast"]] == [0, 12, 24, 48, 72]
    assert storm["forecast"][1] == {"hours": 12, "latitude": 14.6, "longitude": 128.1, "wind_kt": 120.0, "gust_kt": 145.0}
    assert storm["forecast"][3]["gust_kt"] is None  # the text gives gusts only for its own blocks
    assert storm["basin"] == "western North Pacific" and storm["advisory_url"].endswith("/wp3026web.txt")
    for broken in (TCW.replace("T000", "X000"), TCW.replace("SUBJ:", "XXXX:"), TCW.replace("143N 1302E", "143X 1302E")):
        with pytest.raises(jtwc.JtwcError):
            jtwc.parse_warning("wp3026", broken)


def test_jtwc_danger_swath_from_the_kmz_and_longitudes_past_the_date_line():
    overlay = jtwc.parse_kml(jtwc.kml_from_kmz(kmz()))
    assert overlay["advisory"] == "12" and overlay["danger_area"]["type"] == "Polygon"
    assert overlay["danger_area"]["coordinates"][0][0] == [131.5, 12.0]
    assert jtwc.wrap_longitude(181.5) == -178.5 and jtwc.wrap_longitude(-190.0) == 170.0 and jtwc.wrap_longitude(179.0) == 179.0
    with pytest.raises(jtwc.JtwcError):
        jtwc.kml_from_kmz(b"not a zip")
    assert jtwc.parse_kml(KML.replace("34 knot Danger Swath", "Forecast Track"))["danger_area"] is None


def test_jtwc_outlook_reads_the_invest_where_it_is_now():
    areas = jtwc.parse_outlook(ABPW, "Western and South Pacific")
    assert areas == [{"name": "Invest 94P", "region": "Western and South Pacific", "latitude": -8.7, "longitude": -150.9,
                      "chance_24_hours": "low"}]
    assert jtwc.parse_outlook("(1) NO OTHER SUSPECT AREAS.", "Indian Ocean") == []


def test_cyclone_tool_answers_for_the_western_pacific_with_jtwc():
    explore = FakeExplore({"https://www.nhc.noaa.gov/CurrentStorms.json": {"activeStorms": []},
                           "https://mapservices.weather.noaa.gov/": {"features": []}}, jtwc_files())
    cyclones = TropicalCyclones(explore)
    cyclones.jtwc.storms = (lambda original: lambda now=None: original(NOW))(cyclones.jtwc.storms)
    value = cyclones.forecast("manila")
    storm = value["storms"][0]
    assert value["count"] == 1 and storm["agency"] == "JTWC" and storm["category"] == "category 4"
    assert storm["in_danger_area"] is True and storm["has_danger_area"] and storm["closest"]["hours"] == 48  # 15.2N 122.3E
    assert storm["forecast"][2]["valid"] == "2026-12-21T00:00+00:00"
    assert value["outlook_jtwc"][0]["name"] == "Invest 94P" and value["jtwc_read"]
    report = explore_report(value)
    assert "Typhoon Hansa [30W] (category 4 equivalent): 115 kt (132 mph)" in report
    assert "JTWC warning 12, western North Pacific" in report and "Manila is INSIDE JTWC's 34-knot danger swath" in report
    assert "Areas JTWC is watching: Invest 94P" in report and "not the official regional warnings" in report
    assert cyclones.forecast(name="30W")["count"] == 1 and cyclones.forecast(name="hansa")["count"] == 1
    with pytest.raises(ValueError, match="Active now: Hansa"):
        cyclones.forecast(name="Pena")


def test_a_stale_or_unreadable_jtwc_warning_never_hides_the_others():
    files = jtwc_files(("wp3026", "sh0427"))
    files[f"{jtwc.PRODUCTS}/sh0427.tcw"] = "<html>Access Denied</html>"
    reader = jtwc.Jtwc(FakeExplore(files=files))
    found = reader.storms(NOW)
    assert [storm["name"] for storm in found["storms"]] == ["Hansa"] and "sh0427: warning not read" in found["notes"][0]
    late = reader.storms(NOW + timedelta(hours=14))  # past the 13 hours a warning is used for
    assert late["storms"] == [] and "too old to use" in late["notes"][0]
    broken = jtwc_files(("wp3026",), overlay=b"no zip")
    storm = jtwc.Jtwc(FakeExplore(files=broken)).storms(NOW)["storms"][0]
    assert storm["danger_area"] is None and storm["danger_area_status"].startswith("unavailable")
    other = jtwc_files(("wp3026",), overlay=kmz(KML.replace("WARNING NR 012", "WARNING NR 011")))
    assert jtwc.Jtwc(FakeExplore(files=other)).storms(NOW)["storms"][0]["danger_area_status"] == "for another warning"
    all_broken = jtwc_files(("wp3026",), tcw="garbage")
    with pytest.raises(jtwc.JtwcError):
        jtwc.Jtwc(FakeExplore(files=all_broken)).storms(NOW)


def test_jtwc_down_leaves_the_nhc_answer_and_says_so():
    explore = FakeExplore({"https://www.nhc.noaa.gov/CurrentStorms.json": {"activeStorms": []},
                           "https://mapservices.weather.noaa.gov/": {"features": []}},
                          {jtwc.RSS: ConnectionError("network down")})
    value = TropicalCyclones(explore).forecast()
    assert value["count"] == 0 and "jtwc" in value["unavailable"] and not value["jtwc_read"]
    assert "JTWC's warnings could not be read" in explore_report(value)


# ------------------------------------------------------------------ aurora
CLOCK = datetime(2026, 12, 19, 22, 0, tzinfo=UTC)


def ovation(bands):
    """A full 1° OVATION grid; bands = {(lat_from, lat_to): percent}, all longitudes."""
    rows = []
    for lon in range(360):
        for lat in range(-90, 91):
            rows.append([lon, lat, next((value for (low, high), value in bands.items() if low <= lat <= high), 0)])
    return {"Observation Time": "2026-12-19T21:20:00Z", "Forecast Time": "2026-12-19T22:30:00Z",
            "Data Format": "[Longitude, Latitude, Aurora]", "coordinates": rows}


KP = [{"time_tag": (CLOCK + timedelta(hours=offset)).strftime("%Y-%m-%dT%H:%M:%S"), "kp": kp,
       "observed": "observed" if offset <= 0 else "predicted", "noaa_scale": None}
      for offset, kp in ((-6, 3.0), (-3, 4.33), (0, 5.0), (3, 6.67), (6, 4.0), (30, 7.0))]


def aurora_documents(bands, kp=KP):
    return {"https://services.swpc.noaa.gov/json/ovation_aurora_latest.json": ovation(bands),
            "https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json": kp}


def test_aurora_overhead_in_tromso_and_on_the_horizon_from_edinburgh():
    documents = aurora_documents({(64, 74): 70, (60, 63): 35, (-52, -48): 35})
    tromso = Aurora(FakeExplore(documents), clock=lambda: CLOCK).forecast("tromsø")
    assert tromso["overhead_pct"] == 70 and tromso["chance"] == "good: likely overhead" and tromso["sky"] == "dark"
    assert tromso["lights"].startswith("northern") and tromso["kp_needed"] == 0
    edinburgh = Aurora(FakeExplore(documents), clock=lambda: CLOCK).forecast("edinburgh")
    assert edinburgh["overhead_pct"] == 0 and edinburgh["horizon_pct"] == 35 and 440 < edinburgh["horizon_km"] < 460  # due north
    assert edinburgh["chance"] == "possible low on the northern horizon"
    assert edinburgh["kp_now"] == 5.0 and edinburgh["kp_24h_max"] == 6.67 and edinburgh["kp_24h_scale"] == "G2 (moderate)"
    assert edinburgh["kp_3day_max"] == 7.0
    report = explore_report(edinburgh)
    assert "Aurora at Edinburgh (northern lights (aurora borealis)): possible low on the northern horizon." in report
    assert "up to 35% about" in report and "low on the northern horizon" in report and "Clouds" in report
    hobart = Aurora(FakeExplore(documents), clock=lambda: CLOCK).forecast("hobart")
    assert hobart["lights"].startswith("southern") and hobart["look"] == "south" and hobart["chance"].startswith("possible")


def test_aurora_in_daylight_says_when_it_gets_dark_and_a_missing_kp_is_named():
    documents = aurora_documents({(64, 74): 70})
    documents["https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json"] = {"error": "maintenance"}
    noon = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    value = Aurora(FakeExplore(documents), clock=lambda: noon).forecast("edinburgh")
    assert value["sky"] == "daylight" and value["dark_from"] and value["dark_from"].startswith("2026-12-19T1")
    assert value["chance"] == "very unlikely in the next hour" and value["kp_error"]
    report = explore_report(value)
    assert "cannot be seen until it is dark" in report and "Kp forecast not loaded" in report


def test_magnetic_latitude_and_kp_rule_of_thumb():
    assert 64 < magnetic_latitude(*PLACES["tromsø"]) < 69 and 50 < magnetic_latitude(*PLACES["london"]) < 56
    assert -54 < magnetic_latitude(*PLACES["hobart"]) < -48
    assert kp_needed(66.5) == 0 and kp_needed(56.25) == pytest.approx(5.0, abs=.1) and kp_needed(30) == 9
    assert g_scale(4.67) is None and g_scale(5) == "G1 (minor)" and g_scale(9) == "G5 (extreme)"


# ------------------------------------------------------------------ tides
STATIONS = {"count": 3, "stations": [
    {"id": "8443970", "name": "Boston", "state": "MA", "lat": 42.3539, "lng": -71.0503, "type": "R"},
    {"id": "8447930", "name": "Woods Hole", "state": "MA", "lat": 41.5236, "lng": -70.6711, "type": "S"},
    {"id": "9414290", "name": "San Francisco", "state": "CA", "lat": 37.8063, "lng": -122.4659, "type": "R"}]}
TIDE_NOW = datetime(2026, 12, 19, 13, 0, tzinfo=UTC)
GMT = [("2026-12-19 05:02", "0.31", "L"), ("2026-12-19 11:17", "2.916", "H"), ("2026-12-19 17:40", "0.243", "L"),
       ("2026-12-19 23:47", "2.653", "H"), ("2026-12-20 06:01", "0.402", "L"), ("2026-12-20 12:13", "2.871", "H")]
LOCAL = [("2026-12-18 17:55", "2.55", "H"), ("2026-12-18 23:40", "0.20", "L")] + [
    ((datetime.strptime(t, "%Y-%m-%d %H:%M") - timedelta(hours=5)).strftime("%Y-%m-%d %H:%M"), v, kind) for t, v, kind in GMT] + [
    ("2026-12-20 12:40", "0.33", "L")]


def tide_documents():
    def predictions(url):
        rows = GMT if "time_zone=gmt" in url else LOCAL
        return {"predictions": [{"t": t, "v": v, "type": kind} for t, v, kind in rows]}
    return {"https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations.json": STATIONS,
            "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter": predictions}


def test_tides_in_boston_line_up_local_and_utc_and_say_rising_or_falling():
    explore = FakeExplore(tide_documents())
    value = Tides(explore, clock=lambda: TIDE_NOW).times("boston", days=1)
    assert value["covered"] and value["station"]["id"] == "8443970" and value["station"]["kind"] == "reference"
    assert value["now"] == "falling" and value["last"]["type"] == "high"  # the 11:17 UTC high was the last tide
    first = value["events"][0]
    assert first == {"type": "low", "utc": "2026-12-19T17:40+00:00", "local": "2026-12-19 12:40", "in_hours": 4.7,
                     "height_m": 0.24, "height_ft": 0.8}
    assert all("application=HAYAT" in url for url in explore.asked if "datagetter" in url)
    report = explore_report(value)
    assert "Tides at Boston, MA (NOAA station 8443970" in report and "The tide is falling now" in report
    assert "Low tide 12:40 local (2026-12-19), in 4.7 h: 0.24 m (0.8 ft)" in report and "Not for navigation" in report


def test_tides_far_from_any_station_say_where_coverage_ends():
    value = Tides(FakeExplore(tide_documents()), clock=lambda: TIDE_NOW).times("paris")
    assert not value["covered"] and value["events"] == []
    assert "No NOAA tide station within 100 km of Paris" in explore_report(value)


def test_tide_lists_that_never_match_give_utc_only():
    universal = [{"t": t, "v": v, "type": kind} for t, v, kind in GMT]
    assert align(universal, [{"t": t, "v": v, "type": kind} for t, v, kind in LOCAL]) == 2
    assert align(universal, [{"t": "x", "v": "9.9", "type": "H"}]) is None and align([], universal) is None


# ------------------------------------------------------------------ airport weather
METAR_KJFK = [{"icaoId": "KJFK", "obsTime": int(datetime(2026, 12, 19, 5, 51, tzinfo=UTC).timestamp()), "temp": 4.4, "dewp": -2.2,
               "wdir": 290, "wspd": 7, "visib": "10+", "altim": 1016.7, "wxString": "-RA BR",
               "rawOb": "METAR KJFK 190551Z 29007KT 10SM -RA BR FEW080 SCT250 04/M02 A3002", "name": "New York/JF Kennedy Intl, NY, US",
               "clouds": [{"cover": "FEW", "base": 8000}, {"cover": "SCT", "base": 25000}], "fltCat": "VFR"}]
TAF_KJFK = [{"icaoId": "KJFK", "issueTime": "2026-12-19T05:28:00.000Z", "rawTAF": "TAF KJFK 190528Z 1906/2012 30010KT P6SM SCT250 ...",
             "fcsts": [
                 {"timeFrom": int(datetime(2026, 12, 19, 6, tzinfo=UTC).timestamp()), "timeTo": int(datetime(2026, 12, 19, 11, tzinfo=UTC).timestamp()),
                  "fcstChange": None, "wdir": 300, "wspd": 10, "visib": "6+", "clouds": [{"cover": "SCT", "base": 25000}]},
                 {"timeFrom": int(datetime(2026, 12, 19, 11, tzinfo=UTC).timestamp()), "timeTo": int(datetime(2026, 12, 20, tzinfo=UTC).timestamp()),
                  "fcstChange": "TEMPO", "wdir": 320, "wspd": 15, "wgst": 25, "visib": "2", "wxString": "+SHRA",
                  "clouds": [{"cover": "BKN", "base": 900}]}]}]


def airport_folder(tmp_path):
    (tmp_path / "airports.json").write_text(json.dumps([
        {"icao": "KJFK", "iata": "JFK", "name": "John F Kennedy International Airport", "city": "New York", "country": "US",
         "latitude": 40.6398, "longitude": -73.7789, "size": "large"},
        {"icao": "EGLL", "iata": "LHR", "name": "London Heathrow Airport", "city": "London", "country": "GB",
         "latitude": 51.4706, "longitude": -0.4619, "size": "large"}]), encoding="utf-8")
    return tmp_path


def awc_documents():
    return {"https://aviationweather.gov/api/data/metar": lambda url: METAR_KJFK if "KJFK" in url else [],
            "https://aviationweather.gov/api/data/taf": lambda url: TAF_KJFK if "KJFK" in url else []}


def test_airport_weather_decodes_metar_and_taf(tmp_path):
    from app.intelligence import airports
    airports._tables.clear()
    now = datetime(2026, 12, 19, 6, 25, tzinfo=UTC)
    weather = AviationWeather(FakeExplore(awc_documents()), airport_folder(tmp_path), clock=lambda: now)
    value = weather.report("JFK")
    metar, taf = value["metar"], value["taf"]
    assert value["airport"]["icao"] == "KJFK" and metar["age_minutes"] == 34 and metar["category"] == "VFR"
    assert metar["wind"] == "290° (W) at 7 kt" and metar["weather"] == "light rain, mist" and metar["altimeter_inhg"] == 30.02
    assert [period["category"] for period in taf["periods"]] == ["VFR", "IFR"] and taf["worst"] == "IFR"
    assert taf["periods"][1]["change"] == "temporarily" and taf["periods"][1]["weather"] == "heavy showers rain"
    report = explore_report(value)
    assert "Weather at KJFK/JFK (John F Kennedy International Airport)" in report and "34 min ago: VFR." in report
    assert "temporarily" in report and "worst ahead: IFR" in report and "Not an official weather briefing." in report


def test_airport_weather_finds_airports_by_name_and_says_when_none_reports(tmp_path):
    from app.intelligence import airports
    airports._tables.clear()
    weather = AviationWeather(FakeExplore(awc_documents()), airport_folder(tmp_path))
    assert weather._airport("Heathrow airport")["icao"] == "EGLL" and weather._airport("kjfk")["icao"] == "KJFK"
    assert weather._airport("ZZZZ")["icao"] == "ZZZZ"  # an ICAO code HAYAT's table lacks is still asked for
    with pytest.raises(ValueError, match="No current METAR or TAF for EGLL"):
        weather.report("London Heathrow")
    with pytest.raises(ValueError, match="No airport called"):
        weather.report("Atlantis International")


def test_flight_categories_and_ceilings():
    assert ceiling([{"cover": "FEW", "base": 800}, {"cover": "BKN", "base": 2500}, {"cover": "OVC", "base": 1200}]) == 1200
    assert ceiling([{"cover": "SCT", "base": 300}], vertical=200) == 200 and ceiling([]) is None
    assert [flight_category(c, v) for c, v in ((None, 10), (2500, 10), (800, 10), (400, 10), (5000, 4), (None, .5), (None, None))] \
        == ["VFR", "MVFR", "IFR", "LIFR", "MVFR", "LIFR", None]
    assert weather_words("TSRA +SN VCFG") == "thunderstorm rain, heavy snow, nearby fog"


# ------------------------------------------------------------------ transit
def test_fourth_wave_transit_feeds_are_open_and_km_per_hour_feeds_are_converted():
    added = {"translink_cairns", "zditm_szczecin", "ztm_gdansk", "tbm_bordeaux", "astuce_rouen", "mistral_toulon", "lia_le_havre",
             "filbleu_tours", "tam_montpellier", "halifax", "sendai_bus", "manyosen", "toyama_tram", "mybas_johor", "mybas_kota_bharu"}
    assert added <= set(BY_KEY) and len(FEEDS) == len(BY_KEY) == 30
    # robots.txt disallows these three feeds (checked live on 2026-12-19): HAYAT does not read them
    assert not {"pid_praha", "bc_victoria", "grt_ion"} & set(BY_KEY)
    assert all(feed.url.startswith("https://") and feed.license and feed.attribution for feed in FEEDS)
    assert {feed.key for feed in FEEDS if feed.speed_unit == "km/h"} == {"mistral_toulon", "tam_montpellier"}
    now = [1_800_000_030.0]
    content = feed_message(vehicle_entity("12", 43.12, 5.94, route="1", speed=36.0), stamp=1_800_000_030)
    world = WorldTransit(lambda url, headers: content, clock=lambda: now[0])
    assert world.snapshot(BY_KEY["mistral_toulon"])["vehicles"][0]["speed_kmh"] == 36.0  # sent as km/h, shown as km/h
    assert world.snapshot(BY_KEY["tbm_bordeaux"])["vehicles"][0]["speed_kmh"] == 129.6  # sent as m/s: 36 m/s is 129.6 km/h
    assert {feed.key for feed in world.feeds_near(44.8378, -0.5792, 3)} == {"tbm_bordeaux"}


# ------------------------------------------------------------------ routing
@pytest.mark.parametrize("text,tool,arguments", [
    ("Can I see the northern lights in Tromsø tonight?", "aurora_forecast", {"place": "Tromsø"}),
    ("Will there be an aurora tonight?", "aurora_forecast", {"place": "here"}),
    ("aurora forecast for Edinburgh", "aurora_forecast", {"place": "Edinburgh"}),
    ("What are the chances of seeing the aurora borealis from Reykjavik?", "aurora_forecast", {"place": "Reykjavik"}),
    ("Is the aurora visible in Fairbanks right now?", "aurora_forecast", {"place": "Fairbanks"}),
    ("northern lights tonight", "aurora_forecast", {"place": "here"}),
    ("When is high tide in Boston?", "tide_times", {"place": "Boston"}),
    ("When is the next low tide at Woods Hole tomorrow?", "tide_times", {"place": "Woods Hole"}),
    ("tide times for San Diego", "tide_times", {"place": "San Diego"}),
    ("Is the tide coming in at Cape May?", "tide_times", {"place": "Cape May"}),
    ("METAR for KJFK", "airport_weather", {"airport": "KJFK"}),
    ("What's the TAF for Heathrow?", "airport_weather", {"airport": "Heathrow"}),
    ("What's the weather at Denver airport?", "airport_weather", {"airport": "Denver airport"}),
    ("weather at EGLL", "airport_weather", {"airport": "EGLL"}),
    ("Is KDEN IFR right now?", "airport_weather", {"airport": "KDEN"}),
    ("airport weather at Dubai", "airport_weather", {"airport": "Dubai"}),
    ("Where is the typhoon heading?", "tropical_cyclones", {}),
    ("Will the typhoon hit Manila?", "tropical_cyclones", {"place": "Manila"}),
    ("Is a typhoon forming?", "tropical_cyclones", {}),
])
def test_everyday_phrasings_route_to_the_wave4_tools(text, tool, arguments):
    assert explore_request(text) == {"tool": tool, "arguments": arguments}


@pytest.mark.parametrize("text", ["What is the aurora borealis?", "how do tides work", "Why are there two high tides a day?",
                                  "weather in London", "what's the weather at home", "aurora", "What causes the northern lights?",
                                  "What is a METAR?", "tell me about typhoons"])
def test_questions_about_things_are_not_wave4_lookups(text):
    found = explore_request(text)
    assert found is None or found["tool"] not in WAVE4_TOOLS + ("tropical_cyclones",)


def test_the_wave4_phrasings_reach_the_tools_through_the_whole_router():
    from app.intelligence.tools import direct_plan
    names = ["aurora_forecast", "tide_times", "airport_weather", "tropical_cyclones", "intelligence_around", "intelligence_refresh",
             "intelligence_events", "intelligence_deep_look", "weather_map", "satellite_pass"]
    for text, tool in (("Can I see the northern lights in Tromsø tonight?", "aurora_forecast"),
                       ("When is high tide in Boston?", "tide_times"), ("METAR for KJFK", "airport_weather"),
                       ("What's the weather at Denver airport?", "airport_weather"),
                       ("Where is the typhoon heading?", "tropical_cyclones")):
        assert direct_plan(text, names)["tool"] == tool, text
    assert set(WAVE4_TOOLS) <= set(EXPLORE_TOOLS)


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
    assert isinstance(explore.aurora, Aurora) and isinstance(explore.tides, Tides) and isinstance(explore.aviation_weather, AviationWeather)
    assert set(WAVE4_TOOLS) <= set(registry.names) and all(registry.names[name][2] == "public_web_read" for name in WAVE4_TOOLS)
    tools = {tool for capability in CATALOG for tool in capability.tools}
    assert set(WAVE4_TOOLS) <= tools
    area = next(capability for capability in CATALOG if capability.key == "public_intelligence")
    assert "typhoons" in area.summary and "METAR and TAF" in area.how


# ------------------------------------------------------------------ live (opt-in): HAYAT_LIVE_WAVE4=1
@pytest.mark.skipif(os.environ.get("HAYAT_LIVE_WAVE4") != "1", reason="opt-in live check of the wave-4 sources")
def test_live_wave4_sources(tmp_path):
    from app.intelligence.explore import Explore
    from app.research.fetcher import PublicFetcher
    fetcher = PublicFetcher("HAYAT-Explore/1.0", timeout=40, delay=.35)
    explore = Explore(fetcher, tmp_path / "explore", resolve)
    aurora = Aurora(explore).forecast("tromsø")
    print("\nLIVE aurora", aurora["overhead_pct"], aurora["horizon_pct"], aurora.get("kp_now"), aurora.get("kp_24h_max"), aurora["sky"])
    assert 0 <= aurora["overhead_pct"] <= 100 and aurora["forecast_for"] and aurora.get("kp_error") is None
    cyclones = TropicalCyclones(explore).forecast("guam")
    print("LIVE cyclones", cyclones["count"], [(s["name"], s.get("agency")) for s in cyclones["storms"]], cyclones["unavailable"],
          cyclones["jtwc_notes"], [a["name"] for a in cyclones["outlook_jtwc"]])
    assert cyclones["jtwc_read"]
    layer = TropicalCyclones(explore).map_layer()  # the atlas layer, from the same reads
    print("LIVE storms layer", layer["count"], [(s["name"], s["area_kind"], len(s["forecast"])) for s in layer["storms"]],
          len(layer["outlook"]), len(layer["outlook_jtwc"]))
    assert layer["count"] == cyclones["count"]
    cells = Aurora(explore).cells(50, -30, 85, 40)
    print("LIVE aurora layer", cells["count"], cells["cells"][:2], cells["forecast_for"])
    assert cells["forecast_for"] and all(0 <= row["percent"] <= 100 for row in cells["cells"])
    tides = Tides(explore).times("boston")
    print("LIVE tides", tides["station"]["name"], [(e["type"], e["local"], e["height_m"]) for e in tides["events"]])
    assert tides["covered"] and len(tides["events"]) >= 2 and tides["events"][0]["local"]
    weather = AviationWeather(explore).report("KJFK")
    print("LIVE airport", weather["metar"]["raw"] if weather["metar"] else None, (weather["taf"] or {}).get("worst"))
    assert weather["metar"] and weather["metar"]["category"]
    world = WorldTransit(lambda url, headers: bytes(fetcher.fetch(url, 8 * 1024 * 1024, None, headers).content))
    for key in ("translink_cairns", "zditm_szczecin", "ztm_gdansk", "tbm_bordeaux", "astuce_rouen", "mistral_toulon", "lia_le_havre",
                "filbleu_tours", "tam_montpellier", "halifax", "sendai_bus", "manyosen", "toyama_tram", "mybas_johor", "mybas_kota_bharu"):
        try:
            vehicles = world.snapshot(BY_KEY[key])["vehicles"]
            print("LIVE transit", key, len(vehicles), "vehicles")
        except Exception as exc:
            print("LIVE transit", key, "FAILED", type(exc).__name__, str(exc)[:160])
    assert math.isfinite(len(world.health))


# ------------------------------------------------------------------ the atlas: storms and aurora layers
def test_the_atlas_draws_storm_areas_and_aurora_cells():
    import urllib.request
    from pathlib import Path
    from types import SimpleNamespace
    from app.intelligence.map_server import IntelligenceMapServer
    from app.intelligence.view import ATLAS_LAYERS

    explore = FakeExplore({"https://www.nhc.noaa.gov/CurrentStorms.json": {"activeStorms": []},
                           "https://mapservices.weather.noaa.gov/": {"features": []},
                           **aurora_documents({(64, 74): 70, (60, 63): 35})}, jtwc_files())
    cyclones = TropicalCyclones(explore)
    cyclones.jtwc.storms = (lambda original: lambda now=None: original(NOW))(cyclones.jtwc.storms)
    explore.cyclones, explore.aurora = cyclones, Aurora(explore, clock=lambda: CLOCK)
    # The layer carries each agency's own shape; the tool's answer stays as it was, without shapes.
    layer = cyclones.map_layer()
    storm = layer["storms"][0]
    assert storm["agency"] == "JTWC" and storm["area_kind"] == "34-knot danger swath"
    assert storm["area"]["type"] in {"Polygon", "MultiPolygon"} and len(storm["forecast"]) >= 3
    assert layer["outlook_jtwc"][0]["name"] == "Invest 94P"
    assert "area" not in cyclones.forecast("manila")["storms"][0]
    # Aurora cells inside the bounds only, the strongest first; a view across the date line wraps.
    cells = explore.aurora.cells(55, -10, 80, 30)
    assert cells["count"] and all(55 - 1 <= row["latitude"] <= 80 + 1 and -11 <= row["longitude"] <= 31 for row in cells["cells"])
    assert cells["cells"][0]["percent"] == 70 and cells["forecast_for"] == "2026-12-19T22:30:00Z"
    wrapped = explore.aurora.cells(60, 170, 75, -170)
    assert wrapped["count"] and all(row["longitude"] >= 169 or row["longitude"] <= -169 for row in wrapped["cells"])
    with pytest.raises(ValueError, match="bounds"):
        explore.aurora.cells(80, 0, 10, 10)
    server = IntelligenceMapServer(SimpleNamespace(explore=explore))
    try:
        with urllib.request.urlopen(server.url + "storms", timeout=10) as response:
            assert json.loads(response.read())["storms"][0]["name"] == "Hansa"
        with urllib.request.urlopen(server.url + "aurora?s=55&w=-10&n=80&e=30", timeout=10) as response:
            assert json.loads(response.read())["cells"][0]["percent"] == 70
    finally:
        server.close()
    root = Path(__file__).parents[1] / "app/assets/intelligence-map"
    page, script = (root / "index.html").read_text(encoding="utf-8"), (root / "map.js").read_text(encoding="utf-8")
    assert 'id="storms"' in page and 'id="aurora"' in page and {"storms", "aurora"} <= set(ATLAS_LAYERS)
    assert "json('storms'" in script and "json('aurora?'" in script and "'storms', 'aurora'" in script


# ------------------------------------------------------------------ through the registry, as HAYAT calls them
def test_the_new_tools_run_through_the_tool_registry(tmp_path):
    from app.intelligence import airports
    from app.intelligence.aurora import register_aurora_tools
    from app.intelligence.aviation_weather import register_aviation_weather_tools
    from app.intelligence.tides import register_tide_tools
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    airports._tables.clear()
    registry = ToolRegistry(PermissionManager({"default": "ALLOW"}, tmp_path))
    register_aurora_tools(registry, Aurora(FakeExplore(aurora_documents({(64, 74): 70})), clock=lambda: CLOCK))
    register_tide_tools(registry, Tides(FakeExplore(tide_documents()), clock=lambda: TIDE_NOW))
    weather_now = datetime(2026, 12, 19, 6, 25, tzinfo=UTC)
    register_aviation_weather_tools(registry, AviationWeather(FakeExplore(awc_documents()), airport_folder(tmp_path),
                                                              clock=lambda: weather_now))
    aurora = registry.execute("aurora_forecast", {"place": "tromsø"})
    tides = registry.execute("tide_times", {"place": "boston"})
    airport = registry.execute("airport_weather", {"airport": "JFK"})
    assert aurora.success and aurora.output["overhead_pct"] == 70, aurora.error
    assert tides.success and tides.output["station"]["id"] == "8443970", tides.error
    assert airport.success and airport.output["metar"]["category"] == "VFR", airport.error
