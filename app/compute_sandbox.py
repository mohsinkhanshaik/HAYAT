"""Exact calculation in a sandbox: short Python programs a model writes to count, enumerate, search or check.

Three walls, because the code comes from a model: the source is checked first (only pure-computation modules may be
imported; no file, process, network, reflection or dunder access); it then runs in a separate isolated interpreter
(``python -I``) in an empty temporary folder, with a reduced set of builtins and an import hook that admits only the
same modules; and it is stopped after a time limit. Nothing a model writes runs inside HAYAT's own process, and this is
not the general Python tool (``app/tools/python_runner.py``), which works on the owner's files under his permissions.
"""
from __future__ import annotations

import ast
import json
import logging
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ALLOWED_MODULES = frozenset({
    "math", "itertools", "collections", "functools", "heapq", "bisect", "re", "string", "fractions", "decimal",
    "statistics", "typing", "dataclasses", "operator", "copy", "enum", "array", "abc", "__future__",
})
FORBIDDEN_NAMES = frozenset({
    "open", "exec", "eval", "compile", "__import__", "globals", "locals", "vars", "input", "breakpoint", "exit",
    "quit", "help", "memoryview", "getattr", "setattr", "delattr", "__builtins__", "__loader__", "__spec__",
})
_REMOVED_BUILTINS = ("open", "exec", "eval", "compile", "input", "breakpoint", "exit", "quit", "help", "memoryview",
                     "globals", "locals", "vars", "getattr", "setattr", "delattr")


def check_source(code: str) -> str | None:
    """Why this code may not run, or None."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return f"syntax error: {exc.msg} (line {exc.lineno})"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in ALLOWED_MODULES:
                    return f"imports {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] not in ALLOWED_MODULES:
                return f"imports from {node.module}"
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            return f"uses {node.id}"
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__") and node.attr != "__name__":
            return f"touches {node.attr}"
    return None


_PRELUDE = r'''
import json, sys
ALLOWED = set(json.loads(sys.argv[2]))
import builtins as _b
_real_import = _b.__import__
def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
    if name.split(".")[0] not in ALLOWED:
        raise ImportError("not allowed: " + name)
    return _real_import(name, globals, locals, fromlist, level)
safe = {k: getattr(_b, k) for k in dir(_b) if k not in REMOVED}
safe["__import__"] = _guarded_import
'''

SNIPPET = "REMOVED = " + repr(_REMOVED_BUILTINS) + "\n" + _PRELUDE + r'''
import io, contextlib
code = open(sys.argv[1], encoding="utf-8").read()
out = io.StringIO()
try:
    with contextlib.redirect_stdout(out):
        exec(compile(code, "<tool>", "exec"), {"__builtins__": safe, "__name__": "__main__"})
except BaseException as exc:
    out.write("\n" + type(exc).__name__ + ": " + str(exc)[:300])
sys.stdout.write(out.getvalue()[-4000:])
'''

TESTS = "REMOVED = " + repr(_REMOVED_BUILTINS) + "\n" + _PRELUDE + r'''
payload = json.load(open(sys.argv[1], encoding="utf-8"))
space = {"__builtins__": safe, "__name__": "candidate"}
sys.setrecursionlimit(20000)
def plain(value):
    return json.loads(json.dumps(value, default=lambda o: repr(o)))
try:
    exec(compile(payload["code"], "<candidate>", "exec"), space)
except BaseException as exc:
    print(json.dumps({"loaded": False, "error": type(exc).__name__ + ": " + str(exc)[:200]}))
    sys.exit(0)
passed, first = 0, None
for test in payload["tests"]:
    name = test["fn"] or payload["entry"]
    try:
        got = plain(space[name](*test["args"]))
    except BaseException as exc:
        got = {"raises": type(exc).__name__}
    if got == test["expected"]:
        passed += 1
    elif first is None:
        first = {"fn": name, "args": test["args"], "expected": test["expected"], "got": got}
print(json.dumps({"loaded": True, "passed": passed, "total": len(payload["tests"]), "first_failure": first}))
'''


def _isolated(script: str, files: dict[str, str], timeout: float) -> subprocess.CompletedProcess | None:
    with tempfile.TemporaryDirectory(prefix="hayat-compute-") as folder:
        work = Path(folder)
        (work / "runner.py").write_text(script, encoding="utf-8")
        for name, text in files.items():
            (work / name).write_text(text, encoding="utf-8")
        env = {key: os.environ[key] for key in ("SYSTEMROOT", "PATH", "TEMP", "TMP") if key in os.environ}
        try:
            return subprocess.run([sys.executable, "-I", "-X", "utf8", str(work / "runner.py"),
                                   str(work / next(iter(files))), json.dumps(sorted(ALLOWED_MODULES))],
                                  cwd=work, env=env, capture_output=True, text=True, timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            return None


def run_snippet(code: str, timeout: float = 20.0) -> str:
    """Run a model's calculation and return what it printed (or why it was refused or stopped)."""
    reason = check_source(code)
    if reason:
        _recorded(False, error=f"refused before running: {reason}")
        return f"Refused before running: {reason}. Only pure calculation with the standard library is allowed."
    done = _isolated(SNIPPET, {"code.py": code}, timeout)
    if done is None:
        _recorded(False, error=f"stopped after {timeout:.0f} seconds")
        return f"Stopped: the code ran longer than {timeout:.0f} seconds."
    printed = (done.stdout or "") or "(the code printed nothing; print the values you need)"
    _recorded(done.returncode == 0, error="" if done.returncode == 0 else (done.stderr or "")[-200:], output=printed)
    return printed


def _recorded(ok: bool, *, error: str = "", output: str = "") -> None:
    """A calculation runs outside the tool registry; the execution record still has to know (app/execution_truth.py)."""
    try:
        from app.execution_truth import record

        record("python_calculation", "compute_sandbox", ok, error=error, output=output)
    except Exception:
        # Bookkeeping must never be the reason a calculation fails.
        from app.logging import log_swallowed

        log_swallowed(logging.getLogger(__name__), "recording a calculation in the execution record")


def run_tests(code: str, tests: list[dict], entry: str | None, timeout: float = 30.0) -> dict:
    """Run a model's code against hidden tests: {"loaded", "passed", "total", "first_failure"|"error"}."""
    reason = check_source(code)
    if reason:
        return {"loaded": False, "error": f"refused before running: {reason}", "passed": 0, "total": len(tests)}
    done = _isolated(TESTS, {"payload.json": json.dumps({"code": code, "tests": tests, "entry": entry})}, timeout)
    if done is None:
        return {"loaded": True, "error": f"timed out after {timeout:.0f} s", "passed": 0, "total": len(tests)}
    lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
    if not lines:
        return {"loaded": False, "error": (done.stderr or "no output")[-300:], "passed": 0, "total": len(tests)}
    result = json.loads(lines[-1])
    result.setdefault("passed", 0)
    result.setdefault("total", len(tests))
    return result
