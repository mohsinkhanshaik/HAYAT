"""Where every trusted skill came from, what it was checked against, and every version it has had.

A declarative skill (app/skills/loader.py) runs a fixed list of tool calls once it is trusted. Trust used to be one
``trusted: true`` line in a YAML file: a file edited after promotion, damaged on disk, or dropped into the skills
folder with that line ran as if it had been reviewed, and a promotion could not be taken back. Here:

- **Provenance.** Each trusted version is recorded in ``manifest.json`` in the skills folder: its digest, where it
  came from (promoted from a candidate learned from a task, trusted by the owner, a rollback, adopted when this record
  began), when, and the evaluation it passed. The record is append-only; every version's text is kept under
  ``versions/<name>/``.
- **Corruption protection.** Files are written whole or not at all (a temporary file, then a rename). On loading, a
  trusted skill whose text does not match its recorded digest, or that was never recorded, is held: it can be
  inspected but not run, and the reason is reported. A damaged manifest holds every trusted skill (fail closed).
- **Independent evaluation.** Before trust, a skill is checked by code other than what proposed it, against the tools
  as registered now: every step's tool exists, and accepts the step's arguments (inputs filled with the smallest
  valid values). The highest risk tier among its steps is recorded. Running a trusted skill still goes through the
  tool registry, so each step meets the same permissions and approvals as any other call.
- **Reversible.** ``rollback`` restores the previous version, ``demote`` withdraws trust; both are new versions in
  the record, so nothing is erased.

Not a defence against someone who can write HAYAT's own files: they could change the code too. Built-in skills
(app/skills/builtin) are part of the code and reviewed with it.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

EVALUATOR = "app/skills/provenance.py v1"
_PLACEHOLDER = re.compile(r"\{\{([a-zA-Z_][a-zA-Z0-9_]*)\}\}")


def canonical(definition: dict[str, Any]) -> str:
    """The skill's content in one fixed form (key order and the loader's ``path`` do not count)."""
    return yaml.safe_dump({key: value for key, value in definition.items() if key != "path"}, sort_keys=True,
                          allow_unicode=True)


def digest(definition: dict[str, Any]) -> str:
    return hashlib.sha256(canonical(definition).encode("utf-8")).hexdigest()


def write_whole(path: Path, text: str) -> None:
    """Write a file so that it is either the old text or the new one, never half of either."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# --- Evaluation --------------------------------------------------------------------------------------------------------

def _sample(value: Any, schema: dict[str, Any], inputs: list[str]) -> Any:
    """The step's arguments with each input filled in: a whole-value input gets the smallest value its property
    accepts, an input inside a longer string gets a placeholder word."""
    from app.evaluation.certification import minimal

    if isinstance(value, str):
        whole = _PLACEHOLDER.fullmatch(value)
        if whole and whole[1] in inputs:
            return minimal(schema or {})
        return _PLACEHOLDER.sub(lambda match: "sample" if match[1] in inputs else match[0], value)
    if isinstance(value, dict):
        properties = (schema or {}).get("properties") or {}
        return {key: _sample(item, properties.get(key, {}), inputs) for key, item in value.items()}
    if isinstance(value, list):
        items = (schema or {}).get("items") if isinstance((schema or {}).get("items"), dict) else {}
        return [_sample(item, items, inputs) for item in value]
    return value


def evaluate(definition: dict[str, Any], tools: Any) -> dict[str, Any]:
    """Check a skill against the tools as registered now. Passing says each step would be admitted; it does not say
    the skill does what its description says (that is for the owner who promotes it)."""
    from jsonschema import ValidationError, validate

    from app.safety.authority import CATEGORY_TIERS, RiskTier

    problems: list[str] = []
    steps: list[dict[str, Any]] = []
    registered = set(tools.names())
    inputs = list(definition.get("inputs") or [])
    for index, step in enumerate(definition.get("steps") or [], start=1):
        name = step.get("tool", "")
        if name not in registered:
            problems.append(f"step {index}: {name} is not a registered tool")
            continue
        spec = tools.get(name)
        tier = CATEGORY_TIERS.get(spec.permission, RiskTier.EXTENDED)
        try:
            validate(instance=_sample(deepcopy(step.get("arguments") or {}), spec.input_schema, inputs),
                     schema=spec.input_schema)
        except ValidationError as error:
            problems.append(f"step {index}: {name} would refuse its arguments ({error.message[:100]})")
        steps.append({"tool": name, "permission": spec.permission, "tier": tier.name,
                      "schema": hashlib.sha256(json.dumps(spec.input_schema, sort_keys=True).encode()).hexdigest()[:16]})
    if any(step["tier"] == RiskTier.PROHIBITED.name for step in steps):
        problems.append("a step's risk tier is prohibited")
    highest = max((RiskTier[step["tier"]] for step in steps), default=RiskTier.PASSIVE)
    return {"passed": not problems, "problems": problems, "steps": steps, "highest_tier": highest.name,
            "evaluated_at": _now(), "evaluator": EVALUATOR}


