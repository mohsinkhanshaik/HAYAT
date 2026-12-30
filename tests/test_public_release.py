"""The public release builder: private history stays out, and updates are ordinary commits."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def public_clone(tmp_path):
    repo = tmp_path / "public"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "keep.md").write_text("old\n", encoding="utf-8")
    (repo / "gone.md").write_text("private build history\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "first")
    return repo


def test_an_update_is_one_normal_commit_that_adds_changes_and_removes(tmp_path, public_clone, capsys):
    from scripts.make_public_release import sync_into

    build = tmp_path / "build"
    (build / "docs").mkdir(parents=True)
    (build / "keep.md").write_text("new\n", encoding="utf-8")
    (build / "docs" / "added.md").write_text("added\n", encoding="utf-8")
    commit = sync_into(build, public_clone, "Update")
    assert commit != "nothing changed"
    assert "Leaves the public repository (1): gone.md" in capsys.readouterr().out   # a file somebody added on GitHub would show here
    assert git(public_clone, "rev-list", "--count", "HEAD").strip() == "2"  # history kept, not rewritten
    assert sorted(git(public_clone, "ls-files").split()) == ["docs/added.md", "keep.md"]
    assert (public_clone / "keep.md").read_text(encoding="utf-8") == "new\n"
    assert sync_into(build, public_clone, "Again") == "nothing changed"


def test_the_citation_file_added_on_github_stays():
    """Added there on 27 December 2026; what is not in release/public/ would leave with the next update."""
    assert "cff-version" in (ROOT / "release" / "public" / "CITATION.cff").read_text(encoding="utf-8") if (ROOT / "release").exists() else (ROOT / "CITATION.cff").exists()


def test_an_update_refuses_a_clone_with_uncommitted_work(tmp_path, public_clone):
    from scripts.make_public_release import sync_into

    (public_clone / "keep.md").write_text("edited by hand\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="uncommitted"):
        sync_into(tmp_path, public_clone, "Update")


def test_build_history_and_private_owner_never_reach_the_public_tree():
    from scripts.make_public_release import DATED, PRIVATE_PATHS, PUBLIC_EDITS

    assert DATED.search("gui-review-2026-10-24.md") and not DATED.search("how-to-use-hayat.md")
    assert "release" in PRIVATE_PATHS and "data/knowledge" in PRIVATE_PATHS
    assert "HAYAT_CONTINUATION.md" in PRIVATE_PATHS, "the working checkpoint is build history"
    owner_edits = {(name, new.strip()) for name, _old, new in PUBLIC_EDITS}
    assert ("app/identity.py", 'OWNER_NAME = ""') in owner_edits
    assert ("tests/test_identity_and_watch.py", 'EXPECTED_OWNER = ("", "")') in owner_edits


def test_the_published_championship_report_and_its_evidence_survive_the_build(tmp_path):
    from scripts.make_public_release import PUBLISHED_REPORTS, remove_private

    (tmp_path / "docs").mkdir()
    for name in ("docs/championship-2026-12-05.md", "docs/round-2026-11-28.md", "docs/architecture.md",
                 "HAYAT_CONTINUATION.md", "data/benchmarks/championship/evidence/2026-12-05/manifest.json"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n", encoding="utf-8")
    removed = remove_private(tmp_path)
    assert "docs/championship-2026-12-05.md" in PUBLISHED_REPORTS
    assert (tmp_path / "docs/championship-2026-12-05.md").exists(), "the owner chose to publish this report"
    assert (tmp_path / "data/benchmarks/championship/evidence/2026-12-05/manifest.json").exists()
    assert (tmp_path / "docs/architecture.md").exists()
    assert not (tmp_path / "docs/round-2026-11-28.md").exists(), "other dated reports stay build history"
    assert "HAYAT_CONTINUATION.md" in removed
    for report in PUBLISHED_REPORTS:
        assert (ROOT / report).exists(), report


def test_the_privacy_check_names_the_file_and_list_line_but_never_the_term(tmp_path, capsys):
    from scripts.make_public_release import privacy_findings, privacy_gate, private_terms

    terms_file = tmp_path / "release-terms.txt"
    terms_file.write_text("# notes are skipped\nSecretville\n\nowner@private.example\n", encoding="utf-8")
    build = tmp_path / "build"
    (build / "docs").mkdir(parents=True)
    (build / "docs" / "guide.md").write_text("Made in SECRETVILLE.\n", encoding="utf-8")  # case does not matter
    (build / "tests").mkdir()
    (build / "tests" / "test_x.py").write_bytes(b"\x00\xffmail owner@private.example\x00")  # binary files too
    (build / "clean.md").write_text("Nothing private here.\n", encoding="utf-8")
    (build / ".git").mkdir()
    (build / ".git" / "COMMIT_EDITMSG").write_text("Secretville\n", encoding="utf-8")  # git's own folder is skipped
    terms = private_terms(terms_file)
    assert terms[:2] == [("release-terms.txt line 2", "Secretville"),
                         ("release-terms.txt line 4", "owner@private.example")]
    assert ("this computer's user folder", str(Path.home())) in terms
    assert privacy_findings(build, terms) == ["docs/guide.md: release-terms.txt line 2",
                                              "tests/test_x.py: release-terms.txt line 4"]
    assert privacy_gate(build, terms_file) == 3
    printed = capsys.readouterr()
    assert "docs/guide.md: release-terms.txt line 2" in printed.err
    assert "Secretville" not in printed.err + printed.out and "owner@private.example" not in printed.err + printed.out
    (build / "docs" / "guide.md").write_text("Made somewhere.\n", encoding="utf-8")
    (build / "tests" / "test_x.py").write_text("x = 1\n", encoding="utf-8")
    assert privacy_gate(build, terms_file) == 0


def test_the_privacy_check_looks_into_packed_files(tmp_path):
    """The tool chooser's sentences are published packed; the check saw only the packed bytes until 1.6.1."""
    import gzip
    import zipfile

    from scripts.make_public_release import privacy_findings

    (tmp_path / "said.jsonl.gz").write_bytes(gzip.compress(b'{"said": ["how do i get to Secretville?"]}' * 40))
    with zipfile.ZipFile(tmp_path / "table.xlsx", "w", zipfile.ZIP_DEFLATED) as packed:
        packed.writestr("sheet.xml", "<row>secretville</row>" * 40)
    with zipfile.ZipFile(tmp_path / "names.zip", "w") as packed:
        packed.writestr("Secretville.txt", "nothing")
    (tmp_path / "clean.gz").write_bytes(gzip.compress(b"nothing private"))
    (tmp_path / "broken.gz").write_bytes(b"\x1f\x8b not packed at all")
    (tmp_path / "broken.zip").write_bytes(b"PK\x03\x04 not packed at all")
    assert privacy_findings(tmp_path, [("line 2", "Secretville")]) == ["names.zip: line 2", "said.jsonl.gz: line 2", "table.xlsx: line 2"]


