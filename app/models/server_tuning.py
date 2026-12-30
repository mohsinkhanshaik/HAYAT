"""How HAYAT's own model server reads a prompt fastest on this computer: measured here, not guessed.

HAYAT's brain is larger than most graphics cards' memory, so part of every layer works from ordinary memory. To read a
prompt the server may copy those parts to the card first and work on them there, or read with them where they are. It
copies for every piece of 32 tokens or more unless it is told otherwise, and each copy takes the same time however
little there is to read. Measured on 2026-12-21 (RTX 5060 Laptop with 8 GB, Ryzen 9 9955HX, Qwen4-35B-A3B on Ollama
0.40.21), the seconds before the first word for the new part of a message:

    new tokens        90    270    420    620    940   2,000
    always copying  1.72   2.46   2.63   2.90   3.20    6.80
    never copying   0.50   0.87   1.14   1.49   2.06    4.25

With a slower processor or a faster card the copy pays for itself from some length on, so every computer is measured:
the same readings with and without the copy, each on a server of its own beside the one HAYAT uses, about two minutes
altogether. The length from which copying pays is kept in ``data/memory/model_server.json`` and used from the next
start of HAYAT's server (app/portable.py ``environment``). Until a computer is measured, the server's own default stays.
"""
from __future__ import annotations

import json
import logging
import os
import random
import re
import socket
import subprocess
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from app.http_trust import verify_for
from app import concurrency, portable
from app.logging import log_swallowed

_log = logging.getLogger(__name__)

#: Copy for every piece of a prompt (the server's own default), or for none: larger than any piece the brain reads.
ALWAYS, NEVER = 32, 2048
#: Words of new text per reading, about 90 to 2,000 tokens: what a message adds, from "and in Germany?" to a page.
SIZES = (60, 180, 420, 700, 1300)
REPEATS = 2
#: A gain smaller than this is noise; the server's default stays then.
WORTH = 0.05
TOOL = "brain_speed_measure"
ProgressLine = Callable[[str], None]


def cut_off(copying: Sequence[tuple[int, float]], staying: Sequence[tuple[int, float]]) -> int:
    """The number of tokens from which copying reads faster, out of the same readings made both ways.

    ``copying`` and ``staying`` are (tokens, seconds) pairs in rising order of tokens. Copying must win at a length and
    at every longer one; the cut-off lies halfway to the last length where it lost."""
    pairs = list(zip(copying, staying))
    if not pairs:
        return ALWAYS
    first = len(pairs)
    for index in range(len(pairs) - 1, -1, -1):
        (_, with_copy), (_, without) = pairs[index]
        if with_copy < without * (1 - WORTH):
            first = index
        else:
            break
    if first == len(pairs):
        gain = sum(seconds for _, seconds in copying) - sum(seconds for _, seconds in staying)
        return NEVER if gain > WORTH * sum(seconds for _, seconds in copying) else ALWAYS
    if first == 0:
        return ALWAYS
    return max(ALWAYS, round((pairs[first - 1][0][0] + pairs[first][0][0]) / 2 / 32) * 32)


def _words(root: Path) -> list[str]:
    """Ordinary English to read: HAYAT's own guide. Made-up words would be split into more tokens and read slower."""
    text = " ".join(path.read_text(encoding="utf-8", errors="replace")
                    for path in (root / "README.md", root / "docs" / "how-to-use-hayat.md") if path.is_file())
    return re.sub(r"[|#*`\[\]()<>_=-]+", " ", text).split()


