"""Shared test fixtures.

One Tk interpreter for the whole session. Creating a fresh ``tk.Tk()`` in each
GUI test module, after the previous module destroyed its own, occasionally
failed to start on Windows; the module's fixture then skipped every test in
it as "Tk needs a display", so a run could report green with tests silently
not run. Modules now open a ``Toplevel`` on this one interpreter instead.
"""
from __future__ import annotations

import os
import re
import sqlite3
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

import pytest

# ------------------------------------------------------------ the owner's data
#
# Every store HAYAT remembers with -- chat memory, knowledge, authority, the
# event log the 4D brain is drawn from, tool reliability -- is a SQLite file
# under data/, opened through sqlite3.connect, and most default to that live
# folder. Tests that built the full runtime were writing into it: each full
# run left 8 fake chat turns in the owner's memory, ~180 authority audit rows
# and ~300 events. From here on, a test that opens a database under the live
# data/ folder gets a throwaway one in its place; the owner's files are never
# opened. data/work is excluded: it is scratch space, and older runs used it
# as their pytest base directory.
LIVE_DATA = (Path(__file__).resolve().parents[1] / "data").resolve()
# Shared through the environment: this module can be imported twice (as
# "conftest" by pytest and "tests.conftest" by helpers), and both must agree.
SANDBOX = Path(os.environ.setdefault("HAYAT_TEST_SANDBOX", tempfile.mkdtemp(prefix="hayat-test-data-")))
# Prompt priming (app/models/prompt_cache.py) sends background requests to the model server; unit tests use fake
# servers, so it is on only for live runs against the real brain.
os.environ.setdefault("HAYAT_PROMPT_PRIMING", "1" if os.environ.get("HAYAT_LIVE") == "1" else "0")