def test_model_weights_and_oversized_files_stop_the_release(tmp_path, monkeypatch):
    from scripts import make_public_release as release

    build = tmp_path / "build"
    build.mkdir()
    (build / "brain.GGUF").write_bytes(b"GGUF")
    (build / "big.bin").write_bytes(b"0" * 2048)
    (build / "small.txt").write_bytes(b"0" * 100)
    monkeypatch.setattr(release, "LARGEST_FILE", 1024)
    assert release.privacy_findings(build, []) == ["big.bin: 2,048 bytes, over the 1,024-byte limit",
                                                   "brain.GGUF: model weights"]


def test_a_public_modelfile_reads_its_weights_from_beside_it(tmp_path):
    from scripts.make_public_release import relative_model_files

    folder = tmp_path / "models" / "foundations"
    folder.mkdir(parents=True)
    path = folder / "x.Modelfile"
    path.write_text("# notes\nFROM C:\\Users\\Jane Doe\\.ollama\\models\\x-Q4_K_M.gguf\n"
                    "FROM D:/weights/mmproj-x-f16.gguf\nFROM hf.co/someone/model:Q4_K_M\nPARAMETER top_k 20\n",
                    encoding="utf-8")
    assert relative_model_files(tmp_path) == 1
    assert path.read_text(encoding="utf-8") == ("# notes\nFROM ./x-Q4_K_M.gguf\nFROM ./mmproj-x-f16.gguf\n"
                                                "FROM hf.co/someone/model:Q4_K_M\nPARAMETER top_k 20\n")


