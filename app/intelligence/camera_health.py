"""Which public cameras actually work right now, from real checks rather than the publishers' own flags.

Added 2026-11-06 after a live audit of every network: a camera marked available can still answer 404, send a web
page instead of a picture (New South Wales), show the publisher's "Temporarily Unavailable" card (Caltrans, Austin,
Lyon, King County), stream a "LOADING VIDEO" slate (Indiana) or stream video only Apple devices can decrypt
(Alabama: FairPlay DRM). Every still HAYAT fetches and every stream it probes is recorded here, one row per camera.
A camera that failed is skipped for FAILURE_MEMORY and then tried again; a network where every recent check failed
is treated as down. `intelligence_camera_check` tests a sample of each network on request.
"""
from __future__ import annotations

import hashlib
import logging
import random
import re
import threading
import time
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import UTC, datetime, timedelta
from typing import Any, Callable
from urllib.parse import urljoin

from app.logging import log_swallowed
from app import concurrency

_log = logging.getLogger(__name__)

#: How long a sampled camera check takes before it answers. Sampling every network (about 75: four stills and two
#: streams each, one frame decoded from each stream) took about 55 s in the certification's live run. A camera being
#: asked then still answers and is recorded, and no other camera is asked after the answer (until 2026-12-13 a network
#: under way went on through every sampled camera, recording verdicts after the check had answered). Networks not
#: reached are named, and the networks checked longest ago go first, so asking again reaches them.
CHECK_SECONDS = 25.0
#: Networks sampled at once.
CHECK_WORKERS = 8
#: A failed camera is skipped this long, then tried again: cards and outages usually clear within hours.
FAILURE_MEMORY = timedelta(hours=6)
#: Failed checks, with none working, that mark a whole network as down.
NETWORK_DOWN = 5
#: A camera's stream is recorded as "<camera id>#stream", apart from its still (services.STREAM).
STREAM = "#stream"
#: A camera seen working longer ago than this is "not checked lately", never "working now": a check observes one
#: moment, and its record is kept for 30 days (store.record_camera). Before 2026-12-12 a camera that worked weeks ago
#: was listed as working; only failures expired.
WORKING_MEMORY = timedelta(hours=6)
#: The same picture, byte for byte, for longer than this: the camera is frozen (the publisher keeps serving its last
#: frame). Real stills change with light, traffic and sensor noise between refreshes of a few minutes.
FROZEN_AFTER = timedelta(hours=3)
#: The publisher's own Last-Modified older than this: the picture is stale, whatever the time it was fetched.
STALE_AFTER = timedelta(hours=24)
#: A stream whose playlist lists video segments but whose frames were not decoded: it answers, but that is no proof of
#: a picture (a playlist can carry the publisher's slate), so it is never counted as working.
UNDECODED = "undecoded"
WORDS = {"working": "working", "card": "showing the publisher's 'unavailable' card", "error": "not answering",
         "web_page": "answering with a web page instead of a picture", "drm": "encrypted video (DRM) no player here can show",
         "stream_dead": "stream not answering", "empty": "stream with no video segments",
         "broken_picture": "sending a picture that cannot be decoded",
         "frozen": "showing the same picture for hours (frozen)",
         "stale": "showing a picture its publisher dates as old",
         UNDECODED: "stream answering, but no frame decoded to prove a picture"}
_PICTURE = re.compile(r"picture ([0-9a-f]{16}) since (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:[+-]\d\d:\d\d|Z)?)")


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
            "drm": "encrypted video", "stream_dead": "stream down", "empty": "empty stream",
            "broken_picture": "broken picture", "frozen": "frozen picture", "stale": "old picture",
            UNDECODED: "stream answers, frame not checked"}.get(record.get("verdict"), record.get("verdict"))
    return f"{word}, {age}" if age else str(word)


def verified(record: dict[str, Any] | None) -> bool:
    """A real picture was seen at that check: a still decoded in full and not a card, frozen or stale, or a stream frame
    decoded and not a slate. A stream that only answered with a playlist is not verified."""
    return bool(record) and bool(record.get("ok")) and record.get("verdict") == "working"


def working_now(record: dict[str, Any] | None, moment: datetime | None = None) -> bool | None:
    """True: seen working within WORKING_MEMORY. False: failed within FAILURE_MEMORY. None: not known now -- never
    checked, checked too long ago, or a stream whose frames were not decoded."""
    if failing(record, moment):
        return False
    if not verified(record):
        return None
    at = _moment(record)  # type: ignore[arg-type] -- verified() ruled out None
    return True if at is not None and (moment or now()) - at <= WORKING_MEMORY else None


