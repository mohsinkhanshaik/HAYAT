"""Orbits from sources HAYAT may read: NASA's ISS ephemeris and two-line elements, computed on this computer.

The fixture is the start of NASA/JSC's ISS ephemeris of 4 December 2026 (U.S. public domain)."""
from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import pytest

from app.intelligence import orbits

OEM = """CCSDS_OEM_VERS = 2.0
CREATION_DATE  = 2026-12-04T21:27:28.622
ORIGINATOR     = NASA/JSC/FOD/TOPO

META_START
OBJECT_NAME          = ISS
OBJECT_ID            = 1998-067-A
CENTER_NAME          = Earth
REF_FRAME            = EME2000
TIME_SYSTEM          = UTC
START_TIME           = 2026-12-04T12:00:00.000
USEABLE_START_TIME   = 2026-12-04T12:00:00.000
USEABLE_STOP_TIME    = 2026-12-04T12:12:00.000
STOP_TIME            = 2026-12-04T12:12:00.000
META_STOP

COMMENT Orbits start at the ascending node epoch
2026-12-04T12:00:00.000 -3439.960504700850 -3514.320228331340 4675.675449786010 6.60543032277921 -2.64182495691606 2.86254050433212
2026-12-04T12:04:00.000 -1748.596214831410 -4012.559478597880 5183.408015347000 7.40300584742321 -1.48479339234509 1.34264067151087
2026-12-04T12:08:00.000 70.206712282998 -4218.353346263840 5312.284877243700 7.66095317821104 -0.21967277375734 -0.27525303881355
2026-12-04T12:12:00.000 1883.883471400180 -4116.713859502560 5052.891811846320 7.36053841139170 1.06151386884728 -1.87312632931804
"""
#: ISS elements of 6 December 2026 as SatNOGS DB served them (original source Space-Track.org).
TLE = ("0 ISS (ZARYA)", "1 25544U 98067A   26340.68150793  .00008806  00000-0  16342-3 0  9995",
       "2 25544  51.6301 166.4151 0007316 101.7920 258.3889 15.49753518598495")


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def test_the_ephemeris_is_read_with_its_usable_span_and_exact_at_each_sample():
    ephemeris = orbits.parse_oem(OEM)
    assert (ephemeris.object_name, len(ephemeris.times)) == ("ISS", 4)
    assert ephemeris.created == at("2026-12-04T21:27:28.622")
    assert ephemeris.covers(at("2026-12-04T12:06:00")) and not ephemeris.covers(at("2026-12-04T12:13:00"))
    assert ephemeris.position_j2000(at("2026-12-04T12:04:00")) == pytest.approx(
        (-1748.596214831410, -4012.559478597880, 5183.408015347000), abs=1e-9)
    with pytest.raises(ValueError, match="outside the ephemeris"):
        ephemeris.position_j2000(at("2026-12-05T00:00:00"))


def test_interpolation_between_samples_follows_the_orbit():
    """Leave out the 12:04 sample and interpolate it from 12:00 and 12:08: eight minutes apart it is still within a
    few km (four minutes apart, as published, the error is about sixteen times smaller)."""
    ephemeris = orbits.parse_oem(OEM)
    times, states = ephemeris.times, ephemeris.states
    guess = orbits.hermite(times[0], states[0], times[2], states[2], times[1])
    assert math.dist(guess, states[1][:3]) < 3.0
    straight = tuple((a + b) / 2 for a, b in zip(states[0][:3], states[2][:3]))
    assert math.dist(straight, states[1][:3]) > 50, "a straight line would cut far inside the orbit"


def test_precession_turns_j2000_into_the_mean_equator_of_date():
    vector = (6778.0, 0.0, 0.0)
    assert orbits.precess_j2000(vector, 2451545.0) == pytest.approx(vector, abs=1e-9)  # J2000 itself: no change
    moved = orbits.precess_j2000(vector, 2461381.5)  # 7 December 2026
    assert math.hypot(*moved) == pytest.approx(6778.0, rel=1e-12)  # a rotation keeps lengths
    angle = math.degrees(math.acos(sum(a * b for a, b in zip(vector, moved)) / 6778.0 ** 2))
    assert 0.33 < angle < 0.41, "about 50.3 arcseconds a year for 26.9 years"


