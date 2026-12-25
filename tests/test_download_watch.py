""""When a download finishes, tell me" (app/windows/download_watch.py): only while the owner waits, and only names and sizes."""
from __future__ import annotations

import pytest

from app.intent.router import IntentRouter
from app.session import SessionState
from app.windows.download_watch import DownloadWatch, download_request, report_lines


@pytest.mark.parametrize(("text", "arguments"), [
    ("When a download finishes, tell me", {}), ("tell me when the download is finished", {}), ("let me know once my download is done please", {}), ("notify me when all my downloads are complete", {"each": True}),
    ("tell me about every download", {"each": True}), ("remind me to install it when the download is ready", {"words": "install it"}), ("when the download is done remind me to unzip the photos", {"words": "unzip the photos"}),
    ("stop watching for downloads", {"stop": True}), ("don't tell me about downloads", {"stop": True}), ("hey hayat, can you tell me when my ubuntu download is finished?", {}),
])
def test_how_people_ask(text, arguments):
    assert download_request(text) == arguments
    assert IntentRouter(None).route(text, SessionState()).entities["plain_steps"] == [("tell_when_downloaded", arguments)]


@pytest.mark.parametrize("text", ["download the report", "what is in my downloads?", "tell me when it rains", "how do I speed up my downloads?", "delete my downloads", "tell me when the meeting is finished", "show me the newest download"])
def test_other_sentences_about_downloads(text):
    assert download_request(text) is None


@pytest.fixture
def watch(tmp_path):
    said: list[str] = []
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "old report.pdf").write_bytes(b"x" * 10)
    made = DownloadWatch(lambda: downloads, say=lambda _row, text: said.append(text), chime=lambda: said.append("chime"), in_background=False)
    made.said, made.at = said, downloads
    return made


def test_chrome_writes_beside_and_renames(watch):
    (watch.at / "film.mp4.crdownload").write_bytes(b"a" * 5)
    assert watch.start()["running"] == 1 and watch.look() == []
    (watch.at / "film.mp4.crdownload").rename(watch.at / "film.mp4")
    (watch.at / "film.mp4").write_bytes(b"a" * 3_000_000)
    assert watch.look() == []                                                        # it may still be growing
    assert watch.look() == ["Your download is finished: film.mp4 (2.9 MB), in your Downloads folder."] and watch.said == ["chime", "Your download is finished: film.mp4 (2.9 MB), in your Downloads folder."]
    assert not watch.waiting and watch.look() == []                                  # one was asked for


def test_firefox_keeps_an_empty_place_for_the_finished_file(watch):
    (watch.at / "report.pdf").write_bytes(b"")
    (watch.at / "report.pdf.part").write_bytes(b"a" * 7)
    watch.start("send it to Sara")
    assert watch.look() == watch.look() == []
    (watch.at / "report.pdf.part").unlink()
    (watch.at / "report.pdf").write_bytes(b"a" * 2048)
    watch.look()
    assert watch.look() == ["Your download is finished: report.pdf (2 KB), in your Downloads folder. You wanted to be reminded: send it to Sara."]


def test_a_cancelled_download_is_not_called_finished(watch):
    (watch.at / "film.mp4.crdownload").write_bytes(b"a" * 5)
    watch.start()
    (watch.at / "film.mp4.crdownload").unlink()
    assert watch.look() == [] and watch.look() == ["The download stopped before it was finished: nothing new is in your Downloads folder."]


def test_every_download_until_told_to_stop(watch):
    watch.start(each=True)
    for name in ("a.zip", "b.zip"):
        (watch.at / name).write_bytes(b"a" * 100)
        watch.look()
        assert watch.look()[0].startswith(f"Your download is finished: {name}")
    assert watch.waiting and watch.stop()["was_watching"] and not watch.waiting
    (watch.at / "c.zip").write_bytes(b"a")
    assert watch.look() == watch.look() == []


def test_the_waiting_ends_by_itself(tmp_path):
    quick = DownloadWatch(lambda: tmp_path, hours=0, in_background=False)
    quick.start()
    assert quick.look() == ["No download has finished in the last 0 hours, so I stopped watching for one."] and not quick.waiting


def test_a_thread_only_while_the_owner_waits(tmp_path):
    made = DownloadWatch(lambda: tmp_path, every=.01)
    assert made._thread is None
    made.start()
    thread = made._thread
    assert thread.is_alive() and thread.name == "hayat-download-watch"
    made.close()
    thread.join(2)
    assert not thread.is_alive()


def test_the_replies(watch, tmp_path):
    assert report_lines(watch.start()) == ("No download is running in your Downloads folder right now. I'll tell you here, aloud and with a chime, when the next one is finished. "
                                           "I look for up to 12 hours while HAYAT runs; “stop watching for downloads” ends it.")
    (watch.at / "x.iso.part").write_bytes(b"a")
    assert report_lines(watch.start("burn it")).startswith("1 download is running now. I'll tell you here, aloud and with a chime, when it's finished, and remind you: burn it.")
    assert report_lines(watch.stop()) == "I stopped watching for downloads." and report_lines(watch.stop()) == "I wasn't watching for a download."
    with pytest.raises(FileNotFoundError, match="no Downloads folder"):
        DownloadWatch(lambda: tmp_path / "missing", in_background=False).start()


def test_in_the_chat():
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        assert runtime.download_watch.say is not None and runtime.download_watch.chime is not None
        runtime.download_watch.in_background = False
        runtime.download_watch.folder = lambda: runtime.registry.permissions.project_root / "data"      # not the owner's own folder
        assert "I'll tell you here" in runtime.assistant.handle("When a download finishes, tell me").response.display_text and runtime.download_watch.waiting
        assert runtime.assistant.handle("stop watching for downloads").response.display_text == "I stopped watching for downloads."
    finally:
        runtime.close()
