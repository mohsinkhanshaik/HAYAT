"""Optional arguments a model fills with nothing count as left out (app/tools/registry.py)."""
from __future__ import annotations

import pytest

from app.safety.permissions import PermissionManager
from app.tools.registry import ToolRegistry, without_empty_choices

SCHEMA = {"type": "object", "required": ["name"], "properties": {
    "name": {"type": "string"}, "period": {"type": "string", "enum": ["day", "week"]}, "count": {"type": "integer"}, "note": {"type": "string"}, "parts": {"type": "array"}, "either": {"type": ["string", "null"]}, "free": {}, "mode": {"type": "string", "enum": ["", "fast"]},
    "short": {"type": "string", "minLength": 1}, "day": {"type": "string", "pattern": r"^\d{4}-\d\d-\d\d$"}, "choice": {"enum": ["a", "b"]}}}


@pytest.mark.parametrize(("given", "left"), [
    ({"name": "gold", "period": "", "count": None}, {"name": "gold"}), ({"name": "gold", "period": None, "parts": ""}, {"name": "gold"}), ({"name": "gold", "period": "day"}, {"name": "gold", "period": "day"}),
    ({"name": "", "note": "", "either": None, "free": "", "mode": ""}, {"name": "", "note": "", "either": None, "free": "", "mode": ""}),          # an empty text may mean something here
    ({"name": "gold", "short": "", "day": "", "choice": ""}, {"name": "gold"}), ({"name": "gold", "day": "2026-12-22"}, {"name": "gold", "day": "2026-12-22"}),
    ({"name": None}, {"name": None}), ({"name": "gold", "other": ""}, {"name": "gold", "other": ""}), ({"name": "gold", "count": 0, "parts": []}, {"name": "gold", "count": 0, "parts": []}),
])
def test_what_counts_as_left_out(given, left):
    assert without_empty_choices(given, SCHEMA) == left


def test_a_tool_runs_and_still_refuses_a_wrong_choice(tmp_path):
    seen = []
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    registry.register("price", "A price.", {**SCHEMA, "additionalProperties": False}, "safe", "system_read", lambda **given: seen.append(given) or {"ok": True})
    assert registry.execute("price", {"name": "gold", "period": "", "count": None}).success and seen == [{"name": "gold"}]
    assert "is not one of" in registry.execute("price", {"name": "gold", "period": "year"}).error and "required" in registry.execute("price", {"period": ""}).error
    assert not registry.execute("price", {"name": None}).success and len(seen) == 1


def test_a_price_with_an_empty_period():
    """The live case: the brain asked for the gold price over the span ""."""
    from app.money_rates import register_money_rates_tools

    class Rates:
        def commodity(self, *_names, **given):
            assert "span" not in given
            return {"given": given}

        convert = index = commodity

    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}))
    register_money_rates_tools(registry, Rates())
    result = registry.execute("commodity_price", {"name": "gold", "span": "", "unit": "", "currency": ""})
    assert result.success, result.error
