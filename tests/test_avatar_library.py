"""HAYAT's expression library: coverage, sound definitions, smooth blending, hair, speech faces, the director, the window."""
from __future__ import annotations

import math
import time

import numpy as np
import pytest

from app.avatar.animation import MAX_PITCH, MAX_ROLL, MAX_YAW, Cue, FaceAnimator
from app.avatar.director import BEHAVIOURS, Director
from app.avatar.library import BY_NAME, CATEGORIES, PRESETS, cue_for_text, find

ICT = ["browDown", "browInnerUp", "browOuterUp", "cheekPuff", "cheekSquint", "eyeBlink", "eyeLookDown", "eyeLookIn",
       "eyeLookOut", "eyeLookUp", "eyeSquint", "eyeWide", "mouthDimple", "mouthFrown", "mouthLowerDown", "mouthPress",
       "mouthSmile", "mouthStretch", "mouthUpperUp", "noseSneer"]
CHANNELS = sorted([f"{name}_{side}" for name in ICT for side in "LR"]
                  + ["jawForward", "jawLeft", "jawOpen", "jawRight", "mouthClose", "mouthFunnel", "mouthLeft",
                     "mouthPucker", "mouthRight", "mouthRollLower", "mouthRollUpper", "mouthShrugLower",
                     "mouthShrugUpper", "tongueOut", "tongueUp", "tongueLeft", "tongueRight"])
REQUESTED = ["Neutral", "Happy", "Laughing", "Excited", "Joyful", "Confident", "Serious", "Curious", "Thinking",
             "Concerned", "Surprised", "Shocked", "Doubtful", "Determined", "Calm", "Relaxed", "Relieved", "Grateful",
             "Proud", "Playful", "Teasing", "Skeptical", "Sad", "Disappointed", "Annoyed", "Angry",
             "Tongue out", "Tongue left", "Tongue right", "Tongue up", "Tongue press", "Lip lick", "Bite lip",
             "Cheek puff", "Whistle", "Pout", "Blow (air)", "Blink", "Slow blink", "Wink", "Wide open", "Squint",
             "Brow raise", "Brow furrow", "One brow raise", "Focused", "Side glance", "Look left", "Look right",
             "Look up", "Look down", "Head tilt left", "Head tilt right", "Nod (yes)", "Shake (no)", "Lean in",
             "Lean back", "Turn right", "Speaking (natural)", "Speaking (fast)", "Emphasizing", "Listening",
             "Reacting", "Working (deep)", "Tired", "Sleepy", "Yawning", "Waking up", "Fatigued", "Stressed",
             "Overthinking", "Bored", "Confused", "Sick / unwell", "Recovering", "Eye twitch", "Nose scrunch",
             "Cheek raise", "Micro smile", "Half smile", "Lip press", "Lip stretch", "Lip pucker", "Inhale", "Exhale",
             "Jaw clench", "Jaw relax", "Sigh", "Flirty (subtle)", "Comforted", "Nostalgic"]


def expand(name):
    return [name] if name in CHANNELS else [f"{name}_L", f"{name}_R"]


def test_every_requested_entry_is_there_in_its_category():
    missing = [name for name in REQUESTED if name not in BY_NAME]
    assert not missing, missing
    assert {preset.category for preset in PRESETS} == set(CATEGORIES)
    assert len({preset.name for preset in PRESETS}) == len(PRESETS)


def test_entries_use_only_real_channels_and_stay_in_range():
    for preset in PRESETS:
        moments = [preset.duration * k / 10 for k in range(11)] if preset.kind == "gesture" else [0.0, 0.7, 2.5, 6.0]
        for moment in moments:
            frame = preset.at(moment)
            for name, value in frame.weights.items():
                assert all(channel in CHANNELS for channel in expand(name)), (preset.name, name)
                assert math.isfinite(value) and -1.0 <= value <= 1.0, (preset.name, name, value)
            assert abs(frame.yaw) <= 8 and abs(frame.pitch) <= 8 and abs(frame.roll) <= 8, preset.name
            assert frame.gaze is None or max(map(abs, frame.gaze)) <= 0.5, preset.name


