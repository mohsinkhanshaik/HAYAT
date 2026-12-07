"""Remove the rows tests wrote into the download log, keeping everything else (a dry run unless --apply).

Until tests/conftest.py moved the download log to the test sandbox (2026-12-06), every runtime a test built wrote its
fake model pulls and test downloads into data/logs/transfers.jsonl, where they sit among the owner's real downloads.
A row is removed only when it carries one of these signatures, none of which a real download can have:

* ``test-folder``: its destination is a pytest folder (``.test-runs``, ``pytest-of-<user>``, or a folder named after a
  test, like ``test_download_never_overwrites0``);
* ``session-temp``: its destination is a Claude Code session folder under the user's temporary folder
  (``AppData/Local/Temp/claude...``), where only test runs and scratch work go;
* ``reserved-host``: its host is reserved for testing and cannot serve a real download: ``*.invalid`` (RFC 6761), or
  ``example.com``, ``example.org``, ``example.net`` and their subdomains (RFC 2606);
* ``model-fixture``: the model pull of tests/test_transfers.py, ``llama3:8b`` or ``qwen3:8b`` with a total of 1,000 or
  2,000 bytes (a real llama3:8b is about 4.7 GB).

Everything else is kept, including rows that look odd but carry none of these signatures, lines that cannot be read,
and rows whose destination is one of the owner's own download folders (``download/``, ``data/downloads/``) unless
their host is reserved. Run it while HAYAT is closed: a running HAYAT keeps its own copy of the history.

    python scripts/clean_transfer_log.py                      # what would be removed; nothing changes
    python scripts/clean_transfer_log.py --apply              # back up, remove, write the audit
    python scripts/clean_transfer_log.py --restore <backup>   # put the original back

--apply writes data/backups/transfer-log-cleanup-<time>/: the original log byte for byte, the removed lines, and
audit.json (counts per signature, each removed line's number and signatures, SHA-256 of every file, the rules).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "data" / "logs" / "transfers.jsonl"
BACKUPS = ROOT / "data" / "backups"

_TEST_FOLDER = re.compile(r"[\\/](?:\.test-runs|pytest-of-[^\\/]+)(?:[\\/]|$)|[\\/]test_\w+?\d+(?:[\\/]|$)", re.IGNORECASE)
_SESSION_TEMP = re.compile(r"[\\/]AppData[\\/]Local[\\/]Temp[\\/]claude[^\\/]*(?:[\\/]|$)", re.IGNORECASE)
_RESERVED = ("example.com", "example.org", "example.net")
_FIXTURE_MODELS = {"llama3:8b", "qwen3:8b"}
_FIXTURE_TOTALS = {1000, 2000}
RULES = {
    "test-folder": "the destination is a pytest folder (.test-runs, pytest-of-<user>, or named after a test)",
    "session-temp": "the destination is a Claude Code session folder under the user's temporary folder",
    "reserved-host": "the host is reserved for testing: *.invalid (RFC 6761) or example.com/.org/.net (RFC 2606)",
    "model-fixture": "the model pull of tests/test_transfers.py: llama3:8b or qwen3:8b with 1,000 or 2,000 bytes",
}


def _number(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _reserved(host: str) -> bool:
    host = host.lower().rstrip(".")
    return host.endswith(".invalid") or host == "invalid" or any(
        host == name or host.endswith("." + name) for name in _RESERVED)


def _owner_folder(destination: str, root: Path) -> bool:
    text = destination.replace("\\", "/").lower()
    return any(text.startswith(str(folder).replace("\\", "/").lower() + "/") or
               text == str(folder).replace("\\", "/").lower()
               for folder in (root / "download", root / "data" / "downloads"))


def signatures(row: Any, root: Path | None = None) -> list[str]:
    """The test signatures a log row carries; an empty list means the row is kept."""
    root = root or ROOT
    if not isinstance(row, dict):
        return []
    destination = str(row.get("destination") or "")
    host = str(row.get("host") or "")
    found = []
    if _TEST_FOLDER.search(destination):
        found.append("test-folder")
    if _SESSION_TEMP.search(destination):
        found.append("session-temp")
    if _reserved(host):
        found.append("reserved-host")
    if (row.get("kind") == "model" and row.get("what") in _FIXTURE_MODELS
            and _number(row.get("total")) in _FIXTURE_TOTALS):
        found.append("model-fixture")
    if found and _owner_folder(destination, root) and "reserved-host" not in found:
        return []
    return found


def classify(raw: bytes, root: Path | None = None) -> list[tuple[int, bytes, list[str]]]:
    """Every line of the log, byte for byte, with its signatures (line numbers count from 1)."""
    root = root or ROOT
    lines = []
    for number, line in enumerate(raw.splitlines(keepends=True), start=1):
        try:
            row = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            row = None
        lines.append((number, line, signatures(row, root) if line.strip() else []))
    return lines


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def report(lines: list[tuple[int, bytes, list[str]]]) -> dict[str, Any]:
    removed = [(number, found) for number, _line, found in lines if found]
    return {
        "lines": len(lines),
        "removed": len(removed),
        "kept": len(lines) - len(removed),
        "by_signature": dict(Counter(found[0] for _number, found in removed)),
        "with_each_signature": dict(Counter(name for _number, found in removed for name in found)),
    }


def apply(log: Path | None = None, backups: Path | None = None, root: Path | None = None,
          now: datetime | None = None) -> Path:
    """Back the log up, remove the signed rows, and write the audit; returns the backup folder."""
    log, backups, root = log or LOG, backups or BACKUPS, root or ROOT
    raw = log.read_bytes()
    lines = classify(raw, root)
    kept = b"".join(line for _number, line, found in lines if not found)
    removed = b"".join(line for _number, line, found in lines if found)
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    folder = backups / f"transfer-log-cleanup-{stamp}"
    folder.mkdir(parents=True, exist_ok=False)
    original = folder / "transfers.original.jsonl"
    shutil.copy2(log, original)
    if original.read_bytes() != raw:
        raise RuntimeError("The backup does not match the log; nothing was changed.")
    (folder / "removed.jsonl").write_bytes(removed)
    audit = {
        "made_at": (now or datetime.now(UTC)).isoformat(),
        "log": str(log),
        "rules": RULES,
        "original": {"lines": len(lines), "bytes": len(raw), "sha256": _sha(raw)},
        "kept": {"lines": sum(1 for *_rest, found in lines if not found), "bytes": len(kept), "sha256": _sha(kept)},
        "removed": {"lines": sum(1 for *_rest, found in lines if found), "bytes": len(removed), "sha256": _sha(removed),
                    "each": [{"line": number, "signatures": found} for number, _line, found in lines if found]},
        "summary": report(lines),
        "restore": f"python scripts/clean_transfer_log.py --restore \"{folder}\"",
    }
    (folder / "audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    partial = log.with_name(log.name + ".partial")
    partial.write_bytes(kept)
    os.replace(partial, log)
    if log.read_bytes() != kept or Counter(raw.splitlines()) != Counter(kept.splitlines()) + Counter(removed.splitlines()):
        shutil.copy2(original, log)
        raise RuntimeError("The cleaned log did not check out; the original was put back.")
    return folder


def restore(folder: Path, log: Path | None = None) -> None:
    """Put the original log back from a cleanup's backup folder, keeping the current log beside it."""
    log = log or LOG
    audit = json.loads((folder / "audit.json").read_text(encoding="utf-8"))
    original = (folder / "transfers.original.jsonl").read_bytes()
    if _sha(original) != audit["original"]["sha256"]:
        raise RuntimeError("The backup does not match its audit; nothing was restored.")
    if log.exists():
        shutil.copy2(log, folder / "transfers.before-restore.jsonl")
    partial = log.with_name(log.name + ".partial")
    partial.write_bytes(original)
    os.replace(partial, log)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--log", type=Path, default=None)
    parser.add_argument("--apply", action="store_true", help="back up, remove the signed rows, write the audit")
    parser.add_argument("--restore", type=Path, help="a backup folder made by --apply")
    arguments = parser.parse_args(argv)
    arguments.log = arguments.log or LOG
    if arguments.restore:
        restore(arguments.restore, arguments.log)
        print(f"Restored {arguments.log} from {arguments.restore}.")
        return 0
    if not arguments.log.exists():
        print(f"No download log at {arguments.log}.")
        return 0
    summary = report(classify(arguments.log.read_bytes()))
    print(json.dumps(summary, indent=2))
    if arguments.apply:
        folder = apply(arguments.log)
        print(f"Removed {summary['removed']} rows; backup and audit in {folder}.")
    else:
        print("Dry run: nothing changed. Add --apply to remove these rows (a backup is kept).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
