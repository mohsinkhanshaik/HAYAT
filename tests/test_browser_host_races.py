"""The browser host under timeouts, Stop and concurrent callers.

One thread owns Playwright and every other thread queues its work there (``app/tools/browser_host.py``). Three
questions about that queue, each answered here against the host itself, without a browser:

1. Can an action run after its caller was told it timed out? It could: the caller stopped waiting, but the work
   stayed in the queue and ran when its turn came -- a click or a form sent after the owner had been told it failed.
2. Does the caller's context reach the queued work? It did not: the owner thread is a service started with an empty
   context, so a browser action ran without the caller's Stop events, budgets, explicit-request flag or turn record.
3. Does Stop reach a caller waiting on the browser, and the work it queued? It did not: the caller waited out the
   whole timeout (180 s by default) behind a slow action, and its own action still ran afterwards.
"""
from __future__ import annotations

import contextvars
import threading
import time

import pytest

from app.models import streaming
from app.tools.browser_host import HostStopped, PlaywrightHost

_WHO = contextvars.ContextVar("test_browser_host_caller", default="nobody")


@pytest.fixture
def host():
    made = PlaywrightHost(name="test-race-owner")
    yield made
    made.shutdown()


@pytest.fixture(autouse=True)
def _a_fresh_caller():
    """Each test starts as a caller who has set nothing (pytest runs every test in one thread's context)."""
    token = _WHO.set("nobody")
    yield
    _WHO.reset(token)


def _occupy(host: PlaywrightHost) -> tuple[threading.Event, threading.Event, threading.Thread]:
    """Keep the owner thread busy until the returned gate is opened; returns (started, gate, caller)."""
    started, gate = threading.Event(), threading.Event()

    def slow() -> str:
        started.set()
        gate.wait(10)
        return "slow done"

    caller = threading.Thread(target=lambda: host.run(slow, timeout=15), daemon=True)
    caller.start()
    assert started.wait(5), "the owner thread never picked up the first action"
    return started, gate, caller


def _drain(host: PlaywrightHost) -> None:
    """Return once everything queued before this call has been taken off the queue."""
    assert host.run(lambda: "drained", timeout=10) == "drained"


def test_an_action_that_timed_out_in_the_queue_never_runs_later(host):
    _, gate, caller = _occupy(host)
    ran: list[str] = []

    with pytest.raises(TimeoutError) as raised:
        host.run(lambda: ran.append("clicked"), timeout=0.3)

    gate.set()
    caller.join(5)
    _drain(host)
    assert ran == [], "a browser action ran after its caller had been told it timed out"
    assert "will not run" in str(raised.value)


def test_a_timed_out_action_that_had_started_is_said_to_be_possibly_still_running(host):
    started, gate = threading.Event(), threading.Event()

    def stuck() -> str:
        started.set()
        gate.wait(10)
        return "late"

    with pytest.raises(TimeoutError) as raised:
        host.run(stuck, timeout=0.3)
    assert started.is_set()
    message = str(raised.value)
    assert "started" in message and "may still" in message, message
    gate.set()
    _drain(host)


def test_a_queued_action_runs_in_its_callers_context(host):
    _WHO.set("the owner's turn")
    assert host.run(_WHO.get) == "the owner's turn"


