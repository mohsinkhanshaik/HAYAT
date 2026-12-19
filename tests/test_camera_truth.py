"""A camera counts as working only on evidence from a real, recent observation (2026-12-12).

Each test pins a fault found in the camera checks (app/intelligence/camera_health.py, services.py):

- a still that does not decode (truncated, corrupted) was recorded as a working camera: only the file's structure was
  verified, and a picture OpenCV could not decode was taken for "not a card";
- a camera seen working weeks ago was listed as working now: only failures expired;
- a check counted an older record as its own observation when the camera's check failed before writing a verdict;
- a stream counted as working from its playlist alone, and a recorded clip from its size alone;
- one network whose check raised ended the whole sampled check, and a full check lost its unsaved verdicts;
- nothing noticed a frozen picture (the same bytes for hours) or one its publisher dates as old.
"""
from __future__ import annotations

from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image

from app.intelligence import camera_health
from app.intelligence.camera_health import (STREAM, UNDECODED, BrokenPicture, check_cameras, check_every_camera,
                                            judge_still, network_states, picture_state, report_lines, verified,
                                            working_now)
from tests import test_intelligence_resources
from tests.test_intelligence_resources import expanded  # noqa: F401 -- fixture


def _noise_jpeg(width: int = 160, height: int = 120, seed: int = 4) -> bytes:
    import random

    noise = random.Random(seed)
    picture = Image.frombytes("RGB", (width, height), bytes(noise.randrange(256) for _ in range(width * height * 3)))
    buffer = BytesIO()
    picture.save(buffer, "JPEG", quality=90)
    return buffer.getvalue()