def observed_since(records: dict[str, dict[str, Any]], started: datetime) -> dict[str, dict[str, Any]]:
    """Only the records written at or after `started`: what a check itself saw. A camera whose check wrote nothing (an
    error before its verdict was recorded) still has its older record, which must not pass for a new observation.
    Records keep whole seconds, so the start is compared at whole seconds too."""
    begin = started.replace(microsecond=0)
    return {key: record for key, record in records.items() if (at := _moment(record)) is not None and at >= begin}


def judge_still(*, card: bool, digest: str, last_modified: str | None, previous: dict[str, Any] | None,
                moment: datetime | None = None) -> tuple[bool, str, str]:
    """(ok, verdict, detail) for a still that decoded in full.

    The publisher's card; a picture its publisher dates (Last-Modified) more than STALE_AFTER ago; the same picture,
    byte for byte, for FROZEN_AFTER; or working. A working still keeps its fingerprint and since when it has been the
    same ("picture <16 hex> since <time>") in the detail, so the next check can tell a frozen camera from a live one."""
    moment = moment or now()
    if card:
        return False, "card", "the publisher's 'unavailable' card"
    stamp = _http_date(last_modified)
    if stamp is not None and moment - stamp > STALE_AFTER:
        hours = int((moment - stamp).total_seconds() // 3600)
        return False, "stale", f"the publisher dates this picture {stamp.isoformat(timespec='minutes')}, {hours} h ago"
    since = moment
    match = _PICTURE.search(str((previous or {}).get("detail") or ""))
    if match and match.group(1) == digest:
        try:
            earlier = datetime.fromisoformat(match.group(2).replace("Z", "+00:00"))
            since = min(moment, earlier if earlier.tzinfo else earlier.replace(tzinfo=UTC))
        except ValueError:
            since = moment
    note = f"picture {digest} since {since.isoformat(timespec='seconds')}"
    if moment - since >= FROZEN_AFTER:
        return False, "frozen", f"{note}: unchanged for {int((moment - since).total_seconds() // 3600)} h"
    return True, "working", note


def _http_date(value: str | None) -> datetime | None:
    if not value:
        return None
    from email.utils import parsedate_to_datetime

    try:
        stamp = parsedate_to_datetime(str(value))
    except (TypeError, ValueError, IndexError):
        return None
    return stamp.replace(tzinfo=UTC) if stamp.tzinfo is None else stamp


def last_modified(resource: Any) -> str | None:
    """The response's Last-Modified header, whatever the case of its name."""
    headers = getattr(resource, "headers", None) or {}
    return next((str(value) for key, value in dict(headers).items() if str(key).lower() == "last-modified"), None)


def network_states(store: Any, moment: datetime | None = None) -> dict[str, dict[str, Any]]:
    """Per network, the checks within FAILURE_MEMORY: cameras seen working, cameras that failed, streams that answered
    without a decoded frame (neither), and whether the network is down."""
    moment = moment or now()
    states: dict[str, dict[str, Any]] = {}
    for record in store.camera_health().values():
        at = _moment(record)
        if at is None or moment - at > FAILURE_MEMORY:
            continue
        state = states.setdefault(record["feed"], {"working": 0, "failing": 0, "undecoded": 0, "verdicts": {},
                                                   "last": record["at"]})
        state["failing" if not record["ok"] else "working" if verified(record) else "undecoded"] += 1
        if not record["ok"]:
            state["verdicts"][record["verdict"]] = state["verdicts"].get(record["verdict"], 0) + 1
        state["last"] = max(state["last"], record["at"])
    for state in states.values():
        state["down"] = state["working"] == 0 and state["undecoded"] == 0 and state["failing"] >= NETWORK_DOWN
    return states


def picture_state(content: bytes, feed: str) -> tuple[bytes, bool]:
    """(the still as JPEG or PNG bytes, whether it is the publisher's 'unavailable' card).

    Raises ValueError for bytes that are not an accepted picture within the size limits, and for a picture that does
    not decode in full. The viewer (camera_frame) and the full check use the same rules, so a camera is judged the same
    way wherever it is looked at.

    Until 2026-12-12 only the file's structure was verified (PIL's verify() does not decode the pixels), and a picture
    OpenCV could not decode was taken for "not a card", so a truncated or corrupted still counted as a working camera.
    Now every pixel is decoded, and a failure is the camera's verdict ("broken_picture")."""
    from io import BytesIO

    from PIL import Image

    with Image.open(BytesIO(content)) as picture:
        maximum_pixels = 20000000 if feed == 'cameras_nsw' else 10000000
        if picture.format not in ('JPEG', 'PNG', 'GIF') or picture.width * picture.height > maximum_pixels:
            raise ValueError('Camera image format or dimensions exceed preview limits.')
        try:
            picture.load()  # decodes every pixel: a truncated or corrupted picture fails here
        except Exception as exc:
            raise BrokenPicture(f"the picture could not be decoded ({type(exc).__name__}: {exc})"[:200]) from exc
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
    if decoded is None:
        raise BrokenPicture("the picture could not be decoded for checking")
    return content, bool(placeholder(decoded))


class BrokenPicture(ValueError):
    """A still that arrived as a picture but does not decode: the camera's fault, recorded as 'broken_picture'."""


def clip_state(clip: bytes, folder: Any) -> tuple[str, str]:
    """A recorded clip judged by its first frame, decoded from the bytes already downloaded (no second request).

    ('live', ...) when the frame decodes and shows a scene, ('card', ...) for the publisher's slate, ('stream_dead', ...)
    when no frame decodes. Until 2026-12-12 a clip of 10 KB or more counted as working without being decoded."""
    import tempfile
    from pathlib import Path

    import cv2

    from app.intelligence.explore import placeholder

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, suffix=".mp4", delete=False) as handle:
        handle.write(clip)
        target = Path(handle.name)
    try:
        capture = cv2.VideoCapture(str(target))
        try:
            ok, frame = capture.read()
        finally:
            capture.release()
    finally:
        target.unlink(missing_ok=True)
    if not ok or frame is None:
        return "stream_dead", "the clip arrived, but no frame of it decodes"
    if placeholder(frame):
        return "card", "the clip shows the publisher's slate, not the road"
    return "live", "a frame of the clip was decoded and shows a scene"