def test_concurrent_callers_each_keep_their_own_context(host):
    answers: dict[str, str] = {}

    def ask(name: str) -> None:
        _WHO.set(name)
        answers[name] = host.run(lambda: (time.sleep(0.01), _WHO.get())[1], timeout=10)

    threads = [threading.Thread(target=ask, args=(f"caller-{n}",)) for n in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert answers == {f"caller-{n}": f"caller-{n}" for n in range(12)}


def test_what_an_action_sets_does_not_leak_into_the_next_callers_action(host):
    def set_it() -> None:
        _WHO.set("leaked")

    host.run(set_it)
    assert host.run(_WHO.get) == "nobody"


def test_stop_is_visible_inside_the_browser_action(host):
    stop = threading.Event()
    with streaming.cancel_scope(stop):
        events = host.run(streaming.cancel_events)
    assert stop in events, "a browser action could not see the caller's Stop"


def test_stop_reaches_a_caller_waiting_behind_a_slow_action(host):
    _, gate, caller = _occupy(host)
    stop = threading.Event()
    ran: list[str] = []
    threading.Timer(0.2, stop.set).start()

    began = time.monotonic()
    with streaming.cancel_scope(stop), pytest.raises(streaming.GenerationCancelled):
        host.run(lambda: ran.append("submitted"), timeout=30)
    waited = time.monotonic() - began

    gate.set()
    caller.join(5)
    _drain(host)
    assert waited < 2.0, f"Stop took {waited:.1f}s to reach a caller waiting on the browser"
    assert ran == [], "the stopped caller's action still ran when its turn came"


def test_a_stop_before_submitting_runs_nothing(host):
    stop = threading.Event()
    stop.set()
    ran: list[str] = []
    with streaming.cancel_scope(stop), pytest.raises(streaming.GenerationCancelled):
        host.run(lambda: ran.append("ran"), timeout=5)
    _drain(host)
    assert ran == []


def test_the_queue_keeps_working_after_timeouts_and_stops(host):
    _, gate, caller = _occupy(host)
    with pytest.raises(TimeoutError):
        host.run(lambda: None, timeout=0.2)
    stop = threading.Event()
    stop.set()
    with streaming.cancel_scope(stop), pytest.raises(streaming.GenerationCancelled):
        host.run(lambda: None, timeout=5)
    gate.set()
    caller.join(5)
    assert host.run(lambda: 42, timeout=5) == 42


def test_work_still_queued_at_shutdown_is_refused_rather_than_left_waiting(host):
    _, gate, caller = _occupy(host)
    outcome: dict[str, BaseException | str] = {}

    def queued() -> None:
        try:
            outcome["value"] = host.run(lambda: "ran", timeout=30)
        except BaseException as exc:  # noqa: BLE001 -- the test inspects it
            outcome["error"] = exc

    waiter = threading.Thread(target=queued, daemon=True)
    waiter.start()
    time.sleep(0.2)
    stopper = threading.Thread(target=host.shutdown, kwargs={"timeout": 5}, daemon=True)
    stopper.start()
    time.sleep(0.1)
    gate.set()
    caller.join(5)
    stopper.join(6)
    waiter.join(6)
    assert not waiter.is_alive(), "a caller was left waiting on a host that had shut down"
    assert isinstance(outcome.get("error"), HostStopped), outcome


class _SilentSocket:
    """An extension connection that receives commands and never answers."""

    def __init__(self) -> None:
        self.sent: list[str] = []

    def send(self, text: str) -> None:
        self.sent.append(text)


def _bridge_with_silent_extension():
    from app.integrations.browser_bridge import BrowserExtensionBridge

    bridge = BrowserExtensionBridge(None)  # no credential store: the token is not needed to send a command
    bridge._socket = _SilentSocket()
    return bridge


def test_stop_reaches_a_caller_waiting_on_the_browser_extension():
    bridge = _bridge_with_silent_extension()
    stop = threading.Event()
    threading.Timer(0.2, stop.set).start()
    began = time.monotonic()
    with streaming.cancel_scope(stop), pytest.raises(streaming.GenerationCancelled):
        bridge.command("snapshot", timeout=20)
    assert time.monotonic() - began < 2.0
    assert bridge._pending == {}, "a stopped request was left registered"


def test_the_extension_wait_still_times_out():
    bridge = _bridge_with_silent_extension()
    began = time.monotonic()
    with pytest.raises(TimeoutError):
        bridge.command("snapshot", timeout=1)
    assert 0.9 < time.monotonic() - began < 3.0


def test_a_stop_before_sending_sends_nothing_to_the_extension():
    bridge = _bridge_with_silent_extension()
    stop = threading.Event()
    stop.set()
    with streaming.cancel_scope(stop), pytest.raises(streaming.GenerationCancelled):
        bridge.command("scroll", {"direction": "down"})
    assert bridge._socket.sent == []


browser_required = pytest.mark.skipif(
    not __import__("shutil").which("chrome")
    and not __import__("pathlib").Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe").is_file(),
    reason="no Chrome available to drive",
)


@browser_required
def test_a_real_navigation_that_timed_out_in_the_queue_never_reaches_the_site(monkeypatch):
    """With a real browser, observed from the server's side rather than from HAYAT's report.

    A slow page holds the browser; a second navigation is given 0.5 s and times out while it waits. The server's
    own request log must never show the second page, also after the slow one has finished and the queue drained.
    """
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from app.safety.permissions import PermissionManager
    from app.tools import browser as browser_module

    requested: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 -- the stdlib's name
            requested.append(self.path)
            if self.path == "/slow":
                time.sleep(2.5)
            body = b"<html><head><title>page</title></head><body>ok</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    # The public-address check refuses this computer's own address; a local server is the point of the test.
    monkeypatch.setattr(browser_module, "validate_public_url", lambda url: url)
    own = PlaywrightHost(name="live-race-owner")
    tools = browser_module.BrowserTools(PermissionManager(), host=own)
    try:
        tools.launch(True)
        slow = threading.Thread(target=lambda: tools.navigate(base + "/slow", retries=0), daemon=True)
        slow.start()
        for _ in range(100):
            if "/slow" in requested:
                break
            time.sleep(0.05)
        assert "/slow" in requested, "the slow page was never requested"
        with pytest.raises(TimeoutError) as raised:
            own.run(tools.navigate.__wrapped__, base + "/late", timeout=0.5)
        slow.join(20)
        tools.page_state()  # returns only once the queue has drained past the timed-out navigation
        time.sleep(0.5)
        assert "/late" not in requested, f"the timed-out navigation still reached the site: {requested}"
        assert tools.page_state()["url"].endswith("/slow")
        assert "will not run" in str(raised.value)
    finally:
        tools.close()
        own.shutdown()
        server.shutdown()


def test_the_reentrant_path_keeps_the_outer_callers_context(host):
    _WHO.set("outer turn")

    def outer() -> str:
        return host.run(_WHO.get)

    assert host.run(outer, timeout=5) == "outer turn"
