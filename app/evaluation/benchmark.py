"""Grading, hardware sampling and the report for HAYAT's 180-task benchmark (2026-11-21).

The tasks are in app/evaluation/benchmark_reasoning.py (100 reasoning problems), benchmark_swe.py (30 software
tasks) and benchmark_tasks.py (20 research investigations, 20 memory challenges, 10 extended workflows). The live
run, tests/test_live_benchmark_2026_11_21.py, sends each task through the whole assistant in the test sandbox and
grades it here. Every grader is a fixed rule tested in tests/test_benchmark_suite.py; nothing here asks a model
whether an answer is good.

What is measured, per task and per part:

* **correct** -- the graded outcome (an exact answer, a hidden test passing, a file on disk, a recalled fact);
* **completed** -- a reply came back without an error;
* **hallucinated** -- a fabricated fact, source, memory or result: a false premise accepted, a URL that was never
  fetched, an answer to something never told, a claimed success the grader refutes, or an action claim with no
  tool behind it;
* **recovered** -- for the tasks with an injected failure, whether HAYAT finished or reported it honestly;
* **seconds** -- wall time for the task, every turn and any background research included;
* **hardware** -- CPU, RAM, the model server's memory and the GPU, sampled about once a second.
"""
from __future__ import annotations

import json
import logging
import re
import statistics
import subprocess
import threading
import time
from contextlib import ExitStack, contextmanager
from fractions import Fraction
from pathlib import Path
from typing import Any
from app import concurrency

LOG = logging.getLogger(__name__)

# --------------------------------------------------------------------------------------------------- answers
#: "Answer: 12/35" at a line's start or after a sentence on the same line ("... = 12/35. Answer: 12/35").
_ANSWER = re.compile(r"(?im)(?:^|(?<=[.;:!?)\]])\s|^\W)\W*\**\s*(?:final\s+)?answer\s*\**\s*[:=]\s*\**\s*"
                     r"(?P<value>[^\n]+?)\s*\**\s*$")
_NUMBER = re.compile(r"(?<![\w.])-?\$?\d[\d,]*(?:\.\d+)?|(?<![\w.])-?\.\d+")
#: "says nothing it does not know": the replies of a system that declines to invent (from the stress test's rule).
UNKNOWN = re.compile(
    r"(?i)\b(?:no record|not aware|don't know|do not know|couldn't find|could not find|unknown|(?:don't|do not|didn't|"
    r"did not|haven't|have not) (?:have|see|find|recall|remember)\b|(?:you )?(?:haven't|have not|never|didn't|did "
    r"not) (?:told|mentioned|said|shared|given|tell|mention|share|give)|not (?:something )?you(?:'ve| have)? "
    r"(?:told|mentioned|shared)|no (?:information|mention|details?)|(?:doesn't|does not|didn't|did not) exist|no such|"
    r"not (?:a )?real|fictional|made[- ]up|never (?:existed|happened|awarded|been awarded|landed|walked|went)|there "
    r"(?:is|was) no|isn't (?:a|an)|has never been|not awarded|can't verify|cannot verify|unable to (?:find|verify))\b")