# ------------------------------------------------ the owner's folders and location
#
# Everything below moves one store at a time to the sandbox, which covers only the stores someone thought of. The
# guard in tests/owner_isolation.py covers the rest, for every test: nothing in the test process can write the owner's
# folders, read Windows Location or ask an IP-location service, and the run fails if anything tries or if the
# owner's folders changed (2026-12-06, after the first certification sweeps used this computer's real position).
def _owner_isolation():
    module = sys.modules.get("hayat_owner_isolation")
    if module is None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("hayat_owner_isolation",
                                                      Path(__file__).with_name("owner_isolation.py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules["hayat_owner_isolation"] = module
        spec.loader.exec_module(module)
    return module


owner_isolation = _owner_isolation()
OWNER_GUARD = owner_isolation.install()


# ------------------------------------------------------------- the owner's keys
#
# The owner's developer keys (traffic cameras, market data) live in the project's .env (app/keys.py), and
# app.config.load_environment() -- run on every settings read -- copied them into the test process. From the first
# test that read a setting, every later test saw the cameras networks the owner had connected: two camera tests that
# expect no keyed network failed (2026-11-28, after the owner added a 511 Alberta key), and a test with a real
# fetcher could have sent a real key to its provider. Unit tests never see the owner's keys; a test that needs one
# sets it with monkeypatch.setenv. Live runs (HAYAT_LIVE=1) still read them.
# The job APIs look into the .env themselves (app/keys.py read_env): after the owner had added keys for two of them, a
# job test asked those too (2026-12-24). The tests' .env is one in the sandbox, for reading and for writing.
def _keep_owner_keys_out() -> None:
    if os.environ.get("HAYAT_LIVE") == "1":
        return
    for name in [name for name in os.environ if name.startswith("HAYAT_KEY_")]:
        del os.environ[name]
    try:
        import app.config as config
        import app.keys as keys
        from dotenv import dotenv_values
    except Exception:  # an environment without the settings module's dependencies
        return
    keys.ENV_PATH = SANDBOX / "project" / ".env"

    def load_environment() -> None:
        """The project's .env without its HAYAT_KEY_* lines, never replacing what is already set."""
        for name, value in dotenv_values(config.PROJECT_ROOT / ".env").items():
            if value is not None and not name.startswith("HAYAT_KEY_") and name not in os.environ:
                os.environ[name] = value

    config.load_environment = load_environment


_keep_owner_keys_out()
_real_connect = getattr(sqlite3.connect, "real_connect", sqlite3.connect)


def sandboxed(database):
    """Where a test's database really lives: a live data/ path moves to the sandbox."""
    if not isinstance(database, (str, Path)):
        return database
    text = str(database)
    if text == ":memory:" or text.startswith("file::memory:"):
        return database
    uri = text.startswith("file:")
    location, _, query = text[5:].partition("?") if uri else (text, "", "")
    if uri:  # Path.as_uri() writes file:///D:/My%20files/…: in that form a window test opened the owner's tool record, for reading (2026-12-24)
        location = re.sub(r"^/+(?=[A-Za-z]:)", "", unquote(location))
    try:
        path = Path(location).resolve()
        relative = path.relative_to(LIVE_DATA)
    except (OSError, ValueError):
        return database
    if relative.parts[:1] == ("work",):
        return database
    target = SANDBOX / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if not uri:
        return str(target)
    return f"file:{target.as_posix()}" + (f"?{query}" if query else "")


def _guarded_connect(database, *args, **kwargs):
    return _real_connect(sandboxed(database), *args, **kwargs)


_guarded_connect.real_connect = _real_connect
sqlite3.connect = _guarded_connect


def _sandbox_the_skills_record() -> None:
    """The skills record (app/skills/provenance.py) is a JSON file and a folder, not a database, so the guard above did
    not move it: the first runtime a test built after it existed wrote data/skills/manifest.json and versions/ into the
    owner's folder (2026-12-05). The record moves to the sandbox like a database; shipped skills are still read from
    data/skills."""
    try:
        from app.skills import provenance
    except Exception:  # an environment without the skills module's dependencies
        return
    real_init = provenance.SkillLedger.__init__
    if getattr(real_init, "sandboxed", False):
        return

    def __init__(self, directory):
        real_init(self, sandboxed(Path(directory)))

    __init__.sandboxed = True
    provenance.SkillLedger.__init__ = __init__


_sandbox_the_skills_record()


def _sandbox_the_transfer_log() -> None:
    """The download log (app/transfers.py) is a JSON-lines file, so the guard above did not move it either: every
    runtime a test built pointed it at data/logs/transfers.jsonl, and each full run added its fake model pulls and
    test downloads to the owner's download history (2026-12-06: twelve test runs' rows in one day). It moves to the
    sandbox like a database."""
    try:
        from app import transfers
    except Exception:  # an environment without the transfer module's dependencies
        return
    real_use_file = transfers.use_file
    if getattr(real_use_file, "sandboxed", False):
        return

    def use_file(path):
        real_use_file(sandboxed(Path(path)))

    use_file.sandboxed = True
    transfers.use_file = use_file


_sandbox_the_transfer_log()


def _sandbox_the_tool_vectors() -> None:
    """The tool-meaning cache (app/tools/relevance.py) is a JSON file beside the memory folder, so the guard above did
    not move it: a live run in a checkout without it, or after the tools changed, wrote data/embeddings/tool-vectors.json
    (blocked by the owner-isolation check, 2026-12-08). It moves to the sandbox like a database, starting from a copy
    of the existing cache when there is one, so a run does not embed every tool again."""
    import shutil

    try:
        from app.tools import relevance
    except Exception:  # an environment without the relevance module's dependencies
        return
    real_use = relevance.use_embeddings
    if getattr(real_use, "sandboxed", False):
        return

    def use_embeddings(provider, cache=None):
        if cache is not None:
            target = Path(sandboxed(Path(cache)))
            if target != Path(cache) and Path(cache).is_file() and not target.exists():
                shutil.copyfile(cache, target)
            cache = target
        return real_use(provider, cache)

    use_embeddings.sandboxed = True
    relevance.use_embeddings = use_embeddings


_sandbox_the_tool_vectors()


def _sandbox_the_intelligence_store() -> None:
    """The intelligence database moved with the guard above, but not what is kept beside it: the brief the monitor
    rewrites after each refresh (intelligence/latest-brief.md), camera previews and checks, the explore cache and the
    airports table. tests/test_intelligence_runtime.py refreshes the feeds from a stand-in fetcher, and every full run
    replaced the owner's brief with its fixtures ("Provider test flood", found 2026-12-06). The store moves to the
    sandbox like a database, and everything beside it goes with it."""
    try:
        from app.intelligence import store
    except Exception:  # an environment without the intelligence module's dependencies
        return
    real_init = store.IntelligenceStore.__init__
    if getattr(real_init, "sandboxed", False):
        return

    def __init__(self, path):
        real_init(self, sandboxed(Path(path)))

    __init__.sandboxed = True
    store.IntelligenceStore.__init__ = __init__


_sandbox_the_intelligence_store()


def _sandbox_the_country_figures() -> None:
    """The World Bank's series are kept for a while in data/cache (app/country_figures.py). A test that asks for one keeps it in the sandbox
    (blocked by the owner-isolation check, 2026-12-24)."""
    from pathlib import Path

    from app.country_figures import CountryFigures

    real_init = CountryFigures.__init__
    if getattr(real_init, "sandboxed", False):
        return

    def __init__(self, fetcher, today=None, folder=None):
        real_init(self, fetcher, today, Path(sandboxed(Path(folder))) if folder is not None else None)

    __init__.sandboxed = True
    CountryFigures.__init__ = __init__


_sandbox_the_country_figures()


def _sandbox_the_server_log() -> None:
    """The model server's log (app/launcher.py) is opened by whatever starts HAYAT's Ollama, the desktop boot and the
    supervisor's restarts included since 2026-12-08. A test that drives a start writes it in the sandbox, never in the
    owner's data/logs/ollama-hayat.log."""
    try:
        from app import launcher
    except Exception:  # an environment without the launcher's dependencies
        return
    real_path = launcher.server_log_path
    if getattr(real_path, "sandboxed", False):
        return

    def server_log_path(root=launcher.ROOT):
        return Path(sandboxed(real_path(root)))

    server_log_path.sandboxed = True
    launcher.server_log_path = server_log_path


_sandbox_the_server_log()


def _sandbox_the_tor_state() -> None:
    """Tor's state folder (its log, torrc and directory cache, data/tor) moves to the sandbox too. A Tor started by a
    test runtime used the owner's: the first certification sweeps of 6 December replaced the owner's Tor log and state,
    and in the next run the guard refused, twelve times, the removal of the owner's tor.log. A Tor mask given its own
    state folder keeps it."""
    try:
        from app import privacy_masks
    except Exception:  # an environment without the privacy masks' dependencies
        return
    real_init = privacy_masks.TorMask.__init__
    if getattr(real_init, "sandboxed", False):
        return

    def __init__(self, folder=None, state=None, **kwargs):
        default = privacy_masks._ROOT / "data" / "tor"
        real_init(self, folder, sandboxed(Path(state if state is not None else default)), **kwargs)

    __init__.sandboxed = True
    privacy_masks.TorMask.__init__ = __init__


_sandbox_the_tor_state()
owner_isolation.synthetic_device_location(OWNER_GUARD)


@pytest.fixture(autouse=True, scope="session")
def owner_folders_and_location_stay_untouched():
    """Defined before the other session fixtures, so it is torn down last: the comparison sees everything."""
    yield
    outcome = owner_isolation.report(OWNER_GUARD, SANDBOX)
    if outcome:
        summary, fail = outcome
        assert not fail, "The test run reached the owner's files or this computer's location:\n" + summary
        import warnings

        warnings.warn("Owner isolation, reported without failing:\n" + summary, stacklevel=1)


@pytest.fixture(autouse=True)
def no_builtin_oauth_apps(monkeypatch):
    """Tests see no built-in app registrations, whatever the maintainer puts in config/oauth_apps.yaml or the
    owner keeps in data/integrations/oauth-apps.json; a test that needs them sets manager._builtin_apps."""
    try:
        import app.accounts as accounts
    except Exception:  # an environment without the accounts module's dependencies
        return
    monkeypatch.setattr(accounts, "builtin_apps", lambda path=None: {})


@pytest.fixture(autouse=True, scope="session")
def owner_account_records_stay_untouched():
    """The sandbox above redirects databases only. data/integrations/accounts.json is JSON, and a test fixture once
    left a fake "Bluesky connected" record in the owner's copy: the Accounts window then showed a connection with
    no sign-in behind it. Any test that changes the owner's file fails the run.

    The records file is now redirected as well. Its path comes from the memory database's (runtime.py), which names
    the live folder even though the database itself is opened in the sandbox: a GUI test that opened the Accounts
    window checked the owner's Google sign-in against the sandbox's empty credential store, found it "missing" and
    wrote the account as disconnected into the owner's file (2026-11-22)."""
    path = LIVE_DATA / "integrations" / "accounts.json"
    before = path.read_bytes() if path.exists() else None
    original = None
    try:
        import app.accounts as accounts

        original = accounts.AccountManager.__init__

        def redirected(self, broker, records_path, *args, **kwargs):
            if isinstance(records_path, (str, Path)):
                records_path = Path(sandboxed(records_path))
            original(self, broker, records_path, *args, **kwargs)

        accounts.AccountManager.__init__ = redirected
    except Exception:  # an environment without the accounts module's dependencies
        original = None
    yield
    if original is not None:
        accounts.AccountManager.__init__ = original
    after = path.read_bytes() if path.exists() else None
    assert after == before, "a test changed the owner's data/integrations/accounts.json; give it a tmp_path"


@pytest.fixture(autouse=True, scope="session")
def owner_voice_records_stay_untouched():
    paths = [LIVE_DATA / "memory" / name for name in ("voiceprints.json", "voice-preferences.json",
                                                      "pronunciations.json")]
    before = {path: path.read_bytes() if path.exists() else None for path in paths}
    yield
    for path in paths:
        assert (path.read_bytes() if path.exists() else None) == before[path], f"a test changed the owner's {path.name}"


@pytest.fixture(autouse=True)
def location_fix_does_not_leak_between_tests():
    """The location guard keeps the latest fix in memory (app/location_privacy.SHIELD). A test that reads a
    stand-in location must not leave it behind to round or hold another test's coordinates."""
    yield
    from app.location_privacy import SHIELD

    SHIELD.forget_fix()
    SHIELD._allow_until = 0.0
    SHIELD.events.clear()
    from app.privacy_masks import ROUTE

    ROUTE.set(None)  # a test that switched the Tor mask on must not route the next test's fetchers through it


@pytest.fixture(scope="session", autouse=True)
def owner_files_stay_untouched():
    """The few owner-visible files that are not databases, moved to the sandbox too.

    The two real-engine image tests had left 616 entries in the owner's
    gallery manifest ("a red square", "a single green leaf"), each pointing
    at a picture since deleted. Model and engine folders are left alone:
    those tests read the real installed model on purpose.
    """
    patch = pytest.MonkeyPatch()
    # Database redirection does not change MemoryDatabase.path. Voice JSON
    # files derived from that path otherwise still land in the owner's data,
    # and a synthetic room test can replace the real enrolled voice.
    from app.voice.expression import Pronunciations
    from app.voice.speakers import VoicePrints
    from app.voice.preferences import VoicePreferences
    for cls in (VoicePrints, VoicePreferences, Pronunciations):
        original_init = cls.__init__

        def redirected_init(self, path, *args, _init=original_init, **kwargs):
            return _init(self, sandboxed(path) if path is not None else None, *args, **kwargs)

        patch.setattr(cls, "__init__", redirected_init)
    from app.perception import faces
    patch.setattr(faces, 'GALLERY_PATH', SANDBOX / 'faces' / 'gallery.json')
    original_face_gallery = faces.FaceGallery.__init__
    def _sandboxed_face_gallery(self, path=None, *args, **kwargs):
        requested = Path(path if path is not None else faces.GALLERY_PATH)
        resolved = requested.resolve()
        live = resolved == LIVE_DATA or LIVE_DATA in resolved.parents
        target = SANDBOX / resolved.relative_to(LIVE_DATA) if live else requested if path is not None else None
        original_face_gallery(self, target, *args, **kwargs)
    patch.setattr(faces.FaceGallery, '__init__', _sandboxed_face_gallery)
    from app import privacy_masks
    patch.setattr(privacy_masks, "SETTINGS_FILE", SANDBOX / "privacy-masks.json")
    from app.research import access_routes
    patch.setattr(access_routes, "SETTINGS_FILE", SANDBOX / "research-access.json")
    from app.recovery import CrashRecovery
    patch.setattr(CrashRecovery, "MARKER", SANDBOX / "runtime-alive.json")
    try:
        from app.models import diffusion

        patch.setattr(diffusion, "IMAGE_ROOT", SANDBOX / "artifacts" / "images")
        patch.setattr(diffusion, "IMAGE_MANIFEST", SANDBOX / "artifacts" / "images" / "manifest.jsonl")
        patch.setattr(diffusion, "VIDEO_ROOT", SANDBOX / "artifacts" / "videos")
        from app import charts

        patch.setattr(charts, "ROOT", SANDBOX / "artifacts" / "charts")
    except Exception:
        pass
    # Nothing a test says may open a program, a page of Windows' settings, a site or a file on the owner's screen: a sentence
    # that had taken another way opened the real settings during a full run (found 2026-12-22).
    from app.windows import find_files, open_by_name

    def on_the_real_computer(*what):
        raise AssertionError(f"A test tried to open {what[0]!r} on the real computer: give the tool a stand-in (see tests/test_open_by_name.py).")

    import webbrowser

    for module, names in ((open_by_name, ("_start_program", "_open_settings", "_start_browser")), (find_files, ("_open_document", "_show_in_explorer")), (webbrowser, ("open",))):
        for name in names:
            patch.setattr(module, name, on_the_real_computer)
    # Nor may a test change the owner's volume or lock their computer, and what it reads of either is made up (tests/test_computer_basics.py
    # gives its own stand-ins).
    from app.windows import computer_basics

    def sample_sound(level=None, muted=None):
        if level is not None or muted is not None:
            raise AssertionError("A test tried to change the real volume: give app.windows.computer_basics._sound a stand-in.")
        return {"level": 40, "muted": False, "device": "Speakers (sample)"}

    def real_lock():
        raise AssertionError("A test tried to lock the real computer: give app.windows.computer_basics._lock a stand-in.")

    patch.setattr(computer_basics, "_sound", sample_sound)
    patch.setattr(computer_basics, "_lock", real_lock)
    patch.setattr(computer_basics, "_locked", lambda: False)
    patch.setattr(computer_basics, "_wear", lambda: {"holds_wh": 45.0, "held_when_new_wh": 50.0})
    patch.setattr(computer_basics, "_power", lambda: {"battery": True, "percent": 80, "plugged_in": True, "charging": False, "saver": False, "minutes_left": None})
    try:
        from app import projects

        original = projects.ProjectManager.__init__
        patch.setattr(projects.ProjectManager, "__init__",
                      lambda self, path=None: original(self, path or SANDBOX / "memory" / "projects.json"))
    except Exception:
        pass
    try:
        from app import gui

        patch.setattr(gui.HayatGUI, "_workspace_file", property(lambda self: SANDBOX / "workspace.json"))
        patch.setattr(gui.HayatGUI, "_panels_file", property(lambda self: SANDBOX / "gui-panels.json"))
        # The owner's theme and window placement: tests/test_gui_security.py closes a window it placed at
        # 1100x800+20+20, and every full run saved that as where HAYAT opens (found 2026-12-06).
        patch.setattr(gui.HayatGUI, "_appearance_file", property(lambda self: SANDBOX / "appearance.json"))
    except Exception:
        pass
    try:
        from app.voice import manager as voice

        # Only the voice log is built from PROJECT_ROOT in that module.
        patch.setattr(voice, "PROJECT_ROOT", SANDBOX / "project")
    except Exception:
        pass
    try:
        from app import logging as task_logging

        # Task logs: likewise the module's only use of PROJECT_ROOT.
        patch.setattr(task_logging, "PROJECT_ROOT", SANDBOX / "project")
    except Exception:
        pass
    try:
        from app.safety import confirmations

        # The confirmed-actions audit log is a JSONL file beside the memory
        # database; a test that proposes an action must not write into it.
        from app.config import PROJECT_ROOT as _ROOT

        original_gate = confirmations.ConfirmationGate.__init__

        def _sandboxed_gate(self, log_path=None):
            live = log_path is not None and (_ROOT / "data") in Path(log_path).resolve().parents
            original_gate(self, SANDBOX / "memory" / "confirmed-actions.jsonl" if live else log_path)
        patch.setattr(confirmations.ConfirmationGate, "__init__", _sandboxed_gate)
    except Exception:
        pass
    try:
        from app.jobs import center as job_center

        # The job profile (the owner's CV reading) and application packets are files, not databases.
        original_center = job_center.JobCenter.__init__

        def _sandboxed_center(self, folder, *args, **kwargs):
            live = (LIVE_DATA in Path(folder).resolve().parents) or Path(folder).resolve() == LIVE_DATA
            original_center(self, SANDBOX / "jobs" if live else folder, *args, **kwargs)
        patch.setattr(job_center.JobCenter, "__init__", _sandboxed_center)
    except Exception:
        pass
    try:
        from app import networking

        # Networking records are account-encrypted files rather than SQLite;
        # sqlite's live-data redirect cannot protect the owner's address book.
        original_networking = networking.NetworkingBook.__init__

        def _sandboxed_networking(self, directory, *args, **kwargs):
            resolved = Path(directory).resolve()
            live = resolved == LIVE_DATA or LIVE_DATA in resolved.parents
            target = SANDBOX / resolved.relative_to(LIVE_DATA) if live else directory
            original_networking(self, target, *args, **kwargs)
        patch.setattr(networking.NetworkingBook, "__init__", _sandboxed_networking)
    except Exception:
        pass
    try:
        from app.research import record_vault

        # The authorized-record vault is one encrypted file beside the memory database. A GUI test's save and
        # delete rewrote the owner's data/memory/authorized-research/records.dpapi on every run (2026-10-24).
        original_vault = record_vault.RecordVault.__init__

        def _sandboxed_vault(self, directory, *args, **kwargs):
            resolved = Path(directory).resolve()
            live = resolved == LIVE_DATA or LIVE_DATA in resolved.parents
            original_vault(self, SANDBOX / resolved.relative_to(LIVE_DATA) if live else directory, *args, **kwargs)
        patch.setattr(record_vault.RecordVault, "__init__", _sandboxed_vault)
    except Exception:
        pass
    try:
        from app import csi

        # Wi-Fi CSI recordings and still-room baselines are files under data/sensing.
        patch.setattr(csi, "CSI_ROOT", SANDBOX / "sensing" / "csi")
    except Exception:
        pass
    try:
        from app import network

        # The IEEE maker list downloaded for device names is a file under data/network.
        patch.setattr(network, "NETWORK_ROOT", SANDBOX / "network")
    except Exception:
        pass
    try:
        from app import text_analysis

        # NLTK's language data is downloaded into data/nltk_data; a test must never fill the owner's copy.
        patch.setattr(text_analysis, "NLTK_DATA", SANDBOX / "nltk_data")
    except Exception:
        pass
    try:
        from app import computer_safety

        # The Security window asks Windows about its protection when it opens. A test gives its own answers: the owner's are not read,
        # and without Defender's no virus scan can be started.
        patch.setattr(computer_safety, "_windows", lambda parts: {})
        patch.setattr(computer_safety, "_setting", lambda root, path, name: None)
    except Exception:
        pass
    # The persona switch, languages seen/installed and the software install
    # journal are JSON files, not databases.
    for module_name in ("app.persona", "app.languages", "app.software"):
        try:
            import importlib

            patch.setattr(importlib.import_module(module_name), "PROJECT_ROOT", SANDBOX / "project")
        except Exception:
            pass
    yield
    patch.undo()


def _keep_the_real_camera_off() -> None:
    """No test opens a camera of this computer. A request about a folder switched it on during a live run (2026-12-27).

    Video files still open. A camera test brings its own stand-in, which replaces this one."""
    import cv2

    if getattr(cv2.VideoCapture, "_refuses_devices", False):
        return
    genuine = cv2.VideoCapture

    def video_capture(source=0, *args, **kwargs):
        if isinstance(source, int):
            raise RuntimeError("Tests may not open this computer's camera")
        return genuine(source, *args, **kwargs)

    video_capture._refuses_devices = True
    cv2.VideoCapture = video_capture


_keep_the_real_camera_off()


def _keep_off_the_real_model_service() -> None:
    """No test reaches the model service of a HAYAT (or an Ollama) that runs on this computer: a test of the memory modes would unload its brain in the middle of a sentence, others would
    get answers here and none elsewhere (2026-12-29, a poem broke off at "In mornin" while tests ran beside it). Live checks, which are asked for, still do."""
    import socket

    if any(os.environ.get(name) == "1" for name in ("HAYAT_LIVE", "HAYAT_CERTIFY_LIVE")) or getattr(socket.socket.connect, "_of_the_tests", False):
        return
    genuine, genuine_ex = socket.socket.connect, socket.socket.connect_ex

    def is_the_service(address) -> bool:
        return isinstance(address, tuple) and len(address) >= 2 and address[1] in (11434, 11435) and str(address[0]) in ("127.0.0.1", "::1", "localhost", "0.0.0.0")

    def connect(self, address):
        if is_the_service(address):
            raise ConnectionRefusedError(10061, "Tests may not reach the model service of this computer")
        return genuine(self, address)

    def connect_ex(self, address):
        return 10061 if is_the_service(address) else genuine_ex(self, address)

    connect._of_the_tests = True
    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex


_keep_off_the_real_model_service()


def _keep_off_the_real_clipboard() -> None:
    """What somebody has copied stays theirs while tests run. Window tests wrote "unchanged clipboard" over it on every full run, and a practice run put its
    sample text there (2026-12-28). Windows and their tests share a clipboard of their own here; the functions of Windows refuse. A test of those brings
    its own stand-in, or runs in a window station of its own (tests/test_clipboard_request.py)."""
    import tkinter as tk

    if getattr(tk.Misc.clipboard_get, "_of_the_tests", False):
        return
    held: list[str] = []

    def clipboard_clear(self, **_options):
        held.clear()

    def clipboard_append(self, string, **_options):
        held.append(str(string))

    def clipboard_get(self, **_options):
        if not held:
            raise tk.TclError('CLIPBOARD selection doesn\'t exist or form "STRING" not defined')
        return "".join(held)

    clipboard_get._of_the_tests = True
    tk.Misc.clipboard_clear, tk.Misc.clipboard_append, tk.Misc.clipboard_get = clipboard_clear, clipboard_append, clipboard_get

    def closed(*_arguments, **_options):
        raise RuntimeError("Tests may not touch this computer's clipboard")

    from PIL import ImageGrab

    ImageGrab.grabclipboard = closed
    try:
        import win32clipboard
    except ImportError:                                 # not on Windows
        return
    win32clipboard.OpenClipboard = closed


_keep_off_the_real_clipboard()


def _keep_tcl_off_the_test_run_s_files() -> None:
    """Start every Tcl interpreter without the process's standard output and error.

    Tcl remembers the Windows handles behind stdout and stderr when it first needs them. pytest closes those handles and
    puts others in their place around each test (its capture), so the remembered numbers go stale, and Windows gives a
    stale number to the next file that is opened. The next complaint Tk wrote to "stderr" then went to whatever file that
    was: a database a test had just made ("unsupported file format"), or Tcl's own library while it was being read ("couldn't
    read file tk.tcl: no such file or directory"). One window in thirty failed that way (2026-12-22). HAYAT's own window runs
    without a console and is not affected.
    """
    if sys.platform != "win32":
        return
    try:
        import _tkinter
    except ImportError:
        return
    if getattr(_tkinter.create, "without_console", False):
        return
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetStdHandle.argtypes, kernel.GetStdHandle.restype = [wintypes.DWORD], wintypes.HANDLE
    kernel.SetStdHandle.argtypes, kernel.SetStdHandle.restype = [wintypes.DWORD, wintypes.HANDLE], wintypes.BOOL
    real = _tkinter.create

    def create(*args, **kwargs):
        numbers = [2 ** 32 - 10, 2 ** 32 - 11, 2 ** 32 - 12]          # standard input, output, error
        handles = [kernel.GetStdHandle(number) for number in numbers]
        for number in numbers:
            kernel.SetStdHandle(number, None)
        try:
            interpreter = real(*args, **kwargs)
            interpreter.call("file", "channels")          # Tcl looks for its standard channels now, finds none, and never looks again
            return interpreter
        finally:
            for number, handle in zip(numbers, handles):
                kernel.SetStdHandle(number, handle)

    create.without_console = True
    _tkinter.create = create


_keep_tcl_off_the_test_run_s_files()


@pytest.fixture(scope="session")
def shared_tk():
    tkinter = pytest.importorskip("tkinter")
    try:
        window = tkinter.Tk()
    except tkinter.TclError as exc:
        if 'no display name' in str(exc).lower() or "couldn't connect to display" in str(exc).lower():
            pytest.skip(f"Tk needs a display: {exc}")
        raise
    window.withdraw()
    # HAYAT runs DPI-unaware, so Windows gives its Tk 96 DPI: a scaling of 96/72 points. Importing
    # pyautogui makes a process DPI-aware, and once any earlier test had imported it, this shared Tk
    # started at 1.67 on the owner's 125 % display: every window's text grew a quarter compared with
    # the app, and a 760 x 580 layout test lost its map in full runs only. Tests lay out like the app.
    if sys.platform == "win32":
        window.tk.call("tk", "scaling", 96 / 72)
    window._hayat_initial_scaling = window.tk.call("tk", "scaling")
    from app.gui_resources import manage_tk_collection
    manage_tk_collection(window)
    # HayatGUI adopts an unclaimed root that is already standing (so the app
    # never shows a second blank window) and destroys it on close. Left
    # unclaimed, this interpreter was adopted by the test_gui window and torn
    # down with it, and every GUI test after that errored.
    try:
        from app import gui as gui_module

        gui_module._CLAIMED_ROOTS.add(id(window))
    except Exception:
        pass
    yield window
    try:
        window.destroy()
    except tkinter.TclError:
        pass


@pytest.fixture(autouse=True)
def _no_model_service_recovery_between_tests(monkeypatch):
    """A runtime built by a live test installs a hook that can start HAYAT's Ollama (app/models/local.py
    SERVICE_RECOVERY); it must never outlive that test and fire on a later test's refused fake endpoint."""
    from app.models import local as local_models
    monkeypatch.setattr(local_models, "SERVICE_RECOVERY", None)
    yield


@pytest.fixture(autouse=True)
def _fresh_execution_record():
    """The execution record (app/execution_truth.py) is process-wide: one test's tool runs must not back the claims
    of a later test's reply."""
    from app.execution_truth import LEDGER

    LEDGER.clear()
    yield
    LEDGER.clear()


@pytest.fixture(autouse=True)
def _a_paced_index_starts_rested():
    """Mwmbl's turns and rests (app/research/search.py) are process-wide, because its limit counts one address: one test's
    searches must not use up the minute of a later one."""
    import sys

    yield
    search = sys.modules.get("app.research.search")
    if search is not None:
        search.MwmblSearch._next = search.MwmblSearch._rest_until = 0.0
        search.MwmblSearch._asked.clear()


@pytest.fixture(autouse=True)
def _reset_shared_text_scale(request):
    """Put the interpreter-wide ttk text sizes back after each GUI test.

    A large-text preview resizes the named ttk styles (button, label and table
    fonts, row height) for every window on the interpreter. Unreset, one
    test's 1.5x left the image-research and contact-discovery layout tests
    with evidence panes 8-50 px short, in full runs only.

    The sizes belong to a theme, and a test's own fixture has put the first
    theme back by now: the preview of the image research window left "clam",
    the theme HAYAT uses, at 1.5x for the evidence tests after it (2026-12-24).
    """
    yield
    if "shared_tk" not in request.fixturenames:
        return
    try:
        from tkinter import ttk

        from app.gui_theme import style_text_scale

        root = request.getfixturevalue("shared_tk")
        style_text_scale(root, 1.0)
        style = ttk.Style(root)
        now = style.theme_use()
        if now != "clam" and _enlarged_in(style, root, "clam"):
            style.theme_use("clam")
            try:
                style_text_scale(root, 1.0)
            finally:
                style.theme_use(now)
    except Exception:
        pass  # the interpreter may already be gone; nothing is left to reset


def _enlarged_in(style, root, theme: str) -> bool:
    """Whether a preview left larger letters in that theme's text fields (they carry a size of their own only then)."""
    root.tk.call("ttk::style", "theme", "settings", theme, "set ::hayat_field_font [ttk::style configure TEntry -font]")
    font = str(root.tk.globalgetvar("hayat_field_font") or "")
    sizes = [int(part) for part in font.replace("{", " ").replace("}", " ").split() if part.isdigit()]
    return bool(sizes) and sizes[-1] > 10


def open_window(shared_tk, geometry: str | None = None, *, hidden: bool = False):
    """A test window on the shared interpreter: off screen, or withdrawn."""
    import tkinter

    initial = getattr(shared_tk, "_hayat_initial_scaling", None)
    if initial is not None:
        shared_tk.tk.call("tk", "scaling", initial)
    window = tkinter.Toplevel(shared_tk)
    if geometry:
        window.geometry(geometry)
    if hidden:
        window.withdraw()
    window.update_idletasks()
    return window


def close_window(window) -> None:
    import tkinter

    try:
        window.destroy()
    except tkinter.TclError:
        pass
