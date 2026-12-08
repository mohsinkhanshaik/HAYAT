"""Is this copy of HAYAT the published release, and is what is published what was recorded?

    python scripts/release_sync.py status             # this copy against GitHub and Hugging Face (reads both)
    python scripts/release_sync.py status --offline   # only what this copy knows
    python scripts/release_sync.py record --version 1.2.0 --public-commit <sha> --huggingface <sha> [...]

``status`` prints one line per check, each marked OK, NOTE or ACTION:

* this copy's version (app/version.py), its commit, and the newest version in the published changelog;
* the latest release on GitHub, and what to do when it is newer (``git pull``, then run setup again);
* in the source repository, from the record of publications (release/published.json): whether GitHub's main branch
  is still the recorded commit. Commits made on GitHub since then (an edit in the web editor, a merged pull request)
  are listed by name, because the next release is built from this repository and would undo them unless they are
  carried into release/public/ first. It also checks that the tag points at that commit and that the Hugging Face
  mirror is at its recorded commit.

``record`` adds a publication to release/published.json after it has been checked (the owner's repository only).
Nothing here changes GitHub or Hugging Face. Reading them sends no personal data: public API requests only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.version import REPOSITORY, VERSION, commit, parse  # noqa: E402

LEDGER = ROOT / "release" / "published.json"
OWNER_REPO = REPOSITORY.removeprefix("https://github.com/")
HUGGING_FACE_REPO = "Mohsinkhanshaik/HAYAT"
#: The changelog that is published: release/public/ in the source repository, the root one in a public copy.
CHANGELOGS = (ROOT / "release" / "public" / "CHANGELOG.md", ROOT / "CHANGELOG.md")
_VERSION_HEADING = re.compile(r"^##\s+v(\d+\.\d+\.\d+)\b", re.MULTILINE)


def changelog_version(text: str) -> str | None:
    """The newest released version in a changelog: its first "## vX.Y.Z" heading ("## Unreleased" is skipped)."""
    found = _VERSION_HEADING.search(text)
    return found.group(1) if found else None


def published_changelog() -> Path | None:
    return next((path for path in CHANGELOGS if path.is_file()), None)


def read_ledger(path: Path = LEDGER) -> dict[str, Any]:
    if not path.is_file():
        return {"releases": []}
    return json.loads(path.read_text(encoding="utf-8"))


def newest_recorded(ledger: dict[str, Any]) -> dict[str, Any] | None:
    releases = ledger.get("releases") or []
    return max(releases, key=lambda entry: parse(entry["version"])) if releases else None


def record(entry: dict[str, Any], path: Path = LEDGER) -> dict[str, Any]:
    """Add one publication; refuses a version that is already recorded or older than the newest one."""
    for field in ("version", "tag", "public_commit"):
        if not entry.get(field):
            raise SystemExit(f"a publication needs {field}")
    ledger = read_ledger(path)
    newest = newest_recorded(ledger)
    if any(item["version"] == entry["version"] for item in ledger["releases"]):
        raise SystemExit(f"v{entry['version']} is already recorded")
    if newest and parse(entry["version"]) < parse(newest["version"]):
        raise SystemExit(f"v{entry['version']} is older than the newest recorded release, v{newest['version']}")
    ledger.setdefault("about", "Every public release of HAYAT: where it was published and what it was checked with. "
                               "Written by scripts/release_sync.py record.")
    ledger["releases"] = [*ledger["releases"], entry]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(ledger, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    return ledger


def compare_versions(local: str, latest: str | None) -> tuple[str, str]:
    """(mark, message) for this copy's version against GitHub's latest release."""
    if not latest:
        return "NOTE", "GitHub has no release yet, or could not be read."
    if parse(latest) > parse(local):
        return "ACTION", (f"HAYAT {latest} is out; this copy is {local}. Update with `git pull`, then run setup again "
                          "(it keeps your data, settings and models).")
    if parse(latest) < parse(local):
        return "NOTE", f"This copy ({local}) is newer than the latest release ({latest}): unreleased work."
    return "OK", f"This copy is HAYAT {local}, the latest release."


def checks(*, local_version: str, local_commit: str | None, changelog: str | None, ledger: dict[str, Any],
           remote: Callable[[str], Any] | None, huggingface: Callable[[], str | None] | None) -> list[tuple[str, str]]:
    """Every status line. ``remote(path)`` reads the GitHub API (None: offline); ``huggingface()`` the mirror's commit."""
    lines = [("OK", f"This copy: HAYAT {local_version}" + (f", commit {local_commit}" if local_commit else ""))]
    if changelog is None:
        lines.append(("ACTION", "No published changelog found."))
    elif changelog != local_version:
        lines.append(("ACTION", f"app/version.py says {local_version}, the published changelog's newest entry is "
                                f"{changelog}: they must agree before a release."))
    newest = newest_recorded(ledger)
    if newest:
        lines.append(("OK", f"Newest recorded publication: v{newest['version']} on {newest.get('date', '?')}, "
                            f"GitHub {newest['public_commit'][:12]}"))
    if remote is None:
        lines.append(("NOTE", "Offline: GitHub and Hugging Face were not read."))
        return lines
    latest = remote(f"/repos/{OWNER_REPO}/releases/latest") or {}
    lines.append(compare_versions(local_version, str(latest.get("tag_name") or "").removeprefix("v") or None))
    if not newest:
        return lines
    main = (remote(f"/repos/{OWNER_REPO}/commits/main") or {}).get("sha", "")
    if main == newest["public_commit"]:
        lines.append(("OK", "GitHub main is the recorded commit: nothing was changed on GitHub since."))
    elif main:
        compared = remote(f"/repos/{OWNER_REPO}/compare/{newest['public_commit']}...{main}") or {}
        made = [f"{item['sha'][:7]} {item['commit']['message'].splitlines()[0][:70]}"
                for item in compared.get("commits") or []]
        files = sorted({item["filename"] for item in compared.get("files") or []})
        lines.append(("ACTION", f"GitHub main moved past the recorded commit by {len(made)} commit(s): "
                                f"{'; '.join(made) or main[:12]}. Files: {', '.join(files[:12]) or '?'}. Carry these "
                                "into release/public/ (or this repository) before the next release, or it reverts "
                                "them."))
    tag = remote(f"/repos/{OWNER_REPO}/git/ref/tags/{newest['tag']}") or {}
    target = (tag.get("object") or {})
    if target.get("type") == "tag":
        target = (remote(f"/repos/{OWNER_REPO}/git/tags/{target['sha']}") or {}).get("object") or {}
    if target.get("sha") == newest["public_commit"]:
        lines.append(("OK", f"Tag {newest['tag']} points at the recorded commit."))
    else:
        lines.append(("ACTION", f"Tag {newest['tag']} does not point at the recorded commit ({target.get('sha', 'missing')[:12]})."))
    recorded_hf = (newest.get("huggingface") or {}).get("commit")
    if huggingface is not None and recorded_hf:
        actual = huggingface()
        if actual == recorded_hf:
            lines.append(("OK", f"The Hugging Face mirror is at the recorded commit ({recorded_hf[:12]})."))
        else:
            lines.append(("ACTION", f"The Hugging Face mirror is at {str(actual)[:12]}, the record says "
                                    f"{recorded_hf[:12]}: mirror the release again or record why."))
    return lines


