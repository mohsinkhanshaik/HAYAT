"""Everyday live-world questions reach the intelligence tools; questions about a topic do not."""
import pytest
from jsonschema import validate

from app.intelligence.tools import ROUTED_NAMES, direct_plan
from app.intelligence.world_requests import world_request
from app.intent.live_web import needs_live_web
from app.intent.models import IntentKind
from app.intent.router import IntentRouter
from app.session import SessionState

# Probed on 2026-10-10: before this module none of these reached an intelligence
# tool -- each was chat, a generic web search or (the watch) a video search.
WORLD = [
    ("which planes are flying over Dubai", "intelligence_aircraft", {"mode": "near", "place": "Dubai"}),
    ("air traffic over London", "intelligence_aircraft", {"place": "London"}),
    ("track flights near JFK", "intelligence_aircraft", {"place": "JFK"}),
    ("planes near me", "intelligence_aircraft", {"place": "here"}),
    ("what is flying over Paris right now", "intelligence_aircraft", {"place": "Paris"}),
    ("is it going to rain in Lahore tomorrow", "weather_forecast", {"place": "Lahore", "when": "tomorrow", "about": "rain"}),
    ("how windy is Chicago today", "weather_forecast", {"place": "Chicago", "when": "today", "about": "wind"}),
    ("what's the weather in Paris", "weather_forecast", {"place": "Paris", "when": "now", "about": "general"}),
    ("weather forecast for Karachi", "weather_forecast", {"place": "Karachi", "when": "today", "about": "general"}),
    ("what is the weather like today", "weather_forecast", {"place": "here", "when": "today"}),
    # "Leeds for the next 7 days" and "Leeds as a chart" were taken for the place's name (2026-12-23).
    ("weather in Leeds for the next 7 days", "weather_forecast", {"place": "Leeds", "when": "next 7 days", "about": "general"}),
    ("7 day forecast Leeds", "weather_forecast", {"place": "Leeds", "when": "next 7 days", "about": "general"}),
    ("give me a five-day forecast for New York", "weather_forecast", {"place": "New York", "when": "next five days", "about": "general"}),
    ("10 day forecast", "weather_forecast", {"place": "here", "when": "next 10 days", "about": "general"}),
    ("will it rain in Leeds in the next 3 days?", "weather_forecast", {"place": "Leeds", "when": "next 3 days", "about": "rain"}),
    ("hourly forecast for Leeds tomorrow", "weather_forecast", {"place": "Leeds", "when": "tomorrow", "about": "general"}),
    ("show me the weather in Leeds as a chart", "weather_forecast", {"place": "Leeds", "when": "now", "about": "general"}),
    ("draw a chart of the temperature in Leeds this week", "weather_forecast", {"place": "Leeds", "when": "this week", "about": "general"}),
    ("plot the temperature in Oslo tomorrow", "weather_forecast", {"place": "Oslo", "when": "tomorrow", "about": "general"}),
    ("draw the forecast for Leeds", "weather_forecast", {"place": "Leeds", "when": "today", "about": "general"}),
    ("will it snow in Toronto this weekend", "weather_forecast", {"place": "Toronto", "when": "this weekend", "about": "snow"}),
    ("how hot is it in Delhi", "weather_forecast", {"place": "Delhi", "when": "now", "about": "temperature"}),
    ("temperature in Riyadh", "weather_forecast", {"place": "Riyadh", "when": "now", "about": "temperature"}),
    ("do I need an umbrella in London tomorrow", "weather_forecast", {"place": "London", "when": "tomorrow", "about": "umbrella"}),
    ("what happened near Karachi in the last week", "intelligence_region_changes", {"place": "Karachi", "hours": 168.0}),
    ("any wildfires in California", "intelligence_objects", {"category": "wildfires", "place": "California"}),
    ("any storms near Florida", "intelligence_objects", {"category": "severe_weather", "place": "Florida"}),
    ("show me floods in Pakistan", "intelligence_objects", {"category": "floods", "place": "Pakistan", "radius_km": 1000}),
    ("any earthquakes near Tokyo right now", "intelligence_objects", {"category": "earthquakes", "since_hours": 24.0}),
    ("is there a hurricane anywhere right now", "intelligence_objects", {"category": "severe_weather"}),
    ("are there any earthquakes today", "intelligence_objects", {"category": "earthquakes", "since_hours": 24.0}),
    ("latest earthquakes", "intelligence_objects", {"category": "earthquakes"}),
    ("has there been an earthquake in Turkey today", "intelligence_objects", {"place": "Turkey"}),
    ("any major earthquakes in the last 24 hours", "intelligence_objects", {"since_hours": 24.0}),
    ("any cyber attacks reported today", "intelligence_brief", {"feed": "cyber"}),
    ("space weather today", "intelligence_brief", {"feed": "space_weather"}),
    ("any solar flares today", "intelligence_brief", {"feed": "space_weather"}),
    ("give me a world brief", "intelligence_brief", {}),
    ("brief me", "intelligence_brief", {}),
    ("what are the latest alerts", "intelligence_alerts", {}),
    ("show me the map of current events", "intelligence_map", {}),
    ("show me the world map", "intelligence_map", {}),
    ("what is happening in the world today", "news_headlines", {}),            # headlines since 2026-12-24: the count of stored events told nobody the news
    ("watch Istanbul for earthquakes and tell me", "intelligence_watch", {"action": "save", "key": "istanbul"}),
    ("alert me about earthquakes near Istanbul", "intelligence_watch", {"action": "save", "key": "istanbul"}),
    ("monitor Japan for tsunamis", "intelligence_watch", {"action": "save", "key": "japan"}),
    ("stop watching Istanbul", "intelligence_watch", {"action": "delete", "key": "istanbul"}),
    ("list my watches", "intelligence_watch", {"action": "list"}),
]

