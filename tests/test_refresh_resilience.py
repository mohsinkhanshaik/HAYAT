"""Feed refresh when this computer is offline, when a publisher asks HAYAT to slow down, and when time runs out."""
import threading
import time
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx

from app.intelligence.feeds import BY_KEY
from app.intelligence.manager import network_failure, rate_limited
from app.intelligence.tools import refresh_line, report
from tests.test_public_intelligence import manager, make_due  # noqa: F401 (the fixture)


def fail_with(target, errors):
    """Make the fake fetcher raise a given error for some feeds."""
    original = target.fetcher.fetch

    def fetch(url, *args, **kwargs):
        from app.intelligence.feeds import BY_KEY
        key = next(key for key, feed in BY_KEY.items() if feed.url == url)
        target.fetcher.calls.append(key)
        if key in errors:
            raise errors[key]
        return original(url, *args, **kwargs)
    target.fetcher.fetch = fetch


def test_failures_are_told_apart():
    assert network_failure(httpx.ConnectTimeout("timed out")) and network_failure(ValueError("Host could not be resolved: x.org"))
    assert not network_failure(RuntimeError("Source unavailable"))
    assert rate_limited(RuntimeError("Client error '429 Too Many Requests'"), "cyber")
    assert rate_limited(ValueError("GDELT returned no article list."), "gdelt_security") and not rate_limited(ValueError("x"), "cyber")


def test_an_outage_skips_the_rest_and_does_not_count_against_the_feeds(manager):  # noqa: F811
    keys = ['earthquakes', 'natural_events', 'cyber', 'space_weather']
    manager.refresh(keys)
    for key in keys:
        make_due(manager, key)
    down = httpx.ConnectTimeout("timed out")
    fail_with(manager, {key: down for key in keys})
    manager.reachable = lambda: False
    calls = len(manager.fetcher.calls)
    result = manager.refresh(keys)
    assert result['offline'] and len(manager.fetcher.calls) - calls == 3  # the fourth feed was never tried
    assert [row['status'] for row in result['sources']] == ['skipped_offline'] * 4
    states = manager.store.states()
    assert all(states[key].get('failures', 0) == 0 for key in keys[:3])  # not penalised for this computer's outage
    retry = datetime.fromisoformat(states['earthquakes']['next_attempt_at'])
    assert 200 < (retry - datetime.now(UTC)).total_seconds() <= 300


def test_failures_while_online_still_count(manager):  # noqa: F811
    keys = ['earthquakes', 'natural_events', 'cyber']
    fail_with(manager, {key: httpx.ConnectTimeout("timed out") for key in keys})
    manager.reachable = lambda: True  # the internet works: these publishers are the ones down
    result = manager.refresh(keys)
    assert not result['offline'] and result['failed'] == 3
    assert all(manager.store.states()[key]['failures'] == 1 for key in keys)


def test_a_publisher_asking_to_slow_down_waits_hours_then_longer(manager):  # noqa: F811
    fail_with(manager, {'cyber': httpx.HTTPStatusError("Client error '429 Too Many Requests'", request=None, response=None)})
    manager.refresh(['cyber'])
    first = manager.store.states()['cyber']
    assert first['cooldown_seconds'] == 3 * 3600
    make_due(manager, 'cyber')
    manager.refresh(['cyber'])
    second = manager.store.states()['cyber']
    assert second['cooldown_seconds'] == 6 * 3600
    wait = (datetime.fromisoformat(second['next_attempt_at']) - datetime.now(UTC)).total_seconds()
    assert 5.9 * 3600 < wait <= 6 * 3600


def test_feeds_download_together_but_one_at_a_time_per_publisher(manager):  # noqa: F811
    """One feed after another, refreshing every feed took 109 to 411 s. Publishers are now read at once, never two
    feeds of one publisher together, and only one publisher until the network has answered (see the outage test)."""
    lock, active, most, alone = threading.Lock(), {}, {"all": 0, "host": 0}, []
    original = manager.fetcher.fetch

    def fetch(url, *args, **kwargs):
        host = urlsplit(url).hostname
        with lock:
            active[host] = active.get(host, 0) + 1
            total = sum(active.values())
            most["all"], most["host"] = max(most["all"], total), max(most["host"], active[host])
            alone.append(total == 1)
        try:
            time.sleep(.15)
            return original(url, *args, **kwargs)
        finally:
            with lock:
                active[host] -= 1
    manager.fetcher.fetch = fetch
    keys = ["earthquakes", "natural_events", "cyber", "space_weather", "geomagnetic_kp", "solar_flares"]
    assert len({urlsplit(BY_KEY[key].url).hostname for key in keys}) == 4  # three of them from one publisher
    result = manager.refresh(keys)
    assert [row["feed"] for row in result["sources"]] == keys  # in the order asked, whatever order they ended in
    assert alone[0] and most["all"] > 1 and most["host"] == 1
    assert result["updated"] == 4 and result["failed"] == 2  # the stand-in has no reply for two of the space feeds


