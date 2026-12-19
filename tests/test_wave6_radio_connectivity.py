"""Sixth wave (2026-12-19): radio stations, U.S. licences and coverage, listening, electricity access, mapped
connectivity and network lines. Offline with fakes; no sound plays and no player process starts."""
import json
import os
import urllib.request
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.intelligence import radio, utilities
from app.intelligence.explore import EXPLORE_FIRST, EXPLORE_TOOLS, WAVE6_TOOLS, explore_request
from app.intelligence.radio_player import RadioPlayer, admitted

PLACES = {"here": (38.9072, -77.0369, "US"), "washington": (38.9072, -77.0369, "US"), "berlin": (52.52, 13.405, "DE"),
          "lahore": (31.5204, 74.3587, "PK"), "chad": (15.45, 18.73, "TD"), "honolulu": (21.3069, -157.8583, "US"),
          "new york": (40.7128, -74.006, "US")}


class Robots(Exception):
    pass


Robots.__name__ = "RobotsDisallowed"


class FakeExplore:
    def __init__(self, documents=None, files=None, folder=None):
        self.documents, self.files, self.asked, self.fetched = documents or {}, files or {}, [], []
        self.fetcher = self
        if folder is not None:
            self.folder = folder

    def _place(self, place):
        lat, lon, code = PLACES[place.lower()]
        return {"name": place.title(), "latitude": lat, "longitude": lon, "country_code": code}

    def _json(self, key, url, ttl, max_bytes=0, disk=False):
        self.asked.append(url)
        for needle, value in self.documents.items():
            if needle in url:
                if isinstance(value, Exception):
                    raise value
                return value(url) if callable(value) else value
        raise ValueError(f"unexpected {url}")

    def fetch(self, url, max_bytes, accept, headers=None):
        self.fetched.append(url)
        for needle, content in self.files.items():
            if needle in url:
                data = content(url) if callable(content) else content
                return SimpleNamespace(content=data.encode() if isinstance(data, str) else data)
        raise ValueError("Client error '404 Not Found' for url " + url)


UUID = "96062a7b-0601-11e8-ae97-52543be04c81"


def station(name, lat=None, lon=None, uuid=UUID, country="US", tags="news,talk", votes=100, ok=1, url="https://stream.example.org/live.mp3"):
    return {"stationuuid": uuid, "name": name, "url": url, "url_resolved": url, "homepage": "https://example.org",
            "country": "The United States Of America" if country == "US" else country, "countrycode": country,
            "state": "District of Columbia", "language": "english", "tags": tags, "codec": "MP3", "bitrate": 128,
            "votes": votes, "lastcheckok": ok, "geo_lat": lat, "geo_long": lon}


def fcc(call, channel=203, lat=38.89, lon=-77.13, erp=13.5, service="fm"):
    return {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": {"type": "MultiPolygon", "coordinates": []},
            "properties": {"callsign": call, "facility_id": 65399, "station_class": "B", "dom_status": "LIC", "antenna_lat": lat,
                           "antenna_lon": lon, "erp": erp, "channel": channel, "serviceType": service,
                           "contourData": [{"x": lon, "y": lat + .5, "distance": 55.7}, {"x": lon + .6, "y": lat, "distance": 52.1},
                                           {"x": lon, "y": lat - .5, "distance": 54.0}, {"x": lon - .6, "y": lat, "distance": 50.2}]}}]}


EMPTY_FCC = {"type": "FeatureCollection", "features": []}