# Questions about a subject, remarks, and other tools' requests.
NOT_WORLD = [
    "what causes earthquakes", "how do hurricanes form", "I love rainy weather", "write a poem about storms",
    "what is a flood plain", "watch the new Dune trailer", "explain how planes fly",
    "tell me about the history of London", "stop watching the video", "watch the movie for free",
    "the weather is nice today", "what is the history of earthquakes in Japan", "earthquakes",
    "how many planes are there in the world", "tell me about fires", "watch youtube for news", "what happened in 1066",
]


@pytest.mark.parametrize(("text", "tool", "expected"), WORLD)
def test_world_requests_choose_the_tool_and_its_scope(text, tool, expected):
    step = direct_plan(text, ROUTED_NAMES)
    assert step and step["tool"] == tool
    assert {key: step["arguments"].get(key) for key in expected} == expected


@pytest.mark.parametrize(("text", "tool", "expected"), WORLD)
def test_world_requests_route_as_actions(text, tool, expected):
    intent = IntentRouter().route(text, SessionState())
    assert intent.intent == IntentKind.ACTION
    assert intent.entities.get("modality") == "public_intelligence"


@pytest.mark.parametrize("text", NOT_WORLD)
def test_questions_about_a_subject_are_not_world_requests(text):
    assert world_request(text) is None
    assert direct_plan(text, ROUTED_NAMES) is None


def test_watch_rules_are_bounded_to_the_place_and_the_hazard():
    step = world_request("watch Istanbul for earthquakes and tell me")
    data = step["arguments"]["data"]
    assert data["feeds"] == ["earthquakes", "earthquakes_emsc", "earthquakes_jma", "earthquakes_geonet",
                                  "earthquakes_bmkg"]
    west, south, east, north = data["bbox"]
    assert west < 28.98 < east and south < 41.01 < north  # Istanbul
    # Any topic without its own feeds watches the event feeds, never the cameras.
    general = world_request("watch Tokyo for incidents")["arguments"]["data"]["feeds"]
    assert general and not any(feed.startswith("cameras") for feed in general)


def test_a_time_phrase_is_never_read_as_a_place():
    arguments = world_request("any major earthquakes in the last 24 hours")["arguments"]
    assert "place" not in arguments and arguments["since_hours"] == 24.0
    assert world_request("what happened near Karachi in the last month")["arguments"]["since_hours"] == 720.0


def test_opinions_about_the_weather_are_not_web_research():
    assert needs_live_web("I love rainy weather") is None
    assert needs_live_web("the weather is nice today") is None
    assert needs_live_web("is the weather in Paris nice today?") is not None


