"""tests/owner_isolation.py: no test writes the owner's folders or learns where this computer is."""
from __future__ import annotations

import base64
import os
import socket
import sys

import pytest

isolation = sys.modules["hayat_owner_isolation"]  # loaded once by tests/conftest.py
PROJECT = isolation.PROJECT
OWNER_FILE = str(PROJECT / "data" / "memory" / "owner-notes.json")


def test_a_write_into_the_owners_folders_is_refused_and_recorded():
    guard = isolation.Guard()
    with pytest.raises(PermissionError, match="owner's files"):
        guard("open", (OWNER_FILE, "w", 0))
    with pytest.raises(PermissionError):
        guard("open", (OWNER_FILE, None, os.O_WRONLY | os.O_CREAT))  # os.open passes flags, not a mode
    with pytest.raises(PermissionError):
        guard("open", (str(PROJECT / "download" / "videos" / "x.mp4"), "ab", 0))
    with pytest.raises(PermissionError):
        guard("open", (str(isolation.Path.home() / "Documents" / "report.docx"), "wb", 0))
    assert [event["blocked"] for event in guard.failures()] == [True] * 4
    assert guard.failures()[0]["path"] == OWNER_FILE and "test_owner_isolation" in guard.failures()[0]["test"]
    # Where it came from names the project's own code, not only the last library frames before the call.
    where = guard.failures()[0]["where"]
    assert any(step.startswith("test_owner_isolation.py:") for step in where) and len(where) <= 11


def test_reading_scratch_space_evidence_and_other_folders_are_left_alone():
    guard = isolation.Guard()
    guard("open", (OWNER_FILE, "r", 0))
    guard("open", (OWNER_FILE, "rb", os.O_RDONLY))
    guard("open", (str(PROJECT / "data" / "work" / "scratch.txt"), "w", 0))
    guard("open", (str(PROJECT / "data" / "benchmarks" / "claim_bait" / "1" / "answers.jsonl"), "a", 0))
    guard("open", (str(PROJECT / ".test-runs" / "bt-x" / "out.txt"), "w", 0))
    guard("open", (3, "w", 0))  # an already-open file descriptor
    guard("open", (str(PROJECT / "app" / "x.py"), "w", 0))
    assert guard.events == []


@pytest.mark.parametrize("event, arguments", [
    ("os.rename", ("D:/elsewhere/a.tmp", OWNER_FILE, -1, -1)),      # moved into the owner's folder
    ("os.rename", (OWNER_FILE, "D:/elsewhere/a.json", -1, -1)),     # moved out of it
    ("os.remove", (OWNER_FILE, -1)),
    ("shutil.rmtree", (str(PROJECT / "data" / "memory"), -1)),
    ("os.utime", (OWNER_FILE, None, None, -1)),                     # touching changes the time
    ("os.truncate", (OWNER_FILE, 0)),
    ("shutil.copyfile", ("D:/elsewhere/a.json", OWNER_FILE)),
    ("sqlite3.connect", (str(PROJECT / "data" / "memory" / "agent.db"),)),
    ("sqlite3.connect", (f"file:{(PROJECT / 'data' / 'memory' / 'agent.db').as_posix()}?mode=ro",)),
    ("sqlite3.connect", ((PROJECT / "data" / "memory" / "agent.db").as_uri() + "?mode=ro",)),   # file:///D:/…: reading leaves journal files, too
])
def test_every_kind_of_change_is_refused(event, arguments):
    guard = isolation.Guard()
    with pytest.raises(PermissionError, match="owner's files"):
        guard(event, arguments)
    assert guard.failures()[0]["what"] == event


def test_a_new_folder_is_reported_but_made_and_does_not_fail_the_run():
    guard = isolation.Guard()
    guard("os.mkdir", (str(PROJECT / "data" / "a-folder-no-one-made"), 0o777, -1))
    guard("os.mkdir", (str(PROJECT / "data"), 0o777, -1))  # already there: nothing to report
    assert [event["what"] for event in guard.events] == ["new folder"] and guard.failures() == []


def test_on_a_ci_server_the_guard_records_without_blocking():
    guard = isolation.Guard(enforce=False)
    guard("open", (OWNER_FILE, "w", 0))
    assert guard.events[0]["blocked"] is False and guard.failures() == []


@pytest.mark.parametrize("host", ["ipwho.is", "IPAPI.CO", "pro.ip-api.com", b"ipinfo.io", "ipwho.is."])
def test_ip_location_services_are_refused_at_their_dns_lookup(host):
    guard = isolation.Guard()
    with pytest.raises(socket.gaierror):
        guard("socket.getaddrinfo", (host, 443, 0, 0, 0))
    assert guard.failures()[0]["what"] == "IP-location lookup"


def test_other_hosts_and_an_opted_in_run_are_not_refused():
    guard = isolation.Guard()
    for host in ("example.com", "notipwho.is", "api.weather.gov", None):
        guard("socket.getaddrinfo", (host, 443, 0, 0, 0))
    isolation.Guard(real_location=True)("socket.getaddrinfo", ("ipwho.is", 443, 0, 0, 0))
    assert guard.events == []


