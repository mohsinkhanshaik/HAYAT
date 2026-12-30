"""Build the public HAYAT repository from this private one.

The public repository shows the product, not how it was made: dated work
reports, audits and build evidence stay private. The result is a fresh folder
with one commit, ready to push.

    python scripts/make_public_release.py D:/HAYAT-public-2026-10-25

To update the published repository afterwards (one normal commit, no history rewrite):

    python scripts/make_public_release.py .test-runs/public-build-N --update D:/HAYAT-github --message "..."
    git -C D:/HAYAT-github push

What it does, in order:
1. exports the committed tree (never uncommitted files, never data/ that git ignores);
2. removes the build history listed below, and points Modelfiles at weights beside them instead of at the
   user folder of the machine that imported them;
3. copies release/public/ (README, contributing, code of conduct, security,
   issue and pull-request templates, checks) over the export;
4. turns links that pointed at removed documents into plain text;
5. checks the result for private details and model weights, and stops if it finds any (see below);
6. initialises a git repository there with a single commit.

The privacy check looks for every term listed in data/private/release-terms.txt (one per line; git ignores the
file, and lines starting with "#" are notes), this computer's user folder and its name, case-insensitively, in every
file of the build. List what must never be published there: the owner's addresses, business, domains, home town,
precise coordinates. A finding names the file and the line of the list it matched; the term itself is never printed.
Model weights (.gguf, .safetensors, .ckpt, .pt, .pth) and files over 50 MB stop the release too. To check an existing
folder, such as the public clone, without building: ``python scripts/make_public_release.py --check D:/HAYAT-github``.
"""
from __future__ import annotations

import argparse
import gzip
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
#: The owner's own list of words that must never be published (gitignored; see the module docstring).
PRIVATE_TERMS = ROOT / "data" / "private" / "release-terms.txt"
#: Weights are published on purpose, separately (Hugging Face model repositories), never inside the code release.
WEIGHT_SUFFIXES = (".gguf", ".safetensors", ".ckpt", ".pt", ".pth")
LARGEST_FILE = 50 * 1024 * 1024

#: Dated work reports in docs/ ("gui-review-2026-10-24.md") are build history.
DATED = re.compile(r"20\d\d-\d\d-\d\d")
#: Dated reports the owner chose to publish (2026-12-06): evaluation results with their evidence, not build history.
PUBLISHED_REPORTS = ("docs/championship-2026-12-05.md",)
#: Other build history, audits and evidence tooling.
PRIVATE_PATHS = (
    "release",
    "HAYAT_CONTINUATION.md",
    "HANDOVER.md",
    "docs/MAX-LEVEL-UPGRADE-AUDIT.md",
    "docs/MAX-LEVEL-UPGRADE-RESULTS.md",
    "docs/HAYAT-OPERATOR-ARCHITECTURE-REPORT.md",
    "docs/pending-checks.md",
    "docs/history.md",
    "docs/file-preview-reliability.md",
    "docs/pitch.md",
    "data/knowledge",
    "data/training/candidates",
    "scripts/audit_upgrade_evidence.py",
    "scripts/build_audit_upgrade_report.py",
    "tests/test_audit_upgrade_evidence.py",
    "tests/test_audit_upgrade_report.py",
)
LINK = re.compile(r"(?<!!)\[([^\]]+)\]\(([^)\s]+)\)")
#: The public copy belongs to whoever installs it: no owner is written in, so HAYAT uses the Windows account's
#: name, and the instructions say "they". The creator credit (CREATOR in app/identity.py) is unchanged.
PUBLIC_EDITS = (
    ("app/identity.py", 'OWNER_NAME = "Mohsin Khan Shaik"\n', 'OWNER_NAME = ""\n'),
    ("app/identity.py", 'OWNER_SHORT = "Mohsin"\n', 'OWNER_SHORT = ""\n'),
    ("app/identity.py", 'OWNER_PRONOUN = "he"\n', 'OWNER_PRONOUN = "they"\n'),
    ("tests/test_identity_and_watch.py", 'EXPECTED_OWNER = ("Mohsin Khan Shaik", "Mohsin")\n',
     'EXPECTED_OWNER = ("", "")\n'),
)


#: "FROM C:\Users\<someone>\...\model.gguf" in a Modelfile names the file on the machine that imported it.
MODEL_FILE_PATH = re.compile(r"^FROM [A-Za-z]:[\\/][^\r\n]*[\\/]([^\\/\r\n]+\.gguf)[ \t]*$", re.MULTILINE)


def apply_public_edits(target: Path) -> None:
    for name, old, new in PUBLIC_EDITS:
        path = target / name
        text = path.read_text(encoding="utf-8")
        if text.count(old) != 1:
            raise SystemExit(f"{name}: expected exactly one {old.strip()!r}; the release edit needs updating.")
        path.write_text(text.replace(old, new), encoding="utf-8")