@pytest.fixture(scope="module")
def runtime():
    from app.runtime import build_runtime

    built = build_runtime(use_model=False, start_background_services=False)
    yield built
    built.close()


def test_every_routed_request_fits_the_registered_tool(runtime):
    from app.agent.planner import Planner

    planner = Planner(runtime.registry)
    for text, tool, _ in WORLD:
        steps = planner._deterministic_plan(text)
        assert steps and steps[-1].tool == tool, text
        for step in steps:
            validate(instance=step.arguments, schema=runtime.registry.get(step.tool).input_schema)


def test_a_chat_watch_is_saved_listed_and_removed(runtime):
    registry = runtime.registry
    saved = registry.execute("intelligence_watch", world_request("monitor Japan for tsunamis")["arguments"])
    assert saved.success and saved.output["watch"]["title"] == "Japan: tsunamis"
    listed = registry.execute("intelligence_watch", world_request("list my watches")["arguments"])
    assert "japan" in {watch["key"] for watch in listed.output["watches"]}
    removed = registry.execute("intelligence_watch", world_request("stop watching Japan")["arguments"])
    assert removed.success and removed.output["deleted"] is True


def test_hazard_answers_refresh_their_feeds_first(runtime):
    from app.agent.planner import Planner

    steps = Planner(runtime.registry)._deterministic_plan("any earthquakes near Tokyo right now")
    assert [step.tool for step in steps] == ["intelligence_refresh", "intelligence_objects"]
    assert steps[0].arguments == {"feeds": ["earthquakes", "earthquakes_emsc", "earthquakes_jma", "earthquakes_geonet",
                                  "earthquakes_bmkg"],
                                  "due_only": True}
    validate(instance=steps[0].arguments, schema=runtime.registry.get("intelligence_refresh").input_schema)
    # Weather and aircraft are read live by their own tools; nothing to refresh.
    assert len(Planner(runtime.registry)._deterministic_plan("what's the weather in Paris")) == 1


def test_a_failed_refresh_says_the_answer_may_miss_recent_events():
    from app.intelligence.tools import refresh_line, report

    failed = {"sources": [{"feed": "earthquakes", "status": "failed", "error": "ConnectError: offline"}], "failed": 1}
    line = refresh_line(failed)
    assert "could not be read" in line and "may miss recent events" in line
    fresh = refresh_line({"sources": [{"feed": "earthquakes", "status": "ok", "count": 61},
                                      {"feed": "earthquakes_emsc", "cached": True}], "failed": 0})
    assert fresh == "Checked public feeds first: earthquakes updated (61 items); earthquakes_emsc recently fetched."
    history = [{"tool": "intelligence_refresh", "arguments": {}, "result": {"success": True, "output": failed},
                "verification": {"passed": True}},
               {"tool": "intelligence_objects", "arguments": {"category": "earthquakes"},
                "result": {"success": True, "output": {"intelligence": True, "intelligence_objects": True, "total": 0,
                                                       "objects": [], "by_status": {}}},
                "verification": {"passed": True}}]
    text = report(history)
    assert text.startswith("Checked public feeds first") and "0 merged event reports" in text


def test_a_brief_is_not_said_to_hit_a_model_length_limit():
    from app.intelligence.tools import report

    output = {"intelligence": True, "headline": "3 source items match; 0 feeds stale or unavailable.",
              "analysis": "This brief lists observed evidence.", "truncated": True,
              "sources": [{"key": "cyber", "status": "ok"}, {"key": "cameras_london", "status": "ok"}]}
    text = report([{"tool": "intelligence_brief", "arguments": {"feed": "cyber"},
                    "result": {"success": True, "output": output}, "verification": {"passed": True}}])
    assert "length limit" not in text and "cameras_london" not in text and "cyber: ok" in text