def test_a_program_reading_windows_location_is_refused_even_when_encoded():
    from app.tools import devices

    guard = isolation.Guard()
    script = devices._LOCATION_SCRIPT.replace("__WAIT__", "5")
    with pytest.raises(PermissionError, match="where this computer is"):
        guard("subprocess.Popen", ("powershell.exe", ["powershell.exe", "-Command", script], None, None))
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()
    with pytest.raises(PermissionError):
        guard("subprocess.Popen", ("powershell.exe", ["powershell.exe", "-EncodedCommand", encoded], None, None))
    with pytest.raises(PermissionError):
        guard("subprocess.Popen", (None, "powershell -c [Windows.Devices.Geolocation.Geolocator]::new()", None, None))
    guard("subprocess.Popen", ("powershell.exe", ["powershell.exe", "-Command", devices._PNP_SCRIPT], None, None))
    assert len(guard.failures()) == 3


def test_the_device_inspector_reads_the_synthetic_fix_not_windows_location():
    from app.tools.devices import DeviceInspector

    class Places:
        def nearest(self, latitude, longitude):
            return {"label": "Synthetic Plains", "latitude": latitude, "longitude": longitude}

        def available(self):
            return True

    found = DeviceInspector(places=Places()).device_location(wait_seconds=2, allow_network=False)
    if os.name != "nt":
        pytest.skip("the location service is read only on Windows")
    assert found["method"] == "windows_location_service"
    assert (found["latitude"], found["longitude"]) == (isolation.SYNTHETIC_FIX["latitude"],
                                                       isolation.SYNTHETIC_FIX["longitude"])
    assert found["place"]["label"] == "Synthetic Plains"
    # A test that brings its own runner still gets what its runner says.
    own = DeviceInspector(run=lambda script, timeout: '{"status": "Ready", "latitude": 1.5, "longitude": 2.5}',
                          places=Places()).device_location(wait_seconds=2, allow_network=False)
    assert (own["latitude"], own["longitude"]) == (1.5, 2.5)


def test_the_installed_guard_really_stops_a_write():
    guard = sys._hayat_owner_guard
    if not guard.enforce:
        pytest.skip("on a CI server the guard records without blocking")
    probe = PROJECT / "data" / "owner-isolation-probe.txt"
    count = len(guard.events)
    try:
        with pytest.raises(PermissionError, match="owner's files"):
            probe.write_text("x", encoding="utf-8")
        assert not probe.exists()
        assert guard.events[count]["path"] == str(probe) and guard.events[count]["blocked"] is True
    finally:
        del guard.events[count:]  # this test's own attempt must not fail the run


def test_the_report_fails_the_run_for_blocked_changes_and_changed_files(tmp_path, monkeypatch):
    monkeypatch.setattr(isolation, "hayat_running", lambda: False)
    clean = isolation.Guard()
    clean.before = {"data/a.json": (1, 1)}
    clean.snapshot = lambda: {"data/a.json": (1, 1)}
    assert isolation.report(clean, tmp_path) is None

    changed = isolation.Guard()
    changed.before = {"data/a.json": (1, 1), "data/gone.txt": (2, 2)}
    changed.snapshot = lambda: {"data/a.json": (1, 5), "data/new.txt": (3, 3)}
    summary, fail = isolation.report(changed, tmp_path)
    assert fail and "changed: data/a.json" in summary and "added: data/new.txt" in summary
    assert "removed: data/gone.txt" in summary and (tmp_path / "owner-isolation-report.json").exists()

    monkeypatch.setattr(isolation, "hayat_running", lambda: True)
    summary, fail = isolation.report(changed, tmp_path)
    assert not fail and "HAYAT is running" in summary  # its own changes are not the tests'

    folder_only = isolation.Guard()
    folder_only.snapshot = lambda: {}
    folder_only("os.mkdir", (str(PROJECT / "data" / "a-folder-no-one-made"), 0o777, -1))
    summary, fail = isolation.report(folder_only, tmp_path)
    assert not fail and "new folder" in summary


@pytest.mark.skipif(any(os.environ.get(name) == "1" for name in ("HAYAT_LIVE", "HAYAT_CERTIFY_LIVE")), reason="live checks may reach it")
def test_no_test_reaches_the_model_service_of_this_computer():
    """The memory modes unload every model they find; run beside a real HAYAT, a test cut its brain off in the middle of a word (2026-12-29)."""
    import socket

    for port in (11434, 11435):
        with pytest.raises(ConnectionRefusedError, match="Tests may not reach"):
            socket.create_connection(("127.0.0.1", port), timeout=2)
    with socket.create_server(("127.0.0.1", 0)) as server, socket.create_connection(server.getsockname(), timeout=2):
        pass                                                         # a test's own server is reached as before