def test_two_line_elements_keep_their_lines_epoch_and_source_and_propagate():
    record = orbits.tle_record(*TLE, orbits.SATNOGS_SOURCE)
    assert (record["OBJECT_NAME"], record["NORAD_CAT_ID"], record["ELEMENTS_SOURCE"]) == (
        "ISS (ZARYA)", 25544, orbits.SATNOGS_SOURCE)
    assert record["EPOCH"].startswith("2026-12-06T16:21")
    assert orbits.element_age(record, at("2026-12-08T16:21:22")) == pytest.approx(2.0, abs=0.01)
    propagator = orbits.satellite(record)
    error, position, _velocity = propagator.sgp4(2461381.0, 0.18)
    assert error == 0 and 6650 < math.hypot(*position) < 6800  # the station's orbit radius


def test_an_ephemeris_in_another_frame_or_without_vectors_is_refused():
    with pytest.raises(ValueError, match="frame"):
        orbits.parse_oem(OEM.replace("REF_FRAME            = EME2000", "REF_FRAME            = ITRF"))
    with pytest.raises(ValueError, match="no state vectors"):
        orbits.parse_oem("\n".join(line for line in OEM.splitlines() if not line.startswith("2026")))


def test_ephemeris_and_elements_agree_where_both_apply():
    """The same moment from both sources, through the frames HAYAT uses: NASA's sample at 12:04 on 4 December and the
    elements of 6 December propagated back 52 hours agree to 0.66 km (15.4 km if J2000 were used as TEME)."""
    from app.intelligence.explore import _julian, to_ecef

    ephemeris = orbits.parse_oem(OEM)
    moment = at("2026-12-04T12:04:00")
    jd, fraction = _julian(moment)
    from_nasa = to_ecef(ephemeris.position_of_date(moment, jd + fraction), jd + fraction)
    error, position, _velocity = orbits.satellite(orbits.tle_record(*TLE, orbits.SATNOGS_SOURCE)).sgp4(jd, fraction)
    from_elements = to_ecef(position, jd + fraction)
    assert error == 0 and math.dist(from_nasa, from_elements) < 2.0
    unprecessed = to_ecef(ephemeris.position_j2000(moment), jd + fraction)
    assert math.dist(unprecessed, from_elements) > 10.0
    assert timedelta(days=1) < at("2026-12-06T16:21:22") - moment < timedelta(days=3)


def test_the_source_made_from_newer_data_is_used_for_each_moment():
    ephemeris = orbits.parse_oem(OEM)                                   # made 4 December 21:27
    fresh = orbits.tle_record(*TLE, orbits.SATNOGS_SOURCE)              # epoch 6 December 16:21
    older = {**fresh, "EPOCH": "2026-12-01T00:00:00.000000"}
    inside, outside = at("2026-12-04T12:06:00"), at("2026-12-20T00:00:00")
    assert orbits.newer_source(ephemeris, fresh, inside) == "elements"
    assert orbits.newer_source(ephemeris, older, inside) == "ephemeris"
    assert orbits.newer_source(ephemeris, None, inside) == "ephemeris"
    assert orbits.newer_source(ephemeris, older, outside) == "elements"  # the file does not reach that far
    assert orbits.newer_source(None, None, inside) == ""


# ------------------------------------------------------------------ the satellite tools, when CelesTrak may not be read
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
REFUSED = "robots.txt disallows retrieval"


class FrozenClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz else NOW.replace(tzinfo=None)


class Fetcher:
    """Answers by URL prefix; anything else is refused the way CelesTrak's robots.txt refuses it."""

    def __init__(self, answers):
        self.answers, self.urls = answers, []

    def fetch(self, url, max_bytes=0, accept=None, *args, **kwargs):
        from types import SimpleNamespace
        import json as _json

        self.urls.append(url)
        for prefix, value in self.answers.items():
            if url.startswith(prefix):
                content = value if isinstance(value, bytes) else _json.dumps(value).encode()
                return SimpleNamespace(content=content, final_url=url)
        raise PermissionError(f"{REFUSED}: {url}")


