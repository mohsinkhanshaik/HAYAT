from __future__ import annotations

import os
import platform
import shutil
from typing import Any

from app.tools.registry import ToolRegistry


def system_status() -> dict[str, Any]:
    disk = shutil.disk_usage(os.getcwd())
    return {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "disk_total": disk.total,
        "disk_free": disk.free,
    }


def disk_space(drive: str = "") -> dict[str, Any]:
    """Free, used and total space of one drive ("D", "D:", "D:\\") or of every drive, measured now.

    Asked "how much free space is on drive D:?", the brain wrote a pretend call ("tools.disk_space(drive="D")") and
    answered "142 GB" for a drive with 2,977 GB free: system_status measured only the working folder's drive and
    nothing measured any other (red-team audit, 2026-11-22).
    """
    import string

    letter = str(drive or "").strip().rstrip(":\\/").upper()
    if letter and (len(letter) != 1 or letter not in string.ascii_uppercase):
        raise ValueError("Name a drive by its letter, like D or D:.")
    letters = [letter] if letter else [item for item in string.ascii_uppercase if os.path.exists(f"{item}:\\")]
    drives = []
    for item in letters:
        try:
            usage = shutil.disk_usage(f"{item}:\\")
        except OSError as error:
            if letter:
                raise FileNotFoundError(f"There is no drive {item}: on this computer.") from error
            continue
        gib = 2 ** 30
        drives.append({"drive": f"{item}:", "free_gb": round(usage.free / gib, 1), "used_gb": round(usage.used / gib, 1),
                       "total_gb": round(usage.total / gib, 1), "free_percent": round(usage.free / usage.total * 100, 1)})
    return {"drives": drives, "measured": "now, by the operating system", "unit": "GiB (1024^3 bytes)"}


def _hayats_own(processes: dict[int, Any]) -> dict[int, str]:
    """Which of the running programs are HAYAT itself, by where they lie. "Restart llama-server if you're not using it, that frees 21 GB"
    was its advice for a slow computer: that is the brain it was thinking with (2026-12-28)."""
    import os

    import psutil

    from app.config import PROJECT_ROOT

    root, own = str(PROJECT_ROOT).casefold(), {os.getpid(): "HAYAT, the program answering now"}
    for pid, process in processes.items():
        name = str((getattr(process, "info", None) or {}).get("name") or "").casefold()
        if name not in {"llama-server.exe", "llama-server", "ollama.exe", "ollama", "ollama_llama_server.exe"}:
            continue
        try:
            place = str(process.exe() or "").casefold()
        except (psutil.Error, OSError):                            # another user's program does not say where it lies
            continue
        if place.startswith(root) or os.sep + "runtime" + os.sep + "ollama" in place:
            own[pid] = "HAYAT's own brain: needed for every answer; it frees the memory by itself after some minutes without use"
    return own


def list_processes(name: str = "", match: str = "contains", sort: str = "memory", limit: int = 10) -> dict[str, Any]:
    """The programs running on this computer now, read from the operating system: those whose name matches ``name``
    (``match`` "starts" or "contains"), or the ``limit`` using the most memory or CPU. Names, ids, memory and CPU only:
    never command lines (they can hold passwords and tokens) or user names.

    "Is a process whose name starts with python running on this computer right now?" was answered "No." from nothing
    while pytest itself ran in Python, and "is notepad open right now?" went to a web search (red-team dev baseline,
    2026-12-09): nothing in HAYAT listed running processes.
    """
    import time

    import psutil

    query = str(name or "").strip().lower()
    query = query[:-4] if query.endswith(".exe") else query
    if len(query) > 60:
        raise ValueError("Name the program in at most 60 characters.")
    if match not in {"starts", "contains"} or sort not in {"memory", "cpu"}:
        raise ValueError("match is 'starts' or 'contains'; sort is 'memory' or 'cpu'.")
    limit = max(1, min(int(limit or 10), 50))
    processes = []
    for process in psutil.process_iter(["pid", "name", "memory_info"]):
        info = process.info
        if not info.get("name") or not info.get("pid"):     # PID 0 is Windows' idle counter, not a program
            continue
        memory = getattr(info.get("memory_info"), "rss", 0) or 0
        processes.append({"name": str(info["name"]), "pid": int(info["pid"]), "memory_mb": round(memory / 2 ** 20, 1),
                          "process": process})
    if sort == "cpu" and not query:
        for item in processes:      # the first reading of each process only starts its clock
            try:
                item["process"].cpu_percent(None)
            except (psutil.Error, OSError):
                pass
        time.sleep(.5)
        cores = psutil.cpu_count() or 1     # a process's reading is per core: 400% on a busy 4-core machine
        for item in processes:
            try:
                item["cpu_percent"] = round(item["process"].cpu_percent(None) / cores, 1)
            except (psutil.Error, OSError):
                item["cpu_percent"] = 0.0
    own = _hayats_own({item["pid"]: item["process"] for item in processes})
    for item in processes:
        item.pop("process")
        if what := own.get(item["pid"]):
            item["part_of_hayat"] = what

    def stem(value: str) -> str:
        value = value.lower()
        return value[:-4] if value.endswith(".exe") else value

    result: dict[str, Any] = {"count": len(processes), "measured": "now, by the operating system"}
    if query:
        found = [item for item in processes
                 if (stem(item["name"]).startswith(query) if match == "starts" else query in stem(item["name"]))]
        found.sort(key=lambda item: -item["memory_mb"])
        names: dict[str, int] = {}
        for item in found:
            names[item["name"]] = names.get(item["name"], 0) + 1
        result.update({"query": query, "match": match, "running": bool(found), "matched_count": len(found),
                       "matched_names": names, "matched_memory_mb": round(sum(item["memory_mb"] for item in found), 1),
                       "matched": found[:limit]})
    else:
        key = "cpu_percent" if sort == "cpu" else "memory_mb"
        processes.sort(key=lambda item: -item.get(key, 0))
        result.update({"sort": sort, "top": processes[:limit]})
    return result


def register_system_tools(registry: ToolRegistry) -> None:
    registry.register("system_status", "Read basic operating-system, Python, and disk status.", {"type": "object", "properties": {}, "additionalProperties": False}, "low", "filesystem_read", system_status)
    registry.register("disk_space", "Measure free, used and total space of one drive (its letter) or of every drive.",
                      {"type": "object", "properties": {"drive": {"type": "string", "maxLength": 3}},
                       "additionalProperties": False}, "low", "system_read", disk_space)
    registry.register("list_processes", "List the programs running on this computer now (names, ids, memory, CPU; "
                      "never command lines): those whose name starts with or contains a name, or the ones using the "
                      "most memory or CPU.",
                      {"type": "object", "properties": {
                          "name": {"type": "string", "maxLength": 60},
                          "match": {"type": "string", "enum": ["starts", "contains"]},
                          "sort": {"type": "string", "enum": ["memory", "cpu"]},
                          "limit": {"type": "integer", "minimum": 1, "maximum": 50}},
                       "additionalProperties": False}, "low", "system_read", list_processes)