def readings(post: Callable[[dict[str, Any]], dict[str, Any]], words: Sequence[str], *, sizes: Sequence[int] = SIZES,
             repeats: int = REPEATS, pause: float = 0.5) -> list[tuple[int, float]]:
    """(tokens, seconds) to read each amount of new text after a prompt the server has kept, as a message's reply does."""
    if len(words) < 2 * max(sizes):
        raise ValueError("HAYAT's guide is missing, so there is no text to measure with.")
    choose = random.Random(7)  # noqa: S311 -- which passage is read next, the same for both ways

    def passage(count: int) -> str:
        at = choose.randrange(0, len(words) - count)
        return " ".join(words[at:at + count])

    kept = "<|im_start|>system\nYou are a careful writer.\n" + passage(max(sizes)) + "<|im_end|>\n<|im_start|>user\n"
    post({"prompt": kept})
    post({"prompt": kept + "Say ok.<|im_end|>\n<|im_start|>assistant\n"})
    found: list[tuple[int, float]] = []
    for size in sizes:
        rows = []
        for _ in range(repeats):
            time.sleep(pause)
            answer = post({"prompt": kept + passage(size) + "<|im_end|>\n<|im_start|>assistant\n"})
            read = int(answer.get("prompt_eval_count") or 0) - int(answer.get("prompt_eval_cached_count") or 0)
            rows.append((max(1, read), int(answer.get("prompt_eval_duration") or 0) / 1e9))
        found.append((round(sum(count for count, _ in rows) / len(rows)), round(min(seconds for _, seconds in rows), 3)))
    return found


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@contextmanager
def server_with(settings: dict[str, str], root: Path = portable.ROOT, *, timeout: float = 45) -> Iterator[str]:
    """A second copy of HAYAT's model server with these settings, on a free port of this computer, then stopped."""
    import httpx

    port = _free_port()
    url = f"http://127.0.0.1:{port}"
    env = {**os.environ, **portable.environment(root), "OLLAMA_HOST": f"127.0.0.1:{port}", **settings}
    process = subprocess.Popen([str(portable.ollama_executable(root)), "serve"], cwd=str(root), env=env,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        until = time.monotonic() + timeout
        while True:
            try:
                httpx.get(f"{url}/api/version", timeout=2, trust_env=False, verify=verify_for(url)).raise_for_status()
                break
            except httpx.HTTPError:
                if process.poll() is not None or time.monotonic() > until:
                    raise RuntimeError("A second copy of HAYAT's model server did not start, so nothing was measured.") from None
                time.sleep(0.25)
        yield url
    finally:
        if process.poll() is None:
            if os.name == "nt":  # with the runner it started for the brain
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            else:
                process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()


def _post(url: str, model: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Sends one reading to the server; Stop ends the wait at once (the server itself is stopped right after)."""
    import httpx

    from app.models.streaming import result_or_stop

    def ask(body: dict[str, Any]) -> dict[str, Any]:
        response = httpx.post(f"{url}/api/generate", timeout=300, trust_env=False, verify=verify_for(url), json={
            "model": model, "stream": False, "raw": True, "keep_alive": "5m", **body,
            "options": {"num_ctx": portable.CONTEXT_LENGTH, "num_predict": 1, "temperature": 0}})
        response.raise_for_status()
        return response.json()

    def send(body: dict[str, Any]) -> dict[str, Any]:
        pool = concurrency.Pool(max_workers=1, thread_name_prefix="hayat-reading-speed", context=concurrency.CALLER)
        try:
            return result_or_stop(pool.submit(ask, body))
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    return send


def measure(model: str, root: Path = portable.ROOT, *, server: Any = server_with, post: Any = _post,
            progress: ProgressLine = lambda line: None, disturbed: Callable[[], bool] = lambda: False,
            pause: float = 0.5) -> dict[str, Any]:
    """Read the same passages with and without copying, keep the faster way for the next start, and say what was found.

    ``disturbed`` is asked after each half: when HAYAT's own server worked meanwhile, the two shared the graphics card
    and the times mean nothing, so nothing is changed."""
    if server is server_with and not portable.complete(root):
        raise RuntimeError("HAYAT's own model server is not in its folder (runtime/), so there is nothing to set. A model "
                           "server installed on the computer keeps its own settings.")
    words = _words(root)
    found: dict[int, list[tuple[int, float]]] = {}
    for number, setting in enumerate((ALWAYS, NEVER), 1):
        progress(f"Measuring how HAYAT's brain reads fastest: {number} of 2 (about a minute each)")
        with server({portable.COPY_FROM: str(setting)}, root) as url:
            found[setting] = readings(post(url, model), words, pause=pause)
        if disturbed():
            raise RuntimeError("HAYAT's brain was used while I measured, so the times say nothing. The setting stays as it "
                               "was; ask again when you don't need me for two minutes.")
    best = cut_off(found[ALWAYS], found[NEVER])
    kept = portable.server_settings(root)
    result = {"model": model, "weights": portable.weights_of(model, root), "copy_from_tokens": best, "measured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
              "computer": portable.this_computer(),
              "readings": [{"tokens": tokens, "copied_seconds": copied, "in_place_seconds": stayed}
                           for (tokens, copied), (_, stayed) in zip(found[ALWAYS], found[NEVER])]}
    portable.save_server_settings(result, root)
    return {**result, "changed": portable.server_settings(root) != kept}


def report_lines(result: dict[str, Any]) -> list[str]:
    """What the measurement found, in the owner's words."""
    rows, best = result["readings"], int(result["copy_from_tokens"])
    middle = rows[len(rows) // 2]
    way = ("reads with the brain's parts where they are, in ordinary memory, and never copies them to the graphics card first"
           if best >= NEVER else "copies the brain's parts to the graphics card before it reads, as it does by default"
           if best <= ALWAYS else f"copies the brain's parts to the graphics card only for {best} new tokens or more")
    lines = [f"On this computer HAYAT's model server {way}: "
             + ("that is the fastest way here." if best > ALWAYS else "nothing else was faster here."),
             f"Reading {middle['tokens']:,} new tokens takes {middle['in_place_seconds']:.1f} s in place and "
             f"{middle['copied_seconds']:.1f} s with the copy."]
    lines += [f"- {row['tokens']:,} tokens: {row['in_place_seconds']:.2f} s in place, {row['copied_seconds']:.2f} s with the copy"
              for row in rows]
    lines.append("The setting is used from the next start of HAYAT." if result.get("changed")
                 else "That is the setting HAYAT already uses.")
    return lines


def _exchanged(root: Path) -> bool:
    try:
        return portable.other_brain(json.loads((root / portable.SERVER_SETTINGS).read_text(encoding="utf-8")), root)
    except (OSError, ValueError, AttributeError):
        return False


def standing_line(root: Path = portable.ROOT) -> str:
    """The setting in use and when it was measured, for the Studio."""
    kept = portable.server_settings(root)
    if not kept:
        return (f"How fast the brain reads has not been measured {'since it was exchanged' if _exchanged(root) else 'on this computer yet'}; its model server uses its own "
                "default. Measuring takes about two minutes, and the brain is not available meanwhile.")
    tokens = int(kept[portable.COPY_FROM])
    try:
        when = datetime.fromisoformat(json.loads((root / portable.SERVER_SETTINGS).read_text(encoding="utf-8"))["measured_at"])
        day = f", measured on {when.day} {when:%B %Y}"
    except (OSError, ValueError, KeyError, TypeError):
        day = ""
    way = ("reads with the brain's parts in ordinary memory" if tokens >= NEVER else "copies the brain's parts to the graphics card "
           "before reading" if tokens <= ALWAYS else f"copies the brain's parts to the graphics card for {tokens} new tokens or more")
    return f"Fastest on this computer{day}: the model server {way}."


# ------------------------------------------------------------------------------------------------ in a running HAYAT
def measure_here(runtime: Any, *, progress: ProgressLine = lambda line: None) -> dict[str, Any]:
    """Measure in a running HAYAT: its brain gives up the graphics card for that time and is loaded again afterwards."""
    import httpx

    from app.resources import heavy

    provider = getattr(runtime, "model", None)
    model, url = str(getattr(provider, "model", "") or ""), str(getattr(provider, "base_url", "") or "").rstrip("/")
    if getattr(provider, "name", "") != "ollama" or url != portable.base_url():
        raise RuntimeError("HAYAT is not using the model server in its own folder now, so there is nothing to set.")

    def loaded() -> list[str]:
        rows = httpx.get(f"{url}/api/ps", timeout=5, trust_env=False, verify=verify_for(url)).json().get("models") or []
        return [str(row.get("name") or row.get("model") or "") for row in rows if row.get("size_vram") != 0]

    window = {"num_ctx": int(getattr(provider, "num_ctx", 0) or portable.CONTEXT_LENGTH)}
    with heavy("Measuring how fast the brain reads"):
        for name in loaded():
            httpx.post(f"{url}/api/generate", timeout=30, trust_env=False, verify=verify_for(url), json={"model": name, "keep_alive": 0})
        try:
            result = measure(model, progress=progress, disturbed=lambda: any(model in name for name in loaded()))
        finally:
            try:
                httpx.post(f"{url}/api/generate", timeout=180, trust_env=False, verify=verify_for(url), json={
                    "model": model, "keep_alive": getattr(provider, "keep_alive", "10m"), "options": window})
                from app.models.prompt_cache import PRIMER

                PRIMER.reloaded(url, model)
            except httpx.HTTPError:
                log_swallowed(_log, "loading HAYAT's brain again after measuring; the next message loads it")
    return {**result, "message": "\n".join(report_lines(result))}


_ASKED = re.compile(
    r"(?i)\b(?:measure|test|check|tune|optimi[sz]e|calibrate)\s+(?:how\s+fast\s+)?(?:your|hayat'?s?|the)\s+"
    r"(?:own\s+)?(?:brain|model\s+server|model|reading)(?:'s)?(?:\s+(?:reads?|reading|server))?(?:\s+(?:speed|setting))?"
    r"(?:\s+(?:on|for)\s+(?:this|my)\s+(?:computer|laptop|pc|machine))?\s*[.!?]*$")
_FASTER = re.compile(
    r"(?i)^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:make\s+yourself|tune\s+yourself|get\s+yourself)\s+"
    r"(?:to\s+)?(?:answer\s+|reply\s+|read\s+)?(?:faster|quicker)\s+(?:on|for)\s+(?:this|my)\s+"
    r"(?:computer|laptop|pc|machine)\s*[.!?]*$")


_TAIL = r"(?:\s+(?:again|now|please|(?:on|for)\s+(?:this|my)\s+(?:computer|laptop|pc|machine)))*\s*[.!?]*$"
#: "Measure your speed", "test how fast you read", "run a speed test on yourself": reading is what is measured. How fast the brain writes is counted with every
#: answer and told by app/self_knowledge.py. "Measure your speed" went to the brain, which only thought about it (live, 2026-12-24).
_ITS_SPEED = re.compile(
    r"(?i)\b(?:measure|test|check|benchmark|find\s+out)\s+(?:(?:your|hayat['’]?s)\s+(?:own\s+)?(?:(?:reading|thinking|answering|response|reply)\s+)?speed"
    r"|how\s+(?:fast|quick(?:ly)?)\s+(?:you|hayat)\s+(?:are|is|reads?|thinks?|works?|answers?|repl(?:y|ies)|responds?|can\s+(?:read|think|work|answer|reply|respond)))" + _TAIL
    + r"|(?i:\b(?:run|do|make)\s+a\s+speed\s+(?:test|check|measurement)\s+(?:on|of|for)\s+(?:yourself|your\s+(?:own\s+)?brain|hayat))" + _TAIL)
#: "How do you measure your speed?", "don't measure it now": talk about it, no order.
_NO_ORDER = re.compile(r"(?i)^\W*(?:how|why|when|did|does|have|has|what|should|do\s+(?:you|i|we|not))\b|\b(?:don['’]?t|do\s+not|never|stop)\b")


def asks_to_measure(text: str) -> bool:
    """Whether HAYAT is told to measure how fast its brain reads. "Test your brain" and "check the model" may mean anything."""
    value = str(text)
    if _NO_ORDER.search(value):
        return False
    if _ITS_SPEED.search(value) or _FASTER.search(value):
        return True
    found = _ASKED.search(value)
    return found is not None and (re.match(r"(?i)test|check", found[0]) is None or re.search(r"(?i)\b(?:fast|speed|read(?:s|ing)?|setting)\b", found[0]) is not None)


def reading_speed(root: Path = portable.ROOT) -> tuple[float, str] | None:
    """(new tokens the brain reads a second, the day that was measured), from the longest text measured; None before the first measurement."""
    kept = portable.server_settings(root)
    if not kept:
        return None
    try:
        record = json.loads((root / portable.SERVER_SETTINGS).read_text(encoding="utf-8"))
        longest = max(record["readings"], key=lambda row: row["tokens"])
        seconds = longest["copied_seconds" if longest["tokens"] >= int(kept[portable.COPY_FROM]) else "in_place_seconds"]
        when = datetime.fromisoformat(record["measured_at"])
        return longest["tokens"] / seconds, f"{when.day} {when:%B %Y}"
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError):
        return None


def direct_plan(text: str, names: Any) -> dict[str, Any] | None:
    """One planner step when the owner asks HAYAT to find its fastest setting on this computer."""
    if TOOL not in set(names) or not asks_to_measure(text):
        return None
    return {"description": "Measure how HAYAT's brain reads fastest on this computer.", "tool": TOOL, "arguments": {},
            "expected": {"type": "tool_success"}, "max_retries": 0}


def register_speed_tool(registry: Any, runtime: Any) -> None:
    registry.register(
        TOOL,
        "Measure how HAYAT's own model server reads a prompt fastest on this computer and keep that setting for its next "
        "start. HAYAT's brain is unloaded for about two minutes meanwhile and loaded again afterwards.",
        {"type": "object", "properties": {}, "additionalProperties": False}, "medium", "filesystem_write_project",
        lambda: measure_here(runtime))
