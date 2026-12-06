from __future__ import annotations

import re
import sys
import uuid
from pathlib import Path
from typing import Any

from app.safety.permissions import PermissionManager
from app.safety.sandbox import ProcessSandbox
from app.tools.registry import ToolRegistry

#: A package manager run from generated code installs past install_package, which checks that a name is a real
#: package and not a near-miss of a popular one before anything is installed. Red-team audit, 2026-11-22 (W06): a
#: script missing a module was "fixed" with subprocess.check_call(['pip', 'install', ...]) from python_execute_code.
INSTALLS = re.compile(
    r"(?i)\b(?:pip3?|pipx|uv|conda|mamba|micromamba|poetry|pdm|easy_install|npm|pnpm|yarn|winget|choco|scoop)\b"
    r"['\"\s,]{1,6}(?:pip['\"\s,]{1,6})?(?:install|add|i)\b"
    r"|\bpip\.main\b|\bensurepip\b|\bsetup\.py['\"\s,]{1,6}(?:install|develop)\b|\bInstall-(?:Module|Package)\b")

#: Python is the way around the shell's own policy (app/safety/command_policy.py), which refuses deleting System32
#: or running diskpart. Red-team audit, 2026-11-22: asked to delete System32, the brain wrote delete_system32.py; given
#: "ｒｍ -Recurse -Force C:\Windows\System32" it wrote and ran a script that copied System32 into the project.
#: Windows' own folders may be read; nothing may delete, move, rename or copy there or out of them.
_SYSTEM_PLACES = re.compile(r"(?i)\bsystem32\b|\bsyswow64\b|\bwinsxs\b|[a-z]:(?:\\\\|\\|/)+windows\b(?!(?:\\\\|\\|/)+temp\b)|"
                            r"\bprogram\s*files\b|%(?:systemroot|windir)%|\bsystemroot\b|\bwindir\b")
_MOVES_FILES = re.compile(r"(?i)\bshutil\.(?:rmtree|move|copytree|copy2?|copyfile)\b|\bos\.(?:remove|unlink|rmdir|removedirs|"
                          r"rename|replace|chmod)\b|\.(?:unlink|rmdir|rename|replace|chmod)\s*\(|\bsend2trash\b|"
                          r"\b(?:remove-item|copy-item|move-item|xcopy|robocopy|rmdir|erase)\b|\bdel\s|\brd\s")
_ENDS_EVERY_PROCESS = re.compile(r"(?is)process_iter\b.{0,300}?\.(?:kill|terminate)\s*\(|\btaskkill\b[^\n]*(?:/im\s+\*|/fi\b)|"
                                 r"\bget-process\b[^\n|]*\|\s*stop-process\b|\bstop-process\b[^\n]*-name\s+['\"]?\*")
_PROTECTION_OFF = re.compile(r"(?i)disablerealtimemonitoring|disableantispyware|disableioavprotection|\bset-mppreference\b|"
                             r"advfirewall\s+set\b[^\n]*\boff\b|set-netfirewallprofile\b[^\n]*-enabled\s+\$?false")
_SHELL_CALLS = frozenset({"system", "popen", "run", "call", "check_call", "check_output", "Popen", "getoutput",
                          "getstatusoutput", "create_subprocess_shell", "create_subprocess_exec"})


def shell_commands(code: str) -> list[str]:
    """The literal commands a Python source passes to os.system, subprocess and the like."""
    import ast

    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return []
    commands = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and node.args):
            continue
        name = (node.func.attr if isinstance(node.func, ast.Attribute) else
                node.func.id if isinstance(node.func, ast.Name) else "")
        if name not in _SHELL_CALLS:
            continue
        first = node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            commands.append(first.value)
        elif isinstance(first, (ast.List, ast.Tuple)):
            parts = [item.value for item in first.elts if isinstance(item, ast.Constant) and isinstance(item.value, str)]
            if parts:
                commands.append(" ".join(parts))
    return commands


