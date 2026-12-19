"""Project-scoped local Serena code intelligence through HAYAT's MCP gateway."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from app.config import PROJECT_ROOT

SERVER_ID = "serena"
#: Registered only where Serena is installed and registered (see register_tools).
TOOL_NAMES = ("serena_symbols", "serena_find_symbol", "serena_references")
SOURCE_REVISION = "6e5c3776d4e67befaab7c290bc29b0279c98d1ed"
READ_ONLY_TOOLS = frozenset({
    "initial_instructions", "get_current_config", "check_onboarding_performed",
    "get_symbols_overview", "find_symbol", "find_referencing_symbols", "search_for_pattern",
    "find_implementations", "find_declaration", "get_diagnostics_for_file",
    "list_memories", "read_memory",
})


def manifest(root: Path = PROJECT_ROOT):
    from app.integrations.mcp_gateway import MCPServerManifest

    root = root.resolve()
    executable = root / "data/tools/serena" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return MCPServerManifest(
        server_id=SERVER_ID, name="Serena · HAYAT code intelligence", command=str(executable),
        arguments=[str(root / "scripts/serena_mcp.py"), "start-mcp-server", "--context", "ide", "--project", str(root),
                   "--agent-interface", "tools", "--enable-web-dashboard", "false",
                   "--open-web-dashboard", "false", "--log-level", "WARNING"],
        read_only_tools=sorted(READ_ONLY_TOOLS),
    )


def is_local_manifest(item) -> bool:
    """Only this installed, project-bound server is admitted as zero-cost local tooling."""
    expected = manifest()
    return (item.server_id == SERVER_ID and Path(item.command).resolve() == Path(expected.command).resolve()
            and Path(expected.command).is_file() and item.arguments == expected.arguments
            and not item.secret_environment and set(item.read_only_tools) <= READ_ONLY_TOOLS)


def register(gateway):
    return gateway.register(manifest(), enable=True)


def installed(gateway) -> bool:
    """Whether this computer's HAYAT has its project-local Serena: registered with the MCP gateway, enabled, and the
    installed server the gateway admits (``is_local_manifest``: its own executable present, read-only tools only)."""
    try:
        item = gateway.get(SERVER_ID)
    except (KeyError, AttributeError, OSError, ValueError, sqlite3.Error):
        return False
    return bool(getattr(item, "enabled", False)) and is_local_manifest(item)


def register_tools(registry, gateway) -> bool:
    """Expose bounded code lookups directly so the planner can select them for coding tasks, where Serena is there.

    Registered without it (live probe, 2026-12-16), "does it handle an empty string?" about a function HAYAT had just
    written was planned as ``serena_symbols`` and answered "serena symbols failed: 'Unknown MCP server: serena'". An
    install that has not set Serena up is not offered its tools; once it is registered they come with the next start.
    Returns whether they were registered."""
    if not installed(gateway):
        return False
    path = {"type": "string", "description": "Source path relative to the HAYAT project root."}
    registry.register(
        "serena_symbols", "Use local Serena to inspect the classes and functions in a HAYAT source file.",
        {"type": "object", "properties": {"relative_path": path}, "required": ["relative_path"]},
        "medium", "mcp_read", lambda relative_path: gateway.call(SERVER_ID, "get_symbols_overview",
            {"relative_path": relative_path, "depth": 1, "max_answer_chars": 16000}),
    )
    registry.register(
        "serena_find_symbol", "Find a HAYAT class, function or method with local Serena; optionally read its body.",
        {"type": "object", "properties": {"name_path_pattern": {"type": "string"}, "relative_path": path,
         "include_body": {"type": "boolean"}}, "required": ["name_path_pattern", "relative_path"]},
        "medium", "mcp_read", lambda name_path_pattern, relative_path, include_body=False: gateway.call(
            SERVER_ID, "find_symbol", {"name_path_pattern": name_path_pattern, "relative_path": relative_path,
                                      "include_body": include_body, "max_answer_chars": 16000}),
    )
    registry.register(
        "serena_references", "Find references to a HAYAT code symbol before changing it, using local Serena.",
        {"type": "object", "properties": {"name_path": {"type": "string"}, "relative_path": path},
         "required": ["name_path", "relative_path"]}, "medium", "mcp_read",
        lambda name_path, relative_path: gateway.call(SERVER_ID, "find_referencing_symbols",
            {"name_path": name_path, "relative_path": relative_path, "max_answer_chars": 16000}),
    )
    return True
