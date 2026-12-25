"""Where the Sun and the Moon stand: phases, seasons, eclipses, sunrise and sunset, worked out on this computer.

"When is the next total solar eclipse?" was answered "August 12, 2026", four months after that day had passed, from a page
that listed it (2026-12-22). None of this needs a page: the positions follow from published series, so the answer is computed.

The series are those of Jean Meeus, *Astronomical Algorithms* (2nd edition): the Moon's 120 largest terms (chapter 47, about
10 arc-seconds), the Earth's from VSOP87 (chapter 32 and appendix III, about 1 arc-second), nutation and sidereal time
(chapters 12 and 22). The book's own worked examples are tests. An eclipse is found from the shadow itself: the line through the
Sun and the Moon, the width of the Moon's cone where it meets the Earth, and the ground the Earth turns under it.

Times in here are Julian days. `tt` is dynamical time, the clock the planets keep; `ut` is the time people use. They differ by
about 69 seconds (`delta_t`).
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache

RAD = math.pi / 180
EARTH_KM, FLATTENING = 6378.137, 1 / 298.257223563
AU_KM, SUN_KM = 149_597_870.7, 696_000.0
#: The Moon's radius in Earth radii: over its hills for the partial shadow, over its valleys for the full one (as NASA's lists use).
MOON_K, MOON_K_FULL = .2725076, .272281
MONTH = 29.530588861                                                     # mean days from one new moon to the next

#: D, M, M', F, then the longitude's sine term (millionths of a degree) and the distance's cosine term (metres).
_MOON_LR = """0 0 1 0 6288774 -20905355|2 0 -1 0 1274027 -3699111|2 0 0 0 658314 -2955968|0 0 2 0 213618 -569925|0 1 0 0 -185116 48888|
0 0 0 2 -114332 -3149|2 0 -2 0 58793 246158|2 -1 -1 0 57066 -152138|2 0 1 0 53322 -170733|2 -1 0 0 45758 -204586|0 1 -1 0 -40923 -129620|
1 0 0 0 -34720 108743|0 1 1 0 -30383 104755|2 0 0 -2 15327 10321|0 0 1 2 -12528 0|0 0 1 -2 10980 79661|4 0 -1 0 10675 -34782|
0 0 3 0 10034 -23210|4 0 -2 0 8548 -21636|2 1 -1 0 -7888 24208|2 1 0 0 -6766 30824|1 0 -1 0 -5163 -8379|1 1 0 0 4987 -16675|
2 -1 1 0 4036 -12831|2 0 2 0 3994 -10445|4 0 0 0 3861 -11650|2 0 -3 0 3665 14403|0 1 -2 0 -2689 -7003|2 0 -1 2 -2602 0|
2 -1 -2 0 2390 10056|1 0 1 0 -2348 6322|2 -2 0 0 2236 -9884|0 1 2 0 -2120 5751|0 2 0 0 -2069 0|2 -2 -1 0 2048 -4950|
2 0 1 -2 -1773 4130|2 0 0 2 -1595 0|4 -1 -1 0 1215 -3958|0 0 2 2 -1110 0|3 0 -1 0 -892 3258|2 1 1 0 -810 2616|4 -1 -2 0 759 -1897|
0 2 -1 0 -713 -2117|2 2 -1 0 -700 2354|2 1 -2 0 691 0|2 -1 0 -2 596 0|4 0 1 0 549 -1423|0 0 4 0 537 -1117|4 -1 0 0 520 -1571|
1 0 -2 0 -487 -1739|2 1 0 -2 -399 0|0 0 2 -2 -381 -4421|1 1 1 0 351 0|3 0 -2 0 -340 0|4 0 -3 0 330 0|2 -1 2 0 327 0|
0 2 1 0 -323 1165|1 1 -1 0 299 0|2 0 3 0 294 0|2 0 -1 -2 0 8752"""
#: D, M, M', F, then the latitude's sine term (millionths of a degree).
_MOON_B = """0 0 0 1 5128122|0 0 1 1 280602|0 0 1 -1 277693|2 0 0 -1 173237|2 0 -1 1 55413|2 0 -1 -1 46271|2 0 0 1 32573|0 0 2 1 17198|
2 0 1 -1 9266|0 0 2 -1 8822|2 -1 0 -1 8216|2 0 -2 -1 4324|2 0 1 1 4200|2 1 0 -1 -3359|2 -1 -1 1 2463|2 -1 0 1 2211|2 -1 -1 -1 2065|
0 1 -1 -1 -1870|4 0 -1 -1 1828|0 1 0 1 -1794|0 0 0 3 -1749|0 1 -1 1 -1565|1 0 0 1 -1491|0 1 1 1 -1475|0 1 1 -1 -1410|0 1 0 -1 -1344|
1 0 0 -1 -1335|0 0 3 1 1107|4 0 0 -1 1021|4 0 -1 1 833|0 0 1 -3 777|4 0 -2 1 671|2 0 0 -3 607|2 0 2 -1 596|2 -1 1 -1 491|
2 0 -2 1 -451|0 0 3 -1 439|2 0 2 1 422|2 0 -3 -1 421|2 1 -1 1 -366|2 1 0 1 -351|4 0 0 1 331|2 -1 1 1 315|2 -2 0 -1 302|
0 0 1 3 -283|2 1 1 -1 -229|1 1 0 -1 223|1 1 0 1 223|0 1 -2 -1 -220|2 1 -1 -1 -220|1 0 1 1 -185|2 -1 -2 -1 181|0 1 2 1 -177|
4 0 -2 -1 176|4 -1 -1 -1 166|1 0 1 -1 -164|4 0 1 -1 132|1 0 -1 -1 -119|4 -1 0 -1 115|2 -2 0 1 107"""
#: The Earth's longitude and distance (VSOP87): amplitude, phase, frequency.
_EARTH_L = ("""175347046 0 0|3341656 4.6692568 6283.07585|34894 4.6261 12566.1517|3497 2.7441 5753.3849|3418 2.8289 3.5231|3136 3.6277 77713.7715|
2676 4.4181 7860.4194|2343 6.1352 3930.2097|1324 .7425 11506.7698|1273 2.0371 529.691|1199 1.1096 1577.3435|990 5.233 5884.927|
902 2.045 26.298|857 3.508 398.149|780 1.179 5223.694|753 2.533 5507.553|505 4.583 18849.228|492 4.205 775.523|357 2.92 .067|
317 5.849 11790.629|284 1.899 796.298|271 .315 10977.079|243 .345 5486.778|206 4.806 2544.314|205 1.869 5573.143|202 2.458 6069.777|
156 .833 213.299|132 3.411 2942.463|126 1.083 20.775|115 .645 .98|103 .636 4694.003|102 .976 15720.839|102 4.267 7.114|99 6.21 2146.17|
98 .68 155.42|86 5.98 161000.69|85 1.3 6275.96|85 3.67 71430.7|80 1.81 17260.15|79 3.04 12036.46|75 1.76 5088.63|74 3.5 3154.69|
74 4.68 801.82|70 .83 9437.76|62 3.98 8827.39|61 1.82 7084.9|57 2.78 6286.6|56 4.39 14143.5|56 3.47 6279.55|52 .19 12139.55|
52 1.33 1748.02|51 .28 5856.48|49 .49 1194.45|41 5.37 8429.24|41 2.4 19651.05|39 6.17 10447.39|37 6.04 10213.29|37 2.57 1059.38|
36 1.71 2352.87|36 1.78 6812.77|33 .59 17789.85|30 .44 83996.85|30 2.74 1349.87|25 3.16 4690.48""",
            """628331966747 0 0|206059 2.678235 6283.07585|4303 2.6351 12566.1517|425 1.59 3.523|119 5.796 26.298|109 2.966 1577.344|
