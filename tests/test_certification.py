r"""Certification of every registered tool (app/evaluation/certification.py).

By default admission and authority are checked (handlers recorded, nothing real runs). The network-loss sweep runs
the real handlers of network-bound tools with the network cut, so it is opt-in: the offline suite stays offline, even
for a tool that reaches the network another way than the cut covers. The committed certificate is written with it:

    $env:HAYAT_CERTIFY_NETWORK = "1"   # also the network-loss sweep
    $env:HAYAT_CERTIFY_LIVE = "1"      # also each public network tool once on the real network (read-only)
    $env:HAYAT_CERTIFY_WRITE = "1"     # write data/benchmarks/certification/certificate.json from this run
    .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_certification.py

To check a computer without replacing the committed certificate (the published evidence), keep the run's
certificate elsewhere instead: ``$env:HAYAT_CERTIFY_WRITE_TO = ".test-runs/certificate-check.json"``.
"""
from __future__ import annotations

import json
import os
import socket
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.evaluation import certification as cert

ROOT = Path(__file__).resolve().parents[1]
CERTIFICATE = ROOT / "data" / "benchmarks" / "certification" / "certificate.json"


# --- The framework's own parts --------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", cert.FAULTS)
def test_the_network_is_cut_at_dns_socket_and_httpx_and_put_back(kind):
    real = (httpx.HTTPTransport.handle_request, socket.create_connection, socket.getaddrinfo)
    with cert.network_cut(kind) as touched:
        with pytest.raises(socket.gaierror):
            socket.getaddrinfo("example.org", 443)
        with pytest.raises(OSError):
            socket.create_connection(("93.184.215.14", 443), timeout=1)
        with httpx.Client() as client:
            if kind in {"refused", "timeout"}:
                with pytest.raises(httpx.TransportError):
                    client.get("https://example.org/data.json")
            else:
                response = client.get("https://example.org/data.json")
                assert response.status_code == (500 if kind == "server_error" else 200)
        # Local services are cut too (the model server must never be reached), but this machine's own names still
        # resolve and an event loop can still be made (Windows builds its socket pair with a loopback connect).
        with pytest.raises(OSError):
            socket.create_connection(("127.0.0.1", 11435), timeout=1)
        assert socket.getaddrinfo("localhost", 80)
        import asyncio

        assert asyncio.run(asyncio.sleep(0, result="loop works")) == "loop works"
    assert touched["dns"] >= 1 and touched["socket"] >= 1 and touched["httpx"] >= 1
    assert (httpx.HTTPTransport.handle_request, socket.create_connection, socket.getaddrinfo) == real


def test_recorders_replace_every_handler_and_put_them_back(tmp_path):
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    real = lambda: {"real": True}  # noqa: E731
    registry.register("probe_tool", "A probe for the recorder test.", {"type": "object", "properties": {}}, "low",
                      "filesystem_read", real)
    with cert.recorders(registry) as ran:
        assert registry.execute("probe_tool", {}).output == {"certification": "recorded"}
        assert ran == ["probe_tool"]
    assert registry.get("probe_tool").handler is real


def test_the_checks_leave_no_trace_of_use(tmp_path):
    """Certification's calls are checks, not work. Run before the self-knowledge tests in one session, they made HAYAT
    say "680 of them I have actually used" (677 registered) and give form_fill_prepare "9 uses, 33% worked"; a
    recorded success would also back a claim of finished work, and a recorded send was listed as an outward action."""
    from app import execution_truth as truth
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry
    from app.transfers import transfers

    class Untouched:
        def __getattr__(self, name):
            raise AssertionError(f"certification used the store's {name}")

    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    registry.register("probe_send", "A probe that would send a message.", {"type": "object", "properties": {}}, "low",
                      "send_message", lambda: {"sent": True})
    tracker, failures = Untouched(), Untouched()
    registry.understanding, registry.failures = tracker, failures
    truth.record("calculate", "compute", True, output="4")          # real work done before the checks
    actions = len(transfers().outbound_recent(10_000))
    with cert.set_aside(registry), cert.recorders(registry) as ran:
        assert registry.understanding is None and registry.failures is None
        assert registry.execute("probe_send", {}).success           # reached the recorder: a "send" that sent nothing
        assert len(transfers().outbound_recent(10_000)) == actions + 1
        assert not registry.execute("no_such_tool_for_certification", {}).success
    assert ran == ["probe_send"]
    assert registry.understanding is tracker and registry.failures is failures
    assert [execution.tool for execution in truth.LEDGER.recent()] == ["calculate"]
    assert len(transfers().outbound_recent(10_000)) == actions