def test_gestures_end_where_they_began():
    for preset in PRESETS:
        if preset.kind != "gesture":
            continue
        assert preset.duration > 0.2, preset.name
        for moment in (0.0, preset.duration):
            frame = preset.at(moment)
            assert max([abs(v) for v in frame.weights.values()] + [0.0]) < 0.12, (preset.name, moment)
            assert abs(frame.pitch) + abs(frame.yaw) + abs(frame.roll) < 0.6, (preset.name, moment)


def test_search_finds_by_name_category_and_keyword():
    assert [p.name for p in find("tongue left")] == ["Tongue left"]
    assert "Happy" in [p.name for p in find("smile")]
    assert {p.name for p in find("micro")} >= {"Micro smile", "Eye twitch"}
    assert len(find("")) == len(PRESETS) and find("no such face at all") == []


def run(animator, seconds, cue_at, fps=30):
    return [animator.pose(frame / fps, cue_at(frame / fps)) for frame in range(int(seconds * fps))]


def test_switching_expressions_blends_without_jumps():
    animator = FaceAnimator(CHANNELS, seed=3)
    names = ["Happy", "Angry", "Shocked", "Sad", "Tongue out", "Neutral"]

    def cue_at(t):
        name = names[min(int(t / 1.0), len(names) - 1)]
        return Cue(direction={"held": (name, 1.0, int(t)), "settings": {"blink": False, "micro": False}})

    poses = run(animator, 6, cue_at)
    steps = np.abs(np.diff(np.array([pose.weights for pose in poses]), axis=0))
    assert steps.max() < 0.2                                     # at 30 fps no channel jumps by a fifth in a frame
    jaw = CHANNELS.index("jawOpen")
    assert poses[int(2.9 * 30)].weights[jaw] > 0.4               # shocked: mouth open once blended in
    assert poses[-1].weights[CHANNELS.index("tongueOut")] < 0.05  # and it all goes back


def test_layers_add_up_smile_while_speaking_and_blink_while_thinking():
    from app.avatar.visemes import MouthTrack

    track = MouthTrack(((0.0, 3.0, "D"),), 3.0)
    smile, jaw = CHANNELS.index("mouthSmile_L"), CHANNELS.index("jawOpen")
    poses = run(FaceAnimator(CHANNELS, seed=1), 2.5, lambda t: Cue(
        speaking=True, level=0.5, track=track, elapsed=t, direction={"held": ("Happy", 1.0, 0.0)}))
    assert poses[-1].weights[jaw] > 0.35 and poses[-1].weights[smile] > 0.25     # talking and smiling at once
    thinking = run(FaceAnimator(CHANNELS, seed=2), 30, lambda t: Cue(thinking=True))
    blink = np.array([pose.weights[CHANNELS.index("eyeBlink_L")] for pose in thinking])
    assert ((blink[1:] > 0.8) & (blink[:-1] <= 0.8)).sum() >= 5                # still blinks while thinking


def test_gestures_play_once_on_top_and_head_stays_within_limits():
    def cue_at(t):
        return Cue(direction={"gestures": ((1, "Nod (yes)", 1.0, 1.0), (2, "Wink", 1.0, 1.2)),
                              "settings": {"head": False, "micro": False}})

    poses = run(FaceAnimator(CHANNELS, seed=4), 4, cue_at)
    pitch = np.array([pose.pitch for pose in poses])
    wink = np.array([pose.weights[CHANNELS.index("eyeBlink_R")] for pose in poses])
    assert pitch[30:60].max() > 2.5 * math.pi / 180 and abs(pitch[-1]) < 0.5 * math.pi / 180
    assert wink[int(1.4 * 30)] > 0.7
    assert max(abs(p.yaw) for p in poses) <= MAX_YAW and max(abs(p.pitch) for p in poses) <= MAX_PITCH
    assert max(abs(p.roll) for p in poses) <= MAX_ROLL