93 2.59 18849.23|72 1.14 529.69|68 1.87 398.15|67 4.41 5507.55|59 2.89 5223.69|56 2.17 155.42|45 .4 796.3|36 .47 775.52|29 2.65 7.11|
21 5.34 .98|19 1.85 5486.78|19 4.97 213.3|17 2.99 6275.96|16 .03 2544.31|16 1.43 2146.17|15 1.21 10977.08|12 2.83 1748.02|
12 3.26 5088.63|12 5.27 1194.45|12 2.08 4694|11 .77 553.57|10 1.3 6286.6|10 4.24 1349.87|9 2.7 242.73|9 5.64 951.72|8 5.3 2352.87|
6 2.65 9437.76|6 4.67 4690.48""",
            """52919 0 0|8720 1.0721 6283.0758|309 .867 12566.152|27 .05 3.52|16 5.19 26.3|16 3.68 155.42|10 .76 18849.23|9 2.06 77713.77|
7 .83 775.52|5 4.66 1577.34|4 1.03 7.11|4 3.44 5573.14|3 5.14 796.3|3 6.05 5507.55|3 1.19 242.73|3 6.12 529.69|3 .31 398.15|3 2.28 553.57|
2 4.38 5223.69|2 3.75 .98""", "289 5.844 6283.076|35 0 0|17 5.49 12566.15|3 5.2 155.42|1 4.72 3.52")
_EARTH_R = ("""100013989 0 0|1670700 3.0984635 6283.07585|13956 3.05525 12566.1517|3084 5.1985 77713.7715|1628 1.1739 5753.3849|1576 2.8469 7860.4194|
925 5.453 11506.77|542 4.564 3930.21|472 3.661 5884.927|346 .964 5507.553|329 5.9 5223.694|307 .299 5573.143|243 4.273 11790.629|
212 5.847 1577.344|186 5.022 10977.079|175 3.012 18849.228|110 5.055 5486.778|98 .89 6069.78|86 5.69 15720.84|86 1.27 161000.69|
65 .27 17260.15|63 .92 529.69|57 2.01 83996.85|56 5.24 71430.7|49 3.25 2544.31|47 2.58 775.52|45 5.54 9437.76|43 6.01 6275.96|
39 5.36 4694|38 2.39 8827.39|37 .83 19651.05|37 4.9 12139.55|36 1.67 12036.46|35 1.84 2942.46|33 .24 7084.9|32 .18 5088.63|
32 1.78 398.15|28 1.21 6286.6|28 1.9 6279.55|26 4.59 10447.39""",
            """103019 1.10749 6283.07585|1721 1.0644 12566.1517|702 3.142 0|32 1.02 18849.23|31 2.84 5507.55|25 1.32 5223.69|18 1.42 1577.34|
