"""What the documents say about the release, the certificate, the models and the brain is what those things are.

The owner found the private README still giving the certificate of 6 December (652 certified) and November test runs
as current a day after v1.2.0 said 665 and 11,593, and its model rows describing the brain replaced on 5 December.
Each fact below is read from its source of truth (certificate.json, release/published.json, models/hayat/Modelfile,
config/models.yaml, app.portable, app.brain_mesh) and looked for in every document that states it."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from app.version import VERSION, parse

ROOT = Path(__file__).resolve().parents[1]
SOURCE_REPOSITORY = (ROOT / "release").is_dir()  # a public build has no release/ and its README is the public one
PUBLISHED = ROOT / "release" / "public" if SOURCE_REPOSITORY else ROOT


def flat(path: Path) -> str:
    """The text with whitespace collapsed and the owner's README fact markers (scripts/readme_facts.py) removed."""
    text = re.sub(r"<!--/?fact(?::[a-z_]+)?-->", "", path.read_text(encoding="utf-8"))
    return " ".join(text.split())


def certificate() -> dict:
    data = json.loads((ROOT / "data/benchmarks/certification/certificate.json").read_text(encoding="utf-8"))
    tools = data["tools"]
    made = datetime.fromisoformat(data["made_at"].replace("Z", "+00:00"))
    return {"tools": data["summary"]["tools"], "certified": data["summary"]["certified"],
            "review": data["summary"]["review"], "failing": sum(1 for t in tools.values() if t["status"] == "failing"),
            "network": data["summary"]["network_bound"], "commit": data["commit"][:7],
            "date": f"{made.day} {made.strftime('%B %Y')}"}


def test_the_certificate_s_figures_are_the_ones_every_document_states():
    found = certificate()
    readme = flat(PUBLISHED / "README.md")
    assert f"({found['certified']} of {found['tools']} certified for what was checked, {found['review']} for review)" in readme
    assert f"{found['certified']} are certified for what was checked, {found['review']} are for review" in readme
    changelog = flat(PUBLISHED / "CHANGELOG.md")
    assert f"**{found['certified']} certified for what was checked, {found['review']} for review, {found['failing']} failing**" in changelog
    explained = flat(ROOT / "docs/hayat-explained.md")
    assert f"**{found['certified']} certified** for what was checked, {found['review']} for review" in explained
    doc = (ROOT / "docs/certification.md").read_text(encoding="utf-8")
    assert f"| Discovered | {found['tools']}, of them {found['network']} network-bound |" in doc
    assert f"| Certified | {found['certified']} |" in doc and f"| Review | {found['review']} |" in doc
    assert f"| Failing | {found['failing']} |" in doc
    if SOURCE_REPOSITORY:  # the owner's own README states the current certificate in one checked sentence
        private = flat(ROOT / "README.md")
        assert (f"**Current certificate** ({found['date']}, at {found['commit']}): **{found['tools']} tools: "
                f"{found['certified']} certified, {found['review']} for review, {found['failing']} failing**") in private


def released():
    """The newest recorded publication when this code is that release; None while the next one is prepared."""
    if not SOURCE_REPOSITORY:
        return None
    from scripts.release_sync import newest_recorded, read_ledger

    newest = newest_recorded(read_ledger())
    if newest is None or parse(newest["version"]) != parse(VERSION) or "suite" not in newest:
        return None
    return newest


def test_the_published_test_figures_are_the_recorded_run_of_the_release():
    newest = released()
    if newest is None:
        pytest.skip("no recorded publication of this version here (a public copy, or a release being prepared)")
    suite = newest["suite"]
    passed, skipped, failed = suite["passed"], suite["skipped"], suite["failed"]
    total = passed + skipped + failed
    readme = flat(PUBLISHED / "README.md")
    assert f"badge/tests-{total:,}".replace(",", "%2C") in readme
    assert f"**{total:,} automated tests**. {passed:,} run offline" in readme
    assert f"**{passed:,} passed, {failed} failed**, {skipped} skipped" in flat(ROOT / "docs/hayat-explained.md")
    private = flat(ROOT / "README.md")
    assert f"**Current release: HAYAT v{newest['version']}**" in private
    assert f"**{passed:,} passed, {skipped} skipped, {failed} failed**" in private
    assert newest["public_commit"][:7] in private


def test_the_models_the_documents_name_are_the_configured_ones():
    if not SOURCE_REPOSITORY:
        pytest.skip("the private README describes the owner's installation")
    from app.portable import MODELS

    foundation = next(line.split(None, 1)[1].strip() for line in
                      (ROOT / "models/hayat/Modelfile").read_text(encoding="utf-8").splitlines() if line.startswith("FROM "))
    config = yaml.safe_load((ROOT / "config/models.yaml").read_text(encoding="utf-8"))
    vision, deep = config["vision_model"]["model"], config["escalation_model"]["model"]
    private = flat(ROOT / "README.md")
    assert f"from the configured `{foundation}` foundation" in private, "the Main model row"
    assert f"`{vision}` for vision and DEEP advice" in private, "the configuration sentence"
    assert f"| Vision | `{vision}` |" in private and f"| DEEP-mode advice | `{deep}` |" in private, "the brain's job table"
    tags = private.split("### All installed Ollama model tags", 1)[1].split("For an unambiguous check", 1)[0]
    for model in MODELS:
        assert f"| `{model}` |" in tags, f"{model} is required by app.portable but missing from the installed tags"
    escalation = re.search(r"```yaml escalation_model: (.*?)```", private)
    assert escalation and f"model: {deep}" in escalation.group(1), "the escalation block shown is the configured one"


def test_the_brain_mesh_size_the_documents_give_is_the_mesh_s():
    from app.brain_mesh import BrainMesh

    nodes, contracts = len(BrainMesh.NODES), len(BrainMesh.EDGES)
    assert f"**{nodes} software subsystems joined by {contracts} explicit contracts**" in flat(ROOT / "docs/hayat-explained.md")
    if SOURCE_REPOSITORY:
        assert f"{nodes} registered brain nodes and {contracts} contracts" in flat(ROOT / "README.md")
