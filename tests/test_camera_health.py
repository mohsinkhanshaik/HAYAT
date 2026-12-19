"""Which public cameras really work: cards, night scenes, DRM, slates, and the choices that follow (camera_health.py)."""
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import cv2
import pytest
from PIL import Image

from app.intelligence import camera_health
from app.intelligence.camera_health import check_cameras, drm, failing, hls_state, label, network_states, report_lines
from app.intelligence.explore import explore_report, explore_request, flat_share, placeholder
from tests.test_intelligence_resources import expanded  # noqa: F401 -- fixture

STILLS = Path(__file__).parent / "fixtures" / "camera-stills"


# ------------------------------------------------------------------ cards versus real pictures, measured on real stills
@pytest.mark.parametrize("name", ["card-caltrans", "card-loading-indiana", "card-difficulties-kingcounty", "card-off-massdot",
                                  "card-lyon", "card-nopower-txdot"])
def test_publisher_cards_are_recognised(name):
    assert placeholder(cv2.imread(str(STILLS / f"{name}.jpg")))


@pytest.mark.parametrize("name", ["night-spain", "night-norway", "night-fog-iceland"])
def test_real_night_pictures_are_not_cards(name):
    # 2026-11-06: these real scenes sat 55-83 % in one band of grey and were refused as "placeholders" before.
    image = cv2.imread(str(STILLS / f"{name}.jpg"))
    assert not placeholder(image) and flat_share(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)) < .7


def test_a_small_picture_is_never_enlarged_into_flat_blocks():
    import random
    noise = random.Random(2)
    small = Image.frombytes("RGB", (40, 30), bytes(noise.randrange(20, 80) for _ in range(40 * 30 * 3)))
    buffer = BytesIO()
    small.save(buffer, "PNG")
    image = cv2.imdecode(__import__("numpy").frombuffer(buffer.getvalue(), "uint8"), cv2.IMREAD_COLOR)
    assert not placeholder(image)


# ------------------------------------------------------------------ streams
MEDIA = "#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXTINF:6.0,\nseg1.ts\n"
FAIRPLAY = ('#EXTM3U\n#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://fps.ezdrm.com/;b634",KEYFORMAT="com.apple.streamingkeydelivery",'
            'KEYFORMATVERSIONS="1"\n#EXTINF:12.0,\nmedia_1.ts\n')


def serve(pages):
    def fetch(url):
        value = pages[url]
        if isinstance(value, Exception):
            raise value
        return value.encode()
    return fetch


def test_hls_state_reads_master_playlists_and_refuses_drm():
    base = "https://cdn.example.gov/cam/"
    assert hls_state(serve({base + "live.m3u8": MEDIA}), base + "live.m3u8") == ("live", "")
    master = "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=284973\nchunklist.m3u8\n"
    assert hls_state(serve({base + "playlist.m3u8": master, base + "chunklist.m3u8": MEDIA}), base + "playlist.m3u8")[0] == "live"
    # Alabama, 2026-11-06: the master is plain, its media playlist carries a FairPlay key.
    assert hls_state(serve({base + "playlist.m3u8": master, base + "chunklist.m3u8": FAIRPLAY}), base + "playlist.m3u8")[0] == "drm"
    assert hls_state(serve({base + "a.m3u8": "#EXTM3U\n#EXT-X-VERSION:3\n"}), base + "a.m3u8")[0] == "empty"
    assert hls_state(serve({base + "a.m3u8": "<html>offline</html>"}), base + "a.m3u8")[0] == "stream_dead"
    assert hls_state(serve({base + "a.m3u8": ConnectionError("502")}), base + "a.m3u8")[0] == "stream_dead"
    assert hls_state(serve({base + "playlist.m3u8": master, base + "chunklist.m3u8": ConnectionError("404")}),
                     base + "playlist.m3u8")[0] == "stream_dead"