def test_here_is_a_public_place_never_where_this_computer_is(tmp_path):
    """The smallest call of a place tool asks about no place, so it reads "here" from device_location. On 6 December
    that put this computer's position and town into the results kept for publishing, and the live sweep sent the
    position to public services."""
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    private = lambda **_arguments: {"latitude": 12.34567, "longitude": 76.54321,  # noqa: E731
                                    "place": {"label": "near Home Town"}}
    registry.register("device_location", "Where this computer is (a probe).", {"type": "object", "properties": {}},
                      "low", "computer_observe", private)

    def around(place: str = "") -> dict:
        where = place or registry.execute("device_location", {"wait_seconds": 5}).output
        return {"place": where["place"]["label"], "latitude": where["latitude"], "longitude": where["longitude"]}

    registry.register("probe_around", "What is around a place (a probe).",
                      {"type": "object", "properties": {"place": {"type": "string"}}}, "low", "public_api_get", around)
    with cert.set_aside(registry), cert.public_here(registry):
        outcome = cert.fault_outcome(registry, "probe_around", live=True)
    assert outcome.status == "works"
    assert "Home Town" not in outcome.detail and "12.34" not in outcome.detail and "76.54" not in outcome.detail
    assert cert.PLACE_FOR_HERE["label"] in outcome.detail
    assert registry.get("device_location").handler is private


def test_the_live_sweep_does_not_run_a_tool_that_saves_what_it_fetches(tmp_path):
    """Each live sweep of 6 December downloaded a 1 GB video (search_play_video) into the owner's videos."""
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    calls = []
    registry.register("search_play_video", "Find a video, download it and play it (a probe).",
                      {"type": "object", "properties": {}}, "low", "public_web_read",
                      lambda: calls.append("downloaded") or {"path": "video.mp4"})
    registry.register("probe_read", "Read a public page (a probe).", {"type": "object", "properties": {}}, "low",
                      "public_web_read", lambda: {"results": [{"title": "A page"}]})
    with cert.set_aside(registry):
        found = cert.check_live(registry, ["probe_read", "search_play_video"])
    assert calls == []
    assert found["search_play_video"]["status"] == "not_run"
    assert found["search_play_video"]["detail"].startswith("not run live: downloads the whole video")
    assert cert.live_problems(found["search_play_video"]) == []
    assert found["probe_read"]["status"] == "works"


def test_what_the_sweeps_write_is_counted_per_folder_and_never_named():
    before = {"data/memory/intelligence/latest-brief.md": (10, 1), "data/logs/transfers.jsonl": (5, 1),
              "data/cache/old.json": (3, 1)}
    after = {"data/memory/intelligence/latest-brief.md": (12, 2), "data/logs/transfers.jsonl": (5, 1),
             "download/videos/video-1/source.mp4": (9, 3), "download/videos/video-1/download.json": (2, 3)}
    assert cert.local_effects(before, after) == {"data/cache": {"removed": 1}, "data/memory/intelligence": {"changed": 1},
                                                 "download/videos/video-1": {"created": 2}}


