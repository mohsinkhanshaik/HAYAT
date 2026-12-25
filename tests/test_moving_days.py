"""Holidays whose date moves (app/moving_days.py), against published lists.

Bank holidays: https://www.gov.uk/bank-holidays. US federal holidays: the Office of Personnel Management
(https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/). Feasts of India: https://www.timeanddate.com/holidays/india/
for 2025, 2026 and 2027.
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from app import moving_days as days

ENGLAND = """
2021: 1/1 2/4 5/4 3/5 31/5 30/8 27/12 28/12
2022: 3/1 15/4 18/4 2/5 2/6 3/6 29/8 19/9 26/12 27/12
2023: 2/1 7/4 10/4 1/5 8/5 29/5 28/8 25/12 26/12
2024: 1/1 29/3 1/4 6/5 27/5 26/8 25/12 26/12
2025: 1/1 18/4 21/4 5/5 26/5 25/8 25/12 26/12
2026: 1/1 3/4 6/4 4/5 25/5 31/8 25/12 28/12
2027: 1/1 26/3 29/3 3/5 31/5 30/8 27/12 28/12
2028: 3/1 14/4 17/4 1/5 29/5 28/8 25/12 26/12
2029: 1/1 30/3 2/4 7/5 28/5 27/8 25/12 26/12
"""
#: Scotland's 1 and 2 January, or the days that stand in for them, and the day for St Andrew's.
SCOTLAND = {2021: ("1/1 4/1", "30/11"), 2022: ("3/1 4/1", "30/11"), 2023: ("2/1 3/1", "30/11"), 2024: ("1/1 2/1", "2/12"), 2025: ("1/1 2/1", "1/12"), 2026: ("1/1 2/1", "30/11"), 2027: ("1/1 4/1", "30/11"),
            2028: ("3/1 4/1", "30/11"), 2029: ("1/1 2/1", "30/11")}
#: The days the US government moves because the holiday falls on a weekend. A Saturday New Year's Day is kept on the 31 December before it.
FEDERAL = ("2010-12-31 2011-12-26 2012-01-02 2012-11-12 2015-07-03 2016-12-26 2017-01-02 2017-11-10 2018-11-12 2020-07-03 2021-06-18 2021-07-05 2021-12-24 2021-12-31 2022-06-20 2022-12-26 2023-01-02 2023-11-10 2026-07-03 2027-06-18 "
           "2027-07-05 2027-12-24 2027-12-31 2028-11-10 2029-11-12").split()

INDIA = {
    "makar sankranti": ("2025-01-14", "2026-01-14", ""), "vasant panchami": ("2025-02-02", "2026-01-23", "2027-02-11"), "maha shivaratri": ("2025-02-26", "2026-02-15", "2027-03-06"),
    "holi": ("2025-03-14", "2026-03-04", "2027-03-22"), "ugadi": ("2025-03-30", "2026-03-19", "2027-04-07"), "ram navami": ("2025-04-06", "2026-03-26", "2027-04-15"), "mahavir jayanti": ("2025-04-10", "2026-03-31", "2027-04-19"),
    "vaisakhi": ("2025-04-13", "2026-04-14", "2027-04-14"), "buddha purnima": ("2025-05-12", "2026-05-01", "2027-05-20"), "rath yatra": ("2025-06-27", "2026-07-16", "2027-07-05"), "guru purnima": ("2025-07-10", "2026-07-29", ""),
    "raksha bandhan": ("2025-08-09", "2026-08-28", "2027-08-17"), "janmashtami": ("2025-08-16", "2026-09-04", "2027-08-25"), "ganesh chaturthi": ("2025-08-27", "2026-09-14", "2027-09-04"), "onam": ("2025-09-05", "2026-08-26", "2027-09-12"),
    "navratri": ("2025-09-22", "2026-10-11", "2027-09-30"), "dussehra": ("2025-10-02", "2026-10-20", "2027-10-09"), "karva chauth": ("2025-10-10", "2026-10-29", "2027-10-18"), "diwali": ("2025-10-20", "2026-11-08", "2027-10-29"),
    "bhai dooj": ("2025-10-23", "2026-11-11", "2027-10-31"), "guru nanak jayanti": ("2025-11-05", "2026-11-24", "2027-11-14"),
}


def _listed(table: str) -> dict[int, list[date]]:
    return {int(year): [date(int(year), int(item.split("/")[1]), int(item.split("/")[0])) for item in rest.split()] for year, rest in (line.split(":") for line in table.strip().splitlines())}


def _days(value) -> list[date]:
    return sorted(item[0] if isinstance(item, tuple) else item for item in value)


@pytest.mark.parametrize("year,expected", _listed(ENGLAND).items())
def test_the_bank_holidays_of_england_are_the_governments(year, expected):
    assert _days(days.bank_holidays(year)) == expected


@pytest.mark.parametrize("year,expected", _listed(ENGLAND).items())
def test_northern_ireland_adds_two_days(year, expected):
    extra = {date(year, 3, 17): {2024: date(2024, 3, 18), 2029: date(2029, 3, 19)}.get(year, date(year, 3, 17)), date(year, 7, 12): {2025: date(2025, 7, 14), 2026: date(2026, 7, 13)}.get(year, date(year, 7, 12))}
    assert _days(days.bank_holidays(year, "northern ireland")) == sorted([*expected, *extra.values()])


@pytest.mark.parametrize("year", SCOTLAND)
def test_scotland_has_its_own(year):
    found, england = _days(days.bank_holidays(year, "scotland")), _listed(ENGLAND)[year]
    january, andrew = SCOTLAND[year]
    day = lambda said: date(year, int(said.split("/")[1]), int(said.split("/")[0]))  # noqa: E731
    assert found[:2] == [day(item) for item in january.split()] and day(andrew) in found
    monday = days.easter(year) + timedelta(days=1)
    assert monday not in found and days.nth(year, 8, 0, 1) in found and days.nth(year, 8, 0, -1) not in found
    assert set(england) - {date(year, 1, 1), monday, days.nth(year, 8, 0, -1), *found[:2]} <= set(found)
    if year == 2026:
        assert date(2026, 6, 15) in found                               # the day given for the World Cup


def test_the_moved_federal_holidays_are_the_governments():
    found = {day: name for year in range(2010, 2030) for day, name in days.federal_holidays(year).items()}
    # Christmas of 2010 fell on a Saturday; the government's list of moved days begins with the New Year's Day after it.
    assert [day.isoformat() for day, name in sorted(found.items()) if name.endswith("(observed)") and day > date(2010, 12, 24)] == FEDERAL
    assert date(2020, 6, 19) not in found and found[date(2023, 6, 19)] == "Juneteenth"    # a holiday since 2021
    assert len(days.federal_holidays(2026)) == 11


@pytest.mark.parametrize("name", INDIA)
def test_the_feasts_of_india_are_on_their_published_days(name):
    feast = days.feasts_named(name)[0]
    for year, expected in zip((2025, 2026, 2027), INDIA[name], strict=True):
        if expected:
            assert date.fromisoformat(expected) in days.days_of(feast, year), (name, year, days.days_of(feast, year))


@pytest.mark.parametrize("year,easter,orthodox", [(2024, "2024-03-31", "2024-05-05"), (2025, "2025-04-20", "2025-04-20"), (2026, "2026-04-05", "2026-04-12"), (2027, "2027-03-28", "2027-05-02"), (2038, "2038-04-25", "2038-04-25"), (1943, "1943-04-25", "1943-04-25")])
def test_easter(year, easter, orthodox):
    assert (days.easter(year).isoformat(), days.orthodox_easter(year).isoformat()) == (easter, orthodox)


#: First days of months of the Umm al-Qura, the Chinese and the Hebrew calendar as Windows' own calendars (.NET) give them.
@pytest.mark.parametrize("year,month,first", [(1446, 9, "2025-03-01"), (1447, 9, "2026-02-18"), (1448, 1, "2026-06-16"), (1448, 9, "2027-02-08"), (1448, 10, "2027-03-09"), (1448, 12, "2027-05-07"), (1449, 9, "2028-01-28")])
def test_the_muslim_calendar(year, month, first):
    day = date.fromisoformat(first)
    assert days.hijri_of(day) == (year, month, 1) and days.hijri_of(day - timedelta(days=1))[1] == (month - 2) % 12 + 1
    assert day in days.hijri_day(day.year, month)


def test_ramadan_can_come_twice_in_one_of_our_years():
    assert len(days.hijri_day(2030, 9)) == 2 and days.hijri_day(2030, 9)[0].month == 1 and days.hijri_day(2030, 9)[1].month == 12


@pytest.mark.parametrize("year,new_year,animal", [(2025, "2025-01-29", "Snake"), (2026, "2026-02-17", "Horse"), (2027, "2027-02-06", "Goat"), (2028, "2028-01-26", "Monkey"), (2033, "2033-01-31", "Ox"), (2034, "2034-02-19", "Tiger")])
def test_the_chinese_new_year(year, new_year, animal):
    assert days.chinese_day(year, 1, 1) == date.fromisoformat(new_year)
    assert days.ANIMALS[(year - 4) % 12].lower() == animal.lower()


@pytest.mark.parametrize("year,first", [(2025, "2025-09-23"), (2026, "2026-09-12"), (2027, "2027-10-02"), (2028, "2028-09-21"), (2029, "2029-09-10")])
def test_the_jewish_new_year(year, first):
    assert days.rosh_hashanah(year + 3761) == date.fromisoformat(first)


def test_a_feast_is_found_by_its_names_and_its_country():
    assert len(days.feasts_named("mothers day")) == 2                    # Britain's in March, the other one in May
    assert days.days_of(days.feasts_named("mothers day", "UK")[0], 2027) == (date(2027, 3, 7),) and days.days_of(days.feasts_named("mothers day", "US")[0], 2027) == (date(2027, 5, 9),)
    diwali = days.feasts_named("deepavali")[0]
    assert days.coming(diwali, date(2026, 12, 22)) == date(2027, 10, 29) and days.gone(diwali, date(2026, 12, 22)) == date(2026, 11, 8)
    assert days.feasts_named("a day at the beach") == ()


@pytest.mark.parametrize("year,expected", _listed("""
2027: 1/1 1/2 17/3 29/3 3/5 7/6 2/8 25/10 25/12 26/12
2030: 1/1 1/2 17/3 22/4 6/5 3/6 5/8 28/10 25/12 26/12
""").items())
def test_irelands_public_holidays_stay_on_their_day(year, expected):
    """https://www.timeanddate.com/holidays/ireland/: St Brigid's Day on 1 February when that is a Friday (2030) or a Monday; none moves off a weekend."""
    assert _days(days.bank_holidays(year, "ireland")) == expected
