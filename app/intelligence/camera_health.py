"""Which public cameras actually work right now, from real checks rather than the publishers' own flags.

Added 2026-11-06 after a live audit of every network: a camera marked available can still answer 404, send a web
page instead of a picture (New South Wales), show the publisher's "Temporarily Unavailable" card (Caltrans, Austin,
Lyon, King County), stream a "LOADING VIDEO" slate (Indiana) or stream video only Apple devices can decrypt
(Alabama: FairPlay DRM). Every still HAYAT fetches and every stream it probes is recorded here, one row per camera.
A camera that failed is skipped for FAILURE_MEMORY and then tried again; a network where every recent check failed
is treated as down. `intelligence_camera_check` tests a sample of each network on request.
"""
from __future__ import annotations

import logging
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from contextvars import copy_context
from datetime import UTC, datetime, timedelta
from typing import Any, Callable
from urllib.parse import urljoin

from app.logging import log_swallowed

_log = logging.getLogger(__name__)

#: How long a sampled camera check takes before it answers. Sampling every network (about 75: four stills and two
#: streams each, one frame decoded from each stream) took about 55 s in the certification's live run. A network being
#: checked then still finishes and records what it found; networks not reached are named, and the networks checked
#: longest ago go first, so asking again reaches them.
CHECK_SECONDS = 25.0
#: Networks sampled at once.
CHECK_WORKERS = 8
#: A failed camera is skipped this long, then tried again: cards and outages usually clear within hours.
FAILURE_MEMORY = timedelta(hours=6)
#: Failed checks, with none working, that mark a whole network as down.
NETWORK_DOWN = 5
#: A camera's stream is recorded as "<camera id>#stream", apart from its still (services.STREAM).
STREAM = "#stream"
WORDS = {"working": "working", "card": "showing the publisher's 'unavailable' card", "error": "not answering",
         "web_page": "answering with a web page instead of a picture", "drm": "encrypted video (DRM) no player here can show",
         "stream_dead": "stream not answering", "empty": "stream with no video segments"}


def now() -> datetime:
    return datetime.now(UTC)


def _moment(record: dict[str, Any]) -> datetime | None:
    try:
        value = datetime.fromisoformat(str(record.get("at")))
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value
    except ValueError:
        return None


def failing(record: dict[str, Any] | None, moment: datetime | None = None) -> bool:
    """True when the camera's last real check failed within FAILURE_MEMORY."""
    if not record or record.get("ok"):
        return False
    at = _moment(record)
    return at is not None and (moment or now()) - at <= FAILURE_MEMORY


def label(record: dict[str, Any] | None, moment: datetime | None = None) -> str:
    """'working, 12 min ago' / 'publisher card, 2 h ago' / '' for a camera never checked."""
    if not record:
        return ""
    at = _moment(record)
    minutes = int(((moment or now()) - at).total_seconds() // 60) if at else None
    age = "" if minutes is None else "just now" if minutes < 1 else f"{minutes} min ago" if minutes < 90 else f"{minutes // 60} h ago"
    word = {"working": "working", "card": "publisher card", "web_page": "web page, no picture", "error": "not answering",
            "drm": "encrypted video", "stream_dead": "stream down", "empty": "empty stream"}.get(record.get("verdict"), record.get("verdict"))
    return f"{word}, {age}" if age else str(word)


def network_states(store: Any, moment: datetime | None = None) -> dict[str, dict[str, Any]]:
    """Per network, the checks within FAILURE_MEMORY: how many cameras worked, how many failed, and whether it is down."""
    moment = moment or now()
    states: dict[str, dict[str, Any]] = {}
    for record in store.camera_health().values():
        at = _moment(record)
        if at is None or moment - at > FAILURE_MEMORY:
            continue
        state = states.setdefault(record["feed"], {"working": 0, "failing": 0, "verdicts": {}, "last": record["at"]})
        state["working" if record["ok"] else "failing"] += 1
        if not record["ok"]:
            state["verdicts"][record["verdict"]] = state["verdicts"].get(record["verdict"], 0) + 1
        state["last"] = max(state["last"], record["at"])
    for state in states.values():
        state["down"] = state["working"] == 0 and state["failing"] >= NETWORK_DOWN
    return states


def picture_state(content: bytes, feed: str) -> tuple[bytes, bool]:
    """(the still as JPEG or PNG bytes, whether it is the publisher's 'unavailable' card).

    Raises ValueError for bytes that are not an accepted picture within the size limits. The viewer (camera_frame) and
    the full check use the same rules, so a camera is judged the same way wherever it is looked at."""
    from io import BytesIO

    from PIL import Image

    with Image.open(BytesIO(content)) as picture:
        maximum_pixels = 20000000 if feed == 'cameras_nsw' else 10000000
        if picture.format not in ('JPEG', 'PNG', 'GIF') or picture.width * picture.height > maximum_pixels:
            raise ValueError('Camera image format or dimensions exceed preview limits.')
        picture.verify()
    if content.startswith(b'GIF8'):
        # King County labels some stills image/jpeg that are GIFs; the preview keeps JPEG or PNG only.
        with Image.open(BytesIO(content)) as picture:
            buffer = BytesIO()
            picture.convert('RGB').save(buffer, 'PNG')
        content = buffer.getvalue()
    import cv2
    import numpy as np

    from app.intelligence.explore import placeholder
    decoded = cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR)
    return content, bool(decoded is not None and placeholder(decoded))