def relative_model_files(target: Path) -> int:
    """A public Modelfile reads its GGUF from beside itself (FROM ./model.gguf), not from the owner's user folder."""
    changed = 0
    for path in sorted((target / "models").rglob("*.Modelfile")) if (target / "models").is_dir() else []:
        text = path.read_text(encoding="utf-8")
        updated = MODEL_FILE_PATH.sub(r"FROM ./\1", text)
        if updated != text:
            path.write_text(updated, encoding="utf-8")
            changed += 1
    return changed


def export(target: Path) -> None:
    archive = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", "HEAD"],
                             check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(target, filter="data")


def is_private(name: str) -> bool:
    """Whether a path of the source tree ("docs/x.md", posix and relative) stays out of the public build."""
    if name in PUBLISHED_REPORTS:
        return False
    parts = name.split("/")
    if parts[0] == "docs" and len(parts) > 1 and DATED.search(parts[1]):
        return True
    if len(parts) == 1 and name.endswith(".md") and DATED.search(name):
        return True
    return any(name == private or name.startswith(private + "/") for private in PRIVATE_PATHS)


def remove_private(target: Path) -> list[str]:
    removed = []
    docs = target / "docs"
    dated = [*docs.iterdir(), *(path for path in target.iterdir() if path.is_file() and path.suffix == ".md")]
    for path in sorted(dated):
        if DATED.search(path.name) and path.relative_to(target).as_posix() not in PUBLISHED_REPORTS:
            removed.append(str(path.relative_to(target)))
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    for name in PRIVATE_PATHS:
        path = target / name
        if path.is_dir():
            shutil.rmtree(path)
            removed.append(name + "/")
        elif path.exists():
            path.unlink()
            removed.append(name)
    return removed


def copy_public(target: Path) -> None:
    source = ROOT / "release" / "public"
    for path in source.rglob("*"):
        if path.is_file():
            destination = target / path.relative_to(source)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)


def unlink_removed(target: Path) -> int:
    """[text](gone.md) -> text, so no public document points at a missing file."""
    changed = 0
    for document in [*target.glob("*.md"), *(target / "docs").rglob("*.md")]:
        text = document.read_text(encoding="utf-8")

        def keep_or_flatten(match: re.Match) -> str:
            label, link = match.group(1), match.group(2)
            if link.startswith(("http://", "https://", "mailto:", "#")):
                return match.group(0)
            file_part = link.split("#", 1)[0]
            return match.group(0) if (document.parent / file_part).exists() else label

        updated = LINK.sub(keep_or_flatten, text)
        if updated != text:
            document.write_text(updated, encoding="utf-8")
            changed += 1
    return changed


def private_terms(path: Path | None = None) -> list[tuple[str, str]]:
    """(label, term) for each private term: the owner's list, then this computer's user folder and name.

    The label says where a term came from ("release-terms.txt line 3") so a finding can be traced without the term
    being printed."""
    path = path or PRIVATE_TERMS
    terms = []
    if path.exists():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            term = line.strip()
            if term and not term.startswith("#"):
                terms.append((f"{path.name} line {number}", term))
    home = str(Path.home())
    terms += [("this computer's user folder", home), ("this computer's user folder", home.replace("\\", "/"))]
    # A computer name that is part of the owner's public account names (the public README links them) is not private.
    computer = os.environ.get("COMPUTERNAME", "").strip()
    # The README that is published: release/public/ in the source tree; in a public build (where this check also
    # runs, with its tests) it is the build's own README, and release/ does not exist.
    readme = ROOT / "release" / "public" / "README.md" if (ROOT / "release").exists() else ROOT / "README.md"
    public = readme.read_text(encoding="utf-8").casefold() if readme.exists() else ""
    if len(computer) >= 4 and computer.casefold() not in public:
        terms.append(("this computer's name", computer))
    return terms


def unpacked(content: bytes) -> bytes:
    """What a gzip or zip file holds (names and contents), nothing for any other file: packed text cannot be searched as it is. At most ``LARGEST_FILE`` of it."""
    try:
        if content[:2] == b"\x1f\x8b":
            return gzip.GzipFile(fileobj=io.BytesIO(content)).read(LARGEST_FILE)
        if content[:4] == b"PK\x03\x04":
            with zipfile.ZipFile(io.BytesIO(content)) as packed:
                return b"\n".join(part for item in packed.infolist() if item.file_size <= LARGEST_FILE for part in (item.filename.encode(), packed.read(item)))
    except (OSError, EOFError, RuntimeError, NotImplementedError, zipfile.BadZipFile, zlib.error):
        return b""
    return b""