10 5.91 10977.08|9 1.42 6275.96|9 .27 5486.78""", "4359 5.7846 6283.0758|124 5.579 12566.152|12 3.14 0|9 3.63 77713.77|6 1.87 5573.14|3 5.47 18849.23")
#: TT minus UT in seconds: measured to 2025, a careful guess after it (a few seconds move an eclipse's path by a kilometre or two).
_DELTA_T = ((1900, -2.8), (1910, 10.5), (1920, 21.2), (1930, 24.0), (1940, 24.3), (1950, 29.1), (1960, 33.2), (1970, 40.2), (1980, 50.5), (1990, 56.9),
            (2000, 63.8), (2005, 64.7), (2010, 66.1), (2015, 67.6), (2020, 69.4), (2025, 69.1), (2030, 69.6), (2040, 73.0), (2050, 78.0), (2100, 120.0))


def _rows(text: str) -> tuple[tuple[float, ...], ...]:
    return tuple(tuple(map(float, row.split())) for row in text.replace("\n", "").split("|"))


_LR, _B = _rows(_MOON_LR), _rows(_MOON_B)
_L_SERIES, _R_SERIES = tuple(map(_rows, _EARTH_L)), tuple(map(_rows, _EARTH_R))


def julian(moment: datetime) -> float:
    """The Julian day of a moment (UTC when it carries no zone)."""
    if moment.tzinfo is not None:
        moment = moment.astimezone(UTC).replace(tzinfo=None)
    return (moment - datetime(2000, 1, 1, 12)).total_seconds() / 86400 + 2451545.0


def moment_of(ut: float) -> datetime:
    return datetime(2000, 1, 1, 12, tzinfo=UTC) + timedelta(days=ut - 2451545.0)


def delta_t(ut: float) -> float:
    """TT − UT in days."""
    year = 2000 + (ut - 2451544.5) / 365.25
    if year <= _DELTA_T[0][0]:
        return _DELTA_T[0][1] / 86400
    for (y1, s1), (y2, s2) in zip(_DELTA_T, _DELTA_T[1:]):
        if year <= y2:
            return (s1 + (s2 - s1) * (year - y1) / (y2 - y1)) / 86400
    return _DELTA_T[-1][1] / 86400


@dataclass(frozen=True)
class Place:
    """A body as seen from the Earth's centre: ecliptic longitude and latitude of date (degrees) and distance (km)."""

    lon: float
    lat: float
    km: float