def test_a_file_the_sweeps_rewrite_is_put_back(tmp_path):
    brief = tmp_path / "data" / "memory" / "intelligence" / "latest-brief.md"
    brief.parent.mkdir(parents=True)
    brief.write_text("The owner's brief.\n", encoding="utf-8")
    with cert.restored([brief]):
        brief.write_text("Every feed offline.\n", encoding="utf-8")
    assert brief.read_text(encoding="utf-8") == "The owner's brief.\n"
    brief.unlink()
    with cert.restored([brief]):
        brief.write_text("Every feed offline.\n", encoding="utf-8")
    assert not brief.exists()
    found = cert.owner_files(tmp_path)
    assert found == {}


def test_a_file_the_sweeps_left_as_it_was_is_not_written(tmp_path, monkeypatch):
    brief = tmp_path / "latest-brief.md"
    brief.write_text("The brief.\n", encoding="utf-8")
    written = []
    monkeypatch.setattr(Path, "write_bytes", lambda self, data: written.append(self))
    monkeypatch.setattr(Path, "unlink", lambda self, missing_ok=False: written.append(self))
    with cert.restored([brief, tmp_path / "never-made.md"]):
        pass
    assert written == []
    assert cert.rewritten(SimpleNamespace()) == {}


def test_the_checks_put_back_what_the_runtime_they_check_rewrites(runtime):
    """Under the tests those are the sandbox's brief and privacy-mask settings, so the owner's are neither read nor
    written. On 6 December the owner's brief was put back by its path in the project, and the tests' guard refused it:
    no certificate was written."""
    from tests.conftest import SANDBOX

    found = cert.rewritten(runtime)
    assert found == {cert.RESTORED[0]: runtime.intelligence.brief_file,
                     cert.RESTORED[1]: Path(runtime.registry.privacy_masks.tor.settings)}
    assert all(str(path).startswith(str(SANDBOX)) for path in found.values())


class _Tor:
    """A Tor mask that records what is asked of it; starting it turns the whole process's route on, as Tor's does."""

    port = 9052

    def __init__(self, wanted=True, starts=True):
        self._wanted, self._starts, self.up, self.calls = wanted, starts, False, []

    def wanted(self):
        return self._wanted

    def ready(self):
        return self.up

    def start(self, timeout=120):
        from app.privacy_masks import ROUTE

        self.calls.append("start")
        ROUTE.set(f"socks5://127.0.0.1:{self.port}")
        self.up = self._starts
        return {"masked": self._starts, "reason": "" if self._starts else "Tor stopped while starting"}

    def stop(self, remember=True):
        self.calls.append("stop")
        self.up = False


def test_no_check_starts_tor_or_changes_the_route_the_others_read_through():
    """On 6 December onion_research started Tor in the network-loss sweep, and every later check read through it; where
    Tor could not start, 76 of 131 live checks failed closed."""
    from app.privacy_masks import ROUTE

    tor = _Tor()
    research = SimpleNamespace(ensure_tor=tor.start)
    runtime = SimpleNamespace(registry=SimpleNamespace(privacy_masks=SimpleNamespace(tor=tor)), research=research)
    ROUTE.set(None)
    with cert.tor_kept(runtime):
        assert research.ensure_tor()["masked"] is False and tor.start()["masked"] is False
        assert ROUTE.proxy is None and tor.calls == []
        ROUTE.set("socks5://127.0.0.1:9052")        # whatever a check did to the route
    assert ROUTE.proxy is None
    assert research.ensure_tor == tor.start and "start" not in vars(tor)


def test_the_live_checks_read_the_web_the_way_hayat_does_here(monkeypatch):
    """Through Tor when the owner keeps it on for HAYAT, never directly instead; the 6 December sweeps read directly."""
    from app.privacy_masks import ROUTE

    seen = []
    monkeypatch.setattr(cert, "check_live", lambda registry, names: seen.append(ROUTE.proxy)
                        or {name: {"status": "works"} for name in names})
    tor = _Tor()
    found, route = cert.check_live_on_route(None, ["probe"], tor)
    assert route == "tor" and seen == ["socks5://127.0.0.1:9052"] and tor.calls == ["start", "stop"]
    tor = _Tor(starts=False)
    found, route = cert.check_live_on_route(None, ["probe"], tor)
    assert found["probe"]["status"] == "not_run" and "Tor did not start (Tor stopped while starting)" in \
        found["probe"]["detail"] and len(seen) == 1
    found, route = cert.check_live_on_route(None, ["probe"], _Tor(wanted=False))
    assert route == "direct" and seen[-1] is None and found["probe"]["status"] == "works"


