"""HAYAT knows its version, and the version, the published changelog, the README and the record of publications agree.

Before December 2026 HAYAT had no version of its own (app/version.py). Nothing here reaches the network."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from app import version
from scripts import release_sync

ROOT = Path(__file__).resolve().parents[1]
#: The README that is published: release/public/ in the source repository, the root one in a public copy.
PUBLISHED_README = next(path for path in (ROOT / "release" / "public" / "README.md", ROOT / "README.md")
                        if path.is_file())


def test_the_version_is_the_newest_entry_of_the_published_changelog_and_the_readme_says_it():
    changelog = release_sync.published_changelog()
    assert changelog is not None
    assert release_sync.changelog_version(changelog.read_text(encoding="utf-8")) == version.VERSION
    assert f"New in v{version.VERSION}" in PUBLISHED_README.read_text(encoding="utf-8")


def test_the_record_of_publications_never_lists_a_newer_version_than_this_code():
    ledger = release_sync.read_ledger()
    newest = release_sync.newest_recorded(ledger)
    if newest is None:
        pytest.skip("no record of publications in this copy (it is kept in the source repository)")
    assert version.parse(newest["version"]) <= version.parse(version.VERSION)
    assert all(entry["public_commit"] and entry["tag"] == f"v{entry['version']}" for entry in ledger["releases"])


def test_versions_parse_and_compare():
    assert version.parse("v1.2.0") == (1, 2, 0) < version.parse("1.10.0")
    with pytest.raises(ValueError):
        version.parse("1.2")
    assert version.release_url("1.2.0").endswith("/releases/tag/v1.2.0")


def test_the_commit_is_read_from_git_s_own_files(tmp_path):
    git = tmp_path / "copy" / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git / "refs" / "heads" / "main").write_text("0123456789abcdef0123456789abcdef01234567\n", encoding="utf-8")
    assert version.commit(tmp_path / "copy") == "0123456789ab"
    (git / "refs" / "heads" / "main").unlink()
    (git / "packed-refs").write_text("# pack-refs\nfedcba9876543210fedcba9876543210fedcba98 refs/heads/main\n",
                                     encoding="utf-8")
    assert version.commit(tmp_path / "copy") == "fedcba987654"
    worktree = tmp_path / "worktree"
    (worktree / "meta").mkdir(parents=True)
    (worktree / ".git").write_text(f"gitdir: {worktree / 'meta'}\n", encoding="utf-8")
    (worktree / "meta" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (worktree / "meta" / "commondir").write_text(str(git), encoding="utf-8")
    assert version.commit(worktree) == "fedcba987654"
    assert version.commit(tmp_path / "not-a-checkout") is None
    detached = tmp_path / "detached" / ".git"
    detached.mkdir(parents=True)
    (detached / "HEAD").write_text("aaaaaaaaaaaabbbbbbbbbbbbccccccccccccdddd\n", encoding="utf-8")
    assert version.describe(tmp_path / "detached") == {"version": version.VERSION, "release": version.release_url(),
                                                       "commit": "aaaaaaaaaaaa"}


def test_run_py_says_its_version_without_starting_anything():
    started = subprocess.run([sys.executable, str(ROOT / "run.py"), "--version"], capture_output=True, text=True,
                             timeout=60, cwd=ROOT)
    assert started.returncode == 0
    assert started.stdout.startswith(f"HAYAT {version.VERSION}")


@pytest.mark.parametrize("question", ["what version are you?", "Which version of HAYAT am I running",
                                      "are you up to date?", "hayat version", "what is your version"])
def test_hayat_answers_its_version_from_the_code(question):
    from app.self_knowledge import answer, recognise

    assert recognise(question) == ("SELF_VERSION", {})
    reply = answer("SELF_VERSION", {}, runtime=None)
    assert f"HAYAT {version.VERSION}" in reply and "release_sync.py status" in reply


@pytest.mark.parametrize("question", ["what version of python do you use", "which version should I install"])
def test_other_version_questions_are_not_taken_for_hayat_s(question):
    from app.self_knowledge import recognise

    assert recognise(question) is None


def test_the_changelog_version_skips_unreleased_work():
    text = "# Changelog\n\n## Unreleased\n\n- something\n\n## v1.3.0 — 1 January 2027\n\n## v1.2.0 — 7 December 2026\n"
    assert release_sync.changelog_version(text) == "1.3.0"
    assert release_sync.changelog_version("# Changelog\n") is None


def test_a_newer_release_says_how_to_update_and_unreleased_work_is_a_note():
    assert release_sync.compare_versions("1.2.0", "1.2.0")[0] == "OK"
    mark, message = release_sync.compare_versions("1.2.0", "1.3.0")
    assert mark == "ACTION" and "git pull" in message and "setup" in message
    assert release_sync.compare_versions("1.3.0", "1.2.0")[0] == "NOTE"
    assert release_sync.compare_versions("1.2.0", None)[0] == "NOTE"


def ledger(public="b" * 40, hf="h" * 40):
    return {"releases": [{"version": "1.2.0", "tag": "v1.2.0", "date": "2026-12-07", "public_commit": public,
                          "huggingface": {"repo": "x", "commit": hf}}]}


def github(main="b" * 40, tag_target="b" * 40, latest="v1.2.0", compared=None):
    answers = {
        f"/repos/{release_sync.OWNER_REPO}/releases/latest": {"tag_name": latest},
        f"/repos/{release_sync.OWNER_REPO}/commits/main": {"sha": main},
        f"/repos/{release_sync.OWNER_REPO}/git/ref/tags/v1.2.0": {"object": {"type": "tag", "sha": "t" * 40}},
        f"/repos/{release_sync.OWNER_REPO}/git/tags/{'t' * 40}": {"object": {"type": "commit", "sha": tag_target}},
        f"/repos/{release_sync.OWNER_REPO}/compare/{'b' * 40}...{main}": compared,
    }
    return answers.get


def test_status_is_all_ok_when_what_is_published_is_what_was_recorded():
    lines = release_sync.checks(local_version="1.2.0", local_commit="abc", changelog="1.2.0", ledger=ledger(),
                                remote=github(), huggingface=lambda: "h" * 40)
    assert [mark for mark, _ in lines] == ["OK"] * 6, lines


def test_edits_made_on_github_after_a_release_are_named_so_the_next_release_keeps_them():
    compared = {"commits": [{"sha": "c" * 40, "commit": {"message": "Update LinkedIn badge link in README.md\n\nbody"}}],
                "files": [{"filename": "README.md"}]}
    lines = release_sync.checks(local_version="1.2.0", local_commit="abc", changelog="1.2.0", ledger=ledger(),
                                remote=github(main="c" * 40, compared=compared), huggingface=lambda: "h" * 40)
    moved = [message for mark, message in lines if mark == "ACTION"]
    assert len(moved) == 1 and "Update LinkedIn badge link" in moved[0] and "README.md" in moved[0]
    assert "release/public/" in moved[0]


def test_a_misplaced_tag_a_stale_mirror_and_a_version_mismatch_are_actions():
    lines = release_sync.checks(local_version="1.2.0", local_commit=None, changelog="1.1.0", ledger=ledger(),
                                remote=github(tag_target="d" * 40), huggingface=lambda: "old")
    actions = " | ".join(message for mark, message in lines if mark == "ACTION")
    assert "published changelog" in actions and "Tag v1.2.0" in actions and "Hugging Face mirror" in actions


def test_offline_status_reads_nothing_remote():
    lines = release_sync.checks(local_version="1.2.0", local_commit="abc", changelog="1.2.0", ledger=ledger(),
                                remote=None, huggingface=None)
    assert lines[-1] == ("NOTE", "Offline: GitHub and Hugging Face were not read.")


def test_the_record_keeps_publications_in_order_and_never_twice(tmp_path):
    path = tmp_path / "published.json"
    release_sync.record({"version": "1.1.0", "tag": "v1.1.0", "public_commit": "a" * 40}, path)
    release_sync.record({"version": "1.2.0", "tag": "v1.2.0", "public_commit": "b" * 40}, path)
    with pytest.raises(SystemExit, match="already recorded"):
        release_sync.record({"version": "1.2.0", "tag": "v1.2.0", "public_commit": "c" * 40}, path)
    with pytest.raises(SystemExit, match="older than"):
        release_sync.record({"version": "1.0.0", "tag": "v1.0.0", "public_commit": "d" * 40}, path)
    with pytest.raises(SystemExit, match="public_commit"):
        release_sync.record({"version": "1.3.0", "tag": "v1.3.0"}, path)
    assert release_sync.newest_recorded(release_sync.read_ledger(path))["version"] == "1.2.0"
