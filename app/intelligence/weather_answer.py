"""The weather question itself answered first: "will it rain in Porto tomorrow?" -> "No: no rain is forecast ...".

`intelligence_around` gives a place's whole weather block. Asked for one thing on one day, the owner had to find the line
that answers it, and a weekend or a named weekday was not in it at all (2026-12-21). This reads the same MET Norway
forecast, which reaches about nine days, for the time that was asked, and says what it means for the question.

A forecast is a model's, never a measurement: the answer says "forecast", and its source line says the rest.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from typing import Any, Callable

from app.logging import log_swallowed

_log = logging.getLogger(__name__)

ABOUT = ("general", "rain", "snow", "umbrella", "coat", "wear", "temperature", "wind", "sun")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
#: Hours of the local day (from, to); past 24 is the next morning.
PARTS = {"tonight": (18, 30), "this morning": (6, 12), "this afternoon": (12, 18), "this evening": (17, 23)}
_NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "fourteen": 14}
#: The forecast gives whole days for about this long.
REACH_DAYS = 9
_FAHRENHEIT = {"US", "LR", "MM", "BS", "BZ", "KY", "PW", "FM", "MH"}


def local_hours(series: list[dict[str, Any]], longitude: float) -> list[dict[str, Any]]:
    """MET Norway's steps as rows of local time, temperature, wind, rain, cloud and weather symbol.

    The local time comes from the longitude (15 degrees an hour), as in live.daily_outlook: it can be an hour off.
    """
    offset = timedelta(hours=round(float(longitude) / 15))
    rows = []
    for entry in series:
        try:
            moment = datetime.fromisoformat(str(entry.get("time")).replace("Z", "+00:00")) + offset
        except ValueError:
            continue
        data = entry.get("data") or {}
        details = (data.get("instant") or {}).get("details") or {}
        hourly = data.get("next_1_hours")
        period = hourly or data.get("next_6_hours") or {}
        rows.append({"at": moment.replace(tzinfo=None), "temperature_c": details.get("air_temperature"),
                     "wind_ms": details.get("wind_speed"), "cloud_pct": details.get("cloud_area_fraction"),
                     "rain_mm": (period.get("details") or {}).get("precipitation_amount") or 0.0,
                     "hours": 1 if hourly else 6 if period else 0,
                     "symbol": str((period.get("summary") or {}).get("symbol_code") or "")})
    return rows


def between(rows: list[dict[str, Any]], start: datetime, end: datetime) -> dict[str, Any] | None:
    """Low, high, rain, wind and sky over a stretch of local time, or None when the forecast does not reach it."""
    inside = [row for row in rows if start <= row["at"] < end]
    temperatures = [row["temperature_c"] for row in inside if isinstance(row["temperature_c"], (int, float))]
    if not temperatures:
        return None
    winds = [row["wind_ms"] for row in inside if isinstance(row["wind_ms"], (int, float))]
    day = [row["cloud_pct"] for row in inside if isinstance(row["cloud_pct"], (int, float)) and 7 <= row["at"].hour <= 19]
    clouds = day or [row["cloud_pct"] for row in inside if isinstance(row["cloud_pct"], (int, float))]
    wet = [row for row in inside if row["rain_mm"] > 0]
    return {"low_c": min(temperatures), "high_c": max(temperatures), "rain_mm": round(sum(row["rain_mm"] for row in wet), 1),
            "rain_hours": min(sum(row["hours"] for row in wet), max(1, int((end - start).total_seconds() // 3600))),
            "wettest": max(wet, key=lambda row: row["rain_mm"] / max(1, row["hours"]))["at"].strftime("%H:%M") if wet else "",
            "max_wind_ms": max(winds) if winds else None, "cloud_pct": round(sum(clouds) / len(clouds)) if clouds else None,
            "snow": any("snow" in row["symbol"] or "sleet" in row["symbol"] for row in wet),
            "thunder": any("thunder" in row["symbol"] for row in inside), "steps": len(inside)}


def dates_for(when: str, today: date) -> list[date]:
    """The local days a "when" means; [] for the present moment and for a part of today."""
    text = " ".join(str(when or "").lower().split())
    if text in {"today", "so far today"}:
        return [today]
    if text == "tomorrow":
        return [today + timedelta(days=1)]
    if "weekend" in text:
        saturday = today + timedelta(days=(5 - today.weekday()) % 7)
        days = [today] if today.weekday() == 6 and "next" not in text else [saturday, saturday + timedelta(days=1)]
        return [day + timedelta(days=7) for day in days] if "next" in text and today.weekday() >= 5 else days
    if "next week" in text:
        monday = today + timedelta(days=7 - today.weekday())
        return [monday + timedelta(days=index) for index in range(7)]
    if match := re.search(r"\bnext (\d{1,2}|[a-z]+) days\b", text):
        ahead = int(match[1]) if match[1].isdigit() else _NUMBERS.get(match[1], 0)
        if ahead:
            return [today + timedelta(days=index) for index in range(min(ahead, 16))]
    if "week" in text or "few days" in text or "coming days" in text:
        return [today + timedelta(days=index) for index in range(7)]
    for index, name in enumerate(WEEKDAYS):
        if name in text:
            ahead = (index - today.weekday()) % 7
            return [today + timedelta(days=ahead or (7 if "next" in text else 0))]
    return []


def _degrees(celsius: float, fahrenheit: bool) -> str:
    text = f"{celsius * 9 / 5 + 32:.0f}°F ({celsius:.0f}°C)" if fahrenheit else f"{celsius:.0f}°C"
    return text.replace("-", "−").replace("−0°", "0°")


def _range(low: float, high: float) -> str:
    # "-6 to 1", because "-6–1" and "-11–-4" are hard to read.
    return f"{low:.0f} to {high:.0f}".replace("-", "−") if round(low) < 0 or round(high) < 0 else f"{low:.0f}–{high:.0f}"


def _span(low: float, high: float, fahrenheit: bool) -> str:
    if round(low) == round(high):
        return _degrees(high, fahrenheit)
    if fahrenheit:
        return f"{_range(low * 9 / 5 + 32, high * 9 / 5 + 32)}°F ({_range(low, high)}°C)"
    return f"{_range(low, high)}°C"


def _wind(speed: float | None, miles: bool) -> str:
    if speed is None:
        return ""
    words = ("calm" if speed < 1.6 else "a light breeze" if speed < 5.5 else "a fresh breeze" if speed < 10.8 else
             "strong wind" if speed < 17.2 else "a gale" if speed < 24.5 else "a storm")
    return f"{words}, up to {speed * 2.237:.0f} mph" if miles else f"{words}, up to {speed * 3.6:.0f} km/h"


def _rain(day: dict[str, Any]) -> str:
    amount, kind = day["rain_mm"], "snow or sleet" if day["snow"] else "rain"
    if amount < 0.2:
        return "dry"
    if amount < 1:
        return f"hardly any {kind} ({amount:g} mm)"
    size = "a little" if amount < 3 else "some" if amount < 8 else "a lot of" if amount < 20 else "heavy"
    return f"{size} {kind} ({amount:g} mm over about {day['rain_hours']} h)"


def _sky(cloud: float | None, night: bool = False) -> str:
    if cloud is None:
        return ""
    if night:
        return "clear" if cloud < 45 else "partly cloudy" if cloud < 70 else "cloudy"
    return "sunny" if cloud < 20 else "mostly sunny" if cloud < 45 else "partly cloudy" if cloud < 70 else "cloudy"


def _day_name(day: date, today: date) -> str:
    ahead = (day - today).days
    return {0: "today", 1: "tomorrow"}.get(ahead) or (f"on {day:%A}" if 0 < ahead < 7 else f"on {day:%A} {day.day} {day:%B}")


def verdict(about: str, day: dict[str, Any], place: str, when: str, fahrenheit: bool) -> str:
    """The question answered in one sentence, for a stretch of forecast."""
    rain, low, high, kind = day["rain_mm"], day["low_c"], day["high_c"], "snow or sleet" if day["snow"] else "rain"
    hours = f"over {day['rain_hours']} hour{'' if day['rain_hours'] == 1 else 's'}"
    amount = f"about {rain:g} mm of {kind} {hours}"
    night = when == "tonight"
    peak = f", most of it around {day['wettest']}" if day["wettest"] and day["rain_hours"] > 2 else ""
    if about == "umbrella":
        if rain < 0.2:
            return f"No umbrella needed: no rain is forecast for {place} {when}."
        if rain < 1:
            return f"Probably not needed: hardly any {kind} is forecast for {place} {when} ({rain:g} mm in all)."
        return f"Yes, take one: {amount} is forecast for {place} {when}{peak}."
    if about == "rain":
        if rain < 0.2:
            return f"No: no rain is forecast for {place} {when}."
        if rain < 1:
            return f"Hardly: only {rain:g} mm of {kind} is forecast for {place} {when}."
        return f"Yes: {amount} is forecast for {place} {when}{peak}."
    if about == "snow":
        if day["snow"]:
            return f"Yes: {amount} is forecast for {place} {when}."
        return f"No: no snow is forecast for {place} {when}" + (f", but {amount} is." if rain >= 0.2 else ".")
    if about in {"coat", "wear"}:
        wear = ("a warm coat" if high < 8 else "a coat" if high < 14 else "a light jacket" if high < 19 or low < 12 else "")
        lead = f"{wear[0].upper()}{wear[1:]}" if about == "wear" and wear else f"Yes, take {wear}" if wear else "No coat needed"
        return f"{lead}: {place} is {_span(low, high, fahrenheit)} {when}." + (
            f" And something against the {kind}: {amount.removeprefix('about ')} is forecast." if rain >= 1 else "")
    if about == "temperature":
        return f"{place} is {_span(low, high, fahrenheit)} {when}."
    if about == "wind":
        return f"{place} {when}: {_wind(day['max_wind_ms'], fahrenheit) or 'no wind figure in the forecast'}."
    if about == "sun":
        sky = _sky(day["cloud_pct"], night)
        return (f"{place} is forecast to be {sky} {when}" if sky else f"The forecast says nothing about the sky over {place} {when}") + (
            f", with {_rain(day)}." if rain >= 0.2 else ".")
    extra = [_sky(day["cloud_pct"], night), _rain(day), _wind(day["max_wind_ms"], fahrenheit)]
    return f"{place} {when}: {_span(low, high, fahrenheit)}, " + ", ".join(part for part in extra if part) + (
        ", with thunder possible" if day["thunder"] else "") + "."


class WeatherAnswers:
    def __init__(self, resolve: Callable[..., dict[str, Any]], live: Any, *, clock: Callable[[], datetime] | None = None) -> None:
        self.resolve, self.live = resolve, live
        self._clock = clock

    def forecast(self, place: str = "here", when: str = "now", about: str = "general") -> dict[str, Any]:
        """The forecast of a place for the time asked, the question's own answer first."""
        where = self.resolve(place)
        latitude, longitude = where["latitude"], where["longitude"]
        weather = self.live.weather(latitude, longitude, hours=True)
        rows = weather.pop("hours")
        if not rows:
            raise ValueError("MET Norway returned no forecast for this place.")
        about = about if about in ABOUT else "general"
        now = rows[0]["at"] if self._clock is None else self._clock()
        today, text = now.date(), " ".join(str(when or "now").lower().split())
        name = where["name"].split(",")[0].strip() or where["name"]
        fahrenheit = str(where.get("country_code") or "").upper() in _FAHRENHEIT
        midnight = datetime.combine(today, datetime.min.time())
        days: list[dict[str, Any]] = []
        for index in range(REACH_DAYS):
            start = midnight + timedelta(days=index)
            if day := between(rows, start, start + timedelta(days=1)):
                days.append({"date": start.date().isoformat(), "day": _day_name(start.date(), today).removeprefix("on "), **day})
        wanted = dates_for(text, today)
        lines: list[str] = []
        note = ""
        if text in PARTS:
            first, last = PARTS[text]
            stretch = between(rows, midnight + timedelta(hours=first), midnight + timedelta(hours=last))
            if stretch is None:
                note = f"The forecast has no hours left for {text}."
            else:
                lines.append(verdict(about, stretch, name, text, fahrenheit))
        elif wanted:
            by_date = {day["date"]: day for day in days}
            reached = [day for day in wanted if day.isoformat() in by_date]
            for day in reached:
                lines.append(verdict(about, by_date[day.isoformat()], name, _day_name(day, today), fahrenheit))
            if len(reached) < len(wanted):
                note = (f"The forecast reaches {REACH_DAYS} days, to {datetime.fromisoformat(days[-1]['date']):%A} "
                        f"{int(days[-1]['date'][-2:])}; it says nothing about later days." if days else "")
        else:
            lines += self._now(about, weather, days, name, fahrenheit)
        # What comes after the answer: the next days in short, unless the days themselves were the answer.
        picture = ""
        if lines and (about == "general" or len(wanted) > 1) and text not in PARTS:
            picture = self._picture(name, rows, days, [day.isoformat() for day in wanted], now, fahrenheit)
        coming = [] if len(wanted) > 1 else [day for day in days if day["date"] not in {item.isoformat() for item in wanted}
                                             or not lines][: 3 if about == "general" else 2]
        return {"explore": "weather_forecast", "place": where["name"], "when": text, "about": about, "answer": lines,
                "note": note, "now": weather, "days": days,
                "coming": [f"{day['day'].capitalize()}: {_span(day['low_c'], day['high_c'], fahrenheit)}, {_rain(day)}" for day in coming],
                **({"picture": picture} if picture else {}),
                "source": weather["source"], "basis": "A forecast is a model's calculation, not a measurement at the place."}

    @staticmethod
    def _picture(name: str, rows: list[dict[str, Any]], days: list[dict[str, Any]], wanted: list[str], now: datetime, fahrenheit: bool) -> str:
        """The answer drawn: the hours of one or two days, or the days one beside the other. "" when it can't be; the words stand alone then."""
        from app.intelligence import weather_card

        source = f"Forecast of MET Norway, read at {datetime.now():%H:%M}."
        try:
            if 1 <= len(wanted) <= 2:
                first = datetime.fromisoformat(wanted[0])
                start, end = max(first + timedelta(hours=6 if len(wanted) == 1 else 8), now), first + timedelta(days=len(wanted))
                columns = weather_card.of_hours(rows, start, end)
                when = " and ".join(f"{datetime.fromisoformat(day):%A}" for day in wanted) + (f" {first.day} {first:%B}" if len(wanted) == 1 else "")
                title = f"{name}, {'today, ' if wanted[0] == now.date().isoformat() and len(wanted) == 1 else ''}{when}"
                source += " The hours are those of the place."
            else:
                columns = weather_card.of_days(days, wanted)
                title = f"{name}, {'the next' if not wanted or wanted[0] == now.date().isoformat() else 'these'} {len(columns)} days"
            return str(weather_card.draw(title, columns, fahrenheit=fahrenheit, source=source)) if len(columns) >= 2 else ""
        except Exception:
            log_swallowed(_log, "drawing the forecast")
            return ""

    @staticmethod
    def _now(about: str, weather: dict[str, Any], days: list[dict[str, Any]], name: str, fahrenheit: bool) -> list[str]:
        """The answer about this hour, with what the rest of today adds to it."""
        temperature, rain = weather.get("temperature_c"), weather.get("precipitation_next_hour_mm") or 0
        wind = _wind(weather.get("wind_speed_ms"), fahrenheit).replace("up to ", "")
        symbol = str(weather.get("summary") or "")
        kind = "snow or sleet" if "snow" in symbol or "sleet" in symbol else "rain"
        today = days[0] if days and days[0]["day"] == "today" else None
        later = bool(today) and today["rain_mm"] >= 0.2
        if about in {"rain", "snow", "umbrella"}:
            if about == "umbrella" and today is not None:
                return [verdict(about, today, name, "today", fahrenheit)]
            if rain > 0 and (about != "snow" or kind != "rain"):
                return [f"Yes: {rain:g} mm of {kind} is forecast for {name} this hour."]
            more = (f" Later today {today['rain_mm']:g} mm of {'snow or sleet' if today['snow'] else 'rain'} is forecast, most of it "
                    f"around {today['wettest']}." if later else " None is forecast for the rest of today either." if today else "")
            return [f"No: no {'snow' if about == 'snow' else 'rain'} is forecast for {name} this hour.{more}"]
        if about in {"coat", "wear"} and today is not None:
            return [verdict(about, today, name, "today", fahrenheit)]
        if temperature is None:
            return [f"The forecast gives no temperature for {name} this hour."]
        if about == "temperature":
            steady = bool(today) and round(today["low_c"]) == round(today["high_c"])
            return [f"{name} is {_degrees(temperature, fahrenheit)} now" + (
                "" if not today else ", and stays about that today" if steady and round(temperature) == round(today["high_c"]) else
                f"; for the rest of today {_span(today['low_c'], today['high_c'], fahrenheit)} is forecast") + "."]
        if about == "wind":
            return [f"{name} now: {wind or 'no wind figure in the forecast'}" + (
                f"; today {_wind(today['max_wind_ms'], fahrenheit)}." if today and today.get("max_wind_ms") else ".")]
        dark = symbol.endswith("_night")
        sky = _sky(weather.get("cloud_pct"), dark)
        if about == "sun":
            return [f"{name} is {sky + ' and ' if sky else ''}{_degrees(temperature, fahrenheit)} now."]
        parts = [_degrees(temperature, fahrenheit), sky, f"{rain:g} mm of {kind} this hour" if rain else "no rain this hour", wind]
        lines = [f"{name} now: " + ", ".join(part for part in parts if part) + "."]
        if today is not None:
            lines.append(f"Today: {_span(today['low_c'], today['high_c'], fahrenheit)}, {_rain(today)}"
                         + (f", most of it around {today['wettest']}" if today["rain_mm"] >= 1 and today["wettest"] else "") + ".")
        return lines


