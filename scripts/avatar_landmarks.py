"""Step 1 of building HAYAT's face: find the facial features in the reference portrait.

Runs in the separate build environment (data/tools/avatar-build), because MediaPipe brings its own OpenCV and must
not be installed beside HAYAT's packages. scripts/build_avatar.py starts it; it can also be run by hand:

    data/tools/avatar-build/Scripts/python.exe scripts/avatar_landmarks.py photo.png out-folder [models-folder]

Writes landmarks.json (478 face points, the expression MediaPipe reads in the photo, the head pose) and one
confidence image per region (hair, face skin, body skin, clothes, background) next to it. Nothing leaves the computer.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REGIONS = ("background", "hair", "body_skin", "face_skin", "clothes", "others")


def main(image_path: str, out_dir: str, model_dir: str | None = None) -> int:
    import mediapipe as mp
    import numpy as np
    from mediapipe.tasks import python as tasks
    from mediapipe.tasks.python import vision
    from PIL import Image

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    models = Path(model_dir) if model_dir else out / "models"
    picture = Image.open(image_path).convert("RGB")
    pixels = np.ascontiguousarray(np.asarray(picture))
    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=pixels)

    landmarker = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
        base_options=tasks.BaseOptions(model_asset_path=str(models / "face_landmarker.task")),
        output_face_blendshapes=True, output_facial_transformation_matrixes=True, num_faces=1))
    found = landmarker.detect(image)
    if not found.face_landmarks:
        print("No face was found in the reference picture.", file=sys.stderr)
        return 2
    points = [[p.x, p.y, p.z] for p in found.face_landmarks[0]]
    expression = {c.category_name: float(c.score) for c in found.face_blendshapes[0]}
    pose = np.asarray(found.facial_transformation_matrixes[0]).tolist()

    segmenter = vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
        base_options=tasks.BaseOptions(model_asset_path=str(models / "selfie_multiclass_256x256.tflite")),
        output_confidence_masks=True, output_category_mask=False))
    masks = segmenter.segment(image).confidence_masks
    for name, mask in zip(REGIONS, masks, strict=False):
        values = np.clip(np.squeeze(mask.numpy_view()) * 255.0, 0, 255).astype(np.uint8)
        Image.fromarray(values).save(out / f"region_{name}.png")

    (out / "landmarks.json").write_text(json.dumps({
        "image": Path(image_path).name, "width": picture.width, "height": picture.height,
        "points": points, "expression": expression, "pose": pose,
        "source": "MediaPipe FaceLandmarker (Apache-2.0), 478 points; x and y are fractions of the picture"}),
        encoding="utf-8")
    print(f"{len(points)} points, {len(expression)} expression readings, {len(masks)} regions")
    return 0


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(64)
    sys.exit(main(*sys.argv[1:]))