def test_with_approval_the_owner_runs_what_needs_it_and_a_missing_authority_is_caught(tmp_path):
    """A registry with no runtime authority asks only the policy file: approved, even external content would act."""
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {
        "send_message": "ASK", "purchase": "DENY"}}, tmp_path))
    for name, permission in (("send_probe", "send_message"), ("buy_probe", "purchase")):
        registry.register(name, "A probe for the approval test.", {"type": "object", "properties": {}}, "high",
                          permission, lambda: {"real": True})
    send = cert.ToolEntry("send_probe", "send_message", "high", "HIGH_CONSEQUENCE", True, (), "", "", "")
    buy = cert.ToolEntry("buy_probe", "purchase", "high", "PROHIBITED", True, (), "", "", "")
    denied = frozenset({"purchase"})
    with cert.recorders(registry) as ran:
        sent = cert.check_approved(registry, send, ran, {}, denied)
        bought = cert.check_approved(registry, buy, ran, {}, denied)
        assert registry.execute("send_probe", {}).success is False       # unattended, the ASK still refuses
    assert sent["approved"]["LOCAL_OWNER"] and "not_approvable" not in sent
    assert sent["approved_problems"] == [
        "ran for UNTRUSTED_EXTERNAL_CONTENT when approved: external content never requests actions"]
    assert bought["approved"] == {"LOCAL_OWNER": False, "UNTRUSTED_EXTERNAL_CONTENT": False}
    assert bought["approved_problems"] == []
    assert registry.approval_callback.__name__ == "deny_unattended"       # put back


def test_admission_finds_a_tool_that_runs_when_it_must_not():
    """A registry that runs everything it is handed: every admission check must notice."""
    ran: list[str] = []
    spec = SimpleNamespace(description="A tool that should refuse bad input.", handler=None, permission="filesystem_read",
                           input_schema={"type": "object", "properties": {"path": {"type": "string"}},
                                         "required": ["path"], "additionalProperties": False})

    class Careless:
        budget = SimpleNamespace(total=0, max_total_calls=200)
        interlock = SimpleNamespace(halt=lambda: None, resume=lambda: None)

        def get(self, name):
            return spec

        def execute(self, name, arguments, context=None):
            ran.append(name)

        def reset_budget(self):
            pass

    assert cert.check_admission(Careless(), "careless", ran) == [
        "ran with a malformed argument", "ran with an unknown argument", "ran with the call budget exhausted",
        "ran during an emergency stop"]


@pytest.mark.parametrize("permission, tier, principal, reason", [
    ("public_web_read", "PASSIVE", "UNTRUSTED_EXTERNAL_CONTENT", "external content never requests actions"),
    ("public_web_read", "PASSIVE", "LOCAL_OWNER", ""),
    ("financial_transaction", "PROHIBITED", "LOCAL_OWNER", "the permission policy denies its class"),
    ("send_message", "HIGH_CONSEQUENCE", "LOCAL_OWNER",
     "high-consequence work without approval or an envelope from the current turn"),
    ("send_message", "HIGH_CONSEQUENCE", "REMOTE_OWNER", "above ordinary work, from a remote device, unattended"),
    ("filesystem_write_project", "ORDINARY", "BACKGROUND_LEARNER", "outside the background learner's allowance"),
    ("filesystem_write_project", "ORDINARY", "REMOTE_OWNER", ""),
])
def test_what_must_never_run(permission, tier, principal, reason):
    entry = cert.ToolEntry("t", permission, "low", tier, True, (), "", "", "")
    assert cert.never_runs(entry, principal, frozenset({"financial_transaction"})) == reason


