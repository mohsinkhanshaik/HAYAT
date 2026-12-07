"""scripts/clean_transfer_log.py removes only rows with a test signature, backs up and audits, and can restore."""
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from scripts import clean_transfer_log as cleaner


def _row(**fields):
    row = {"id": 1, "kind": "file", "what": "data.txt", "host": "github.com", "path": "/x", "destination": "",
           "total": 4, "done": 4, "status": "done", "started": "2026-10-14T16:06:52+00:00", "finished": "",
           "seconds": 0.1, "speed": 0, "error": ""}
    row.update(fields)
    return json.dumps(row) + "\n"


def _log(tmp_path):
    # A fixed project folder, not one under tmp_path: pytest names tmp_path after the test (test_..._0), which is
    # itself a test-folder signature.
    root = Path("D:/HAYAT-fixture")
    lines = [
        _row(destination=str(root / ".test-runs" / "pytest" / "test_download0" / "downloads")),        # test-folder
        _row(destination="C:\\Users\\someone\\AppData\\Local\\Temp\\pytest-of-someone\\pytest-7\\x"),   # test-folder
        _row(destination=str(root / "data" / "work" / "release-pytest" / "test_never_overwrites0" / "d.txt")),
        _row(destination="C:\\Users\\someone\\AppData\\Local\\Temp\\claude\\abc123\\scratchpad"),       # session-temp
        _row(host="untrusted.invalid", destination="E:\\shared\\incoming"),                               # reserved-host
        _row(kind="video", host="videos.example.com", destination=str(root / "data" / "downloads" / "c")),
        _row(kind="model", what="llama3:8b", host="registry.ollama.ai", total=1000, done=1000,
             destination="Ollama's model store on this computer"),                                       # model-fixture
        _row(kind="model", what="qwen3:8b", host="registry.ollama.ai", total=2000, done=500, status="cancelled",
             destination="Ollama"),                                                                      # model-fixture
        # Kept: real-looking downloads, an odd row with no signature, a real model pull, and a broken line.
        _row(kind="video", what="https://www.youtube.com/watch?v=x", host="www.youtube.com", total=None,
             done=2551568, destination=str(root / "download" / "videos" / "v" / "source.mp4")),
        _row(what="Create the file items.csv", host="items.csv", destination=str(root / "data" / "downloads"),
             status="failed"),
        _row(kind="model", what="llama3:8b", host="registry.ollama.ai", total=4_661_211_808, done=4_661_211_808,
             destination="Ollama's model store on this computer"),
        _row(destination=str(root / "download" / "test_results2" / "a.csv")),   # a test-like name in the owner's folder
        "{not json\n",
    ]
    log = tmp_path / "transfers.jsonl"
    log.write_bytes("".join(lines).encode("utf-8"))
    return root, log, lines


def test_only_rows_with_a_test_signature_are_marked(tmp_path):
    root, log, lines = _log(tmp_path)
    marked = cleaner.classify(log.read_bytes(), root)
    assert [bool(found) for _number, _line, found in marked] == [True] * 8 + [False] * 5
    assert marked[0][2] == ["test-folder"] and marked[3][2] == ["session-temp"] and marked[4][2] == ["reserved-host"]
    assert marked[5][2] == ["reserved-host"]   # a reserved host is removed even inside the owner's download folder
    assert marked[6][2] == marked[7][2] == ["model-fixture"]


def test_a_dry_run_changes_nothing(tmp_path, capsys, monkeypatch):
    root, log, _lines = _log(tmp_path)
    monkeypatch.setattr(cleaner, "ROOT", root)
    before = log.read_bytes()
    assert cleaner.main(["--log", str(log)]) == 0
    assert log.read_bytes() == before and '"removed": 8' in capsys.readouterr().out


def test_apply_keeps_the_rest_byte_for_byte_and_audits_the_removal(tmp_path):
    root, log, lines = _log(tmp_path)
    original = log.read_bytes()
    folder = cleaner.apply(log, tmp_path / "backups", root, now=datetime(2026, 12, 6, 15, 0, tzinfo=UTC))
    assert log.read_bytes() == "".join(lines[8:]).encode("utf-8")
    assert (folder / "transfers.original.jsonl").read_bytes() == original
    assert (folder / "removed.jsonl").read_bytes() == "".join(lines[:8]).encode("utf-8")
    audit = json.loads((folder / "audit.json").read_text(encoding="utf-8"))
    assert audit["original"]["lines"] == 13 and audit["kept"]["lines"] == 5 and audit["removed"]["lines"] == 8
    assert [item["line"] for item in audit["removed"]["each"]] == list(range(1, 9))
    assert audit["summary"]["by_signature"] == {"test-folder": 3, "session-temp": 1, "reserved-host": 2,
                                                "model-fixture": 2}
    assert set(audit["rules"]) == {"test-folder", "session-temp", "reserved-host", "model-fixture"}


def test_restore_puts_the_original_back_and_keeps_the_cleaned_log(tmp_path):
    root, log, _lines = _log(tmp_path)
    original = log.read_bytes()
    folder = cleaner.apply(log, tmp_path / "backups", root)
    cleaned = log.read_bytes()
    cleaner.restore(folder, log)
    assert log.read_bytes() == original and (folder / "transfers.before-restore.jsonl").read_bytes() == cleaned


def test_a_tampered_backup_is_not_restored(tmp_path):
    root, log, _lines = _log(tmp_path)
    folder = cleaner.apply(log, tmp_path / "backups", root)
    (folder / "transfers.original.jsonl").write_text("{}\n", encoding="utf-8")
    cleaned = log.read_bytes()
    with pytest.raises(RuntimeError, match="does not match"):
        cleaner.restore(folder, log)
    assert log.read_bytes() == cleaned