# ---------------------------------------------------------------------- HLS
KEY = re.compile(r"#EXT-X-(?:SESSION-)?KEY:([^\n]*)")


def hls_state(fetch: Callable[[str], bytes], url: str) -> tuple[str, str]:
    """Inspect bounded HLS variants. One broken rendition does not make a camera dead.

    Only URIs following STREAM-INF are video variants (an earlier URI may be an
    audio rendition). Every nested response is validated; cycles and large
    variant lists are bounded. Playlist availability is not proof of decoding.
    """
    visited: set[str] = set()

    def inspect(address: str, depth: int) -> tuple[str, str]:
        if address in visited or depth > 3 or len(visited) >= 8:
            return "stream_dead", "playlist nesting or request limit reached"
        visited.add(address)
        try:
            text = bytes(fetch(address)).decode("utf-8-sig", "replace")
        except Exception as exc:
            return "stream_dead", f"{type(exc).__name__}: {exc}"[:160]
        if not text.lstrip().startswith("#EXTM3U"):
            return "stream_dead", "the address did not return an HLS playlist"
        for key in KEY.findall(text):
            if drm(key):
                return "drm", key[:80]
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if any(line.startswith('#EXT-X-STREAM-INF:') for line in lines):
            variants, pending = [], False
            for line in lines:
                if line.startswith('#EXT-X-STREAM-INF:'):
                    pending = True
                elif pending and not line.startswith('#'):
                    variants.append(urljoin(address, line))
                    pending = False
            if not variants:
                return "empty", "master playlist lists no variant"
            results = []
            for variant in dict.fromkeys(variants):
                if len(results) >= 3:
                    break
                result = inspect(variant, depth + 1)
                if result[0] == 'live':
                    return result
                results.append(result)
            return next((result for result in results if result[0] == 'drm'), results[0])
        if not any(line.startswith('#EXTINF:') for line in lines) or not any(not line.startswith('#') for line in lines):
            return "empty", "playlist has no video segments"
        return "live", ""

    return inspect(url, 0)


def drm(key: str) -> bool:
    """Plain AES-128 with a key file is ordinary HLS; SAMPLE-AES with FairPlay, Widevine or PlayReady key formats is DRM."""
    upper = key.upper()
    return "SAMPLE-AES" in upper and ("SKD://" in upper or "KEYFORMAT" in upper) or "COM.APPLE.STREAMINGKEYDELIVERY" in upper \
        or "URN:UUID:EDEF8BA9" in upper or "URN:UUID:9A04F079" in upper