# --- The record --------------------------------------------------------------------------------------------------------

class SkillLedger:
    """``manifest.json`` and ``versions/`` in the skills folder."""

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self.path = self.directory / "manifest.json"
        self.versions = self.directory / "versions"

    # The manifest carries a checksum of its own entries, so damage is told from a deliberate record.
    def _read(self) -> dict[str, Any] | None:
        """The manifest, {} when none was ever written, None when it is damaged."""
        if not self.path.exists():
            return {} if not self.versions.exists() else None   # versions without a manifest: it was lost
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            entries = data["skills"]
            expected = hashlib.sha256(json.dumps(entries, sort_keys=True).encode("utf-8")).hexdigest()
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return entries if data.get("checksum") == expected else None

    def _write(self, entries: dict[str, Any]) -> None:
        checksum = hashlib.sha256(json.dumps(entries, sort_keys=True).encode("utf-8")).hexdigest()
        write_whole(self.path, json.dumps({"version": 1, "checksum": checksum, "skills": entries}, indent=1,
                                          sort_keys=True) + "\n")

    @property
    def damaged(self) -> bool:
        return self._read() is None

    def history(self, name: str) -> list[dict[str, Any]]:
        return deepcopy((self._read() or {}).get(name, []))

    def record(self, definition: dict[str, Any], *, origin: dict[str, Any], evaluation: dict[str, Any] | None = None,
               repair: bool = False) -> dict[str, Any]:
        """Append a version: its text is kept under versions/, its digest and origin in the manifest. ``repair``
        (the owner trusting a skill again) sets a damaged manifest aside and starts a new one."""
        entries = self._read()
        if entries is None:
            if not repair:
                raise RuntimeError("The skills record is damaged; trust a skill again to start a new record.")
            if self.path.exists():
                os.replace(self.path, self.path.with_name(f"manifest.damaged-{int(time.time())}.json"))
            entries = {}
        name = definition["name"]
        versions = entries.setdefault(name, [])
        # After the record was repaired, earlier versions' texts are still on disk: never write over one.
        kept = [int(path.stem) for path in (self.versions / name).glob("*.yaml") if path.stem.isdigit()]
        number = max([entry["version"] for entry in versions] + kept + [0]) + 1
        text = canonical(definition)
        write_whole(self.versions / name / f"{number}.yaml", text)
        entry = {"version": number, "digest": digest(definition), "trusted": bool(definition.get("trusted")),
                 "origin": origin, "evaluation": evaluation, "recorded_at": _now()}
        versions.append(entry)
        self._write(entries)
        return deepcopy(entry)

    def verify(self, definition: dict[str, Any]) -> str:
        """"" when this trusted skill is the one recorded last; otherwise why it is held."""
        entries = self._read()
        if entries is None:
            return "the skills record is damaged, so no trusted skill from the skills folder runs until one is trusted again"
        versions = entries.get(definition["name"]) or []
        if not versions:
            return "it was marked trusted outside promotion (no record of where it came from)"
        last = versions[-1]
        if not last.get("trusted"):
            return "its trust was withdrawn (demoted); promote or roll back to trust it again"
        if last["digest"] != digest(definition):
            return f"it changed since version {last['version']} was trusted (its text no longer matches the record)"
        return ""

    def adopt(self, definitions: list[dict[str, Any]]) -> list[str]:
        """When no record was ever written: record the skills already trusted, once, so later changes are seen."""
        if self._read() != {} or self.path.exists():
            return []
        adopted = []
        for definition in definitions:
            if definition.get("trusted") and definition.get("valid") is not False:
                self.record(definition, origin={"kind": "adopted",
                                                "note": "already trusted when the skills record began"})
                adopted.append(definition["name"])
        if not adopted:
            self._write({})
        return adopted

    def stored(self, name: str, version: int) -> dict[str, Any]:
        """A recorded version's text, checked against its digest."""
        entry = next((item for item in self.history(name) if item["version"] == version), None)
        if entry is None:
            raise ValueError(f"{name} has no version {version}.")
        definition = yaml.safe_load((self.versions / name / f"{version}.yaml").read_text(encoding="utf-8"))
        if digest(definition) != entry["digest"]:
            raise RuntimeError(f"Version {version} of {name} is damaged (its text no longer matches the record).")
        return definition
