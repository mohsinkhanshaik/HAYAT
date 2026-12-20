"""The built face: geometry, expression channels and textures, loaded from data/avatar/hayat.

The asset is made once by scripts/build_avatar.py from the reference photos. Its parts share one set of
expression channels:

* the rig: the skin of the face, the inside of the mouth, the teeth and both eyeballs (ICT-FaceKit topology);
* two photo layers, each a relief of the front photo: the body (neck and shoulders, continued behind the head)
  and the head (hair, ears, the edge of the face). The head layer turns with the head, the neck twists between
  head and shoulders, and both follow the face's own movement where they lie beside it.

Positions are in camera space, centimetres, the camera at the origin looking down -Z, so that drawing the rest
pose through `FaceAsset.clip_matrix` gives back the front photo pixel for pixel.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
ASSET_DIR = ROOT / "data" / "avatar" / "hayat"
REFERENCES = ROOT / "data" / "avatar" / "references"
FILES = ("face.npz", "face.json", "portrait.png", "body.png", "cover.png", "rest_depth.png", "atlas.png", "backdrop.png")
#: The layout of face.npz and face.json this code reads; an older build is rebuilt, not guessed at.
#: 3: the tongue is its own part with four channels; the head layer carries how much each point is hair.
VERSION = 3

#: Parts of the rig, as stored per vertex.
PART_SKIN, PART_SOCKET, PART_TEETH, PART_GUMS, PART_EYE_L, PART_EYE_R, PART_EYE_SOCKET, PART_TONGUE = range(8)


def build_needs() -> dict[str, bool]:
    """What building her face uses and whether each is on this computer (scripts/build_avatar.py --check prints the
    same; the face window says which are missing instead of only naming the command)."""
    from app.avatar import build_fit

    models = ROOT / "data" / "avatar" / "build" / "models"
    return {
        "build environment (MediaPipe)": build_fit.BUILD_PYTHON.is_file(),
        "head model (ICT-FaceKit)": (build_fit.ICT_DIR / "FaceXModel" / "generic_neutral_mesh.obj").is_file(),
        "face landmark model": (models / "face_landmarker.task").is_file(),
        "segmentation model": (models / "selfie_multiclass_256x256.tflite").is_file(),
        "depth model": (models / "depth-anything-v2-small" / "config.json").is_file(),
        "reference photos": REFERENCES.is_dir() and any(REFERENCES.iterdir()),
    }


def available(folder: Path | None = None) -> bool:
    """True when every file of a built face is present and was written by this version of the builder."""
    folder = Path(folder or ASSET_DIR)
    if not all((folder / name).is_file() for name in FILES):
        return False
    try:
        return int(json.loads((folder / "face.json").read_text(encoding="utf-8")).get("version", 1)) == VERSION
    except (OSError, ValueError):
        return False


@dataclass
class FaceAsset:
    folder: Path
    meta: dict
    channel_names: list[str]
    rig: dict = field(repr=False)
    relief: dict = field(repr=False)
    _lid_rims: dict = field(default_factory=dict, init=False, repr=False)
    _aperture_vertices: np.ndarray = field(init=False, repr=False)
    _aperture_breaks: np.ndarray = field(init=False, repr=False)

    @classmethod
    def load(cls, folder: Path | None = None) -> "FaceAsset":
        folder = Path(folder or ASSET_DIR)
        if not available(folder):
            raise FileNotFoundError(
                f"HAYAT's face has not been built in {folder}. Run scripts/build_avatar.py once.")
        meta = json.loads((folder / "face.json").read_text(encoding="utf-8"))
        with np.load(folder / "face.npz") as data:
            rig = {key[4:]: data[key] for key in data.files if key.startswith("rig_")}
            relief = {key[7:]: data[key] for key in data.files if key.startswith("relief_")}
            names = [str(name) for name in data["channel_names"]]
        face = cls(folder, meta, names, rig, relief)
        face._fit_lid_motion()
        face._find_apertures()
        face._fit_hair_relief()
        return face

    def eye_uv(self, side: str) -> tuple[float, float]:
        return tuple(self.project(self.meta[f"eye_centre_{side}"]) / self.size)

    def _find_apertures(self) -> None:
        parts, triangles = self.rig["part"], self.rig["tris"]
        labels = parts[triangles]
        rim = triangles[(labels == PART_SKIN).any(1) & (labels == PART_SOCKET).any(1)]
        lips = np.unique(rim[parts[rim] == PART_SKIN])
        if not len(lips):
            lips = np.array([self.meta["probe"][name] for name in
                             ("lip_upper", "lip_lower", "mouth_corner_a", "mouth_corner_b")])
        eyes = []
        for side, part in (("L", PART_EYE_L), ("R", PART_EYE_R)):
            if side in self._lid_rims:
                eyes.append(np.unique(np.concatenate(self._lid_rims[side])))
            else:
                globe = np.flatnonzero(parts == part)
                eyes.append(globe if len(globe) else np.array(
                    [self.meta["probe"][f"lid_{edge}_{side}"] for edge in ("upper", "lower")]))
        lower_lids = [self._lid_rims.get(side, (None, eye))[1] for side, eye in zip(("L", "R"), eyes, strict=True)]
        paths = (lips, *eyes, *lower_lids)
        self._aperture_vertices = np.concatenate(paths)
        self._aperture_breaks = np.cumsum([len(rim) for rim in paths[:-1]])

    def aperture_projection(self, weights: np.ndarray, rotation: np.ndarray, shift) -> tuple[np.ndarray, np.ndarray]:
        """Project animated openings and the lower lid contours into the portrait camera."""
        poses = self.rig_points(weights, self._aperture_vertices)
        pivot = np.asarray(self.meta["pivot"], dtype=np.float32)
        uv = self.project((poses - pivot) @ rotation.T + pivot + shift) / self.size
        rings = np.split(uv, self._aperture_breaks)
        bounds = np.array([np.r_[ring.min(0), ring.max(0)] for ring in rings[:3]], dtype=np.float32)
        curves = []
        for rim, box in zip(rings[3:], bounds[1:], strict=True):
            x, y = rim[np.argsort(rim[:, 0])].T
            curves.append(np.interp(np.linspace(box[0], box[2], 3), x, y))
        return bounds, np.array(curves, dtype=np.float32)

    def _fit_hair_relief(self) -> None:
        """Give the photo-based hair a continuous depth surface for oblique views.

        Small fluctuations in the depth estimate can fold neighboring strips over
        each other. Fit the hair envelope from confident hair samples, then move
        points along their original camera rays to retain the frontal registration.
        """
        mesh = self.relief
        hair = mesh.get("hair")
        if hair is None:
            return
        head = mesh["layer"] == 1
        samples = head & (hair > 0.18)
        if np.count_nonzero(samples) < 32:
            return
        u, v = (mesh["uv"][head] * 2 - 1).T
        u2, v2 = u * u, v * v
        surface = np.column_stack((np.ones_like(u), u, v, u2, u * v, v2, u2 * v, u * v2,
                                   u2 * v2, u2 * u2, v2 * v2))
        z = mesh["pos"][head, 2]
        fit_z = z[samples[head]]
        coeff = np.linalg.lstsq(surface[samples[head]], fit_z, rcond=None)[0]
        base = float(np.median(fit_z))
        depth = base + np.clip(surface @ coeff - base, -9.5, 4.0) * 0.58
        strength = np.clip(hair[head] / 0.23, 0, 1)
        # Extend the continuous surface through the fringe, where the hair
        # segmentation drops out around translucent individual strands.
        x0, y0, x1, y1 = self.meta.get("face_box", (0.25, 0.15, 0.75, 0.85))
        x = (u + 1 - x0 - x1) / (x1 - x0)
        y = (v + 1 - y0 - y1) / (y1 - y0)
        oval = np.hypot(x, y)
        fringe = np.clip((oval - 1.24) / 0.50, 0, 1)
        strength = np.maximum(strength, fringe * 0.78)
        # The fringe across the forehead and eyelids was registered against
        # the skin mesh. Keep most of that depth as it crosses the face.
        strength *= 0.40 + 0.60 * np.clip((oval - 0.86) / 0.50, 0, 1)
        strength = strength * strength * (3 - 2 * strength)
        corrected = z + (depth - z) * strength
        mesh["pos"][head, :2] *= (corrected / z)[:, None]
        mesh["pos"][head, 2] = corrected

    def _fit_lid_motion(self) -> None:
        # The stock ICT blink follows the original eye socket. The photo fit
        # changes the lid curve and moves the globe. Use the fitted skin/socket
        # seam to close each eyelid in place, including on existing v3 assets.
        positions = self.rig["pos"]
        parts = self.rig["part"]
        tris = self.rig["tris"]
        skin, socket = parts == PART_SKIN, parts == PART_EYE_SOCKET
        mixed = tris[skin[tris].any(axis=1) & socket[tris].any(axis=1)]
        rim = np.unique(mixed[skin[mixed]])
        rim = rim[np.unique(positions[rim], axis=0, return_index=True)[1]]
        x, y = self.project(positions).T
        px_per_cm = self.meta["pixels_per_cm"]
        for side in ("L", "R"):
            cx, cy = self.project(self.meta[f"eye_centre_{side}"])
            indices = rim[np.abs(x[rim] - cx) < 2.5 * px_per_cm]
            if len(indices) < 8:
                continue
            indices = indices[np.argsort(x[indices])]
            rx, ry = x[indices], y[indices]
            corners = indices[[0, -1]]
            axis = np.interp(rx, x[corners], y[corners])
            upper, lower = indices[ry < axis], indices[ry > axis]
            if min(len(upper), len(lower)) < 3:
                continue
            upper = np.r_[corners[0], upper, corners[1]]
            lower = np.r_[corners[0], lower, corners[1]]
            self._lid_rims[side] = (upper, lower)
            top = np.interp(x, x[upper], y[upper])
            bottom = np.interp(x, x[lower], y[lower])
            aperture = np.maximum(0, bottom - top)
            # The upper eyelid does most of the travel. Make a continuous
            # displacement field above, between, and below the two margins.
            upper_move, lower_move = .82 * aperture, -.18 * aperture
            across = np.clip((y - top) / np.maximum(1., aperture), 0, 1)
            move = np.where(y < top, upper_move * np.clip(1 + (y - top) / (1.1 * px_per_cm), 0, 1),
                            np.where(y > bottom, lower_move * np.clip(1 - (y - bottom) / (.7 * px_per_cm), 0, 1),
                                     upper_move - aperture * across))
            influence = (np.clip(aperture / (.4 * px_per_cm), 0, 1)
                         * np.clip((1.28 * px_per_cm - abs(y - cy)) / (.36 * px_per_cm), 0, 1)
                         * (skin | socket))
            blink = self.rig["delta"][self.channel(f"eyeBlink_{side}")]
            blink[:, 0] *= 1 - .8 * influence
            blink[:, 1] = blink[:, 1] * (1 - influence) + move * influence * positions[:, 2] / self.meta["focal"]
            # Bring the moving surface in front of the shifted globe. Fade
            # depth at the rim corners and outside the lid skin.
            blink[:, 2] += .76 * influence * np.exp(-((y - top - .55 * aperture) / (.64 * px_per_cm)) ** 2)

    def lid_aperture_pixels(self, weights: np.ndarray, side: str) -> float:
        """Median positive opening across the middle half of the lid rim, before head motion."""
        upper, lower = self._lid_rims[side]
        left, right = self.project(self.rig["pos"][upper[[0, -1]]])[:, 0]
        sample = np.linspace(left + .25 * (right - left), right - .25 * (right - left), 21)

        def edge(indices):
            fitted = self.project(self.rig_points(weights, indices))
            fitted = fitted[np.argsort(fitted[:, 0])]
            return np.interp(sample, fitted[:, 0], fitted[:, 1])

        return float(np.median(np.maximum(0, edge(lower) - edge(upper))))

    # ------------------------------------------------------------------ sizes and lookups

    @property
    def size(self) -> tuple[int, int]:
        return int(self.meta["width"]), int(self.meta["height"])

    @property
    def channel_count(self) -> int:
        return len(self.channel_names)

    def channel(self, name: str) -> int:
        return self.channel_names.index(name)

    @property
    def vertex_count(self) -> int:
        return len(self.rig["pos"]) + len(self.relief["pos"])

    def clip_matrix(self) -> np.ndarray:
        """Camera space to clip space for the portrait's own camera."""
        width, height = self.size
        focal, near, far = self.meta["focal"], self.meta["near"], self.meta["far"]
        matrix = np.zeros((4, 4), np.float32)
        matrix[0, 0], matrix[1, 1] = 2 * focal / width, 2 * focal / height
        matrix[2, 2], matrix[2, 3] = -(far + near) / (far - near), -2 * far * near / (far - near)
        matrix[3, 2] = -1
        return matrix

    def project(self, points: np.ndarray) -> np.ndarray:
        """Camera-space points to portrait pixels (x right, y down)."""
        width, height = self.size
        focal = self.meta["focal"]
        points = np.asarray(points, dtype=np.float64)
        return np.stack([width / 2 + focal * points[..., 0] / -points[..., 2],
                         height / 2 - focal * points[..., 1] / -points[..., 2]], axis=-1)

    # ------------------------------------------------------------------ evaluating a pose without drawing it

    def rig_points(self, weights: np.ndarray, indices) -> np.ndarray:
        """Where some rig vertices are for these channel weights (no head movement)."""
        indices = np.atleast_1d(np.asarray(indices))
        weights = np.asarray(weights, dtype=np.float32)
        active = np.nonzero(weights)[0]
        points = self.rig["pos"][indices].astype(np.float32).copy()
        for channel in active:
            points += weights[channel] * self.rig["delta"][channel, indices].astype(np.float32)
        return points

    def lip_gap(self, weights: np.ndarray) -> float:
        """Distance between the middle of the upper and lower lip edge, in centimetres."""
        probe = self.meta["probe"]
        upper, lower = self.rig_points(weights, [probe["lip_upper"], probe["lip_lower"]])
        return float(np.linalg.norm(upper - lower))

    def lid_gap(self, weights: np.ndarray, side: str = "L") -> float:
        """Distance between the middle of the upper and lower eyelid edge, in centimetres."""
        probe = self.meta["probe"]
        upper, lower = self.rig_points(weights, [probe[f"lid_upper_{side}"], probe[f"lid_lower_{side}"]])
        return float(np.linalg.norm(upper - lower))

    def mouth_width(self, weights: np.ndarray) -> float:
        probe = self.meta["probe"]
        a, b = self.rig_points(weights, [probe["mouth_corner_a"], probe["mouth_corner_b"]])
        return float(np.linalg.norm(a - b))