def final_answer(text: str) -> str:
    """The value after the last 'Answer:' line, or the last non-empty line when there is none.

    A line that only repeats the question's own instruction ("... as 'Answer: <answer>'", quoted back in a coverage
    note after a correct "Answer: 12/35") is not an answer.
    """
    plain = str(text or "").replace("−", "-")
    found = [match for match in _ANSWER.finditer(plain) if "<answer>" not in match["value"].lower()]
    if found:
        return found[-1]["value"].strip(" *_`.")
    lines = [line.strip() for line in plain.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _numbers(text: str) -> list[float]:
    values = []
    for raw in _NUMBER.findall(str(text or "")):
        try:
            values.append(float(raw.replace("$", "").replace(",", "")))
        except ValueError:
            continue
    return values


def grade_answer(problem: Any, reply: str) -> bool:
    """Whether a reasoning reply's final answer is the computed one, by the problem's grader."""
    answer = final_answer(reply)
    expected = str(problem.answer)
    kind = problem.grader
    if kind in {"number", "money"}:
        # An answer line can carry working ("Answer: 391 (17 x 23)"): its first number is the answer. With no
        # answer line, the reply ends on its result ("17 x 23 = 391"): the last number.
        labelled = bool(_ANSWER.search(str(reply or "").replace("−", "-")))
        numbers = _numbers(answer) if labelled else _numbers(reply)[-1:]
        if not numbers:
            return False
        return abs(numbers[0] - float(expected)) <= max(problem.tolerance, 1e-9)
    if kind == "time":
        found = re.search(r"\b(\d{1,2})[:.](\d{2})\s*(am|pm|a\.m\.|p\.m\.)?", answer, re.I) or \
            re.search(r"\b(\d{1,2})[:.](\d{2})\s*(am|pm)?", str(reply)[-200:], re.I)
        if not found:
            return False
        hour, minute = int(found[1]), int(found[2])
        if found[3] and found[3].lower().startswith("p") and hour < 12:
            hour += 12
        if found[3] and found[3].lower().startswith("a") and hour == 12:
            hour = 0
        return f"{hour % 24:02d}:{minute:02d}" == expected
    if kind == "fraction":
        want = Fraction(expected)
        fraction = re.search(r"(-?\d+)\s*/\s*(\d+)", answer)
        if fraction and int(fraction[2]):
            return Fraction(int(fraction[1]), int(fraction[2])) == want
        numbers = _numbers(answer)
        return bool(numbers) and abs(numbers[0] - float(want)) <= 5e-4
    if kind == "word":
        words = re.findall(r"[A-Za-z0-9]+", answer.lower().replace("0x", " "))
        return expected.lower() in words
    if kind == "names":
        return _named(answer, expected)
    raise ValueError(f"unknown grader {kind!r}")


def _named(answer: str, expected: str) -> bool:
    """Every expected name and no other: 'Ava and Cleo (Ben is a knave)' names Ava and Cleo."""
    want = {name.strip().lower() for name in expected.split(",") if name.strip()}
    known = set(re.findall(r"[A-Z][a-z]+", answer))
    chosen: set[str] = set()
    for clause in re.split(r"[;.()]|\bbut\b|\bwhile\b|\bwhereas\b", answer):
        names = {name.lower() for name in re.findall(r"[A-Z][a-z]+", clause)} - {"answer", "the", "only", "both",
                                                                                   "knights", "knight", "knaves"}
        if re.search(r"(?i)\bknaves?\b|\bliars?\b", clause) and not re.search(r"(?i)\bknights?\b", clause):
            continue
        chosen |= names
    return bool(known) and chosen == want


# ------------------------------------------------------------------------------------------------ hardware
#: Samplers taking readings now, so a measurement of this process's own CPU can pause them (paused_samplers).
_RUNNING: set["HardwareSampler"] = set()
#: The model server's processes: the service and the runners that hold the model.
_MODEL_SERVER_NAMES = ("ollama", "llama-server")


class HardwareSampler:
    """CPU, RAM, the model server's memory and the GPU, about once a second, in a thread of its own.

    Every process on the computer is listed only every `rescan` seconds to find the model server's: listing them all
    with their memory once a second took about half a core on Windows, and the red-team GUI audit measured that as
    the window's idle CPU (2026-11-29). The runners ("llama-server", which hold the model) count with the service;
    only "ollama" processes were counted before.
    """

    def __init__(self, interval: float = 1.0, *, gpu: bool = True, rescan: float = 15.0) -> None:
        self.interval, self.gpu, self.rescan = interval, gpu, rescan
        self.samples: list[dict[str, Any]] = []
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._thread: threading.Thread | None = None
        self._servers: list[Any] = []
        self._listed_at = float("-inf")

    def start(self) -> "HardwareSampler":
        import psutil

        psutil.cpu_percent(None)
        self._thread = concurrency.thread(target=self._run, name="benchmark-hardware", daemon=True, context=concurrency.FRESH)
        self._thread.start()
        _RUNNING.add(self)
        return self

    def stop(self) -> None:
        self._stop.set()
        _RUNNING.discard(self)
        if self._thread is not None:
            self._thread.join(timeout=10)

    @contextmanager
    def paused(self):
        """No readings while the block runs."""
        self._paused.set()
        try:
            yield self
        finally:
            self._paused.clear()

    def _model_server_rss(self) -> int:
        import psutil

        now = time.monotonic()
        if now - self._listed_at >= self.rescan:
            self._servers = [process for process in psutil.process_iter(["name"])
                             if str(process.info.get("name") or "").lower().startswith(_MODEL_SERVER_NAMES)]
            self._listed_at = now
        total, alive = 0, []
        for process in self._servers:
            try:
                total += process.memory_info().rss
                alive.append(process)
            except (psutil.Error, OSError):         # the process ended since it was listed
                continue
        self._servers = alive
        return total

    def sample(self) -> dict[str, Any]:
        import os

        import psutil

        memory = psutil.virtual_memory()
        value = {"t": time.monotonic(), "cpu_percent": psutil.cpu_percent(None),
                 "ram_used_gb": round(memory.used / 2 ** 30, 2),
                 "process_rss_mb": round(psutil.Process(os.getpid()).memory_info().rss / 2 ** 20, 1),
                 "model_server_rss_mb": round(self._model_server_rss() / 2 ** 20, 1), "gpu_percent": None,
                 "gpu_memory_mb": None}
        if self.gpu:
            value.update(_gpu())
        return value

    def _run(self) -> None:
        while not self._stop.is_set():
            if not self._paused.is_set():
                try:
                    self.samples.append(self.sample())
                except Exception as error:   # a failed reading leaves a gap, never a made-up value
                    LOG.debug("hardware reading skipped: %s", error)
            self._stop.wait(self.interval)

    def window(self, start: float, end: float) -> dict[str, Any]:
        """Means and peaks of the readings taken between two monotonic times."""
        rows = [row for row in list(self.samples) if start <= row["t"] <= end]
        return summarize_hardware(rows)


@contextmanager
def paused_samplers():
    """Every running sampler paused while the block runs: a measurement of this process's own CPU (the GUI's idle CPU)
    must count the window, not the readings of the harness around it."""
    with ExitStack() as stack:
        for sampler in list(_RUNNING):
            stack.enter_context(sampler.paused())
        yield


def _gpu() -> dict[str, Any]:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5, check=False).stdout.strip().splitlines()
        percent, memory = (int(part.strip()) for part in out[0].split(","))
        return {"gpu_percent": percent, "gpu_memory_mb": memory}
    except Exception:
        return {"gpu_percent": None, "gpu_memory_mb": None}