# ------------------------------------------------------------------ radio: names, frequencies, licences, time
def test_frequencies_call_signs_and_fcc_channels():
    assert radio.frequency_in("WAMU 88.5 FM") == {"band": "FM", "mhz": 88.5, "from": "the station's name or tags"}
    assert radio.frequency_in("Hot 97", "fm 97,1") == {"band": "FM", "mhz": 97.1, "from": "the station's name or tags"}
    assert radio.frequency_in("WBAP 820 AM")["khz"] == 820 and radio.frequency_in("AM 1290 talk")["khz"] == 1290
    assert radio.frequency_in("Radio Paradise") is None and radio.frequency_in("24.7 News") is None
    assert radio.call_sign_in("WAMU 88.5") == "WAMU" and radio.call_sign_in("WTOP-FM news") == "WTOP-FM"
    assert radio.call_sign_in("Jazz FM London") == "" and radio.call_sign_in("KISS 108") == ""
    assert radio.fm_mhz(203) == 88.5 and radio.fm_mhz(278) == 103.5 and radio.fm_mhz(48) is None
    assert radio.tv_band(48) == "RF channel 48, 674-680 MHz" and radio.tv_band(7) == "RF channel 7, 174-180 MHz"


def test_local_time_comes_from_the_nearest_zone_in_the_same_country():
    moment = datetime(2026, 12, 19, 18, 0, tzinfo=UTC)
    assert radio.local_time(52.52, 13.405, "DE", moment) == {"zone": "Europe/Berlin", "time": "19:00", "day": "Sat 19 Dec",
                                                            "utc_offset": "+01:00"}
    assert radio.local_time(21.3, -157.85, "US", moment)["zone"] == "Pacific/Honolulu"
    assert radio.local_time(40.71, -74.0, "US", moment)["time"] == "13:00"
    assert radio.local_time(-0.18, -78.47, "EC", moment)["zone"] == "America/Guayaquil"  # a latitude just south of 0


def test_an_fcc_record_gives_frequency_licence_transmitter_and_coverage():
    record = radio.fcc_record(fcc("WAMU"), "fm")
    assert record["mhz"] == 88.5 and record["status"] == "licensed" and record["class"] == "B" and record["erp_kw"] == 13.5
    assert record["contour"][0] == record["contour"][-1] and len(record["contour"]) == 5 and record["reach_km"] == 55.7
    assert radio.fcc_record(EMPTY_FCC, "fm") is None
    tv = radio.fcc_record(fcc("WRC-TV", channel=48, erp=813, service="tv"), "tv")
    assert tv["band"] == "RF channel 48, 674-680 MHz" and "mhz" not in tv


def directory(stations_list):
    return {"api.radio-browser.info/json/stations/search": stations_list}


def test_stations_near_a_place_with_fcc_licences_checked_against_the_name():
    rows = [station("WAMU 88.5 FM", 38.94, -77.07), station("WAVE 104.1", 38.95, -77.05, uuid="96062a7b-0601-11e8-ae97-52543be04c82"),
            station("Far Away Radio", 40.0, -80.0, uuid="96062a7b-0601-11e8-ae97-52543be04c83"),
            station("No Position FM", None, None, uuid="96062a7b-0601-11e8-ae97-52543be04c84")]
    documents = {**directory(rows), "callsign=WAMU&serviceType=fm": fcc("WAMU"),
                 "callsign=WAVE&serviceType=fm": fcc("WAVE", channel=250), "geo.fcc.gov": EMPTY_FCC}
    value = radio.Radio(FakeExplore(documents), shuffle=lambda servers: None).stations("washington", radius_km=60)
    names = [row["name"] for row in value["stations"]]
    assert names == ["WAMU 88.5 FM", "WAVE 104.1"] and value["local_time"]["zone"] == "America/New_York"
    wamu, wave = value["stations"]
    assert wamu["fcc"]["mhz"] == 88.5 and wamu["call_sign"] == "WAMU"
    # "WAVE 104.1" only looks like a call sign: the FCC's WAVE is not on 104.1 MHz, so no licence is borrowed.
    assert "fcc" not in wave and wave["call_sign"] == ""
    lines = radio.report_lines(value)
    assert lines[0].startswith("Radio stations within 60 km of Washington (2 found; Radio Browser):")
    assert "FM 88.5 MHz (FCC channel 203)" in lines[1] and "FCC: licensed, class B, 13.5 kW" in lines[1]
    assert any(line.startswith("Local time in Washington:") for line in lines) and "play <station name>" in lines[-1]


