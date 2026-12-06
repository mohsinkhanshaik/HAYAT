"""Trusted skills carry their provenance, are checked before trust, are held when changed or damaged, and can be
rolled back (app/skills/provenance.py)."""
from __future__ import annotations

import json

import pytest
import yaml

from app.memory.database import MemoryDatabase
from app.safety.permissions import PermissionManager
from app.skills.loader import SkillLoader
from app.skills.promoter import SkillPromoter
from app.skills.provenance import SkillLedger, digest
from app.skills.registry import SkillRegistry
from app.tools.filesystem import register_filesystem_tools
from app.tools.registry import ToolRegistry

LISTING = """
name: list_project
description: List one approved project folder safely.
inputs: [folder]
tools: [list_folder]
steps:
  - tool: list_folder
    arguments: {path: "{{folder}}", recursive: false}
success_criteria: [folder listed]
trusted: true
"""


@pytest.fixture
def world(tmp_path):
    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    tools = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    register_filesystem_tools(tools)
    loader = SkillLoader(tmp_path / "skills")
    skills = SkillRegistry(tools, loader)
    promoter = SkillPromoter(memory, loader, tools=tools)
    return memory, tools, loader, skills, promoter


def _learned(memory, task_id="task-1", goal="List source files", arguments=None):
    memory.create_task(task_id, goal, [{"tool": "list_folder"}])
    memory.record_action(task_id, 0, "list_folder", arguments or {"path": "."}, {"success": True}, {"passed": True})
    memory.update_task(task_id, "complete", "done")


def _held(skills, name):
    return [issue["reason"] for issue in skills.inventory()["issues"] if issue["name"] == name]


def test_a_promoted_skill_is_checked_recorded_and_runs(world):
    memory, _tools, loader, skills, promoter = world
    _learned(memory)
    promoter.propose_from_task("task-1", "list_source_files")
    promoted = promoter.promote("list_source_files")
    [entry] = promoter.history("list_source_files")
    assert entry["version"] == 1 and entry["trusted"] and entry["origin"]["kind"] == "promoted"
    assert entry["origin"]["learned"]["task_id"] == "task-1" and entry["origin"]["learned"]["goal"] == "List source files"
    assert entry["evaluation"]["passed"] and entry["evaluation"]["highest_tier"] == "PASSIVE"
    assert entry["evaluation"]["steps"][0]["permission"] == "filesystem_read"
    assert entry["digest"] == digest(loader.load(promoted))
    skills.reload()
    assert skills.execute("list_source_files", {})[0].success


def test_a_trusted_skill_changed_after_promotion_is_held(world):
    memory, _tools, _loader, skills, promoter = world
    _learned(memory)
    promoter.propose_from_task("task-1", "list_source_files")
    path = promoter.promote("list_source_files")
    path.write_text(path.read_text(encoding="utf-8").replace("path: .", "path: C:/Windows"), encoding="utf-8")
    skills.reload()
    assert _held(skills, "list_source_files") == [
        "Held, not run: it changed since version 1 was trusted (its text no longer matches the record)"]
    with pytest.raises(PermissionError):
        skills.execute("list_source_files", {})


def test_a_skill_marked_trusted_outside_promotion_is_held(world):
    memory, _tools, loader, skills, promoter = world
    _learned(memory)
    promoter.propose_from_task("task-1", "list_source_files")
    promoter.promote("list_source_files")
    (loader.directory / "list_project.yaml").write_text(LISTING, encoding="utf-8")
    skills.reload()
    assert _held(skills, "list_project") == [
        "Held, not run: it was marked trusted outside promotion (no record of where it came from)"]
    # The owner can look at it and trust it on purpose; then it runs.
    promoter.trust("list_project")
    skills.reload()
    assert skills.execute("list_project", {"folder": "."})[0].success
    assert promoter.history("list_project")[-1]["origin"] == {"kind": "owner_trusted"}


def test_skills_trusted_before_the_record_began_are_adopted_once(world):
    _memory, _tools, loader, skills, promoter = world
    (loader.directory / "list_project.yaml").write_text(LISTING, encoding="utf-8")
    skills.reload()
    assert skills.execute("list_project", {"folder": "."})[0].success
    assert promoter.history("list_project")[0]["origin"]["kind"] == "adopted"
    (loader.directory / "list_project.yaml").write_text(LISTING.replace("recursive: false", "recursive: true"),
                                                        encoding="utf-8")
    skills.reload()
    assert _held(skills, "list_project")[0].startswith("Held, not run: it changed since version 1")