def test_what_the_build_keeps_private_matches_the_build_itself():
    from scripts.make_public_release import is_private

    assert is_private("docs/round-2026-11-28.md") and is_private("docs/audit-2026-10-10/19-pending-completion.md")
    assert is_private("HAYAT_CONTINUATION.md") and is_private("release/public/README.md")
    assert is_private("data/knowledge/x.json") and not is_private("data/knowledge-base.json")
    assert not is_private("docs/championship-2026-12-05.md") and not is_private("docs/architecture.md")
    assert not is_private("tests/test_x.py") and not is_private("app/identity.py")


def test_no_published_source_holds_this_computers_user_folder_or_a_private_term():
    """The release check, run early: every tracked file the public build keeps, as the build will publish it.

    On the owner's computer this includes their own list (data/private/release-terms.txt); elsewhere it checks the
    user folder of whoever runs the tests."""
    from scripts.make_public_release import MODEL_FILE_PATH, ROOT as SOURCE, is_private, private_terms

    try:
        tracked = subprocess.run(["git", "-C", str(SOURCE), "ls-files", "-z"], check=True, capture_output=True,
                                 timeout=60).stdout.decode("utf-8").split("\0")
    except (OSError, subprocess.SubprocessError):
        pytest.skip("not a git checkout")
    public = SOURCE / "release" / "public"  # copied over the export: its README replaces the private one
    replacements = [path for path in public.rglob("*") if path.is_file()]
    replaced = {path.relative_to(public).as_posix() for path in replacements}
    published = [name for name in tracked if name and not is_private(name) and name not in replaced]
    published += [path.relative_to(SOURCE).as_posix() for path in replacements]
    terms = [(label, term.casefold()) for label, term in private_terms()]
    found = []
    for name in published:
        path = SOURCE / name
        if not path.is_file():
            continue  # deleted in the working tree
        text = path.read_bytes().decode("utf-8", errors="ignore")
        if name.endswith(".Modelfile"):
            # The build reads a Modelfile as text (universal newlines) before this rewrite, so a CRLF checkout is
            # rewritten too (test_the_release_rewrites_a_modelfile_with_windows_line_endings). Read as raw bytes,
            # the CRLF copy in a worktree kept its FROM paths, and this reported a user folder the build never
            # publishes (2026-12-12). The terms checked, and the content they are checked in, are the build's.
            text = MODEL_FILE_PATH.sub(r"FROM ./\1", text.replace("\r\n", "\n"))
        text = text.casefold()
        found += [f"{name}: {label}" for label, term in terms if term in text]
    assert not found, found


def test_the_release_rewrites_a_modelfile_with_windows_line_endings(tmp_path):
    """A Windows checkout writes CRLF; the public Modelfile must still read its weights from beside itself."""
    from scripts.make_public_release import privacy_findings, relative_model_files

    folder = tmp_path / "models" / "foundations"
    folder.mkdir(parents=True)
    owner_path = "C:\\Users\\Some Owner\\.ollama\\models\\brain.gguf"
    (folder / "brain.Modelfile").write_bytes(
        f"# a foundation\r\nFROM {owner_path}\r\nFROM D:\\HAYAT\\runtime\\mmproj.gguf\r\nPARAMETER num_ctx 8192\r\n".encode())
    assert relative_model_files(tmp_path) == 1
    text = (folder / "brain.Modelfile").read_text(encoding="utf-8")
    assert "FROM ./brain.gguf" in text and "FROM ./mmproj.gguf" in text and "PARAMETER num_ctx 8192" in text
    assert privacy_findings(tmp_path, [("the owner's user folder", "C:\\Users\\Some Owner")]) == []
