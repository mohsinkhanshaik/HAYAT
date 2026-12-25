# Dates, holidays, Sun and Moon

HAYAT works out questions about the calendar and the sky on this computer. It doesn't answer them from the model's
memory, which gave an eclipse of the past as the next one, and it doesn't need the web for them. Answers take a few
thousandths of a second; the first eclipse question for a country can take one to three seconds.

## What you can ask

| About | For example |
| --- | --- |
| Holidays and feasts, about 110 of them | "When is Easter 2028?", "How many days until Diwali?", "When does Ramadan start next year?", "When is Mother's Day in the UK?" |
| Bank and federal holidays | "Is Monday a bank holiday?", "Bank holidays in Scotland 2027", "Is Independence Day 2027 a federal holiday?" |
| The clocks | "When do the clocks go back in the UK?", "Do the clocks change in India?", "Have the clocks gone forward yet?" |
| The calendar itself | "When is the next leap year?", "What week number is it?", "The last Friday of March 2027", "How many working days are left this month?" |
| Days from a date | "What day is 100 days before my deadline on 14 March 2027?", "What date is 6 months after 31 August?", "How many weeks until 9 June?" |
| The time anywhere | "What time is it in Nairobi?", "What's the time in Tokyo and London?", "and in Kosovo?" Every country has its clock; one with several gets them all |
| The Sun | "What time is sunset in Leeds?", "When does it get dark tonight?", "How long is the day in Oslo today?" |
| Prayer times | "Prayer times in Bradford today", "What time is iftar in Istanbul?" |
| The Moon and the seasons | "When is the next full moon?", "How full is the moon tonight?", "When is the winter solstice?" |
| Eclipses | "When is the next total solar eclipse?", "Can I see the next lunar eclipse from London?", "What eclipses are there in 2027?" |

"And in 2029?", "and in the US?" or "what about Diwali?" right after an answer keeps the question. "Just the date." or
"Only the time." gives just that. In a longer request ("plan my Diwali party", "should I book the flights for Eid?") the
brain is given the worked-out dates, so that its plan is built on the right day.

A town HAYAT doesn't know by itself is looked up first (Open-Meteo's place search, which uses GeoNames); only the town's
name leaves the computer. Without a town the question is about where the computer is, if HAYAT knows that.

## How the dates are found

- **Sun, Moon and eclipses** ([app/sky.py](../app/sky.py)): the series in Jean Meeus's *Astronomical Algorithms*. Every
  solar eclipse from 2021 to 2040 and every lunar one from 2021 to 2030 (but for that of July 2027, which only grazes
  the pale edge of the shadow and is not counted here) agrees with NASA's lists: the day and the kind
  always, the hour within a minute, the length of the total or ring-shaped part within four seconds. Sunrise and sunset
  are good to about a minute on a flat horizon; hills and weather move them.
- **Feasts** ([app/moving_days.py](../app/moving_days.py)): Easter by the Church's rule (and the Orthodox one); the
  Muslim year by the Umm al-Qura calendar of Saudi Arabia; the Jewish, Chinese and Indian calendars from their own rules
  and the Moon. Months of the first three were compared with the calendars built into Windows (564 Muslim months,
  610 Chinese ones and the Jewish feasts of about 60 years, all the same), the Indian feasts with timeanddate.com for 2025 to
  2027.
- **Muslim feasts** follow the sighting of the new Moon. HAYAT says so, and for India, Pakistan and Bangladesh gives the
  day after, as it is in most years. **Indian feasts** can differ by a day from one almanac to another; it says that too.
- **Bank holidays** follow the law with its substitute days, for England and Wales, Scotland, Northern Ireland and
  Ireland (from 2021) and the United States. A day a government adds for one occasion is known only when it is on the
  list in the code (so far those of 2022, 2023 and 2026). For other countries HAYAT asks a public holiday service.
- **Clock changes** come from the time zone database that Python uses, so a country that changes its law is right after
  an update of that database, not before.
- **Prayer times** use the angles of the Muslim World League, or the authority most used in the country, and the earlier
  time for Asr. A mosque can differ by some minutes.

Years from 1900 to 2100 are covered. The path of an eclipse is named by the countries it crosses, from simplified
outlines of the countries: right at the edge of a path, use a detailed map.

## Reminders on these days

"Remind me the day before Diwali to buy sweets" and "remind me on the last Friday of every month" use the same dates: see
[timers, alarms and reminders](timers-and-reminders.md).

## Sources

- Eclipse Predictions by Fred Espenak, NASA's GSFC: <https://eclipse.gsfc.nasa.gov/SEdecade/SEdecade2021.html>,
  <https://eclipse.gsfc.nasa.gov/SEdecade/SEdecade2031.html>, <https://eclipse.gsfc.nasa.gov/LEdecade/LEdecade2021.html>
- UK bank holidays: <https://www.gov.uk/bank-holidays>
- US federal holidays: <https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/>
- Holidays of India (2025 to 2027) and Ireland (2027 and 2030): <https://www.timeanddate.com/holidays/>

Code: [app/calendar_facts.py](../app/calendar_facts.py) (reading the questions, wording the answers, the tool `sky_times`),
[app/sky.py](../app/sky.py), [app/moving_days.py](../app/moving_days.py). Tests:
[tests/test_calendar_facts.py](../tests/test_calendar_facts.py), [tests/test_sky.py](../tests/test_sky.py),
[tests/test_moving_days.py](../tests/test_moving_days.py).