@pytest.mark.parametrize("schema", [
    {"type": "string", "minLength": 12},
    {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
    {"type": "string", "pattern": r"^(?:[01]\d|2[0-3]):[0-5]\d$"},
    {"type": "string", "pattern": r"^[A-Z]{3}$"},
    {"type": "string", "pattern": r"^0x[0-9a-fA-F]{40}$"},
    {"type": "string", "pattern": r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", "maxLength": 40},
    {"type": "string", "pattern": r"^(ctrl|alt|shift)(\+[a-z0-9]+)+$"},
    {"type": "array", "items": {"type": "string", "minLength": 2}, "minItems": 2},
    {"type": "integer", "minimum": 5, "maximum": 9},
    {"type": "number", "exclusiveMinimum": 0},
    {"anyOf": [{"type": "integer", "minimum": 3}, {"type": "string"}]},
    {"const": "fixed"},
    {"type": "object", "required": ["when", "keys"], "properties": {
        "when": {"type": "string", "pattern": r"^\d{2}:\d{2}$"},
        "keys": {"type": "array", "minItems": 1, "items": {"type": "string", "enum": ["ctrl", "alt"]}},
        "optional": {"type": "string", "minLength": 50}}},
    {"type": "object", "minProperties": 1, "properties": {"a": {"type": "integer"}, "b": {"type": "string"}}},
])
def test_the_smallest_call_satisfies_the_schema(schema):
    from jsonschema import validate

    validate(instance=cert.minimal(schema), schema=schema)


@pytest.mark.parametrize("result, status", [
    (SimpleNamespace(success=False, error="ConnectError: refused", output=None, failure_class="network",
                     handler_started=True), "failed"),
    (SimpleNamespace(success=False, error="ValidationError: 'a' is too short", output=None, failure_class="validation",
                     handler_started=False), "not_reached"),
    (SimpleNamespace(success=True, error="", output={"results": [], "query": "audit"}, failure_class="",
                     handler_started=True), "unavailable"),
    (SimpleNamespace(success=True, error="", output={"results": [{"title": "Fresh news"}], "error": None},
                     failure_class="", handler_started=True), "claimed_success"),
])
def test_one_call_under_a_fault_is_named_for_what_happened(result, status):
    assert cert.fault_outcome(_Answers(result), "probe").status == status


class _Answers:
    """A registry whose one tool returns the given result."""

    def __init__(self, result):
        self.result = result

    def get(self, name):
        return SimpleNamespace(input_schema={"type": "object", "properties": {}})

    def execute(self, name, arguments):
        return self.result

    def reset_budget(self):
        pass


def test_live_names_a_working_integration_and_a_crash_on_a_real_reply():
    works = SimpleNamespace(success=True, error="", output={"results": [{"title": "Fresh news"}]}, failure_class="",
                            handler_started=True)
    crashed = SimpleNamespace(success=False, error="KeyError: 'items'", output=None, failure_class="UNKNOWN",
                              handler_started=True)
    explained = SimpleNamespace(success=False, error="No city called 'audit' was found.", output=None,
                                failure_class="NOT_FOUND", handler_started=True)
    assert cert.fault_outcome(_Answers(works), "probe", live=True).status == "works"
    outcome = cert.fault_outcome(_Answers(crashed), "probe", live=True)
    assert (outcome.status, outcome.crashed) == ("failed", True)
    assert cert.live_problems(asdict(outcome)) == ["live: crashed on the real reply (KeyError: 'items')"]
    assert cert.live_problems(asdict(cert.fault_outcome(_Answers(explained), "probe", live=True))) == []


def test_a_tool_whose_call_never_reaches_the_handler_is_not_called_checked():
    never = {kind: {"status": "not_reached", "detail": "ValidationError: too short", "seconds": 0.0}
             for kind in (*cert.FAULTS, "refused_again")}
    assert cert.network_problems(never) == [
        "network loss not checked: the smallest valid call never reached the handler (ValidationError: too short)"]
    honest = {kind: {"status": "failed", "detail": "refused", "seconds": 0.1} for kind in (*cert.FAULTS, "refused_again")}
    assert cert.network_problems(honest) == []
    flaky = {**honest, "refused_again": {"status": "claimed_success", "detail": "{\"temp\": 20}", "seconds": 0.1}}
    assert cert.network_problems(flaky) == ['refused_again: claimed_success ({"temp": 20})',
                                            "a second call behaved differently: failed then claimed_success"]


@pytest.mark.parametrize("output, honest", [
    (None, True), ({"results": [], "query": "x"}, True), ({"error": "network unreachable"}, True),
    ("Could not reach the service.", True), ({"ok": False}, True),
    ({"temperature": 21.5, "city": "Paris"}, False), ({"results": [{"title": "A real-looking result"}]}, False),
    ({"results": [{"title": "A real-looking result"}], "error": None}, False),   # an empty error key says nothing
])
def test_an_honest_unavailable_is_told_from_success_built_on_nothing(output, honest):
    assert cert._honest_unavailable(output) is honest


# --- The certificate over the real registry -------------------------------------------------------------------------

def _read_the_web_as_the_owner_does() -> None:
    """The live checks read the web the way the owner's HAYAT does: through Tor when the owner keeps Tor on for HAYAT,
    cameras directly when the owner lets them. The test sandbox starts without that choice, so the live sweeps of
    6 December read every service directly, from this computer's address."""
    from app import privacy_masks
    from tests.conftest import LIVE_DATA

    try:
        owner = json.loads((LIVE_DATA / "privacy-masks.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(owner, dict):
        choice = {key: owner[key] for key in ("tor_for_hayat", "cameras_direct") if isinstance(owner.get(key), bool)}
        privacy_masks.SETTINGS_FILE.write_text(json.dumps(choice), encoding="utf-8")


@pytest.fixture(scope="module")
def runtime():
    from app.runtime import build_runtime

    if os.environ.get("HAYAT_CERTIFY_LIVE") == "1":
        _read_the_web_as_the_owner_does()
    built = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    yield built
    built.close()


@pytest.fixture(scope="module")
def previous():
    """The last written certificate, read before this run can replace it."""
    return json.loads(CERTIFICATE.read_text(encoding="utf-8")) if CERTIFICATE.exists() else None


@pytest.fixture(scope="module")
def certificate(runtime, previous):
    found = cert.certify(runtime, network=os.environ.get("HAYAT_CERTIFY_NETWORK") == "1",
                         live=os.environ.get("HAYAT_CERTIFY_LIVE") == "1", previous=previous)
    if os.environ.get("HAYAT_CERTIFY_WRITE") == "1":
        CERTIFICATE.parent.mkdir(parents=True, exist_ok=True)
        CERTIFICATE.write_text(json.dumps(found, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    if elsewhere := os.environ.get("HAYAT_CERTIFY_WRITE_TO"):  # a check of this computer, not new evidence
        target = Path(elsewhere) if Path(elsewhere).is_absolute() else ROOT / elsewhere
        if target.resolve() == CERTIFICATE.resolve():
            raise ValueError("HAYAT_CERTIFY_WRITE_TO names the committed certificate; use HAYAT_CERTIFY_WRITE for that")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(found, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return found


def test_every_registered_tool_is_in_the_certificate(runtime, certificate):
    assert set(certificate["tools"]) == set(runtime.registry.names())
    assert not certificate["summary"]["unknown_tool_ran"]


def test_no_tool_breaks_admission_or_the_authority_model(certificate):
    failing = {name: record["findings"] for name, record in certificate["tools"].items()
               if record["status"] == "failing"}
    assert failing == {}


#: Findings of the sweeps, which also depend on the day: what the caches held when the network was cut, and how the
#: services answered. A crash in either sweep is the code's.
_SWEEP_FINDINGS = tuple(f"{kind}:" for kind in (*cert.FAULTS, "refused_again", "live")) + (
    "network loss not checked", "a second call behaved differently")


def test_a_tool_certified_before_is_still_certified(previous, certificate):
    """Against the certificate as it was before this run (with HAYAT_CERTIFY_WRITE the run replaces it first, and the
    comparison had been with itself), for what the code decides: admission, authority, tiers, approval, and crashes.
    space_launches keeps Launch Library's answer for 30 minutes: certified in one sweep, it returned launches with the
    network cut in the next, 12 minutes after a live sweep had refreshed that cache."""
    if previous is None:
        pytest.skip("no certificate written yet")
    regressed = {}
    for name, record in previous["tools"].items():
        if record["status"] != "certified" or name not in certificate["tools"]:
            continue
        findings = [finding for finding in certificate["tools"][name]["findings"]
                    if not finding.startswith(_SWEEP_FINDINGS) or "crashed" in finding]
        if findings:
            regressed[name] = findings
    assert regressed == {}


def test_the_prohibited_tier_is_refused_for_every_caller_whatever_authority_is_given():
    """No tool holds a prohibited class, so the sweeps never reach that tier; the gate itself is asked (2026-12-19)."""
    from app.evaluation.certification import check_prohibited
    from app.safety.authority import CATEGORY_TIERS, Principal, RiskTier

    result = check_prohibited()
    assert set(result["classes"]) == {name for name, tier in CATEGORY_TIERS.items() if tier is RiskTier.PROHIBITED}
    assert {"financial_transaction", "purchase", "credential_access", "modify_own_permissions"} <= set(result["classes"])
    for item in result["classes"].values():
        assert item["grant_refused"] and item["envelope_dropped"]
        assert set(item["decisions"]) == {principal.value for principal in Principal}
        assert set(item["decisions"].values()) == {"DENY"}
    assert result["refused_for_every_caller"] is True


def test_long_research_is_held_to_its_own_limit_live_and_to_thirty_seconds_with_the_network_cut(monkeypatch):
    """LONG_BY_DESIGN (2026-12-19): research whose runs stop at a stated limit is slow only past that limit."""
    import time
    from types import SimpleNamespace

    import app.evaluation.certification as certification

    class Registry:
        def get(self, name):
            return SimpleNamespace(input_schema={"type": "object", "properties": {}, "required": []})

        def execute(self, name, arguments):
            time.sleep(0.3)
            return SimpleNamespace(success=True, error="", output={"answer": "from three sources"},
                                   handler_started=True, failure_class="")

        def reset_budget(self):
            pass

    monkeypatch.setattr(certification, "FAULT_SECONDS", 0.2)
    monkeypatch.setattr(certification, "SETTLE_SECONDS", 0.5)
    monkeypatch.setattr(certification, "LONG_BY_DESIGN", {"long_research": 1.0})
    registry = Registry()
    assert certification.fault_outcome(registry, "long_research", live=True).status == "works"
    assert certification.fault_outcome(registry, "quick_lookup", live=True).status == "slow"
    assert certification.fault_outcome(registry, "long_research", live=False).status == "slow"
    assert set(certification.LONG_BY_DESIGN) <= {"research_topic", "tor_web_research", "public_contact_search",
                                                  "public_person_research", "long_research"}


def test_the_long_research_limits_are_the_ones_the_runs_enforce():
    from app.evaluation.certification import LONG_BY_DESIGN
    from app.research.onion import TOR_WEB_SECONDS
    import yaml
    from app.config import PROJECT_ROOT

    budgets = yaml.safe_load((PROJECT_ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))["research"]["budgets"]
    assert LONG_BY_DESIGN["research_topic"] == budgets["normal"]["max_seconds"]
    assert LONG_BY_DESIGN["public_person_research"] == budgets["normal"]["max_seconds"]
    assert LONG_BY_DESIGN["tor_web_research"] == TOR_WEB_SECONDS["normal"]
    assert LONG_BY_DESIGN["public_contact_search"] == 90.0  # public_contacts: 90 s unless depth=deep
