from __future__ import annotations

import logging
import re
from typing import Any

from app.agent.planner import PlanStep
from app.logging import log_swallowed
from app.tools.registry import ToolRegistry, ToolResult

_log = logging.getLogger(__name__)


class Executor:
    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry
        #: What files held when read_file read them, by path: the newest 64 (_keep_fingerprint).
        self._fingerprints: dict[str, str] = {}

    def execute(self, step: PlanStep, history: list[dict[str, Any]]) -> ToolResult:
        arguments = step.arguments
        # "expected_sha256": "{{steps.0.output.sha256}}" asks for the hash this task's own read returned, which is what
        # _read_sha supplies. Refused as an unfillable reference, the whole turn ended with no reply (red-team audit,
        # 2026-11-22, T27: "replace 'Dear Sir' with 'Dear Dr. Jonas' everywhere").
        if step.tool in _EDITS and _STEP_REFERENCE.search(str((arguments or {}).get("expected_sha256") or "")):
            arguments = {**arguments, "expected_sha256": ""}
        arguments = self._resolve(arguments, history)
        if step.tool in _EDITS:
            given, sha = str(arguments.get("expected_sha256") or "").strip().casefold(), self._read_sha(str(arguments.get("path") or ""), history)
            # A hash nobody showed it is made up. For one exact replacement the newest counts also when an older one is named: what changed the file was this task's own edit.
            if sha and given != sha and (step.tool == "edit_file" or not self._was_shown(given, history)):
                arguments = {**arguments, "expected_sha256": sha}
        result = self.registry.execute(step.tool, arguments)
        if step.tool == "read_file" and result.success:
            self._keep_fingerprint(result.output)
        return result

    def _keep_fingerprint(self, output: Any) -> None:
        """What a file held when read_file read it. That tool shows no hash, so the first edit after it was refused and cost another round of planning (sealed exam, 28 December 2026)."""
        import hashlib
        from pathlib import Path

        from app.document_text import DOCUMENTS

        path = Path(str((output or {}).get("path") or "")) if isinstance(output, dict) else Path("")
        try:
            if path.suffix.lower() in DOCUMENTS or not path.is_file() or path.stat().st_size > 5 * 1024 * 1024:
                return
            self._fingerprints.pop(_plain_path(path), None)
            self._fingerprints[_plain_path(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
            while len(self._fingerprints) > 64:
                self._fingerprints.pop(next(iter(self._fingerprints)))
        except OSError:
            log_swallowed(_log, "keeping what a file held when it was read")

    @staticmethod
    def _was_shown(sha: str, history: list[dict[str, Any]]) -> bool:
        """Whether a tool of this task returned this hash."""
        return bool(sha) and any(str(output.get("sha256") or "").casefold() == sha for event in history if isinstance(output := (event.get("result") or {}).get("output"), dict))

    def _read_sha(self, path: str, history: list[dict[str, Any]]) -> str:
        """The SHA-256 this task last read or wrote for ``path``, or "" (the edit is then refused as before).

        A plan cannot know a file's hash before it reads it, so the edits it planned left expected_sha256 empty and were
        refused ("File changed since it was read") although nothing had changed (benchmark, 2026-11-21). The hash
        from this task's own read keeps the check meaningful: a change by anything else since then is still refused.
        """
        from pathlib import Path

        root = getattr(getattr(self.registry, "permissions", None), "project_root", None)
        wanted = _plain_path(Path(path) if Path(path).is_absolute() or root is None else Path(root) / path)
        for event in reversed(history):
            output = (event.get("result") or {}).get("output") or {}
            if not isinstance(output, dict) or not (event.get("result") or {}).get("success"):
                continue
            if _plain_path(output.get("path") or "") == wanted:
                if output.get("sha256"):
                    return str(output["sha256"])
                if event.get("tool") == "read_file" and wanted in self._fingerprints:
                    return self._fingerprints[wanted]
        return ""

    def _resolve(self, value: Any, history: list[dict[str, Any]]) -> Any:
        if value == '{{desktop_observation_id}}':
            for event in reversed(history):
                if event.get('tool') != 'computer_observe':
                    continue
                result = event.get('result') or {}
                output = result.get('output') or {}
                token = output.get('observation_id') if isinstance(output, dict) else None
                if (result.get('success') and (event.get('verification') or {}).get('passed')
                        and isinstance(token, str) and token):
                    return token
                raise ValueError('The latest desktop observation is unverified; observe again before guarded input.')
            raise ValueError('Guarded input needs a verified computer_observe result; no observation token is available.')
        if value == "{{python_report_from_previous}}":
            matches: list[str] = []
            for event in reversed(history):
                output = event.get("result", {}).get("output") or {}
                if isinstance(output, dict) and isinstance(output.get("matches"), list):
                    matches = output["matches"]
                    break
            lines = ["# Python Files Report", "", f"Total Python files: **{len(matches)}**", "", "## Files", ""]
            lines.extend(f"- `{path}`" for path in matches)
            return "\n".join(lines) + "\n"
        if isinstance(value, dict):
            return {key: self._resolve(item, history) for key, item in value.items()}
        if isinstance(value, list):
            return [self._resolve(item, history) for item in value]
        # A model plan wrote "{{steps.0.output.contacts[0].id}}" and the tool got it literally (live, 2026-10-24).
        # Only the two placeholders above are filled in; a reference to another step's output is refused here.
        # Ordinary braces in content ("{{ name }}" in a template the owner asked for) are left alone.
        if isinstance(value, str) and _STEP_REFERENCE.search(value):
            raise ValueError("This plan step refers to an earlier step's output, which HAYAT cannot fill in; "
                             "nothing was run with it. Ask again with the exact name or ID.")
        return value


_STEP_REFERENCE = re.compile(r"\{\{\s*(?:steps?|step_?\d+|previous|prev|results?|outputs?)\s*[.\[]", re.IGNORECASE)
_EDITS = frozenset({"edit_file", "save_edited_file"})


def _plain_path(value: Any) -> str:
    return str(value).replace("\\", "/").lower().rstrip("/")


def refers_back(step: PlanStep) -> bool:
    """Whether a step's arguments use another step's output, which only a plan made after that step can know.

    An edit's expected_sha256 does not count: the executor fills it from the task's own read.
    """
    import json

    arguments = dict(step.arguments or {})
    if step.tool in _EDITS:
        arguments.pop("expected_sha256", None)
    # "calculate(<current_number> + 41)": a name in angle brackets is never arithmetic, it stands for a value an earlier
    # step returned. W11 (red-team audit, 2026-11-22) ran it six times, failing with "invalid syntax" each time, and
    # never wrote the file.
    if step.tool == "calculate" and _ANGLE_PLACEHOLDER.search(str(arguments.get("expression") or "")):
        return True
    # read_file("rt/A11/<discovered_filename>"): no Windows file name can hold "<" or ">" (red-team A11, 2026-12-09).
    if any(_ANGLE_PLACEHOLDER.search(str(arguments.get(name) or "")) for name in _PATHS):
        return True
    return bool(_STEP_REFERENCE.search(json.dumps(arguments, default=str)))


_PATHS = ("path", "paths", "source", "destination", "folder", "file", "root", "directory")
_ANGLE_PLACEHOLDER = re.compile(r"<\s*[A-Za-z_][\w\s-]{0,40}>")