# ------------------------------------------------------------------ pictures that do not decode
def test_a_truncated_still_is_a_broken_picture_not_a_working_camera():
    whole = _noise_jpeg()
    content, card = picture_state(whole, "cameras_london")
    assert content == whole and card is False
    with pytest.raises(BrokenPicture):
        picture_state(whole[: len(whole) * 6 // 10], "cameras_london")


def test_header_only_bytes_are_a_broken_picture():
    whole = _noise_jpeg()
    with pytest.raises(BrokenPicture):
        picture_state(whole[:700], "cameras_london")


def test_the_full_check_records_a_truncated_still_as_broken(expanded):  # noqa: F811
    expanded.fetcher.image = _noise_jpeg()[:3000]
    value = check_every_camera(expanded, feed="cameras_london", recheck_hours=0, streams=False)
    assert value["working"] == 0 and value["checked"] >= 1
    assert set(value["networks"][0]["verdicts"]) == {"broken_picture"}
    assert "cannot be decoded" in "\n".join(report_lines(value))


def test_the_viewer_records_a_truncated_still_as_broken(expanded):  # noqa: F811
    london = "cameras_london:JamCams_test"
    expanded.fetcher.image = _noise_jpeg()[:3000]
    with pytest.raises(Exception):
        expanded.camera_frame(london, fresh=True)
    record = expanded.store.camera_health([london])[london]
    assert record["verdict"] == "broken_picture" and not record["ok"]


# ------------------------------------------------------------------ old observations are not news
def test_a_camera_seen_working_long_ago_is_not_listed_as_working_now(expanded):  # noqa: F811
    first, second, third = expanded.cameras(feed="cameras_tallinn", limit=3)["cameras"]
    moment = camera_health.now()
    expanded.store.record_camera(first["id"], first["feed"], True, "working", at=(moment - timedelta(days=2)).isoformat())
    expanded.store.record_camera(second["id"], second["feed"], True, "working")
    expanded.store.record_camera(third["id"], third["feed"], False, "card")
    listed = {row["id"]: row for row in expanded.cameras(feed="cameras_tallinn", limit=1000)["cameras"]}
    assert listed[first["id"]]["working"] is None, "a check from two days ago was shown as working now"
    assert listed[first["id"]]["health"].startswith("working, 48 h ago")  # what was seen, and when, is still said
    assert listed[second["id"]]["working"] is True
    assert listed[third["id"]]["working"] is False


def test_working_now_needs_a_recent_verified_picture():
    moment = camera_health.now()
    recent = {"ok": 1, "verdict": "working", "at": (moment - timedelta(hours=1)).isoformat()}
    old = {**recent, "at": (moment - camera_health.WORKING_MEMORY - timedelta(minutes=1)).isoformat()}
    undecoded = {**recent, "verdict": UNDECODED}
    failed = {"ok": 0, "verdict": "card", "at": recent["at"]}
    assert working_now(recent, moment) is True
    assert working_now(old, moment) is None
    assert working_now(undecoded, moment) is None and not verified(undecoded)
    assert working_now(failed, moment) is False
    assert working_now(None, moment) is None


def test_a_check_counts_only_what_it_saw_itself(expanded, monkeypatch):  # noqa: F811
    london = "cameras_london:JamCams_test"
    two_hours_ago = (camera_health.now() - timedelta(hours=2)).isoformat()
    expanded.store.record_camera(london, "cameras_london", True, "working", at=two_hours_ago)

    def fails_before_recording(event_id, fresh=False):
        raise RuntimeError("the check failed before a verdict was written")

    monkeypatch.setattr(expanded, "camera_frame", fails_before_recording)
    value = check_cameras(expanded, feed="cameras_london", sample=5, streams=0, decode=False)
    assert value["working"] == 0 and value["checked"] == 0, "the old record passed for this check's observation"
    assert value["not_observed"] >= 1
    assert "older results are not counted as new ones" in "\n".join(report_lines(value))


# ------------------------------------------------------------------ streams and clips need a decoded frame
def test_hls_without_a_decoded_frame_is_unconfirmed_not_working(expanded):  # noqa: F811
    value = check_cameras(expanded, feed="cameras_delaware", sample=1, streams=1, decode=False)
    network = value["networks"][0]
    assert network["streams_checked"] == 1 and value["undecoded"] == 1
    assert value["working"] == value["checked"] - 1
    assert "no frame was decoded" in "\n".join(report_lines(value))
    rows = list(expanded.store.latest("cameras_delaware")["events"].values())
    stream = next(row for row in rows if row["details"].get("video_url"))
    record = expanded.store.camera_health([stream["id"] + STREAM])[stream["id"] + STREAM]
    assert record["verdict"] == UNDECODED and record["ok"] and not verified(record)
    # Playback is not affected: an answering playlist is still worth trying to play.
    assert expanded.stream_health(stream) is True


def _delaware_stream(manager):
    rows = list(manager.store.latest("cameras_delaware")["events"].values())
    return next(row for row in rows if row["details"].get("video_url"))


def _record(manager, row):
    return manager.store.camera_health([row["id"] + STREAM])[row["id"] + STREAM]


def test_a_decoded_hls_frame_showing_a_scene_makes_the_stream_working(expanded, monkeypatch):  # noqa: F811
    import app.video_workflow
    from app.intelligence import camera_eyes

    asked = []

    def one_frame(url, destination, timeout=30.0):
        asked.append(url)
        destination.write_bytes(_noise_jpeg())

    monkeypatch.setattr(app.video_workflow, "executable", lambda name: "ffmpeg.exe")
    monkeypatch.setattr(camera_eyes, "ffmpeg_frame", one_frame)
    stream = _delaware_stream(expanded)
    assert expanded.stream_health(stream, decode=True) is True
    record = _record(expanded, stream)
    assert verified(record) and record["detail"] == "a frame was decoded and shows a scene"
    assert asked and asked[0].startswith("https://")


def test_an_hls_frame_that_cannot_be_read_makes_the_stream_dead(expanded, monkeypatch):  # noqa: F811
    import app.video_workflow
    from app.intelligence import camera_eyes

    def no_frame(url, destination, timeout=30.0):
        raise ValueError("No frame could be read from the publisher video.")

    monkeypatch.setattr(app.video_workflow, "executable", lambda name: "ffmpeg.exe")
    monkeypatch.setattr(camera_eyes, "ffmpeg_frame", no_frame)
    stream = _delaware_stream(expanded)
    assert expanded.stream_health(stream, decode=True) is False
    assert _record(expanded, stream)["verdict"] == "stream_dead"


def test_without_ffmpeg_an_hls_stream_stays_unconfirmed(expanded, monkeypatch):  # noqa: F811
    import app.video_workflow

    monkeypatch.setattr(app.video_workflow, "executable", lambda name: None)
    stream = _delaware_stream(expanded)
    assert expanded.stream_health(stream, decode=True) is True  # still worth playing
    record = _record(expanded, stream)
    assert record["verdict"] == UNDECODED and "FFmpeg is not installed" in record["detail"] and not verified(record)


def test_network_states_do_not_count_unconfirmed_streams_as_working(expanded):  # noqa: F811
    for index in range(6):
        expanded.store.record_camera(f"cameras_iowa:s{index}{STREAM}", "cameras_iowa", True, UNDECODED)
    state = network_states(expanded.store)["cameras_iowa"]
    assert state["working"] == 0 and state["undecoded"] == 6 and not state["down"]


def test_a_clip_that_does_not_decode_is_not_working(expanded, monkeypatch):  # noqa: F811
    monkeypatch.setattr(test_intelligence_resources, "real_clip", lambda: b"\x00\x00\x00\x18ftypmp42" + bytes(20000))
    rows = list(expanded.store.latest("cameras_london")["events"].values())
    clip = next(row for row in rows if row["details"].get("video_url"))
    assert expanded.stream_health(clip) is False
    record = expanded.store.camera_health([clip["id"] + STREAM])[clip["id"] + STREAM]
    assert record["verdict"] == "stream_dead" and "no frame of it decodes" in record["detail"]


def test_a_clip_that_decodes_is_working(expanded):  # noqa: F811
    rows = list(expanded.store.latest("cameras_london")["events"].values())
    clip = next(row for row in rows if row["details"].get("video_url"))
    assert expanded.stream_health(clip) is True
    assert verified(expanded.store.camera_health([clip["id"] + STREAM])[clip["id"] + STREAM])


# ------------------------------------------------------------------ frozen and stale pictures
def test_a_frozen_picture_is_noticed_after_hours_without_change():
    moment = camera_health.now()
    ok, verdict, detail = judge_still(card=False, digest="ab" * 8, last_modified=None, previous=None, moment=moment)
    assert ok and verdict == "working" and detail.startswith("picture abababababababab since ")
    earlier = moment - timedelta(hours=4)
    previous = {"ok": 1, "verdict": "working", "detail": f"picture {'ab' * 8} since {earlier.isoformat(timespec='seconds')}"}
    ok, verdict, detail = judge_still(card=False, digest="ab" * 8, last_modified=None, previous=previous, moment=moment)
    assert not ok and verdict == "frozen" and "unchanged for 4 h" in detail
    # A new picture is a live camera again, and the freeze is remembered from where it began while it lasts.
    assert judge_still(card=False, digest="cd" * 8, last_modified=None, previous=previous, moment=moment)[1] == "working"
    frozen = {"ok": 0, "verdict": "frozen", "detail": detail}
    assert judge_still(card=False, digest="ab" * 8, last_modified=None, previous=frozen, moment=moment)[1] == "frozen"
    within = {**previous, "detail": f"picture {'ab' * 8} since {(moment - timedelta(hours=1)).isoformat(timespec='seconds')}"}
    assert judge_still(card=False, digest="ab" * 8, last_modified=None, previous=within, moment=moment)[1] == "working"


def test_a_picture_the_publisher_dates_as_old_is_stale():
    from email.utils import format_datetime

    moment = camera_health.now()
    old = format_datetime(moment - timedelta(days=3), usegmt=True)
    ok, verdict, detail = judge_still(card=False, digest="ef" * 8, last_modified=old, previous=None, moment=moment)
    assert not ok and verdict == "stale" and "72 h ago" in detail
    fresh = format_datetime(moment - timedelta(minutes=5), usegmt=True)
    assert judge_still(card=False, digest="ef" * 8, last_modified=fresh, previous=None, moment=moment)[1] == "working"
    assert judge_still(card=False, digest="ef" * 8, last_modified="not a date", previous=None, moment=moment)[1] == "working"
    assert camera_health.last_modified(SimpleNamespace(headers={"Last-Modified": old})) == old


def test_the_viewer_shows_a_frozen_picture_marked_and_records_it(expanded):  # noqa: F811
    london = "cameras_london:JamCams_test"
    first = expanded.camera_frame(london, fresh=True)
    record = expanded.store.camera_health([london])[london]
    assert record["verdict"] == "working" and record["detail"].startswith(f"picture {first['picture_digest']} since ")
    earlier = (camera_health.now() - timedelta(hours=5)).isoformat(timespec="seconds")
    expanded.store.record_camera(london, "cameras_london", True, "working", f"picture {first['picture_digest']} since {earlier}")
    again = expanded.camera_frame(london, fresh=True)
    assert again["stale"] and again["freshness_verdict"] == "frozen" and "unchanged for 5 h" in again["stale_reason"]
    record = expanded.store.camera_health([london])[london]
    assert record["verdict"] == "frozen" and not record["ok"]


# ------------------------------------------------------------------ one fault does not end a check
def _two_networks(manager):
    return {key: list((manager.store.latest(key) or {})["events"].values()) for key in ("cameras_london", "cameras_delaware")}


def test_a_fault_while_checking_one_network_does_not_end_the_check(expanded, monkeypatch):  # noqa: F811
    monkeypatch.setattr(camera_health, "_networks", lambda manager, feed, query: _two_networks(manager))
    real = expanded.stream_health

    def broken_for_delaware(row, decode=False, timeout=4):
        if row["feed"] == "cameras_delaware":
            raise RuntimeError("a fault in HAYAT's own stream check")
        return real(row, decode=decode, timeout=timeout)

    monkeypatch.setattr(expanded, "stream_health", broken_for_delaware)
    value = check_cameras(expanded, sample=1, streams=1, decode=False)
    assert [item["feed"] for item in value["networks"]] == ["cameras_london"]
    assert list(value["not_checked_error"]) and "fault on HAYAT's side" in "\n".join(report_lines(value))


def test_a_full_check_keeps_its_verdicts_when_stream_checks_fail(expanded, monkeypatch):  # noqa: F811
    def broken(row, decode=False, timeout=4):
        raise RuntimeError("a fault in HAYAT's own stream check")

    monkeypatch.setattr(expanded, "stream_health", broken)
    value = check_every_camera(expanded, feed="cameras_london", recheck_hours=0, streams=True)
    assert value["not_checked_error"] >= 1
    assert value["working"] >= 1 and value["working"] == value["checked"]  # the stills, recorded
    rows = list(expanded.store.latest("cameras_london")["events"].values())
    streams = [row["id"] + STREAM for row in rows if row["details"].get("video_url")]
    assert expanded.store.camera_health(streams) == {}, "a fault on HAYAT's side was recorded against a camera"