def test_the_directory_closed_by_robots_txt_says_how_the_owner_can_open_it():
    explore = FakeExplore({"api.radio-browser.info": Robots("robots.txt disallows retrieval")})
    with pytest.raises(ValueError, match="Skip robots.txt for my own requests"):
        radio.Radio(explore, shuffle=lambda servers: None).stations("berlin")
    calls = []

    def flaky(url):
        calls.append(url)
        if url.startswith("https://de1."):
            raise ValueError("HTTP 503")
        return [station("Radio Eins", 52.5, 13.4, country="DE")]
    value = radio.Radio(FakeExplore({"api.radio-browser.info": flaky}), shuffle=lambda servers: None).stations("berlin")
    assert value["stations"][0]["name"] == "Radio Eins" and calls[0].startswith("https://de1.") and calls[1].startswith("https://de2.")


def test_find_click_and_the_station_record_by_call_sign():
    explore = FakeExplore({**directory([station("BBC Radio 4 Extra", votes=500, uuid="96062a7b-0601-11e8-ae97-52543be04c99"),
                                        station("BBC Radio 4", votes=300)]), "api.radio-browser.info/json/url/": {"ok": True},
                           "callsign=WTOP-FM&serviceType=fm": fcc("WTOP-FM", channel=278, lat=39.04, lon=-77.05, erp=44),
                           "geo.fcc.gov": EMPTY_FCC})
    finder = radio.Radio(explore, shuffle=lambda servers: None)
    assert finder.find("BBC Radio 4")["name"] == "BBC Radio 4"  # the exact name before more votes
    finder.click(UUID)
    finder.click("not-a-uuid")
    assert sum("/json/url/" in url for url in explore.asked) == 1
    value = finder.station("wtop-fm")
    assert value["mhz"] == 103.5 and value["local_time"]["zone"] == "America/New_York"
    lines = radio.report_lines(value)
    assert lines[0] == "WTOP-FM: FM 103.5 MHz (channel 278), class B, licensed (FCC)."
    assert "44 kW effective radiated power" in lines[1] and "protected service area out to about 55.7 km" in lines[1]
    with pytest.raises(ValueError, match="no AM, FM or TV station"):
        finder.station("WZZZ")


# ------------------------------------------------------------------ listening
class FakeProcess:
    def __init__(self, lines=()):
        self.stdin = SimpleNamespace(written=[], write=lambda text: self.stdin.written.append(text), flush=lambda: None)
        remaining = list(lines)
        self.stdout = SimpleNamespace(readline=lambda: remaining.pop(0) if remaining else "")
        self.waited = self.killed = False

    def wait(self, timeout=None):
        self.waited = True

    def kill(self):
        self.killed = True


def test_the_player_admits_only_public_streams_and_plays_one_at_a_time(monkeypatch):
    import app.video_player_worker as worker
    monkeypatch.setattr(worker, "native_player_available", lambda: True)
    for bad in ("file:///C:/Windows/win.ini", "https://user:secret@example.org/live", "rtsp://example.org/live", "javascript:alert(1)"):
        with pytest.raises(ValueError):
            admitted(bad)

    def private(url):
        raise ValueError("Private network addresses are blocked")
    with pytest.raises(ValueError, match="Private"):
        admitted("http://192.168.1.10:8000/stream", private)
    processes = []

    def launch():
        processes.append(FakeProcess(['{"state": "playing", "now_playing": "News at six"}\n']))
        return processes[-1]
    player = RadioPlayer(launch=launch)
    status = player.play({"name": "BBC Radio 4", "id": UUID, "stream": "https://stream.example.org/live.mp3"}, volume=55)
    assert status["station"] == "BBC Radio 4" and json.loads(processes[0].stdin.written[0]) == {"url": "https://stream.example.org/live.mp3",
                                                                                                "volume": 55}
    player.play({"name": "Jazz FM", "stream": "https://stream.example.org/jazz.aac"})
    assert processes[0].stdin.written[-1] == "stop\n" and len(processes) == 2  # the first stopped before the second
    stopped = player.stop()
    assert stopped["stopped"] == "Jazz FM" and not stopped["playing"] and player.stop()["stopped"] == ""