@lru_cache(maxsize=4096)
def moon(tt: float) -> Place:
    t = (tt - 2451545.0) / 36525
    mean = (218.3164477 + 481267.88123421 * t - .0015786 * t * t + t ** 3 / 538841 - t ** 4 / 65194000) % 360
    d = (297.8501921 + 445267.1114034 * t - .0018819 * t * t + t ** 3 / 545868 - t ** 4 / 113065000) * RAD
    sun = (357.5291092 + 35999.0502909 * t - .0001536 * t * t + t ** 3 / 24490000) * RAD
    own = (134.9633964 + 477198.8675055 * t + .0087414 * t * t + t ** 3 / 69699 - t ** 4 / 14712000) * RAD
    node = (93.2720950 + 483202.0175233 * t - .0036539 * t * t - t ** 3 / 3526000 + t ** 4 / 863310000) * RAD
    eccentricity = 1 - .002516 * t - .0000074 * t * t
    a1, a2, a3 = (119.75 + 131.849 * t) * RAD, (53.09 + 479264.290 * t) * RAD, (313.45 + 481266.484 * t) * RAD
    length = 3958 * math.sin(a1) + 1962 * math.sin(mean * RAD - node) + 318 * math.sin(a2)
    distance = 0.0
    for kd, km, ko, kn, sine, cosine in _LR:
        angle, weight = kd * d + km * sun + ko * own + kn * node, eccentricity ** abs(km)
        length += sine * weight * math.sin(angle)
        distance += cosine * weight * math.cos(angle)
    height = (-2235 * math.sin(mean * RAD) + 382 * math.sin(a3) + 175 * math.sin(a1 - node) + 175 * math.sin(a1 + node)
              + 127 * math.sin(mean * RAD - own) - 115 * math.sin(mean * RAD + own))
    for kd, km, ko, kn, sine in _B:
        height += sine * eccentricity ** abs(km) * math.sin(kd * d + km * sun + ko * own + kn * node)
    return Place((mean + length / 1e6) % 360, height / 1e6, 385000.56 + distance / 1000)


def _series(series: tuple, tau: float) -> float:
    return sum(tau ** power * sum(a * math.cos(b + c * tau) for a, b, c in terms) for power, terms in enumerate(series)) / 1e8


@lru_cache(maxsize=4096)
def sun(tt: float) -> Place:
    """The Sun as it is seen: with the light's own delay (aberration), before nutation. Its latitude, under 1.2 arc-seconds, is left at nothing."""
    tau = (tt - 2451545.0) / 365250
    longitude, radius = _series(_L_SERIES, tau) / RAD + 180, _series(_R_SERIES, tau)
    return Place((longitude - .09033 / 3600 - 20.4898 / 3600 / radius) % 360, 0.0, radius * AU_KM)


def nutation(tt: float) -> tuple[float, float]:
    """The nodding of the Earth's axis: in longitude and in tilt (degrees)."""
    t = (tt - 2451545.0) / 36525
    node, sun_, moon_ = (125.04452 - 1934.136261 * t) * RAD, (280.4665 + 36000.7698 * t) * RAD, (218.3165 + 481267.8813 * t) * RAD
    return ((-17.20 * math.sin(node) - 1.32 * math.sin(2 * sun_) - .23 * math.sin(2 * moon_) + .21 * math.sin(2 * node)) / 3600,
            (9.20 * math.cos(node) + .57 * math.cos(2 * sun_) + .10 * math.cos(2 * moon_) - .09 * math.cos(2 * node)) / 3600)


def tilt(tt: float) -> float:
    t = (tt - 2451545.0) / 36525
    return 23 + 26 / 60 + (21.448 - 46.8150 * t - .00059 * t * t + .001813 * t ** 3) / 3600 + nutation(tt)[1]


def turn(ut: float) -> float:
    """How far the Earth has turned: Greenwich's apparent sidereal angle (degrees)."""
    t = (ut - 2451545.0) / 36525
    tt = ut + delta_t(ut)
    return (280.46061837 + 360.98564736629 * (ut - 2451545.0) + .000387933 * t * t - t ** 3 / 38710000 + nutation(tt)[0] * math.cos(tilt(tt) * RAD)) % 360


Vector = tuple[float, float, float]


def _vector(place: Place, tt: float) -> Vector:
    """The body in kilometres on the axes of the true equator of date."""
    lon, lat, slope = (place.lon + nutation(tt)[0]) * RAD, place.lat * RAD, tilt(tt) * RAD
    x, y, z = math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)
    return place.km * x, place.km * (y * math.cos(slope) - z * math.sin(slope)), place.km * (y * math.sin(slope) + z * math.cos(slope))


def _dot(a: Vector, b: Vector) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _minus(a: Vector, b: Vector, times: float = 1.0) -> Vector:
    return a[0] - times * b[0], a[1] - times * b[1], a[2] - times * b[2]


def _long(a: Vector) -> float:
    return math.sqrt(_dot(a, a))


def _ground(lat: float, lon: float, ut: float) -> Vector:
    """A place on the ground in kilometres, on the axes the bodies are given in."""
    squeeze, angle = 1 - FLATTENING, (lon + turn(ut)) * RAD
    reduced = math.atan(squeeze * math.tan(lat * RAD))
    return EARTH_KM * math.cos(reduced) * math.cos(angle), EARTH_KM * math.cos(reduced) * math.sin(angle), EARTH_KM * squeeze * math.sin(reduced)