def test_ordinary_aes_encryption_is_not_drm():
    assert not drm('METHOD=AES-128,URI="https://cdn.example.gov/key.bin"')
    assert drm('METHOD=SAMPLE-AES,URI="skd://fps.ezdrm.com/;x",KEYFORMAT="com.apple.streamingkeydelivery"')
    assert drm('METHOD=SAMPLE-AES,URI="data:...",KEYFORMAT="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"')  # Widevine


# ------------------------------------------------------------------ what a check records, and what it changes
def card_bytes(name="card-caltrans"):
    return (STILLS / f"{name}.jpg").read_bytes()


def test_frames_record_working_cards_web_pages_and_gifs(expanded):  # noqa: F811
    london = "cameras_london:JamCams_test"
    first = expanded.camera_frame(london)
    assert first["publisher_card"] is False
    assert expanded.store.camera_health([london])[london]["verdict"] == "working"
    expanded.fetcher.image = card_bytes()
    card = expanded.camera_frame(london, fresh=True)
    assert card["publisher_card"] and "unavailable" in card["basis"]
    record = expanded.store.camera_health([london])[london]
    assert record["verdict"] == "card" and not record["ok"] and failing(record)
    expanded.fetcher.image = b"<html>The camera image you are looking for is temporarily unavailable.</html>"
    with pytest.raises(Exception):
        expanded.camera_frame(london, fresh=True)
    assert expanded.store.camera_health([london])[london]["verdict"] in ("error", "web_page")
    gif = BytesIO()
    import random
    noise = random.Random(5)
    Image.frombytes("RGB", (64, 48), bytes(noise.randrange(256) for _ in range(64 * 48 * 3))).save(gif, "GIF")
    expanded.fetcher.image = gif.getvalue()  # King County labels some GIFs image/jpeg
    frame = expanded.camera_frame(london, fresh=True)
    with Image.open(frame["path"]) as saved:
        assert saved.format == "PNG"


def test_failing_cameras_go_last_and_a_down_network_is_named(expanded):  # noqa: F811
    # Two Tallinn cameras: by distance from the first, it would come first; failing, it comes after the working one.
    first, second = expanded.cameras(feed="cameras_tallinn", limit=2)["cameras"]
    expanded.store.record_camera(first["id"], first["feed"], False, "card")
    expanded.store.record_camera(second["id"], second["feed"], True, "working")
    near = expanded.cameras(feed="cameras_tallinn", near=[first["latitude"], first["longitude"]], radius_km=50, limit=1000)["cameras"]
    ids = [row["id"] for row in near]
    assert ids.index(first["id"]) > ids.index(second["id"])
    labelled = {row["id"]: row for row in near}
    assert labelled[first["id"]]["health"].startswith("publisher card") and labelled[first["id"]]["working"] is False
    assert expanded.broken_cameras([first["id"], second["id"]]) == {first["id"]}
    # Five failures and none working: the whole network is treated as down.
    for index in range(5):
        expanded.store.record_camera(f"cameras_nsw:dead{index}", "cameras_nsw", False, "web_page")
    states = network_states(expanded.store)
    assert states["cameras_nsw"]["down"] and not states[first["feed"]]["down"]
    assert "cameras_nsw:other" in expanded.broken_cameras(["cameras_nsw:other"])


def test_a_failure_is_forgotten_after_six_hours():
    moment = camera_health.now()
    old = {"ok": 0, "verdict": "card", "at": (moment - timedelta(hours=7)).isoformat()}
    recent = {**old, "at": (moment - timedelta(minutes=20)).isoformat()}
    assert not failing(old, moment) and failing(recent, moment)
    assert label(recent, moment) == "publisher card, 20 min ago" and label(None) == ""


def test_a_still_camera_showing_a_card_is_passed_over(expanded, monkeypatch):  # noqa: F811
    groups = expanded._playable_groups("")
    stills = groups["still"]
    assert len(stills) >= 2
    cards = {stills[0]["id"]}
    monkeypatch.setattr(expanded, "camera_frame",
                        lambda event_id, fresh=False: {"publisher_card": event_id in cards})
    assert not expanded._still_works(stills[0]["id"]) and expanded._still_works(stills[1]["id"])