# ---------------------------------------------------------------------- HLS
KEY = re.compile(r"#EXT-X-(?:SESSION-)?KEY:([^\n]*)")


def hls_state(fetch: Callable[[str], bytes], url: str) -> tuple[str, str]:
    """Inspect bounded HLS variants. One broken rendition does not make a camera dead.

    Only URIs following STREAM-INF are video variants (an earlier URI may be an
    audio rendition). Every nested response is validated; cycles and large
    variant lists are bounded. Playlist availability is not proof of decoding.
    """
    from app.models.streaming import GenerationCancelled

    visited: set[str] = set()

    def inspect(address: str, depth: int) -> tuple[str, str]:
        if address in visited or depth > 3 or len(visited) >= 8:
            return "stream_dead", "playlist nesting or request limit reached"
        visited.add(address)
        try:
            text = bytes(fetch(address)).decode("utf-8-sig", "replace")
        except GenerationCancelled:
            raise  # Stop refused the request: that says nothing about the stream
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
    matching network, recording every result.

    Stop (app.models.streaming.cancel_events) ends the check at once with GenerationCancelled, and is never recorded as
    a camera's verdict. When the check answers, by Stop or at CHECK_SECONDS, the request under way finishes and nothing
    more is asked."""
    from app.models.streaming import GenerationCancelled, cancel_events, cancel_scope, check_cancelled, result_or_stop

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
            check_cancelled()  # Stop, or this check has answered: no other camera is asked
            try:
                manager.camera_frame(row["id"], fresh=True)
            except GenerationCancelled:
                raise  # not a verdict: camera_frame recorded nothing, and the check ends
            except Exception as exc:  # camera_frame recorded the verdict; the check goes on
                if manager._offline_now(exc):
                    offline.add(row["id"])
                    continue
                log_swallowed(_log, f"checking camera {row['id']}")
        for row in videos:
            check_cancelled()
            if manager.stream_health(row, decode=decode, timeout=10) is None:
                offline.add(row["id"] + STREAM)
        # A camera's still and its stream are separate records (STREAM suffix): both are counted.
        checked = [(row, record_id) for row, record_id in [(row, row["id"]) for row in stills]
                   + [(row, row["id"] + STREAM) for row in videos] if record_id not in offline]
        # Only what this check wrote: an older record left by a check that failed before its verdict is not news.
        results = observed_since(manager.store.camera_health([record_id for _row, record_id in checked]), started)
        verdicts: dict[str, int] = {}
        for record in results.values():
            verdicts[record["verdict"]] = verdicts.get(record["verdict"], 0) + 1
        examples = list(dict.fromkeys(
            f"{row['title'][:60]}{' (video)' if record_id.endswith(STREAM) else ''}: "
            f"{WORDS.get(results[record_id]['verdict'], results[record_id]['verdict'])}"
            for row, record_id in checked if record_id in results and not results[record_id]["ok"]))[:3]
        return {"feed": key, "cameras": len(rows), "stills_checked": len(stills), "streams_checked": len(videos),
                "working": sum(verified(record) for record in results.values()),
                "undecoded": sum(record["verdict"] == UNDECODED for record in results.values()),
                "checked": len(results), "not_observed": len(checked) - len(results),
                "verdicts": verdicts, "examples": examples, "offline": len(offline)}

    def last_checked(key: str) -> str:
        return max((str((checked_before.get(row["id"] + suffix) or {}).get("at") or "")
                    for row in networks_rows[key] for suffix in ("", STREAM)), default="")

    started, deadline = now(), time.monotonic() + CHECK_SECONDS
    networks, unfinished, broken = [], [], {}
    stops = cancel_events()        # the caller's: the Stop reply, a turn taken back, a cancelled task
    answered = threading.Event()   # set when this check answers, by Stop or in time
    with cancel_scope(answered):
        pool = concurrency.Pool(max_workers=CHECK_WORKERS, thread_name_prefix="hayat-camera-check",
                                context=concurrency.CALLER)
        try:
            # Networks checked longest ago (or never) first; each in a copy of the caller's context (Stop, the owner's
            # robots.txt choice), as when checked on the caller's thread. The copies also carry `answered`, so once
            # this check has answered no worker asks another camera.
            futures = {key: pool.submit(one, key) for key in sorted(keys, key=last_checked)}
            for key, future in futures.items():
                try:
                    networks.append(result_or_stop(future, max(0.0, deadline - time.monotonic()), events=stops))
                except FutureTimeout:
                    unfinished.append(key)
                except GenerationCancelled:
                    raise
                except Exception as exc:  # a fault while checking one network is HAYAT's, not its cameras': named
                    log_swallowed(_log, f"checking camera network {key}", level=logging.WARNING)
                    broken[key] = f"{type(exc).__name__}: {exc}"[:200]
        finally:
            answered.set()
            pool.shutdown(wait=False, cancel_futures=True)  # the request under way finishes and records; no more
    from app.intelligence.feeds import BY_KEY
    for item in networks:
        item["title"] = BY_KEY[item["feed"]].title if item["feed"] in BY_KEY else item["feed"]
        item["state"] = network_state(item)
    networks.sort(key=lambda item: (STATE_ORDER.get(item["state"], 9), item["feed"]))
    checked, left_out = sum(item["checked"] for item in networks), sum(item["offline"] for item in networks)
    outage: dict[str, Any] = {"offline": True, "not_checked_offline": left_out} if left_out else {}
    if left_out and not checked:
        outage["error"] = "This computer is offline: no camera could be checked, and none is marked as not working."
    if unfinished:
        outage["not_checked_in_time"] = [BY_KEY[key].title if key in BY_KEY else key for key in unfinished]
    if broken:
        outage["not_checked_error"] = {BY_KEY[key].title if key in BY_KEY else key: error for key, error in broken.items()}
    return {"intelligence": True, "explore": "camera_check", "networks": networks, **outage,
            "checked": checked, "working": sum(item["working"] for item in networks),
            "undecoded": sum(item["undecoded"] for item in networks),
            "not_observed": sum(item["not_observed"] for item in networks),
            "seconds": round((now() - started).total_seconds(), 1),
            "source": "the publishers' own stills and stream playlists, fetched now",
            "basis": "A sample, not every camera. " + BASIS + " Cameras that failed are skipped for six hours when HAYAT "
                     "picks a camera to show, then tried again."}


#: How a still and a stream earn "working", said wherever a check is reported.
BASIS = ("A still counts as working when a real picture arrives, decodes in full and is not the publisher's "
         "'unavailable' card, a picture unchanged for hours, or one its publisher dates as old; a stream when a frame "
         "decoded from it shows a scene. A stream that only answers with a playlist is counted apart, as unconfirmed.")
STATE_ORDER = {"down": 0, "partly working": 1, "unconfirmed": 2, "working": 3, "nothing to check": 4}


def network_state(item: dict[str, Any]) -> str:
    """A network's state from what one check saw: streams without a decoded frame count neither way."""
    undecoded = item.get("undecoded", 0)
    failed = item["checked"] - item["working"] - undecoded
    if not item["checked"]:
        return "nothing to check"
    if failed <= 0:
        return "working" if item["working"] else "unconfirmed"
    if item["working"] == 0 and not undecoded:
        return "down"
    return "partly working"


