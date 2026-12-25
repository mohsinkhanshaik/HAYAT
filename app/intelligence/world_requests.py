"""Everyday world questions mapped to the intelligence tools.

"Which planes are flying over Dubai", "is it going to rain in Lahore tomorrow",
"any storms near Florida", "give me a world brief", "watch Istanbul for
earthquakes". Before this they were ordinary chat or a generic web search, so
the model answered live-world questions from memory. Each request becomes one
read of HAYAT's public feeds; questions *about* a hazard ("what causes
earthquakes", "how do hurricanes form") stay ordinary questions.
"""
from __future__ import annotations

import re
from typing import Any

# Hazard words -> merged-event category (app/intelligence/objects.py).
_HAZARDS = (
    (r"earthquakes?|quakes?|tremors?|seismic\s+activity", "earthquakes"),
    (r"wildfires?|forest\s+fires?|bush\s*fires?|fires", "wildfires"),
    (r"(?:severe\s+|bad\s+)?(?:thunder)?storms?|hurricanes?|typhoons?|cyclones?|tornado(?:e)?s?|severe\s+weather", "severe_weather"),
    (r"floods?|flooding", "floods"),
    (r"tsunamis?(?:\s+(?:warnings?|alerts?))?", "tsunami"),
    (r"volcan(?:o|oes|ic\s+eruptions?|ic\s+activity)|eruptions?", "volcanoes"),
    (r"conflicts?|fighting|clashes", "conflict"),
    (r"(?<!cyber\s)(?<!cyber)attacks?|explosions?|bombings?", "attack"),
    (r"emergenc(?:y|ies)|disasters?", "emergency"),
    (r"(?:disease\s+)?outbreaks?|epidemics?|pandemics?", "health"),
    (r"asteroids?|meteors?|fireballs?|near[\s-]earth\s+objects?|space\s+rocks?", "space"),
    (r"air\s+quality|air\s+pollution|haze|smog|pollution", "air_quality"),
)
_HAZARD = "|".join(f"(?:{words})" for words, _ in _HAZARDS)
# Feeds read by the brief rather than the merged events.
_FEEDS = (
    (r"cyber[\s-]*(?:attacks?|security\s+(?:alerts?|incidents?|news)|threats?|incidents?)|ransomware(?:\s+attacks?)?|"
     r"(?:major\s+)?(?:hacks|data\s+breaches)|(?:new\s+)?(?:exploited\s+)?vulnerabilit(?:y|ies)", "cyber"),
    (r"space\s+weather|solar\s+(?:storms?|flares?|activity)|geomagnetic\s+(?:storms?|activity)|aurora\s+(?:alerts?|forecast)",
     "space_weather"),
)
# Watch feeds per hazard; every key exists in app/intelligence/feeds.BY_KEY.
_WATCH_FEEDS = {
    "earthquakes": ["earthquakes", "earthquakes_emsc", "earthquakes_jma", "earthquakes_geonet", "earthquakes_bmkg"],
    "wildfires": ["wildfires_us", "natural_events"],
    "severe_weather": ["storms_nhc", "natural_events", "disasters", "aviation_sigmet", "warnings_hko"],
    "floods": ["disasters", "natural_events", "floods_uk"],
    "volcanoes": ["natural_events", "disasters", "volcanoes_usgs", "volcanoes_geonet"],
    "tsunami": ["tsunami_ntwc", "tsunami_ptwc", "earthquakes", "earthquakes_emsc", "disasters"],
    "health": ["outbreaks_who"],
    "space": ["asteroids_jpl", "fireballs_jpl"],
    "air_quality": ["air_quality_sg"],
    "cyber": ["cyber"],
    "space_weather": ["space_weather", "geomagnetic_kp", "solar_flares"],
}
# Feeds read before answering a hazard question, so "none" means none was
# reported, not that the feed was never fetched. Cooldowns still apply.
_NEWS_FEEDS = ["gdelt_security", "news_bbc_world", "news_aljazeera", "news_un"]
_REFRESH_FEEDS = {**_WATCH_FEEDS, "conflict": _NEWS_FEEDS, "attack": _NEWS_FEEDS, "emergency": [*_NEWS_FEEDS, "disasters"]}
_EVENT_FEEDS = ["earthquakes", "earthquakes_emsc", "natural_events", "disasters", "wildfires_us", "storms_nhc",
                "gdelt_security", "airports_faa", "tsunami_ntwc", "tsunami_ptwc", "volcanoes_usgs", "volcanoes_geonet",
                "outbreaks_who"]