# ---------------------------------------------------------------------- the check
def _networks(manager: Any, feed: str, query: str) -> dict[str, list[dict[str, Any]]]:
    """network → the cameras to sample from: a whole network, a network family ("cameras_caltrans"), or the cameras
    whose names and places match a query ("Texas", "London"), grouped by network."""
    from app.intelligence.feeds import ALL_FEEDS
    if query and not feed:
        # A network named for the place ("Transport for London", "Iowa DOT") is that place's cameras; otherwise the
        # cameras whose names and places mention it (a "London Rd" in Indiana only counts when no network matches).
        from app.intelligence.camera_chat import PLACE_FEEDS
        words = query.lower().split()
        named = [item.key for item in ALL_FEEDS if item.key.startswith("cameras_") and manager.store.latest(item.key)
                 and (item.key in PLACE_FEEDS.get(" ".join(words), ()) or all(word in (item.key + " " + item.title).lower() for word in words))]
        if named:
            return {key: list(((manager.store.latest(key) or {}).get("events") or {}).values()) for key in named}
        _sources, rows = manager._matching(query, "", None, False, "cameras")
        needle = " ".join(words)
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            details = row.get("details") or {}
            place = " ".join(str(details.get(key) or "") for key in ("city", "county", "state", "region", "country")).lower()
            if row.get("kind") == "public_camera" and row["feed"].startswith("cameras_") and needle in place:
                grouped.setdefault(row["feed"], []).append(row)
        if grouped:
            return grouped
        # No camera is placed there by name: fall back to cameras whose names mention it ("I-35 @ Corral Ln").
        for row in rows:
            if row.get("kind") == "public_camera" and row["feed"].startswith("cameras_") and needle in str(row.get("title", "")).lower():
                grouped.setdefault(row["feed"], []).append(row)
        return grouped
    keys = _camera_feed_keys(feed)
    return {key: list(((manager.store.latest(key) or {}).get("events") or {}).values()) for key in keys if manager.store.latest(key)}


def _camera_feed_keys(feed: str) -> list[str]:
    """The camera networks a feed names: every one, one network, or a family ("cameras_caltrans")."""
    from app.intelligence.feeds import ALL_FEEDS

    return [item.key for item in ALL_FEEDS if item.key.startswith("cameras_") and (not feed or item.key == feed
                                                                                  or item.key.startswith(feed.rstrip("_") + "_"))]


def check_cameras(manager: Any, feed: str = "", query: str = "", sample: int = 4, streams: int = 2, decode: bool = True) -> dict[str, Any]:
    """Fetch real stills and probe real streams (decoding one frame each with FFmpeg when `decode`) from a sample of each
    matching network, recording every result."""
    networks_rows = _networks(manager, feed, query)
    keys = list(networks_rows)
    if not keys:
        raise ValueError(f"No connected camera network matches {feed or query!r}." if feed or query else "No camera network is loaded yet.")
    sample, streams = max(1, min(int(sample), 10)), max(0, min(int(streams), 5))
    checked_before = manager.store.camera_health()
    rng = random.Random()

    def pick(rows: list[dict[str, Any]], count: int) -> list[dict[str, Any]]:
        # Cameras never checked first, then the ones checked longest ago.
        rng.shuffle(rows)
        rows.sort(key=lambda row: str((checked_before.get(row["id"]) or {}).get("at") or ""))
        return rows[:count]

    def one(key: str) -> dict[str, Any]:
        rows = networks_rows[key]
        stills = pick([row for row in rows if row["details"].get("image_url")], sample)
        videos = pick([row for row in rows if row["details"].get("video_url")], streams)
        offline = set()  # not checked: this computer was offline (nothing recorded, so an older record must not count)
        for row in stills:
            try:
                manager.camera_frame(row["id"], fresh=True)
            except Exception as exc:  # camera_frame recorded the verdict; the check goes on
                if manager._offline_now(exc):
                    offline.add(row["id"])
                    continue
                log_swallowed(_log, f"checking camera {row['id']}")
        for row in videos:
            if manager.stream_health(row, decode=decode, timeout=10) is None:
                offline.add(row["id"] + STREAM)
        # A camera's still and its stream are separate records (STREAM suffix): both are counted.
        checked = [(row, record_id) for row, record_id in [(row, row["id"]) for row in stills]
                   + [(row, row["id"] + STREAM) for row in videos] if record_id not in offline]
        results = manager.store.camera_health([key for _row, key in checked])
        verdicts: dict[str, int] = {}
        for record in results.values():
            verdicts[record["verdict"]] = verdicts.get(record["verdict"], 0) + 1
        examples = list(dict.fromkeys(
            f"{row['title'][:60]}{' (video)' if key.endswith(STREAM) else ''}: {WORDS.get(results[key]['verdict'], results[key]['verdict'])}"
            for row, key in checked if key in results and not results[key]["ok"]))[:3]
        return {"feed": key, "cameras": len(rows), "stills_checked": len(stills), "streams_checked": len(videos),
                "working": sum(record["ok"] for record in results.values()), "checked": len(results),
                "verdicts": verdicts, "examples": examples, "offline": len(offline)}

    def last_checked(key: str) -> str:
        return max((str((checked_before.get(row["id"] + suffix) or {}).get("at") or "")
                    for row in networks_rows[key] for suffix in ("", STREAM)), default="")

    started, deadline = now(), time.monotonic() + CHECK_SECONDS
    networks, unfinished = [], []
    pool = ThreadPoolExecutor(max_workers=CHECK_WORKERS, thread_name_prefix="hayat-camera-check")
    try:
        # Networks checked longest ago (or never) first; each in a copy of the caller's context (Stop, the owner's
        # robots.txt choice), as when checked on the caller's thread.
        futures = {key: pool.submit(copy_context().run, one, key) for key in sorted(keys, key=last_checked)}
        for key, future in futures.items():
            try:
                networks.append(future.result(timeout=max(0.0, deadline - time.monotonic())))
            except FutureTimeout:
                unfinished.append(key)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)  # one being checked finishes and records; the rest wait
    from app.intelligence.feeds import BY_KEY
    for item in networks:
        item["title"] = BY_KEY[item["feed"]].title if item["feed"] in BY_KEY else item["feed"]
        item["state"] = ("nothing to check" if not item["checked"] else "working" if item["working"] == item["checked"] else "down" if item["working"] == 0
                         else "partly working" if item["checked"] else "nothing to check")
    networks.sort(key=lambda item: ({"down": 0, "partly working": 1, "working": 2}.get(item["state"], 3), item["feed"]))
    checked, left_out = sum(item["checked"] for item in networks), sum(item["offline"] for item in networks)
    outage = {"offline": True, "not_checked_offline": left_out} if left_out else {}
    if left_out and not checked:
        outage["error"] = "This computer is offline: no camera could be checked, and none is marked as not working."
    if unfinished:
        outage["not_checked_in_time"] = [BY_KEY[key].title if key in BY_KEY else key for key in unfinished]
    return {"intelligence": True, "explore": "camera_check", "networks": networks, **outage,
            "checked": checked, "working": sum(item["working"] for item in networks),
            "seconds": round((now() - started).total_seconds(), 1),
            "source": "the publishers' own stills and stream playlists, fetched now",
            "basis": "A sample, not every camera. A still counts as working when a real picture arrives that is not the "
                     "publisher's 'unavailable' card; a stream when its playlist lists video segments without DRM. Cameras "
                     "that failed are skipped for six hours when HAYAT picks a camera to show, then tried again."}


