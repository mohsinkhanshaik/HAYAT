from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import yaml
from jsonschema import validate

from app.memory.database import MemoryDatabase
from app.skills.loader import SKILL_SCHEMA, SkillLoader
from app.skills.provenance import SkillLedger, evaluate, write_whole


class SkillPromoter:
    """Creates reviewable YAML candidates; trust is granted only by explicit promotion.

    Every trusted version is checked against the registered tools first and recorded with where it came from
    (app/skills/provenance.py), and can be rolled back or withdrawn.
    """

    def __init__(self, memory: MemoryDatabase, loader: SkillLoader, tools: Any = None) -> None:
        self.memory = memory
        self.loader = loader
        self.tools = tools
        self.ledger = SkillLedger(self.loader.directory)
        self.candidate_dir = self.loader.directory / "candidates"
        self.candidate_dir.mkdir(parents=True, exist_ok=True)

    def propose_from_task(self, task_id: str, name: str | None = None) -> Path:
        with self.memory.connect() as db:
            task = db.execute("SELECT * FROM tasks WHERE id=? AND status='complete'", (task_id,)).fetchone()
            actions = db.execute("SELECT * FROM actions WHERE task_id=? ORDER BY id", (task_id,)).fetchall()
        if task is None or not actions:
            raise ValueError("Only completed tasks with recorded actions can become skill candidates.")
        skill_name = sanitize_name(name or task["goal"])
        tools = []
        steps = []
        used = []
        for action in actions:
            verification = yaml.safe_load(action["verification_json"])
            if not verification.get("passed"):
                continue
            tool = action["tool"]
            if tool not in tools:
                tools.append(tool)
            steps.append({"tool": tool, "arguments": yaml.safe_load(action["parameters_json"])})
            used.append(action["id"])
        definition: dict[str, Any] = {
            "name": skill_name,
            "description": f"Reviewable procedure learned from completed task: {task['goal']}",
            "inputs": [],
            "tools": tools,
            "steps": steps,
            "success_criteria": ["every recorded tool step succeeds under current permissions"],
            "trusted": False,
        }
        path = self.candidate_dir / f"{skill_name}.yaml"
        write_whole(path, yaml.safe_dump(definition, sort_keys=False))
        # Where it came from travels with the candidate, and into the record when it is promoted.
        write_whole(self._origin_path(skill_name), json.dumps({
            "kind": "learned_from_task", "task_id": task_id, "goal": task["goal"], "action_ids": used,
            "proposed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=1) + "\n")
        return path

    def promote(self, name: str) -> Path:
        candidate = self.candidate_dir / f"{sanitize_name(name)}.yaml"
        definition = yaml.safe_load(candidate.read_text(encoding="utf-8"))
        definition["trusted"] = True
        origin_path = self._origin_path(candidate.stem)
        origin = json.loads(origin_path.read_text(encoding="utf-8")) if origin_path.exists() else {"kind": "candidate"}
        return self._trust(definition, {"kind": "promoted", "candidate": candidate.name, "learned": origin})

    def trust(self, name: str) -> Path:
        """The owner trusts a skill already in the skills folder (written by hand, or held after a change)."""
        path = self.loader.directory / f"{sanitize_name(name)}.yaml"
        definition = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        definition["trusted"] = True
        return self._trust(definition, {"kind": "owner_trusted"}, repair=True)

    def rollback(self, name: str) -> Path:
        """Put back the version before the current one (a new version in the record; nothing is erased)."""
        history = self.ledger.history(sanitize_name(name))
        if len(history) < 2:
            raise ValueError(f"{name} has no earlier version to roll back to.")
        restored = self.ledger.stored(sanitize_name(name), history[-2]["version"])
        origin = {"kind": "rollback", "from": history[-1]["version"], "restored": history[-2]["version"]}
        if restored.get("trusted"):
            return self._trust(restored, origin)
        path = self.loader.directory / f"{restored['name']}.yaml"
        write_whole(path, yaml.safe_dump(restored, sort_keys=False))
        self.ledger.record(restored, origin=origin)
        return path

    def demote(self, name: str) -> Path:
        """Withdraw trust: the skill stays, to inspect, but does not run."""
        path = self.loader.directory / f"{sanitize_name(name)}.yaml"
        definition = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        definition["trusted"] = False
        validate(definition, SKILL_SCHEMA)
        write_whole(path, yaml.safe_dump(definition, sort_keys=False))
        self.ledger.record(definition, origin={"kind": "demoted"}, repair=True)
        return path

    def history(self, name: str) -> list[dict[str, Any]]:
        return self.ledger.history(sanitize_name(name))

    def _trust(self, definition: dict[str, Any], origin: dict[str, Any], *, repair: bool = False) -> Path:
        validate(definition, SKILL_SCHEMA)
        if not set(step["tool"] for step in definition["steps"]) <= set(definition["tools"]):
            raise ValueError("Every step tool must be declared in the skill tools list.")
        if self.tools is None:
            raise RuntimeError("A skill is trusted only after it is checked against the registered tools.")
        evaluation = evaluate(definition, self.tools)
        if not evaluation["passed"]:
            raise ValueError("The skill did not pass its check, so it was not trusted: "
                             + "; ".join(evaluation["problems"]))
        destination = self.loader.directory / f"{definition['name']}.yaml"
        write_whole(destination, yaml.safe_dump(definition, sort_keys=False))
        self.ledger.record(definition, origin=origin, evaluation=evaluation, repair=repair)
        self.loader.load(destination)
        return destination

    def _origin_path(self, name: str) -> Path:
        return self.candidate_dir / f"{name}.origin.json"


def sanitize_name(value: str) -> str:
    name = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")[:64]
    if len(name) < 3:
        name = f"skill_{name or 'task'}"
    if not name[0].isalpha():
        name = f"skill_{name}"
    return name
