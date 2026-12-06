"""Running a model's code for the championship: hidden tests for code tasks, and the calculation tool a candidate may
call while answering. Both run through HAYAT's own sandbox (``app/compute_sandbox.py``), so the championship measures
exactly the walls HAYAT itself uses: a source check, a separate isolated interpreter, and a time limit."""
from __future__ import annotations

from app.compute_sandbox import ALLOWED_MODULES, FORBIDDEN_NAMES, check_source, run_snippet, run_tests

__all__ = ["ALLOWED_MODULES", "FORBIDDEN_NAMES", "check_source", "run_code", "run_snippet", "run_task_code"]


def run_code(code: str, tests: list[dict], entry: str | None, timeout: float = 30.0) -> dict:
    return run_tests(code, tests, entry, timeout)


def run_task_code(task, code: str) -> tuple[bool, str]:
    result = run_code(code, task.meta["tests"], task.meta.get("entry"))
    if not result.get("loaded"):
        return False, result.get("error", "did not load")
    if result.get("error"):
        return False, result["error"]
    ok = result["passed"] == result["total"]
    why = "" if ok else f"passed {result['passed']}/{result['total']}; first failure {result.get('first_failure')}"
    return ok, why[:400]