#: Picture types a still may arrive as (Ottawa sends the non-standard image/jpg).
STILL_TYPES = {'image/jpeg', 'image/jpg', 'image/png', 'image/gif', 'application/octet-stream'}


def _still_verdict(manager: Any, feed: str, url: str) -> tuple[bool, str, str]:
    """Fetch one still now and judge it like the viewer does (picture_state), without keeping a preview."""
    try:
        if feed.startswith('cameras_txdot_'):
            resource = manager._txdot_snapshot(url)
        else:
            maximum = (4 if feed in ('cameras_nsw', 'cameras_toronto') else 2) * 1024 * 1024
            resource = manager.camera_fetcher.fetch(url, maximum, STILL_TYPES, timeout=25)
        _content, card = picture_state(bytes(resource.content), feed)
    except Exception as exc:  # every failure is a verdict, recorded; the sweep goes on
        text = f'{type(exc).__name__}: {exc}'
        if manager._offline_now(exc):  # this computer's outage: no verdict on the camera, and the sweep stops
            return False, 'offline', text[:300]
        return False, 'web_page' if 'text/html' in text else 'error', text[:300]
    return (False, 'card', "the publisher's 'unavailable' card") if card else (True, 'working', '')


def check_every_camera(manager: Any, feed: str = "", *, recheck_hours: float = 6, streams: bool = True,
                       per_host: int = 2, workers: int = 24, progress: Callable[[int, int, int], None] | None = None,
                       stop: Any = None) -> dict[str, Any]:
    """Every camera of every connected network (or of one network or network family): each still fetched now and
    judged, each stream's playlist probed, every result recorded so HAYAT shows working cameras first.

    Polite by construction: at most `per_host` requests at a time to any one publisher, on top of the fetcher's own
    pause between requests to the same host. Cameras checked within `recheck_hours` are skipped (0 checks all), so a
    stopped check resumes where it left off."""
    import threading
    from collections import defaultdict, deque
    from urllib.parse import urlsplit

    from app.intelligence.providers import camera_url

    networks = _networks(manager, feed, "")
    if not networks:
        raise ValueError(f"No connected camera network matches {feed!r}." if feed else "No camera network is loaded yet.")
    checked_before = manager.store.camera_health()
    cutoff = now() - timedelta(hours=recheck_hours) if recheck_hours > 0 else None
    jobs, skipped = [], 0
    for key, rows in networks.items():
        for row in rows:
            details = row.get("details") or {}
            targets = [("still", camera_url(details.get("image_url"), key), row["id"])]
            if streams:
                targets.append(("stream", camera_url(details.get("video_url"), key, video=True), row["id"] + STREAM))
            for kind, url, record_id in targets:
                if not url:
                    continue
                previous = checked_before.get(record_id)
                moment = _moment(previous) if previous else None
                if cutoff is not None and moment is not None and moment >= cutoff:
                    skipped += 1
                    continue
                jobs.append((key, row, kind, url, record_id))
    # Round-robin across publishers, biggest first. The pool takes jobs in order, so one network's cameras queued
    # together kept every worker waiting on that one host's limit: 2.9 checks a second, about four hours for 42,425
    # cameras on 2026-11-15. Interleaved, the finish time is the largest publisher's share at its polite rate.
    by_host: dict[str, deque] = defaultdict(deque)
    for job in jobs:
        by_host[urlsplit(job[3]).hostname or ""].append(job)
    queues, jobs = sorted(by_host.values(), key=len, reverse=True), []
    while queues:
        jobs.extend(queue.popleft() for queue in queues)
        queues = [queue for queue in queues if queue]
    gates: dict[str, threading.BoundedSemaphore] = defaultdict(lambda: threading.BoundedSemaphore(max(1, per_host)))
    gate_lock, record_lock = threading.Lock(), threading.Lock()
    pending: list[tuple[str, str, bool, str, str]] = []
    counts = {"done": 0, "working": 0}
    processed: set[str] = set()      # only these count as checked by this run (older records are not this run's)

    def flush() -> None:
        batch, pending[:] = list(pending), []
        manager.store.record_cameras(batch)

    offline = threading.Event()      # this computer lost its connection: nothing more is checked or recorded

    def run(job: tuple[str, dict[str, Any], str, str, str]) -> None:
        key, row, kind, url, record_id = job
        if (stop is not None and stop.is_set()) or offline.is_set():
            return
        with gate_lock:
            gate = gates[urlsplit(url).hostname or ""]
        with gate:
            if (stop is not None and stop.is_set()) or offline.is_set():
                return
            if kind == "stream":
                ok = manager.stream_health(row, decode=False, timeout=10)   # records its own verdict
                verdict = "offline" if ok is None else ""
            else:
                ok, verdict, detail = _still_verdict(manager, key, url)
            if verdict == "offline":
                offline.set()
                return
            ok = bool(ok)
        with record_lock:
            if kind == "still":
                pending.append((record_id, key, ok, verdict, detail))
                if len(pending) >= 200:
                    flush()
            processed.add(record_id)
            counts["done"] += 1
            counts["working"] += int(ok)
            done, working = counts["done"], counts["working"]
        if progress is not None:
            progress(done, len(jobs), working)

    started = now()
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        list(pool.map(run, jobs))
    with record_lock:
        flush()
    results = manager.store.camera_health(sorted(processed))
    from app.intelligence.feeds import BY_KEY
    summary: dict[str, dict[str, Any]] = {}
    for key, row, kind, _url, record_id in jobs:
        item = summary.setdefault(key, {"feed": key, "title": BY_KEY[key].title if key in BY_KEY else key,
                                        "cameras": len(networks[key]), "stills": 0, "streams": 0, "checked": 0,
                                        "working": 0, "verdicts": {}, "examples": []})
        item["stills" if kind == "still" else "streams"] += 1
        record = results.get(record_id)
        if record is None:      # stopped before this camera was reached
            continue
        item["checked"] += 1
        item["working"] += int(bool(record["ok"]))
        item["verdicts"][record["verdict"]] = item["verdicts"].get(record["verdict"], 0) + 1
        if not record["ok"] and len(item["examples"]) < 3:
            item["examples"].append(f"{row['title'][:60]}{' (video)' if kind == 'stream' else ''}: "
                                    f"{WORDS.get(record['verdict'], record['verdict'])}")
    networks_out = sorted(summary.values(), key=lambda item: (item["working"] / max(1, item["checked"]), item["feed"]))
    for item in networks_out:
        item["state"] = ("nothing to check" if not item["checked"] else "working" if item["working"] == item["checked"]
                         else "down" if item["working"] == 0 else "partly working")
    return {"intelligence": True, "explore": "camera_check", "every_camera": True, "networks": networks_out,
            "checked": sum(item["checked"] for item in networks_out),
            "working": sum(item["working"] for item in networks_out), "skipped_recent": skipped,
            "stopped": bool(stop is not None and stop.is_set()) or offline.is_set(), "offline": offline.is_set(),
            "seconds": round((now() - started).total_seconds(), 1),
            "source": "the publishers' own stills and stream playlists, fetched now",
            "basis": "Every camera with a still or a stream, not a sample. A still counts as working when a real picture "
                     "arrives that is not the publisher's 'unavailable' card; a stream when its playlist lists video "
                     f"segments without DRM. Cameras checked in the last {recheck_hours:g} h were not asked again."}


