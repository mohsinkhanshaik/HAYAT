from dataclasses import replace
from pathlib import Path

import pytest

from app.integrations import serena
from app.integrations.mcp_gateway import MCPGateway


def test_local_serena_manifest_is_project_bound_and_separates_reads_from_writes(tmp_path, monkeypatch):
    expected = serena.manifest(tmp_path)
    executable = Path(expected.command)
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"test placeholder")
    monkeypatch.setattr(serena, "manifest", lambda: expected)
    gateway = MCPGateway(tmp_path / "mcp.db", zero_cost_only=True)
    serena.register(gateway)
    assert gateway._prepared("serena")[0].enabled
    assert "find_symbol" in expected.read_only_tools
    for name in ("replace_symbol_body", "rename_symbol", "execute_shell_command", "write_memory"):
        with pytest.raises(PermissionError):
            gateway.call("serena", name)
    for fake in (replace(expected, arguments=[*expected.arguments, "--project", "C:/"]),
                 replace(expected, read_only_tools=["replace_symbol_body"]),
                 replace(expected, secret_environment={"API_KEY": "secret"})):
        gateway.register(fake, enable=True)
        with pytest.raises(PermissionError, match="ZERO-COST"):
            gateway._prepared("serena")


def test_serena_lookups_are_available_to_the_coding_planner(tmp_path):
    from app.agent.planner import Planner
    from tests.test_planner import registry
    from types import SimpleNamespace
    calls = []
    tools = registry(tmp_path)
    serena.register_tools(tools, SimpleNamespace(call=lambda *a, **kw: calls.append((a, kw)) or {}))
    candidates = Planner(tools)._candidate_tools("Find the VoiceManager class with Serena before refactoring its code")
    assert {"serena_symbols", "serena_find_symbol", "serena_references"} <= set(candidates)
