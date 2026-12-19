"""The rest of the global intelligence request: maritime warnings, ports, identification, history sampling, atlas layers."""
import hashlib
import json
import time
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from app.agent.core import Agent
from app.agent.executor import Executor
from app.agent.planner import Planner
from app.agent.verifier import Verifier
from app.intelligence import maritime
from app.intelligence.aviation import Aviation
from app.intelligence.classify import assess, category
from app.intelligence.feeds import BY_KEY, normalize
from app.intelligence.identify import Identifier, identify_report, identify_request, parse
from app.intelligence.live import LiveData
from app.intelligence.manager import IntelligenceManager
from app.intelligence.objects import Objects, build
from app.intelligence.osint import HistorySampler, register_osint_tools, watched_places
from app.intelligence.tools import ROUTED_NAMES, direct_plan, register_intelligence_tools, report
from app.memory.database import MemoryDatabase
from app.safety.permissions import PermissionManager
from app.tools.registry import ToolRegistry
from tests.test_intelligence_osint import connected, task  # noqa: F401
from tests.test_public_intelligence import manager  # noqa: F401

LISTING = b"""<ul>
<li><a href="/msci/2026-013-red-sea-houthi-attacks">2026-013-Red Sea, Bab el Mandeb Strait, Gulf of Aden-Houthi Attacks on Commercial Vessels</a></li>
<li><a href="/msci/2026-009-gulf-guinea-piracy">2026-009-Gulf of Guinea-Piracy/Armed Robbery/Kidnapping for Ransom</a></li>
<li><a href="/msci/2026-006-red-sea-houthi-attacks">2026-006-Red Sea-Houthi Attacks on Commercial Vessels</a></li>
<li><a href="/msci/2026-014-worldwide-influence">2026-014-Worldwide-Foreign Adversarial Technological, Physical, and Cyber Influence</a></li>
<li><a href="/msci/maritime-security-communications-industry-msci-web-portal">MSCI Portal</a></li>
</ul>"""
PAGES = {
    "2026-013": "<p>Effective Date: 09/23/2026 - 03/22/2027</p><p>This Advisory cancels U.S. Maritime Advisory 2026-006 and "
                "will automatically expire on March 22nd, 2027.</p><p>2. Issue: The Houthis have resumed attacking commercial "
                "ships in the area. 3. Guidance: Transit with caution.</p>",
    "2026-009": "<p>Effective Date: 06/01/2026 - 11/30/2026</p><p>2. Issue: Piracy and armed robbery continue. 3. Guidance: x</p>",
    "2026-006": "<p>Effective Date: 03/01/2026 - 09/01/2026</p>",
    "2026-014": "<p>Effective Date: 10/19/2026 - 04/19/2027</p><p>2. Issue: Foreign adversaries seek influence over ports. "
                "3. Guidance: Review contracts.</p>",
}


def test_maritime_titles_split_into_waters_and_threat():
    assert maritime.split_title("2026-013-Red Sea, Bab el Mandeb Strait, Gulf of Aden-Houthi Attacks on Commercial Vessels") == (
        "Red Sea, Bab el Mandeb Strait, Gulf of Aden", "Houthi Attacks on Commercial Vessels")
    assert maritime.split_title("2026-009-Gulf of Guinea-Piracy/Armed Robbery/Kidnapping for Ransom")[1].startswith("Piracy")
    assert maritime.split_title("2026-014-Worldwide-Foreign Adversarial Influence") == ("Worldwide", "Foreign Adversarial Influence")
    assert maritime.area_name("bab el mandeb") == "Bab el Mandeb" and maritime.area_name("sea of azov") == "Sea of Azov"


def test_only_advisories_in_force_are_kept_and_each_page_is_read_once(tmp_path):
    read = []

    def fetch(url):
        read.append(url)
        return PAGES[url.split("/msci/")[1][:8]].encode()

    cache = tmp_path / "marad-advisories.json"
    current = maritime.advisories_in_force(fetch, LISTING, cache, today=date(2026, 12, 12))
    assert [item["number"] for item in current] == ["2026-014", "2026-013"]  # 2026-006 cancelled, 2026-009 expired
    red_sea = current[1]
    assert red_sea["effective_until"] == "2027-03-22" and red_sea["cancels"] == ["2026-006"]
    assert red_sea["issue"].startswith("The Houthis have resumed attacking")
    assert len(read) == 4 and json.loads(cache.read_text())["2026-013"]["effective_from"] == "2026-09-23"
    maritime.advisories_in_force(fetch, LISTING, cache, today=date(2026, 12, 12))
    assert len(read) == 4  # pages are not read again