class CameraSweep:
    """The full check of every camera, in the background: one at a time, with progress, a stop and the last result."""

    def __init__(self, manager: Any) -> None:
        import threading

        self.manager = manager
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Any = None
        self.progress = {"done": 0, "total": 0, "working": 0}
        self.started_at: datetime | None = None
        self.result: dict[str, Any] | None = None
        self.error = ""

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, feed: str = "", recheck_hours: float = 6, streams: bool = True) -> dict[str, Any]:
        import threading

        with self._lock:
            if self.running:
                return self.status()
            # Nothing to test is said now, as the single-network check says it, not by a background test that
            # starts "listing the cameras to check" and can only end in that error later. latest_ids() is one query;
            # reading the networks' cameras is left to the test.
            stored = self.manager.store.latest_ids()
            if not any(key in stored for key in _camera_feed_keys(feed)):
                raise ValueError(f"No connected camera network matches {feed!r}." if feed
                                 else "No camera network is loaded yet.")
            self._stop.clear()
            self.progress, self.result, self.error = {"done": 0, "total": 0, "working": 0}, None, ""
            self.started_at = now()
            self._thread = threading.Thread(target=self._run, args=(feed, recheck_hours, streams),
                                            name="hayat-camera-sweep", daemon=True)
            self._thread.start()
        return {**self.status(), "just_started": True}

    def _progress(self, done: int, total: int, working: int) -> None:
        self.progress = {"done": done, "total": total, "working": working}

    def _run(self, feed: str, recheck_hours: float, streams: bool) -> None:
        try:
            self.result = check_every_camera(self.manager, feed, recheck_hours=recheck_hours, streams=streams,
                                             progress=self._progress, stop=self._stop)
        except Exception as exc:  # reported by status(); never raised into a background thread's void
            self.error = f"{type(exc).__name__}: {exc}"[:300]
            log_swallowed(_log, "checking every public camera")
        bus = getattr(self.manager, "bus", None)
        if bus is not None:
            try:
                bus.publish("CAMERA_CHECK_FINISHED", "intelligence", {"working": (self.result or {}).get("working"),
                                                                       "checked": (self.result or {}).get("checked")})
            except Exception:  # an event bus problem must not lose the result
                log_swallowed(_log, "announcing the finished camera check")

    def stop(self) -> dict[str, Any]:
        self._stop.set()
        return {**self.status(), "stopping": self.running}

    def status(self) -> dict[str, Any]:
        progress = dict(self.progress)
        elapsed = (now() - self.started_at).total_seconds() if self.started_at else 0.0
        remaining = None
        if self.running and progress["done"] and progress["total"]:
            remaining = round(elapsed / progress["done"] * (progress["total"] - progress["done"]))
        return {"intelligence": True, "explore": "camera_check", "sweep": True, "running": self.running,
                **progress, "elapsed_seconds": round(elapsed), "remaining_seconds": remaining,
                "result": self.result, "error": self.error}


