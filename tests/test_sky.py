"""The Sun, the Moon and their eclipses (app/sky.py), against published lists.

The eclipses are "Eclipse Predictions by Fred Espenak, NASA's GSFC" (https://eclipse.gsfc.nasa.gov/SEdecade/ and /LEdecade/),
whose hours are in terrestrial time: about 70 seconds ahead of the clock's.
"""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app import sky

#: Day, hour (terrestrial time), kind, size, how long the total or ring-shaped part lasts at most.
SOLAR = """
2021-06-10 10:43:06 A 0.943 3m51s|2021-12-04 07:34:38 T 1.037 1m54s|2022-04-30 20:42:36 P 0.640|2022-10-25 11:01:19 P 0.862|2023-04-20 04:17:55 H 1.013 1m16s
2023-10-14 18:00:40 A 0.952 5m17s|2024-04-08 18:18:29 T 1.057 4m28s|2024-10-02 18:46:13 A 0.933 7m25s|2025-03-29 10:48:36 P 0.938|2025-09-21 19:43:04 P 0.855
2026-02-17 12:13:05 A 0.963 2m20s|2026-08-12 17:47:05 T 1.039 2m18s|2027-02-06 16:00:47 A 0.928 7m51s|2027-08-02 10:07:49 T 1.079 6m23s|2028-01-26 15:08:58 A 0.921 10m27s
2028-07-22 02:56:39 T 1.056 5m10s|2029-01-14 17:13:47 P 0.871|2029-06-12 04:06:13 P 0.458|2029-07-11 15:37:18 P 0.230|2029-12-05 15:03:57 P 0.891
2030-06-01 06:29:13 A 0.944 5m21s|2030-11-25 06:51:37 T 1.047 3m44s|2031-05-21 07:16:04 A 0.959 5m26s|2031-11-14 21:07:30 H 1.011 1m08s|2032-05-09 13:26:42 A 0.996 0m22s
2032-11-03 05:34:12 P 0.855|2033-03-30 18:02:35 T 1.046 2m37s|2033-09-23 13:54:31 P 0.689|2034-03-20 10:18:45 T 1.046 4m09s|2034-09-12 16:19:27 A 0.974 2m58s
2035-03-09 23:05:53 A 0.992 0m48s|2035-09-02 01:56:46 T 1.032 2m54s|2036-02-27 04:46:49 P 0.629|2036-07-23 10:32:06 P 0.199|2036-08-21 17:25:45 P 0.862
2037-01-16 09:48:55 P 0.705|2037-07-13 02:40:35 T 1.041 3m58s|2038-01-05 13:47:10 A 0.973 3m18s|2038-07-02 13:32:54 A 0.991 1m00s|2038-12-26 01:00:10 T 1.027 2m18s
2039-06-21 17:12:53 A 0.945 4m05s|2039-12-15 16:23:46 T 1.036 1m51s|2040-05-11 03:43:02 P 0.531|2040-11-04 19:09:01 P 0.807
"""
#: Day, hour, kind, how much of the Moon's width is in the dark shadow, minutes wholly inside it.
LUNAR = """
2021-05-26 11:19:53 T 1.009 15|2021-11-19 09:04:06 P 0.974|2022-05-16 04:12:42 T 1.414 85|2022-11-08 11:00:22 T 1.359 85|2023-10-28 20:15:18 P 0.122|2024-09-18 02:45:25 P 0.085
2025-03-14 06:59:56 T 1.178 65|2025-09-07 18:12:58 T 1.362 82|2026-03-03 11:34:52 T 1.151 58|2026-08-28 04:14:04 P 0.930|2028-01-12 04:14:13 P 0.066|2028-07-06 18:20:57 P 0.389
2028-12-31 16:53:15 T 1.246 71|2029-06-26 03:23:22 T 1.844 102|2029-12-20 22:43:12 T 1.117 54|2030-06-15 18:34:34 P 0.502
"""
#: The ones where the Moon only passes through the pale edge of the shadow. That of 18 July 2027 misses even that by a hair here.
PALE = "2023-05-05 17:24:05|2024-03-25 07:13:59|2027-02-20 23:14:06|2027-08-17 07:14:59|2030-12-09 22:28:51"
KINDS = {"T": "total", "A": "annular", "H": "hybrid", "P": "partial"}


def _rows(table: str) -> list[list[str]]:
    return [row.split() for row in table.replace("\n", "|").split("|") if row.strip()]


def _terrestrial(row: list[str]) -> datetime:
    return datetime.fromisoformat(f"{row[0]}T{row[1]}+00:00")


def test_every_solar_eclipse_from_2021_to_2040_is_nasas():
    rows = _rows(SOLAR)
    found = sky.eclipses("sun", sky.julian(datetime(2021, 1, 1, tzinfo=UTC)), count=len(rows))
    assert [item.moment.date().isoformat() for item in found] == [row[0] for row in rows]
    assert [item.kind for item in found] == [KINDS[row[2]] for row in rows]
    for item, row in zip(found, rows, strict=True):
        ahead = (_terrestrial(row) - item.moment).total_seconds()
        assert 40 < ahead < 125, (row, ahead)                           # terrestrial time is 69 to 80 seconds ahead of the clock's
        assert item.size == pytest.approx(float(row[3]), abs=.004), row
        if len(row) > 4:
            minutes, seconds = row[4].rstrip("s").split("m")
            assert item.seconds == pytest.approx(int(minutes) * 60 + int(seconds), abs=4), row


