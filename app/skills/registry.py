from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import re
from typing import Any

from app.skills.loader import SkillLoader
from app.skills.provenance import SkillLedger
from app.tools.registry import ToolRegistry, ToolResult


class SkillRegistry:
    def __init__(self, tools: ToolRegistry, loader: SkillLoader | None = None) -> None:
        self.tools = tools
        self.loader = loader or SkillLoader()
        self.skills: dict[str, dict[str, Any]] = {}
        self.issues: list[dict[str, Any]] = []

    def reload(self) -> None:
        self.skills.clear()
        self.issues.clear()
        builtin = SkillLoader(Path(__file__).parent / 'builtin')
        # Skills in the skills folder run only as the version recorded when they were trusted (app/skills/
        # provenance.py); the first time, the ones already trusted are recorded as they are. Built-in skills are
        # part of the code.
        ledger = SkillLedger(self.loader.directory)
        found = self.loader.discover()
        ledger.adopt(found)
        checked = []
        for skill in found:
            if skill.get("trusted") and skill.get("valid") is not False:
                held = ledger.verify(skill)
                if held:
                    self.issues.append({'name': skill['name'], 'reason': f'Held, not run: {held}'})
                    skill = skill | {"trusted": False, "held": held}
            checked.append(skill)
        for skill in [*builtin.discover(), *checked]:
            if skill.get("valid") is False:
                self.issues.append({'name': skill['name'], 'reason': 'Invalid declarative skill definition'})
                continue
            unknown = set(skill["tools"]) - set(self.tools.names())
            if unknown:
                self.issues.append({'name': skill['name'], 'reason': 'Missing registered tools: ' + ', '.join(sorted(unknown))})
                continue
            self.skills[skill["name"]] = skill

    def inventory(self) -> dict[str, Any]:
        return {'trusted': sum(bool(skill.get('trusted')) for skill in self.skills.values()),
                'untrusted': sum(not bool(skill.get('trusted')) for skill in self.skills.values()),
                'names': sorted(self.skills), 'issues': deepcopy(self.issues)}

    def execute(self, name: str, inputs: dict[str, Any]) -> list[ToolResult]:
        skill = self.skills[name]
        if not skill.get("trusted", False):
            raise PermissionError("Untrusted skills may be inspected but cannot be activated.")
        missing = set(skill["inputs"]) - set(inputs)
        if missing:
            raise ValueError(f"Missing skill inputs: {sorted(missing)}")
        results = []
        for step in skill["steps"]:
            arguments = substitute(deepcopy(step["arguments"]), inputs)
            result = self.tools.execute(step["tool"], arguments)
            results.append(result)
            if not result.success:
                break
        return results


def substitute(value: Any, inputs: dict[str, Any]) -> Any:
    if isinstance(value, str):
        exact = re.fullmatch(r'\{\{([a-zA-Z_][a-zA-Z0-9_]*)\}\}', value)
        if exact and exact[1] in inputs:
            return deepcopy(inputs[exact[1]])
        for key, replacement in inputs.items():
            value = value.replace("{{" + key + "}}", str(replacement))
        return value
    if isinstance(value, dict):
        return {key: substitute(item, inputs) for key, item in value.items()}
    if isinstance(value, list):
        return [substitute(item, inputs) for item in value]
    return value