def sweep_lines(value: dict[str, Any]) -> list[str]:
    if value.get("running"):
        done, total = value.get("done", 0), value.get("total", 0)
        lines = [("Testing every public camera now" if value.get("just_started") else "Still testing every public camera")
                 + (f": {done:,} of {total:,} checked, {value.get('working', 0):,} working so far." if total
                    else ": listing the cameras to check.")]
        if value.get("remaining_seconds"):
            lines.append(f"About {max(1, round(value['remaining_seconds'] / 60))} min to go. I keep going in the background; "
                         "ask \"camera test status\" any time, or \"stop the camera test\".")
        if value.get("stopping"):
            lines.append("Stopping after the checks already under way.")
        return lines
    if value.get("result"):
        return report_lines(value["result"])
    if value.get("error"):
        return [f"The camera test stopped with an error: {value['error']}"]
    return ["No full camera test has run yet. Say \"test every camera\" to start one."]


def report_lines(value: dict[str, Any]) -> list[str]:
    if value.get("sweep"):
        return sweep_lines(value)
    every = bool(value.get("every_camera"))
    if value.get("error") and not value.get("checked"):
        return [value["error"]]
    lines = [f"{'Every camera checked' if every else 'Camera check'}: {value['working']:,} of {value['checked']:,} "
             f"{'' if every else 'sampled '}cameras working across "
             f"{len(value['networks'])} network{'s' if len(value['networks']) != 1 else ''} ({value['seconds']:g} s)."]
    if value.get("offline"):
        lines.append(("This computer went offline, so the check stopped there" if every
                      else f"This computer was offline for {value.get('not_checked_offline', 0):,} of the checks")
                     + ": those cameras were not checked, and none is marked as not working because of it.")
    elif every and value.get("stopped"):
        lines.append("Stopped before the end: the rest were not checked.")
    late = value.get("not_checked_in_time") or []
    if late:
        lines.append(f"{len(late)} more network{'s were' if len(late) != 1 else ' was'} not finished within "
                     f"{CHECK_SECONDS:g} s: " + ", ".join(late[:6]) + (", ..." if len(late) > 6 else "")
                     + ". A check already under way still finishes and records what it finds; asking again checks the "
                       "networks checked longest ago first.")
    for item in value["networks"][:40]:
        if not item["checked"]:
            continue
        problems = ", ".join(f"{count} {WORDS.get(verdict, verdict)}" for verdict, count in item["verdicts"].items() if verdict != "working")
        lines.append(f"{'✓' if item['state'] == 'working' else '✗' if item['state'] == 'down' else '◐'} {item['title']}: "
                     f"{item['working']}/{item['checked']} working" + (f" — {problems}" if problems else ""))
        lines.extend(f"    {example}" for example in item["examples"][:2] if item["state"] != "working")
    return lines


