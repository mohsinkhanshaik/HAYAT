"""The days of a year that have a name, and where they fall: Easter, Ramadan, Eid, Diwali, the Chinese new year, Hanukkah, bank holidays.

Most of them move, by rules that are published and can be worked out: Easter by the church's table, the Jewish year by its own
arithmetic, the Islamic, Indian and Chinese months by the Moon and the Sun (app/sky.py). So HAYAT works them out, for any year, without
a connection. Checked against the calendars Windows carries (Umm al-Qura, Chinese, Hebrew) and against published dates.

What no rule settles is said with the answer: a Muslim month begins when the new moon is seen, which can be a day later in one
country than in another, and Indian almanacs differ by a day in some years.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache

from app import sky
from app.market_hours import easter

FIRST, LAST = 1900, 2100                                                 # the years the answers are given for


def nth(year: int, month: int, weekday: int, count: int) -> date:
    """The count-th weekday (0 = Monday) of a month; the last one for -1."""
    if count > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (count - 1))
    last = date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def orthodox_easter(year: int) -> date:
    """Easter Sunday of the Orthodox churches: the Julian calendar's, given in ours."""
    d = (19 * (year % 19) + 15) % 30
    e = (2 * (year % 4) + 4 * (year % 7) - d + 34) % 7
    month, day = divmod(d + e + 114, 31)
    return date(year, month, day + 1) + timedelta(days=year // 100 - year // 400 - 2)


def _day_of(ut: float, hours: float) -> date:
    return (sky.moment_of(ut) + timedelta(hours=hours)).date()


def _at(day: date, hour: float, zone: float) -> float:
    return sky.julian(datetime(day.year, day.month, day.day)) + (hour - zone) / 24


# ---------------------------------------------------------------- the Islamic months

_MECCA = (21.4225, 39.8262)
#: How high the Moon's centre must stand at sunset to set after the Sun: the height that gives all 564 months of the published calendar from
#: 1424 to 1470 (2003 to 2048). The lowest Moon that began a month stood at -0.638 degrees, the highest that did not at -0.688.
_SETS_LATER = -.66


@lru_cache(maxsize=600)
def _hijri(lunation: int) -> tuple[int, int, date]:
    """The lunar month that follows this new moon: its Hijri year and month, and its first day by the Umm al-Qura rule: the new
    moon came before sunset in Mecca, and the Moon set after the Sun that evening."""
    new = sky.phase_near(2451550.09766 + sky.MONTH * lunation, 0)
    day = _day_of(new, 3)
    for ahead in range(3):
        evening = day + timedelta(days=ahead)
        sunset = sky.sun_at(evening, *_MECCA, rising=False, zone_hours=3)
        if new < sunset and sky.height_of(sky.moon, sunset, *_MECCA) > _SETS_LATER:
            break
    year, month = divmod(lunation + 17049, 12)
    return year, month + 1, evening + timedelta(days=1)


def hijri_day(year: int, month: int, day: int = 1) -> list[date]:
    """The days of a year of ours on which a day of the Islamic year falls: one as a rule, sometimes two or none."""
    first = round((sky.julian(datetime(year, 1, 1)) - 2451550.09766) / sky.MONTH) - 3
    found = [start + timedelta(days=day - 1) for _year, number, start in map(_hijri, range(first, first + 17)) if number == month]
    return [item for item in found if item.year == year]


def hijri_of(day: date) -> tuple[int, int, int]:
    """A day in the Islamic calendar: year, month, day of the month (Umm al-Qura)."""
    lunation = round((sky.julian(datetime(day.year, day.month, day.day)) - 2451550.09766) / sky.MONTH) + 1
    while _hijri(lunation)[2] > day:
        lunation -= 1
    year, month, start = _hijri(lunation)
    return year, month, (day - start).days + 1


# ---------------------------------------------------------------- the Indian months (Delhi)

_DELHI, _INDIA = (28.6139, 77.2090), 5.5


def _sidereal(ut: float) -> float:
    """The Sun's place among the stars, as Indian almanacs count it (the Lahiri starting point)."""
    tt = ut + sky.delta_t(ut)
    return (sky.sun(tt).lon - 23.853 - (tt - 2451545.0) / 365.25 * 50.279 / 3600) % 360


def _elongation(ut: float) -> float:
    tt = ut + sky.delta_t(ut)
    return (sky.moon(tt).lon - sky.sun(tt).lon) % 360


@lru_cache(maxsize=128)
def _indian_months(year: int) -> tuple[tuple[int, bool, float], ...]:
    """The lunar months around a year: (0 = Chaitra … 11 = Phalguna, whether it is the extra month, its new moon)."""
    start = sky.julian(datetime(year - 1, 11, 15))
    news = [sky.phase_near(start + index * sky.MONTH, 0) for index in range(16)]
    signs = [int(_sidereal(new) // 30) for new in news]
    return tuple(((signs[i] + 1) % 12, signs[i] == signs[i + 1], news[i]) for i in range(15))


def _reaches(new: float, angle: float) -> float:
    """When the Moon stands this far ahead of the Sun, in the month after a new moon."""
    ut = new + angle / 12.19
    for _ in range(12):
        step = ((_elongation(ut) - angle + 180) % 360 - 180) / 12.19
        ut -= step
        if abs(step) < 1e-5:
            break
    return ut


def _moment(day: date, part: str) -> float:
    rise = sky.sun_at(day, *_DELHI, rising=True, zone_hours=_INDIA)
    fall = sky.sun_at(day, *_DELHI, rising=False, zone_hours=_INDIA)
    return {"sunrise": rise, "morning": rise + .1, "midday": (rise + fall) / 2, "afternoon": rise + .7 * (fall - rise), "dusk": fall + 1 / 24, "midnight": (rise + fall) / 2 + .5}[part]


def indian_day(year: int, month: int, lunar_day: int, part: str) -> list[date]:
    """The day on which the lunar day (1–30, 15 = full moon, 30 = new moon) of a month rules at that part of the day."""
    found = []
    for number, extra, new in _indian_months(year):
        if number != month or extra:
            continue
        begins = _reaches(new, 12 * (lunar_day - 1)) if lunar_day > 1 else new
        ends = _reaches(new, 12 * lunar_day) if lunar_day < 30 else sky.phase_near(new + sky.MONTH, 0)
        first = _day_of(begins, _INDIA) - timedelta(days=1)
        days = [day for day in (first + timedelta(days=ahead) for ahead in range(4)) if begins <= _moment(day, part) < ends]
        # A lunar day too short to reach that hour on any day is kept on the day it begins.
        found.append(days[0] if days else _day_of(begins, _INDIA))
    return [day for day in found if day.year == year]


def onam(year: int) -> list[date]:
    """Thiruvonam: the day at whose sunrise the Moon stands in the star field Shravana while the Sun is in Leo by the stars (Kerala's month Chingam)."""
    found = []
    for ahead in range(40):
        day = date(year, 8, 12) + timedelta(days=ahead)
        rise = sky.sun_at(day, 10.0, 76.3, rising=True, zone_hours=_INDIA)
        moon = (sky.moon(rise + sky.delta_t(rise)).lon - sky.sun(rise + sky.delta_t(rise)).lon + _sidereal(rise)) % 360
        if 120 <= _sidereal(rise) < 150 and 280 <= moon < 280 + 40 / 3:
            found.append(day)
    return found[-1:]


def holi(year: int) -> list[date]:
    """The day after the bonfire. The fire is lit at dusk under the full moon, but not in its first half (Bhadra): when that lasts past
    midnight and the full moon reaches late into the next day, the fire waits for the next dusk."""
    found = []
    for number, extra, new in _indian_months(year):
        if number != 11 or extra:
            continue
        begins, half, ends = (_reaches(new, angle) for angle in (168, 174, 180))
        fire = next((day for day in (_day_of(begins, _INDIA) + timedelta(days=ahead) for ahead in range(3)) if begins <= _moment(day, "dusk") < ends), _day_of(begins, _INDIA))
        later = fire + timedelta(days=1)
        if half > _moment(fire, "midnight") and ends > _moment(later, "sunrise") + 10.3 / 24:
            fire = later
        found.append(fire + timedelta(days=1))
    return [day for day in found if day.year == year]


def _enters(sign: int, near: datetime) -> float:
    """The moment the Sun enters a sign by the stars (270 is Capricorn, 0 is Aries)."""
    ut = sky.julian(near)
    for _ in range(12):
        step = (_sidereal(ut) - sign + 180) % 360 - 180
        ut -= step
        if abs(step) < 1e-5:
            break
    return ut


def vaisakhi(year: int) -> list[date]:
    """The day the Sun enters Aries by the stars; before sunrise it still belongs to the day before."""
    ut = _enters(0, datetime(year, 4, 14))
    day = _day_of(ut, _INDIA)
    return [day - timedelta(days=ut < _moment(day, "sunrise"))]


def sankranti(year: int) -> list[date]:
    """Makar Sankranti: the day the Sun enters Capricorn by the stars; after sunset it is kept the next day."""
    ut = _enters(270, datetime(year, 1, 14))
    day = _day_of(ut, _INDIA)
    return [day + timedelta(days=ut > sky.sun_at(day, *_DELHI, rising=False, zone_hours=_INDIA))]


# ---------------------------------------------------------------- the Jewish year

def _elapsed(year: int) -> int:
    months = (235 * year - 234) // 19
    day = 29 * months + (12084 + 13753 * months) // 25920
    return day + (3 * (day + 1) % 7 < 3)


def rosh_hashanah(year: int) -> date:
    """The first day of a Jewish year (5787 began on 12 September 2026)."""
    before, now, after = _elapsed(year - 1), _elapsed(year), _elapsed(year + 1)
    return date.fromordinal(now + (2 if after - now == 356 else 1 if now - before == 382 else 0) - 1373427)


def _jewish(year: int, name: str) -> date:
    own = year + 3761 if name in {"new", "atonement", "booths", "torah", "lights"} else year + 3760
    start = rosh_hashanah(own)
    if name == "lights":
        return start + timedelta(days=83 + ((rosh_hashanah(own + 1) - start).days % 10 == 5))
    if name in {"new", "atonement", "booths", "torah"}:
        return start + timedelta(days={"new": 0, "atonement": 9, "booths": 14, "torah": 22}[name])
    passover = rosh_hashanah(own + 1) - timedelta(days=163)
    return passover + timedelta(days={"passover": 0, "lots": -30, "weeks": 50}[name])


# ---------------------------------------------------------------- the Chinese year

_CHINA = 8.0
ANIMALS = ("Rat", "Ox", "Tiger", "Rabbit", "Dragon", "Snake", "Horse", "Goat", "Monkey", "Rooster", "Dog", "Pig")


@lru_cache(maxsize=256)
def _chinese(year: int) -> dict[int, date]:
    """The first day of each month of a Chinese year (an extra month is left out). The winter solstice lies in month 11."""
    def last_new(day: date) -> float:
        ut = sky.phase_near(_at(day, 12, _CHINA), 0)
        return ut if _day_of(ut, _CHINA) <= day else sky.phase_near(ut - sky.MONTH, 0)

    first, last = (last_new(_day_of(sky.season(y, 3), _CHINA)) for y in (year - 1, year))
    news = [sky.phase_near(first + index * sky.MONTH, 0) for index in range(round((last - first) / sky.MONTH) + 6)]
    days = [_day_of(new, _CHINA) for new in news]
    signs = [int(sky.sun(_at(day, 0, _CHINA) + sky.delta_t(new)).lon // 30) for day, new in zip(days, news)]
    long_year = round((last - first) / sky.MONTH) == 13
    # A year of 13 months: the first one in which the Sun enters no new sign is the extra one.
    extra = next((i for i in range(1, 13) if signs[i] == signs[i + 1]), None) if long_year else None
    months, number = {}, 11
    for index, day in enumerate(days):
        if index and index != extra:
            number = number % 12 + 1
        if index != extra and index > 0 and number not in months and (months or number == 1):
            months[number] = day
        if number == 10:
            break
    return months


def chinese_day(year: int, month: int, day: int) -> date:
    return _chinese(year)[month] + timedelta(days=day - 1)


def nowruz(year: int) -> date:
    """The day of the March equinox in Iran, or the day after when it comes past noon there."""
    moment = sky.moment_of(sky.season(year, 0)) + timedelta(hours=3.5)
    return moment.date() + timedelta(days=moment.hour >= 12)


# ---------------------------------------------------------------- the names

@dataclass(frozen=True)
class Feast:
    name: str
    words: str                                                          # how it is written, as a pattern
    days: Callable[[int], list[date]]                                   # where it falls in a year
    note: str = ""                                                      # why the day may differ
    beside: Callable[[date], str] | None = None                         # what belongs with it, said in brackets
    where: str = ""                                                     # "in the United States"
    lasts: int = 1
    also: tuple[str, ...] = ()                                          # other names of the same day, repeated in the answer when one was used


MOON_SEEN = ("The exact day follows the sighting of the new moon: it can come a day later, as it often does in India, Pakistan and Bangladesh.")
ALMANAC = "Almanacs can differ by a day from one region to another."


def _short(day: date) -> str:
    return f"{day.day} {day:%B}"


def _fixed(month: int, day: int) -> Callable[[int], list[date]]:
    return lambda year: [date(year, month, day)]


def _easter(days: int) -> Callable[[int], list[date]]:
    return lambda year: [easter(year) + timedelta(days=days)]


def _nth(month: int, weekday: int, count: int) -> Callable[[int], list[date]]:
    return lambda year: [nth(year, month, weekday, count)]


def _moon(month: int, day: int = 1) -> Callable[[int], list[date]]:
    return lambda year: hijri_day(year, month, day)


def _indian(month: int, lunar_day: int, part: str) -> Callable[[int], list[date]]:
    return lambda year: indian_day(year, month, lunar_day, part)


def _faith(name: str) -> Callable[[int], list[date]]:
    return lambda year: [_jewish(year, name)]


def _china(month: int, day: int) -> Callable[[int], list[date]]:
    return lambda year: [chinese_day(year, month, day)]


def ramadan_ends(start: date) -> date:
    """The last day of the Ramadan that begins on `start`."""
    return next(day for year in (start.year, start.year + 1) for day in hijri_day(year, 10) if day > start) - timedelta(days=1)


def _with_ramadan(start: date) -> str:
    end = ramadan_ends(start)
    return f"until {_short(end)}; Eid al-Fitr is {_short(end + timedelta(days=1))}"


def _with_new_year(day: date) -> str:
    return f"the Year of the {ANIMALS[(day.year - 4) % 12]} begins"


def _with_easter(day: date) -> str:
    return f"Good Friday {_short(day - timedelta(days=2))}, Easter Monday {_short(day + timedelta(days=1))}"


def _eve(day: date) -> str:
    return f"from sunset on {_short(day - timedelta(days=1))}"


_AL = r"(?:\s+|-)?(?:al|ul|ui|il)?(?:\s+|-)?"
_DAY = r"(?:\s+day)?"
_S = r"(?:['’]?s|s['’])?"

FEASTS: tuple[Feast, ...] = (
    # the churches
    Feast("Easter", r"easter(?:\s+(?:sunday|day|weekend))?", _easter(0), beside=_with_easter),
    Feast("Good Friday", r"good\s+friday", _easter(-2)),
    Feast("Easter Monday", r"easter\s+monday", _easter(1)),
    Feast("Palm Sunday", r"palm\s+sunday", _easter(-7)),
    Feast("Maundy Thursday", r"(?:maundy|holy)\s+thursday", _easter(-3)),
    Feast("Ash Wednesday", r"ash\s+wednesday", _easter(-46), beside=lambda day: "Lent begins"),
    Feast("Lent", r"lent", _easter(-46), beside=lambda day: f"Ash Wednesday; Easter is {_short(day + timedelta(days=46))}", lasts=46),
    Feast("Shrove Tuesday", r"shrove\s+tuesday|pancake\s+(?:day|tuesday)|mardi\s+gras|fat\s+tuesday", _easter(-47), also=("Pancake Day", "Mardi Gras", "Fat Tuesday")),
    Feast("Carnival", r"(?:the\s+)?(?:rio\s+)?carnival", _easter(-51), beside=lambda day: f"in Rio de Janeiro; until Ash Wednesday, {_short(day + timedelta(days=5))}", lasts=6),
    Feast("Ascension Day", r"ascension(?:\s+(?:day|thursday))?", _easter(39)),
    Feast("Pentecost", r"pentecost(?:\s+sunday)?|whit\s*sun(?:day)?", _easter(49), also=("Whitsun", "Whit Sunday")),
    Feast("Whit Monday", r"whit\s+monday|pentecost\s+monday", _easter(50)),
    Feast("Corpus Christi", r"corpus\s+christi", _easter(60)),
    Feast("Orthodox Easter", r"(?:orthodox|greek|russian|coptic|eastern)\s+easter(?:\s+sunday)?", lambda year: [orthodox_easter(year)]),
    Feast("Orthodox Christmas", r"(?:orthodox|russian|coptic|serbian)\s+christmas(?:\s+day)?", _fixed(1, 7)),
    Feast("Advent Sunday", r"(?:the\s+)?(?:first\s+sunday\s+of\s+)?advent(?:\s+sunday)?", lambda year: [nth(year, 12, 6, 1) if nth(year, 12, 6, 4) < date(year, 12, 25) else nth(year, 11, 6, -1)]),
    Feast("Epiphany", r"epiphany|three\s+kings(?:['’])?(?:\s+day)?", _fixed(1, 6)),
    Feast("Christmas Eve", r"christmas\s+eve", _fixed(12, 24)),
    Feast("Christmas Day", r"christmas(?:\s+day)?|xmas", _fixed(12, 25)),
    Feast("Boxing Day", r"boxing\s+day|st\.?\s+stephen['’]?s\s+day", _fixed(12, 26)),
    Feast("All Saints' Day", r"all\s+saints['’]?(?:\s+day)?", _fixed(11, 1)),
    Feast("St Patrick's Day", rf"(?:st\.?|saint|paddy['’]?s|st\.?\s+paddy['’]?s)\s*(?:patrick{_S})?\s*day", _fixed(3, 17)),
    Feast("St George's Day", rf"(?:st\.?|saint)\s+george{_S}\s+day", _fixed(4, 23)),
    Feast("St Andrew's Day", rf"(?:st\.?|saint)\s+andrew{_S}\s+day", _fixed(11, 30)),
    Feast("St David's Day", rf"(?:st\.?|saint)\s+david{_S}\s+day", _fixed(3, 1)),
    # Islam
    Feast("Ramadan", r"rama[dz]h?[ao]n|ramzan", _moon(9), MOON_SEEN, _with_ramadan, lasts=30),
    Feast("Eid al-Fitr", rf"eid{_AL}fitr|(?:ramadan|ramzan)\s+eid|(?:choti|small|little)\s+eid", _moon(10), MOON_SEEN, also=("Ramadan Eid", "Choti Eid")),
    Feast("Eid al-Adha", rf"eid{_AL}(?:adha|azha|zuha)|bakr[ai]?\s*-?\s*eid|bakrid|(?:big|bari)\s+eid|kurban\s+bayram[ıi]?", _moon(12, 10), MOON_SEEN, also=("Bakrid", "Bakra Eid", "Bari Eid", "Kurban Bayramı")),
    Feast("the Islamic new year", r"(?:the\s+)?(?:islamic|muslim|hijri|arabic)\s+new\s+year|(?:first\s+of\s+)?muharram", _moon(1), MOON_SEEN,
          lambda day: f"1 Muharram {hijri_of(day)[0]}"),
    Feast("Ashura", r"(?:the\s+)?(?:day\s+of\s+)?ashura(?:h)?", _moon(1, 10), MOON_SEEN),
    Feast("Mawlid, the Prophet's birthday", rf"mawlid(?:{_AL}nabi)?|(?:eid\s*-?\s*e?\s*-?\s*)?milad(?:\s*-?\s*(?:un|e|al|ul)\s*-?\s*nabi)?|(?:the\s+)?prophet{_S}\s+birthday", _moon(3, 12), MOON_SEEN),
    Feast("the Day of Arafah", r"(?:the\s+)?(?:day\s+of\s+arafa[ht]?|arafa[ht]?(?:\s+day)?)", _moon(12, 9), MOON_SEEN),
    Feast("Hajj", r"(?:the\s+)?hajj", _moon(12, 8), MOON_SEEN, lambda day: f"until {_short(day + timedelta(days=5))}", lasts=6),
    Feast("Laylat al-Qadr", r"laylat\s*(?:al|ul)?\s*-?\s*qadr|shab\s*-?\s*e\s*-?\s*qadr|(?:the\s+)?night\s+of\s+power", _moon(9, 27),
          "It is most often kept on the evening before the 27th day of Ramadan."),
    Feast("Shab-e-Barat", r"shab\s*-?\s*e\s*-?\s*barat", _moon(8, 15), MOON_SEEN),
    Feast("Isra and Mi'raj", r"(?:al\s*-?\s*)?isra(?:\s+(?:and|wal)\s+mi['’]?raj)?|shab\s*-?\s*e\s*-?\s*mi['’]?raj", _moon(7, 27), MOON_SEEN),
    # India
    Feast("Diwali", r"(?:diwali|deepaval[iy]|deepawali|divali)(?:\s+(?:day|puja))?|lakshmi\s+puja", _indian(6, 30, "dusk"), ALMANAC, also=("Deepavali", "Lakshmi Puja")),
    Feast("Holi", r"holi", holi, ALMANAC, lambda day: "the bonfire, Holika Dahan, is the evening before"),
    Feast("Dussehra", r"dussehra|dasara|dussera|dushera|vijaya?dashami", _indian(6, 10, "afternoon"), ALMANAC, also=("Vijayadashami", "Dasara")),
    Feast("Navratri", r"(?:sharad\s+)?navr?atri|navaratri", _indian(6, 1, "sunrise"), ALMANAC, lambda day: "nine nights, up to Dussehra", lasts=9),
    Feast("Ganesh Chaturthi", r"ganesh(?:a)?\s+chaturthi|vinayaka?\s+chav?i?turthi|vinayaka?\s+chavithi", _indian(5, 4, "midday"), ALMANAC),
    Feast("Raksha Bandhan", r"raksha\s*bandhan|rakhi(?:\s+purnima)?", _indian(4, 15, "morning"), ALMANAC),
    Feast("Janmashtami", r"(?:krishna\s+)?janma\s*ashtami|janmashtami|gokulashtami", _indian(4, 23, "sunrise"), "It is kept through the night, in some places the night before."),
    Feast("Maha Shivaratri", r"(?:maha\s*)?shiva?\s*ratri", _indian(10, 29, "midnight"), ALMANAC),
    Feast("Ram Navami", r"ram(?:a)?\s*navami", _indian(0, 9, "midday"), ALMANAC),
    Feast("Ugadi", r"ugadi|gudi\s+padwa|yugadi", _indian(0, 1, "sunrise"), ALMANAC),
    Feast("Makar Sankranti", r"makar(?:a)?\s+sankrant[hi]+|pongal|sankranti", sankranti, ALMANAC, also=("Pongal",)),
    Feast("Vaisakhi", r"[vb]aisakhi|(?:the\s+)?sikh\s+new\s+year", vaisakhi, ALMANAC, also=("Baisakhi",)),
    Feast("Tamil New Year", r"(?:the\s+)?tamil\s+new\s+year|puthandu|vishu", _fixed(4, 14), ALMANAC, also=("Puthandu", "Vishu")),
    Feast("Bengali New Year", r"(?:the\s+)?bengali\s+new\s+year|pohela?\s+bo[iy]shakh", _fixed(4, 14), beside=lambda day: "in Bangladesh; in West Bengal mostly the day after", also=("Pohela Boishakh",)),
    Feast("Buddha Purnima", r"budd?h(?:a|ist)?\s+(?:purnima|jayanti)|vesa[kc]k?(?:\s+day)?|buddha['’]?s\s+birthday", _indian(1, 15, "sunrise"), "Some countries keep it at another full moon or by their own calendar.", also=("Vesak",)),
    Feast("Akshaya Tritiya", r"akshaya\s+tr[iu]ti?ya", _indian(1, 3, "midday"), ALMANAC),
    Feast("Rath Yatra", r"(?:jagannath\s+)?rath(?:a)?\s+yatra", _indian(3, 2, "sunrise"), ALMANAC),
    Feast("Guru Purnima", r"guru\s+purnima", _indian(3, 15, "sunrise"), ALMANAC),
    Feast("Durga Ashtami", r"durga\s+(?:puja|pooja|ashtami)|maha\s*ashtami", _indian(6, 8, "sunrise"), ALMANAC, lambda day: "the great day of Durga Puja, which runs up to Dussehra", also=("Durga Puja",)),
    Feast("Karwa Chauth", r"karv?w?a\s+chauth", _indian(6, 19, "dusk"), ALMANAC),
    Feast("Dhanteras", r"dhan\s*teras", _indian(6, 28, "dusk"), ALMANAC),
    Feast("Bhai Dooj", r"bhai\s+d(?:oo|u)j|bhaiya\s+dooj", _indian(7, 2, "midday"), ALMANAC),
    Feast("Chhath Puja", r"chh?ath(?:\s+(?:puja|pooja))?", _indian(7, 6, "dusk"), ALMANAC),
    Feast("Guru Nanak Jayanti", r"guru\s+nanak(?:['’]?s)?\s+(?:jayanti|birthday)|gurpurab", _indian(7, 15, "sunrise"), ALMANAC, also=("Gurpurab",)),
    Feast("Mahavir Jayanti", r"mahavir(?:a)?\s+jayanti", _indian(0, 13, "sunrise"), ALMANAC),
    Feast("Vasant Panchami", r"[bv]asant\s+panchami|saraswati\s+(?:puja|pooja)", _indian(10, 5, "morning"), ALMANAC, also=("Saraswati Puja", "Basant Panchami")),
    Feast("Onam", r"onam|thiruvonam", onam, ALMANAC),
    Feast("Gandhi Jayanti", r"gandhi\s+jayanti|gandhi['’]?s\s+birthday", _fixed(10, 2)),
    # the Jewish year
    Feast("Rosh Hashanah", r"rosh\s*-?\s*ha\s*-?\s*shana[h]?|(?:the\s+)?jewish\s+new\s+year", _faith("new"), beside=_eve),
    Feast("Yom Kippur", r"yom\s+kipp?ur|(?:the\s+)?day\s+of\s+atonement", _faith("atonement"), beside=_eve),
    Feast("Sukkot", r"sukk?ot(?:h)?", _faith("booths"), beside=_eve, lasts=7),
    Feast("Simchat Torah", r"simcha[ts]\s+torah", _faith("torah"), beside=_eve),
    Feast("Hanukkah", r"(?:c?h)an+uk+ah?|hanukah", _faith("lights"), beside=lambda day: f"eight days, with the first candle on the evening of {_short(day - timedelta(days=1))}", lasts=8),
    Feast("Purim", r"purim", _faith("lots"), beside=_eve),
    Feast("Passover", r"passover|pesa[ck]h?", _faith("passover"), beside=_eve, lasts=8),
    Feast("Shavuot", r"shavu['’]?ot(?:h)?", _faith("weeks"), beside=_eve),
    # China and its neighbours
    Feast("the Chinese new year", r"(?:the\s+)?(?:chinese|lunar|vietnamese|korean)\s+new\s+year(?:['’]s)?(?:\s+day)?|(?:the\s+)?spring\s+festival|t[eế]t(?:\s+nguy[eê]n\s+[dđ][aá]n)?|seol+al", _china(1, 1), beside=_with_new_year),
    Feast("the Lantern Festival", r"(?:the\s+)?(?:chinese\s+)?lantern\s+festival", _china(1, 15)),
    Feast("the Dragon Boat Festival", r"(?:the\s+)?dragon\s+boat\s+festival|duanwu(?:\s+festival)?", _china(5, 5)),
    Feast("the Mid-Autumn Festival", r"(?:the\s+)?mid\s*-?\s*autumn(?:\s+festival)?|(?:the\s+)?moon(?:cake)?\s+festival|chuseok", _china(8, 15)),
    Feast("Nowruz", r"n[ao]w?ro?u?z|(?:the\s+)?(?:persian|iranian)\s+new\s+year", lambda year: [nowruz(year)], beside=lambda day: "the first day of spring"),
    # days of a country and of the year
    Feast("New Year's Day", rf"(?:the\s+)?new\s+year(?:{_S}\s+day)?", _fixed(1, 1)),
    Feast("New Year's Eve", rf"new\s+year{_S}\s+eve", _fixed(12, 31)),
    Feast("Valentine's Day", rf"(?:st\.?\s+)?valentine{_S}(?:\s+day)?", _fixed(2, 14)),
    Feast("Halloween", r"hal+ow['’]?e+n", _fixed(10, 31)),
    Feast("April Fools' Day", r"april\s+fool(?:['’]?s|s['’])?(?:\s+day)?", _fixed(4, 1)),
    Feast("Bonfire Night", r"bonfire\s+night|guy\s+fawkes(?:\s+(?:night|day))?", _fixed(11, 5)),
    Feast("International Women's Day", rf"(?:international\s+)?wom[ae]n{_S}\s+day", _fixed(3, 8)),
    Feast("Earth Day", r"earth\s+day", _fixed(4, 22)),
    Feast("Singles' Day", r"singles?(?:['’])?\s+day|double\s+11|double\s+eleven", _fixed(11, 11)),
    Feast("Groundhog Day", r"groundhog\s+day", _fixed(2, 2)),
    Feast("International Men's Day", rf"(?:international\s+)?men{_S}\s+day", _fixed(11, 19)),
    Feast("World Teachers' Day", r"(?:world\s+)?teacher(?:['’]?s|s['’])?\s+day", _fixed(10, 5), beside=lambda day: "5 September in India"),
    Feast("Election Day", r"(?:us\s+|the\s+us\s+)?election\s+day", lambda year: [nth(year, 11, 0, 1) + timedelta(days=1)], where="in the United States"),
    Feast("the US presidential election", r"(?:the\s+)?(?:us|u\.s\.|american|united\s+states)\s+(?:presidential\s+)?elections?|(?:the\s+)?presidential\s+elections?(?:\s+in\s+(?:the\s+)?(?:us|usa|america|united\s+states))?", lambda year: [nth(year, 11, 0, 1) + timedelta(days=1)] if year % 4 == 0 else []),
    Feast("the US midterm elections", r"(?:the\s+)?(?:us\s+)?mid\s*-?\s*terms?(?:\s+elections?)?", lambda year: [nth(year, 11, 0, 1) + timedelta(days=1)] if year % 4 == 2 else []),
    Feast("Thanksgiving", r"(?:american\s+|us\s+)?thanksgiving(?:\s+day)?", _nth(11, 3, 4), where="in the United States"),
    Feast("Thanksgiving", r"canadian\s+thanksgiving(?:\s+day)?", _nth(10, 0, 2), where="in Canada"),
    Feast("Black Friday", r"black\s+friday", lambda year: [nth(year, 11, 3, 4) + timedelta(days=1)], beside=lambda day: f"Cyber Monday {_short(day + timedelta(days=3))}"),
    Feast("Cyber Monday", r"cyber\s+monday", lambda year: [nth(year, 11, 3, 4) + timedelta(days=4)]),
    Feast("Giving Tuesday", r"giving\s+tuesday", lambda year: [nth(year, 11, 3, 4) + timedelta(days=5)]),
    Feast("Martin Luther King Jr. Day", r"(?:mlk|martin\s+luther\s+king(?:\s+jr\.?)?)(?:['’]?s)?\s+day", _nth(1, 0, 3), where="in the United States"),
    Feast("Presidents' Day", r"president(?:['’]?s|s['’])?\s+day", _nth(2, 0, 3), where="in the United States"),
    Feast("Memorial Day", r"memorial\s+day", _nth(5, 0, -1), where="in the United States"),
    Feast("Juneteenth", r"juneteenth", _fixed(6, 19), where="in the United States"),
    Feast("Columbus Day", r"columbus\s+day|indigenous\s+peoples?(?:['’]?s?)\s+day", _nth(10, 0, 2), where="in the United States"),
    Feast("Veterans Day", r"veterans?(?:['’]?s?)\s+day", _fixed(11, 11), where="in the United States"),
    Feast("Remembrance Day", r"remembrance\s+day|armistice\s+day", _fixed(11, 11)),
    Feast("Remembrance Sunday", r"remembrance\s+sunday", _nth(11, 6, 2), where="in the United Kingdom"),
    Feast("Mothering Sunday", r"mothering\s+sunday", _easter(-21), where="in the United Kingdom"),
    Feast("Burns Night", r"burns['’]?\s+(?:night|supper)", _fixed(1, 25)),
    Feast("Cinco de Mayo", r"cinco\s+de\s+mayo", _fixed(5, 5)),
    Feast("the Day of the Dead", r"(?:the\s+)?day\s+of\s+the\s+dead|d[ií]a\s+de\s+(?:los\s+)?muertos", _fixed(11, 2), beside=lambda day: "from 1 November"),
    Feast("Bastille Day", r"bastille\s+day", _fixed(7, 14)),
    Feast("Canada Day", r"canada\s+day", _fixed(7, 1)),
    Feast("Australia Day", r"australia\s+day", _fixed(1, 26)),
    Feast("Anzac Day", r"anzac\s+day", _fixed(4, 25)),
    Feast("Songkran", r"songkran", _fixed(4, 13)),
    Feast("Pi Day", r"pi\s+day", _fixed(3, 14)),
    Feast("Star Wars Day", r"star\s+wars\s+day", _fixed(5, 4)),
)

#: Days that fall differently from country to country: the countries' own words, then the day there.
_US, _UK = r"us|usa|u\.s\.?|america|(?:the\s+)?united\s+states|states", r"uk|u\.k\.?|britain|great\s+britain|england|scotland|wales|(?:the\s+)?united\s+kingdom|northern\s+ireland|ireland"
BY_COUNTRY: dict[str, tuple[str, tuple[Feast, ...]]] = {
    "mother": (r"mother(?:['’]?s|s['’])?\s+day", (
        Feast("Mother's Day", _UK, _easter(-21), where="in the UK and Ireland"),
        Feast("Mother's Day", _US + r"|canada|australia|new\s+zealand|india|germany|italy|japan|turkey|brazil|china", _nth(5, 6, 2), where="in the US, Canada, Australia, India and most of Europe"))),
    "father": (r"father(?:['’]?s|s['’])?\s+day", (
        Feast("Father's Day", _US + "|" + _UK + r"|canada|india|france|japan|china|pakistan", _nth(6, 6, 3), where="in the US, the UK, Canada and India"),
        Feast("Father's Day", r"australia|new\s+zealand", _nth(9, 6, 1), where="in Australia and New Zealand"))),
    "labour": (r"labou?r\s+day|may\s+day|international\s+workers['’]?\s+day", (
        Feast("Labor Day", _US + "|canada", _nth(9, 0, 1), where="in the US and Canada"),
        Feast("Labour Day", r"india|germany|france|spain|italy|china|europe|pakistan|uae|brazil|mexico", _fixed(5, 1), where="in most other countries"))),
    "independence": (r"independence\s+day|national\s+day|republic\s+day|(?:the\s+)?(?:4th|fourth)\s+of\s+july", ()),
}
#: Independence, national and republic days, asked with the country.
NATIONAL = {
    "us": (_US + r"|(?:4th|fourth)", 7, 4, "Independence Day", "in the United States"), "india": (r"india(?:n)?", 8, 15, "Independence Day", "in India"),
    "india-republic": (r"india(?:n)?", 1, 26, "Republic Day", "in India"), "pakistan": (r"pakistan(?:i)?", 8, 14, "Independence Day", "in Pakistan"),
    "bangladesh": (r"bangladesh(?:i)?", 3, 26, "Independence Day", "in Bangladesh"), "uae": (r"uae|(?:the\s+)?(?:united\s+arab\s+)?emirates", 12, 2, "National Day", "in the UAE"),
    "saudi": (r"saudi(?:\s+arabia)?|ksa", 9, 23, "National Day", "in Saudi Arabia"), "singapore": (r"singapore", 8, 9, "National Day", "in Singapore"),
    "malaysia": (r"malaysia", 8, 31, "Independence Day", "in Malaysia"), "indonesia": (r"indonesia", 8, 17, "Independence Day", "in Indonesia"),
    "nigeria": (r"nigeria(?:n)?", 10, 1, "Independence Day", "in Nigeria"), "ghana": (r"ghana", 3, 6, "Independence Day", "in Ghana"),
    "kenya": (r"kenya", 12, 12, "Independence Day", "in Kenya"), "mexico": (r"mexic(?:o|an)", 9, 16, "Independence Day", "in Mexico"),
    "brazil": (r"brazil(?:ian)?", 9, 7, "Independence Day", "in Brazil"), "philippines": (r"(?:the\s+)?philippines?|filipino", 6, 12, "Independence Day", "in the Philippines"),
    "germany": (r"german(?:y)?", 10, 3, "German Unity Day", "in Germany"), "qatar": (r"qatar", 12, 18, "National Day", "in Qatar"),
    "switzerland": (r"switzerland|swiss", 8, 1, "National Day", "in Switzerland"), "poland": (r"pol(?:and|ish)", 11, 11, "Independence Day", "in Poland"),
    "ukraine": (r"ukrain(?:e|ian)", 8, 24, "Independence Day", "in Ukraine"), "finland": (r"fin(?:land|nish)", 12, 6, "Independence Day", "in Finland"),
}


@lru_cache(maxsize=1)
def _patterns() -> tuple[tuple[re.Pattern[str], Feast], ...]:
    return tuple((re.compile(rf"(?i)(?:{feast.words})\Z"), feast) for feast in FEASTS)


@lru_cache(maxsize=512)
def feasts_named(name: str, country: str = "") -> tuple[Feast, ...]:
    """The day (or days, where countries differ) a name means; () for anything else. `country` is one named beside it."""
    value = " ".join(str(name or "").split()).strip(" .,?!")
    if re.fullmatch(r"(?i)eid(?:\s+(?:mubarak|day|holiday))?", value):
        return tuple(feast for feast in FEASTS if feast.name in {"Eid al-Fitr", "Eid al-Adha"})
    if re.fullmatch(r"(?i)thanksgiving(?:\s+day)?", value) and re.fullmatch(r"(?i)canada", country.strip()):
        value = "canadian thanksgiving"
    for pattern, feast in _patterns():
        if pattern.match(value):
            return (feast,)
    for key, (words, feasts) in BY_COUNTRY.items():
        # "UK Mother's Day", "Mother's Day in the US", "Indian Independence Day".
        said = re.fullmatch(rf"(?i)(?:(?P<before>[\w.\s]+?)\s+)?(?P<name>{words})", value)
        if not said:
            continue
        there = re.sub(r"(?i)^the\b\s*", "", " ".join((country or said["before"] or "").split()))
        if key == "independence" and not there and "july" not in said["name"].lower():
            # No country said: India's Republic Day is the best known one; for Independence Day the two most asked for.
            rows = [NATIONAL["india-republic"]] if "republic" in said["name"].lower() else [NATIONAL["us"], NATIONAL["india"]] if "independence" in said["name"].lower() else []
            return tuple(Feast(row[3], row[0], _fixed(row[1], row[2]), where=row[4]) for row in rows)
        if key == "independence":
            wanted = [(row, re.search(r"(?i)republic", said["name"]) is not None) for row in NATIONAL.values()
                      if re.fullmatch(rf"(?i)(?:the\s+)?(?:{row[0]})(?:['’]s)?", there or ("us" if "july" in said["name"].lower() else ""))]
            rows = [row for row, republic in wanted if republic == row[3].startswith("Republic")]
            return tuple(Feast(row[3], row[0], _fixed(row[1], row[2]), where=row[4]) for row in rows[:1])
        if not there:
            return feasts
        there = re.sub(r"(?i)^the\s+|['’]s$", "", there)
        named = {"british": "uk", "english": "uk", "american": "us", "indian": "india", "canadian": "canada", "australian": "australia", "irish": "ireland"}
        return tuple(feast for feast in feasts if re.fullmatch(rf"(?i)(?:{feast.words})", named.get(there.lower(), there)))
    return ()


# ---------------------------------------------------------------- days off

#: Days a government gave or moved for one occasion (gov.uk/bank-holidays): year -> (days taken away, days added).
_ONCE: dict[int, tuple[tuple[date, ...], dict[date, str]]] = {
    2022: ((date(2022, 5, 30),), {date(2022, 6, 2): "Spring bank holiday", date(2022, 6, 3): "Platinum Jubilee bank holiday", date(2022, 9, 19): "bank holiday for the funeral of Queen Elizabeth II"}),
    2023: ((), {date(2023, 5, 8): "bank holiday for the coronation of King Charles III"}),
}
_ONCE_SCOTLAND = {2026: {date(2026, 6, 15): "World Cup bank holiday"}}


def _moved(days: list[tuple[date, str]], taken: set[date]) -> dict[date, str]:
    """Holidays on a weekend go to the next weekday that is free; those on a weekday stay where they are."""
    found = {day: name for day, name in days if day.weekday() < 5}
    for day, name in days:
        if day.weekday() < 5:
            continue
        while day.weekday() > 4 or day in found or day in taken:
            day += timedelta(days=1)
        found[day] = f"{name} (substitute day)"
    return found


@lru_cache(maxsize=256)
def bank_holidays(year: int, nation: str = "england") -> dict[date, str]:
    """The bank holidays of England and Wales, Scotland or Northern Ireland, as gov.uk lists them for 2021 to 2029, and of the Republic of Ireland."""
    first_monday = {month: nth(year, month, 0, 1) for month in (2, 5, 6, 8)}
    if nation == "ireland":
        # The Irish law has no substitute days. St Brigid's Day is the first Monday of February, or 1 February when that is a Friday.
        brigid = date(year, 2, 1) if date(year, 2, 1).weekday() == 4 else first_monday[2]
        return {date(year, 1, 1): "New Year's Day", **({brigid: "St Brigid's Day"} if year >= 2023 else {}), date(year, 3, 17): "St Patrick's Day", easter(year) + timedelta(days=1): "Easter Monday", first_monday[5]: "May Day",
                first_monday[6]: "June holiday", first_monday[8]: "August holiday", nth(year, 10, 0, -1): "October holiday", date(year, 12, 25): "Christmas Day", date(year, 12, 26): "St Stephen's Day"}
    found = {easter(year) - timedelta(days=2): "Good Friday", first_monday[5]: "Early May bank holiday", nth(year, 5, 0, -1): "Spring bank holiday"}
    found[first_monday[8] if nation == "scotland" else nth(year, 8, 0, -1)] = "Summer bank holiday"
    if nation != "scotland":
        found[easter(year) + timedelta(days=1)] = "Easter Monday"
    new_year = [(date(year, 1, 1), "New Year's Day")] + ([(date(year, 1, 2), "2nd January")] if nation == "scotland" else [])
    if nation == "scotland" and date(year, 1, 1).weekday() == 6:
        found |= {date(year, 1, 2): "New Year's Day (substitute day)", date(year, 1, 3): "2nd January (substitute day)"}
    else:
        found |= _moved(new_year, set(found))
    single = {"scotland": [(date(year, 11, 30), "St Andrew's Day")], "northern ireland": [(date(year, 3, 17), "St Patrick's Day"), (date(year, 7, 12), "Battle of the Boyne")]}.get(nation, [])
    for day in single:
        found |= _moved([day], set(found))
    found |= _moved([(date(year, 12, 25), "Christmas Day"), (date(year, 12, 26), "Boxing Day")], set(found))
    away, more = _ONCE.get(year, ((), {}))
    found = {day: name for day, name in found.items() if day not in away} | more | (_ONCE_SCOTLAND.get(year, {}) if nation == "scotland" else {})
    return dict(sorted(found.items()))


@lru_cache(maxsize=64)
def federal_holidays(year: int) -> dict[date, str]:
    """The federal holidays of the United States on the day offices close (opm.gov): one on a Saturday on Friday, on a Sunday on Monday."""
    found = {nth(year, 1, 0, 3): "Martin Luther King Jr. Day", nth(year, 2, 0, 3): "Washington's Birthday (Presidents' Day)", nth(year, 5, 0, -1): "Memorial Day", nth(year, 9, 0, 1): "Labor Day", nth(year, 10, 0, 2): "Columbus Day",
             nth(year, 11, 3, 4): "Thanksgiving Day"}
    fixed = [(date(year, 1, 1), "New Year's Day"), (date(year, 6, 19), "Juneteenth"), (date(year, 7, 4), "Independence Day"), (date(year, 11, 11), "Veterans Day"), (date(year, 12, 25), "Christmas Day"), (date(year + 1, 1, 1), "New Year's Day")]
    for day, name in fixed:
        kept = day + timedelta(days={5: -1, 6: 1}.get(day.weekday(), 0))
        if kept.year == year and (name != "Juneteenth" or year >= 2021):
            found[kept] = name + (" (observed)" if kept != day else "")
    return dict(sorted(found.items()))


@lru_cache(maxsize=2048)
def _in_year(feast: Feast, year: int) -> tuple[date, ...]:
    return tuple(sorted(feast.days(year)))


def days_of(feast: Feast, year: int) -> tuple[date, ...]:
    return _in_year(feast, year) if FIRST <= year <= LAST else ()


def coming(feast: Feast, today: date) -> date | None:
    """The next time it falls, today included. A month such as Ramadan that is going on now is said by the caller."""
    return next((day for year in range(today.year, today.year + 5) for day in days_of(feast, year) if day >= today), None)


def gone(feast: Feast, today: date) -> date | None:
    return next((day for year in range(today.year, today.year - 5, -1) for day in reversed(days_of(feast, year)) if day < today), None)
