"""The raw rows behind the championship's published numbers, archived in the repository.

Run folders under ``.test-runs/`` are scratch space and get cleaned. ``archive`` copies every run's rows into
``data/benchmarks/championship/evidence/<round>/<name>.jsonl.gz`` (gzip with a fixed timestamp, so the same rows always
give the same bytes) and writes ``manifest.json``: for each file its lines, rows, correct answers, where it came from,
the candidate configuration it ran with, and the SHA-256 of the uncompressed rows. An archive is written once.
``verify`` checks it byte for byte; ``tests/test_championship_evidence.py`` recomputes the report's results from it.

    python scripts/championship.py archive --round 2026-12-05
    python scripts/championship.py report --labels hayat-original hayat-upgraded --split holdout \\
        --evidence data/benchmarks/championship/evidence/2026-12-05
"""
from __future__ import annotations

import gzip
import hashlib
import json
from datetime import datetime
from pathlib import Path

from app.evaluation.championship.runner import parse_rows

ROOT = Path(__file__).resolve().parents[3]
EVIDENCE = ROOT / "data" / "benchmarks" / "championship" / "evidence"
RUNS = ROOT / ".test-runs" / "championship"
SUFFIX = ".jsonl.gz"


def run_sources(runs: Path = RUNS) -> dict[str, Path]:
    """Every rows file in the run folders: ``<label>-<split>`` for a run's results.jsonl, ``<label>-<split>--<stem>``
    for other rows kept beside it (re-asked or set-aside replies)."""
    found: dict[str, Path] = {}
    for folder in sorted(p for p in runs.iterdir() if p.is_dir()):
        for path in sorted(folder.glob("*.jsonl")):
            found[folder.name if path.name == "results.jsonl" else f"{folder.name}--{path.stem}"] = path
    return found


def _shown(path: Path) -> str:
    resolved = path.resolve()
    return resolved.relative_to(ROOT).as_posix() if ROOT in resolved.parents else resolved.name


def _counts(data: bytes) -> dict:
    rows = parse_rows(data.decode("utf-8"))
    return {"lines": sum(1 for line in data.decode("utf-8").splitlines() if line.strip()), "rows": len(rows),
            "correct": sum(1 for r in rows if r.get("correct"))}


def archive(round_name: str, sources: dict[str, Path], *, root: Path = EVIDENCE, notes: list[str] | tuple = ()) -> dict:
    target = root / round_name
    if target.exists():
        raise FileExistsError(f"{target} already exists: an archive is written once")
    target.mkdir(parents=True)
    files = {}
    for name, source in sorted(sources.items()):
        data = source.read_bytes()
        (target / f"{name}{SUFFIX}").write_bytes(gzip.compress(data, compresslevel=9, mtime=0))
        entry = {**_counts(data), "sha256": hashlib.sha256(data).hexdigest(), "source": _shown(source)}
        candidate = source.parent / "candidate.json"
        if candidate.exists():
            entry["candidate"] = json.loads(candidate.read_text(encoding="utf-8"))
        files[name] = entry
    manifest = {"round": round_name, "archived": datetime.now().isoformat(timespec="seconds"),
                "notes": list(notes), "files": files}
    (target / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def manifest(folder: Path) -> dict:
    return json.loads((folder / "manifest.json").read_text(encoding="utf-8"))


def load_rows(folder: Path, name: str) -> list[dict]:
    return parse_rows(gzip.decompress((folder / f"{name}{SUFFIX}").read_bytes()).decode("utf-8"))


def verify(folder: Path) -> list[str]:
    """What is wrong with an archive: empty when every file matches its manifest entry byte for byte."""
    files = manifest(folder)["files"]
    present = {p.name[: -len(SUFFIX)] for p in folder.glob(f"*{SUFFIX}")}
    problems = [f"{name}: listed but missing" for name in sorted(set(files) - present)]
    problems += [f"{name}: present but not listed" for name in sorted(present - set(files))]
    for name in sorted(set(files) & present):
        data = gzip.decompress((folder / f"{name}{SUFFIX}").read_bytes())
        entry = files[name]
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            problems.append(f"{name}: rows differ from the manifest's SHA-256")
        elif {k: entry[k] for k in ("lines", "rows", "correct")} != _counts(data):
            problems.append(f"{name}: counts differ from the manifest")
    return problems