def register_camera_check_tools(registry: Any, manager: Any) -> None:
    registry.register(
        "intelligence_camera_check",
        "Test whether public cameras actually work now: fetch real stills (refusing the publisher's 'unavailable' cards) and "
        "probe real streams (refusing DRM, and decoding one frame each to catch slates) from a sample of each network, "
        "optionally one network or a place. Results steer which cameras HAYAT shows.",
        {"type": "object", "properties": {"feed": {"type": "string", "maxLength": 60}, "query": {"type": "string", "maxLength": 80},
                                          "sample": {"type": "integer", "minimum": 1, "maximum": 10},
                                          "streams": {"type": "integer", "minimum": 0, "maximum": 5},
                                          "decode": {"type": "boolean"}},
         "required": [], "additionalProperties": False},
        "low", "public_web_read",
        lambda feed="", query="", sample=4, streams=2, decode=True: check_cameras(manager, feed, query, sample, streams, decode))
    sweep = manager.camera_sweep = CameraSweep(manager)
    registry.register(
        "intelligence_camera_check_all",
        "Test every public camera, not a sample: each camera's still fetched now and judged (the publisher's 'unavailable' "
        "cards count as not working), each stream's playlist probed, in the background with progress. Every result steers "
        "which cameras HAYAT shows. Optionally one network (feed key, e.g. cameras_caltrans).",
        {"type": "object", "properties": {"feed": {"type": "string", "maxLength": 60},
                                          "recheck_hours": {"type": "number", "minimum": 0, "maximum": 168},
                                          "streams": {"type": "boolean"}},
         "required": [], "additionalProperties": False},
        "low", "public_web_read",
        lambda feed="", recheck_hours=6, streams=True: sweep.start(feed, recheck_hours, streams))
    registry.register(
        "intelligence_camera_check_status",
        "How the test of every public camera is going (checked so far, working, time left), its result when finished; "
        "with stop, ends it after the checks under way.",
        {"type": "object", "properties": {"stop": {"type": "boolean"}}, "required": [], "additionalProperties": False},
        "low", "system_read",
        lambda stop=False: sweep.stop() if stop else sweep.status())
