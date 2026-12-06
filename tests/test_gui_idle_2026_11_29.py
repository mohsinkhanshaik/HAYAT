"""The idle window leaves no work running (red-team GUI audit, idle CPU 84 % of a core against a limit of 35 %).

Measured alone on 2026-11-29 the window idled at 7-25 % of a core. After the location-privacy window had been opened
and closed, its exposure check went on walking the owner's Desktop, 1.16 million files mostly in code and package
folders, to find 354 images: 28 s of a whole core, which the audit measured as idle.
"""
from __future__ import annotations

from app import location_privacy as lp
from tests.test_location_privacy import photo


def test_photos_are_found_shallow_first_and_code_folders_are_never_entered(tmp_path):
    (tmp_path / "Trips" / "2026").mkdir(parents=True)
    photo(tmp_path / "Trips" / "2026", "beach.jpg")
    photo(tmp_path, "home.jpg")
    for skipped in ("node_modules/pkg", ".git/objects", "AppData/Local", "project/venv/lib", "a/b/c/d/e"):
        (tmp_path / skipped).mkdir(parents=True)
        photo(tmp_path / skipped, "not_a_trip.jpg")
    result = lp.photos_with_gps([tmp_path])
    assert sorted(item["name"] for item in result["with_location"]) == ["beach.jpg", "home.jpg"]
    assert result["complete"] and result["stopped"] is None and result["scanned"] == 2


def test_the_walk_stops_at_its_bounds_and_says_which(tmp_path):
    for number in range(5):
        photo(tmp_path, f"p{number}.jpg")
    for number in range(40):
        (tmp_path / f"note{number}.txt").write_text("x", encoding="utf-8")
    assert lp.photos_with_gps([tmp_path], limit=3)["stopped"] == "at 3 photos"
    assert lp.photos_with_gps([tmp_path], entries=10)["stopped"] == "after looking at 10 files and folders"
    assert lp.photos_with_gps([tmp_path], seconds=0)["stopped"] == "after 0 seconds"
    assert lp.photos_with_gps([tmp_path])["complete"]


def test_a_large_tree_is_walked_within_its_bound(tmp_path):
    import time

    for top in range(30):
        for inner in range(30):
            folder = tmp_path / f"project{top}" / f"part{inner}"
            folder.mkdir(parents=True)
            for number in range(40):
                (folder / f"file{number}.dat").write_bytes(b"")
    started = time.perf_counter()
    result = lp.photos_with_gps([tmp_path], entries=5_000)
    assert result["stopped"] == "after looking at 5,000 files and folders" and time.perf_counter() - started < 5


# ------------------------------------------------------------- the harness's own sampler, measured as the window


class _Process:
    def __init__(self, name, rss):
        self.info, self._rss = {"name": name}, rss

    def memory_info(self):
        from types import SimpleNamespace

        return SimpleNamespace(rss=self._rss)


def test_the_sampler_lists_processes_only_now_and_then_and_counts_the_runners(monkeypatch):
    # Listing every process with its memory once a second took the sampler about half a core on Windows; with it
    # stopped, the window idled at 9 % of a core against the 66 % the audit measured.
    import psutil

    from app.evaluation.benchmark import HardwareSampler

    listed = []

    def process_iter(attrs=None):
        listed.append(attrs)
        return [_Process("ollama.exe", 300 * 2 ** 20), _Process("llama-server.exe", 17_000 * 2 ** 20),
                _Process("python.exe", 900 * 2 ** 20)]

    monkeypatch.setattr(psutil, "process_iter", process_iter)
    sampler = HardwareSampler(gpu=False, rescan=60)
    readings = [sampler.sample() for _ in range(5)]
    assert len(listed) == 1, "the process list is read once per rescan, not every reading"
    assert {reading["model_server_rss_mb"] for reading in readings} == {17_300.0}, "the runner holds the model"


def test_a_paused_sampler_takes_no_readings_and_resumes():
    from app.evaluation.benchmark import HardwareSampler, paused_samplers

    sampler = HardwareSampler(interval=0.01, gpu=False).start()
    try:
        import time

        time.sleep(0.15)
        with paused_samplers():
            time.sleep(0.05)                       # a reading already under way may finish
            before = len(sampler.samples)
            time.sleep(0.2)
            assert len(sampler.samples) == before
        time.sleep(0.15)
        assert len(sampler.samples) > before
    finally:
        sampler.stop()


def test_a_check_that_stopped_early_says_what_it_did_not_check(tmp_path, monkeypatch):
    monkeypatch.setattr(lp, "photos_with_gps", lambda folders, limit=600: {
        "scanned": 12, "limit": limit, "with_location": [], "count": 0, "folders": [str(tmp_path)],
        "complete": False, "stopped": "after 4 seconds"})
    privacy = lp.LocationPrivacy(apps=lambda: {"available": False}, sites=lambda: [], photo_folders=[tmp_path])
    report = privacy.check()
    said = [finding["what"] for finding in report["findings"]]
    assert ("The photo check looked at 12 photos and stopped after 4 seconds: folders deeper down, and code or program "
            "folders, were not checked.") in said