def test_advisories_become_placed_official_events(tmp_path):
    items = maritime.advisories_in_force(lambda url: PAGES[url.split("/msci/")[1][:8]].encode(), LISTING,
                                         tmp_path / "cache.json", today=date(2026, 12, 12))
    rows, rejected = normalize(BY_KEY["maritime_marad"], items)
    assert rejected == 0
    placed = {row["details"]["place"]: row for row in rows.values() if row["latitude"] is not None}
    assert set(placed) == {"Red Sea", "Bab el Mandeb", "Gulf of Aden"}
    row = placed["Red Sea"]
    assert (row["latitude"], row["longitude"]) == (20.0, 38.5) and row["kind"] == "attacks on shipping"
    assert "centre of the named waters" in row["details"]["location_precision"]
    assert category(row) == "maritime" and assess(row)["severity"] == "high"
    assert "in force until 2027-03-22" in assess(row)["severity_basis"]
    worldwide = [row for row in rows.values() if row["latitude"] is None]
    assert len(worldwide) == 1 and assess(worldwide[0])["severity"] == "low"
    objects = build([{**row, **assess(row)} for row in rows.values()])
    assert {item["status"] for item in objects} == {"CONFIRMED"} and all(item["category"] == "maritime" for item in objects)


PORTS = {"ssnLocations": {"type": "FeatureCollection", "features": [
    {"locode": "NLRTM", "type": "Feature", "geometry": {"type": "Point", "coordinates": [4.4, 51.9]},
     "properties": {"locode": "NLRTM", "locationName": "Rotterdam", "country": "Netherlands"}},
    {"locode": "GBDVR", "type": "Feature", "geometry": {"type": "Point", "coordinates": [1.32, 51.12]},
     "properties": {"locode": "GBDVR", "locationName": "Dover", "country": "United Kingdom"}},
    {"locode": "XXBAD", "type": "Feature", "geometry": {}, "properties": {"locode": "XXBAD"}}]}}


def test_ports_are_found_by_code_name_and_distance(tmp_path):
    rows = maritime.parse_ports(json.dumps(PORTS).encode())
    assert [row["locode"] for row in rows] == ["NLRTM", "GBDVR"]
    (tmp_path / "ports.json").write_text(json.dumps(rows))
    assert maritime.find_port(tmp_path, "NLRTM")["name"] == "Rotterdam"
    assert maritime.find_port(tmp_path, "port of Dover")["locode"] == "GBDVR"
    assert maritime.find_port(tmp_path, "Atlantis") is None
    more = rows + [{"locode": "SGJUR", "name": "Jurong/Singapore", "country": "Singapore", "latitude": 1.3, "longitude": 103.7},
                   {"locode": "SG888", "name": "Singapore (GENERIC)", "country": "Singapore", "latitude": 1.27, "longitude": 103.85}]
    (tmp_path / "ports.json").write_text(json.dumps(more))
    assert maritime.find_port(tmp_path, "port of Singapore")["locode"] == "SG888"  # starts with the name
    assert maritime.find_port(tmp_path, "Jurong")["locode"] == "SGJUR"
    assert maritime.find_port(tmp_path, "Singapore Strait") is None
    assert maritime.nearest_port(tmp_path, 51.13, 1.3, within_km=5)["locode"] == "GBDVR"
    assert maritime.nearest_port(tmp_path, 40.0, 1.3) is None
    small = SimpleNamespace(fetch=lambda *args, **kwargs: SimpleNamespace(content=json.dumps(PORTS).encode()))
    assert maritime.ensure_ports(small, tmp_path / "new") is None  # too few rows to be the real list