def test_the_forecast_outlook_covers_today_and_tomorrow():
    from app.intelligence.live import daily_outlook

    def step(hour, temperature, rain):
        return {"time": f"2026-10-{10 + hour // 24:02d}T{hour % 24:02d}:00:00Z",
                "data": {"instant": {"details": {"air_temperature": temperature, "wind_speed": 3.0}},
                         "next_1_hours": {"details": {"precipitation_amount": rain}}}}

    series = [step(hour, 20 + hour % 5, 0.5 if 30 <= hour < 34 else 0.0) for hour in range(12, 60)]
    outlook = daily_outlook(series, 0.0)
    assert [day["day"] for day in outlook] == ["today", "tomorrow", "2026-10-12"]
    assert outlook[1]["rain_mm"] == 2.0 and outlook[1]["rain_hours"] == 4
    assert outlook[0]["rain_mm"] == 0 and outlook[0]["low_c"] == 20 and outlook[0]["high_c"] == 24
    # Lahore (74.3 E) is five hours ahead: 20:00 UTC is already the next local day.
    assert daily_outlook([step(20, 25, 0.0)], 74.3)[0]["date"] == "2026-10-11"


def test_a_weather_only_look_says_nothing_about_events():
    from app.intelligence.fusion import Fusion

    where = {"name": "Lahore", "latitude": 31.5, "longitude": 74.3}
    weather = {"temperature_c": 22.7, "wind_speed_ms": 1.5, "precipitation_next_hour_mm": 0,
               "outlook": [{"day": "tomorrow", "low_c": 21.0, "high_c": 29.7, "rain_mm": 0, "rain_hours": 0,
                            "max_wind_ms": 2.2}]}
    text = Fusion.interpret(where, 16, {"weather": weather}, [], [])
    assert "earthquakes" not in text
    assert "Tomorrow: 21.0–29.7°C, no rain forecast, wind up to 2.2 m/s." in text
    assert "No reported earthquakes" in Fusion.interpret(where, 16, {"events": []}, [], [])


@pytest.mark.parametrize("text, place, when", [
    ("Show me the 7-day forecast for Lisbon as a picture", "Lisbon", "next 7 days"),        # looked for a town called "Lisbon as a picture", then searched the web for 49 s
    ("7 day forecast for Paris, France with a chart", "Paris, France", "next 7 days"),
    ("the two-week forecast for Rome", "Rome", "next 14 days"), ("a weekly forecast for Rome", "Rome", "next 7 days"),
    ("Lisbon weather", "Lisbon", "now"), ("leeds weather tomorrow", "leeds", "tomorrow"), ("Lisbon weather this week as a graph", "Lisbon", "this week"),
    ("What's Lisbon's weather like?", "Lisbon", "now"), ("what's the New York weather tomorrow?", "New York", "tomorrow"), ("Berlin forecast", "Berlin", "today"),
    ("tomorrow's weather in Oslo", "Oslo", "tomorrow"), ("the weekend forecast for Oslo", "Oslo", "this weekend"), ("Friday's weather in Leeds", "Leeds", "friday"),
    ("show the weather forecast for Oslo", "Oslo", "today"), ("show me the weather forecast for Oslo", "Oslo", "today"), ("weather in Leeds tomorrow please", "Leeds", "tomorrow"),
    ("weather", "here", "now"), ("Today's weather", "here", "today"), ("weather tomorrow", "here", "tomorrow"), ("the forecast for tomorrow", "here", "tomorrow"),
    ("weather forecast", "here", "today"),
])
def test_the_weather_the_way_people_type_it(text, place, when):
    assert world_request(text) == {"tool": "weather_forecast", "arguments": {"place": place, "when": when, "about": "general"}}


@pytest.mark.parametrize("text", [
    "sales forecast for next month", "Sales forecast", "Election forecast tomorrow", "room temperature", "body temperature", "What is the boiling temperature of water",
    "stormy weather", "severe weather", "nice weather today", "explain weather", "the weather is nice", "I love the weather", "British weather", "weather balloon", "under the weather",
    "forecast", "my cash flow forecast for this week", "What is the difference between weather and climate?", "public weather research", "Show the weather around the world on a map",
    "airport weather at Dubai",
])
def test_what_only_sounds_like_the_weather_is_left_alone(text):
    assert (world_request(text) or {}).get("tool") != "weather_forecast"


def test_the_one_word_weather_answers_a_question_hayat_has_just_asked():
    from types import SimpleNamespace

    from app.intelligence.tools import ROUTED_NAMES, direct_plan

    def step(said):
        return direct_plan("weather", ROUTED_NAMES, SimpleNamespace(last_response=said))

    assert "weather_forecast" in str(step("The mayor of Lisbon is Carlos Moedas.")) and step("What should the poem be about?") is None
