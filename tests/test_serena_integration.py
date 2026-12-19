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


def _installed_serena(tmp_path, monkeypatch) -> MCPGateway:
    """A gateway with Serena registered as installed here (its executable a placeholder file)."""
    expected = serena.manifest(tmp_path)
    executable = Path(expected.command)
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"test placeholder")
    monkeypatch.setattr(serena, "manifest", lambda: expected)
    gateway = MCPGateway(tmp_path / "mcp.db", zero_cost_only=True)
    serena.register(gateway)
    return gateway


def test_serena_lookups_are_available_to_the_coding_planner(tmp_path, monkeypatch):
    from app.agent.planner import Planner
    from tests.test_planner import registry
    tools = registry(tmp_path)
    assert serena.register_tools(tools, _installed_serena(tmp_path, monkeypatch))
    candidates = Planner(tools)._candidate_tools("Find the VoiceManager class with Serena before refactoring its code")
    assert {"serena_symbols", "serena_find_symbol", "serena_references"} <= set(candidates)


def test_serenas_tools_are_not_offered_where_serena_is_not_installed(tmp_path, monkeypatch):
    # Live probe, 2026-12-16: on an install without Serena, "does it handle an empty string?" about a function HAYAT
    # had just written was planned as serena_symbols and answered "serena symbols failed: 'Unknown MCP server:
    # serena'".
    from app.agent.planner import Planner
    from tests.test_planner import registry

    from app.integrations.mcp_gateway import register_mcp_tools

    tools = registry(tmp_path)
    assert not serena.register_tools(tools, MCPGateway(tmp_path / "none.db", zero_cost_only=True))
    assert not any(name.startswith("serena_") for name in tools.names())
    # With the gateway's own tools registered, as at startup: the generic MCP tools are not offered in Serena's place
    # (the same probe then planned mcp_read_tool on a made-up "filesystem" server).
    register_mcp_tools(tools, MCPGateway(tmp_path / "none.db", zero_cost_only=True))
    candidates = Planner(tools)._candidate_tools("does the longest_palindrome function handle an empty string?")
    assert not any(name.startswith("serena_") for name in candidates)
    assert not {"mcp_servers", "mcp_tools", "mcp_read_tool"} & set(candidates)


def test_with_serena_the_gateway_tools_still_come_with_it(tmp_path, monkeypatch):
    from app.agent.planner import Planner
    from app.integrations.mcp_gateway import register_mcp_tools
    from tests.test_planner import registry

    tools = registry(tmp_path)
    register_mcp_tools(tools, _installed_serena(tmp_path, monkeypatch))
    candidates = set(Planner(tools)._candidate_tools("Find the VoiceManager class with Serena before refactoring"))
    assert {"serena_symbols", "mcp_read_tool"} <= candidates


def test_a_disabled_or_moved_serena_is_not_offered_either(tmp_path, monkeypatch):
    from tests.test_planner import registry

    gateway = _installed_serena(tmp_path, monkeypatch)
    gateway.register(serena.manifest(), enable=False)
    assert not serena.register_tools(registry(tmp_path), gateway)
    gateway.register(serena.manifest(), enable=True)
    Path(serena.manifest().command).unlink()  # uninstalled since it was registered
    assert not serena.installed(gateway)
