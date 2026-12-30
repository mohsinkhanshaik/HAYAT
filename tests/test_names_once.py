"""A name at the top of a module means one thing.

``_POINTS_BACK`` in app/agent/conversation.py was given to a second pattern 170 lines below the first. Python takes the last one without a word, and so from 24 to 29 December
2026, HAYAT 1.6.0 included, "remember what I told you about the car?" was no longer seen as pointing back in quick talk.
"""
from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parents[1]


def given_twice(source: str) -> list[tuple[str, int, int]]:
    """(name, first line, second line) of what a module gives another meaning; a value made from the earlier one (TOPICS = {**MORE, **TOPICS}) is the same thing, longer."""
    first: dict[str, int] = {}
    found = []
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names, before = [node.name], {inner.id for inner in node.decorator_list for inner in ast.walk(inner) if isinstance(inner, ast.Name)} if node.decorator_list else set()
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names, before = [target.id for target in targets if isinstance(target, ast.Name)], {inner.id for inner in ast.walk(node.value) if isinstance(inner, ast.Name)}
        else:
            continue
        for name in names:
            if name in first and name not in before:
                found.append((name, first[name], node.lineno))
            first.setdefault(name, node.lineno)
    return found


def test_the_check_sees_what_it_is_for():
    assert given_twice("A = 1\nB = 2\nA = 3\n") == [("A", 1, 3)] and given_twice("def f(): pass\n\n\nf = None\n") == [("f", 1, 4)]
    assert given_twice("A = [1]\nA = A + [2]\nif True:\n    B = 1\nelse:\n    B = 2\n") == []


def test_no_module_gives_a_name_another_meaning():
    twice = defaultdict(list)
    for path in [*sorted((ROOT / "app").rglob("*.py")), *sorted((ROOT / "scripts").rglob("*.py")), ROOT / "bootstrap.py", ROOT / "run.py"]:
        if path.is_file() and (found := given_twice(path.read_text(encoding="utf-8-sig"))):
            twice[path.relative_to(ROOT).as_posix()] = found
    assert not twice, dict(twice)