def test_a_damaged_record_holds_every_trusted_skill_until_one_is_trusted_again(world):
    _memory, _tools, loader, skills, promoter = world
    (loader.directory / "list_project.yaml").write_text(LISTING, encoding="utf-8")
    skills.reload()
    manifest = loader.directory / "manifest.json"
    manifest.write_text(manifest.read_text(encoding="utf-8")[:40], encoding="utf-8")     # cut short
    skills.reload()
    assert "the skills record is damaged" in _held(skills, "list_project")[0]
    # Deleting it does not start a fresh record that would adopt whatever is there: the kept versions show one existed.
    manifest.unlink()
    skills.reload()
    assert "the skills record is damaged" in _held(skills, "list_project")[0]
    promoter.trust("list_project")
    skills.reload()
    assert skills.execute("list_project", {"folder": "."})[0].success
    entries = json.loads(manifest.read_text(encoding="utf-8"))["skills"]
    assert [(entry["version"], entry["origin"]["kind"]) for entry in entries["list_project"]] == [(2, "owner_trusted")]
    # The text of version 1, from before the damage, is still there.
    assert (loader.directory / "versions" / "list_project" / "1.yaml").exists()


def test_rollback_and_demote_are_new_versions_and_nothing_is_erased(world):
    _memory, _tools, loader, skills, promoter = world
    path = loader.directory / "list_project.yaml"
    path.write_text(LISTING, encoding="utf-8")
    skills.reload()                                                      # version 1 (adopted)
    path.write_text(LISTING.replace("recursive: false", "recursive: true"), encoding="utf-8")
    promoter.trust("list_project")                                       # version 2
    promoter.rollback("list_project")                                    # version 3 = version 1's text
    assert yaml.safe_load(path.read_text(encoding="utf-8"))["steps"][0]["arguments"]["recursive"] is False
    promoter.demote("list_project")                                      # version 4, not trusted
    skills.reload()
    with pytest.raises(PermissionError):
        skills.execute("list_project", {"folder": "."})
    promoter.rollback("list_project")                                    # version 5 = version 3's text, trusted
    skills.reload()
    assert skills.execute("list_project", {"folder": "."})[0].success
    history = promoter.history("list_project")
    assert [(entry["version"], entry["trusted"], entry["origin"]["kind"]) for entry in history] == [
        (1, True, "adopted"), (2, True, "owner_trusted"), (3, True, "rollback"), (4, False, "demoted"),
        (5, True, "rollback")]
    assert history[2]["digest"] == history[0]["digest"] == history[4]["digest"]
    assert sorted(p.name for p in (loader.directory / "versions" / "list_project").iterdir()) == [
        "1.yaml", "2.yaml", "3.yaml", "4.yaml", "5.yaml"]


def test_a_skill_that_would_be_refused_is_not_trusted(world):
    memory, _tools, loader, _skills, promoter = world
    _learned(memory, arguments={"path": ".", "recursive": "yes"})        # a string where the tool takes true/false
    promoter.propose_from_task("task-1", "list_source_files")
    with pytest.raises(ValueError, match="would refuse its arguments"):
        promoter.promote("list_source_files")
    assert promoter.history("list_source_files") == []
    assert not (loader.directory / "list_source_files.yaml").exists()
    (loader.directory / "ghost.yaml").write_text(LISTING.replace("list_project", "ghost_skill")
                                                 .replace("list_folder", "no_such_tool"), encoding="utf-8")
    with pytest.raises(ValueError, match="no_such_tool is not a registered tool"):
        promoter.trust("ghost")


def test_a_damaged_stored_version_is_never_restored(world):
    _memory, _tools, loader, skills, promoter = world
    path = loader.directory / "list_project.yaml"
    path.write_text(LISTING, encoding="utf-8")
    skills.reload()
    path.write_text(LISTING.replace("recursive: false", "recursive: true"), encoding="utf-8")
    promoter.trust("list_project")
    stored = loader.directory / "versions" / "list_project" / "1.yaml"
    stored.write_text(stored.read_text(encoding="utf-8").replace("folder listed", "anything"), encoding="utf-8")
    with pytest.raises(RuntimeError, match="damaged"):
        promoter.rollback("list_project")


def test_a_skill_is_trusted_only_after_a_check_against_the_registered_tools(tmp_path):
    memory = MemoryDatabase(tmp_path / "agent.db")
    memory.initialize()
    _learned(memory)
    promoter = SkillPromoter(memory, SkillLoader(tmp_path / "skills"))          # no tool registry to check against
    promoter.propose_from_task("task-1", "list_source_files")
    with pytest.raises(RuntimeError, match="checked against the registered tools"):
        promoter.promote("list_source_files")
    assert SkillLedger(tmp_path / "skills").history("list_source_files") == []


def test_tests_keep_the_skills_record_out_of_the_owner_folder(tmp_path):
    """tests/conftest.py moves a record under data/ to the sandbox; the first runtime a test built after the record
    existed wrote data/skills/manifest.json into the owner's folder."""
    import os
    from pathlib import Path

    from app.config import PROJECT_ROOT

    sandbox = Path(os.environ["HAYAT_TEST_SANDBOX"]).resolve()
    for directory in (PROJECT_ROOT / "data" / "skills", "data/skills"):
        ledger = SkillLedger(directory)
        assert sandbox in ledger.path.resolve().parents and sandbox in ledger.versions.resolve().parents
    assert SkillLedger(tmp_path / "skills").path == tmp_path / "skills" / "manifest.json"