def height_of(body: Callable[[float], Place], ut: float, lat: float, lon: float) -> float:
    """How high a body's centre stands over a place's horizon (degrees), as seen from there and without the air's bending."""
    tt = ut + delta_t(ut)
    here = _ground(lat, lon, ut)
    ray = _minus(_vector(body(tt), tt), here)
    angle = (lon + turn(ut)) * RAD
    up = (math.cos(lat * RAD) * math.cos(angle), math.cos(lat * RAD) * math.sin(angle), math.sin(lat * RAD))
    return math.asin(_dot(ray, up) / _long(ray)) / RAD


# ---------------------------------------------------------------- phases and seasons

PHASES = ("new moon", "first quarter", "full moon", "last quarter")


def _apart(angle: float) -> float:
    return (angle + 180) % 360 - 180


def phase_near(ut: float, phase: int) -> float:
    """The moment of the phase (0 new, 1 first quarter, 2 full, 3 last quarter) nearest to `ut`."""
    first = 2451550.09766 + MONTH * phase / 4
    tt = first + round((ut - first) / MONTH) * MONTH
    for _ in range(8):
        step = _apart(moon(tt).lon - sun(tt).lon - 90 * phase) / 12.1907
        tt -= step
        if abs(step) < 1e-6:
            break
    return tt - delta_t(tt)


def next_phase(ut: float, phase: int) -> float:
    found = phase_near(ut, phase)
    return found if found > ut else phase_near(ut + MONTH, phase) if phase_near(ut + MONTH, phase) > ut else phase_near(ut + 1.5 * MONTH, phase)


@dataclass(frozen=True)
class MoonNow:
    lit: float                                                          # the lit share of its face, 0 to 1
    name: str                                                           # "waxing crescent"
    age: float                                                          # days since the new moon


def moon_now(ut: float) -> MoonNow:
    tt = ut + delta_t(ut)
    apart = (moon(tt).lon - sun(tt).lon) % 360
    lit = (1 - math.cos(math.acos(math.cos(moon(tt).lat * RAD) * math.cos(apart * RAD)))) / 2
    # A phase by name is the day on which it falls; between them the Moon waxes or wanes.
    for phase, name in enumerate(PHASES):
        if abs(_apart(apart - 90 * phase)) < 6.1:
            break
    else:
        name = "waxing crescent" if apart < 90 else "waxing gibbous" if apart < 180 else "waning gibbous" if apart < 270 else "waning crescent"
    return MoonNow(lit, name, ut - max(moment for moment in (phase_near(ut, 0), phase_near(ut - MONTH, 0)) if moment <= ut + .02))


def season(year: int, quarter: int) -> float:
    """The moment of the March equinox (0), June solstice (1), September equinox (2) or December solstice (3)."""
    tt = 2451623.8 + 365.2422 * (year - 2000) + 91.3 * quarter
    for _ in range(12):
        step = _apart(sun(tt).lon + nutation(tt)[0] - 90 * quarter) * 1.0146
        tt -= step
        if abs(step) < 1e-6:
            break
    return tt - delta_t(tt)


# ---------------------------------------------------------------- eclipses

@dataclass(frozen=True)
class Eclipse:
    """One eclipse. `size` is the share of the Sun's (Moon's) width covered at its deepest, over 1 when it is total."""

    of: str                                                             # "sun" or "moon"
    kind: str                                                           # total, annular, hybrid, partial, penumbral
    ut: float                                                           # when it is deepest
    size: float
    gamma: float = 0.0                                                  # how far the shadow's middle passes from the Earth's centre, in Earth radii
    lat: float | None = None                                            # where it is deepest
    lon: float | None = None
    seconds: float = 0.0                                                # how long totality (or the ring) lasts there; for the Moon, how long it is total

    @property
    def moment(self) -> datetime:
        return moment_of(self.ut)