def test_the_check_tests_each_network_and_reports_plainly(expanded):  # noqa: F811
    value = check_cameras(expanded, feed="cameras_london", sample=2, streams=1, decode=False)
    assert [item["feed"] for item in value["networks"]] == ["cameras_london"]
    # London's video is a recorded clip: its first frame is decoded from the downloaded bytes (since 2026-12-12; the
    # fixture serves a real MP4), so it counts as working with the stills. HLS without a decoded frame is counted apart:
    # tests/test_camera_truth.py.
    assert value["checked"] >= 2 and value["working"] == value["checked"] and value["undecoded"] == 0
    text = explore_report(value)
    assert text.startswith("Camera check:") and "✓ Transport for London" in text and "Source:" in text
    expanded.fetcher.image = card_bytes("card-lyon")
    family = check_cameras(expanded, feed="cameras_caltrans", sample=1, streams=0, decode=False)
    assert {item["feed"] for item in family["networks"]} >= {"cameras_caltrans_1", "cameras_caltrans_7"}
    assert all(item["state"] == "down" for item in family["networks"] if item["checked"])
    assert "publisher's 'unavailable' card" in "\n".join(report_lines(family))
    named = check_cameras(expanded, query="London", sample=1, streams=0, decode=False)
    assert [item["feed"] for item in named["networks"]] == ["cameras_london"]  # the network named for the place
    with pytest.raises(ValueError, match="No connected camera network"):
        check_cameras(expanded, feed="cameras_nowhere")


@pytest.mark.parametrize("text,arguments", [
    ("test the cameras", {}), ("are the cameras actually working?", {}),
    ("test cameras in Texas", {"query": "Texas"}), ("are the cameras in Delaware working", {"query": "Delaware"}),
    ("which cameras are broken?", {}),
])
def test_asking_whether_the_cameras_work(text, arguments):
    assert explore_request(text) == {"tool": "intelligence_camera_check", "arguments": arguments}


@pytest.mark.parametrize("text", ["test the camera", "check the camera", "is the camera working"])
def test_the_owners_own_camera_is_not_the_public_camera_check(text):
    assert (explore_request(text) or {}).get("tool") != "intelligence_camera_check"


def test_checking_cameras_in_a_place_still_looks_at_them():
    # "Check cameras in Alabama" asked the camera look what the cameras show before the health check existed.
    from app.intelligence.tools import direct_plan
    names = ["intelligence_camera_check", "intelligence_camera_look", "intelligence_cameras", "intelligence_camera_play"]
    assert direct_plan("check cameras in Alabama", names)["tool"] == "intelligence_camera_look"
    assert direct_plan("test the cameras in Alabama", names)["tool"] == "intelligence_camera_check"


# ------------------------------------------------------------------ the Global Intelligence window
from tests.test_gui_intelligence import explorer, pump_until  # noqa: E402,F401 -- fixture


def test_explore_buttons_are_grouped_once_each():
    from app.gui_intelligence_explore import ACTIONS, GROUPS
    grouped = [label for _heading, labels in GROUPS for label in labels]
    assert sorted(grouped) == sorted(label for label, _tool, _build in ACTIONS) and len(grouped) == len(set(grouped))


