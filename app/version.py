"""Which HAYAT this is.

``VERSION`` is the release this code is, or builds on in the source repository between releases: the newest entry of
the published changelog, tagged ``v{VERSION}`` on GitHub. Until December 2026 HAYAT had no version of its own; the
number lived only in the changelog and the Git tags, so neither HAYAT nor its owner could say which release a copy
was. tests/test_version.py keeps this number, the published changelog, the README's "New in" line and, in the source
repository, the record of publications (release/published.json) in step, so a release cannot go out under an old
number. ``scripts/release_sync.py status`` compares a copy with what is published.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

VERSION = "1.3.0"
REPOSITORY = "https://github.com/mohsinkhanshaik/HAYAT"
ROOT = Path(__file__).resolve().parents[1]


def release_url(version: str = VERSION) -> str:
    return f"{REPOSITORY}/releases/tag/v{version}"


def parse(version: str) -> tuple[int, ...]:
    """"1.2.0" or "v1.2.0" as (1, 2, 0), for comparing versions; ValueError when it is not one."""
    parts = version.strip().removeprefix("v").split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise ValueError(f"not a version: {version!r}")
    return tuple(int(part) for part in parts)


def _git_folder(root: Path) -> Path | None:
    folder = root / ".git"
    if folder.is_file():  # a worktree or submodule: "gitdir: <path>"
        text = folder.read_text(encoding="utf-8").strip()
        if not text.startswith("gitdir:"):
            return None
        folder = (root / text.split(":", 1)[1].strip()).resolve()
    return folder if folder.is_dir() else None


def commit(root: Path = ROOT) -> str | None:
    """This copy's Git commit (12 characters), read from .git without running git; None outside a checkout."""
    try:
        folder = _git_folder(root)
        if folder is None:
            return None
        head = (folder / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref:"):
            return head[:12] or None
        ref = head.split(":", 1)[1].strip()
        places = [folder]
        if (folder / "commondir").is_file():  # a worktree keeps branches in the main repository's folder
            places.append((folder / (folder / "commondir").read_text(encoding="utf-8").strip()).resolve())
        for place in places:
            if (place / ref).is_file():
                return (place / ref).read_text(encoding="utf-8").strip()[:12] or None
            packed = place / "packed-refs"
            if packed.is_file():
                for line in packed.read_text(encoding="utf-8").splitlines():
                    if line.endswith(" " + ref):
                        return line.split(" ", 1)[0][:12]
    except (OSError, UnicodeError, IndexError):
        return None
    return None


def describe(root: Path = ROOT) -> dict[str, Any]:
    """The version and, in a Git checkout, the commit; nothing here reaches the network."""
    found = {"version": VERSION, "release": release_url()}
    if (value := commit(root)) is not None:
        found["commit"] = value
    return found


def version_line(root: Path = ROOT) -> str:
    info = describe(root)
    return f"HAYAT {info['version']}" + (f" (commit {info['commit']})" if info.get("commit") else "")