#: Picture types a still may arrive as (Ottawa sends the non-standard image/jpg).
STILL_TYPES = {'image/jpeg', 'image/jpg', 'image/png', 'image/gif', 'application/octet-stream'}


def _still_verdict(manager: Any, feed: str, url: str,
                   previous: dict[str, Any] | None = None) -> tuple[bool, str, str]:
    """Fetch one still now and judge it like the viewer does (picture_state, judge_still), without keeping a preview.
    `previous` is the camera's last record, which tells a frozen picture from a live one."""
    try:
        if feed.startswith('cameras_txdot_'):
            resource = manager._txdot_snapshot(url)
        else:
            maximum = (4 if feed in ('cameras_nsw', 'cameras_toronto') else 2) * 1024 * 1024
            resource = manager.camera_fetcher.fetch(url, maximum, STILL_TYPES, timeout=25)
        original = bytes(resource.content)
        _content, card = picture_state(original, feed)
    except BrokenPicture as exc:
        return False, 'broken_picture', str(exc)[:300]
    except Exception as exc:  # every failure is a verdict, recorded; the sweep goes on
        text = f'{type(exc).__name__}: {exc}'
        if manager._offline_now(exc):  # this computer's outage: no verdict on the camera, and the sweep stops
            return False, 'offline', text[:300]
        return False, 'web_page' if 'text/html' in text else 'error', text[:300]
    return judge_still(card=card, digest=hashlib.sha256(original).hexdigest()[:16],
                       last_modified=last_modified(resource), previous=previous)