def test_the_cameras_tab_tests_cameras_and_shows_what_was_checked(explorer):  # noqa: F811
    from tests.test_intelligence_resources import ExtendedFetcher
    window, _gui = explorer
    window.manager.fetcher = ExtendedFetcher()
    window.manager.refresh(['cameras_london'])
    window.layer.set('cameras_london')
    window.notebook.select(window.tabs['cameras'])
    pump_until(window, lambda: not window._busy and window.camera_rows)
    identifier = 'cameras_london:JamCams_test'
    assert window.camera_tree.set(identifier, 'checked') == 'not checked yet'
    assert window.camera_buttons['Test cameras'].winfo_exists()
    window.test_cameras()
    pump_until(window, lambda: not window._busy and 'Camera check:' in window.camera_message.get())
    pump_until(window, lambda: not window._busy and window.camera_tree.set(identifier, 'checked').startswith('✓ working'))
    assert 'Every sampled network worked' in window.camera_message.get()
    # A failed check: the camera is labelled, and "Working only" leaves it out.
    window.manager.store.record_camera(identifier, 'cameras_london', False, 'card')
    window.camera_working.set(True)
    window.camera_page(0)
    pump_until(window, lambda: not window._busy and identifier not in window.camera_rows)
    window.camera_working.set(False)
    window.camera_page(0)
    pump_until(window, lambda: not window._busy and identifier in window.camera_rows)
    assert window.camera_tree.set(identifier, 'checked').startswith('✗ publisher card')
    # The Sources tab sums each network's checks; a new check alone is enough to redraw it.
    window.render(force=True)
    assert window.source_tree.set('cameras_london', 'cameras') == '1/2 working'  # its clip still worked in the check
    window.manager.store.record_camera(identifier + '#stream', 'cameras_london', False, 'stream_dead')
    window.render()
    assert window.source_tree.set('cameras_london', 'cameras') == '0/2 working'
    assert window.source_tree.heading('#0', 'text') == 'Source'


def test_the_atlas_marks_cameras_whose_last_check_failed(expanded):  # noqa: F811
    identifier = "cameras_london:JamCams_test"
    flags = {point[0]: point[5] for point in expanded.points()["points"]}
    assert "b" not in flags[identifier]
    expanded.store.record_camera(identifier, "cameras_london", False, "card")
    flags = {point[0]: point[5] for point in expanded.points()["points"]}
    assert flags[identifier].endswith("b")
    script = (Path(__file__).parents[1] / "app/assets/intelligence-map/map.js").read_text(encoding="utf-8")
    assert "row.flags.includes('b')" in script and "last check failed" in script


# ------------------------------------------------------------------ every camera, not a sample (2026-11-15)
def test_every_camera_is_checked_recorded_and_not_asked_again_too_soon(expanded):  # noqa: F811
    from app.intelligence.camera_health import check_every_camera
    from app.intelligence.providers import camera_url

    rows = list(expanded.store.latest("cameras_london")["events"].values())
    stills = [row for row in rows if camera_url(row["details"].get("image_url"), "cameras_london")]
    value = check_every_camera(expanded, feed="cameras_london", recheck_hours=0, streams=False)
    assert value["every_camera"] and value["checked"] == len(stills) >= 1 and value["working"] == len(stills)
    recorded = expanded.store.camera_health([row["id"] for row in stills])
    assert len(recorded) == len(stills) and {record["verdict"] for record in recorded.values()} == {"working"}
    text = "\n".join(report_lines(value))
    assert text.startswith("Every camera checked:") and "sampled" not in text
    again = check_every_camera(expanded, feed="cameras_london", recheck_hours=6, streams=False)
    assert again["checked"] == 0 and again["skipped_recent"] == len(stills)    # resumes; nothing asked twice
    expanded.fetcher.image = card_bytes()
    carded = check_every_camera(expanded, feed="cameras_london", recheck_hours=0, streams=False)
    assert carded["working"] == 0 and carded["networks"][0]["verdicts"] == {"card": len(stills)}


def test_no_publisher_gets_more_than_its_share_of_requests_at_once(expanded):  # noqa: F811
    import threading
    import time

    from app.intelligence.camera_health import check_every_camera

    real, busy, peak, lock = expanded.camera_fetcher, {}, {}, threading.Lock()

    class Counting:
        def fetch(self, url, *args, **kwargs):
            from urllib.parse import urlsplit
            host = urlsplit(url).hostname
            with lock:
                busy[host] = busy.get(host, 0) + 1
                peak[host] = max(peak.get(host, 0), busy[host])
            time.sleep(0.02)
            try:
                return real.fetch(url, *args, **kwargs)
            finally:
                with lock:
                    busy[host] -= 1

        def close(self):
            pass

    expanded.camera_fetcher = Counting()
    value = check_every_camera(expanded, recheck_hours=0, streams=False, per_host=2, workers=16)
    assert value["checked"] > 10 and peak and max(peak.values()) <= 2