def test_hair_lags_a_turn_then_settles_and_can_be_switched_off():
    def cue_at(t):
        yaw = 0.0 if t < 1.0 else math.radians(25) * min(1.0, (t - 1.0) / 0.4)
        return Cue(turn=(yaw, 0.0), direction={"settings": {"head": False, "micro": False}})

    poses = run(FaceAnimator(CHANNELS, seed=5), 5, cue_at)
    sway = np.array([pose.hair_sway[0] for pose in poses])
    assert sway[30:60].min() < -0.05                             # the tips swing against the turn
    assert abs(sway[-1]) < 0.02                                  # and settle once the head is still
    assert all(abs(pose.hair_sway[0]) <= 0.7 for pose in poses)
    off = run(FaceAnimator(CHANNELS, seed=5), 3, lambda t: Cue(turn=cue_at(t).turn, direction={"settings": {"hair": False}}))
    assert all(pose.hair_sway == (0.0, 0.0) and pose.hair_flutter == 0.0 for pose in off)


def test_switching_behaviours_off_stops_them():
    still = run(FaceAnimator(CHANNELS, seed=6), 20, lambda t: Cue(direction={"settings": {
        "blink": False, "gaze": False, "head": False, "breath": False, "micro": False, "mood": False}}))
    blink = np.array([pose.weights[CHANNELS.index("eyeBlink_L")] for pose in still])
    assert blink.max() < 0.05
    assert max(abs(pose.yaw) for pose in still) < 1e-6 and len({round(pose.breath, 6) for pose in still}) == 1


def test_what_she_says_chooses_her_face():
    assert cue_for_text("I'm sorry, I couldn't open that file.") == ("Concerned", 0.5)
    assert cue_for_text("Thank you for telling me.")[0] == "Grateful"
    assert cue_for_text("Congratulations on the new job!")[0] == "Excited"
    assert cue_for_text("Do you want me to book it?")[0] == "Curious"
    assert cue_for_text("Hi Mohsin, good evening.")[0] == "Happy"
    assert cue_for_text("I had sushi for lunch.") is None             # "hi" inside a word is not a greeting
    assert cue_for_text("The meeting moved to Tuesday at ten.") is None


def test_the_director_holds_plays_releases_and_keeps_settings(tmp_path):
    clock = [10.0]
    director = Director(tmp_path / "settings.json", clock=lambda: clock[0])
    assert director.express("Happy", 0.8) == "held" and director.state()["held"] == ("Happy", 0.8, 10.0)
    assert director.express("Nod (yes)") == "played"
    assert [g[1] for g in director.state()["gestures"]] == ["Nod (yes)"]
    clock[0] += 30
    assert director.state()["gestures"] == ()                        # old gestures are forgotten
    director.release()
    assert director.state()["held"] is None
    with pytest.raises(KeyError):
        director.hold("Nonexistent face")
    director.set("hair", False)
    director.set("fps", 60)
    again = Director(tmp_path / "settings.json")
    assert again.settings["hair"] is False and again.settings["fps"] == 60 and again.settings["blink"] is True
    assert set(BEHAVIOURS) <= set(again.settings)


def test_tests_never_change_the_owners_saved_face_settings(monkeypatch, tmp_path):
    from app.avatar import director as module

    target = tmp_path / "owner-settings.json"
    monkeypatch.setattr(module, "SETTINGS_PATH", target)
    module.Director(target).set("blink", False)                      # the default path, under pytest
    assert not target.exists()