_LEAD = r"^(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:please\s+)?(?:(?:can|could|would)\s+(?:you|u)\s+)?(?:please\s+)?"
# A time phrase ("in the last 24 hours") is never a place.
_PLACE = r"(?P<place>(?!(?:the\s+)?(?:last|past|next|coming)\s)[^\s,?.!].{0,60}?)"
_WHEN = (r"(?:\s*,?\s*(?P<when>right\s+now|now|today|tonight|tomorrow|this\s+(?:morning|afternoon|evening|week|weekend)|"
         r"at\s+the\s+moment|currently|lately|recently|so\s+far\s+today|"
         r"in\s+the\s+(?:last|past)\s+(?:\d{1,3}\s+|few\s+|couple\s+of\s+)?(?:hours?|days?|weeks?|month)|"
         r"over\s+the\s+(?:last|past)\s+(?:\d{1,3}\s+)?(?:hours?|days?|weeks?)))?")
_END = r"\s*[?.!]*$"
_NEAR = r"(?:near|in|around|over|above|at|close\s+to|off|off\s+the\s+coast\s+of)"
_WORLD = r"(?:anywhere(?:\s+in\s+the\s+world)?|worldwide|globally|in\s+the\s+world|around\s+the\s+world|on\s+earth)"
_NOT_PLACES = {"the world", "world", "anywhere", "everywhere", "general", "the area", "the past", "history", "the news",
               "the sky", "the air", "space", "my life", "life", "a movie", "a film", "the movie", "the film", "it"}