def test_play_and_stop_run_through_the_tool_registry(tmp_path, monkeypatch):
    import app.video_player_worker as worker
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry
    monkeypatch.setattr(worker, "native_player_available", lambda: True)
    registry = ToolRegistry(PermissionManager({"default": "ALLOW"}, tmp_path))
    explore = FakeExplore({**directory([station("BBC Radio 4")]), "api.radio-browser.info/json/url/": {"ok": True},
                           "callsign=WAMU&serviceType=fm": fcc("WAMU"), "geo.fcc.gov": EMPTY_FCC})
    player = RadioPlayer(launch=lambda: FakeProcess())
    radio.register_radio_tools(registry, radio.Radio(explore, shuffle=lambda servers: None), player)
    played = registry.execute("radio_play", {"station": "BBC Radio 4"})
    assert played.success and played.output["station"]["name"] == "BBC Radio 4", played.error
    assert radio.report_lines(played.output)[0].startswith("Playing BBC Radio 4")
    assert registry.execute("radio_stop", {}).output["stopped"] == "BBC Radio 4"
    found = registry.execute("radio_stations", {"place": "washington"})
    licence = registry.execute("radio_station", {"call_sign": "WAMU"})
    assert found.success and licence.success and licence.output["mhz"] == 88.5, (found.error, licence.error)


# ------------------------------------------------------------------ electricity and connectivity
OWID = "entity,code,year,eg_elc_accs_zs\n" + "\n".join(
    [f"Country {index},X{chr(65 + index // 26)}{chr(65 + index % 26)},2022,{index % 100}" for index in range(120)]
    + ["Chad,TCD,2021,11.3", "Chad,TCD,2022,11.7", "Germany,DEU,2022,100.0", "World,OWID_WRL,2022,91.4"])


def test_electricity_access_for_a_place_with_the_plants_nearby():
    explore = FakeExplore(files={"ourworldindata.org": OWID})
    explore.power_plants = SimpleNamespace(find=lambda place, radius_km, limit: {
        "count": 2, "capacity_mw": 120.0, "plants": [{"name": "Farcha", "capacity_mw": 100.0, "fuel": "Oil"}]})
    value = utilities.Utilities(explore).electricity("chad")
    assert value["country"] == {"entity": "Chad", "year": 2022, "percent": 11.7}
    lines = utilities.report_lines(value)
    assert lines[0] == "Electricity at Chad: 11.7 % of people in Chad had electricity at home in 2022."
    assert "Farcha (100 MW, oil)" in lines[1] and "Night lights" in lines[2] and "CC BY 4.0" in lines[-1]
    assert "DEU" in utilities.iso3_candidates("DE") and set(utilities.iso3_candidates("CD")) >= {"COD"}


OVERPASS_POINTS = {"elements": [
    {"type": "node", "lat": 52.5205, "lon": 13.4055, "tags": {"amenity": "cafe", "name": "Café Eins", "internet_access": "wlan",
                                                            "internet_access:fee": "no"}},
    {"type": "way", "center": {"lat": 52.523, "lon": 13.41}, "tags": {"man_made": "mast", "tower:type": "communication",
                                                                    "operator": "Telekom", "communication:mobile_phone": "yes"}},
    {"type": "node", "lat": 52.518, "lon": 13.40, "tags": {"power": "substation", "name": "Umspannwerk Mitte"}},
    {"type": "node", "lat": 52.519, "lon": 13.40, "tags": {"amenity": "bench"}}]}