@pytest.fixture
def frozen(monkeypatch):
    from app.intelligence import explore as module

    monkeypatch.setattr(module, "datetime", FrozenClock)
    return module


def service(tmp_path, answers):
    from app.intelligence.explore import Explore

    return Explore(Fetcher(answers), tmp_path / "explore",
                   lambda place: {"name": "London", "latitude": 51.5, "longitude": -0.12, "country_code": "GB"})


SATNOGS = [{"tle0": TLE[0], "tle1": TLE[1], "tle2": TLE[2], "tle_source": "Space-Track.org"}]


def test_with_celestrak_refused_the_stations_come_from_satnogs_and_say_so(tmp_path, frozen):
    explore = service(tmp_path, {"https://db.satnogs.org/api/tle/": SATNOGS})
    overhead = explore.satellites_overhead("London", "stations", min_elevation=-90)
    assert overhead["count"] >= 1 and "SatNOGS DB (CC BY-SA 4.0), from Space-Track.org" in overhead["source"]
    assert any(url.startswith("https://celestrak.org/") for url in explore.fetcher.urls)  # asked first, refused


def test_a_held_copy_is_used_with_its_age_when_celestrak_is_refused(tmp_path, frozen):
    import json as _json
    import os

    from tests.test_explore import ISS

    explore = service(tmp_path, {})
    held = tmp_path / "explore" / "cache" / "celestrak-visual.json"
    held.parent.mkdir(parents=True, exist_ok=True)
    held.write_text(_json.dumps([{**ISS, "EPOCH": (NOW - timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%S.%f")}]),
                    encoding="utf-8")
    five_hours_ago = held.stat().st_mtime - 5 * 3600
    os.utime(held, (five_hours_ago, five_hours_ago))
    overhead = explore.satellites_overhead("London", "visual", min_elevation=-90)
    assert overhead["count"] == 1 and "CelesTrak elements held for 5 hours" in overhead["source"]


def oem_around(moment, hours=30):
    """An ephemeris covering the frozen day, made from the elements (frame details do not matter for this test)."""
    lines = ["CCSDS_OEM_VERS = 2.0", f"CREATION_DATE  = {(moment - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%S')}",
             "META_START", "OBJECT_NAME          = ISS", "REF_FRAME            = EME2000", "TIME_SYSTEM          = UTC",
             "META_STOP"]
    propagator = orbits.satellite(orbits.tle_record(*TLE, "test"))
    from app.intelligence.explore import _julian

    for step in range(int(hours * 15)):
        when = moment - timedelta(hours=2) + timedelta(minutes=4 * step)
        error, position, velocity = propagator.sgp4(*_julian(when))
        lines.append(when.strftime("%Y-%m-%dT%H:%M:%S.000 ") + " ".join(f"{value:.6f}" for value in (*position, *velocity)))
    return "\n".join(lines).encode()


def test_the_iss_passes_come_from_nasa_s_trajectory_when_no_elements_can_be_read(tmp_path, frozen):
    explore = service(tmp_path, {orbits.NASA_ISS_OEM: oem_around(NOW)})
    passes = explore.satellite_pass("London", "ISS", days=1)
    assert passes["source"].startswith(orbits.NASA_ISS_SOURCE) and passes["satellite"] == "ISS (ZARYA)"
    assert passes["passes"], "a day over London has ISS passes"
    assert passes["elements_epoch"] is None


def test_with_nothing_readable_the_answer_says_why_and_what_else_works(tmp_path, frozen):
    explore = service(tmp_path, {})
    with pytest.raises(ValueError, match="robots.txt does not allow automated downloads") as refused:
        explore.satellites_overhead("London", "visual")
    assert "Ask for it yourself" in str(refused.value) and "ISS" in str(refused.value)
    with pytest.raises(ValueError, match="robots.txt"):
        explore.satellite_pass("London", "Hubble", days=1)
