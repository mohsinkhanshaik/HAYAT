"""Every event type the code publishes is one the event bus accepts.

EventBus.publish raises on an unknown type, and publishers catch that and carry on, so a missing registration
silently loses the record. Until 2026-11-20 the full camera test's CAMERA_CHECK_FINISHED was never written down this
way; earlier, unregistered answer-guard events crashed the very turn they were correcting (see app/events.py).
"""
import ast
import re

from app.config import PROJECT_ROOT
from app.events import EVENT_TYPES

EVENT_NAME = re.compile(r"^[A-Z][A-Z0-9_]+$")


def published_event_types() -> dict[str, list[str]]:
    """Event type -> where it is published, for every literal first argument of a call to *publish(...)."""
    found: dict[str, list[str]] = {}
    for path in sorted((PROJECT_ROOT / "app").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            function = node.func
            name = (function.attr if isinstance(function, ast.Attribute)
                    else function.id if isinstance(function, ast.Name) else "")
            if not name.endswith("publish"):
                continue
            first = node.args[0]
            options = [first.body, first.orelse] if isinstance(first, ast.IfExp) else [first]
            for option in options:
                if isinstance(option, ast.Constant) and isinstance(option.value, str) and EVENT_NAME.match(option.value):
                    where = f"{path.relative_to(PROJECT_ROOT).as_posix()}:{node.lineno}"
                    found.setdefault(option.value, []).append(where)
    return found


def test_every_published_event_type_is_registered():
    unknown = {name: places for name, places in published_event_types().items() if name not in EVENT_TYPES}
    assert not unknown, f"EventBus.publish raises on these unregistered event types: {unknown}"


def test_the_scan_sees_the_real_publishers():
    # Guards the scan itself: if call shapes changed and it found nothing, the test above would pass vacuously.
    published = published_event_types()
    assert {"TOOL_STARTED", "RECOVERY_VERIFIED", "RECOVERY_FAILED", "CAMERA_CHECK_FINISHED"} <= set(published)
    assert len(published) >= 40
