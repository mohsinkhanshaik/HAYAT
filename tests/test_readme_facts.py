"""The owner's README states current facts only through markers filled from their sources (scripts/readme_facts.py),
and every row of its "Latest working improvements" table carries the date it was written."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from scripts import readme_facts

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
MARKED = README.is_file() and "<!--fact:" in README.read_text(encoding="utf-8")


@pytest.mark.skipif(not MARKED, reason="only the source repository's README carries fact markers")
def test_every_marked_fact_is_what_its_source_says():
    wrong, unknown = readme_facts.stale(README.read_text(encoding="utf-8"), readme_facts.facts())
    assert not unknown, f"unknown fact names: {unknown}"
    assert not wrong, ("stale facts (run `python scripts/readme_facts.py --write`):\n" +
                       "\n".join(f"  {name}: README {old!r}, source {new!r}" for name, old, new in wrong))


@pytest.mark.skipif(not MARKED, reason="only the source repository's README carries fact markers")
def test_the_current_facts_that_changed_on_5_and_7_december_are_marked():
    text = README.read_text(encoding="utf-8")
    names = {match.group(1) for match in readme_facts.FACT.finditer(text)}
    assert {"version", "tools", "areas", "mesh_nodes", "mesh_contracts", "foundation", "vision_model", "certificate",
            "certificate_made"} <= names


@pytest.mark.skipif(not MARKED, reason="only the source repository's README has this table")
def test_every_improvement_row_says_when_it_was_written():
    lines = README.read_text(encoding="utf-8").splitlines()
    start = lines.index("## Latest working improvements")
    end = next(index for index in range(start + 1, len(lines)) if lines[index].startswith("## "))
    dated = re.compile(r"\((?:\*\*)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{1,2}\b|\(\d{4}-\d{2}-\d{2}")
    undated = [line.split(" | ")[0][:80] for line in lines[start:end]
               if line.startswith("| ") and not line.startswith(("| Area |", "| ---")) and not dated.search(line.split(" | ")[0])]
    assert not undated, f"rows without a date: {undated}"


def test_markers_are_filled_and_unknown_or_missing_sources_are_reported():
    text = "a <!--fact:tools-->600<!--/fact--> b <!--fact:model_neurons-->x<!--/fact--> c <!--fact:nonsense-->1<!--/fact-->"
    wrong, unknown = readme_facts.stale(text, {"tools": "677"})
    assert wrong == [("tools", "600", "677")] and unknown == ["nonsense"]  # model_neurons: no store here, not judged
    assert readme_facts.fill(text, {"tools": "677"}).startswith("a <!--fact:tools-->677<!--/fact--> b ")


def test_the_facts_come_from_their_sources():
    from app.brain_mesh import BrainMesh
    from app.capabilities import CATALOG
    from app.version import VERSION

    found = readme_facts.facts()
    assert found["version"] == VERSION and found["areas"] == str(len(CATALOG))
    assert (found["mesh_nodes"], found["mesh_contracts"]) == (str(len(BrainMesh.NODES)), str(len(BrainMesh.EDGES)))
    assert re.fullmatch(r"\d{1,3}(,\d{3})* tools: \d+ certified, \d+ for review, \d+ failing", found["certificate"])