def test_the_full_check_runs_in_the_background_with_progress_and_a_stop(expanded):  # noqa: F811
    import time

    from app.intelligence.camera_health import CameraSweep, sweep_lines

    sweep = CameraSweep(expanded)
    assert sweep_lines(sweep.status())[0].startswith("No full camera test has run yet")
    started = sweep.start(feed="cameras_london", recheck_hours=0, streams=False)
    assert started["sweep"] and started.get("just_started")
    for _ in range(200):
        if not sweep.running:
            break
        time.sleep(0.05)
    finished = sweep.status()
    assert not finished["running"] and finished["result"]["every_camera"]
    assert sweep_lines(finished)[0].startswith("Every camera checked:")
    stopped = CameraSweep(expanded)
    stopped._stop.set()                                        # a stop before any camera is reached
    from app.intelligence.camera_health import check_every_camera
    value = check_every_camera(expanded, feed="cameras_london", recheck_hours=0, streams=False, stop=stopped._stop)
    assert value["stopped"] and value["checked"] == 0


def test_a_full_check_with_no_camera_network_says_so_instead_of_starting(expanded, tmp_path):  # noqa: F811
    """On a fresh install the full check answered "Testing every public camera now: listing the cameras to check."
    and could only end, in the background, in "No camera network is loaded yet."."""
    from types import SimpleNamespace

    from app.intelligence.camera_health import CameraSweep
    from app.intelligence.store import IntelligenceStore

    sweep = CameraSweep(SimpleNamespace(store=IntelligenceStore(tmp_path / "empty.db")))   # a connection per call
    with pytest.raises(ValueError, match="No camera network is loaded yet"):
        sweep.start()
    assert not sweep.running and sweep.started_at is None
    sweep = CameraSweep(expanded)
    with pytest.raises(ValueError, match="No connected camera network matches 'cameras_nowhere'"):
        sweep.start(feed="cameras_nowhere")
    assert not sweep.running


@pytest.mark.parametrize("text,tool,arguments", [
    ("test every camera", "intelligence_camera_check_all", {}),
    ("test all cameras", "intelligence_camera_check_all", {}),
    ("test all the public cameras", "intelligence_camera_check_all", {}),
    ("check every single camera", "intelligence_camera_check_all", {}),
    ("camera test status", "intelligence_camera_check_status", {}),
    ("how is the camera test going?", "intelligence_camera_check_status", {}),
    ("stop the camera test", "intelligence_camera_check_status", {"stop": True}),
    ("test all cameras in Texas", "intelligence_camera_check", {"query": "Texas"}),
])
def test_asking_for_every_camera_starts_the_full_check(text, tool, arguments):
    assert explore_request(text) == {"tool": tool, "arguments": arguments}


def test_an_outage_on_this_side_marks_no_camera_as_not_working(expanded, monkeypatch):  # noqa: F811
    """Every failed check was recorded as the camera's. Checked while this computer was offline, working cameras were
    passed over for six hours, and a full check would not ask them again for six hours either. A connection failure
    while no name resolves is now nobody's verdict, and a full check stops at the first one."""
    import httpx

    from app.intelligence.camera_health import STREAM, check_every_camera

    london, calls = "cameras_london:JamCams_test", []

    def down(url, *args, **kwargs):
        calls.append(url)
        raise httpx.ConnectError("[Errno 11001] getaddrinfo failed")
    monkeypatch.setattr(expanded.camera_fetcher, "fetch", down)
    expanded.reachable = lambda: False
    with pytest.raises(Exception):
        expanded.camera_frame(london, fresh=True)
    rows = list(expanded.store.latest("cameras_london")["events"].values())
    stream = next(row for row in rows if row["details"].get("video_url"))
    assert expanded.stream_health(stream) is None
    assert expanded.store.camera_health() == {}
    calls.clear()
    swept = check_every_camera(expanded, feed="cameras_london", recheck_hours=0, streams=True, workers=1)
    assert swept["offline"] and swept["stopped"] and swept["checked"] == 0 and len(calls) == 1
    assert "none is marked as not working" in "\n".join(report_lines(swept))
    sampled = check_cameras(expanded, feed="cameras_london", sample=2, streams=1, decode=False)
    assert sampled["error"].startswith("This computer is offline") and sampled["checked"] == 0
    assert report_lines(sampled) == [sampled["error"]]
    assert expanded.store.camera_health() == {}
    # Online, the same failure is the publisher's, recorded as before.
    expanded.reachable = lambda: True
    expanded.__dict__.pop("_reachable_known", None)
    with pytest.raises(Exception):
        expanded.camera_frame(london, fresh=True)
    assert expanded.store.camera_health([london])[london]["verdict"] == "error"
    assert expanded.stream_health(stream) is False
    assert expanded.store.camera_health([stream["id"] + STREAM])[stream["id"] + STREAM]["verdict"] == "stream_dead"