def test_every_lunar_eclipse_from_2021_to_2030_is_nasas():
    rows = _rows(LUNAR)
    found = sky.eclipses("moon", sky.julian(datetime(2021, 1, 1, tzinfo=UTC)), kinds=("total", "partial"), count=len(rows))
    assert [item.moment.date().isoformat() for item in found] == [row[0] for row in rows]
    for item, row in zip(found, rows, strict=True):
        assert item.kind == KINDS[row[2]] and item.size == pytest.approx(float(row[3]), abs=.02), row
        assert abs((_terrestrial(row) - item.moment).total_seconds() - 70) < 60, row
        if item.kind == "total":
            # One that only just enters the shadow (26 May 2021) turns a thousandth of the Moon's width into minutes.
            assert item.seconds / 60 == pytest.approx(int(row[4]), abs=2 if item.size > 1.05 else 4), row
    pale = sky.eclipses("moon", sky.julian(datetime(2021, 1, 1, tzinfo=UTC)), kinds=("penumbral",), count=5)
    assert [item.moment.date().isoformat() for item in pale] == [row[0] for row in _rows(PALE)]


def test_what_a_place_sees_of_an_eclipse():
    luxor = sky.eclipses("sun", sky.julian(datetime(2027, 7, 1, tzinfo=UTC)))[0]
    full = sky.seen_from(luxor, 25.69, 32.64)
    assert full.kind == "total" and full.seconds == pytest.approx(380, abs=6)          # 6 min 20 s over Luxor
    london, hyderabad, sydney = sky.seen_from(luxor, 51.51, -.13), sky.seen_from(luxor, 17.38, 78.48), sky.seen_from(luxor, -33.87, 151.21)
    assert london.kind == "partial" and london.size == pytest.approx(.52, abs=.01) and sky.moment_of(london.ut).hour == 9
    assert hyderabad.size == pytest.approx(.38, abs=.01) and sydney.size == 0
    assert luxor.moment.date() == date(2027, 8, 2)


def test_the_moon_and_the_sun_stand_where_the_textbook_has_them():
    # Jean Meeus, Astronomical Algorithms: example 47.a (the Moon on 12 April 1992) and 25.b (the Sun on 13 October 1992).
    moon, sun = sky.moon(2448724.5), sky.sun(2448908.5)
    assert (moon.lon, moon.lat, moon.km) == (pytest.approx(133.162655, abs=1e-5), pytest.approx(-3.229126, abs=1e-5), pytest.approx(368409.7, abs=.2))
    assert sun.lon + sky.nutation(2448908.5)[0] == pytest.approx(199.90606, abs=.0003)


@pytest.mark.parametrize("quarter,when", [(0, "2026-03-20 14:46"), (1, "2026-06-21 08:25"), (2, "2026-09-23 00:06"), (3, "2026-12-21 20:50")])
def test_the_seasons_of_2026_begin_at_their_published_minutes(quarter, when):
    begins = sky.moment_of(sky.season(2026, quarter))
    assert abs(begins - datetime.fromisoformat(when).replace(tzinfo=UTC)) < timedelta(minutes=2)


def test_the_moons_phases_follow_each_other():
    begin = sky.julian(datetime(2026, 12, 22, tzinfo=UTC))
    full, new = sky.moment_of(sky.next_phase(begin, 2)), sky.moment_of(sky.next_phase(begin, 0))
    assert (full.date(), new.date()) == (date(2026, 12, 24), date(2027, 1, 7))
    now = sky.moon_now(sky.julian(datetime(2026, 12, 24, 2, tzinfo=UTC)))
    assert now.lit > .99 and now.name == "full moon" and 13 < now.age < 16


@pytest.mark.parametrize("name,lat,lon,zone,rises,sets", [
    ("London", 51.51, -.13, "Europe/London", "08:05", "15:53"), ("Hyderabad", 17.38, 78.48, "Asia/Kolkata", "06:42", "17:46"), ("New York", 40.71, -74.0, "America/New_York", "07:18", "16:31")])
def test_sunrise_and_sunset_on_22_december_2026(name, lat, lon, zone, rises, sets):
    day, here = date(2026, 12, 22), ZoneInfo(zone)
    hours = datetime(2026, 12, 22, 12, tzinfo=here).utcoffset().total_seconds() / 3600
    for rising, said in ((True, rises), (False, sets)):
        moment = sky.moment_of(sky.sun_at(day, lat, lon, rising=rising, zone_hours=hours)).astimezone(here)
        minutes = abs(moment.hour * 60 + moment.minute + moment.second / 60 - int(said[:2]) * 60 - int(said[3:]))
        assert moment.date() == day and minutes <= 1.6, (name, moment)


def test_the_sun_that_never_rises():
    assert sky.sun_at(date(2026, 12, 22), 69.65, 18.96, rising=True, zone_hours=1) is None       # Tromsø in December
    assert sky.sun_at(date(2027, 6, 21), 69.65, 18.96, rising=False, zone_hours=2) is None        # and in June it never sets