def report_lines(value: dict[str, Any]) -> list[str]:
    lines = list(value["answer"])
    if value["note"]:
        lines.append(value["note"])
    said = " ".join(lines).lower()
    lines += [line for line in value["coming"] if not (line.lower().startswith("today:") and "today:" in said)]
    # Which Porto it is: "Tokyo, Tokyo, Japan" says it once.
    parts = list(dict.fromkeys(part.strip() for part in value["place"].split(",") if part.strip()))
    if len(parts) > 1:
        lines.append(f"For {', '.join(parts)}.")
    if value.get("picture"):
        lines.append(value["picture"])
    return lines


def register_weather_tool(registry: Any, answers: WeatherAnswers) -> None:
    registry.register(
        "weather_forecast",
        "The weather at a place, now or at the time asked (tonight, tomorrow, this weekend, a weekday, up to nine days ahead), "
        "with the question itself answered first: will it rain or snow, is an umbrella or a coat needed, what to wear, how warm, "
        "windy or sunny.",
        {"type": "object", "properties": {
            "place": {"type": "string", "maxLength": 200, "description": "A city, town, landmark or \"lat, lon\"; \"here\" for the owner's own place"},
            "when": {"type": "string", "maxLength": 40, "description": "now, today, tonight, tomorrow, this weekend, this week, next week, or a weekday"},
            "about": {"type": "string", "enum": list(ABOUT)}}, "additionalProperties": False},
        "low", "public_web_read", answers.forecast)