def github_reader(timeout: float = 20.0) -> Callable[[str], Any]:
    import httpx

    def read(path: str) -> Any:
        try:
            answer = httpx.get("https://api.github.com" + path, timeout=timeout, trust_env=False,
                               headers={"Accept": "application/vnd.github+json", "User-Agent": "HAYAT-release-sync"})
        except httpx.HTTPError:
            return None
        return answer.json() if answer.status_code == 200 else None
    return read


def huggingface_reader() -> Callable[[], str | None]:
    def read() -> str | None:
        try:
            from huggingface_hub import HfApi

            return HfApi().repo_info(HUGGING_FACE_REPO, repo_type="model").sha
        except Exception:  # noqa: BLE001 -- any failure to read is reported as "could not be read"
            return None
    return read


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    status = commands.add_parser("status", help="compare this copy with what is published")
    status.add_argument("--offline", action="store_true", help="do not read GitHub or Hugging Face")
    add = commands.add_parser("record", help="add a checked publication to release/published.json")
    add.add_argument("--version", required=True)
    add.add_argument("--public-commit", required=True)
    add.add_argument("--tag", default="")
    add.add_argument("--huggingface", default="")
    add.add_argument("--evidence", default="", help="a JSON file with more facts to keep (suite, CI, hashes)")
    args = parser.parse_args(argv)
    if args.command == "record":
        entry = {"version": args.version, "tag": args.tag or f"v{args.version}", "public_commit": args.public_commit,
                 "date": datetime.now(UTC).date().isoformat()}
        if args.huggingface:
            entry["huggingface"] = {"repo": HUGGING_FACE_REPO, "commit": args.huggingface}
        if args.evidence:
            entry.update(json.loads(Path(args.evidence).read_text(encoding="utf-8")))
        record(entry)
        print(f"Recorded v{args.version} in {LEDGER.relative_to(ROOT)}")
        return 0
    changelog = published_changelog()
    lines = checks(local_version=VERSION, local_commit=commit(),
                   changelog=changelog_version(changelog.read_text(encoding="utf-8")) if changelog else None,
                   ledger=read_ledger(), remote=None if args.offline else github_reader(),
                   huggingface=None if args.offline else huggingface_reader())
    for mark, message in lines:
        print(f"{mark:6} {message}")
    return 1 if any(mark == "ACTION" for mark, _ in lines) else 0


if __name__ == "__main__":
    raise SystemExit(main())