def test_search_finds_a_port(connected):  # noqa: F811
    (connected.store.path.parent / "ports.json").write_text(json.dumps(maritime.parse_ports(json.dumps(PORTS).encode())))
    result = connected.registry.execute("intelligence_search", {"query": "port of Rotterdam"})
    assert result.success, result.error
    assert result.output["sections"]["port"]["locode"] == "NLRTM"
    assert "Port: Rotterdam (NLRTM), Netherlands" in report(task("intelligence_search", result.output))
    assert connected.registry.execute("intelligence_search", {"query": "NLRTM"}).output["sections"]["port"]["name"] == "Rotterdam"


@pytest.mark.parametrize(("text", "arguments"), [
    ("Any piracy warnings?", {"category": "maritime"}),
    ("Show maritime security advisories", {"category": "maritime"}),
    ("Are ships being attacked in the Red Sea?", {"category": "maritime", "place": "the Red Sea", "radius_km": 1000}),
])
def test_maritime_questions_route_to_merged_events(text, arguments):
    plan = direct_plan(text, list(ROUTED_NAMES))
    assert plan["tool"] == "intelligence_objects" and plan["arguments"] == arguments
    assert plan["refresh_first"] == ["maritime_marad"]  # the advisories in force are read before answering


class SlowMarad:
    """MARAD's list answers slowly: a step started alongside the refresh would read before the refresh stored it."""

    def __init__(self, delay):
        self.delay = delay

    def fetch(self, url, *args, **kwargs):
        if url == BY_KEY["maritime_marad"].url:
            time.sleep(self.delay)
            content = LISTING
        else:
            content = PAGES[url.split("/msci/")[1][:8]].encode()
        return SimpleNamespace(content=content, retrieved_at=datetime.now(UTC).isoformat(),
                               sha256=hashlib.sha256(content).hexdigest(), final_url=url)

    def close(self):
        pass


def test_a_question_that_refreshes_first_is_answered_from_the_refreshed_feed(tmp_path):
    """In the running app "Any piracy warnings?" said "maritime_marad updated (16 items)" and then "0 merged event
    reports match": the refresh the planner put first ran alongside the answer (app/agent/parallel.py). Here the real
    planner, agent loop, executor and tools answer it, with the source slow enough to lose that race every time."""
    registry = ToolRegistry(PermissionManager({"default": "ALLOW"}, tmp_path))
    host = IntelligenceManager(tmp_path / "intelligence.db", SlowMarad(0.3), registry)
    try:
        register_intelligence_tools(registry, host)
        host.live = LiveData(lambda url: {"ac": []})
        host.aviation = Aviation(host.live)
        host.objects = Objects(host)
        host.fusion = SimpleNamespace(resolve=lambda place: None)
        register_osint_tools(registry, host)
        memory = MemoryDatabase(tmp_path / "agent.db")
        memory.initialize()
        planner = Planner(registry)
        outcome = Agent(planner, Executor(registry), Verifier(), memory, max_steps=10).run("Any piracy warnings?")
        assert [event["tool"] for event in outcome.history] == ["intelligence_refresh", "intelligence_objects"]
        assert outcome.complete
        found = outcome.history[-1]["result"]["output"]["objects"]
        assert len(found) >= 2 and {item["category"] for item in found} == {"maritime"}
    finally:
        host.close()


def test_named_waters_are_placed_without_a_geocoder(connected):  # noqa: F811
    result = connected.registry.execute("intelligence_objects", {"category": "maritime", "place": "the Red Sea", "radius_km": 1000})
    assert result.success and result.output["total"] == 0  # no advisories loaded in this fixture, and no geocoding attempted


# ------------------------------------------------------------------------------------------- identification
class Vision:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def analyze(self, path, prompt):
        self.prompts.append(prompt)
        return {"interpretation": self.reply, "model": "test-vision"}


CAMERA = {"id": "cameras_test:1", "title": "Harbour road camera", "feed": "cameras_test", "latitude": 51.12, "longitude": 1.32,
          "details": {"provider": "Test DOT"}}