def test_camera_checks_run_side_by_side_and_choose_as_checks_in_turn_would():
    """camera_play checked up to six streams (and four stills) one after another: a run of dead or slow cameras cost
    each check in turn, 33 s in the certification's live run. Side by side, the best-ranked camera that works still
    wins, even when a lower-ranked one answers first."""
    import time

    from app.intelligence.services import ExplorationServices

    def works(row):
        time.sleep(row["delay"])
        return row["works"]

    first = ExplorationServices._first_that_works
    dead = [{"id": f"dead-{index}", "delay": .3, "works": False} for index in range(5)]
    started = time.monotonic()
    assert first([*dead, {"id": "last", "delay": .3, "works": True}], works)["id"] == "last"
    assert time.monotonic() - started < 1.2  # in turn: 1.8 s
    assert first([{"id": "slow", "delay": .3, "works": True}, {"id": "fast", "delay": 0, "works": True}], works)["id"] == "slow"
    assert first(dead[:2], works) is None and first([], works) is None


def test_a_sampled_check_answers_in_time_names_what_it_did_not_finish_and_starts_with_the_stalest(expanded,  # noqa: F811
                                                                                                    monkeypatch):
    """Sampling every network took about 55 s live. The check now answers within its time limit, names the networks it
    did not finish, and starts with the networks checked longest ago, so asking again reaches the rest."""
    import threading
    import time

    from app.intelligence.feeds import BY_KEY

    keys = list(camera_health._networks(expanded, "", ""))
    assert "cameras_london" in keys and len(keys) >= 3
    release, order = threading.Event(), []

    def frame(event_id, fresh=False):  # an instant stand-in for fetching and judging one still
        order.append(event_id.split(":")[0])
        if event_id.startswith("cameras_london:"):
            release.wait(10)  # a publisher that does not answer in time
        return {"publisher_card": False}
    monkeypatch.setattr(expanded, "camera_frame", frame)
    monkeypatch.setattr(camera_health, "CHECK_SECONDS", 1.0)
    try:
        started = time.monotonic()
        value = check_cameras(expanded, sample=1, streams=0, decode=False)
        assert time.monotonic() - started < 4
    finally:
        release.set()
    assert value["not_checked_in_time"] == [BY_KEY["cameras_london"].title]
    assert len(value["networks"]) == len(keys) - 1 and "cameras_london" not in [item["feed"] for item in value["networks"]]
    assert f"1 more network was not finished within 1 s: {BY_KEY['cameras_london'].title}." in "\n".join(
        report_lines(value))
    # One network at a time: every camera checked later than the first run except one network's, checked first now.
    monkeypatch.setattr(camera_health, "CHECK_WORKERS", 1)
    monkeypatch.setattr(camera_health, "CHECK_SECONDS", 30)
    networks = camera_health._networks(expanded, "", "")
    stalest = next(key for key in reversed(keys) if any(row["details"].get("image_url") for row in networks[key]))
    later = (camera_health.now() + timedelta(minutes=1)).isoformat(timespec="seconds")
    for key, rows in networks.items():
        for row in rows if key != stalest else []:
            expanded.store.record_camera(row["id"], key, True, "working", at=later)
    order.clear()
    check_cameras(expanded, sample=1, streams=0, decode=False)
    assert order[0] == stalest