def test_a_refresh_answers_in_time_and_what_it_did_not_finish_is_not_lost(manager, monkeypatch):  # noqa: F811
    """At the time limit a feed still downloading is saved by the next refresh, and never fetched twice meanwhile; a
    feed not started stays due. Neither counts against the feed."""
    from app.intelligence import manager as module

    monkeypatch.setattr(module, "REFRESH_SECONDS", .6)
    held, release, original = [], threading.Event(), manager.fetcher.fetch

    def fetch(url, *args, **kwargs):
        if url == BY_KEY["earthquakes"].url:
            held.append(url)
            release.wait(10)
        return original(url, *args, **kwargs)
    manager.fetcher.fetch = fetch
    try:
        started = time.monotonic()
        first = manager.refresh()
        assert time.monotonic() - started < 3
        assert {row["feed"]: row.get("status") for row in first["sources"]} == {
            "earthquakes": "still_fetching", "natural_events": "not_reached", "cyber": "not_reached",
            "space_weather": "not_reached"}
        assert first["not_reached"] == 3 and first["still_fetching"] == 1 and "stay due" in first["note"]
        assert not manager.store.states()  # nothing counted against any feed
        line = refresh_line(first)
        assert "earthquakes still downloading" in line and "cyber not reached in time, stays due" in line
        assert "recently fetched" not in line and "stored reports" in line
        second = manager.refresh()
        assert {row["feed"]: row.get("status") for row in second["sources"]} == {
            "earthquakes": "still_fetching", "natural_events": "ok", "cyber": "ok", "space_weather": "ok"}
    finally:
        release.set()
    deadline = time.monotonic() + 5
    while not manager._parked and time.monotonic() < deadline:
        time.sleep(.01)
    third = manager.refresh(["earthquakes"])
    assert third["sources"][0]["status"] == "ok" and len(held) == 1  # saved late, and fetched once
    assert manager.dashboard(feed="earthquakes")["total_matching"] == 1


def test_pressing_stop_starts_no_more_feeds_and_holds_nothing_against_them(manager):  # noqa: F811
    """Each fetch used to raise on Stop and was recorded as that feed's failure, feed after feed."""
    from app.models.streaming import cancel_scope

    stop, original = threading.Event(), manager.fetcher.fetch

    def fetch(url, *args, **kwargs):
        stop.set()  # the owner presses Stop while the first feed downloads
        return original(url, *args, **kwargs)
    manager.fetcher.fetch = fetch
    with cancel_scope(stop):
        result = manager.refresh()
    assert len(manager.fetcher.calls) == 1
    assert [row.get("status") for row in result["sources"]].count("not_reached") == 3
    assert not any(state.get("failures") for state in manager.store.states().values())


def test_feeds_are_read_with_the_callers_context_and_a_stop_mid_download_counts_against_none(manager, monkeypatch):  # noqa: F811
    """Feeds used to be read on the caller's thread. On a worker without the caller's context, a refresh the owner
    asked for lost the owner's robots.txt choice (it is decided from the turn and principal), and the fetcher's own
    Stop check saw no Stop."""
    from app.execution import current_context, execution_scope
    from app.intelligence import manager as module
    from app.models.streaming import cancel_scope, check_cancelled

    monkeypatch.setattr(module, "REFRESH_WORKERS", 1)  # one publisher after another: the third never starts
    seen, stop, original = [], threading.Event(), manager.fetcher.fetch

    def fetch(url, *args, **kwargs):
        seen.append((current_context().turn_id, current_context().principal))
        if url == BY_KEY["natural_events"].url:
            stop.set()  # the owner presses Stop as this download starts...
            check_cancelled()  # ...and the fetcher checks for it, as PublicFetcher.fetch does before every request
        return original(url, *args, **kwargs)
    manager.fetcher.fetch = fetch
    with execution_scope(turn_id="turn-7", principal="LOCAL_OWNER"), cancel_scope(stop):
        result = manager.refresh(["earthquakes", "natural_events", "cyber"])
    assert seen == [("turn-7", "LOCAL_OWNER")] * 2  # the third feed was never started
    assert [row.get("status") for row in result["sources"]] == ["ok", "not_reached", "not_reached"]
    assert not any(state.get("failures") for state in manager.store.states().values())
    assert "natural_events" not in manager.store.states()  # stays due: the next refresh starts with it


