"""Build HAYAT's face from her reference photos.

    python scripts/build_avatar.py                 # build data/avatar/hayat from data/avatar/references
    python scripts/build_avatar.py --sheet         # the same, then draw a sheet of test poses to look at
    python scripts/build_avatar.py --sheet-only    # only draw the sheet from the face that is already built
    python scripts/build_avatar.py --check         # say what the build needs and what is present

The front photo (front.jpg, or the one named with --front) is the face at rest: relaxed, lips closed, looking at
the camera. Every other photo in the folder (three-quarter views, profiles) is used for the shape of the head and
for the skin the front photo does not show. A reference sheet (sheet.*) is not used: its pictures are too small.

Nothing is sent anywhere. The head model is ICT-FaceKit (MIT), the landmark finder MediaPipe (Apache-2.0), the
depth estimate Depth Anything V2 Small (Apache-2.0). They live inside this folder; docs/avatar-2026-11-14.md says
where each comes from, and --check lists which are present.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.avatar import asset as face_asset  # noqa: E402
from app.avatar import build_fit  # noqa: E402

PHOTO_TYPES = (".jpg", ".jpeg", ".png", ".webp")
NOT_PHOTOS = ("sheet",)


def reference_photos(folder: Path, front: str = "front") -> list[Path]:
    """The photos to build from, the front one first."""
    photos = sorted(p for p in Path(folder).iterdir()
                    if p.suffix.lower() in PHOTO_TYPES and not p.stem.lower().startswith(NOT_PHOTOS))
    first = [p for p in photos if p.stem == front or p.name == front]
    if not first:
        raise FileNotFoundError(f"No front photo named '{front}' in {folder}. Photos there: "
                                f"{', '.join(p.name for p in photos) or 'none'}")
    return first[:1] + [p for p in photos if p != first[0]]


def needs() -> dict[str, bool]:
    """What the build uses and whether it is on this computer."""
    models = face_asset.ROOT / "data" / "avatar" / "build" / "models"
    return {
        "build environment (MediaPipe)": build_fit.BUILD_PYTHON.is_file(),
        "head model (ICT-FaceKit)": (build_fit.ICT_DIR / "FaceXModel" / "generic_neutral_mesh.obj").is_file(),
        "face landmark model": (models / "face_landmarker.task").is_file(),
        "segmentation model": (models / "selfie_multiclass_256x256.tflite").is_file(),
        "depth model": (models / "depth-anything-v2-small" / "config.json").is_file(),
        "reference photos": face_asset.REFERENCES.is_dir() and any(face_asset.REFERENCES.iterdir()),
    }


def draw_sheet(asset_dir: Path, out_dir: Path, log=print) -> dict:
    """Draw test poses of the built face; returns the measurements that go with them."""
    import numpy as np
    from PIL import Image, ImageChops, ImageDraw

    from app.avatar.renderer import FacePose, FaceRenderer

    face = face_asset.FaceAsset.load(asset_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    zero = np.zeros(face.channel_count, np.float32)

    def weights(**amounts):
        w = zero.copy()
        for name, amount in amounts.items():
            for side in (("",) if name in face.channel_names else ("_L", "_R")):
                w[face.channel(name + side)] = amount
        return w

    report = {}
    # --- the rest pose, whole photo, against the photo itself
    full = FaceRenderer(face, face.size)
    started = time.perf_counter()
    rest = full.frame(FacePose(zero)).copy()
    report["first_frame_ms"] = round((time.perf_counter() - started) * 1000, 1)
    photo = Image.open(asset_dir / "portrait.png").convert("RGB").resize(face.size, Image.Resampling.LANCZOS)
    difference = np.asarray(ImageChops.difference(rest, photo)).astype(np.float32)
    report["rest_vs_photo_mean_abs"] = round(float(difference.mean()), 2)
    report["rest_vs_photo_p99"] = round(float(np.percentile(difference, 99)), 1)
    x0, y0, x1, y1 = face.meta["face_box"]
    box = (int(x0 * face.size[0]), int(y0 * face.size[1]), int(x1 * face.size[0]), int(y1 * face.size[1]))
    report["rest_vs_photo_face_mean_abs"] = round(float(difference[box[1]:box[3], box[0]:box[2]].mean()), 2)
    rest.save(out_dir / "rest_full.png")
    Image.fromarray(np.clip(difference * 4, 0, 255).astype(np.uint8)).save(out_dir / "rest_full_diff_x4.png")
    report["graphics"] = full.info["renderer"]
    full.close()

    # --- a sheet of poses, framed on the face
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    span = max(x1 - x0, (y1 - y0) * face.size[1] / face.size[0]) * 1.55
    tile = (420, 480)
    crop_w = span
    crop_h = span * face.size[0] / face.size[1] * tile[1] / tile[0]
    crop = (cx - crop_w / 2, cy - crop_h * 0.52, cx + crop_w / 2, cy + crop_h * 0.48)
    crop = (max(crop[0], 0), max(crop[1], 0), min(crop[2], 1), min(crop[3], 1))
    renderer = FaceRenderer(face, tile, crop=crop)
    rad = np.pi / 180
    poses = [
        ("rest", FacePose(zero)),
        ("blink", FacePose(weights(eyeBlink=1.0))),
        ("half blink", FacePose(weights(eyeBlink=0.5))),
        ("jaw open", FacePose(weights(jawOpen=0.6))),
        ("aa", FacePose(weights(jawOpen=0.45, mouthLowerDown=0.3, mouthUpperUp=0.15))),
        ("oo", FacePose(weights(jawOpen=0.22, mouthFunnel=0.7, mouthPucker=0.45))),
        ("ee", FacePose(weights(jawOpen=0.14, mouthStretch=0.5, mouthSmile=0.25, mouthLowerDown=0.25, mouthUpperUp=0.2))),
        ("ff", FacePose(weights(jawOpen=0.06, mouthRollLower=0.55, mouthUpperUp=0.25))),
        ("mm", FacePose(weights(mouthPress=0.5, mouthClose=0.0))),
        ("smile", FacePose(weights(mouthSmile=0.75, cheekSquint=0.4, eyeSquint=0.25))),
        ("smile open", FacePose(weights(mouthSmile=0.8, jawOpen=0.25, cheekSquint=0.5, mouthUpperUp=0.25, mouthLowerDown=0.2))),
        ("brows up", FacePose(weights(browInnerUp=0.8, browOuterUp=0.8, eyeWide=0.4))),
        ("frown", FacePose(weights(browDown=0.8, mouthFrown=0.5, eyeSquint=0.3))),
        ("look left", FacePose(weights(eyeLookOut_R=0.7, eyeLookIn_L=0.7))),
        ("look right", FacePose(weights(eyeLookOut_L=0.7, eyeLookIn_R=0.7))),
        ("look up", FacePose(weights(eyeLookUp=0.6))),
        ("look down", FacePose(weights(eyeLookDown=0.6, eyeBlink=0.2))),
        ("turn +12", FacePose(zero, yaw=12 * rad)),
        ("turn -12", FacePose(zero, yaw=-12 * rad)),
        ("turn +20", FacePose(zero, yaw=20 * rad)),
        ("turn -20", FacePose(zero, yaw=-20 * rad)),
        ("nod down 8", FacePose(zero, pitch=8 * rad)),
        ("nod up 8", FacePose(zero, pitch=-8 * rad)),
        ("tilt 6, talking", FacePose(weights(jawOpen=0.35, mouthSmile=0.3), roll=6 * rad, yaw=6 * rad)),
    ]
    columns = 6
    rows = (len(poses) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * tile[0], rows * tile[1]), (10, 12, 16))
    times = []
    for i, (label, pose) in enumerate(poses):
        started = time.perf_counter()
        frame = renderer.frame(pose).copy()
        times.append((time.perf_counter() - started) * 1000)
        frame.save(out_dir / f"{label.replace(' ', '_').replace('+', 'p').replace('-', 'm').replace(',', '')}.png")
        ImageDraw.Draw(frame).text((8, 6), label, fill=(255, 255, 255))
        sheet.paste(frame, ((i % columns) * tile[0], (i // columns) * tile[1]))
    for _ in range(60):
        started = time.perf_counter()
        renderer.render(poses[3][1])
        times.append((time.perf_counter() - started) * 1000)
    report["frame_ms_median"] = round(float(np.median(times[len(poses):])), 2)
    renderer.close()
    sheet.save(out_dir / "sheet.jpg", quality=90)
    (out_dir / "sheet.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    log("sheet:", report)
    return report


def draw_library(asset_dir: Path, out_dir: Path, log=print) -> Path:
    """Every expression-library entry as one sheet per category, rendered from the built face (the visual check)."""
    from PIL import Image, ImageDraw

    from app.avatar.library import CATEGORIES, PRESETS
    from app.avatar.preview import preview_pose
    from app.avatar.renderer import FaceRenderer, face_crop

    face = face_asset.FaceAsset.load(asset_dir)
    tile = (180, 210)
    renderer = FaceRenderer(face, tile, crop=face_crop(face, tile, 0.62))
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        for number, category in enumerate(CATEGORIES):
            presets = [preset for preset in PRESETS if preset.category == category]
            columns = 8
            rows = (len(presets) + columns - 1) // columns
            sheet = Image.new("RGB", (columns * tile[0], rows * (tile[1] + 18)), (12, 16, 24))
            for i, preset in enumerate(presets):
                frame = renderer.frame(preview_pose(face.channel_names, preset)).copy()
                x, y = (i % columns) * tile[0], (i // columns) * (tile[1] + 18)
                sheet.paste(frame, (x, y))
                ImageDraw.Draw(sheet).text((x + 6, y + tile[1] + 3), preset.name, fill=(225, 230, 240))
            path = out_dir / f"library-{number + 1}-{category.split()[0].lower()}.jpg"
            sheet.save(path, quality=90)
            log("library sheet:", path)
    finally:
        renderer.close()
    return out_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build HAYAT's face from her reference photos.")
    parser.add_argument("--references", type=Path, default=face_asset.REFERENCES)
    parser.add_argument("--front", default="front", help="name of the front photo (the face at rest)")
    parser.add_argument("--out", type=Path, default=face_asset.ASSET_DIR)
    parser.add_argument("--work", type=Path, default=ROOT / "data" / "avatar" / "build")
    parser.add_argument("--sheet", action="store_true", help="draw a sheet of test poses after building")
    parser.add_argument("--sheet-only", action="store_true")
    parser.add_argument("--library", action="store_true", help="draw every expression-library entry (no build)")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.library:
        draw_library(args.out, args.work / "shots")
        return 0

    if args.check:
        state = needs()
        for name, present in state.items():
            print(f"{'ok     ' if present else 'MISSING'} {name}")
        print("built face:", "present" if face_asset.available(args.out) else "not built")
        return 0 if all(state.values()) else 1
    if not args.sheet_only:
        from app.avatar.build import build_face

        started = time.perf_counter()
        report = build_face(reference_photos(args.references, args.front), args.out, args.work)
        print(f"built in {time.perf_counter() - started:.0f} s")
        print(json.dumps(report, indent=1))
    if args.sheet or args.sheet_only:
        draw_sheet(args.out, args.work / "shots")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