def test_connectivity_lists_mapped_hotspots_masts_and_substations_and_says_it_is_not_coverage():
    calls = []

    def first_down(url):
        calls.append(url)
        if "kumi" in url:
            return "<html>runtime error</html>"  # an error page is not data
        return OVERPASS_POINTS
    explore = FakeExplore({"/api/interpreter": first_down})
    value = utilities.Utilities(explore).connectivity("berlin", 2)
    assert [row["name"] for row in value["wifi"]] == ["Café Eins"] and value["wifi"][0]["fee"] == "no"
    assert value["masts"][0]["operator"] == "Telekom" and value["substations"][0]["name"] == "Umspannwerk Mitte"
    assert "kumi" in calls[0] and "private.coffee" in calls[1]
    lines = utilities.report_lines(value)
    assert "Wi-Fi hotspots: 1" in lines[1] and "not coverage" in lines[-1]
    down = utilities.Utilities(FakeExplore({"/api/interpreter": ValueError("HTTP 504")})).connectivity("berlin")
    assert "No public OpenStreetMap query server answered" in down["unavailable"]
    assert "No public OpenStreetMap query server answered" in utilities.report_lines(down)[1]


def test_network_lines_at_sea_and_on_land():
    sea = {"features": [{"type": "Feature", "geometry": {"type": "MultiLineString", "coordinates": [[[5.9, 43.0], [6.5, 42.6], [8.7, 41.9]]]},
                         "properties": {"name": "CC5", "status": "1"}}]}
    explore = FakeExplore({"emodnet%3Asigcables": sea, "ows.emodnet-humanactivities.eu": {"features": []},
                           "/api/interpreter": {"elements": [{"type": "way", "tags": {"power": "line", "voltage": "380000", "operator": "50Hertz"},
                                                              "geometry": [{"lat": 52.5, "lon": 13.3}, {"lat": 52.51, "lon": 13.35}]},
                                                             {"type": "way", "tags": {"highway": "residential"},
                                                              "geometry": [{"lat": 52.5, "lon": 13.3}, {"lat": 52.6, "lon": 13.4}]}]}})
    found = utilities.Utilities(explore).sea_lines(41, 4, 44, 10)
    assert found["count"] == 1 and found["lines"][0] == {"kind": "telecom", "name": "CC5", "status": "1",
                                                         "points": [[5.9, 43.0], [6.5, 42.6], [8.7, 41.9]]}
    land = utilities.Utilities(explore).lines_around(52.5, 13.3, 3)
    assert land["count"] == 1 and land["lines"][0]["voltage"] == "380000" and land["lines"][0]["kind"] == "power"
    assert len(utilities.thin([[index, index] for index in range(1000)], 100)) == 101


# ------------------------------------------------------------------ chat routes and the catalog
@pytest.mark.parametrize("text, tool, arguments", [
    ("radio stations near Lahore", "radio_stations", {"place": "Lahore"}),
    ("what radio stations are there in Chicago", "radio_stations", {"place": "Chicago"}),
    ("FM stations in Dallas", "radio_stations", {"place": "Dallas"}),
    ("radio stations called Jazz FM", "radio_stations", {"query": "Jazz FM"}),
    ("what is the frequency of WAMU", "radio_station", {"call_sign": "WAMU"}),
    ("what channel is WRC-TV", "radio_station", {"call_sign": "WRC-TV"}),
    ("KQED coverage", "radio_station", {"call_sign": "KQED"}),
    ("play BBC Radio 4", "radio_play", {"station": "BBC Radio 4"}),
    ("tune in to Radio Paradise", "radio_play", {"station": "Radio Paradise"}),
    ("stop the radio", "radio_stop", {}),
    ("is there electricity in Chad", "electricity_access", {"place": "Chad"}),
    ("free wifi near Alexanderplatz", "connectivity_near", {"place": "Alexanderplatz"}),
    ("is there mobile signal in Skye", "connectivity_near", {"place": "Skye"}),
])
def test_everyday_phrasings_route_to_the_wave6_tools(text, tool, arguments):
    assert explore_request(text) == {"tool": tool, "arguments": arguments}


@pytest.mark.parametrize("text", ["play live camera in Delaware", "play the second one", "play despacito", "listen to me",
                                  "what is radio", "how does wifi work", "stop", "WAMU", "play the radio", "stations in Dallas"])