def privacy_findings(target: Path, terms: list[tuple[str, str]]) -> list[str]:
    """'<file>: <label>' for every private term found in the folder, and every model weight or very large file.

    Every file is read, binary ones included (as text with undecodable bytes dropped) and packed ones unpacked,
    and compared case-insensitively; git's own folder is skipped."""
    lowered = [(label, term.casefold()) for label, term in terms if term.strip()]
    found = []
    for path in sorted(target.rglob("*")):
        relative = path.relative_to(target)
        if ".git" in relative.parts or not path.is_file():
            continue
        name = relative.as_posix()
        if path.suffix.lower() in WEIGHT_SUFFIXES:
            found.append(f"{name}: model weights")
        if path.stat().st_size > LARGEST_FILE:
            found.append(f"{name}: {path.stat().st_size:,} bytes, over the {LARGEST_FILE:,}-byte limit")
        content = path.read_bytes()
        text = (content + b"\n" + unpacked(content)).decode("utf-8", errors="ignore").casefold()
        found += [f"{name}: {label}" for label, term in lowered if term in text]
    return found


def privacy_gate(target: Path, terms_file: Path | None = None) -> int:
    """Print what the check found; 0 when the folder may be published, 3 when it may not."""
    terms_file = terms_file or PRIVATE_TERMS
    findings = privacy_findings(target, private_terms(terms_file))
    if not terms_file.exists():
        print(f"Warning: no private terms list at {terms_file}; only this computer's user folder and name, model "
              "weights and file sizes were checked.", file=sys.stderr)
    if findings:
        print(f"Not published: {len(findings)} privacy findings in {target} (terms are not shown):", file=sys.stderr)
        for finding in findings:
            print("  " + finding, file=sys.stderr)
        return 3
    print("Privacy check: no private terms, model weights or oversized files.")
    return 0


def commit(target: Path) -> str:
    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(target), *args], check=True, capture_output=True, text=True).stdout
    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("-c", "user.name=AI Agent", "-c", "user.email=ai-agent@local", "commit", "-q", "-m",
        "HAYAT: a private, local-first AI assistant for Windows\n\n"
        "Public release under the GNU AGPL-3.0. See README.md, CONTRIBUTING.md, LICENSE and NOTICE.")
    return git("rev-parse", "--short", "HEAD").strip()


def sync_into(build: Path, repo: Path, message: str) -> str:
    """Make an existing public clone match a fresh build, as one ordinary commit (no history rewrite)."""
    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout
    if git("status", "--porcelain").strip():
        raise SystemExit(f"{repo} has uncommitted changes; commit or discard them first.")
    wanted = {path.relative_to(build).as_posix() for path in build.rglob("*")
              if path.is_file() and ".git" not in path.relative_to(build).parts}
    tracked = set(git("ls-files").splitlines())
    gone = sorted(tracked - wanted)
    if gone:                                          # somebody may have added a file on GitHub (CITATION.cff, 27 December 2026): it belongs in release/public/ then
        print(f"Leaves the public repository ({len(gone)}): {', '.join(gone[:20])}{' ...' if len(gone) > 20 else ''}")
    for start in range(0, len(gone), 100):
        git("rm", "-q", "--", *gone[start:start + 100])
    for name in sorted(wanted):
        destination = repo / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(build / name, destination)
    git("add", "-A")
    if not git("status", "--porcelain").strip():
        return "nothing changed"
    git("-c", "user.name=AI Agent", "-c", "user.email=ai-agent@local", "commit", "-q", "-m", message)
    return git("rev-parse", "--short", "HEAD").strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("target", type=Path, help="a folder that does not exist yet (with --check: an existing one)")
    parser.add_argument("--no-commit", action="store_true", help="build the files only")
    parser.add_argument("--update", type=Path, metavar="PUBLIC_CLONE",
                        help="after building into TARGET, commit the result into this existing public clone")
    parser.add_argument("--message", default="Update from the HAYAT source", help="commit message for --update")
    parser.add_argument("--check", action="store_true", help="only run the privacy check on an existing folder")
    args = parser.parse_args(argv)
    target = args.target.resolve()
    if args.check:
        return privacy_gate(target)
    if target.exists():
        print(f"{target} already exists; choose a new folder so nothing is overwritten.", file=sys.stderr)
        return 2
    if ROOT in target.parents and ".test-runs" not in target.parts:
        print("Build outside the project (or under .test-runs) so the release is not nested in this repository.",
              file=sys.stderr)
        return 2
    target.mkdir(parents=True)
    export(target)
    removed = remove_private(target)
    apply_public_edits(target)
    relative_model_files(target)
    copy_public(target)
    flattened = unlink_removed(target)
    print(f"Removed {len(removed)} private paths; flattened links in {flattened} documents.")
    if privacy_gate(target):
        print(f"Nothing was committed; the build is left in {target} to inspect.", file=sys.stderr)
        return 3
    if args.update:
        print(f"Public clone: {sync_into(target, args.update.resolve(), args.message)}")
    elif not args.no_commit:
        print(f"Committed {commit(target)} in {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
