"""Where a satellite is, from sources HAYAT may read, computed on this computer.

HAYAT has always propagated orbits itself (SGP4 from published elements). What it could not do lawfully was fetch the
elements: CelesTrak's robots.txt disallows every element download (``/NORAD/elements/gp*.php``, ``*.txt``, ``*.csv``),
so unattended work (the live map, background refreshes, the certification's live sweep) is refused, and only a request
the owner made explicitly, with their robots.txt choice, may read it. This module adds sources that allow automated
reading, and says which one every answer came from:

* **NASA/JSC ISS ephemeris** (OEM, CCSDS Orbit Ephemeris Message; NASA's data catalogue lists it as U.S. public
  domain): NASA's own predicted trajectory for fifteen days, position and velocity every four minutes, republished
  every few days on a public bucket. The station's position is interpolated from it (cubic Hermite with the given
  velocities, on the order of 100 m between samples). It is a prediction too: checked on 7 December 2026 against
  SGP4 on the elements of 6 December, the file of 4 December agreed to 0.66 km at its own start, 3 km on the 6th and
  10-17 km on the 7th and 8th. So for each moment the source with the newer data is used (``newer_source``).
* **SatNOGS DB** (Libre Space Foundation; robots.txt disallows only ``/admin/``; data under CC BY-SA 4.0): orbital
  elements of satellites with radio transmitters, the ISS among them, each marked with its original source
  (usually Space-Track.org). Not every bright satellite transmits, so this is not CelesTrak's "brightest" list.
* **Elements already held**: elements HAYAT fetched earlier stay usable for days. They are propagated with their age
  stated, because SGP4's error grows with it (``ELEMENT_ERROR_KM_PER_DAY``).

The ephemeris is in the EME2000 (J2000) frame; SGP4 positions are in TEME, which HAYAT turns Earth-fixed by sidereal
time. The ephemeris is first precessed to the mean equator and equinox of date (IAU 1976), which leaves nutation, under
a kilometre at the station's distance, instead of the ~35 km of using J2000 positions as if they were TEME.
"""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

NASA_ISS_OEM = "https://nasa-public-data.s3.amazonaws.com/iss-coords/current/ISS_OEM/ISS.OEM_J2K_EPH.txt"
NASA_ISS_SOURCE = "NASA/JSC ISS trajectory ephemeris (public domain)"
SATNOGS_TLE = "https://db.satnogs.org/api/tle/?format=json&norad_cat_id={norad}"
SATNOGS_SOURCE = "SatNOGS DB (CC BY-SA 4.0)"
ISS_NORAD = 25544
#: How far SGP4 drifts from the truth per day of element age, for a low orbit: a rough planning figure (low orbits
#: under drag drift faster; the stated error is a scale, not a bound).
ELEMENT_ERROR_KM_PER_DAY = 3.0
#: Ephemeris samples further apart than this are not interpolated across (a gap in the file).
LONGEST_GAP_SECONDS = 600.0


@dataclass(frozen=True)
class Ephemeris:
    """State vectors (km, km/s, EME2000) at UTC times, with the span the publisher says is usable."""

    object_name: str
    created: datetime | None
    usable_from: datetime
    usable_until: datetime
    times: tuple[float, ...]                       # UTC epoch seconds, increasing
    states: tuple[tuple[float, ...], ...]          # (x, y, z, vx, vy, vz)

    def covers(self, moment: datetime) -> bool:
        stamp = moment.timestamp()
        return (self.usable_from.timestamp() <= stamp <= self.usable_until.timestamp()
                and self.times[0] <= stamp <= self.times[-1])

    def position_j2000(self, moment: datetime) -> tuple[float, float, float]:
        """Interpolated position (km, EME2000); ValueError outside the usable span or across a gap."""
        if not self.covers(moment):
            raise ValueError(f"{moment.isoformat()} is outside the ephemeris ({self.usable_from.isoformat()} to "
                             f"{self.usable_until.isoformat()})")
        stamp = moment.timestamp()
        index = min(max(bisect.bisect_right(self.times, stamp) - 1, 0), len(self.times) - 2)
        t0, t1 = self.times[index], self.times[index + 1]
        if t1 - t0 > LONGEST_GAP_SECONDS:
            raise ValueError("the ephemeris has a gap at that time")
        return hermite(t0, self.states[index], t1, self.states[index + 1], stamp)

    def position_of_date(self, moment: datetime, julian: float) -> tuple[float, float, float]:
        """Position (km) in the mean equator and equinox of date, ready for sidereal rotation to Earth-fixed."""
        return precess_j2000(self.position_j2000(moment), julian)