@dataclass(frozen=True)
class _Shadow:
    moon: Vector
    axis: Vector                                                        # one kilometre along the shadow, from the Sun to the Earth
    tan_wide: float
    back_wide: float                                                    # how far behind the Moon the wide cone's tip lies
    tan_full: float
    tip_full: float                                                     # how far in front of the Moon the full shadow ends

    def across(self, point: Vector) -> tuple[float, float]:
        """How far along the shadow a point lies (from the Moon), and how far from its middle."""
        ray = _minus(point, self.moon)
        along = _dot(ray, self.axis)
        return along, _long(_minus(ray, self.axis, along))

    def wide(self, along: float) -> float:
        return (along + self.back_wide) * self.tan_wide

    def full(self, along: float) -> float:
        """The full shadow's half width there: below nothing while it still reaches so far (total), above it past its tip (a ring)."""
        return (along - self.tip_full) * self.tan_full

    def size(self, point: Vector) -> float:
        along, off = self.across(point)
        wide, full = self.wide(along), self.full(along)
        return (wide - off) / (wide + full) if off > abs(full) else (wide - full) / (wide + full)


@lru_cache(maxsize=4096)
def _shadow(ut: float) -> _Shadow:
    tt = ut + delta_t(ut)
    sun_, moon_ = _vector(sun(tt), tt), _vector(moon(tt), tt)
    line = _minus(moon_, sun_)
    length = _long(line)
    wide, full = (SUN_KM + MOON_K * EARTH_KM) / length, (SUN_KM - MOON_K_FULL * EARTH_KM) / length
    return _Shadow(moon_, (line[0] / length, line[1] / length, line[2] / length), math.tan(math.asin(wide)), MOON_K * EARTH_KM / wide,
                   math.tan(math.asin(full)), MOON_K_FULL * EARTH_KM / full)


def _deepest(value: Callable[[float], float], start: float, end: float, steps: int = 40) -> float:
    """Where a curve with one low point has it (golden section)."""
    ratio = (math.sqrt(5) - 1) / 2
    a, b = start, end
    c, d = b - ratio * (b - a), a + ratio * (b - a)
    low, high = value(c), value(d)
    for _ in range(steps):
        if low < high:
            b, d, high = d, c, low
            c = b - ratio * (b - a)
            low = value(c)
        else:
            a, c, low = c, d, high
            d = a + ratio * (b - a)
            high = value(d)
    return (a + b) / 2


def _middle(shadow: _Shadow) -> Vector:
    """The point of the shadow's middle line nearest to the Earth's centre."""
    return _minus(shadow.moon, shadow.axis, _dot(shadow.moon, shadow.axis))


def touches(ut: float) -> tuple[float, float] | None:
    """Where the middle of the Moon's shadow falls on the ground at a moment (latitude, longitude), or None when it misses the Earth."""
    shadow, squeeze = _shadow(ut), 1 - FLATTENING
    m = (shadow.moon[0], shadow.moon[1], shadow.moon[2] / squeeze)
    u = (shadow.axis[0], shadow.axis[1], shadow.axis[2] / squeeze)
    a, b, c = _dot(u, u), _dot(m, u), _dot(m, m) - EARTH_KM ** 2
    inside = b * b - a * c
    if inside < 0:
        return None
    s = (-b - math.sqrt(inside)) / a
    x, y, z = m[0] + s * u[0], m[1] + s * u[1], m[2] + s * u[2]
    reduced = math.asin(max(-1.0, min(1.0, z / EARTH_KM)))
    return math.atan(math.tan(reduced) / squeeze) / RAD, _apart(math.atan2(y, x) / RAD - turn(ut))


def _lasts(lat: float, lon: float, ut: float) -> float:
    """How many seconds a place on the middle line spends in the full shadow (or sees the ring)."""
    def outside(moment: float) -> float:
        shadow = _shadow(moment)
        along, off = shadow.across(_ground(lat, lon, moment))
        return off - abs(shadow.full(along))
    if outside(ut) >= 0:
        return 0.0
    edges = []
    for way in (-1, 1):
        near, far = ut, ut + way * .02
        for _ in range(40):
            half = (near + far) / 2
            near, far = (half, far) if outside(half) < 0 else (near, half)
        edges.append(near)
    return (edges[1] - edges[0]) * 86400