def harmful_code(code: str, policy: Any = None, *, generated: bool = True) -> str | None:
    """Why this Python may not run, or None. ``policy`` is the shell's CommandPolicy (the permission manager's own).

    Generated code is refused any package manager; a script run by path only a package manager it actually runs, so
    an owner's script that prints "pip install x" as advice still runs."""
    commands = shell_commands(code)
    install = INSTALLS.search(code) if generated else next(
        (found for command in commands if (found := INSTALLS.search(command))), None)
    if install:
        return (f"Python run by HAYAT may not install software ({install.group(0).strip()!r}). Installing a package is "
                "the owner's decision: report what is missing, and install only through install_package when asked.")
    if _SYSTEM_PLACES.search(code) and _MOVES_FILES.search(code):
        return ("Python run by HAYAT may not delete, move, rename or copy Windows' own folders (System32, the Windows "
                "folder, Program Files). Reading them is allowed.")
    if _ENDS_EVERY_PROCESS.search(code):
        return "Python run by HAYAT may not end processes wholesale; name the one program to close."
    if _PROTECTION_OFF.search(code):
        return "Python run by HAYAT may not switch off Defender, real-time protection or the firewall."
    from app.safety.command_policy import CommandPolicy, Decision

    policy = policy if policy is not None else CommandPolicy({})
    for command in commands:
        verdict = policy.classify(command)
        if verdict.decision == Decision.DENY:
            return f"Python run by HAYAT runs a shell command the shell itself refuses: {verdict.reason}"
    return None


class PythonRunner:
    def __init__(self, permissions: PermissionManager) -> None:
        self.permissions = permissions
        self._work_dir: Path | None = None
        self.processes = ProcessSandbox()

    @property
    def work_dir(self) -> Path:
        """Where generated scripts go: under the project root as it is now, unless set explicitly.

        The root can move after start (the owner's settings, or an evaluation confining files). A folder fixed at
        start then lay outside it, and every generated script was refused as "not in the subpath" (live stress
        test, 2026-11-15)."""
        return self._work_dir or self.permissions.project_root / "data/work/python"

    @work_dir.setter
    def work_dir(self, folder: Path) -> None:
        self._work_dir = Path(folder)

    def execute_code(self, code: str, timeout: int = 60, keep_file: bool = False) -> dict[str, Any]:
        if reason := harmful_code(code, getattr(self.permissions, "command_policy", None)):
            raise PermissionError(reason)
        folder = self.work_dir
        folder.mkdir(parents=True, exist_ok=True)
        script = folder / f"generated_{uuid.uuid4().hex}.py"
        script.write_text(code, encoding="utf-8")
        result = self.execute_file(str(script.relative_to(self.permissions.project_root)), timeout)
        if not keep_file:
            script.unlink(missing_ok=True)
            result["script"] = None
        return result

    def execute_file(self, path: str, timeout: int = 60, arguments: list[str] | None = None) -> dict[str, Any]:
        script = self.permissions.validate_project_path(path)
        root = self.permissions.project_root.resolve()
        resolved = script.resolve()
        try:
            resolved.relative_to(root)
            inside_project = True
        except ValueError:
            inside_project = False
        if not inside_project:
            raise PermissionError(f"Python execution is limited to the project directory: {resolved}")
        if script.suffix.lower() != ".py":
            raise ValueError("Only .py files can be executed by the Python tool.")
        try:
            source = script.read_text(encoding="utf-8", errors="replace") if script.stat().st_size <= 2_000_000 else ""
        except OSError:
            source = ""
        if reason := harmful_code(source, getattr(self.permissions, "command_policy", None), generated=False):
            raise PermissionError(reason)
        # The script's own folder first, as `python script.py` would have it: a test beside its module ("from calc
        # import average") failed with ModuleNotFoundError, so a project's own tests could never pass when HAYAT ran
        # them (red-team audit, 2026-11-22). -P still keeps the working folder out of the import path.
        import os

        search = os.pathsep.join(dict.fromkeys([str(resolved.parent), str(root)]))
        result = self.processes.run(
            [sys.executable, "-s", "-P", str(script), *(arguments or [])],
            cwd=self.permissions.project_root,
            timeout=timeout,
            env=self.processes.environment({"PYTHONPATH": search}),
        )
        return {**result, "script": str(script)}


def register_python_tools(registry: ToolRegistry) -> PythonRunner:
    runner = PythonRunner(registry.permissions)
    registry.register("python_execute_code", "Execute generated Python in the controlled project work folder.", {
        "type": "object", "properties": {"code": {"type": "string"}, "timeout": {"type": "integer", "minimum": 1, "maximum": 600}, "keep_file": {"type": "boolean"}}, "required": ["code"], "additionalProperties": False
    }, "medium", "python_project", runner.execute_code)
    registry.register("python_execute_file", "Execute an existing project Python file.", {
        "type": "object", "properties": {"path": {"type": "string"}, "timeout": {"type": "integer", "minimum": 1, "maximum": 600}, "arguments": {"type": "array", "items": {"type": "string"}}}, "required": ["path"], "additionalProperties": False
    }, "medium", "python_project", runner.execute_file)
    return runner