def _utc(text: str) -> datetime:
    value = datetime.fromisoformat(text.strip().replace("Z", ""))
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def parse_oem(text: str) -> Ephemeris:
    """A CCSDS OEM (KVN text) with one segment of position and velocity lines; ValueError when it is not one."""
    header: dict[str, str] = {}
    times: list[float] = []
    states: list[tuple[float, ...]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("COMMENT") or line in ("META_START", "META_STOP"):
            continue
        if "=" in line:
            key, _, value = line.partition("=")
            header.setdefault(key.strip(), value.strip())
            continue
        parts = line.split()
        if len(parts) == 7:
            try:
                stamp = _utc(parts[0]).timestamp()
                values = tuple(float(part) for part in parts[1:])
            except ValueError:
                continue
            if not times or stamp > times[-1]:
                times.append(stamp)
                states.append(values)
    if header.get("REF_FRAME", "EME2000") not in ("EME2000", "J2000") or header.get("TIME_SYSTEM", "UTC") != "UTC":
        raise ValueError(f"unsupported ephemeris frame or time system: {header.get('REF_FRAME')}/{header.get('TIME_SYSTEM')}")
    if len(times) < 2:
        raise ValueError("no state vectors in the ephemeris")
    start = _utc(header.get("USEABLE_START_TIME") or header.get("START_TIME") or datetime.fromtimestamp(times[0], UTC).isoformat())
    stop = _utc(header.get("USEABLE_STOP_TIME") or header.get("STOP_TIME") or datetime.fromtimestamp(times[-1], UTC).isoformat())
    created = _utc(header["CREATION_DATE"]) if header.get("CREATION_DATE") else None
    return Ephemeris(header.get("OBJECT_NAME", "?"), created, start, stop, tuple(times), tuple(states))


def hermite(t0: float, state0: tuple[float, ...], t1: float, state1: tuple[float, ...],
            t: float) -> tuple[float, float, float]:
    """Cubic Hermite interpolation of position between two states (position and velocity) at times t0 < t1."""
    span = t1 - t0
    s = (t - t0) / span
    h00, h10 = 2 * s ** 3 - 3 * s ** 2 + 1, s ** 3 - 2 * s ** 2 + s
    h01, h11 = -2 * s ** 3 + 3 * s ** 2, s ** 3 - s ** 2
    return tuple(h00 * state0[axis] + h10 * span * state0[axis + 3] + h01 * state1[axis] + h11 * span * state1[axis + 3]
                 for axis in range(3))  # type: ignore[return-value]


def precess_j2000(vector: tuple[float, float, float], julian: float) -> tuple[float, float, float]:
    """IAU 1976 precession from J2000 to the mean equator and equinox of date (UTC used for TT: seconds of time)."""
    t = (julian - 2451545.0) / 36525.0
    arcsecond = math.pi / (180 * 3600)
    zeta = (2306.2181 * t + 0.30188 * t * t + 0.017998 * t ** 3) * arcsecond
    z = (2306.2181 * t + 1.09468 * t * t + 0.018203 * t ** 3) * arcsecond
    theta = (2004.3109 * t - 0.42665 * t * t - 0.041833 * t ** 3) * arcsecond
    cz, sz, ct, st, cZ, sZ = math.cos(zeta), math.sin(zeta), math.cos(theta), math.sin(theta), math.cos(z), math.sin(z)
    matrix = (
        (cZ * ct * cz - sZ * sz, -cZ * ct * sz - sZ * cz, -cZ * st),
        (sZ * ct * cz + cZ * sz, -sZ * ct * sz + cZ * cz, -sZ * st),
        (st * cz, -st * sz, ct),
    )
    x, y, w = vector
    return tuple(row[0] * x + row[1] * y + row[2] * w for row in matrix)  # type: ignore[return-value]


def element_age(record: dict[str, Any], now: datetime) -> float | None:
    """Days since the elements' epoch (OMM ``EPOCH``), or None when the record has none."""
    epoch = record.get("EPOCH")
    if not epoch:
        return None
    try:
        return max(0.0, (now - _utc(str(epoch))).total_seconds() / 86400)
    except ValueError:
        return None


def tle_record(name: str, line1: str, line2: str, source: str) -> dict[str, Any]:
    """A two-line element set as a record like CelesTrak's: OBJECT_NAME, NORAD_CAT_ID, EPOCH (for its age), the two
    lines themselves (``satellite()`` propagates them exactly as written) and where they came from."""
    from sgp4.api import Satrec

    propagator = Satrec.twoline2rv(line1, line2)
    year = propagator.epochyr + (2000 if propagator.epochyr < 57 else 1900)
    epoch = datetime(year, 1, 1, tzinfo=UTC).timestamp() + (propagator.epochdays - 1) * 86400
    return {"OBJECT_NAME": name.removeprefix("0 ").strip(), "NORAD_CAT_ID": propagator.satnum,
            "EPOCH": datetime.fromtimestamp(epoch, UTC).isoformat(timespec="microseconds").replace("+00:00", ""),
            "TLE_LINE1": line1, "TLE_LINE2": line2, "ELEMENTS_SOURCE": source}


def satellite(record: dict[str, Any]) -> Any:
    """An SGP4 propagator from a record: the two lines when it has them, otherwise its OMM fields (CelesTrak's JSON)."""
    from sgp4.api import Satrec

    if record.get("TLE_LINE1") and record.get("TLE_LINE2"):
        return Satrec.twoline2rv(record["TLE_LINE1"], record["TLE_LINE2"])
    from sgp4 import omm

    propagator = Satrec()
    omm.initialize(propagator, record)
    return propagator


def newer_source(ephemeris: Ephemeris | None, record: dict[str, Any] | None, moment: datetime) -> str:
    """"ephemeris" or "elements": whichever was made from newer data and applies at ``moment``; "" for neither.

    An ephemeris is dated by its creation, elements by their epoch. Both are predictions that drift as they age
    (module docstring), so the newer one is the better guess."""
    if ephemeris is None or not ephemeris.covers(moment):
        return "elements" if record else ""
    if not record or not record.get("EPOCH"):
        return "ephemeris"
    made = ephemeris.created or ephemeris.usable_from
    return "elements" if _utc(str(record["EPOCH"])) > made else "ephemeris"