def check_every_camera(manager: Any, feed: str = "", *, recheck_hours: float = 6, streams: bool = True,
                       per_host: int = 2, workers: int = 24, progress: Callable[[int, int, int], None] | None = None,
                       stop: Any = None, decode_streams: bool = False) -> dict[str, Any]:
    """Every camera of every connected network (or of one network or network family): each still fetched now and
    judged, each stream's playlist probed, every result recorded so HAYAT shows working cameras first.

    Polite by construction: at most `per_host` requests at a time to any one publisher, on top of the fetcher's own
    pause between requests to the same host. Cameras checked within `recheck_hours` are skipped (0 checks all), so a
    stopped check resumes where it left off: every 200 verdicts are written as they come, so the store is the
    checkpoint. Streams are probed by playlist unless `decode_streams` (one FFmpeg frame each, far slower); a stream
    whose frame was not decoded is counted as unconfirmed, never as working."""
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
    counts = {"done": 0, "working": 0, "not_checked_error": 0}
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
                try:
                    answered = manager.stream_health(row, decode=decode_streams, timeout=10)  # records its own verdict
                except Exception:  # a fault in HAYAT's own check says nothing about the camera: not recorded, counted
                    log_swallowed(_log, f"checking the stream of camera {row['id']}", level=logging.WARNING)
                    with record_lock:
                        counts["not_checked_error"] += 1
                    return
                verdict = "offline" if answered is None else ""
                # Working only when a frame was decoded: an answering playlist alone is recorded as UNDECODED.
                ok = answered is not None and verified(manager.store.camera_health([record_id]).get(record_id))
            else:
                ok, verdict, detail = _still_verdict(manager, key, url, checked_before.get(record_id))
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
    try:
        # CALLER: each camera in a copy of this thread's context, which CameraSweep binds to whoever started the check
        # (their turn, so their robots.txt choice and the transfer log's attribution). A FRESH pool dropped both until
        # 2026-12-13, while the sample check (check_cameras) kept them. The sweep carries no turn's budgets or Stop: it
        # stops on `stop`.
        with concurrency.Pool(max_workers=max(1, workers), context=concurrency.CALLER) as pool:
            list(pool.map(run, jobs))
    finally:
        with record_lock:
            flush()  # verdicts already reached are kept, even if the run itself fails
    results = observed_since(manager.store.camera_health(sorted(processed)), started)
    from app.intelligence.feeds import BY_KEY
    summary: dict[str, dict[str, Any]] = {}
    for key, row, kind, _url, record_id in jobs:
        item = summary.setdefault(key, {"feed": key, "title": BY_KEY[key].title if key in BY_KEY else key,
                                        "cameras": len(networks[key]), "stills": 0, "streams": 0, "checked": 0,
                                        "working": 0, "undecoded": 0, "verdicts": {}, "examples": []})
        item["stills" if kind == "still" else "streams"] += 1
        record = results.get(record_id)
        if record is None:      # stopped before this camera was reached, or its check failed on HAYAT's side
            continue
        item["checked"] += 1
        item["working"] += int(verified(record))
        item["undecoded"] += int(record["verdict"] == UNDECODED)
        item["verdicts"][record["verdict"]] = item["verdicts"].get(record["verdict"], 0) + 1
        if not record["ok"] and len(item["examples"]) < 3:
            item["examples"].append(f"{row['title'][:60]}{' (video)' if kind == 'stream' else ''}: "
                                    f"{WORDS.get(record['verdict'], record['verdict'])}")
    networks_out = sorted(summary.values(), key=lambda item: (item["working"] / max(1, item["checked"]), item["feed"]))
    for item in networks_out:
        item["state"] = network_state(item)
    return {"intelligence": True, "explore": "camera_check", "every_camera": True, "networks": networks_out,
            "checked": sum(item["checked"] for item in networks_out),
            "working": sum(item["working"] for item in networks_out),
            "undecoded": sum(item["undecoded"] for item in networks_out),
            "not_checked_error": counts["not_checked_error"], "to_check": len(jobs), "skipped_recent": skipped,
            "stopped": bool(stop is not None and stop.is_set()) or offline.is_set(), "offline": offline.is_set(),
            "seconds": round((now() - started).total_seconds(), 1),
            "source": "the publishers' own stills and stream playlists, fetched now",
            "basis": "Every camera with a still or a stream, not a sample. " + BASIS
                     + f" Cameras checked in the last {recheck_hours:g} h were not asked again."}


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
        """Start the check in the background. It works for whoever started it, as a research job does: their identity
        (turn, session, explicit request) is bound on its thread, never the turn's budgets or Stop. It ends with
        stop(), Emergency stop or HAYAT closing (IntelligenceManager.stop)."""
        from app.execution import current_context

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
            self._thread = concurrency.thread(target=self._run, args=(feed, recheck_hours, streams, current_context()),
                                            name="hayat-camera-sweep", daemon=True, context=concurrency.FRESH)
            self._thread.start()
        return {**self.status(), "just_started": True}

    def _progress(self, done: int, total: int, working: int) -> None:
        self.progress = {"done": done, "total": total, "working": working}

    def _run(self, feed: str, recheck_hours: float, streams: bool, context: Any = None) -> None:
        from app.execution import execution_scope

        try:
            with execution_scope(context=context):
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
    if value.get("undecoded"):
        lines.append(f"{value['undecoded']:,} more stream{'s answer' if value['undecoded'] != 1 else ' answers'} with a "
                     "playlist, but no frame was decoded, so they are not counted as working.")
    if value.get("not_observed"):
        lines.append(f"{value['not_observed']:,} camera check{'s' if value['not_observed'] != 1 else ''} ended before a "
                     "verdict was recorded; their older results are not counted as new ones.")
    if value.get("not_checked_error"):
        failed = value["not_checked_error"]
        names = ", ".join(failed) if isinstance(failed, dict) else ""
        count = len(failed) if isinstance(failed, dict) else int(failed)
        lines.append(f"{count:,} {'network' if isinstance(failed, dict) else 'check'}{'s' if count != 1 else ''} could "
                     f"not be checked because of a fault on HAYAT's side" + (f": {names}" if names else "")
                     + ". Nothing was recorded against those cameras.")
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
        mark = {"working": "✓", "down": "✗", "unconfirmed": "?"}.get(item["state"], "◐")
        lines.append(f"{mark} {item['title']}: {item['working']}/{item['checked']} working" + (f" — {problems}" if problems else ""))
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
