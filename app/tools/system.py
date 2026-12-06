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


def register_system_tools(registry: ToolRegistry) -> None:
    registry.register("system_status", "Read basic operating-system, Python, and disk status.", {"type": "object", "properties": {}, "additionalProperties": False}, "low", "filesystem_read", system_status)
    registry.register("disk_space", "Measure free, used and total space of one drive (its letter) or of every drive.",
                      {"type": "object", "properties": {"drive": {"type": "string", "maxLength": 3}},
                       "additionalProperties": False}, "low", "system_read", disk_space)
