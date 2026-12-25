"""Tests never change the owner's files or learn where this computer is, whoever writes the test.

Until December 2026 each leak was found after the fact and closed one store at a time (tests/conftest.py lists
them; the last ones were the window placement, the intelligence brief and the download log). This module enforces
the rule for every test instead:

* **Writes.** An audit hook (``sys.addaudithook``) sees every file the test process opens for writing, renames,
  replaces, removes, truncates, copies over or touches, and every SQLite file it opens. Under the owner's folders --
  data/, download/ and output/ in the project, and the Desktop, Documents, Downloads, Pictures, Videos and Music
  folders of the Windows account -- the call fails with PermissionError, and the attempt is recorded with the test
  that made it. data/work (scratch space) and data/benchmarks (evidence that live runs write on purpose) are allowed.
  A new folder is recorded but still made, so the code that wanted it can carry on.
* **Other programs.** A program a test starts writes past the hook, so data/, download/ and output/ are compared (size
  and modification time of every file) at the start and end of the run. A running HAYAT changes its own files, so
  while one is running the comparison is reported but does not fail the run.
* **Location.** Windows Location is never read: the device inspector gets a synthetic fix in open country
  (``SYNTHETIC_FIX``), any other program a test starts to read the location is refused, and the DNS lookup of the
  IP-location services fails before a request can leave the computer. A test that needs the real location runs with
  ``HAYAT_TEST_REAL_LOCATION=1``.

At the end of the run anything blocked, recorded or changed is printed and saved beside the test sandbox, and the run
fails. New folders are reported without failing the run (they are empty). On a CI server (``CI`` set) there is no
owner, and a fresh checkout makes folders and files a real installation already has: there the guard records but
neither blocks nor fails.
"""
from __future__ import annotations

import base64
import json
import os
import re
import socket
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote

PROJECT = Path(__file__).resolve().parents[1]
_THIS_FILE = os.path.normcase(os.path.abspath(__file__))
#: HAYAT's own code (the project folder also holds the bundled Python in runtime/ and the .venv).
_OWN_CODE = tuple(os.path.normcase(str(PROJECT / name)) + os.sep for name in ("app", "tests", "scripts"))
#: Folders whose files belong to the owner. The account folders are guarded against writes only: they are too large
#: to compare at the end of a run.
COMPARED = tuple(PROJECT / name for name in ("data", "download", "output"))
ACCOUNT_FOLDERS = tuple(Path.home() / name for name in ("Desktop", "Documents", "Downloads", "Pictures", "Videos",
                                                       "Music"))
#: Inside the owner's folders, the places tests may write.
ALLOWED = (PROJECT / "data" / "work", PROJECT / "data" / "benchmarks")
#: Services that answer "where is this internet address"; each also learns the address.
IP_LOCATION_HOSTS = ("ipwho.is", "ipapi.co", "ip-api.com", "ipinfo.io", "ipgeolocation.io", "freegeoip.app",
                     "geolocation-db.com", "extreme-ip-lookup.com", "geojs.io", "geoplugin.net", "ipdata.co",
                     "ipregistry.co", "db-ip.com", "bigdatacloud.net")
#: Words that only appear in a script reading Windows Location.
LOCATION_APIS = ("geocoordinatewatcher", "windows.devices.geolocation", "geolocator", "system.device.location")
#: What the device inspector reads instead of Windows Location: open country in the central US, nobody's address.
SYNTHETIC_FIX = {"started": True, "status": "Ready", "permission": "Granted", "unknown": False,
                 "latitude": 40.0012, "longitude": -99.9987, "accuracy_m": 30, "altitude_m": 0}

_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
#: Audit events that change a file, with the positions of the paths they change.
_CHANGES = {"os.rename": (0, 1), "os.remove": (0,), "os.rmdir": (0,), "shutil.rmtree": (0,), "os.truncate": (0,),
            "os.utime": (0,), "os.link": (1,), "os.symlink": (1,), "shutil.copyfile": (1,), "shutil.copytree": (1,),
            "shutil.move": (0, 1), "sqlite3.connect": (0,)}


def _norm(path: Any) -> str | None:
    try:
        text = os.fsdecode(path)
        if text.startswith("file:"):  # how SQLite is told to open one for reading: file:D:/… or, from Path.as_uri(), file:///D:/…
            text = re.sub(r"^/+(?=[A-Za-z]:)", "", unquote(text[5:].partition("?")[0]))
        return os.path.normcase(os.path.abspath(text))
    except (TypeError, ValueError):
        return None