def test_the_library_window_searches_and_drives_the_shared_face(shared_tk, tmp_path):
    from app.gui_face_library import FaceLibraryWindow

    class Palette:
        BLACK, PANEL, PANEL_2, WHITE, MUTED, GOLD_SOFT, ROYAL = ("#000000", "#101418", "#1a2028", "#ffffff",
                                                                 "#8899aa", "#ddbb55", "#5577ee")

    class Gui(Palette):                                          # the window reads its colours from type(gui)
        pass

    gui = Gui()
    gui.root, gui.runtime, gui._working_since = shared_tk, None, None
    director = Director(tmp_path / "settings.json")
    window = FaceLibraryWindow(gui, director=director)
    try:
        window.update()
        assert set(window.tiles) == {preset.name for preset in PRESETS}
        window.search.set("tongue")
        window.update()
        shown = {name for name, tile in window.tiles.items() if tile.winfo_manager()}
        assert shown == {preset.name for preset in find("tongue")} and "Tongue out" in shown and "Happy" not in shown
        window.tiles["Tongue out"].invoke()
        assert director.state()["held"][0] == "Tongue out"
        window.tiles["Wink"].invoke()
        assert director.state()["gestures"][-1][1] == "Wink"
        window.intensity.set(60)
        window.update()
        assert director.state()["held"][1] == pytest.approx(0.6)
        window.automatic()
        assert director.state()["held"] is None
        window.switches["micro"].set(False)
        for child in window.winfo_children():
            child.update()
        director.set("micro", False)
        assert Director(tmp_path / "settings.json").settings["micro"] is False
    finally:
        window.close()


@pytest.fixture(scope="module")
def built_face():
    from app.avatar.asset import FaceAsset, available

    if not available():
        pytest.skip("HAYAT's face is not built on this computer")
    try:
        import moderngl

        moderngl.create_context(standalone=True, require=330).release()
    except Exception as exc:
        pytest.skip(f"no OpenGL 3.3 context here: {exc}")
    return FaceAsset.load()


def test_every_entry_renders_and_visibly_differs_from_her_resting_face(built_face):
    from app.avatar.preview import preview_pose
    from app.avatar.renderer import FaceRenderer, face_crop

    face = built_face
    assert set(CHANNELS) <= set(face.channel_names)
    renderer = FaceRenderer(face, (180, 210), crop=face_crop(face, (180, 210), 0.62))
    try:
        rest = np.asarray(renderer.frame(preview_pose(face.channel_names, BY_NAME["Neutral"]))).astype(np.float32)
        faint = []
        for preset in PRESETS:
            if preset.name == "Neutral":
                continue
            frame = np.asarray(renderer.frame(preview_pose(face.channel_names, preset))).astype(np.float32)
            assert np.isfinite(frame).all()
            change = np.abs(frame - rest).max(axis=2)
            # a broad change (a smile, a turn) or a strong local one (a glance: a few dozen pixels) both show;
            # micro-expressions are meant to be subtle, and only have to move something
            micro = preset.category == "Micro-expressions"
            if change.mean() < 0.35 and (change > (20 if micro else 40)).sum() < (15 if micro else 20):
                faint.append(preset.name)
        assert not faint, f"these look like her resting face: {faint}"
    finally:
        renderer.close()


def test_the_whole_animation_fits_well_inside_a_60fps_frame(built_face):
    from app.avatar.renderer import FaceRenderer, face_crop
    from app.avatar.visemes import MouthTrack

    renderer = FaceRenderer(built_face, (400, 440), crop=face_crop(built_face, (400, 440)))
    animator = FaceAnimator(built_face.channel_names, seed=0)
    track = MouthTrack(((0.0, 1.0, "C"), (1.0, 2.0, "D")), 6.0)
    try:
        pose_ms, draw_ms = [], []
        for frame in range(180):
            t = frame / 60
            cue = Cue(speaking=True, level=0.5, track=track, elapsed=t % 2.0, look_at=(0.3, 0.1),
                      direction={"held": ("Happy", 0.8, 0.0), "gestures": ((1, "Nod (yes)", 1.0, 0.5),)})
            started = time.perf_counter()
            pose = animator.pose(t, cue)
            pose_ms.append((time.perf_counter() - started) * 1000)
            started = time.perf_counter()
            renderer.render(pose)
            draw_ms.append((time.perf_counter() - started) * 1000)
        assert float(np.median(pose_ms)) < 2.0, f"animation {np.median(pose_ms):.2f} ms a frame"
        assert float(np.median(pose_ms[20:])) + float(np.median(draw_ms[20:])) < 16.0, renderer.info
    finally:
        renderer.close()