def identifier(tmp_path, reply, *, lookup=None, nearby=(), weather=None, incidents=(), detector=None, vision=True):
    image = tmp_path / "frame.jpg"
    image.write_bytes(b"jpeg")
    observations = []
    store = SimpleNamespace(path=tmp_path / "intelligence.db", save_observation=lambda *args: observations.append(args))
    host = SimpleNamespace(
        store=store, explore=None,
        aviation=SimpleNamespace(lookup=lookup or (lambda value: [])),
        live=SimpleNamespace(aircraft=lambda lat, lon, radius: list(nearby), vessels=lambda lat, lon, radius: [],
                             weather=lambda lat, lon: weather or {"temperature_c": 12, "precipitation_next_hour_mm": 0}),
        _matching=lambda *args: ([], list(incidents)))
    picture = {"path": str(image), "fetched_at": "2026-12-12T10:00:00+00:00", "method": "publisher still image", "row": CAMERA}
    eyes = SimpleNamespace(manager=host, vision=Vision(reply) if vision else None, picture=lambda event_id: picture,
                           _near=lambda place: [CAMERA["id"]])
    return Identifier(eyes, detector=detector), observations


def reply(*objects, cannot_tell=""):
    return "Here is what I see:\n" + json.dumps({"objects": list(objects), "cannot_tell": cannot_tell})


def test_people_are_never_identified_and_plates_never_read():
    objects, cannot_tell, people = parse(reply(
        {"class": "person", "what": "a man in a red coat", "confidence": "high"},
        {"class": "vehicle", "what": "white van", "identity_text": "AB12 CDE", "confidence": "high"},
        {"class": "vehicle", "what": "a bus with passengers waving", "confidence": "medium"},
        {"class": "dog", "what": "a dog"}, {"class": "aircraft", "what": "Airbus A320", "identity_text": "null"},
        cannot_tell="the airline"))
    assert people and cannot_tell == "the airline"
    assert [item["class"] for item in objects] == ["vehicle", "vehicle", "aircraft"]
    assert objects[0]["identity_text"] is None and objects[0]["what"] == "white van"
    assert objects[1]["what"] == "a vehicle" and "withheld" in objects[1]["evidence"]
    assert objects[2]["identity_text"] is None
    assert parse("not json at all") == ([], "", False)


def test_a_painted_registration_seen_near_the_camera_is_confirmed(tmp_path):
    craft = {"flight": "BAW12", "type": "A320", "latitude": 51.15, "longitude": 1.35}
    engine, observations = identifier(tmp_path, reply(
        {"class": "aircraft", "what": "Airbus A320 on approach", "identity_text": "G-ABCD", "confidence": "high", "evidence": "tail"},
        {"class": "building_or_landmark", "what": "lighthouse", "confidence": "medium"}),
        lookup=lambda value: [craft] if value == "G-ABCD" else [], detector=lambda path: {"aircraft": 1, "train": 2})
    value = engine.identify(event_id=CAMERA["id"])
    statuses = {item["class"]: item["status"] for item in value["objects"]}
    assert statuses == {"aircraft": "CONFIRMED", "train": "LIKELY", "building_or_landmark": "UNVERIFIED"}
    assert value["objects"][0]["class"] == "aircraft"  # strongest first
    assert any("G-ABCD is broadcasting ADS-B" in check for check in value["objects"][0]["checks"])
    assert "Never identify, name or describe individual people" in engine.eyes.vision.prompts[0]
    assert observations and observations[0][0] == "identify:cameras_test:1"
    text = identify_report(value)
    assert "CONFIRMED · aircraft: Airbus A320 on approach · reads “G-ABCD”" in text and "never identified" in text


def test_a_reading_that_independent_data_disagrees_with_is_contradicted(tmp_path):
    far = {"flight": "X", "type": "B738", "latitude": 40.0, "longitude": -3.0}
    engine, _ = identifier(tmp_path, reply({"class": "aircraft", "what": "Boeing 737", "identity_text": "EC-ABC"}),
                           lookup=lambda value: [far])
    assert engine.identify(event_id=CAMERA["id"])["objects"][0]["status"] == "FALSE/CONTRADICTED"
    engine, _ = identifier(tmp_path, reply({"class": "weather_phenomenon", "what": "heavy snow falling"}),
                           weather={"temperature_c": 21, "precipitation_next_hour_mm": 0})
    assert engine.identify(event_id=CAMERA["id"])["objects"][0]["status"] == "FALSE/CONTRADICTED"
    engine, _ = identifier(tmp_path, reply({"class": "weather_phenomenon", "what": "snow on the road"}),
                           weather={"temperature_c": -2, "precipitation_next_hour_mm": 0.4})
    assert engine.identify(event_id=CAMERA["id"])["objects"][0]["status"] == "LIKELY"


