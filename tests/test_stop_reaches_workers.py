"""Stop reaches every worker that runs long (2026-12-13).

"Stop" is the cancellation in app/models/streaming.py -- the events cancel_events() returns: the window's Stop reply,
a turn taken back by "never mind" or a correction, a cancelled agent task -- and the window's Emergency stop
(app/emergency.stop_runtime). The browser host was checked on 2026-12-12 (tests/test_browser_host_races.py). This file
checks the other long workers: background research jobs, worker teams, the camera checks and the full camera sweep,
the aircraft-history sampler, model downloads, and the waits of a look around a place and a deep look.

Every test here failed on the code before its fix; docs/stop-reach-2026-12-13.md says how each one failed.
"""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

from app.models import streaming
from app.models.streaming import GenerationCancelled
from tests.test_intelligence_resources import expanded  # noqa: F401 -- fixture
from tests.test_live_network import network  # noqa: F401 -- fixture


def wait_for(predicate, seconds=3.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def later(seconds, action):
    """`action` after `seconds`, on a test-owned timer (the static context contract reads app/ only)."""
    timer = threading.Timer(seconds, action)
    timer.daemon = True
    timer.start()
    return timer


# ================================================================== background research jobs
class StoppableResearch:
    """A research manager that checks Stop as the real one does: before each search and each batch of pages
    (app/research/manager.py) and at every page fetch (app/research/fetcher.py)."""

    def __init__(self, answer="The answer, with sources [1]."):
        self.answer = answer
        self.started = threading.Event()
        self.release = threading.Event()
        self.stopped = threading.Event()
        self.queries: list[str] = []
        self.finished: list[str] = []

    def research(self, query, level="normal", remember=True, **_options):
        self.queries.append(query)
        self.started.set()
        while not self.release.wait(0.02):
            try:
                streaming.check_cancelled()
            except GenerationCancelled:
                self.stopped.set()
                raise
        self.finished.append(query)
        return SimpleNamespace(answer=self.answer, confidence=0.8, sources=[1, 2], claims=[], errors=[])


def research_jobs(research, **options):
    from app.research.jobs import ResearchJobs

    delivered: list[str] = []
    return ResearchJobs(lambda: research, deliver=lambda job, text: delivered.append(text), **options), delivered


def test_stop_while_the_turn_waits_for_its_search_cancels_the_search_at_once():
    """The window's Stop reply sets the answer stream's event (app/gui.py _cancel_reply). The turn waited out the
    whole inline wait (20 s by default), the search went on, and its answer arrived later as a message of its own."""
    research = StoppableResearch()
    jobs, delivered = research_jobs(research, inline_seconds=4)
    stop = threading.Event()
    try:
        with streaming.answer_stream(lambda *_: None, stop):
            job = jobs.start("a slow question")
            assert research.started.wait(2)
            later(0.2, stop.set)
            began = time.monotonic()
            with pytest.raises(GenerationCancelled):
                jobs.wait_inline(job)
            waited = time.monotonic() - began
        assert waited < 1.0, f"the turn waited {waited:.1f} s after Stop"
        assert job.status == "cancelled"
        assert research.stopped.wait(1), "the search itself went on after Stop"
    finally:
        research.release.set()
    time.sleep(0.3)
    assert delivered == [] and research.finished == []


def test_a_search_whose_turn_is_taken_back_is_cancelled_not_delivered_later():
    """"never mind" or "no, I meant ..." supersedes the turn, which sets its cancel event (app/turns.py). The inline
    wait saw only that the turn had ended, handed the search to the background, and its answer came later anyway."""
    from app.turns import TurnLog

    research = StoppableResearch()
    jobs, delivered = research_jobs(research, inline_seconds=4)
    turns = TurnLog()
    turn = turns.start(session_id="s", runtime_id="r", raw_input="search for the first thing", input_source="text")
    try:
        with streaming.cancel_scope(turn.cancel_event):      # as app/assistant.py runs every turn
            job = jobs.start("the first thing")
            assert research.started.wait(2)
            later(0.2, lambda: turns.supersede_active())   # the cancel that took the turn back
            with pytest.raises(GenerationCancelled):
                jobs.wait_inline(job, still_wanted=lambda: not turn.is_terminal)
        assert job.status == "cancelled"
        assert research.stopped.wait(1), "the taken-back search went on"
    finally:
        research.release.set()
    time.sleep(0.3)
    assert delivered == [], f"the taken-back search was delivered: {delivered}"


def test_a_cancelled_goal_search_does_not_start_the_next_one():
    """A goal evaluation's searches run one after another (app/dialogue_turn.py). "cancel the search", and Emergency
    stop, cancel the running one; the loop then started the next question at once."""
    from app.dialogue_turn import _start_facet_research

    research = StoppableResearch()
    jobs, _delivered = research_jobs(research, inline_seconds=0.1)
    runtime = SimpleNamespace(session=SimpleNamespace(effective_modes=[]), authority=SimpleNamespace(privacy_mode=False),
                              research_jobs=jobs)
    try:
        _start_facet_research(SimpleNamespace(runtime=runtime), "is my plan sound?",
                              ["the first question", "the second question"])
        assert wait_for(lambda: research.queries == ["the first question"])
        assert jobs.cancel() is not None
        time.sleep(0.5)
        assert research.queries == ["the first question"], "the next search started after the cancel"
    finally:
        research.release.set()


def stop_soon_after(started: threading.Event, stop: threading.Event, seconds: float = 0.2) -> None:
    """Set `stop` a moment after `started` is set: Stop pressed while the work is under way."""
    def press() -> None:
        if started.wait(10):
            time.sleep(seconds)
            stop.set()

    threading.Thread(target=press, daemon=True).start()


def test_a_search_stopped_through_the_assistant_is_recorded_as_cancelled(runtime, monkeypatch):
    """The whole assistant, as the window runs it: Stop while the turn waits for its search ends the turn as cancelled,
    and the session's record of that search says "cancelled". Left "running", a follow-up about it was told it was
    still going (app/assistant.py, the world-update follow-up)."""
    research = StoppableResearch()
    monkeypatch.setattr(runtime, "research", research)
    monkeypatch.setattr(runtime.research_jobs, "inline_seconds", 4)
    stop = threading.Event()
    stop_soon_after(research.started, stop)
    try:
        with streaming.answer_stream(lambda *_: None, stop):
            with pytest.raises(GenerationCancelled):
                runtime.assistant.handle("search for the history of tulips in the netherlands")
        assert research.stopped.wait(1), "the search went on after Stop"
    finally:
        research.release.set()
    job = runtime.research_jobs.recent(1)[0]
    assert job.status == "cancelled"
    assert runtime.session.research_audit.get("status") == "cancelled", runtime.session.research_audit


@pytest.mark.parametrize("cancel", ["cancel the search", "emergency stop"])
def test_a_cancelled_background_search_is_recorded_as_cancelled(runtime, monkeypatch, cancel):
    """A search handed to the background, then cancelled by "cancel the search" or by Emergency stop. Its record in the
    session still said "running", as after a Stop (the test above), so a follow-up was told it was still going. Every
    path that cancels a search now records it once."""
    from app.emergency import stop_runtime

    research = StoppableResearch()
    monkeypatch.setattr(runtime, "research", research)
    monkeypatch.setattr(runtime.research_jobs, "inline_seconds", 0.3)
    try:
        reply = runtime.assistant.handle("search for the history of windmills in holland").response.display_text
        assert "I'm searching for" in reply
        assert runtime.session.research_audit.get("status") == "running"
        if cancel == "emergency stop":
            try:
                stop_runtime(runtime)
            finally:
                runtime.registry.interlock.resume()
        else:
            assert "Stopped searching for" in runtime.assistant.handle(cancel).response.display_text
        assert research.stopped.wait(2), "the search went on after it was cancelled"
        time.sleep(0.2)          # the search's own thread ends and reports too: the record must not change again
    finally:
        research.release.set()
    audit = runtime.session.research_audit
    assert audit.get("status") == "cancelled", audit
    assert audit["errors"].count({"error": "cancelled"}) == 1, audit["errors"]


# ================================================================== worker teams
class StoppableBrain:
    """The scripted brain of tests/test_worker_team.py, whose worker calls take seconds and end when a stop event in
    scope is set, as a real model request does (app/models/streaming.post_cancellable closes it)."""

    def __init__(self, seconds=4.0):
        from tests.test_worker_team import DESIGN, Brain

        self.script = Brain(DESIGN)
        self.seconds = seconds
        self.entered = threading.Event()
        self.ended_by_stop = threading.Event()

    def generate(self, messages, tools=None, **kwargs):
        if tools:
            self.entered.set()
            events = streaming.cancel_events()
            deadline = time.monotonic() + self.seconds
            while time.monotonic() < deadline:
                if streaming.cancelled(events):
                    self.ended_by_stop.set()
                    raise GenerationCancelled("Response cancelled")
                time.sleep(0.02)
        return self.script.generate(messages, tools=tools, **kwargs)


def _stop_one(team, report):
    return team.cancel(report.team_id)


def _stop_all(team, _report):
    return team.cancel_all()          # what Emergency stop calls (app/emergency.stop_runtime)


@pytest.mark.parametrize("stop", [_stop_one, _stop_all], ids=["cancel the team", "emergency stop"])
def test_stopping_a_team_ends_the_model_call_under_way(tmp_path, stop):
    """cancel() only set a flag read between calls: the worker's model call went on to its end (up to 3,000 tokens)."""
    from app.agents.team import WorkerTeam
    from tests.test_worker_team import Registry

    done = threading.Event()
    brain = StoppableBrain()
    team = WorkerTeam(brain, Registry(), root=tmp_path, deliver=lambda *_args: done.set())
    report = team.start("Use a team to compare providers for me")
    assert brain.entered.wait(5)
    began = time.monotonic()
    stop(team, report)
    assert done.wait(6)
    took = time.monotonic() - began
    assert took < 1.5, f"the team ran {took:.1f} s after it was stopped"
    assert brain.ended_by_stop.is_set()
    assert report.cancelled and not report.complete
    assert report.results[0].note == "team stopped"


class StoppableTools:
    """A read tool that checks Stop between its requests, as the research fetcher does."""

    def __init__(self, seconds=4.0):
        from tests.test_worker_team import Registry

        self.tools = Registry()
        self.seconds = seconds
        self.entered = threading.Event()
        self.ended_by_stop = threading.Event()

    def names(self):
        return self.tools.names()

    def get(self, name):
        return self.tools.get(name)

    def execute(self, name, arguments):
        self.entered.set()
        events = streaming.cancel_events()
        deadline = time.monotonic() + self.seconds
        while time.monotonic() < deadline:
            if streaming.cancelled(events):
                self.ended_by_stop.set()
                raise GenerationCancelled("Response cancelled")
            time.sleep(0.02)
        return self.tools.execute(name, arguments)


def test_stopping_a_team_ends_the_tool_call_under_way(tmp_path):
    from app.agents.team import WorkerTeam
    from tests.test_worker_team import DESIGN, Brain

    done = threading.Event()
    tools = StoppableTools()
    team = WorkerTeam(Brain(DESIGN), tools, root=tmp_path, deliver=lambda *_args: done.set())
    report = team.start("Use a team to compare providers for me")
    assert tools.entered.wait(5)
    began = time.monotonic()
    team.cancel(report.team_id)
    assert done.wait(6)
    took = time.monotonic() - began
    assert took < 1.5, f"the team's tool call ran {took:.1f} s after the team was stopped"
    assert tools.ended_by_stop.is_set()


# ================================================================== camera checks
def _fetches_like_the_real_one(manager, monkeypatch, gate: threading.Event | None = None):
    """PublicFetcher.fetch checks Stop before every request (app/research/fetcher.py); the fixture's fetcher does not.
    With `gate`, each request also waits for it (at most 3 s): a camera slow to answer."""
    original = manager.camera_fetcher.fetch

    def fetch(url, *args, **kwargs):
        streaming.check_cancelled()
        if gate is not None:
            gate.wait(3)
        return original(url, *args, **kwargs)

    monkeypatch.setattr(manager.camera_fetcher, "fetch", fetch)


def test_a_stopped_camera_check_records_no_verdict_against_the_cameras(expanded, monkeypatch):  # noqa: F811
    """Stop raised GenerationCancelled in each request, and the checks recorded it as the cameras' verdict: stills as
    "error", streams as "stream_dead". HAYAT then skipped those cameras for six hours."""
    from app.intelligence.camera_health import check_cameras

    _fetches_like_the_real_one(expanded, monkeypatch)
    before = expanded.store.camera_health()
    stop = threading.Event()
    stop.set()
    outcome = None
    with streaming.answer_stream(lambda *_: None, stop):
        try:
            outcome = check_cameras(expanded, feed="cameras_london", sample=2, streams=1, decode=False)
        except GenerationCancelled:
            pass
    written = {key: value["verdict"] for key, value in expanded.store.camera_health().items() if before.get(key) != value}
    assert written == {}, f"Stop was recorded as the cameras' verdict: {written}"
    assert outcome is None, "a stopped check still answered as if it had checked"


def test_showing_a_camera_records_no_verdict_when_stopped(expanded, monkeypatch):  # noqa: F811
    london = "cameras_london:JamCams_test"
    _fetches_like_the_real_one(expanded, monkeypatch)
    before = expanded.store.camera_health([london])
    stop = threading.Event()
    stop.set()
    with streaming.answer_stream(lambda *_: None, stop):
        with pytest.raises(GenerationCancelled):
            expanded.camera_frame(london, fresh=True)
    assert expanded.store.camera_health([london]) == before, "Stop was recorded as the camera's verdict"


def test_stop_ends_a_camera_check_at_once_while_a_camera_is_slow(expanded, monkeypatch):  # noqa: F811
    """The check waited for the cameras under way (up to its 25 s limit) whatever Stop said."""
    from app.intelligence.camera_health import check_cameras

    gate = threading.Event()
    _fetches_like_the_real_one(expanded, monkeypatch, gate)
    stop = threading.Event()
    try:
        with streaming.answer_stream(lambda *_: None, stop):
            later(0.3, stop.set)
            began = time.monotonic()
            with pytest.raises(GenerationCancelled):
                check_cameras(expanded, feed="cameras_london", sample=1, streams=0, decode=False)
            took = time.monotonic() - began
    finally:
        gate.set()
        time.sleep(0.2)          # the request under way ends before the fixture closes the store
    assert took < 1.0, f"Stop took {took:.1f} s to end the camera check"


class SlowCameras:
    """What check_cameras reads from the manager: eight cameras of one network, each answering in 0.25 s."""

    def __init__(self, seconds=0.25, count=8):
        from app.intelligence import camera_health

        self.now = camera_health.now
        self.seconds = seconds
        self.rows = [{"id": f"cameras_test:{index}", "title": f"Camera {index}", "feed": "cameras_test",
                      "details": {"image_url": f"https://cameras.example/{index}.jpg"}} for index in range(count)]
        self.asked: list[float] = []
        self.records: dict[str, dict] = {}
        self.store = self

    def camera_health(self, ids=None):
        return {key: value for key, value in self.records.items() if ids is None or key in ids}

    def camera_frame(self, event_id, fresh=False):
        streaming.check_cancelled()     # the real one reaches PublicFetcher.fetch, which checks Stop first
        self.asked.append(time.monotonic())
        time.sleep(self.seconds)
        self.records[event_id] = {"ok": True, "verdict": "working", "at": self.now().isoformat()}
        return {"publisher_card": False}

    def _offline_now(self, _exc):
        return False

    def stream_health(self, row, decode=False, timeout=4):
        return None


def test_a_camera_check_that_runs_out_of_time_asks_no_camera_after_it_answers(monkeypatch):
    """At its time limit the check answered "not checked in time", and the networks under way went on through every
    sampled camera, recording verdicts after the answer."""
    from app.intelligence import camera_health

    cameras = SlowCameras()
    monkeypatch.setattr(camera_health, "_networks", lambda manager, feed, query: {"cameras_test": list(manager.rows)})
    monkeypatch.setattr(camera_health, "CHECK_SECONDS", 0.6)
    value = camera_health.check_cameras(cameras, sample=8, streams=0, decode=False)
    answered = time.monotonic()
    assert value["not_checked_in_time"] == ["cameras_test"]
    time.sleep(1.0)
    late = [moment for moment in cameras.asked if moment > answered]
    assert late == [], f"{len(late)} camera(s) were asked after the check had answered"


def test_choosing_a_camera_to_show_stops_waiting_when_stop_is_pressed():
    """The best-ranked cameras are checked side by side and the choice waited for every one, with no limit and no
    Stop: a still that does not answer held it for 25 s."""
    from app.intelligence.services import ExplorationServices

    gate = threading.Event()

    def works(row):
        if row == "slow":
            gate.wait(3)
            return False
        return True

    stop = threading.Event()
    try:
        with streaming.answer_stream(lambda *_: None, stop):
            later(0.2, stop.set)
            began = time.monotonic()
            with pytest.raises(GenerationCancelled):
                ExplorationServices._first_that_works(["slow", "good"], works)
            took = time.monotonic() - began
    finally:
        gate.set()
    assert took < 1.0, f"the choice waited {took:.1f} s after Stop"


def test_the_full_camera_check_runs_for_whoever_started_it(expanded, monkeypatch):  # noqa: F811
    """The sweep ran on a FRESH thread and pool: its requests carried no turn, so the owner's robots.txt choice
    (app/research/access_routes.for_owner_request) and the transfer log's attribution were lost, while the sample check
    (CALLER) kept both."""
    from app.execution import current_context, execution_scope
    from app.research.access_routes import for_owner_request

    seen = []
    original = expanded.camera_fetcher.fetch

    def fetch(url, *args, **kwargs):
        seen.append((current_context().turn_id, for_owner_request()))
        return original(url, *args, **kwargs)

    monkeypatch.setattr(expanded.camera_fetcher, "fetch", fetch)
    sweep = expanded.camera_sweep
    with execution_scope(session_id="s", turn_id="the-turn-that-asked"):
        sweep.start("cameras_london", recheck_hours=0, streams=False)
    assert wait_for(lambda: not sweep.running, 10)
    assert sweep.result and not sweep.error
    assert seen and set(seen) == {("the-turn-that-asked", True)}, seen


# ================================================================== the aircraft-history sampler
def test_stopping_the_aircraft_sampler_ends_its_round_at_the_next_request():
    """A round is up to six requests; stop() was read only between rounds, so the rest of the round still went out."""
    from app.intelligence.osint import HistorySampler

    asked: list[str] = []
    in_flight, release = threading.Event(), threading.Event()

    class Aviation:
        live = SimpleNamespace(aircraft=lambda latitude, longitude, radius: asked.append("around London") or [])

        def military(self):
            asked.append("military")
            in_flight.set()
            release.wait(3)
            return []

        def emergencies(self):
            asked.append("emergencies")
            return []

    sampler = HistorySampler(Aviation(), places=lambda: [(51.5, -0.1, "London")])
    worker = threading.Thread(target=sampler.sample, daemon=True)
    worker.start()
    assert in_flight.wait(2)
    sampler.stop()
    release.set()
    worker.join(3)
    assert asked == ["military"], f"sent after the sampler was stopped: {asked[1:]}"


# ================================================================== waits inside a request
def test_stop_ends_a_look_around_a_place_at_once(network):  # noqa: F811
    """A part slow to answer held the look around for its whole 15 s limit after Stop."""
    manager, providers, _registry = network
    gate = threading.Event()

    def get_json(url):
        if "epqs.nationalmap.gov" in url:
            gate.wait(5)        # elevation: slow to answer
        return providers(url)

    manager.live.get_json = get_json
    stop = threading.Event()
    try:
        with streaming.answer_stream(lambda *_: None, stop):
            later(0.3, stop.set)
            began = time.monotonic()
            with pytest.raises(GenerationCancelled):
                manager.fusion.around(latitude=44.98, longitude=-93.26, radius_km=20, include=["weather", "elevation"])
            took = time.monotonic() - began
    finally:
        gate.set()
    assert took < 1.0, f"Stop took {took:.1f} s to end the look around"


def test_stop_ends_a_deep_look_at_once(monkeypatch):
    """A source slow to answer held the deep look for its whole 25 s limit after Stop."""
    import app.intelligence.deep as module
    from app.intelligence.deep import DeepLook

    monkeypatch.setattr(module, "DEEP_SECONDS", 4.0)
    hold = threading.Event()
    sky = SimpleNamespace(fire_clusters=lambda *a, **k: {"fires": []},
                          satellite_pass=lambda *a, **k: hold.wait(5) or {},
                          launches=lambda *a, **k: {"launches": []})
    fusion = SimpleNamespace(resolve=lambda place, *_: {"name": "Testville", "latitude": 34.05, "longitude": -118.24},
                             around=lambda place, radius_km=25, resolved=None, **_: {"place": resolved, "cameras": []})
    stop = threading.Event()
    try:
        with streaming.answer_stream(lambda *_: None, stop):
            later(0.3, stop.set)
            began = time.monotonic()
            with pytest.raises(GenerationCancelled):
                DeepLook(SimpleNamespace(fusion=fusion), sky).gather("testville", 25, 0)
            took = time.monotonic() - began
    finally:
        hold.set()
    assert took < 1.0, f"Stop took {took:.1f} s to end the deep look"


# ================================================================== Emergency stop
@pytest.fixture(scope="module")
def runtime():
    from app.runtime import build_runtime

    built = build_runtime(use_model=False, start_background_services=False, interactive_approvals=False)
    built.conversation.clear()
    built.session.session_id = built.conversation.session_id
    yield built
    built.close()


def test_emergency_stop_reaches_the_camera_sweep_the_aircraft_sampler_and_a_model_download(runtime, monkeypatch):
    """stop_runtime's list of workers named neither the sampler nor the sweep, and no model download was cancelled:
    each went on after Emergency stop (the sweep can run for hours, a download for as long)."""
    from app.emergency import stop_runtime

    stopped: list[str] = []
    monkeypatch.setattr(runtime.intelligence.camera_sweep, "stop", lambda: stopped.append("camera sweep") or {})
    monkeypatch.setattr(runtime.aircraft_history, "stop", lambda: stopped.append("aircraft sampler"))
    monkeypatch.setattr(runtime.model_pulls, "cancel", lambda: stopped.append("model download"))
    try:
        report = stop_runtime(runtime)
    finally:
        runtime.registry.interlock.resume()
    assert report["halted"]
    assert {"camera sweep", "aircraft sampler", "model download"} <= set(stopped), stopped


def test_no_search_starts_during_an_emergency_stop(runtime, monkeypatch):
    """Emergency stop cancelled the searches running at that moment; one started a moment later ran, since a search
    job never asked the interlock."""
    research = StoppableResearch()
    monkeypatch.setattr(runtime.research_jobs, "research", lambda: research)
    runtime.registry.interlock.halt()
    try:
        with pytest.raises(PermissionError):
            runtime.research_jobs.start("a question asked after the emergency stop")
        assert not research.started.wait(0.3), "a search ran during the emergency stop"
    finally:
        research.release.set()
        runtime.registry.interlock.resume()