def _within(path: str, folders: tuple[Path, ...]) -> bool:
    for folder in folders:
        root = os.path.normcase(os.path.abspath(folder))
        if path == root or path.startswith(root + os.sep):
            return True
    return False


def owners(path: Any) -> bool:
    """Whether a test may not change this path: it is in the owner's folders and not in an allowed one."""
    normal = _norm(path)
    if normal is None or normal.startswith(("\\\\.\\", "\\\\?\\pipe")):
        return False
    return _within(normal, COMPARED + ACCOUNT_FOLDERS) and not _within(normal, ALLOWED)


def writes(mode: Any, flags: Any) -> bool:
    """Whether an "open" audit event opens the file for writing (builtins.open passes a mode; os.open only flags)."""
    if isinstance(mode, str):
        return any(letter in mode for letter in "wax+")
    return isinstance(flags, int) and bool(flags & _WRITE_FLAGS)


def ip_location_host(host: Any) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")
    if not isinstance(host, str):
        return False
    host = host.lower().rstrip(".")
    return any(host == name or host.endswith("." + name) for name in IP_LOCATION_HOSTS)


def reads_location(arguments: Any) -> bool:
    """Whether a program's command line reads Windows Location (a PowerShell -EncodedCommand is decoded first)."""
    parts = [arguments] if isinstance(arguments, (str, bytes)) else list(arguments or [])
    texts = [os.fsdecode(part) if isinstance(part, (str, bytes, os.PathLike)) else str(part) for part in parts]
    for index, text in enumerate(texts[:-1]):
        if text.lower() in ("-encodedcommand", "-enc", "-e", "-ec"):
            try:
                texts.append(base64.b64decode(texts[index + 1]).decode("utf-16-le", "ignore"))
            except ValueError:
                pass
    joined = " ".join(texts).lower()
    return any(name in joined for name in LOCATION_APIS)


class Guard:
    """The audit hook and what it saw. One per test process (see ``install``)."""

    def __init__(self, real_location: bool = False, enforce: bool = True) -> None:
        self.real_location = real_location
        self.enforce = enforce
        self.events: list[dict[str, Any]] = []
        self.before: dict[str, tuple[int, int]] = {}

    def _record(self, kind: str, path: Any, blocked: bool) -> None:
        frames = [frame for frame in traceback.extract_stack()
                  if os.path.normcase(os.path.abspath(frame.filename)) != _THIS_FILE]  # the guard itself
        # The project's own frames (up to ten) and the call itself: the last six frames alone were all inside the
        # fetcher, and the 29 blocked lookups of a public build's run could not be traced to what asked for them.
        own = [frame for frame in frames if os.path.normcase(os.path.abspath(frame.filename)).startswith(_OWN_CODE)]
        shown = own[-10:] + ([frames[-1]] if frames and (not own or frames[-1] is not own[-1]) else [])
        self.events.append({
            "what": kind, "path": os.fsdecode(path) if isinstance(path, (str, bytes, os.PathLike)) else str(path),
            "blocked": blocked, "test": os.environ.get("PYTEST_CURRENT_TEST", "(outside a test)"),
            "where": [f"{Path(frame.filename).name}:{frame.lineno} {frame.name}" for frame in shown],
        })

    def _refuse(self, kind: str, path: Any, error: BaseException) -> None:
        self._record(kind, path, self.enforce)
        if self.enforce:
            raise error

    def __call__(self, event: str, arguments: tuple[Any, ...]) -> None:
        if event == "open":
            if len(arguments) >= 3 and writes(arguments[1], arguments[2]) and owners(arguments[0]):
                self._refuse("open for writing", arguments[0],
                             PermissionError(f"Tests may not write the owner's files: {os.fsdecode(arguments[0])}"))
        elif event == "os.mkdir":
            if arguments and owners(arguments[0]) and not os.path.isdir(os.fsdecode(arguments[0])):
                self._record("new folder", arguments[0], False)
        elif event in _CHANGES:
            for position in _CHANGES[event]:
                if position < len(arguments) and isinstance(arguments[position], (str, bytes, os.PathLike)) \
                        and owners(arguments[position]):
                    self._refuse(event, arguments[position],
                                 PermissionError(f"Tests may not change the owner's files ({event}): "
                                                 f"{os.fsdecode(arguments[position])}"))
        elif self.real_location:
            return
        elif event == "socket.getaddrinfo":
            if arguments and ip_location_host(arguments[0]):
                self._record("IP-location lookup", arguments[0], True)
                raise socket.gaierror(socket.EAI_NONAME, f"refused in tests: {arguments[0]} tells where this "
                                                         "computer is")
        elif event == "subprocess.Popen":
            if len(arguments) >= 2 and reads_location(arguments[1]):
                self._record("Windows Location read", "a program reading Windows Location", True)
                raise PermissionError("Tests never read where this computer is (HAYAT_TEST_REAL_LOCATION=1 allows it)")

    def failures(self) -> list[dict[str, Any]]:
        """What fails the run: blocked changes and location reads (a new folder is only reported)."""
        return [event for event in self.events if event["blocked"]]

    # -------------------------------------------------------------- comparison
    @staticmethod
    def snapshot() -> dict[str, tuple[int, int]]:
        """Size and modification time of every file in data/, download/ and output/ (allowed folders left out)."""
        files: dict[str, tuple[int, int]] = {}
        skip = {os.path.normcase(os.path.abspath(folder)) for folder in ALLOWED}
        for root in COMPARED:
            stack = [str(root)]
            while stack:
                folder = stack.pop()
                if os.path.normcase(os.path.abspath(folder)) in skip:
                    continue
                try:
                    with os.scandir(folder) as entries:
                        for entry in entries:
                            if entry.is_dir(follow_symlinks=False):
                                stack.append(entry.path)
                            else:
                                status = entry.stat(follow_symlinks=False)
                                files[os.path.relpath(entry.path, PROJECT)] = (status.st_size, status.st_mtime_ns)
                except OSError:
                    continue
        return files

    def changes(self) -> dict[str, list[str]]:
        after = self.snapshot()
        return {"added": sorted(set(after) - set(self.before)), "removed": sorted(set(self.before) - set(after)),
                "changed": sorted(name for name in set(after) & set(self.before) if after[name] != self.before[name])}


