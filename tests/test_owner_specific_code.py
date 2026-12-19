"""Running code holds no owner-specific details: app/identity.py states the owner once (2026-12-12).

Before this, the creator's first name was written into two word lists as a word that names no subject (memory
retention, app/memory/retention.py, and research topics, app/learning/continuous.py). In anyone else's copy their own
name counted as a subject, and a question about a real person of that name lost the name. Two messages also used the
creator's name and a UPI handle of that shape as examples.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

from app import identity

ROOT = Path(__file__).resolve().parents[1]

#: User-visible help examples written with the creator's name, kept on purpose: (file, start of the string). The
#: creator is credited in every copy (app/identity.py, CREATOR). Any other occurrence in running code fails.
KEPT_EXAMPLES = {
    ("app/capabilities.py", "Press Start voice below the chat."),
    ("app/capabilities.py", "Fill in the contact form on example.com with my name "),
}


def _names() -> list[str]:
    first = {name.split()[0] for name in (identity.CREATOR, identity.OWNER_NAME, identity.OWNER_SHORT) if name.strip()}
    return sorted(first)


def _strings(tree: ast.AST):
    """Every string constant that is not a docstring (docstrings and comments may tell the history)."""
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docstrings.add(id(first.value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            yield node


def test_no_running_code_holds_the_owners_name():
    pattern = re.compile(r"(?i)\b(?:" + "|".join(map(re.escape, _names())) + r")\b")
    found = []
    for path in sorted((ROOT / "app").rglob("*.py")):
        name = path.relative_to(ROOT).as_posix()
        if name == "app/identity.py" or "avatar_web" in path.parts:
            continue
        for node in _strings(ast.parse(path.read_text(encoding="utf-8"))):
            if pattern.search(node.value) and not any(name == kept and node.value.startswith(start)
                                                      for kept, start in KEPT_EXAMPLES):
                found.append(f"{name}:{node.lineno}: {node.value[:80]!r}")
    assert not found, found


def test_the_owners_name_is_filtered_as_the_owner_whoever_owns_the_copy():
    from app.learning.continuous import _ASKING_NOISE
    from app.memory.retention import _STOP, _words

    assert identity.RESOLVED_OWNER_SHORT.lower() in _STOP
    assert identity.RESOLVED_OWNER_SHORT.casefold() in _ASKING_NOISE
    assert _words(f"{identity.RESOLVED_OWNER_SHORT} asked about tide tables") == ["asked", "tide", "tables"]


def test_the_examples_in_messages_are_neutral():
    source = (ROOT / "app" / "wallet_money.py").read_text(encoding="utf-8")
    assert "e.g. yourname@okhdfcbank" in source
    assert "for example: my phone" in (ROOT / "app" / "gui_remote.py").read_text(encoding="utf-8")