def test_other_requests_are_not_wave6_lookups(text):
    found = explore_request(text)
    assert found is None or found["tool"] not in WAVE6_TOOLS


def test_the_wave6_phrasings_reach_the_tools_and_the_catalog_names_them():
    from app.capabilities import CATALOG
    from app.intelligence.tools import ROUTED_NAMES, direct_plan
    names = list(ROUTED_NAMES)
    for text, tool in (("radio stations near Lahore", "radio_stations"), ("play BBC Radio 4", "radio_play"),
                       ("what is the frequency of WAMU", "radio_station"), ("is there electricity in Chad", "electricity_access"),
                       ("free wifi near Alexanderplatz", "connectivity_near"), ("stop the radio", "radio_stop")):
        assert direct_plan(text, names)["tool"] == tool, text
    assert set(WAVE6_TOOLS) <= set(EXPLORE_TOOLS) and set(WAVE6_TOOLS) <= set(EXPLORE_FIRST)
    area = next(capability for capability in CATALOG if capability.key == "radio_connectivity")
    assert set(area.tools) == set(WAVE6_TOOLS) and len(area.summary) <= 220 and "robots.txt" in area.how


# ------------------------------------------------------------------ the atlas: radio, lines, Wi-Fi, play and stop
def test_the_atlas_lists_radio_stations_without_their_streams_and_plays_them_by_id(monkeypatch):
    from pathlib import Path
    import app.video_player_worker as worker
    from app.intelligence.map_server import IntelligenceMapServer
    from app.intelligence.view import ATLAS_LAYERS
    monkeypatch.setattr(worker, "native_player_available", lambda: True)
    explore = FakeExplore({**directory([station("WAMU 88.5 FM", 38.94, -77.07)]), "api.radio-browser.info/json/url/": {"ok": True},
                           "callsign=WAMU&serviceType=fm": fcc("WAMU"), "geo.fcc.gov": EMPTY_FCC,
                           "ows.emodnet-humanactivities.eu": {"features": []}, "/api/interpreter": OVERPASS_POINTS})
    explore.radio, explore.utilities = radio.Radio(explore, shuffle=lambda servers: None), utilities.Utilities(explore)
    processes = []
    explore.radio_player = RadioPlayer(launch=lambda: processes.append(FakeProcess()) or processes[-1])
    server = IntelligenceMapServer(SimpleNamespace(explore=explore))
    try:
        def get(path):
            with urllib.request.urlopen(server.url + path, timeout=10) as response:
                return json.loads(response.read())

        def post(body, origin=None):
            host = server.url.split("/")[2]
            request = urllib.request.Request(server.url + "radio", data=json.dumps(body).encode(), method="POST",
                                             headers={"Content-Type": "application/json", "Origin": origin or "http://" + host})
            try:
                with urllib.request.urlopen(request, timeout=10) as response:
                    return response.status, json.loads(response.read())
            except urllib.error.HTTPError as error:
                return error.code, error.read()
        layer = get("radio?s=38&w=-78&n=40&e=-76")
        assert layer["items"][0]["name"] == "WAMU 88.5 FM" and "stream" not in json.dumps(layer)
        status, value = post({"action": "play", "id": UUID})
        assert status == 200 and value["station"] == "WAMU 88.5 FM" and json.loads(processes[0].stdin.written[0])["url"].endswith("live.mp3")
        assert post({"action": "play", "id": "96062a7b-0000-0000-0000-000000000000"})[0] == 400
        assert post({"action": "stop"}, origin="http://evil.example")[0] == 403
        assert post({"action": "stop"})[1]["stopped"] == "WAMU 88.5 FM"
        assert get("radio-coverage?call=WAMU")["mhz"] == 88.5
        assert get("wifi?lat=52.52&lon=13.405&radius_km=2")["wifi"][0]["name"] == "Café Eins"
        assert get("netlines?s=41&w=4&n=44&e=10&lat=52.5&lon=13.3&zoom=8")["count"] == 0
    finally:
        server.close()
    root = Path(__file__).parents[1] / "app/assets/intelligence-map"
    page, script = (root / "index.html").read_text(encoding="utf-8"), (root / "map.js").read_text(encoding="utf-8")
    new = ("nightlights", "radio", "wifi", "netlines")
    assert all(f'id="{layer}"' in page for layer in new) and set(new) <= set(ATLAS_LAYERS)
    assert page.index("Base maps and imagery") < page.index("Moving now") < page.index("Hazards and sky") < page.index("Radio, networks")
    assert "createPane('atlas-areas')" in script and "createPane('atlas-lines')" in script and "createPane('atlas-points')" in script
    assert "json('radio?'" in script and "requestJSON('radio', {method: 'POST'" in script and "VIIRS_Black_Marble" in script


