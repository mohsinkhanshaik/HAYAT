"""HAYAT's face: building, mouth shapes, animation, the speech link and the face view.

The renderer tests use the face built on this computer (data/avatar/hayat) and skip when it is not built or no
OpenGL 3.3 context can be made. Everything else runs on made-up inputs.

    HAYAT_LIVE_FACE=1 pytest -s tests/test_avatar.py -k live     # real voice + real Rhubarb, measures the sync
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.avatar import build_fit as bf  # noqa: E402
from app.avatar import visemes  # noqa: E402
from app.avatar.animation import MAX_PITCH, MAX_ROLL, MAX_YAW, Cue, FaceAnimator  # noqa: E402
from app.avatar.visemes import MouthTrack, cues_from_audio, shape_table  # noqa: E402

CHANNELS = ["browDown_L", "browDown_R", "browInnerUp_L", "browInnerUp_R", "browOuterUp_L", "browOuterUp_R",
            "cheekSquint_L", "cheekSquint_R", "eyeBlink_L", "eyeBlink_R", "eyeLookDown_L", "eyeLookDown_R",
            "eyeLookIn_L", "eyeLookIn_R", "eyeLookOut_L", "eyeLookOut_R", "eyeLookUp_L", "eyeLookUp_R",
            "eyeSquint_L", "eyeSquint_R", "eyeWide_L", "eyeWide_R", "jawOpen", "mouthFrown_L", "mouthFrown_R",
            "mouthFunnel", "mouthLowerDown_L", "mouthLowerDown_R", "mouthPress_L", "mouthPress_R", "mouthPucker",
            "mouthRollLower", "mouthRollUpper", "mouthSmile_L", "mouthSmile_R", "mouthStretch_L", "mouthStretch_R",
            "mouthUpperUp_L", "mouthUpperUp_R"]


def speechlike(rate=16000, seed=3):
    """Syllables of a voiced sound (harmonics, about 0.18 s) between short gaps, and a long pause in the middle."""
    rng = np.random.default_rng(seed)
    parts, loud = [], []
    t = 0.0
    for i in range(14):
        length = rng.uniform(0.12, 0.24)
        n = int(rate * length)
        x = np.arange(n) / rate
        envelope = np.sin(np.pi * np.arange(n) / n) ** 0.6
        voice = sum(np.sin(2 * np.pi * f * x) / k for k, f in enumerate((180, 360, 540, 720), start=1))
        parts.append(0.35 * envelope * voice / 2.1)
        loud.append((t, t + length))
        t += length
        gap = 0.6 if i == 6 else rng.uniform(0.05, 0.12)
        parts.append(np.zeros(int(rate * gap)))
        t += gap
    return np.concatenate(parts).astype(np.float32), rate, loud


# ====================================================================== build pieces


def test_head_model_cache_written_by_the_first_exploration_is_read_as_it_is(tmp_path):
    """Codex found the loader asking for tris/tri_uv/tri_mat while the cache on disk said quads/quad_uv/quad_mat."""
    cache = tmp_path / "ict.npz"
    tris = np.array([[0, 1, 2]], np.int32)
    np.savez(cache, neutral=np.zeros((3, 3), np.float32), uv=np.zeros((3, 2), np.float32), quads=tris,
             quad_uv=tris, quad_mat=np.zeros(1, int), tri_poly=np.zeros(1, int), mat_names=np.array(["M_Face"]),
             expr_names=np.array(["jawOpen"]), expr=np.zeros((1, 3, 3), np.float32),
             ident=np.zeros((100, 3, 3), np.float32))
    head = bf.load_ict(tmp_path / "missing-source", cache)
    assert head.tris.tolist() == [[0, 1, 2]] and head.expr_names == ["jawOpen"] and head.ident.shape == (100, 3, 3)

    broken = tmp_path / "broken.npz"
    np.savez(broken, neutral=np.zeros((3, 3), np.float32), tris=tris)
    with pytest.raises(ValueError, match="incomplete"):
        bf.load_ict(tmp_path / "missing-source", broken)


def test_landmark_finder_is_called_with_the_arguments_its_script_reads(tmp_path, monkeypatch):
    # the script takes exactly (image, folder, optional models) and refuses anything else
    refused = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "avatar_landmarks.py"), "only-one"],
                             capture_output=True, text=True, timeout=60)
    assert refused.returncode == 64 and "landmarks.json" in refused.stdout
    seen = {}

    def fake_run(command, **kwargs):
        seen["command"] = command
        (tmp_path / "out" / "landmarks.json").write_text(json.dumps({"points": []}), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(bf, "BUILD_PYTHON", Path(sys.executable))
    monkeypatch.setattr(bf.subprocess, "run", fake_run)
    bf.find_landmarks(tmp_path / "photo.png", tmp_path / "out", tmp_path / "models")
    command = seen["command"]
    assert Path(command[1]).name == "avatar_landmarks.py"
    assert command[2:] == [str(tmp_path / "photo.png"), str(tmp_path / "out"), str(tmp_path / "models")]


def test_lip_line_follows_the_dark_line_between_the_lips():
    import cv2

    photo = np.full((200, 300, 3), (150, 170, 210), np.uint8)
    cv2.ellipse(photo, (150, 104), (60, 16), 0, 0, 360, (110, 105, 190), -1)       # the lips
    cv2.line(photo, (95, 107), (205, 107), (45, 40, 80), 2)                         # where they meet
    dark_rows = np.nonzero(photo[:, 150].sum(1) < 200)[0]
    truth = float(dark_rows.mean())                     # in the picture's own pixel coordinates
    points = np.zeros((478, 2))
    xs = np.linspace(92, 208, 11)
    points[bf.INNER_UPPER] = np.stack([xs, np.full(11, 103.0)], 1)
    points[bf.INNER_LOWER] = np.stack([xs, np.full(11, 105.0)], 1)
    points[78], points[308] = (92, 104), (208, 104)          # the corners both lists share
    (a, axis, normal, length), line, apart = bf.lip_line(photo, points, reach=7.0)
    middle = line[40:120]
    assert abs(float(np.median(middle)) - (truth - 104)) <= 0.75     # MediaPipe said 104; the line is lower
    assert line[0] == pytest.approx(0) and line[-1] == pytest.approx(0)            # runs into both corners
    assert apart == pytest.approx(2.0)


def test_reference_photos_put_the_front_photo_first_and_leave_out_the_sheet(tmp_path):
    from scripts.build_avatar import reference_photos

    for name in ("left_profile.jpg", "front.jpg", "sheet.png", "right_three_quarter.jpg", "notes.txt"):
        (tmp_path / name).write_bytes(b"x")
    photos = [p.name for p in reference_photos(tmp_path)]
    assert photos == ["front.jpg", "left_profile.jpg", "right_three_quarter.jpg"]
    with pytest.raises(FileNotFoundError, match="front"):
        reference_photos(tmp_path, front="missing")


def test_a_face_built_by_an_older_builder_counts_as_not_built(tmp_path):
    from app.avatar import asset

    for name in asset.FILES:
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / "face.json").write_text(json.dumps({"version": 1}), encoding="utf-8")
    assert not asset.available(tmp_path)
    (tmp_path / "face.json").write_text(json.dumps({"version": asset.VERSION}), encoding="utf-8")
    assert asset.available(tmp_path)


# ====================================================================== mouth shapes


def test_shapes_cover_rhubarbs_nine_and_name_real_channels():
    assert set(visemes.SHAPES) == set("ABCDEFGHX")
    table = shape_table(CHANNELS)
    assert table.shape == (9, len(CHANNELS)) and not table[visemes.NAMES.index("X")].any()
    jaw = CHANNELS.index("jawOpen")
    assert table[visemes.NAMES.index("D")][jaw] > table[visemes.NAMES.index("C")][jaw] > table[visemes.NAMES.index("B")][jaw]
    # a name without a side moves both sides
    assert table[visemes.NAMES.index("A")][CHANNELS.index("mouthPress_L")] == table[visemes.NAMES.index("A")][CHANNELS.index("mouthPress_R")] > 0


def test_mouth_blends_smoothly_and_moves_ahead_of_the_sound():
    track = MouthTrack(((0.0, 0.3, "X"), (0.3, 0.6, "D"), (0.6, 0.9, "A"), (0.9, 1.2, "X")), 1.2)
    times = np.arange(0, 1.2, 0.002)
    shares = np.array([track.shares(t) for t in times])
    assert np.allclose(shares.sum(1), 1.0, atol=1e-5)
    d = shares[:, visemes.NAMES.index("D")]
    assert np.abs(np.diff(d)).max() < 0.05                                 # no jumps between 2 ms steps
    # halfway into D a little before the sound: lips lead it by LEAD
    crossing = times[np.argmax(d >= 0.5)]
    assert crossing == pytest.approx(0.3 - visemes.LEAD, abs=0.006)
    assert d[np.searchsorted(times, 0.45)] == pytest.approx(1.0, abs=1e-3)


def test_rhubarbs_shapes_are_shut_where_the_sound_pauses():
    from app.avatar.visemes import merge_tracks

    shapes = MouthTrack(((0.0, 0.4, "C"), (0.4, 1.0, "D")), 1.0, "rhubarb")
    sound = MouthTrack(((0.0, 0.3, "C"), (0.3, 0.5, "X"), (0.5, 0.95, "D"), (0.95, 1.0, "X")), 1.0, "audio")
    merged = merge_tracks(shapes, sound)
    assert merged.cues == ((0.0, 0.3, "C"), (0.3, 0.5, "X"), (0.5, 1.0, "D"))   # a 50 ms gap is not a pause
    assert merged.source == "rhubarb+pauses" and merge_tracks(shapes, MouthTrack((), 1.0)) is shapes


def test_first_guess_from_the_sound_opens_on_syllables_and_closes_in_gaps():
    samples, rate, loud = speechlike()
    started = time.perf_counter()
    track = cues_from_audio(samples, rate)
    assert time.perf_counter() - started < 0.05                            # instant next to speaking
    assert track.source == "audio" and track.duration == pytest.approx(len(samples) / rate)
    open_shapes = set("BCDEH")

    def shape_at(t):
        return next((s for a, b, s in track.cues if a <= t < b), "X")

    middles = [shape_at((a + b) / 2) for a, b in loud]
    assert sum(s in open_shapes for s in middles) >= 12
    long_gap = loud[7][0] - 0.3                                            # inside the 0.6 s pause
    assert shape_at(long_gap) == "X"


# ====================================================================== the animator


def run(animator, seconds, cue_at, fps=30):
    poses = []
    for frame in range(int(seconds * fps)):
        t = frame / fps
        poses.append(animator.pose(t, cue_at(t)))
    return poses


def test_blinks_at_a_human_rate_and_the_head_stays_within_its_limits():
    animator = FaceAnimator(CHANNELS, seed=7)
    poses = run(animator, 120, lambda t: Cue())
    blink = np.array([p.weights[CHANNELS.index("eyeBlink_L")] for p in poses])
    closings = int(((blink[1:] > 0.8) & (blink[:-1] <= 0.8)).sum())
    assert 12 <= closings / 2 <= 32                                         # per minute
    assert max(abs(p.yaw) for p in poses) <= MAX_YAW + 1e-9
    assert max(abs(p.pitch) for p in poses) <= MAX_PITCH + 1e-9 and max(abs(p.roll) for p in poses) <= MAX_ROLL + 1e-9
    jaw = np.array([p.weights[CHANNELS.index("jawOpen")] for p in poses])
    assert jaw.max() < 0.02                                                # quiet: the mouth stays closed
    assert len({round(p.yaw, 6) for p in poses}) > 100                     # but she is not frozen


def test_same_seed_same_face():
    first = [p.weights.tolist() + [p.yaw] for p in run(FaceAnimator(CHANNELS, seed=1), 5, lambda t: Cue())]
    second = [p.weights.tolist() + [p.yaw] for p in run(FaceAnimator(CHANNELS, seed=1), 5, lambda t: Cue())]
    assert first == second


def test_speaking_opens_the_mouth_with_the_track_and_closes_it_after():
    track = MouthTrack(((0.0, 0.5, "D"), (0.5, 0.8, "A"), (0.8, 1.2, "C")), 1.2)

    def cue_at(t):
        return Cue(speaking=t < 1.2, level=0.6, track=track, elapsed=t) if t < 1.2 else Cue()

    poses = run(FaceAnimator(CHANNELS, seed=2), 2.0, cue_at)
    jaw = np.array([p.weights[CHANNELS.index("jawOpen")] for p in poses])
    press = np.array([p.weights[CHANNELS.index("mouthPress_L")] for p in poses])
    assert jaw[int(0.25 * 30)] > 0.35 and press[int(0.68 * 30)] > 0.2
    assert jaw[int(1.8 * 30)] < 0.02
    assert max(p.glow for p in poses[:30]) == pytest.approx(0.6)


def test_thinking_looks_up_and_aside_and_mood_shows():
    animator = FaceAnimator(CHANNELS, seed=4)
    poses = run(animator, 20, lambda t: Cue(thinking=True))
    up = np.mean([p.weights[CHANNELS.index("eyeLookUp_L")] for p in poses[60:]])
    down = np.mean([p.weights[CHANNELS.index("eyeLookDown_L")] for p in poses[60:]])
    assert up > 0.1 > down
    happy = run(FaceAnimator(CHANNELS, seed=4), 3, lambda t: Cue(mood="happy"))[-1]
    sad = run(FaceAnimator(CHANNELS, seed=4), 3, lambda t: Cue(mood="sad"))[-1]
    smile = CHANNELS.index("mouthSmile_L")
    assert happy.weights[smile] > 0.25 > sad.weights[smile]
    assert sad.weights[CHANNELS.index("browInnerUp_L")] > 0.3


def test_she_follows_the_pointer_notices_a_click_and_nods_when_a_request_is_done():
    left_in, out_l = CHANNELS.index("eyeLookIn_R"), CHANNELS.index("eyeLookOut_L")
    follow = run(FaceAnimator(CHANNELS, seed=6), 2, lambda t: Cue(look_at=(0.9, 0.0)))
    unwatched = run(FaceAnimator(CHANNELS, seed=6), 2, lambda t: Cue())
    assert follow[-1].weights[out_l] > 0.3 and follow[-1].weights[left_in] > 0.3       # eyes to the viewer's right
    assert follow[-1].yaw - unwatched[-1].yaw > 2.0 * math.pi / 180                      # and the head a little

    flash = run(FaceAnimator(CHANNELS, seed=6), 3, lambda t: Cue(poked_at=1.0))
    brow = np.array([p.weights[CHANNELS.index("browOuterUp_L")] for p in flash])
    smile = np.array([p.weights[CHANNELS.index("mouthSmile_L")] for p in flash])
    assert brow[int(1.2 * 30)] > brow[int(0.9 * 30)] + 0.25 and brow[-1] < brow[int(1.2 * 30)] - 0.2
    assert smile[int(1.4 * 30)] > smile[int(0.9 * 30)] + 0.15

    nod = run(FaceAnimator(CHANNELS, seed=6), 3, lambda t: Cue(done_at=1.0))
    still = run(FaceAnimator(CHANNELS, seed=6), 3, lambda t: Cue())
    assert nod[int(1.4 * 30)].pitch - still[int(1.4 * 30)].pitch > 1.5 * math.pi / 180

    turned = run(FaceAnimator(CHANNELS, seed=6), 2, lambda t: Cue(turn=(math.radians(30), 0.0)))
    assert turned[-1].yaw == pytest.approx(MAX_YAW)                                        # never past the limit


def test_an_unbuilt_face_says_what_this_computer_lacks(monkeypatch):
    """The window said only "Run: python scripts/build_avatar.py": not that the build needs photos and tools first,
    which a public installation has none of (2026-12-20)."""
    from app.avatar import asset
    from app.gui_face import build_hint
    from scripts.build_avatar import needs

    nothing = dict.fromkeys(("build environment (MediaPipe)", "head model (ICT-FaceKit)", "face landmark model",
                             "segmentation model", "depth model", "reference photos"), False)
    monkeypatch.setattr(asset, "build_needs", lambda: dict(nothing))
    text = build_hint()
    assert text.startswith("Her face has not been built on this computer yet.")
    assert str(asset.REFERENCES) in text and "front.jpg (relaxed, lips closed" in text
    assert "The build also needs: build environment (MediaPipe), head model (ICT-FaceKit)" in text
    assert "docs/avatar-2026-11-14.md" in text and "scripts\\build_avatar.py" in text
    monkeypatch.setattr(asset, "build_needs", lambda: {**nothing, **dict.fromkeys(nothing, True), "reference photos": False})
    only_photos = build_hint()
    assert "Put her photos in" in only_photos and "The build also needs" not in only_photos
    monkeypatch.setattr(asset, "build_needs", lambda: dict.fromkeys(nothing, True))
    assert "Put her photos" not in build_hint() and "Then build it" in build_hint()
    monkeypatch.undo()
    assert needs() == asset.build_needs()  # the script and the window ask the same question


def test_the_face_window_offers_the_photo_folder_until_a_face_is_built(shared_tk, monkeypatch, tmp_path):
    from app.avatar import asset
    from app.gui_face import FaceWindow
    from app.gui_theme import Palette

    monkeypatch.setattr(asset, "available", lambda folder=None: False)
    monkeypatch.setattr(asset, "REFERENCES", tmp_path / "references")
    opened = []
    monkeypatch.setattr("os.startfile", opened.append, raising=False)

    class GUI(Palette):
        pass

    gui = GUI()
    gui.root = shared_tk
    window = FaceWindow(gui)
    try:
        assert window.photos_button.winfo_manager() == "pack"
        window.photos_button.invoke()
        assert (tmp_path / "references").is_dir() and opened == [str(tmp_path / "references")]
    finally:
        window.close()
    monkeypatch.setattr(asset, "available", lambda folder=None: True)
    monkeypatch.setattr("app.gui_face.FaceView._make", lambda self: (_ for _ in ()).throw(FileNotFoundError("x")))
    built = FaceWindow(gui)
    try:
        assert not hasattr(built, "photos_button")
    finally:
        built.close()


def test_face_view_turns_pointer_clicks_and_wheel_into_cues(shared_tk):
    import tkinter as tk
    from types import SimpleNamespace

    from app.gui_face import CLOSEST, WIDEST, FaceView

    class Palette:
        PANEL, MUTED, BLACK = "#101418", "#8899aa", "#000000"

    asked = []
    gui = SimpleNamespace(_request_voice=asked.append, _working_since=None)
    top = tk.Toplevel(shared_tk)
    view = FaceView(top, Palette, gui, size=(200, 160), renderer_factory=lambda size, share: (None, None))
    try:
        assert view.look_at() is None
        view._on_motion(SimpleNamespace(x=190, y=10))            # right of and above her eyes
        x, y = view.look_at()
        assert x > 0.5 and y > 0.2
        view._on_press(SimpleNamespace(x=100, y=80))
        view._on_drag(SimpleNamespace(x=200, y=80))
        assert view.turn[0] > 0 and view._dragged
        view._on_release(None)
        assert view.turn == (0.0, 0.0)
        for _ in range(20):
            view._on_wheel(SimpleNamespace(delta=120))
        assert view.face_share == pytest.approx(CLOSEST)
        for _ in range(20):
            view._on_wheel(SimpleNamespace(delta=-120))
        assert view.face_share == pytest.approx(WIDEST)
        view._on_double(None)
        assert asked == ["push_to_talk"]                          # the voice controls' own push-to-talk
        view._on_leave(None)
        assert view.look_at() is None
    finally:
        view.close()
        top.destroy()


def test_listening_nods_now_and_then():
    poses = run(FaceAnimator(CHANNELS, seed=5), 20, lambda t: Cue(hearing=0.5))
    pitch = np.array([p.pitch for p in poses])
    quiet = np.array([p.pitch for p in run(FaceAnimator(CHANNELS, seed=5), 20, lambda t: Cue())])
    assert pitch.max() - quiet.max() > 0.5 * math.pi / 180


# ====================================================================== the speech link


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def test_no_face_on_screen_means_no_lip_sync_work():
    from app.avatar_speech import SpeechAnimation

    calls = []
    link = SpeechAnimation(clock=Clock(), executable=Path(sys.executable), run=lambda *a, **k: calls.append(a))
    samples, rate, _ = speechlike()
    assert link.prepare(samples, rate) is None and not calls


def test_rhubarb_never_holds_up_speech_and_its_track_replaces_the_first_guess(tmp_path):
    from app.avatar_speech import SpeechAnimation

    samples, rate, _ = speechlike()
    duration = len(samples) / rate
    release = threading.Event()

    def slow_rhubarb(command, **kwargs):
        # like Rhubarb 1.14 on Windows with --quiet: nothing on standard output, the cues in the -o file
        release.wait(5)
        payload = {"mouthCues": [{"start": 0.0, "end": duration / 2, "value": "D"},
                                 {"start": duration / 2, "end": duration, "value": "X"}]}
        Path(command[command.index("-o") + 1]).write_text(json.dumps(payload), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "", "")

    clock = Clock()
    link = SpeechAnimation(clock=clock, executable=Path(sys.executable), run=slow_rhubarb)
    link.touch()
    started = time.perf_counter()
    prepared = link.prepare(samples, rate, "hello")
    assert time.perf_counter() - started < 0.2                 # returned while Rhubarb was still working
    assert prepared.track.source == "audio" and not prepared.aligned.is_set()
    link.start(prepared, offset=0.1)
    track, elapsed, playing = link.current()
    assert playing and elapsed == pytest.approx(-0.1) and track.source == "audio"
    release.set()
    assert prepared.aligned.wait(5)
    clock.now += 0.3
    track, elapsed, playing = link.current()
    assert track.source.startswith("rhubarb") and elapsed == pytest.approx(0.2) and link.snapshot()["shape"] == "D"
    link.stop()
    assert not link.current()[2]


def test_bad_rhubarb_output_keeps_the_first_guess_and_says_so():
    from app.avatar_speech import SpeechAnimation, parse_cues

    samples, rate, _ = speechlike()
    link = SpeechAnimation(clock=Clock(), executable=Path(sys.executable),
                           run=lambda command, **k: subprocess.CompletedProcess(command, 0, '{"mouthCues": []}', ""))
    link.touch()
    prepared = link.prepare(samples, rate)
    assert prepared.aligned.wait(5)
    assert prepared.track.source == "audio" and "loudness" in prepared.error
    with pytest.raises(ValueError):
        parse_cues({"mouthCues": [{"start": 0.5, "end": 0.2, "value": "A"}]}, 1.0)
    with pytest.raises(ValueError):
        parse_cues({"mouthCues": [{"start": 0.0, "end": 0.2, "value": "Q"}]}, 1.0)


def mouth_opening(animator, track, rate_hz=200):
    times = np.arange(0, track.duration, 1 / rate_hz)
    jaw = CHANNELS.index("jawOpen")
    return times, np.array([animator.pose(t, Cue(speaking=True, level=0.5, track=track, elapsed=t)).weights[jaw]
                            for t in times])


def best_lag(times, opening, samples, rate, rate_hz=200):
    """Seconds by which the mouth leads (negative) or trails (positive) the loudness of the sound."""
    step = rate // rate_hz
    count = min(len(times), len(samples) // step)
    loud = np.sqrt(np.mean(samples[:count * step].reshape(-1, step) ** 2, axis=1))
    opening = opening[:count]
    a, b = opening - opening.mean(), loud - loud.mean()
    lags = range(-30, 31)
    scores = [float(np.dot(a[max(0, -k):len(a) - max(0, k)], b[max(0, k):len(b) - max(0, -k)])) for k in lags]
    k = list(lags)[int(np.argmax(scores))]
    corr = np.corrcoef(a[max(0, -k):len(a) - max(0, k)], b[max(0, k):len(b) - max(0, -k)])[0, 1]
    return -k / rate_hz, float(corr)


def test_mouth_follows_the_sound_in_time():
    samples, rate, _ = speechlike()
    times, opening = mouth_opening(FaceAnimator(CHANNELS, seed=0), cues_from_audio(samples, rate))
    lag, corr = best_lag(times, opening, samples, rate)
    assert corr > 0.6
    assert -0.08 <= lag <= 0.02                     # the mouth leads the sound a little, never trails it


# ====================================================================== the real face


@pytest.fixture(scope="module")
def built_face():
    from app.avatar.asset import FaceAsset, available

    if not available():
        pytest.skip("HAYAT's face is not built on this computer (python scripts/build_avatar.py)")
    try:
        import moderngl

        moderngl.create_context(standalone=True, require=330).release()
    except Exception as exc:
        pytest.skip(f"no OpenGL 3.3 context here: {exc}")
    return FaceAsset.load()


def test_rest_pose_is_the_photo_and_poses_move_the_right_parts(built_face):
    from PIL import Image

    from app.avatar.renderer import FacePose, FaceRenderer

    face = built_face
    renderer = FaceRenderer(face, (400, 365))
    zero = np.zeros(face.channel_count, np.float32)
    try:
        rest = np.asarray(renderer.frame(FacePose(zero))).astype(np.float32)
        photo = np.asarray(Image.open(face.folder / "portrait.png").convert("RGB").resize((400, 365), Image.Resampling.LANCZOS))
        x0, y0, x1, y1 = face.meta["face_box"]
        box = (slice(int(y0 * 365), int(y1 * 365)), slice(int(x0 * 400), int(x1 * 400)))
        assert np.abs(rest[box] - photo[box]).mean() < 4.0

        def changed(**amounts):
            weights = zero.copy()
            for name, amount in amounts.items():
                weights[face.channel(name)] = amount
            return np.abs(np.asarray(renderer.frame(FacePose(weights))).astype(np.float32) - rest).mean(2)

        eyes_y = face.meta["eyes_at"][1]
        mouth_y = y0 + (y1 - y0) * 0.8
        blink = changed(eyeBlink_L=1.0, eyeBlink_R=1.0)
        jaw = changed(jawOpen=0.5)
        rows = np.arange(365) / 365
        assert blink[np.abs(rows - eyes_y) < 0.04].mean() > 3 * max(blink[np.abs(rows - mouth_y) < 0.04].mean(), 0.2)
        assert jaw[np.abs(rows - mouth_y) < 0.05].mean() > 3 * max(jaw[np.abs(rows - eyes_y) < 0.03].mean(), 0.2)
        assert renderer.render(FacePose(zero)) == renderer.render(FacePose(zero))      # same pose, same picture
    finally:
        renderer.close()


def test_a_frame_costs_milliseconds_on_the_graphics_chip(built_face):
    from app.avatar.animation import FaceAnimator as Animator
    from app.avatar.renderer import FaceRenderer, face_crop

    renderer = FaceRenderer(built_face, (372, 300), crop=face_crop(built_face, (372, 300)))
    animator = Animator(built_face.channel_names, seed=0)
    try:
        times = []
        for frame in range(90):
            pose = animator.pose(frame / 30, Cue())
            started = time.perf_counter()
            renderer.render(pose)
            times.append(time.perf_counter() - started)
        assert float(np.median(times[10:])) < 0.02, renderer.info
    finally:
        renderer.close()


def test_hair_depth_refit_preserves_registration_and_reduces_folding(built_face):
    from app.avatar.renderer import FacePose

    with np.load(built_face.folder / "face.npz") as saved:
        original = saved["relief_pos"]
    relief = built_face.relief
    fitted = relief["pos"]
    np.testing.assert_allclose(built_face.project(fitted), built_face.project(original), atol=0.001, rtol=0)
    np.testing.assert_array_equal(fitted[relief["layer"] == 0], original[relief["layer"] == 0])

    hair = (relief["layer"] == 1) & (relief["hair"] > 0.15)
    triangles = relief["tris"][hair[relief["tris"]].all(axis=1)]
    pivot = np.array(built_face.meta["pivot"])

    def folded(vertices, angle):
        rotation = FacePose(np.zeros(1), yaw=np.deg2rad(angle)).rotation()
        xy = built_face.project((vertices - pivot) @ rotation.T + pivot)[triangles]
        along, across = xy[:, 1] - xy[:, 0], xy[:, 2] - xy[:, 0]
        return np.count_nonzero(along[:, 0] * across[:, 1] - along[:, 1] * across[:, 0] > 0)

    for yaw in (-12, 12):
        assert folded(fitted, yaw) <= folded(original, yaw)
    assert folded(fitted, -12) + folded(fitted, 12) < folded(original, -12) + folded(original, 12)


def test_face_view_draws_while_seen_and_stops_when_folded(shared_tk):
    import tkinter as tk

    from app.gui_face import FaceView

    class Palette:
        PANEL, MUTED, BLACK = "#101418", "#8899aa", "#000000"

    made, rendered = [], []

    class StubRenderer:
        size = (64, 48)
        info = {"renderer": "stub"}

        def render(self, pose):
            rendered.append(pose)
            return bytes(64 * 48 * 3)

        def close(self):
            made.append("closed")

    def factory(size, share):
        made.append(size)
        return StubRenderer(), FaceAnimator(CHANNELS, seed=0)

    top = tk.Toplevel(shared_tk)
    top.geometry("120x120+20+20")
    view = FaceView(top, Palette, None, size=(64, 48), renderer_factory=factory)
    view.pack()
    try:
        deadline = time.monotonic() + 10                # generous: a full test run keeps the machine busy
        while time.monotonic() < deadline and view._shown < 3:
            top.update()
            time.sleep(0.01)
        assert view._shown >= 3 and made[0] == (64, 48)
        view.pack_forget()                       # folded: nothing more is drawn
        for _ in range(30):
            top.update()
            time.sleep(0.01)
        count = len(rendered)
        for _ in range(40):
            top.update()
            time.sleep(0.01)
        assert len(rendered) - count <= 1
    finally:
        view.close()
        top.destroy()
    deadline = time.monotonic() + 3
    while "closed" not in made and time.monotonic() < deadline:
        time.sleep(0.02)
    assert "closed" in made                      # the worker let go of its renderer


def test_frame_rate_slows_only_while_nobody_is_there():
    from app.gui_face import FaceView, frame_rate

    quiet, away = FaceView.FPS_QUIET, FaceView.FPS_AWAY
    assert frame_rate(True, False, 30, quiet, away) == 30          # speaking, a click, a gesture: full rate, present or not
    assert frame_rate(True, True, 90, quiet, away) == 60 and frame_rate(True, True, 5, quiet, away) == 15
    assert frame_rate(False, True, 30, quiet, away) == quiet == 15  # quiet with someone there: as before
    assert frame_rate(False, False, 30, quiet, away) == away == 4   # quiet and nobody there: slow


def test_face_view_counts_focus_or_a_recent_pointer_as_someone_there(shared_tk, monkeypatch):
    import tkinter as tk
    from types import SimpleNamespace

    from app.gui_face import FaceView

    class Palette:
        PANEL, MUTED, BLACK = "#101418", "#8899aa", "#000000"

    top = tk.Toplevel(shared_tk)
    view = FaceView(top, Palette, None, size=(64, 48), renderer_factory=lambda size, share: (None, None))
    try:
        monkeypatch.setattr(view, "focus_displayof", lambda: None)              # no HAYAT window in front
        assert not view.present()
        view._on_motion(SimpleNamespace(x=10, y=10))                            # the pointer just moved over her
        assert view.present()
        view.pointer_moved -= FaceView.PRESENT_SECONDS + 1                      # a minute ago
        assert not view.present()
        monkeypatch.setattr(view, "focus_displayof", lambda: view)              # a HAYAT window has the focus
        monkeypatch.setattr("app.gui_face.seconds_since_input", lambda: 5.0)   # and the keyboard was used just now
        assert view.present()
        monkeypatch.setattr("app.gui_face.seconds_since_input", lambda: 600.0)  # left in front, nobody there
        assert not view.present()
        monkeypatch.setattr("app.gui_face.seconds_since_input", lambda: 5.0)

        def broken():
            raise KeyError("popdown")
        monkeypatch.setattr(view, "focus_displayof", broken)                    # Tk cannot tell: never slow down
        assert view.present()
    finally:
        view.close()
        top.destroy()


def test_face_view_draws_slowly_while_nobody_is_there(shared_tk, monkeypatch):
    import tkinter as tk

    from app.gui_face import FaceView

    class Palette:
        PANEL, MUTED, BLACK = "#101418", "#8899aa", "#000000"

    rendered = []

    class StubRenderer:
        size = (64, 48)
        info = {"renderer": "stub"}

        def render(self, pose):
            rendered.append(time.monotonic())
            return bytes(64 * 48 * 3)

        def close(self):
            pass

    top = tk.Toplevel(shared_tk)
    top.geometry("120x120+20+20")
    view = FaceView(top, Palette, None, size=(64, 48),
                    renderer_factory=lambda size, share: (StubRenderer(), FaceAnimator(CHANNELS, seed=0)))
    monkeypatch.setattr(view, "present", lambda: False)
    view.pack()
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and len(rendered) < 2:
            top.update()
            time.sleep(0.01)
        start, count = time.monotonic(), len(rendered)
        while time.monotonic() - start < 2.0:
            top.update()
            time.sleep(0.01)
        assert len(rendered) - count <= 2 * FaceView.FPS_AWAY + 2   # 4 a second, not the quiet 15
    finally:
        view.close()
        top.destroy()


# ====================================================================== live: the real voice and Rhubarb


@pytest.mark.skipif(os.environ.get("HAYAT_LIVE_FACE") != "1", reason="set HAYAT_LIVE_FACE=1 to measure with the real voice")
def test_live_real_voice_and_rhubarb_keep_the_mouth_in_time(built_face):
    from app.avatar_speech import RHUBARB, SpeechAnimation

    if not RHUBARB.is_file():
        pytest.skip("Rhubarb is not installed")
    from app.config import load_settings
    from app.voice.tts import create_tts_provider

    tts = create_tts_provider(load_settings().get("voice", {}).get("tts", {}))
    sentence = "Good evening. I found three flights to Lahore next week, and the cheapest one leaves on Tuesday."
    try:
        rendered = tts._render(sentence, 1.0)
    finally:
        closer = getattr(getattr(tts, "_synth", None), "close", None)
        if callable(closer):
            closer()
    assert rendered is not None, "the voice made no audio"
    samples, rate = np.asarray(rendered[0], np.float32), int(rendered[1])
    link = SpeechAnimation()
    link.touch()
    started = time.perf_counter()
    prepared = link.prepare(samples, rate, sentence)
    ready_in = time.perf_counter() - started
    assert prepared.aligned.wait(20)
    aligned_in = time.perf_counter() - started
    jaw = built_face.channel("jawOpen")
    step = rate // 200
    count = len(samples) // step
    loud = np.sqrt(np.mean(samples[:count * step].reshape(-1, step) ** 2, axis=1))
    loudest = loud >= np.percentile(loud, 70)
    # pauses: at least 150 ms of near-silence, without their first and last 80 ms (the lips are still moving)
    hush = loud < 0.05 * loud.max()
    pauses = np.zeros(count, bool)
    start = None
    for i, quiet in enumerate(np.append(hush, False)):
        if quiet and start is None:
            start = i
        elif not quiet and start is not None:
            if i - start >= 30:
                pauses[start + 16:i - 16] = True
            start = None
    results = {}
    for name, track in (("rhubarb", prepared.track), ("first guess", cues_from_audio(samples, rate))):
        animator = FaceAnimator(built_face.channel_names, seed=0)
        times = np.arange(count) / 200
        opening = np.array([animator.pose(t, Cue(speaking=True, level=0.5, track=track, elapsed=t)).weights[jaw]
                            for t in times])
        lag, corr = best_lag(times, opening, samples, rate)
        results[name] = {"lag_s": lag, "corr": round(corr, 2),
                         "open_when_loud": round(float((opening[loudest] > 0.08).mean()), 2),
                         "closed_in_pauses": round(float((opening[pauses] < 0.05).mean()), 2) if pauses.any() else 1.0,
                         "pause_frames": int(pauses.sum())}
    print(f"\nvoice {type(tts).__name__}, {len(samples) / rate:.2f} s of speech; first track in {ready_in * 1000:.0f} ms, "
          f"Rhubarb's in {aligned_in:.2f} s ({prepared.track.source}); {results}")
    assert ready_in < 0.1 and prepared.track.source.startswith("rhubarb")
    for measured in results.values():
        assert -0.1 <= measured["lag_s"] <= 0.04
        assert measured["open_when_loud"] >= 0.7 and measured["closed_in_pauses"] >= 0.8
