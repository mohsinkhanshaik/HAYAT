"""Every current fact in the owner's README is filled from its source, and a test says when one is stale.

A current fact is marked in README.md as ``<!--fact:NAME-->value<!--/fact-->``; the comment does not show when the
page is read. Dated rows, audits and measurements are not marked: they keep the values of their dates.

    python scripts/readme_facts.py           # list the marked facts that differ from their sources
    python scripts/readme_facts.py --write   # fill every marked fact from its source

Sources: the generated tool reference (tools; tests/test_documentation.py keeps it equal to the live registry),
app.capabilities (areas), app.brain_mesh (nodes, contracts), models/hayat/Modelfile and config/models.yaml (models),
the model file's own header read through app.model_anatomy (model neurons; only where HAYAT's model store is), the
tool certificate, the record of publications (release/published.json), app.version and the tests folder.
tests/test_readme_facts.py fails while a marked fact is stale, names an unknown fact, or a row of "Latest working
improvements" carries no date. Before 7 December 2026 these facts were typed by hand, and the README went on giving
the brain replaced on 5 December, the certificate of 6 December and November test runs as current.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

README = ROOT / "README.md"
FACT = re.compile(r"<!--fact:([a-z_]+)-->(.*?)<!--/fact-->", re.S)
MODEL_STORE = ROOT / "runtime" / "ollama-models"


def _day(moment: datetime | date) -> str:
    return f"{moment.day} {moment.strftime('%B %Y')}"


def facts() -> dict[str, str]:
    """NAME -> the text that belongs in its marker, from the source of truth. Facts whose source is missing on this
    computer (the model store) are left out, and their markers are not checked."""
    import yaml

    from app.brain_mesh import BrainMesh
    from app.capabilities import CATALOG
    from app.model_anatomy import model_anatomy
    from app.portable import MODELS
    from app.version import VERSION, parse
    from scripts.release_sync import newest_recorded, read_ledger

    reference = (ROOT / "docs/generated/runtime-reference.md").read_text(encoding="utf-8")
    config = yaml.safe_load((ROOT / "config/models.yaml").read_text(encoding="utf-8"))
    foundation = next(line.split(None, 1)[1].strip() for line in
                      (ROOT / "models/hayat/Modelfile").read_text(encoding="utf-8").splitlines() if line.startswith("FROM "))
    certificate = json.loads((ROOT / "data/benchmarks/certification/certificate.json").read_text(encoding="utf-8"))
    summary = certificate["summary"]
    failing = sum(1 for tool in certificate["tools"].values() if tool["status"] == "failing")
    made = datetime.fromisoformat(certificate["made_at"].replace("Z", "+00:00"))
    found = {
        "version": VERSION,
        "tools": f"{sum(1 for line in reference.splitlines() if line.startswith('| `')):,}",
        "areas": str(len(CATALOG)),
        "mesh_nodes": str(len(BrainMesh.NODES)),
        "mesh_contracts": str(len(BrainMesh.EDGES)),
        "foundation": f"`{foundation}`",
        "vision_model": f"`{config['vision_model']['model']}`",
        "deep_model": f"`{config['escalation_model']['model']}`",
        "embedding_model": f"`{config['embedding_model']['model']}`",
        "required_models": ", ".join(f"`{model}`" for model in MODELS),
        "certificate": (f"{summary['tools']} tools: {summary['certified']} certified, {summary['review']} for review, "
                        f"{failing} failing"),
        "certificate_made": f"{_day(made)}, at {certificate['commit'][:7]}",
        "test_files": f"{len(list((ROOT / 'tests').glob('test_*.py'))):,}",
    }
    newest = newest_recorded(read_ledger())
    if newest and parse(newest["version"]) == parse(VERSION) and newest.get("suite"):
        suite = newest["suite"]
        found["release_suite"] = f"{suite['passed']:,} passed, {suite['skipped']:,} skipped, {suite['failed']} failed"
        found["release"] = f"v{newest['version']}, {_day(date.fromisoformat(newest['date']))}"
    if MODEL_STORE.is_dir():
        brain = model_anatomy(MODEL_STORE, "hayat:latest")
        if brain:
            shared = brain["shared_neurons_per_layer"]
            found["model_neurons"] = (f"{brain['layers']} blocks × ({brain['experts']} experts × "
                                      f"{brain['neurons_per_expert']}" + (f" + {shared} shared" if shared else "") +
                                      f") = {brain['neurons']:,}")
    return found


def stale(text: str, values: dict[str, str]) -> tuple[list[tuple[str, str, str]], list[str]]:
    """([(name, written, should be)], [unknown names]) for the markers in ``text``."""
    wrong, unknown = [], []
    for match in FACT.finditer(text):
        name, written = match.group(1), match.group(2)
        if name not in values:
            if name not in OPTIONAL:
                unknown.append(name)
            continue
        if written != values[name]:
            wrong.append((name, written, values[name]))
    return wrong, unknown


#: Facts whose source exists only on some computers; their markers are kept as they are where it is missing.
OPTIONAL = {"model_neurons", "release_suite", "release"}


def fill(text: str, values: dict[str, str]) -> str:
    return FACT.sub(lambda match: (f"<!--fact:{match.group(1)}-->{values[match.group(1)]}<!--/fact-->"
                                   if match.group(1) in values else match.group(0)), text)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    raw = README.read_bytes().decode("utf-8")
    values = facts()
    wrong, unknown = stale(raw, values)
    for name in unknown:
        print(f"unknown fact: {name}")
    if "--write" in argv and not unknown:
        README.write_bytes(fill(raw, values).encode("utf-8"))
        print(f"filled {len(FACT.findall(raw))} marked facts ({len(wrong)} changed)")
        return 0
    for name, written, should in wrong:
        print(f"stale {name}: README says {written!r}, the source says {should!r}")
    return 1 if wrong or unknown else 0


if __name__ == "__main__":
    raise SystemExit(main())