# ------------------------------------------------------------------ the 3D globe
from tests.test_gui_globe import globe_window  # noqa: E402,F401  (the globe window fixture)


def test_the_globe_shows_radio_stations_near_its_centre(globe_window):  # noqa: F811
    import time
    from tests.test_gui_globe import settle
    window = globe_window
    rows = [{"id": UUID, "name": "Radio Eins", "latitude": 52.5, "longitude": 13.4, "working": True},
            {"id": "b", "name": "Quiet FM", "latitude": 52.4, "longitude": 13.2, "working": False}]
    asked = []
    window.gui.runtime.intelligence.explore = SimpleNamespace(radio=SimpleNamespace(
        layer_rows=lambda *box: asked.append(box) or rows))
    window.globe_focus(13.4, 52.5, 8.0, remember=False)
    settle(window)
    window.globe_radio_on.set(True)
    window.globe_radio_changed()
    deadline = time.monotonic() + 5
    while not window._globe_radio and time.monotonic() < deadline:  # read on a worker thread, back through a queue
        time.sleep(.02)
        window.update()
    settle(window)
    south, west, north, east = asked[0]
    assert south < 52.5 < north and west < 13.4 < east
    assert window._globe_radio_note.startswith("2 radio stations") and len(window.map.find_withtag("radio")) >= 3
    window.globe_radio_on.set(False)
    window.globe_radio_changed()
    settle(window)
    assert not window.map.find_withtag("radio") and window._globe_radio == []


# ------------------------------------------------------------------ live (opt-in): HAYAT_LIVE_WAVE6=1
@pytest.mark.skipif(os.environ.get("HAYAT_LIVE_WAVE6") != "1", reason="opt-in live check of the wave-6 sources")
def test_live_wave6_sources(tmp_path):
    from app.intelligence.explore import Explore
    from app.research.fetcher import PublicFetcher

    def resolve(name):
        lat, lon, code = PLACES[name.lower()]
        return {"name": name.title(), "latitude": lat, "longitude": lon, "country_code": code}
    fetcher = PublicFetcher("HAYAT-Explore/1.0", timeout=40, delay=.35)
    explore = Explore(fetcher, tmp_path / "explore", resolve)
    finder = radio.Radio(explore)
    for call in ("WAMU", "WTOP-FM", "WRC-TV"):
        record = finder.station(call)
        print("\nLIVE FCC", call, record.get("mhz") or record.get("band"), record["status"], record["reach_km"], record["local_time"])
        assert record["contour"] and record["status"]
    try:
        print("LIVE Radio Browser", [row["name"] for row in finder.stations("berlin", limit=3)["stations"]])
    except ValueError as exc:
        print("LIVE Radio Browser refused, as robots.txt asks:", str(exc)[:120])
        assert "robots.txt" in str(exc)
    helper = utilities.Utilities(explore)
    print("LIVE electricity", helper.electricity("chad")["country"], helper.electricity("berlin")["country"])
    lines = helper.sea_lines(41, 4, 44, 10)
    print("LIVE sea lines", lines["count"], lines["unavailable"])
    assert lines["count"] > 0
    connectivity = helper.connectivity("berlin", 1)
    print("LIVE connectivity", connectivity.get("unavailable") or {key: len(connectivity.get(key) or []) for key in ("wifi", "masts", "substations")})