def test_smoke_is_likely_only_when_an_incident_is_reported_nearby(tmp_path):
    engine, _ = identifier(tmp_path, reply({"class": "fire_smoke_or_explosion", "what": "grey smoke plume"}))
    finding = engine.identify(event_id=CAMERA["id"])["objects"][0]
    assert finding["status"] == "UNVERIFIED" and any("controlled burn" in check for check in finding["checks"])
    fire = {"category": "wildfires", "latitude": 51.13, "longitude": 1.33, "title": "Cliff fire",
            "observed_at": datetime.now(UTC).isoformat()}
    engine, _ = identifier(tmp_path, reply({"class": "fire_smoke_or_explosion", "what": "grey smoke plume"}), incidents=[fire])
    assert engine.identify(event_id=CAMERA["id"])["objects"][0]["status"] == "LIKELY"


def test_an_airport_beside_the_camera_supports_the_reading(tmp_path):
    (tmp_path / "airports.json").write_text(json.dumps([{"icao": "EGMD", "iata": "LYX", "name": "Lydd Airport", "city": "Lydd",
                                                         "country": "GB", "latitude": 51.14, "longitude": 1.33, "size": "medium"}]))
    engine, _ = identifier(tmp_path, reply({"class": "airport", "what": "small airfield runway"}))
    finding = engine.identify(event_id=CAMERA["id"])["objects"][0]
    assert finding["status"] == "LIKELY" and "Lydd Airport (LYX)" in finding["checks"][0]


def test_identification_needs_a_vision_model_and_reads_owner_images(tmp_path):
    engine, _ = identifier(tmp_path, reply(), vision=False)
    with pytest.raises(ValueError, match="No vision model"):
        engine.identify(event_id=CAMERA["id"])
    engine, observations = identifier(tmp_path, reply({"class": "ship", "what": "container ship", "identity_text": "MAERSK"}))
    value = engine.identify(path=str(tmp_path / "frame.jpg"))
    assert value["source"] == "an image file, frame.jpg" and value["event_id"] is None and not observations
    assert value["objects"][0]["class"] == "ship" and value["detector_note"] == "no object detector in this session"


@pytest.mark.parametrize(("text", "arguments"), [
    ("Identify what is on the camera near Dover", {"place": "Dover"}),
    ("identify the aircraft on camera cameras_nyc:abc", {"event_id": "cameras_nyc:abc"}),
    ("what ship is that on camera cameras_finland:C01", {"event_id": "cameras_finland:C01"}),
    ("identify the objects in this image D:\\AI\\photo.jpg", {"path": "D:\\AI\\photo.jpg"}),
    ("identify what's on makkah live", {"event_id": "livestreams:makkah"}),
])
def test_identification_requests_route(text, arguments):
    assert identify_request(text) == {"tool": "intelligence_identify", "arguments": arguments}
    assert direct_plan(text, list(ROUTED_NAMES))["tool"] == "intelligence_identify"


@pytest.mark.parametrize("text", ["identify the person on camera near Dover", "who is the man on camera cameras_nyc:abc",
                                  "recognise the faces in this image D:\\AI\\photo.jpg", "identify this song"])
def test_requests_about_people_or_other_things_are_not_identification(text):
    assert identify_request(text) is None


# ------------------------------------------------------------------------------------------- history sampling
def test_watched_places_come_from_watch_regions_and_settings():
    host = SimpleNamespace(
        store=SimpleNamespace(watches=lambda: [{"title": "Gulf", "bbox": [50, 25, 56, 27], "enabled": True},
                                               {"title": "Off", "bbox": [0, 0, 1, 1], "enabled": False},
                                               {"title": "Quakes", "feeds": ["earthquakes"]}]),
        fusion=SimpleNamespace(resolve=lambda name: {"latitude": 21.42, "longitude": 39.83, "name": "Makkah, Saudi Arabia"}))
    places = watched_places(host, ["42.33, -83.05", "Makkah", "", "x"])
    assert places[:3] == [(26.0, 53.0, "Gulf"), (42.33, -83.05, "42.33, -83.05"), (21.42, 39.83, "Makkah, Saudi Arabia")]
    assert len(places) <= HistorySampler.MAX_PLACES