def test_an_outage_is_recognised_when_fewer_than_three_feeds_are_tried(manager):  # noqa: F811
    """The rule needed three connection failures in a row. A camera network's two catalogs, or a key test's one
    feed, failed to connect during an outage and were recorded as the publishers' failures."""
    keys = ["earthquakes", "natural_events"]
    fail_with(manager, {key: httpx.ConnectTimeout("timed out") for key in keys})
    manager.reachable = lambda: False
    result = manager.refresh(keys)
    assert result["offline"] and [row["status"] for row in result["sources"]] == ["skipped_offline"] * 2
    states = manager.store.states()
    assert all(states[key].get("failures", 0) == 0 for key in keys)
    retry = datetime.fromisoformat(states["earthquakes"]["next_attempt_at"])
    assert 200 < (retry - datetime.now(UTC)).total_seconds() <= 300
    manager.reachable = lambda: True  # the internet works: the same failures are the publishers'
    for key in keys:
        make_due(manager, key)
    assert manager.refresh(keys)["failed"] == 2 and manager.store.states()["earthquakes"]["failures"] == 1


def test_with_no_camera_stored_an_outage_here_is_said_as_such(manager):  # noqa: F811
    """camera_play, with nothing stored, downloads two camera catalogs first. Under a network cut it answered
    "No public camera is available", the cameras' fault, with at most a connection error after it."""
    import pytest

    keys = ("cameras_delaware", "cameras_iowa")
    fail_with(manager, {key: httpx.ConnectTimeout("timed out") for key in keys})
    manager.reachable = lambda: False
    with pytest.raises(ValueError) as refused:
        manager.camera_play()
    assert str(refused.value).startswith("No public camera is stored on this computer yet.")
    assert str(refused.value).endswith("The camera catalogs could not be downloaded: this computer is offline.")
    assert not any(manager.store.states().get(key, {}).get("failures") for key in keys)


def test_a_waiting_feed_reads_as_recently_fetched_only_after_a_good_read(manager):  # noqa: F811
    """Every feed waiting out a cooldown was "recently fetched", including one backing off after a failed read and
    the ones tried while this computer was offline (a second refresh within five minutes of an outage)."""
    manager.refresh(["earthquakes"])  # a good read: it waits out its interval
    fail_with(manager, {"cyber": RuntimeError("Source unavailable")})
    manager.reachable = lambda: True
    assert manager.refresh(["cyber"])["failed"] == 1  # the publisher's failure: it backs off
    outage = ["natural_events", "space_weather", "geomagnetic_kp"]
    fail_with(manager, {key: httpx.ConnectTimeout("timed out") for key in outage})
    manager.reachable = lambda: False
    assert manager.refresh(outage)["offline"]
    calls = len(manager.fetcher.calls)
    result = manager.refresh(["earthquakes", "cyber", *outage])
    assert len(manager.fetcher.calls) == calls  # all waiting: nothing was asked
    assert [row.get("status") for row in result["sources"]] == [None, "waiting_after_failure", *["waiting_after_outage"] * 3]
    assert result["sources"][1]["error"] == "RuntimeError: Source unavailable"
    line = refresh_line(result)
    assert "earthquakes recently fetched" in line and line.count("recently fetched") == 1
    assert "cyber not tried, waiting after a failed read" in line
    assert "natural_events not tried, waiting after this computer was offline" in line
    assert line.endswith("For the feeds not read this time, the answer below uses their stored reports.")
    text = report([{"tool": "intelligence_refresh", "result": {"success": True, "output": result},
                    "verification": {"passed": True}}])
    assert "cyber: not tried, waiting after a failed read" in text and "earthquakes: cached" in text
    assert text.count(": cached") == 1


def test_an_offline_refresh_never_says_a_feed_was_recently_fetched(manager):  # noqa: F811
    keys = ["earthquakes", "natural_events", "cyber", "space_weather"]
    fail_with(manager, {key: httpx.ConnectTimeout("timed out") for key in keys})
    manager.reachable = lambda: False
    result = manager.refresh(keys)
    line = refresh_line(result)
    assert "recently fetched" not in line and "space_weather not tried, this computer is offline" in line
    assert "This computer is offline" in line
    text = report([{"tool": "intelligence_refresh", "result": {"success": True, "output": result},
                    "verification": {"passed": True}}])
    assert "space_weather: not tried, this computer is offline" in text and ": cached" not in text