def hayat_running() -> bool:
    """Whether a HAYAT window is open now (its marker names a live process other than this one)."""
    try:
        marker = json.loads((PROJECT / "data" / "runtime-alive.json").read_text(encoding="utf-8"))
        pid = marker.get("pid")
        if not isinstance(pid, int) or pid == os.getpid():
            return False
        import psutil

        return psutil.pid_exists(pid)
    except Exception:
        return False


def install() -> Guard:
    """The process's guard, added once however many times conftest is imported."""
    guard = getattr(sys, "_hayat_owner_guard", None)
    if guard is None:
        guard = Guard(real_location=os.environ.get("HAYAT_TEST_REAL_LOCATION") == "1",
                      enforce=os.environ.get("CI", "").strip().lower() not in ("1", "true", "yes"))
        guard.before = guard.snapshot()
        sys.addaudithook(guard)
        sys._hayat_owner_guard = guard
    return guard


def synthetic_device_location(guard: Guard) -> None:
    """The device inspector's default PowerShell runner answers the location script with ``SYNTHETIC_FIX``.

    Tests that pass their own runner keep it; the device list and everything else still run for real."""
    if guard.real_location:
        return
    try:
        from app.tools import devices
    except Exception:  # an environment without the device module's dependencies
        return
    real_init = devices.DeviceInspector.__init__
    if getattr(real_init, "synthetic", False):
        return
    real_run = devices._powershell

    def synthetic_run(script: str, timeout: float) -> str:
        if reads_location(script):
            return json.dumps({**SYNTHETIC_FIX, "timestamp": datetime.now(UTC).isoformat()})
        return real_run(script, timeout)

    def __init__(self, get_json=None, run=real_run, places=None):
        real_init(self, get_json, synthetic_run if run is real_run else run, places)

    __init__.synthetic = True
    devices.DeviceInspector.__init__ = __init__


def report(guard: Guard, folder: Path) -> tuple[str, bool] | None:
    """(what the run did to the owner's things, whether that fails the run), saved in ``folder``; None if nothing."""
    changes = guard.changes()
    running = hayat_running()
    if not guard.events and not any(changes.values()):
        return None
    fail = guard.enforce and bool(guard.failures() or (any(changes.values()) and not running))
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "owner-isolation-report.json"
    path.write_text(json.dumps({"events": guard.events, "folder_changes": changes, "hayat_running": running,
                                "enforced": guard.enforce}, indent=2), encoding="utf-8")
    lines = [f"{event['what']}: {event['path']} ({'blocked' if event['blocked'] else 'recorded'}) in {event['test']}"
             for event in guard.events[:20]]
    for kind in ("added", "changed", "removed"):
        lines += [f"{kind}: {name}" for name in changes[kind][:20]]
    if running and any(changes.values()):
        lines.append("HAYAT is running, so these folder changes may be its own; they do not fail the run.")
    return "\n".join(lines) + f"\nFull report: {path}", fail