def test_the_sampler_records_military_emergencies_and_watched_places():
    calls = []
    aviation = SimpleNamespace(military=lambda: [1, 2, 3], emergencies=lambda: [1],
                               live=SimpleNamespace(aircraft=lambda lat, lon, radius: calls.append((lat, lon, radius)) or [1, 2]))
    sampler = HistorySampler(aviation, interval_seconds=10, places=lambda: [(42.33, -83.05, "Detroit")])
    result = sampler.sample()
    assert (result["military"], result["emergencies"]) == (3, 1)
    assert result["places"] == [{"place": "Detroit", "aircraft": 2}] and calls == [(42.33, -83.05, 150.0)]
    status = sampler.status()
    assert status["every_seconds"] == 60.0 and not status["running"] and status["last"] is result


def test_positions_say_whether_background_recording_is_on(connected):  # noqa: F811
    result = connected.registry.execute("intelligence_positions", {"place": "Detroit", "at": "now"})
    assert result.success and result.output["sampling"]["running"] is False
    assert "Background recording is off" in report(task("intelligence_positions", result.output))
    connected.history_sampler = SimpleNamespace(status=lambda: {"running": True, "every_seconds": 300, "records": "military"})
    text = report(task("intelligence_positions", connected.registry.execute("intelligence_positions", {"place": "Detroit"}).output))
    assert "Recording every 5 minutes: military." in text


# ------------------------------------------------------------------------------------------- atlas layers
def test_atlas_serves_worldwide_military_and_nearby_sensors(connected):  # noqa: F811
    import httpx
    from app.intelligence.map_server import IntelligenceMapServer

    connected.aviation.military = lambda: [{"id": "ae1", "flight": "RCH1", "latitude": 50.0, "longitude": 8.0, "kind": "military"}]
    connected.live.sensors = lambda lat, lon, radius: {"items": [{"id": "air:1", "latitude": lat, "longitude": lon, "reading": "PM2.5 5"}],
                                                       "unavailable": ["USGS river gauges (ReadTimeout)"]}
    server = IntelligenceMapServer(connected)
    try:
        military = httpx.get(server.url + "live?kind=military&lat=0&lon=0&radius_km=5").json()
        assert military["worldwide"] and military["count"] == 1 and "absent" in military["source"]
        sensors = httpx.get(server.url + "live?kind=sensors&lat=51.5&lon=-0.1&radius_km=500").json()
        assert sensors["radius_km"] == 50.0 and sensors["items"][0]["id"] == "air:1"
        assert "not answering now: USGS river gauges (ReadTimeout)" in sensors["source"]
        refused = httpx.get(server.url + "live?kind=submarines&lat=0&lon=0")
        assert refused.status_code == 400 and "military" in refused.json()["error"]
    finally:
        server.close()


def test_atlas_offers_the_requested_layers():
    from pathlib import Path

    folder = Path(__file__).resolve().parents[1] / "app/assets/intelligence-map"
    page, script, ui = ((folder / name).read_text(encoding="utf-8") for name in ("index.html", "map.js", "atlas-ui.js"))
    for layer in ("aircraft", "military", "vessels", "radar", "satellite", "fires", "sensors", "cameras", "events"):
        assert f'id="{layer}"' in page
    for key in ("conflict", "attack", "earthquakes", "fires", "emergencies", "weather", "traffic", "news", "maritime", "aviation", "other"):
        assert f'id="ev-{key}"' in page and f"{key}: [" in script
    assert "'military'" in script.split("const OPTIONAL_LAYERS")[1].split("\n")[0]
    assert "military: 'Military aviation'" in ui and "...Object.keys(EVENT_LAYERS)" in ui