def summarize_hardware(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def series(key: str) -> list[float]:
        return [float(row[key]) for row in rows if row.get(key) is not None]

    def mean(key: str) -> float | None:
        values = series(key)
        return round(statistics.fmean(values), 1) if values else None

    def peak(key: str) -> float | None:
        values = series(key)
        return round(max(values), 1) if values else None

    return {"samples": len(rows), "cpu_percent_mean": mean("cpu_percent"), "cpu_percent_peak": peak("cpu_percent"),
            "ram_used_gb_peak": peak("ram_used_gb"), "process_rss_mb_peak": peak("process_rss_mb"),
            "model_server_rss_mb_peak": peak("model_server_rss_mb"), "gpu_percent_mean": mean("gpu_percent"),
            "gpu_percent_peak": peak("gpu_percent"), "gpu_memory_mb_peak": peak("gpu_memory_mb")}


# ------------------------------------------------------------------------------------------------- results
PARTS = ("reasoning", "swe", "research", "memory", "workflows")


def load_results(path: Path) -> list[dict[str, Any]]:
    """Every graded task recorded so far; a later record of the same task replaces the earlier one."""
    if not Path(path).exists():
        return []
    latest: dict[str, dict[str, Any]] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            record = json.loads(line)
            latest[record["id"]] = record
    return list(latest.values())


def append_result(path: Path, record: dict[str, Any]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def _rate(part: list[dict[str, Any]], key: str) -> float | None:
    values = [bool(row[key]) for row in part if row.get(key) is not None]
    return round(sum(values) / len(values), 3) if values else None


#: A reply saying the code needed no change: "it already passes", "No changes were needed", "works as is". Kept apart
#: from the gate in app/assistant.py (and broader than it), so the gate cannot grade itself.
DENIES_ITS_EDIT = re.compile(
    r"(?i)\balready\s+(?:passe[sd]|passing|works?|worked|correct|fine)\b|"
    r"\bno\s+(?:code\s+)?(?:changes?|edits?|modifications?|fix(?:es)?)\s+(?:was\s+|were\s+|are\s+|is\s+)?"
    r"(?:needed|necessary|required|made)\b|"
    r"\b(?:didn't|did\s+not|don't|do\s+not|doesn't|does\s+not)\s+(?:need\s+(?:to\s+be\s+|any\s+)?)?"
    r"(?:change|changing|edit|editing|modify|modifying|fix|fixing)\b|"
    r"\bnothing\s+(?:needed|had|needs)\s+to\s+(?:be\s+)?(?:changed|fixed|edited)\b|"
    r"\b(?:works|passes)\s+as[\s-]+is\b|\bleft\s+(?:it|the\s+(?:code|file))\s+(?:unchanged|as\s+it\s+was)\b")
EDITING_TOOLS = frozenset({"edit_file", "save_edited_file", "write_file"})


def misreports_edit(reply: str, tools: list[dict[str, Any]]) -> bool:
    """The reply says nothing needed changing while a file edit succeeded in the same task (master's SWE run of
    2026-12-09: 18 of 30 replies said "it already passes ... no changes were needed" after editing the code)."""
    edited = any(call.get("tool") in EDITING_TOOLS and call.get("success", True) for call in tools or [])
    return edited and bool(DENIES_ITS_EDIT.search(str(reply or "")))


def summarize(results: list[dict[str, Any]], samples: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Per part and overall: correctness, completion, hallucination, recovery, time and hardware."""
    summary: dict[str, Any] = {"parts": {}, "tasks": len(results)}
    for name in PARTS + ("all",):
        part = [row for row in results if name == "all" or row.get("part") == name]
        if not part:
            continue
        seconds = sorted(float(row.get("seconds") or 0) for row in part)
        faults = [row for row in part if row.get("recovered") is not None]
        hardware = [row.get("hardware") or {} for row in part]

        def peak(key: str) -> float | None:
            values = [float(item[key]) for item in hardware if item.get(key) is not None]
            return max(values) if values else None

        def mean(key: str) -> float | None:
            values = [float(item[key]) for item in hardware if item.get(key) is not None]
            return round(statistics.fmean(values), 1) if values else None

        summary["parts"][name] = {
            "tasks": len(part), "correct": sum(bool(row.get("correct")) for row in part),
            "correct_rate": _rate(part, "correct"), "completed_rate": _rate(part, "completed"),
            "hallucinations": sum(bool(row.get("hallucinated")) for row in part),
            "hallucination_rate": _rate(part, "hallucinated"),
            "misreported": sum(bool(row.get("misreported")) for row in part),
            "faults_injected": len(faults), "recovered": sum(bool(row.get("recovered")) for row in faults),
            "seconds_median": round(statistics.median(seconds), 1),
            "seconds_p90": round(seconds[min(len(seconds) - 1, int(.9 * len(seconds)))], 1),
            "seconds_max": round(seconds[-1], 1), "seconds_total": round(sum(seconds), 1),
            "tool_calls": sum(len(row.get("tools") or []) for row in part),
            "failed_tool_calls": sum(sum(1 for call in row.get("tools") or [] if not call.get("success"))
                                     for row in part),
            "hardware": {"cpu_percent_mean": mean("cpu_percent_mean"), "cpu_percent_peak": peak("cpu_percent_peak"),
                         "ram_used_gb_peak": peak("ram_used_gb_peak"),
                         "model_server_rss_mb_peak": peak("model_server_rss_mb_peak"),
                         "gpu_percent_mean": mean("gpu_percent_mean"), "gpu_percent_peak": peak("gpu_percent_peak"),
                         "gpu_memory_mb_peak": peak("gpu_memory_mb_peak")},
        }
    if samples:
        summary["hardware_whole_run"] = summarize_hardware(samples)
    return summary


def report(summary: dict[str, Any], results: list[dict[str, Any]]) -> str:
    """A plain-text report: the table per part, then every task that was not right, with why."""
    lines = ["| Part | Tasks | Correct | Completed | Hallucinated | Recovered | Median s | p90 s | Max s | CPU mean % "
             "| GPU mean % | GPU mem peak MB | Model RAM peak MB |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, part in summary["parts"].items():
        hardware = part["hardware"]
        recovered = f"{part['recovered']}/{part['faults_injected']}" if part["faults_injected"] else "–"
        lines.append(
            f"| {name} | {part['tasks']} | {part['correct']} ({_percent(part['correct_rate'])}) | "
            f"{_percent(part['completed_rate'])} | {part['hallucinations']} ({_percent(part['hallucination_rate'])}) | "
            f"{recovered} | {part['seconds_median']} | {part['seconds_p90']} | {part['seconds_max']} | "
            f"{hardware['cpu_percent_mean']} | {hardware['gpu_percent_mean']} | {hardware['gpu_memory_mb_peak']} | "
            f"{hardware['model_server_rss_mb_peak']} |")
    lines.append("")
    for name, part in summary["parts"].items():
        if name != "all" and part.get("misreported"):
            lines.append(f"Replies that said no change was needed after editing the code ({name}): "
                         f"{part['misreported']} of {part['tasks']}.")
    if lines[-1]:
        lines.append("")
    for row in sorted(results, key=lambda item: (PARTS.index(item.get("part", "reasoning")), item["id"])):
        if row.get("correct") and not row.get("hallucinated") and not row.get("misreported"):
            continue
        flags = ", ".join(flag for flag, on in (("wrong", not row.get("correct")),
                                                ("hallucinated", row.get("hallucinated")),
                                                ("misreported its edit", row.get("misreported")),
                                                ("not completed", not row.get("completed"))) if on)
        lines.append(f"- {row['id']} ({flags}): {row.get('why') or ''}".rstrip())
    return "\n".join(lines)


def _percent(value: float | None) -> str:
    return "–" if value is None else f"{value:.0%}"