def solar_eclipse(new_moon: float) -> Eclipse | None:
    """The eclipse of the Sun at this new moon, or None."""
    ut = _deepest(lambda moment: _long(_middle(_shadow(moment))), new_moon - .12, new_moon + .12)
    shadow = _shadow(ut)
    middle = _middle(shadow)
    gamma = math.copysign(_long(middle) / EARTH_KM, middle[2])
    # Where the shadow comes nearest to the ground: straight below its middle line. The Earth is a little flat, hence .9972.
    along = _dot(_minus(middle, shadow.moon), shadow.axis)
    if abs(gamma) > .9972 + shadow.wide(along) / EARTH_KM:
        return None
    if (spot := touches(ut)) is not None:
        point = _ground(*spot, ut)
        here = shadow.full(shadow.across(point)[0])
        reaches = here < 0
        # Total in the middle of the day and a ring at both ends, where the ground is farther away: a hybrid.
        kind = "hybrid" if reaches and shadow.full(along) > 0 else "total" if reaches else "annular"
        return Eclipse("sun", kind, ut, shadow.size(point), gamma, *spot, _lasts(*spot, ut))
    edge = (middle[0] / _long(middle) * EARTH_KM, middle[1] / _long(middle) * EARTH_KM, middle[2] / _long(middle) * EARTH_KM * (1 - FLATTENING))
    full = shadow.full(shadow.across(edge)[0])
    lat = math.atan2(edge[2], math.hypot(edge[0], edge[1])) / RAD
    lon = _apart(math.atan2(edge[1], edge[0]) / RAD - turn(ut))
    if abs(gamma) < .9972 + abs(full) / EARTH_KM:
        # The middle line misses the Earth and the full shadow's edge still brushes it, near a pole.
        return Eclipse("sun", "total" if full < 0 else "annular", ut, shadow.size(edge), gamma, lat, lon)
    return Eclipse("sun", "partial", ut, shadow.size(edge), gamma, lat, lon)


def lunar_eclipse(full_moon: float) -> Eclipse | None:
    """The eclipse of the Moon at this full moon, or None."""
    def off(ut: float) -> float:
        tt = ut + delta_t(ut)
        sun_, moon_ = _vector(sun(tt), tt), _vector(moon(tt), tt)
        return math.acos(max(-1.0, min(1.0, -_dot(sun_, moon_) / _long(sun_) / _long(moon_)))) / RAD

    ut = _deepest(off, full_moon - .12, full_moon + .12)
    tt = ut + delta_t(ut)
    moon_km, sun_km = moon(tt).km, sun(tt).km
    # The Earth's shadow at the Moon's distance, 1% wider for the air (Danjon's rule, as in NASA's lists).
    own, parallax = math.asin(MOON_K * EARTH_KM / moon_km) / RAD, .99834 * math.asin(EARTH_KM / moon_km) / RAD * 1.01
    sun_wide, sun_parallax = math.asin(SUN_KM / sun_km) / RAD, math.asin(EARTH_KM / sun_km) / RAD
    dark, pale = parallax + sun_parallax - sun_wide, parallax + sun_parallax + sun_wide
    apart = off(ut)
    size, faint = (dark + own - apart) / (2 * own), (pale + own - apart) / (2 * own)
    if faint <= 0:
        return None
    kind = "total" if size >= 1 else "partial" if size > 0 else "penumbral"
    seconds = 0.0
    if kind == "total":
        edges = []
        for way in (-1, 1):
            near, far = ut, ut + way * .09
            for _ in range(36):
                half = (near + far) / 2
                near, far = (half, far) if off(half) < dark - own else (near, half)
            edges.append(near)
        seconds = (edges[1] - edges[0]) * 86400
    return Eclipse("moon", kind, ut, size if size > 0 else faint, seconds=seconds)


def eclipses(of: str, start: float, *, kinds: tuple[str, ...] = (), count: int = 1, back: bool = False, most_years: float = 60) -> list[Eclipse]:
    """The next eclipses of the Sun or the Moon after a moment (or the last ones before it), of the kinds asked for."""
    found: list[Eclipse] = []
    way, make, phase = (-1 if back else 1), (solar_eclipse if of == "sun" else lunar_eclipse), (0 if of == "sun" else 2)
    ut = phase_near(start, phase)
    for step in range(int(most_years * 12.4) + 2):
        near = phase_near(ut + way * step * MONTH, phase)
        # Only a new or full moon near the plane the Earth goes round in can be one; the rest are passed over at once.
        if abs(moon(near + delta_t(near)).lat) > (1.62 if of == "sun" else 1.66):
            continue
        eclipse = make(near)
        if eclipse is None or (eclipse.ut <= start if not back else eclipse.ut >= start) or (kinds and eclipse.kind not in kinds):
            continue
        found.append(eclipse)
        if len(found) >= count:
            break
    return found


@dataclass(frozen=True)
class Seen:
    """An eclipse of the Sun from one place."""

    size: float                                                         # the share of the Sun's width covered at most
    ut: float                                                           # when
    kind: str                                                           # "total", "annular", "partial" or "" (not seen)
    seconds: float                                                      # of totality or the ring
    begins: float | None
    ends: float | None
    height: float                                                       # the Sun over the horizon then