def test_sensors_layer_lists_gauges_and_citizen_air_sensors():
    from app.intelligence.live import LiveData

    def get_json(url):
        if "waterservices" in url:
            return {"value": {"timeSeries": [{"sourceInfo": {"siteName": "DETROIT RIVER", "geoLocation": {"geogLocation": {
                "latitude": 42.3, "longitude": -83.0}}}, "variable": {"variableCode": [{"value": "00065"}]},
                "values": [{"value": [{"value": "4.2", "dateTime": "2026-12-12T10:00:00Z"}]}]}]}}
        return [{"sensor": {"id": 7}, "location": {"latitude": "42.34", "longitude": "-83.06"}, "timestamp": "2026-12-12 10:00:00",
                 "sensordatavalues": [{"value_type": "P2", "value": "8.5"}]},
                {"sensor": {"id": 7}, "location": {"latitude": "42.34", "longitude": "-83.06"}, "timestamp": "2026-12-12 09:00:00",
                 "sensordatavalues": [{"value_type": "P2", "value": "30"}]},
                {"sensor": {"id": 8}, "location": {}, "sensordatavalues": [{"value_type": "P2", "value": "3"}]}]

    found = LiveData(get_json).sensors(42.33, -83.05, 30)
    assert found["unavailable"] == [] and [item["kind"] for item in found["items"]] == ["air sensor", "river gauge"]
    assert found["items"][0]["reading"] == "PM2.5 8.5 µg/m³" and found["items"][1]["reading"] == "river 4.2 ft"
    europe = LiveData(lambda url: [] if "sensor.community" in url else pytest.fail("no US gauges outside the US")).sensors(51.5, -0.1)
    assert europe == {"items": [], "unavailable": []}


def test_a_slow_sensor_source_is_named_and_the_other_still_answers():
    from app.intelligence.live import LiveData

    def gauges_time_out(url):
        if "waterservices" in url:
            raise TimeoutError("read timed out")
        return [{"sensor": {"id": 9}, "location": {"latitude": "42.3", "longitude": "-83.0"}, "timestamp": "t",
                 "sensordatavalues": [{"value_type": "P2", "value": "4"}]}]

    partial = LiveData(gauges_time_out).sensors(42.33, -83.05)
    assert [item["id"] for item in partial["items"]] == ["air:9"]
    assert partial["unavailable"] == ["USGS river gauges (TimeoutError)"]

    def nothing_answers(url):
        raise TimeoutError("read timed out")

    with pytest.raises(ValueError, match="No sensor source answered"):
        LiveData(nothing_answers).sensors(42.33, -83.05)


def test_identical_findings_are_grouped_and_a_named_landmark_is_supported(tmp_path):
    engine, _ = identifier(tmp_path, reply(*[{"class": "vehicle", "what": "car"}] * 3, {"class": "vehicle", "what": "Bus"}),
                           detector=lambda path: {"vehicle": 4})
    value = engine.identify(event_id=CAMERA["id"])
    assert [(item["what"], item["count"]) for item in value["objects"]] == [("car", 3), ("Bus", 1)]
    assert "vehicle: car (× 3)" in identify_report(value)
    makkah = {"id": "livestreams:makkah", "title": "Makkah live (Masjid al-Haram) · Saudi Quran TV", "feed": "livestreams",
              "latitude": 21.4225, "longitude": 39.8262, "details": {"provider": "Saudi Quran TV (official)",
                                                                     "keywords": "makkah mecca kaaba haram quran"}}
    engine, _ = identifier(tmp_path, reply({"class": "building_or_landmark", "what": "Mosque and Kaaba"},
                                           {"class": "building_or_landmark", "what": "Eiffel Tower"}), detector=lambda path: {})
    engine.eyes.picture = lambda event_id: {"path": str(tmp_path / "frame.jpg"), "fetched_at": None, "method": "frame",
                                            "row": makkah}
    value = engine.identify(event_id="livestreams:makkah")
    statuses = {item["what"]: item["status"] for item in value["objects"]}
    assert statuses == {"Mosque and Kaaba": "LIKELY", "Eiffel Tower": "UNVERIFIED"}
    assert "Object detector: no aircraft, ships, trains or vehicles found." in identify_report(value)