def _compile(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


def _patterns(*patterns: str) -> tuple[re.Pattern[str], ...]:
    return tuple(_compile(pattern) for pattern in patterns)


_HERE = {"me", "here", "my area", "my location", "my city", "where i am", "us", "this area", "my place"}


def _place(raw: str | None) -> str | None:
    """A cleaned place name, "here", or None when the words are not a place."""
    if not raw:
        return None
    value = re.sub(r"(?i)^(?:the\s+)?(?:city|state|country|region|province)\s+of\s+", "", raw.strip(" ,.?!"))
    value = re.sub(r"(?i)\s+(?:area|region)$", "", value) if len(value.split()) > 1 else value
    lowered = value.lower()
    if lowered in _HERE:
        return "here"
    if lowered in _NOT_PLACES or not value or len(value.split()) > 6:
        return None
    if re.search(r"(?i)^the\s+world\b|\bon\s+(?:a|the)\s+(?:world\s+)?map$", value):                 # "the weather around the world on a map"
        return None
    # A time of the year asks about the climate, which no forecast holds ("is it warm in summer in Rome").
    if re.match(r"(?i)(?:summer|winter|spring|autumn|january|february|march|april|june|july|august|september|october|november|"
                r"december)(?:\s+in\b|$)", value):
        return None
    # A place is a name, not a clause ("how planes stay up", "if it rains").
    if re.search(r"(?i)\b(?:is|are|was|were|do|does|did|how|why|what|when|if|because|my|your|our|their|i|you|we|they)\b", value):
        return None
    return value


def _hours(when: str | None) -> float | None:
    if not when:
        return None
    text = when.lower()
    if text in {"right now", "now", "at the moment", "currently", "today", "tonight", "so far today"}:
        return 24.0
    if "this week" in text or text in {"lately", "recently"}:
        return 168.0
    if match := re.search(r"(\d{1,3})\s+(hour|day|week)", text):
        return float(match[1]) * {"hour": 1, "day": 24, "week": 168}[match[2]]
    if "few" in text or "couple" in text:
        return {"hour": 3.0, "day": 72.0, "week": 336.0}[re.search(r"(hour|day|week)", text)[1]]
    for unit, hours in (("hour", 1.0), ("day", 24.0), ("week", 168.0), ("month", 720.0)):
        if unit in text:
            return hours
    return None


def _category(words: str) -> str | None:
    for pattern, category in _HAZARDS:
        if re.fullmatch(pattern, words.strip(), re.IGNORECASE):
            return category
    return None


def _feed(words: str) -> str | None:
    for pattern, feed in _FEEDS:
        if re.fullmatch(pattern, words.strip(), re.IGNORECASE):
            return feed
    return None


def _wide(place: str) -> dict[str, Any]:
    """A country is searched more widely than a city's 300 km default."""
    from app.intelligence.gazetteer import locate
    found = locate(place)
    if found and found["precision"].startswith("country") and found["place"].lower() == place.lower():
        return {"radius_km": 1000}
    return {}


def _located(place: str) -> dict[str, Any] | None:
    """A named city or country (not an adjective) -- the guard for watch removal."""
    from app.intelligence.gazetteer import locate
    found = locate(place)
    if found and not found["precision"].startswith("country implied") and found["place"].lower() == place.lower():
        return found
    return None


def _hazard_request(value: str) -> dict[str, Any] | None:
    status = (r"(?:\s+(?:reported|happening|going\s+on|active|burning|raging|underway|hitting|alerts?|warnings?|"
              r"unrest|erupting|eruptions?|activity|(?:passing|approaching|coming)(?:\s+(?:by|close\s+to|near))?(?:\s+(?:the\s+)?earth)?|"
              r"near\s+(?:the\s+)?earth))?")
    quality = r"(?:(?:new|recent|current|active|major|big|large|strong|latest|ongoing|live|reported)\s+)*"
    head = (r"(?P<lead>(?:(?:are|is|were|was)\s+there|(?:have|has)\s+there\s+been|any(?:thing)?\s+(?:about|on)|any|"
            r"show(?:\s+me)?|list|find|get(?:\s+me)?|check(?:\s+for)?|give\s+me|"
            r"what(?:'s|\s+is)\s+the\s+latest\s+on|what\s+are\s+the\s+latest|(?:what|which))\s+)?(?:(?:any|a|an|the|all|all\s+the)\s+)?")
    pattern = _compile(_LEAD + head + quality + rf"(?P<what>{_HAZARD}|{'|'.join(p for p, _ in _FEEDS)})" + status
                         # "in the world" is tried before "in <place>", so "the world" is never taken for a place name.
                         + rf"(?:\s+(?:(?P<world>{_WORLD})|{_NEAR}\s+{_PLACE}))?" + _WHEN + _END)
    match = pattern.match(value)
    if not match:
        return None
    place = _place(match["place"]) if match["place"] else None
    if match["place"] and place is None:
        return None
    adjectives = re.search(r"(?i)\b(?:new|recent|current|active|latest|ongoing|live|reported)\b", value)
    # A bare noun ("earthquakes") is a topic, not a request for live data.
    if not (match["lead"] or place or match["world"] or match["when"] or adjectives):
        return None
    words = match["what"]
    if feed := _feed(words):
        arguments = {"feed": feed}
        if place and place != "here":
            arguments["query"] = place
        return {"tool": "intelligence_brief", "arguments": arguments, "refresh": _WATCH_FEEDS[feed]}
    category = _category(words)
    if not category:
        return None
    arguments: dict[str, Any] = {"category": category}
    if hours := _hours(match["when"]):
        arguments["since_hours"] = hours
    if place:
        arguments["place"] = place
        arguments.update(_wide(place))
    return {"tool": "intelligence_objects", "arguments": arguments, "refresh": _REFRESH_FEEDS[category]}


#: Weather is asked for a named day too: "on Friday", "next week", "over the next few days".
_WEATHER_WHEN = _WHEN.replace("tomorrow|", "tomorrow|(?:on\\s+|this\\s+|next\\s+)?(?:mon|tues|wednes|thurs|fri|satur|sun)day|next\\s+week(?:end)?|"
                              "(?:over\\s+|for\\s+|in\\s+)?the\\s+(?:next\\s+few|coming)\\s+days|on\\s+the\\s+weekend|"
                              "(?:over\\s+|for\\s+|in\\s+)?(?:the\\s+)?next\\s+(?:\\d{1,2}|two|three|four|five|six|seven|eight|nine|ten|fourteen)\\s+days|", 1)
#: "Show me a graph of the temperature in Leeds this week", "7 day forecast for Leeds", "the hourly weather": asked the usual way, with its picture.
_WEATHER_DRAWN = re.compile(r"(?i)\b(?:an?\s+|the\s+)?(?:chart|graph|plot|diagram|picture)\s+(?:of|for|with|showing)\s+|\s+(?:as|in|with)\s+an?\s+(?:chart|graph|plot|diagram|picture)\b"
                            r"|(?<=weather)\s+(?:chart|graph)\b|(?<=forecast)\s+(?:chart|graph)\b|(?<=temperature)\s+(?:chart|graph)\b|\b(?:hourly|hour[\s-]by[\s-]hour)\s+(?=weather|forecast|temperature)")
_DAYS_AHEAD = re.compile(r"(?i)\b(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten|fourteen)[\s-]+days?\s+(?:weather\s+)?forecast\b")
#: "The two-week forecast for Rome", "a weekly forecast": told in days, and the answer says how far a forecast reaches.
_WEEKS_AHEAD = re.compile(r"(?i)\b(?:(?P<two>2|two|14|fortnightly)|1|one|a|(?=weekly))[\s-]*(?:weeks?|weekly|fortnightly)\s+(?=(?:weather\s+)?forecast\b)")
_WEATHER_WORDS = r"(?:weather(?:\s+(?:forecast|report))?|forecast|temperatures?)"
_DAY_WORDS = r"(?:today|tonight|tomorrow|this\s+(?:morning|afternoon|evening|week|weekend)|next\s+week(?:end)?|(?:the\s+)?weekend|(?:this\s+|next\s+)?(?:mon|tues|wednes|thurs|fri|satur|sun)day)"
#: "Tomorrow's weather in Oslo", "the weekend forecast for Oslo": the time stands before the weather.
_TIME_FIRST = re.compile(r"(?i)\b(?:the\s+)?(?P<when>today|tonight|tomorrow|this\s+(?:morning|afternoon|evening|week|weekend)|next\s+week(?:end)?|weekend|"
                         r"(?:this\s+|next\s+)?(?:mon|tues|wednes|thurs|fri|satur|sun)day)(?:['’]?s)?\s+(?P<what>" + _WEATHER_WORDS + r")(?P<rest>\s+(?:in|at|for|near|around)\s+[^,?.!]+|)(?=\s*[?.!]*$)")
#: "Lisbon weather", "what's the Leeds weather tomorrow?": the place stands before it.
_PLACE_FIRST = re.compile(_LEAD + r"(?:(?:what(?:'s|\s+is)|whats|how(?:'s|\s+is)|hows|show(?:\s+me)?|tell\s+me|give\s+me|get(?:\s+me)?|check)\s+)?(?:the\s+)?"
                          r"(?P<place>[^\W\d_][^\d,?.!]{1,40}?)(?:['’]s)?\s+(?P<words>" + _WEATHER_WORDS + r")(?P<rest>(?:\s+like)?" + _WEATHER_WHEN
                          + r"(?:\s+(?:as|in|with)\s+an?\s+(?:chart|graph|plot|diagram|picture))?\s*[?.!]*)$", re.IGNORECASE)          # only a time: "the difference between weather and climate" is no town
_WEATHER = (
    _compile(_LEAD + r"(?:what(?:'s|\s+is|\s+will)|whats|how(?:'s|\s+is|\s+will)|hows|tell\s+me|give\s+me|show\s+me|check)\s+"
               r"(?:the\s+)?(?:weather|forecast|weather\s+forecast|temperature)(?:\s+(?:like|be|be\s+like|going\s+to\s+be(?:\s+like)?))?"
               + _WEATHER_WHEN + rf"(?:\s+{_NEAR}\s+{_PLACE})?" + _WEATHER_WHEN.replace("when", "when2") + _END),
    _compile(_LEAD + r"(?:the\s+)?(?:current\s+)?(?:weather|weather\s+forecast|forecast|weather\s+report|temperature)\s+"
               rf"(?:in|at|for|near|around)\s+{_PLACE}" + _WEATHER_WHEN + _END),
    _compile(_LEAD + r"(?:is\s+it|will\s+it|is\s+it\s+going\s+to|it(?:'s|\s+is)\s+going\s+to|does\s+it\s+look\s+like\s+it(?:'ll|\s+will))\s+"
               r"(?:(?:still|really|already|also|actually)\s+)?"
               r"(?:be\s+)?(?:rain(?:ing|y)?|snow(?:ing|y)?|storm(?:ing|y)?|sunny|cloudy|windy|hot|cold|warm|freezing|humid|foggy)"
               r"(?:\s+(?:outside|out(?:\s+there)?))?"
               + _WEATHER_WHEN + rf"(?:\s+(?:in|at|near|around)\s+{_PLACE})?" + _WEATHER_WHEN.replace("when", "when2") + _END),
    _compile(_LEAD + r"how\s+(?:hot|cold|warm|windy|humid|rainy|wet|sunny|cloudy|chilly)\s+(?:is\s+it|is|will\s+it\s+be|will)\s+"
               r"(?:(?:in|at)\s+)?" + _PLACE + r"(?:\s+be)?" + _WEATHER_WHEN + _END),
    _compile(_LEAD + r"(?:do\s+i\s+need|should\s+i\s+(?:take|bring|carry|wear))\s+an?\s+(?:umbrella|jacket|coat)"
               + _WEATHER_WHEN + rf"(?:\s+(?:in|at|for)\s+{_PLACE})?" + _WEATHER_WHEN.replace("when", "when2") + _END),
    # "What should I wear to a wedding?" is not about the weather: a time is needed, and nothing but a place beside it.
    _compile(_LEAD + r"what\s+(?:should|do|can)\s+i\s+wear(?:\s+(?:outside|out))?(?=.*\b(?:today|tonight|tomorrow|now|this|on|weekend)\b)"
               + _WEATHER_WHEN + rf"(?:\s+(?:in|at)\s+{_PLACE})?" + _WEATHER_WHEN.replace("when", "when2") + _END),
)
#: What a weather question asks for, read from its words without the place ("Windhoek" is no wind).
_WEATHER_ABOUT = (("umbrella", r"umbrella"), ("coat", r"jacket|coat"), ("wear", r"\bwear\b"), ("snow", r"snow"), ("rain", r"rain|\bwet\b"), ("wind", r"windy"),
                  ("temperature", r"temperature|\bhot\b|\bcold\b|warm|freezing|chilly"), ("sun", r"sunny|cloudy|foggy"))


def weather_picture(text: str) -> bool:
    """"Draw a chart of the temperature in Leeds this week" is a forecast: nothing to look up on the web."""
    return bool(re.search(r"(?i)weather|forecast|temperature", text)) and (world_request(text) or {}).get("tool") == "weather_forecast"


#: Before "weather" these are not towns: what kind of weather, or what is done with it ("severe weather", "explain weather").
_NOT_A_TOWN = re.compile(r"(?i)\b(?:nice|good|bad|better|worse|best|worst|hot|cold|warm|cool|wet|dry|rainy|sunny|stormy|windy|cloudy|foggy|snowy|icy|humid|mild|severe|extreme|wild|terrible|"
                         r"horrible|awful|lovely|beautiful|great|perfect|crazy|weird|strange|unusual|abnormal|normal|typical|average|seasonal|current|local|global|daily|hourly|weekly|monthly|"
                         r"annual|yearly|histor(?:y|ic|ical)|past|future|real|live|latest|recent|today|tomorrow|yesterday|tonight|now|space|solar|sea|ocean|marine|maritime|aviation|mountain|tropical|"
                         r"polar|arctic|winter|summer|spring|autumn|fall|christmas|easter|holiday|week|weekend|month|year|inclement|adverse|fine|fair|such|other|different|same|the|an?|no|any|some|"
                         r"more|less|much|all|every|and|or|but|not|under|of|about|with|without|for|from|in|on|at|to|by|because|due|like|love|hate|enjoy|discuss|explain|describe|define|predict|"
                         r"forecast|understand|study|control|change|modify|measure|check|see|watch|read|write|report|draw|make|find|search|look|open|tell|give|show|get|use|talk|ask|learn|"
                         r"room|body|core|oven|water|surface|boiling|melting|freezing|sales|revenue|election|market|indoor|outdoor|outside|inside|weather|missing|public|between)\b")
#: Nothing but the weather and a time: "weather", "today's weather", "the forecast for tomorrow".
_BARE_WEATHER = re.compile(r"(?i)^(?:the\s+|my\s+)?(?:(?:weather(?:\s+(?:forecast|report))?)" + _WEATHER_WHEN.replace("when", "one", 1)
                           + r"|forecast(?=\s+\S)(?:\s+for)?" + _WEATHER_WHEN.replace("when", "two", 1) + r")\s*[?.!]*$")


def bare_weather(text: str) -> bool:
    """The one word "weather": a request on its own, and a plain answer when HAYAT has just asked something."""
    return bool(re.fullmatch(r"(?i)\W*(?:the\s+)?weather\W*", str(text or "")))


def _a_town(name: str, words: str) -> bool:
    """Whether the words before "weather" name a place. Before "forecast" or "temperature" only one HAYAT knows does ("sales forecast", "room temperature")."""
    from app.followup_question import is_place
    from app.intelligence.gazetteer import locate

    if is_place(name) or _located(name):
        return True
    if (found := locate(name)) and "implied" in found["precision"]:              # "British weather"
        return False
    return "weather" in words.casefold() and len(name.split()) <= 3 and not _NOT_A_TOWN.search(name) and _place(name) not in {None, "here"}


def _place_last(value: str) -> str:
    """The weather question with its time and its place where the patterns look for them: after the weather."""
    value = re.sub(r"(?i)\b(show|get)\s+(?=(?:the\s+|an?\s+)?" + _WEATHER_WORDS + r"\b)", r"\1 me ", value)
    if first := _TIME_FIRST.search(value):
        when = "this weekend" if first["when"].casefold() == "weekend" else first["when"]
        value = f"{value[:first.start()]}the {first['what']}{first['rest']} {when}{value[first.end():]}"
    if _BARE_WEATHER.match(value):
        return "what is the " + re.sub(r"(?i)^(?:the|my)\s+", "", value)
    if (first := _PLACE_FIRST.match(value)) and _a_town(place := re.sub(r"(?i)^the\s+", "", first["place"]).strip(), first["words"]):
        rest = re.sub(r"(?i)^\s+like\b", "", first["rest"])
        value = f"{'weather forecast' if 'forecast' in first['words'].casefold() else 'weather'} in {place}{rest}"
    return value


def _weather_request(value: str) -> dict[str, Any] | None:
    if not re.search(r"(?i)weather|forecast|temperature", value):
        return _weather_said(value)
    value = re.sub(r"(?i)[\s,]+(?:please|pls|thanks|thank\s+you)(?=\s*[?.!]*$)", "", value)
    value = re.sub(r"(?i)\bfor\s+(?=" + _DAY_WORDS + r"\b)", "", value)                       # "the forecast for tomorrow" names no town
    if week := _WEEKS_AHEAD.search(value):
        value = f"{value[:week.start()]}{14 if week['two'] else 7}-day {value[week.end():]}"
    if _DAYS_AHEAD.search(value):                            # "the 7-day forecast for Lisbon as a picture": it comes as one
        value = " ".join(_WEATHER_DRAWN.sub(" ", value).split())
    ahead = _DAYS_AHEAD.search(value)
    if ahead:
        value = f"{_DAYS_AHEAD.sub('weather forecast', value, count=1).rstrip(' ?.!')} for the next {ahead[1]} days"
        value = re.sub(r"(?i)(?<=weather forecast) (?!for\b|in\b|at\b|near\b|around\b)", " for ", value, count=1)
        value = re.sub(r"(?i)\ban?\s+(?=weather forecast)", "the ", value)
        return _weather_said(value) or _weather_said(f"show me the {value}") or _weather_said(value[value.casefold().index("weather forecast"):])
    value, asked = _place_last(value), value
    plain = " ".join(re.sub(r"(?i)^((?:hayat\W+)?(?:please\s+)?(?:(?:can|could)\s+you\s+)?(?:please\s+)?)(?:draw|plot|make|create)(?:\s+me)?\b", r"\1show me", _WEATHER_DRAWN.sub(" ", value)).split())
    if plain == value:
        return _weather_said(value) or _weather_said(re.sub(r"(?i)^(.*?)\b(?:show|get|give|tell)\s+me\s+", r"\1", value)) or _weather_said(asked)
    found = _weather_said(plain) or _weather_said(re.sub(r"(?i)^(?P<lead>.*?)\bshow\s+me\s+", r"\g<lead>", plain))
    if found:                                               # a picture was asked for: it comes with the general answer
        found["arguments"]["about"] = "general"
        if found["arguments"]["when"] == "now" and "temperature" in plain.casefold():
            found["arguments"]["when"] = "today"
    return found


def _weather_said(value: str) -> dict[str, Any] | None:
    for pattern in _WEATHER:
        if match := pattern.match(value):
            raw = match["place"]
            when = match["when"] or match.groupdict().get("when2") or ""
            if raw:
                # "how windy is it in Chicago" leaves "it in Chicago"; "how cold is it" leaves "it", which is here.
                raw = re.sub(r"(?i)^it\s+(?:in|at)\s+", "", raw)
                raw = None if re.fullmatch(r"(?i)it(?:\s+outside)?|it\s+out(?:\s+there)?", raw.strip()) else raw
            asked = value.replace(match["place"], " ") if match["place"] else value
            about = next((name for name, words in _WEATHER_ABOUT if re.search(rf"(?i){words}", asked)), "general")
            # What to take along is about where the owner is, not about the place looked at last.
            place = _place(raw) if raw else "me" if about in {"umbrella", "coat", "wear"} else "here"
            if place is None:
                return None
            when = re.sub(r"(?i)^(?:on|for|over|in)\s+(?:the\s+)?", "", " ".join(when.lower().split()))
            when = "now" if when in {"right now", "at the moment", "currently"} else when
            # The words themselves say which hour: "is it raining" is about now, "will it rain" about the day.
            if not when:
                when = "today" if re.search(r"(?i)\bwill\b|\bgoing\s+to\b|\bforecast\b", asked) else "now"
            return {"tool": "weather_forecast", "arguments": {"place": place, "when": when, "about": about}}
    return None


_CRAFT = r"(?:planes|aircraft|airplanes|aeroplanes|flights|jets|helicopters|choppers|air\s+traffic|air\s+activity)"
_AIRCRAFT = (
    _compile(_LEAD + r"(?:(?:which|what|how\s+many|are\s+there\s+any|is\s+there\s+any|any)\s+)" + _CRAFT
               + r"(?:\s+(?:are|is))?(?:\s+(?:flying|in\s+the\s+air|overhead|passing|up|currently\s+flying))?\s+"
               rf"(?:over|above|near|around|in|by|close\s+to)\s+{_PLACE}" + _WHEN + _END),
    _compile(_LEAD + r"(?:show|list|find|track|get|check|give)(?:\s+me)?(?:\s+(?:the|all|all\s+the|any|live))?\s+"
               + _CRAFT + r"(?:\s+(?:flying|overhead))?\s+" rf"(?:over|above|near|around|in|at)\s+{_PLACE}" + _WHEN + _END),
    _compile(_LEAD + r"(?:what(?:'s|\s+is)\s+the\s+)?(?:live\s+|current\s+)?" + _CRAFT + r"(?:\s+like)?\s+"
               rf"(?:over|above|near|around|in|at)\s+{_PLACE}" + _WHEN + _END),
    _compile(_LEAD + r"what(?:'s|\s+is)\s+flying\s+(?:over|above|near|around)\s+" + _PLACE + _WHEN + _END),
)


def _aircraft_request(value: str) -> dict[str, Any] | None:
    for pattern in _AIRCRAFT:
        if match := pattern.match(value):
            place = _place(match["place"])
            return {"tool": "intelligence_aircraft", "arguments": {"mode": "near", "place": place}} if place else None
    return None


_ALERTS = _patterns(_LEAD + r"(?:(?:what\s+are|show(?:\s+me)?|list|read|check|open|any|are\s+there\s+any|do\s+i\s+have\s+any)\s+)?"
                     r"(?:(?:my|the|all|all\s+the|any)\s+)?(?:(?:latest|new|recent|current|unread|today'?s)\s+)?"
                     r"(?:intelligence|world|watch|hazard|global)\s+alerts" + _WHEN + _END,
                     _LEAD + r"(?:what\s+are|show(?:\s+me)?|list|any|are\s+there\s+any)\s+(?:(?:my|the)\s+)?"
                     r"(?:latest|new|recent|current)\s+alerts" + _WHEN + _END)
_BRIEF = _patterns(_LEAD + r"(?:(?:give|get|send|show|make|write)\s+(?:me\s+)?(?:a\s+|an\s+|the\s+|my\s+|today'?s\s+)?)?"
                    r"(?:world|global|daily|morning|evening|intelligence|situation|world\s+news)\s+"
                    r"(?:brief|briefing|update|summary|sitrep|report)" + _WHEN + _END,
                    _LEAD + r"brief\s+me(?:\s+on\s+(?:the\s+world|world\s+events|what(?:'s|\s+is)\s+happening(?:\s+in\s+the\s+world)?))?"
                    + _WHEN + _END)
_ASSESS = _patterns(_LEAD + r"(?:what(?:'s|\s+is)|whats)\s+(?:happening|going\s+on)\s+(?:in|around|across)\s+the\s+world" + _WHEN + _END,
                     _LEAD + r"what(?:'s|\s+is)\s+the\s+(?:world|global)\s+situation" + _WHEN + _END)
_MAP = _compile(_LEAD + r"(?:show|open|display|bring\s+up)(?:\s+me)?(?:\s+(?:the|a))?\s+(?:"
                  r"(?:world|events?|live|intelligence|incident|hazard|disaster|crisis)\s+map"
                  r"|map\s+(?:of|with|showing|for)\s+(?:the\s+)?(?:(?:current|latest|live|world|all|today'?s)\s+)*"
                  r"(?:world\s+)?(?:events|incidents|situation|alerts|hazards|disasters|earthquakes|world)"
                  r"(?:\s+(?:in|around)\s+the\s+world)?)" + _END)
_CHANGES = _compile(_LEAD + r"what(?:'s|\s+has)?\s+(?:happened|been\s+happening|went\s+on)\s+(?:near|in|around|at)\s+"
                      + _PLACE + r"\s+(?P<when>(?:in|during|over)\s+the\s+(?:last|past)\s+(?:\d{1,3}\s+|few\s+|couple\s+of\s+)?"
                      r"(?:hours?|days?|weeks?|month)|today|this\s+week|lately|recently)" + _END)
_WATCH_TOPIC = rf"(?:{_HAZARD}|{'|'.join(p for p, _ in _FEEDS)}|events|alerts|incidents|anything|news|trouble)"
_WATCH = (
    _compile(_LEAD + r"(?:watch|monitor|keep\s+(?:an\s+)?eye\s+on|keep\s+watch\s+(?:on|over)|track)\s+" + _PLACE
               + rf"\s+for\s+(?:any\s+)?(?:new\s+)?(?P<topic>{_WATCH_TOPIC})"
               r"(?:\s*(?:,|and)?\s*(?:tell|alert|notify|warn|let)\s+me(?:\s+know)?(?:\s+(?:if|when)\s+.{1,40})?)?" + _END),
    _compile(_LEAD + r"(?:alert|notify|warn|tell)\s+me\s+(?:about|of|if\s+there\s+(?:is|are)|when\s+there\s+(?:is|are))\s+"
               rf"(?:any\s+|an?\s+)?(?:new\s+)?(?P<topic>{_WATCH_TOPIC})\s+(?:near|in|around|at)\s+{_PLACE}" + _END),
)
_UNWATCH = _compile(_LEAD + r"(?:(?:stop|quit)\s+(?:watching|monitoring|tracking)|(?:cancel|remove|delete|end)\s+(?:the\s+|my\s+)?"
                      r"(?:watch|monitoring)\s+(?:on|for|of))\s+" + _PLACE + _END)
_WATCH_LIST = _compile(_LEAD + r"(?:(?:list|show)(?:\s+me)?\s+(?:my|the|all|all\s+my)\s+(?:intelligence\s+|world\s+|place\s+)?"
                         r"(?:watch(?:es|\s+rules|\s+list)|watched\s+places)|what\s+(?:places|areas|regions)\s+(?:am\s+i|are\s+you)\s+"
                         r"(?:watching|monitoring))" + _END)


def _watch_key(place: str) -> str:
    return " ".join(place.lower().split())[:120]


def _watch_request(value: str) -> dict[str, Any] | None:
    if _WATCH_LIST.match(value):
        return {"tool": "intelligence_watch", "arguments": {"action": "list"}}
    if match := _UNWATCH.match(value):
        place = _place(match["place"])
        # "stop watching the video" is the player's job; only a known place is a watch.
        if place and place != "here" and _located(place):
            return {"tool": "intelligence_watch", "arguments": {"action": "delete", "key": _watch_key(place)}}
        return None
    for pattern in _WATCH:
        if not (match := pattern.match(value)):
            continue
        place = _place(match["place"])
        found = _located(place) if place and place != "here" else None
        if not found:
            return None
        topic = match["topic"]
        kind = _feed(topic) or _category(topic)
        feeds = _WATCH_FEEDS.get(kind or "", _EVENT_FEEDS)
        # About 200 km around the place's centre; a country gets more.
        span = 6.0 if found["precision"].startswith("country") else 2.0
        lat, lon = found["latitude"], found["longitude"]
        west, east = ((lon - span * 1.3 + 180) % 360) - 180, ((lon + span * 1.3 + 180) % 360) - 180
        title = f"{found['place']}: {' '.join(topic.lower().split())}"
        data = {"title": title, "feeds": feeds,
                "bbox": [round(west, 3), round(max(-90.0, lat - span), 3), round(east, 3), round(min(90.0, lat + span), 3)]}
        return {"tool": "intelligence_watch", "arguments": {"action": "save", "key": _watch_key(place), "data": data}}
    return None


# "What's happening around me?", "am I safe?", "any hazards near Dubai", "hazard radar": everything near a place at once.
_RADAR = _compile(
    _LEAD + r"(?:(?:show|open)\s+(?:me\s+)?)?(?:(?:the|my)\s+)?(?:(?:(?:hazard|danger|threat|risk)\s+)?radar|"
    r"(?:is\s+there\s+)?any(?:thing)?\s+(?:dangerous|hazards?|dangers?|threats?|risks?|emergenc(?:y|ies))|"
    r"(?:what(?:'s|\s+is)|whats)\s+(?:happening|going\s+on)|am\s+i\s+safe|is\s+it\s+safe|"
    r"(?:show|list|check)\s+(?:me\s+)?(?:the\s+)?(?:hazards?|dangers?|threats?|risks?))"
    r"(?:\s+(?:around|near|close\s+to|in|at|for)\s+(?P<place>(?!the\s+world)[^?.!]{1,60}?))?" + _WHEN + _END)


def _radar_request(value: str) -> dict[str, Any] | None:
    match = _RADAR.match(value)
    if not match:
        return None
    place = (match["place"] or "").strip()
    # "What's happening in the world" is the brief; "what's happening" with no place is not a radar question.
    if not place and not re.search(r"(?i)radar|am\s+i\s+safe|is\s+it\s+safe", value):
        return None
    arguments: dict[str, Any] = {}
    if place and place.lower() not in _HERE:
        arguments["place"] = place
    if hours := _hours(match["when"]):
        arguments["since_hours"] = hours
    return {"tool": "intelligence_radar", "arguments": arguments}


def world_request(text: str) -> dict[str, Any] | None:
    """{"tool", "arguments"[, "refresh"]} for an everyday live-world request, or None.

    "refresh" names the feeds to read first, when the answer depends on them.
    """
    value = " ".join(str(text or "").split())
    if not value or len(value) > 200:
        return None
    if _MAP.match(value):
        return {"tool": "intelligence_map", "arguments": {}}
    if radar := _radar_request(value):
        return radar
    if any(pattern.match(value) for pattern in _BRIEF):
        return {"tool": "intelligence_brief", "arguments": {}}
    if any(pattern.match(value) for pattern in _ASSESS):
        return {"tool": "intelligence_assess", "arguments": {}}
    if any(pattern.match(value) for pattern in _ALERTS):
        return {"tool": "intelligence_alerts", "arguments": {}}
    if found := _watch_request(value):
        return found
    if match := _CHANGES.match(value):
        place = _place(match["place"])
        if not place:
            return None
        hours = _hours(match["when"]) or 24.0
        if hours > 168:
            return {"tool": "intelligence_objects", "arguments": {"place": place, "since_hours": hours, **_wide(place)}}
        return {"tool": "intelligence_region_changes", "arguments": {"place": place, "hours": hours}}
    for request in (_aircraft_request, _weather_request, _hazard_request):
        if found := request(value):
            return found
    return None