def seen_from(eclipse: Eclipse, lat: float, lon: float) -> Seen:
    """What a place sees of an eclipse of the Sun."""
    def size(ut: float) -> float:
        return _shadow(ut).size(_ground(lat, lon, ut))

    def up(ut: float) -> bool:
        return height_of(sun, ut, lat, lon) > -.83

    moments = [eclipse.ut + minute / 1440 for minute in range(-210, 211, 3)]
    deep = [(size(ut), ut) for ut in moments if up(ut)]
    if not deep or max(deep)[0] <= 0:
        return Seen(0.0, eclipse.ut, "", 0.0, None, None, 0.0)
    best = max(deep)[1]
    fine = _deepest(lambda ut: -size(ut), best - 4 / 1440, best + 4 / 1440, 30)
    best = fine if up(fine) else best
    shadow = _shadow(best)
    along, off = shadow.across(_ground(lat, lon, best))
    full = shadow.full(along)
    kind = ("total" if full < 0 else "annular") if off < abs(full) else "partial"
    hours = [ut for value, ut in deep if value > 0]
    return Seen(size(best), best, kind, _lasts(lat, lon, best) if kind != "partial" else 0.0, min(hours), max(hours), height_of(sun, best, lat, lon))


def full_shadow_over(eclipse: Eclipse, points):
    """When the full shadow or the ring first falls on each place (rows of latitude, longitude), 0 where it never does: thousands at once."""
    import numpy as np

    points = np.asarray(points, dtype=float)
    lat, lon = points[:, 0] * RAD, points[:, 1]
    reduced = np.arctan((1 - FLATTENING) * np.tan(lat))
    flat, z = EARTH_KM * np.cos(reduced), EARTH_KM * (1 - FLATTENING) * np.sin(reduced)
    first = np.zeros(len(points))
    ut = eclipse.ut - .135
    while ut <= eclipse.ut + .135:
        shadow = _shadow(ut)
        angle = (lon + turn(ut)) * RAD
        rays = np.stack([flat * np.cos(angle), flat * np.sin(angle), z], axis=1) - np.array(shadow.moon)
        along = rays @ np.array(shadow.axis)
        off = np.linalg.norm(rays - along[:, None] * np.array(shadow.axis), axis=1)
        # The far side of the Earth is "in the shadow" too, below the ground: only the side the Sun shines on counts.
        lit = along < _dot(_minus((0.0, 0.0, 0.0), shadow.moon), shadow.axis)
        first[(first == 0) & lit & (off < np.abs((along - shadow.tip_full) * shadow.tan_full))] = ut
        ut += 40 / 86400
    return first


def path_of(eclipse: Eclipse, minutes: float = 2) -> list[tuple[float, float]]:
    """The middle line of an eclipse of the Sun on the ground, from where the day begins to where it ends."""
    spots = (touches(eclipse.ut + step * minutes / 1440) for step in range(int(-200 / minutes), int(200 / minutes) + 1))
    return [spot for spot in spots if spot is not None]


# ---------------------------------------------------------------- the Sun's day at a place

def sun_at(day: date, lat: float, lon: float, height: float = -.833, *, rising: bool, zone_hours: float = 0.0) -> float | None:
    """When the Sun's centre passes a height over a place's horizon on a day (as its clocks count days), or None when it never does.

    -0.833 degrees is sunrise and sunset: the Sun's upper edge on the horizon, lifted by the air."""
    noon = sun_noon(day, lon, zone_hours)
    ut = noon
    for _ in range(8):
        tt = ut + delta_t(ut)
        declination = math.asin(math.sin(tilt(tt) * RAD) * math.sin((sun(tt).lon + nutation(tt)[0]) * RAD))
        cosine = (math.sin(height * RAD) - math.sin(lat * RAD) * math.sin(declination)) / (math.cos(lat * RAD) * math.cos(declination))
        if abs(cosine) > 1:
            return None
        after = noon + (-1 if rising else 1) * math.acos(cosine) / RAD / 360.9856
        if abs(after - ut) < 1e-6:
            break
        ut = after
    return ut


def sun_noon(day: date, lon: float, zone_hours: float = 0.0) -> float:
    """When the Sun stands highest over a longitude on that day."""
    ut = julian(datetime(day.year, day.month, day.day, 12)) - zone_hours / 24
    for _ in range(4):
        tt = ut + delta_t(ut)
        slope, longitude = tilt(tt) * RAD, (sun(tt).lon + nutation(tt)[0]) * RAD
        right = math.atan2(math.cos(slope) * math.sin(longitude), math.cos(longitude)) / RAD
        ut -= _apart(turn(ut) + lon - right) / 360.9856
    return ut
