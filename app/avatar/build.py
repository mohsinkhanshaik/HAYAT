"""Building HAYAT's face from her reference photos (run by scripts/build_avatar.py).

What comes out is a rigged 3D face that, at rest, is the front photo itself, and that can open its mouth, blink,
look around, raise its brows, smile and turn its head:

1. fit      ICT-FaceKit's head to all the photos at once: one head shape, a camera pose for each photo
            (build_fit.fit_views). The three-quarter and profile photos say how far the nose, lips and chin stand
            out, which the front photo alone cannot;
2. refine   slide the surface, in the front photo's picture plane, until the model's features sit on the
            photo's; the edges of the eyelids are matched edge to edge and the line where the lips meet to the
            dark line between the photographed lips;
3. place    the eyeballs on the photographed irises, the teeth behind the lips;
4. texture  the front photo is the texture wherever it shows the surface; what it does not show (the sides of
            the nose and cheeks, under the chin) comes from the other photos, matched in colour; what none of them
            shows (the fold of the eyelids, the inside of the lips, the rest of the eyeballs) is filled in from
            its surroundings;
5. layers   the head (hair, ears, the edge of the face) and the body (neck, shoulders) as two reliefs of the
            front photo from an estimated depth. The head layer turns with the head; the neck twists between head
            and shoulders; behind the head the body layer is continued, so nothing stretches where hair moves over
            the shoulders. The face's own movement is handed on to both layers where they lie on or beside the face;
6. export   data/avatar/hayat (asset.py reads it).

Every step is measured and the numbers are written to face.json under "build".
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.avatar import build_fit as bf
from app.avatar.asset import (PART_EYE_L, PART_EYE_R, PART_EYE_SOCKET, PART_GUMS, PART_SKIN, PART_SOCKET, PART_TEETH,
                              PART_TONGUE, VERSION)

#: Longest side of each photo while it is measured, and of the front photo as the face's texture.
ANALYSIS_LONG, TEXTURE_LONG = 1600, 2048
#: Side of the face's square in the texture atlas; the atlas is two of these wide.
TILE = 2048
RELIEF_STEP = 8
REGIONS = ("background", "hair", "body_skin", "face_skin", "clothes", "others")
#: The build was tuned on a portrait 1312 pixels wide; lengths in pixels below are for that width.
TUNED_WIDTH = 1312.0


def guided_filter(guide, src, radius, eps):
    """He et al.'s guided filter with box filters: `src` comes out following the edges of `guide`."""
    import cv2

    k = (2 * radius + 1, 2 * radius + 1)
    mean_g, mean_s = cv2.blur(guide, k), cv2.blur(src, k)
    var_g = cv2.blur(guide * guide, k) - mean_g * mean_g
    cov = cv2.blur(guide * src, k) - mean_g * mean_s
    a = cov / (var_g + eps)
    b = mean_s - a * mean_g
    return cv2.blur(a, k) * guide + cv2.blur(b, k)


def fill_from(values, known, sigmas=(3, 6, 14, 30, 70, 160, 400)):
    """`values` continued into the places where `known` is 0: nearest surroundings first, then wider and wider.

    Each pass is a normalised blur of the known values. A wide blur is worked out on a smaller copy of the picture
    (it has no fine detail to lose), which keeps a 2,048-pixel texture to seconds instead of minutes.
    """
    import cv2

    values = values.astype(np.float32)
    known = known.astype(np.float32)
    weighted = values * (known[..., None] if values.ndim == 3 else known)
    out = weighted.copy()
    done = known > 0.5
    height, width = known.shape
    for sigma in sigmas:
        if done.all():
            break
        factor = max(1, int(sigma // 3))
        if factor > 1:
            size = (max(width // factor, 2), max(height // factor, 2))
            num = cv2.GaussianBlur(cv2.resize(weighted, size, interpolation=cv2.INTER_AREA), (0, 0), sigma / factor)
            den = cv2.GaussianBlur(cv2.resize(known, size, interpolation=cv2.INTER_AREA), (0, 0), sigma / factor)
            num = cv2.resize(num, (width, height), interpolation=cv2.INTER_LINEAR)
            den = cv2.resize(den, (width, height), interpolation=cv2.INTER_LINEAR)
        else:
            num, den = cv2.GaussianBlur(weighted, (0, 0), sigma), cv2.GaussianBlur(known, (0, 0), sigma)
        reach = (den > 0.02) & ~done
        if reach.any():
            share = den[reach]
            out[reach] = num[reach] / (share[:, None] if values.ndim == 3 else share)
            done |= reach
    if not done.all():
        out[~done] = values[known > 0.5].mean(0) if (known > 0.5).any() else 0
    return out


def smoothstep(x, lo, hi):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


@dataclass
class View:
    """One reference photo, measured."""

    name: str
    photo: np.ndarray           # BGR, at the size it is measured at
    L: np.ndarray               # (478, 2) MediaPipe's points, pixels
    reading: dict               # MediaPipe's reading of the expression
    hint: np.ndarray            # MediaPipe's idea of how the head is turned (3x3)
    region: dict                # hair, face skin, body skin, clothes, background: 0..1 maps
    camera: bf.Camera
    folder: Path
    source: Path
    fit: bf.Fit | None = None

    @property
    def size(self) -> tuple[int, int]:
        return self.camera.width, self.camera.height


class FaceBuilder:
    def __init__(self, references: list[Path], out: Path, work: Path, log=print) -> None:
        self.sources = [Path(p) for p in references]
        if not self.sources:
            raise ValueError("No reference photo was given.")
        self.out, self.work, self.log = Path(out), Path(work), log
        self.models = self.work / "models"
        self.report: dict = {}

    # ================================================================== 0. what the build starts from

    def px(self, length: float) -> int:
        """A length tuned on the 1312-pixel portrait, in this photo's pixels."""
        return max(1, int(round(length * self.u)))

    def odd(self, length: float) -> int:
        return self.px(length) | 1

    def ellipse(self, length: float):
        import cv2

        return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (self.odd(length), self.odd(length)))

    def prepare(self) -> None:
        self.work.mkdir(parents=True, exist_ok=True)
        self.out.mkdir(parents=True, exist_ok=True)
        self.views = [self._load_view(source) for source in self.sources]
        hero = self.views[0]
        self.W, self.H = hero.size
        self.u = self.W / TUNED_WIDTH
        self.photo, self.L, self.region, self.camera = hero.photo, hero.L, hero.region, hero.camera
        self.depth = self._depth(hero)
        self.head = bf.load_ict(bf.ICT_DIR, self.work / "ict.npz")
        self.tracer = bf.Tracer()
        self.corr_tri, self.corr_bary = bf.surface_correspondences(self.head, self.tracer, self.work, self.models)
        self.drawn = (self.head.tris < bf.USED_END).all(1)
        self.drawn_tris = self.head.tris[self.drawn]
        self.drawn_poly = self.head.tri_poly[self.drawn]
        self._adjacency()
        jaw = np.linalg.norm(self.head.expr[self.head.expr_names.index("jawOpen")], axis=1)
        self.jaw_share = jaw / jaw[:bf.FACE[1]].max()
        self.mouth, self.lip_target, apart = bf.lip_line(self.photo, self.L, reach=7.0 * self.u)
        self.report["lips_apart_px"] = round(apart, 1)
        if apart > 0.09 * self.mouth[3]:
            raise ValueError(
                f"The lips are parted in {hero.source.name} ({apart:.0f} px). The front photo is the face at rest: "
                "use one with a relaxed, closed mouth.")
        self.log(f"front photo {hero.source.name} measured at {self.W}x{self.H}; {len(self.views) - 1} more photo(s): "
                 f"{', '.join(v.name for v in self.views[1:]) or 'none'}")

    def _load_view(self, source: Path) -> View:
        import cv2
        from PIL import Image

        if not source.is_file():
            raise FileNotFoundError(f"No reference photo at {source}")
        folder = self.work / "views" / source.stem
        folder.mkdir(parents=True, exist_ok=True)
        stamp = {"source": source.name, "bytes": source.stat().st_size, "long": ANALYSIS_LONG}
        stamp_file = folder / "source.json"
        fresh = (stamp_file.is_file() and (folder / "landmarks.json").is_file()
                 and json.loads(stamp_file.read_text(encoding="utf-8")) == stamp)
        if not fresh:
            image = Image.open(source).convert("RGB")
            scale = min(1.0, ANALYSIS_LONG / max(image.size))
            image.resize((round(image.width * scale), round(image.height * scale)), Image.Resampling.LANCZOS).save(
                folder / "photo.png")
            (folder / "depth.npy").unlink(missing_ok=True)
            bf.find_landmarks(folder / "photo.png", folder, self.models)
            stamp_file.write_text(json.dumps(stamp), encoding="utf-8")
        found = json.loads((folder / "landmarks.json").read_text(encoding="utf-8"))
        width, height = int(found["width"]), int(found["height"])
        photo = cv2.imread(str(folder / "photo.png"))[:height, :width]
        region = {}
        for name in REGIONS:
            mask = cv2.imread(str(folder / f"region_{name}.png"), cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255
            region[name] = mask if mask.shape == (height, width) else cv2.resize(mask, (width, height))
        return View(source.stem, photo, np.array(found["points"])[:, :2] * [width, height], found["expression"],
                    np.array(found["pose"])[:3, :3], region, bf.Camera(width, height, 4.0 * height), folder, source)

    def _depth(self, view: View) -> np.ndarray:
        cache = view.folder / "depth.npy"
        if cache.is_file():
            return np.load(cache)
        import torch
        from PIL import Image
        from transformers import AutoImageProcessor, AutoModelForDepthEstimation

        root = self.models / "depth-anything-v2-small"
        if not (root / "config.json").is_file():
            raise FileNotFoundError(f"The depth model is not in {root}: Depth-Anything-V2-Small-hf "
                                    "(docs/avatar-2026-11-14.md, 'Setting it up on another computer').")
        # Files on this computer only: nothing is fetched while building.
        processor = AutoImageProcessor.from_pretrained(str(root), local_files_only=True)
        model = AutoModelForDepthEstimation.from_pretrained(str(root), local_files_only=True).eval()
        image = Image.open(view.folder / "photo.png").convert("RGB")
        with torch.no_grad():
            predicted = model(**processor(images=image, return_tensors="pt")).predicted_depth
        depth = torch.nn.functional.interpolate(predicted[None], size=(image.height, image.width), mode="bicubic",
                                                align_corners=False)[0, 0].numpy().astype(np.float32)
        np.save(cache, depth)
        return depth

    def _adjacency(self) -> None:
        from scipy import sparse

        tris, count = self.drawn_tris, len(self.head.neutral)
        a = np.concatenate([tris[:, 0], tris[:, 1], tris[:, 2]])
        b = np.concatenate([tris[:, 1], tris[:, 2], tris[:, 0]])
        self.edges = np.stack([np.concatenate([a, b]), np.concatenate([b, a])], axis=1)
        matrix = sparse.coo_matrix((np.ones(len(self.edges)), (self.edges[:, 0], self.edges[:, 1])), shape=(count, count)).tocsr()
        matrix.data[:] = 1.0
        self.ring = matrix + sparse.identity(count, format="csr")
        self.ring_size = np.asarray(self.ring.sum(1)).ravel()

    # ================================================================== helpers on the current surface

    def ids(self, tris=None, cam=None, camera=None) -> np.ndarray:
        camera = camera or self.camera
        return self.tracer.ids(self.cam if cam is None else cam, self.drawn_tris if tris is None else tris,
                               camera.clip_matrix(), (camera.width, camera.height))

    def _scan(self, ids, frame, classify, samples=160, reach=46):
        """Along a frame's line: the upper and lower edge of an opening in the drawn model, as offsets along its normal.

        `classify(triangle numbers)` gives 1 for skin above the opening, 2 for skin below it, 0 for what shows
        through it. NaN where the model shows no opening at that place. `touch` is where the skin above meets the
        skin below (or the middle of the gap between them).
        """
        a, axis, normal, length = frame
        reach = self.px(reach)
        offsets = np.arange(-reach, reach + 1)
        upper, lower = np.full(samples, np.nan), np.full(samples, np.nan)
        touch = np.full(samples, np.nan)
        for i, s in enumerate(np.linspace(0, 1, samples)):
            line = a + axis * s * length + normal[None, :] * offsets[:, None]
            xi = np.clip(np.round(line[:, 0]).astype(int), 0, self.W - 1)
            yi = np.clip(np.round(line[:, 1]).astype(int), 0, self.H - 1)
            number = ids[yi, xi, 0].astype(int)
            kind = np.where(number >= 0, classify(np.clip(number, 0, None)), -1)
            below = np.nonzero(kind == 2)[0]
            inside = np.nonzero(kind == 0)[0]
            if len(inside):
                centre = inside[np.abs(offsets[inside]).argmin()]      # the run of "inside" pixels nearest the line
                j0 = j1 = centre
                while j0 - 1 >= 0 and kind[j0 - 1] == 0:
                    j0 -= 1
                while j1 + 1 < len(kind) and kind[j1 + 1] == 0:
                    j1 += 1
                upper[i], lower[i] = offsets[j0] - 0.5, offsets[j1] + 0.5
            if len(below):
                above = np.nonzero(kind[:below[0]] == 1)[0]
                if len(above):
                    touch[i] = (offsets[above[-1]] + offsets[below[0]]) / 2
        return upper, lower, touch

    def _lip_class(self, number):
        tris = self.drawn_tris[number]
        skin = (self.drawn_poly[number] <= bf.FACE_LAST_POLYGON)
        lower = self.jaw_share[tris].mean(-1) > 0.3
        return np.where(skin, np.where(lower, 2, 1), 0)

    def _eye_class(self, number):
        tris = self.drawn_tris[number]
        ball = (tris[..., 0] >= bf.EYE_L[0]) & (tris[..., 0] < bf.EYE_R[1])
        return np.where(ball, 0, 1)

    def _warp(self, source, shift, smoothing, moving=None) -> None:
        """Slide the surface in the picture plane: `source` pixels move by `shift`, smoothly in between."""
        from scipy.interpolate import RBFInterpolator

        warp = RBFInterpolator(source, shift, kernel="thin_plate_spline", smoothing=smoothing)
        p = self.camera.project(self.cam)
        moved = p.copy()
        pick = np.ones(len(p), bool) if moving is None else moving
        moved[pick] = p[pick] + warp(p[pick])
        self.cam = self.camera.unproject(moved, self.cam[:, 2])

    # ================================================================== 1. fit

    def fit(self) -> None:
        from scipy.spatial.transform import Rotation

        head = self.head
        leave_out = set(bf.INNER_LIPS) | set(range(468, 478))
        use = np.array([i for i in range(478) if i not in leave_out and self.corr_tri[i] >= 0])
        weights = np.ones(478)
        weights[bf.FACE_OVAL] = 0.25
        weights[bf.OUTER_LIPS] = 1.5
        weights[bf.EYES] = 1.5
        self.alpha, fits = bf.fit_views(
            head, [v.camera for v in self.views], [v.L[use] for v in self.views], self.corr_tri[use],
            self.corr_bary[use], weights[use], [v.hint for v in self.views], log=self.log)
        for view, fit in zip(self.views, fits, strict=True):
            view.fit = fit
        self._set_fit(fits[0])
        self.fit_result = fits[0]
        turned = {}
        for view in self.views:
            pitch, yaw, roll = Rotation.from_rotvec(view.fit.rvec).as_euler("xyz", degrees=True)
            turned[view.name] = {"yaw": round(float(yaw), 1), "pitch": round(float(pitch), 1), "roll": round(float(roll), 1),
                                 "miss_px": round(view.fit.error_px, 2), "points": view.fit.used}
        self.report["photos"] = turned
        self.report["fit_error_px"] = round(fits[0].error_px, 2)
        strongest = sorted(((n, float(b)) for n, b in zip(head.expr_names, fits[0].beta, strict=True) if b > 0.05),
                           key=lambda item: -item[1])[:6]
        self.log("fit: head turned (degrees) " + ", ".join(f"{k} yaw {v['yaw']}" for k, v in turned.items()))
        self.log("fit: expression read in the front photo:", {n: round(b, 2) for n, b in strongest} or "none")

    def _set_fit(self, fit: bf.Fit) -> None:
        from scipy.spatial.transform import Rotation

        head = self.head
        self.rot = Rotation.from_rotvec(fit.rvec).as_matrix()
        self.shape = head.neutral + np.tensordot(fit.alpha, head.ident[:len(fit.alpha)], 1) + np.tensordot(fit.beta, head.expr, 1)
        self.cam = self.shape @ self.rot.T + fit.t
        self.translation = fit.t
        self.delta = np.einsum("kvj,ij->kvi", head.expr, self.rot)      # expressions' movement in camera space

    # ================================================================== 2. refine in the picture plane

    def refine(self) -> None:
        from scipy.spatial import cKDTree

        head, L, camera = self.head, self.L, self.camera
        leave_out = (set(bf.INNER_LIPS) | set(bf.EYES) | set(bf.FACE_OVAL) | set(range(468, 478)))
        keep = np.array([i for i in range(468) if i not in leave_out and self.corr_tri[i] >= 0])
        self.anchor_tri, self.anchor_bary = self.corr_tri[keep], self.corr_bary[keep]

        def anchors():
            return camera.project(bf.at_surface(self.cam, head.tris, self.anchor_tri, self.anchor_bary))

        src = anchors()
        self._warp(src, L[keep] - src, smoothing=30.0 * self.u ** 2)
        miss = np.linalg.norm(anchors() - L[keep], axis=1)
        self.log(f"refine: {len(keep)} landmarks within {miss.mean():.2f} px (worst {miss.max():.2f})")
        self.report["landmark_error_px"] = round(float(miss.mean()), 2)

        skin = np.zeros(len(self.cam), bool)
        for lo, hi in (bf.FACE, bf.HEADNECK, bf.MOUTH_SOCKET, bf.EYE_SOCKET_L, bf.EYE_SOCKET_R):
            skin[lo:hi] = True
        self.eyes = self._eye_frames()
        left_over = [0.0]
        for round_number in range(4):
            source, target, left_over = self._edge_pairs(self.ids())
            if not len(source):
                break
            self.log(f"refine: lid edges and lip line off by {np.mean(left_over):.2f} px (worst {np.max(left_over):.1f}) "
                     f"before pass {round_number + 1}")
            if np.max(left_over) < 0.8:
                break
            fixed = anchors()
            fixed = fixed[cKDTree(source).query(fixed)[0] > 22 * self.u]
            self._warp(np.vstack([source, fixed]), np.vstack([target - source, np.zeros_like(fixed)]), smoothing=0.5,
                       moving=skin)
        _source, _target, left_over = self._edge_pairs(self.ids())
        self.report["edge_error_px"] = round(float(np.mean(left_over)), 2)
        self.report["edge_error_worst_px"] = round(float(np.max(left_over)), 1)
        self.log(f"refine: lid edges and lip line within {np.mean(left_over):.2f} px (worst {np.max(left_over):.1f})")

    def _edge_pairs(self, ids):
        """Where the model's lid edges and lip line are, and where the photo has them."""
        source, target, left_over = [], [], []
        for frame, up_p, low_p in self.eyes.values():
            a, axis, normal, length = frame
            up_m, low_m, _touch = self._scan(ids, frame, self._eye_class)
            grid = np.linspace(0, 1, len(up_p))
            for i in range(2, len(grid) - 2, 2):
                if np.isnan(up_m[i]):
                    continue
                base = a + axis * grid[i] * length
                source += [base + normal * up_m[i], base + normal * low_m[i]]
                target += [base + normal * up_p[i], base + normal * low_p[i]]
                left_over += [abs(up_m[i] - up_p[i]), abs(low_m[i] - low_p[i])]
        a, axis, normal, length = self.mouth
        _up, _low, touch = self._scan(ids, self.mouth, self._lip_class)
        grid = np.linspace(0, 1, len(touch))
        for i in range(2, len(grid) - 2, 2):
            if np.isnan(touch[i]) or not 0.06 < grid[i] < 0.94:
                continue
            base = a + axis * grid[i] * length
            source.append(base + normal * touch[i])
            target.append(base + normal * self.lip_target[i])
            left_over.append(abs(touch[i] - self.lip_target[i]))
        return np.array(source), np.array(target), left_over

    def _eye_frames(self) -> dict:
        """For each eye: the corner-to-corner line and MediaPipe's lid edges as offsets from it."""
        frames = {}
        p = self.camera.project(self.cam)
        for name, rng in (("L", bf.EYE_L), ("R", bf.EYE_R)):
            centre = p[rng[0]:rng[1]].mean(0)
            sets = ((bf.EYE_A_UP, bf.EYE_A_LOW), (bf.EYE_B_UP, bf.EYE_B_LOW))
            up_idx, low_idx = min(sets, key=lambda s: np.linalg.norm(self.L[s[0]].mean(0) - centre))
            a, b = self.L[up_idx[0]], self.L[up_idx[-1]]
            if a[0] > b[0]:
                a, b = b, a
            length = float(np.linalg.norm(b - a))
            axis = (b - a) / length
            normal = np.array([-axis[1], axis[0]])
            if normal[1] < 0:
                normal = -normal
            upper = bf.polyline_offsets(self.L[up_idx], a, axis, normal, length)
            lower = bf.polyline_offsets(self.L[low_idx], a, axis, normal, length)
            upper[0] = lower[0] = upper[-1] = lower[-1] = 0.0
            frames[name] = ((a, axis, normal, length), upper, lower)
        return frames

    # ================================================================== 3. eyes and teeth

    def place(self) -> None:
        camera, cam, L = self.camera, self.cam, self.L
        self.eye_centre = {}
        for name, rng, iris in (("L", bf.EYE_L, bf.IRIS_L), ("R", bf.EYE_R, bf.IRIS_R)):
            ball = slice(*rng)
            iris_px = camera.project(cam[iris[0]:iris[1]]).mean(0)
            points = min(bf.IRIS_POINTS, key=lambda s: np.linalg.norm(L[s[0]] - iris_px))
            z = np.array([cam[iris[0]:iris[1], 2].mean()])
            shift = camera.unproject(L[points[0]][None], z)[0] - camera.unproject(iris_px[None], z)[0]
            cam[ball] += [shift[0], shift[1], 0.0]
            self.eye_centre[name] = cam[rng[0]:iris[0]].mean(0)
            self.log(f"eye {name}: moved {np.linalg.norm(L[points[0]] - iris_px):.1f} px onto the photographed iris")

        # Points just inside each lip, either side of the line where the lips meet: the probes that later say how
        # far the lips are apart, and what the teeth must stay behind.
        a, axis, normal, length = self.mouth
        ids = self.ids()
        _up, _low, touch = self._scan(ids, self.mouth, self._lip_class)
        grid = np.linspace(0, 1, len(touch))
        inset = 3.0 * self.u
        tri, bary, upper = [], [], []
        for i in np.nonzero(~np.isnan(touch) & (grid > 0.1) & (grid < 0.9))[0][::3]:
            for sign in (-1, 1):
                at = a + axis * grid[i] * length + normal * (touch[i] + sign * inset)
                xi, yi = int(round(at[0])), int(round(at[1]))
                number = int(ids[yi, xi, 0])
                if number < 0 or self._lip_class(np.array([number]))[0] != (1 if sign < 0 else 2):
                    continue
                tri.append(np.nonzero(self.drawn)[0][number])
                bary.append([ids[yi, xi, 1], ids[yi, xi, 2], 1 - ids[yi, xi, 1] - ids[yi, xi, 2]])
                upper.append(sign < 0)
        if not tri or all(upper) or not any(upper):
            raise RuntimeError("The model's lips could not be found on the photographed mouth; the fit has gone wrong.")
        self.lip_tri, self.lip_bary, self.lip_is_upper = np.array(tri), np.array(bary), np.array(upper)

        teeth = np.arange(*bf.TEETH)
        upper_teeth = teeth[self.jaw_share[teeth] < 0.2 * self.jaw_share[teeth].max()]
        solid = np.zeros(len(cam), bool)
        solid[bf.GUMS[0]:bf.TEETH[1]] = True
        lips = bf.at_surface(cam, self.head.tris, self.lip_tri, self.lip_bary)
        clearance = float(lips[:, 2].min() - cam[upper_teeth, 2].max())
        if clearance < 0.25:
            cam[solid, 2] -= 0.25 - clearance
        self.report["teeth_behind_lips_cm"] = round(max(clearance, 0.25), 2)
        self.log(f"teeth: {max(clearance, 0.25):.2f} cm behind the lips")

    # ================================================================== 4. channels

    def make_channels(self) -> None:
        head = self.head
        self.channel_names = [n for n in head.expr_names if not n.startswith(("PupilDilate", "cheekRaiser"))]
        self.channels = np.stack([self.delta[head.expr_names.index(n)] for n in self.channel_names])

        def gap(weights: dict) -> float:
            moved = self.cam + sum(w * self.channels[self.channel_names.index(n)] for n, w in weights.items())
            lips = bf.at_surface(moved, head.tris, self.lip_tri, self.lip_bary)
            return float(np.linalg.norm(lips[self.lip_is_upper].mean(0) - lips[~self.lip_is_upper].mean(0)))

        rest, opened = gap({}), gap({"jawOpen": 1.0})
        self.report["lip_gap_cm"] = {"rest": round(rest, 2), "jaw_open": round(opened, 2)}
        self._tongue_channels()
        self._eye_rotation()
        self.log(f"channels: {len(self.channel_names)}; the lip probes are {rest:.2f} cm apart at rest and "
                 f"{opened:.2f} cm with the jaw open")

    def _tongue_channels(self) -> None:
        """Four tongue channels: out, up (tip curls to the palate), left, right.

        ICT-FaceKit draws gums and tongue as one mesh and has no tongue expressions. The tongue is the part of it that
        moves with the jaw and lies away from the lower teeth (measured: 367 points more than 6 mm from them, a 6 cm
        wide body ending just behind the lower incisors). Each channel bends it like a chain from root to tip in the
        head's own frame: the further along, the more it moves, so the root stays where the floor of the mouth holds it.
        """
        from scipy.spatial import cKDTree

        lo, hi = bf.GUMS
        points = self.shape[lo:hi]
        teeth = np.arange(*bf.TEETH)
        lower_teeth = self.shape[teeth[self.jaw_share[teeth] > 0.5 * self.jaw_share[teeth].max()]]
        distance, _ = cKDTree(lower_teeth).query(points)
        weight = smoothstep(distance, 0.35, 0.8) * smoothstep(self.jaw_share[lo:hi] / max(self.jaw_share[lo:hi].max(), 1e-6),
                                                               0.3, 0.6)
        body = weight > 0.5
        if body.sum() < 50:
            raise RuntimeError("The tongue could not be told from the gums in the head model.")
        root, tip = float(np.percentile(points[body, 2], 3)), float(points[body, 2].max())
        u = np.clip((points[:, 2] - root) / (tip - root), 0, 1)
        # Out: the front slides forward over the lower teeth and flattens onto the lower lip. Measured on the fitted
        # head: the tongue's top runs level with the incisal edge, its underside 2.3 cm lower, so a plain forward
        # move drove it into the teeth; the front's thickness is pulled toward a line just above that edge.
        incisal = float(lower_teeth[:, 1].max())
        front = smoothstep(u, 0.3, 0.9)
        moves = np.zeros((4, hi - lo, 3))
        moves[0, :, 2] = 5.0 * u ** 1.05                 # the lips are ~3 cm in front of the tip at rest
        moves[0, :, 1] = front * 0.75 * ((incisal + 0.25) - points[:, 1]) + 0.15 * u
        moves[0, :, 0] = 0.1 * front * points[:, 0]      # a relaxed tongue spreads a little as it comes out
        moves[1, :, 1] = 1.6 * u ** 2                    # up: the tip curls toward the palate
        moves[1, :, 2] = 0.25 * u
        moves[2, :, 0] = 1.3 * u ** 1.4                  # her left (+x in the head's frame)
        moves[3, :, 0] = -1.3 * u ** 1.4
        moves *= weight[None, :, None]
        tongue = np.zeros((4, len(self.cam), 3))
        tongue[:, lo:hi] = moves @ self.rot.T            # into the camera's frame, like the other channels
        self.channel_names += ["tongueOut", "tongueUp", "tongueLeft", "tongueRight"]
        self.channels = np.concatenate([self.channels, tongue])
        self.tongue_weight = weight
        self.report["tongue_points"] = int(body.sum())
        self.log(f"tongue: {int(body.sum())} points, {tip - root:.1f} cm from root to tip, 4 channels")

    #: How far the eye-look channels turn an eyeball at full weight (degrees): about a person's comfortable range.
    EYE_TURN_SIDE, EYE_TURN_UP = 28.0, 22.0

    def _eye_rotation(self) -> None:
        """Make the eye-look channels turn the eyeballs, not only the lids.

        ICT-FaceKit's eyeLook shapes move the eyelid skin and leave the eyeballs where they are (measured: 0.0 cm on
        every eyeball point), expecting the eyes to be turned separately. Each channel now also turns its eyeball
        about the eyeball's own centre (a sphere fitted to its points), so a glance moves the iris; the lid shapes
        stay on top of it. The turn at full weight is exact; in between it is the straight line between the two,
        within 2.4 % of a true turn at these angles.
        """
        head_rot = self.rot
        turns = {}
        for side, (lo, hi), sign in (("L", bf.EYE_L, 1.0), ("R", bf.EYE_R, -1.0)):
            points = self.cam[lo:hi]
            # sphere fit: |p - c|^2 = r^2  ->  2 p.c + (r^2 - |c|^2) = |p|^2
            design = np.hstack([2 * points, np.ones((len(points), 1))])
            solution, *_ = np.linalg.lstsq(design, (points ** 2).sum(1), rcond=None)
            centre = solution[:3]
            for name, axis, degrees in ((f"eyeLookOut_{side}", (0, 1, 0), sign * self.EYE_TURN_SIDE),
                                        (f"eyeLookIn_{side}", (0, 1, 0), -sign * self.EYE_TURN_SIDE),
                                        (f"eyeLookUp_{side}", (1, 0, 0), -self.EYE_TURN_UP),
                                        (f"eyeLookDown_{side}", (1, 0, 0), self.EYE_TURN_UP)):
                if name not in self.channel_names:
                    continue
                from scipy.spatial.transform import Rotation

                turn = Rotation.from_rotvec(np.radians(degrees) * np.array(axis, float)).as_matrix()
                in_camera = head_rot @ turn @ head_rot.T
                moved = (points - centre) @ in_camera.T + centre - points
                self.channels[self.channel_names.index(name)][lo:hi] += moved
                turns[name] = round(float(np.linalg.norm(moved, axis=1).max()), 2)
        self.report["eye_turn_cm_at_full_weight"] = turns
        self.log(f"eyes: the look channels now turn the eyeballs ({self.EYE_TURN_SIDE:.0f} deg sideways, "
                 f"{self.EYE_TURN_UP:.0f} deg up and down at full weight)")

    # ================================================================== 5. what a photo shows of each point

    def _visibility(self, cam, camera):
        """For every point: how much of it this camera sees (0..1, soft at the edge of what is seen)."""
        import cv2

        width, height = camera.width, camera.height
        ids = self.ids(cam=cam, camera=camera)
        normals = bf.vertex_normals(cam, self.drawn_tris)
        pv = camera.project(cam)
        xi = np.clip(np.round(pv[:, 0]).astype(int), 0, width - 1)
        yi = np.clip(np.round(pv[:, 1]).astype(int), 0, height - 1)
        inside = (pv[:, 0] >= 0) & (pv[:, 0] < width) & (pv[:, 1] >= 0) & (pv[:, 1] < height)
        front = cv2.dilate(np.where(ids[..., 0] >= 0, ids[..., 3], -1e9).astype(np.float32), np.ones((3, 3), np.uint8))
        view = -cam / np.linalg.norm(cam, axis=1, keepdims=True)
        facing = (normals * view).sum(1)
        seen = (inside & (cam[:, 2] >= front[yi, xi] - 0.12) & (facing > 0.02)).astype(np.float64)
        vis = seen.copy()                                   # one ring in from the edge of what is seen
        np.minimum.at(vis, self.edges[:, 0], seen[self.edges[:, 1]])
        for _ in range(2):
            vis = (self.ring @ vis) / self.ring_size
        return vis, normals, ids, pv, facing

    def visibility(self) -> None:
        self.vis, self.normals, self.ids_all, self.pv, _facing = self._visibility(self.cam, self.camera)
        # Per pixel, how far away the frontmost surface of the face is at rest. A point of the face was seen in the
        # photo exactly when it is that surface; the renderer and the texture bake both decide it this way, per
        # pixel. (Deciding per mesh point and blurring, as the first build did, greyed the whites of the eyes and
        # left a beige rim around them: the visible part of an eyeball is only a ring or two of points wide.)
        self.rest_depth = np.where(self.ids_all[..., 0] >= 0, self.ids_all[..., 3], -1e4).astype(np.float32)
        opening = self._seen_through()
        self.report["seen_through_openings"] = opening
        self.log("seen through the openings:", opening)

    def _opening_rings(self):
        """The outline of each eye's opening in the photo (the mouth is closed and has none)."""
        for name, (frame, up_p, low_p) in self.eyes.items():
            a, axis, normal, length = frame
            grid = np.linspace(0, 1, len(up_p))
            ring = [a + axis * s * length + normal * u for s, u in zip(grid, up_p, strict=True)]
            ring += [a + axis * s * length + normal * v for s, v in zip(grid[::-1], low_p[::-1], strict=True)]
            yield name, np.array(ring)

    def _seen_through(self) -> dict:
        """What is frontmost inside each eye's opening (shares of pixels): the check that the lids are in place."""
        import cv2

        out = {}
        for name, ring in self._opening_rings():
            mask = np.zeros((self.H, self.W), np.uint8)
            cv2.fillPoly(mask, [np.round(ring).astype(np.int32)], 1)
            mask = cv2.erode(mask, np.ones((3, 3), np.uint8))
            number = self.ids_all[..., 0][mask > 0].astype(int)
            if not len(number):
                continue
            first = self.drawn_tris[np.clip(number, 0, None), 0]
            kinds = {"skin": (first < bf.HEADNECK[1]), "eyeball": (first >= bf.EYE_L[0]) & (first < bf.EYE_R[1]),
                     "socket": (first >= bf.MOUTH_SOCKET[0]) & (first < bf.EYE_SOCKET_R[1])}
            out[f"eye_{name}"] = {k: round(float(v[number >= 0].mean()), 2) for k, v in kinds.items()
                                  if v[number >= 0].mean() > 0.005}
        return out

    # ================================================================== 6. the layers of the front photo

    def layers(self) -> None:
        import cv2
        from scipy import ndimage

        W, H, camera, head = self.W, self.H, self.camera, self.head
        photo, region = self.photo, self.region
        hair, depth = region["hair"], self.depth
        person = 1.0 - region["background"]

        # --- the backdrop: the photo's background continued behind the person
        q = 4
        small = cv2.resize(photo, (W // q, H // q), interpolation=cv2.INTER_AREA).astype(np.float32)
        known = (cv2.resize(region["background"], (W // q, H // q), interpolation=cv2.INTER_AREA) > 0.9).astype(np.float32)
        known = cv2.erode(known, np.ones((5, 5), np.uint8))
        backdrop_small = cv2.GaussianBlur(fill_from(small, known), (0, 0), 3)
        cv2.imwrite(str(self.out / "backdrop.png"), np.clip(backdrop_small, 0, 255).astype(np.uint8))
        backdrop = cv2.resize(backdrop_small, (W, H), interpolation=cv2.INTER_CUBIC)

        # --- the person, cut out: sure where the segmenter is sure, and at the edge by how much a pixel differs
        #     from the backdrop behind it, which keeps single hairs
        def lab(image):
            return cv2.cvtColor(np.clip(image, 0, 255).astype(np.float32) / 255, cv2.COLOR_BGR2LAB)

        differs = np.clip((np.linalg.norm(lab(photo.astype(np.float32)) - lab(backdrop), axis=2) - 3.0) / 9.0, 0, 1)
        near = cv2.GaussianBlur((person > 0.5).astype(np.float32), (0, 0), 12 * self.u) > 0.02
        sure = cv2.erode((person > 0.9).astype(np.uint8), self.ellipse(9)) > 0
        matte = np.where(sure, 1.0, differs * near).astype(np.float32)
        self.matte = matte = cv2.GaussianBlur(matte, (0, 0), 0.6)

        # --- depth of the photo in the head model's units
        skin_tris = head.tris[head.tri_poly <= bf.SKIN_LAST_POLYGON]
        self.skin_tris = skin_tris
        self.ids_skin = ids_skin = self.ids(skin_tris)
        ids_all = self.ids_all
        here = np.clip(ids_all[..., 0].astype(int), 0, None)
        on_face = ((ids_all[..., 0] >= 0) & (self.drawn_poly[here] <= bf.FACE_LAST_POLYGON)
                   & (region["face_skin"] > 0.6) & (hair < 0.2))
        A = np.stack([depth[on_face], np.ones(int(on_face.sum()))], axis=1)
        coef, *_ = np.linalg.lstsq(A, ids_all[..., 3][on_face], rcond=None)
        z_map = (coef[0] * depth + coef[1]).astype(np.float32)
        self.report["depth_agreement_cm"] = round(float(np.abs(z_map[on_face] - ids_all[..., 3][on_face]).mean()), 2)
        # Wherever the head model is behind the photo, hair included, the photo layer takes the model's own depth
        # (hair a little in front of it): then the two turn together. With the depth estimate for the hair, they
        # slid apart by up to 13 px at a turn of 8 degrees and skin showed through the hair at the temple.
        foot = (ids_skin[..., 0] >= 0).astype(np.float32)
        blend = cv2.GaussianBlur(cv2.erode(foot, np.ones((self.odd(9), self.odd(9)), np.uint8)), (0, 0), 6 * self.u)
        on_model = np.where(ids_skin[..., 0] >= 0, ids_skin[..., 3] + 0.4 * np.clip(hair, 0, 1), z_map)
        z_map = z_map * (1 - blend) + on_model * blend
        solid = (matte > 0.95).astype(np.float32)
        z_map = fill_from(z_map, solid, sigmas=(5 * self.u, 12 * self.u, 30 * self.u, 80 * self.u, 200 * self.u))
        z_map = cv2.GaussianBlur(z_map.astype(np.float32), (0, 0), 3.0 * self.u)

        # --- the head: hair and face. Its lower edge is the jaw and the tips of the hair.
        oval = np.zeros((H, W), np.uint8)
        cv2.fillPoly(oval, [np.round(self.L[bf.FACE_OVAL]).astype(np.int32)], 1)
        around = cv2.dilate(oval, self.ellipse(25)) > 0
        head_region = (hair > 0.5) | (oval > 0) | ((region["face_skin"] > 0.5) & around)
        head_region = ndimage.binary_fill_holes(head_region)
        labels, count = ndimage.label(head_region)
        if count > 1:
            head_region = labels == 1 + int(np.argmax(ndimage.sum(head_region, labels, range(1, count + 1))))
        head_region = cv2.dilate(head_region.astype(np.uint8), self.ellipse(9)).astype(np.float32)
        head_soft = smoothstep(cv2.GaussianBlur(head_region, (0, 0), 2.0 * self.u), 0.25, 0.75)
        self.head_alpha = head_alpha = (matte * head_soft).astype(np.float32)

        # --- hair that falls over the face. It is drawn over the face, and the face is continued under it, so a
        #     blink or a glance never shows what was behind a strand (the first build showed the eye socket there).
        grey = cv2.cvtColor(photo, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
        hair_fine = np.clip(guided_filter(grey, hair.astype(np.float32), self.px(4), 1e-3), 0, 1)
        face_area = cv2.GaussianBlur(cv2.dilate(oval, self.ellipse(15)).astype(np.float32), (0, 0), 3 * self.u)
        self.cover = cover = (smoothstep(hair_fine, 0.3, 0.7) * face_area).astype(np.float32)
        self.report["hair_over_face_share"] = round(float((cover > 0.5).sum() / max(int(oval.sum()), 1)), 3)

        # --- the body: the photo with the head taken out and neck, shoulders and backdrop continued behind it
        core = cv2.erode((head_soft > 0.98).astype(np.uint8), self.ellipse(5)) > 0
        outside = (~core).astype(np.float32)
        body_alpha = fill_from(matte, outside)
        premultiplied = fill_from(photo.astype(np.float32) * matte[..., None], outside)
        body_rgb = np.where(core[..., None], premultiplied / np.maximum(body_alpha[..., None], 0.05), photo.astype(np.float32))
        body_alpha = np.where(core, smoothstep(body_alpha, 0.35, 0.65), matte).astype(np.float32)
        self.body_rgba = np.dstack([np.clip(body_rgb, 0, 255).astype(np.uint8)[..., ::-1],
                                    np.clip(body_alpha * 255, 0, 255).astype(np.uint8)])
        z_body = fill_from(z_map, outside * (matte > 0.5))
        z_body = np.where(core, np.minimum(z_body, z_map - 0.5), z_map)        # behind the head, never in front of it

        # --- how much each point of the body follows the head: 1 under the head, 0 from the collar down
        chin = self.L[152]
        face_width = float(np.linalg.norm(self.L[454] - self.L[234]))
        clothes = region["clothes"] > 0.5
        columns = np.arange(max(int(chin[0] - face_width / 2), 0), min(int(chin[0] + face_width / 2), W))
        below_chin = clothes[int(chin[1]):, :][:, columns]
        tops = np.where(below_chin.any(0), below_chin.argmax(0), H) + int(chin[1])
        collar = int(np.median(tops[tops < H])) if (tops < H).any() else H - 1
        head_px = cv2.resize(head_region, (W // q, H // q), interpolation=cv2.INTER_AREA) > 0.5
        torso_px = cv2.resize(clothes.astype(np.float32), (W // q, H // q), interpolation=cv2.INTER_AREA) > 0.5
        torso_px[: int(chin[1] / q)] = False
        torso_px[min(collar // q + self.px(10) // q, H // q - 1):] = True
        follow = np.where(head_px, 1.0, 0.0).astype(np.float32)
        follow[: int(self.L[10][1] / q)] = 1.0
        for _ in range(400):
            follow = cv2.GaussianBlur(follow, (0, 0), 2.0)
            follow[head_px] = 1.0
            follow[torso_px] = 0.0
        follow = np.clip((cv2.resize(follow, (W, H), interpolation=cv2.INTER_LINEAR) - 0.08) / 0.84, 0, 1)
        self.report["collar_row"] = collar

        # --- two reliefs: a grid over each layer, pushed back to its depth; the body is drawn first
        step = self.px(RELIEF_STEP)
        gx = np.arange(0, W + step, step).clip(0, W - 1)
        gy = np.arange(0, H + step, step).clip(0, H - 1)
        GX, GY = np.meshgrid(gx, gy)
        nx, ny = len(gx), len(gy)
        grid_all = np.stack([GX.ravel(), GY.ravel()], axis=1).astype(np.float64)
        quad = np.arange((ny - 1) * nx).reshape(ny - 1, nx)[:, :-1].ravel()
        tris_all = np.concatenate([np.stack([quad, quad + nx, quad + 1], 1), np.stack([quad + 1, quad + nx, quad + nx + 1], 1)])
        kernel = np.ones((2 * step + 1, 2 * step + 1), np.uint8)
        # how much each point of the head layer is hair, and how free it is to swing: roots beside the face move
        # little, tips most (the renderer moves it; app/avatar/animation.py drives the sway and flutter)
        tips = np.clip(ndimage.distance_transform_edt(oval == 0) / (0.22 * face_width), 0, 1)
        hair_motion = (np.clip(hair, 0, 1) * (0.25 + 0.75 * tips)).astype(np.float32)
        parts, offset = [], 0
        for layer, alpha, z, weight, swing in ((0, body_alpha, z_body, follow, np.zeros_like(hair_motion)),
                                               (1, head_alpha, z_map, np.ones_like(follow), hair_motion)):
            reach = cv2.dilate(alpha, kernel)[GY.ravel(), GX.ravel()]
            tris = tris_all[(reach[tris_all] > 0.01).any(1)]
            used = np.unique(tris)
            renumber = np.full(len(grid_all), -1)
            renumber[used] = np.arange(len(used)) + offset
            grid = grid_all[used]
            gi, gj = grid[:, 0].astype(int), grid[:, 1].astype(int)
            parts.append({"pos": camera.unproject(grid, z[gj, gi].astype(np.float64)), "uv": grid / [W, H],
                          "w": weight[gj, gi], "layer": np.full(len(used), layer), "tris": renumber[tris],
                          "px": np.stack([gi, gj], 1), "hair": swing[gj, gi]})
            offset += len(used)
        self.relief = {key: np.concatenate([part[key] for part in parts]) for key in parts[0]}
        self.report["relief_points"] = {"body": int(len(parts[0]["pos"])), "head": int(len(parts[1]["pos"]))}

        # --- the face's movement, handed on to both layers on and beside the face (not to the hair)
        gi, gj = self.relief["px"][:, 0], self.relief["px"][:, 1]
        inside = ids_skin[..., 0] >= 0
        dist, nearest = ndimage.distance_transform_edt(~inside, return_indices=True)
        sy, sx = nearest[0][gj, gi], nearest[1][gj, gi]
        number = ids_skin[sy, sx, 0].astype(int)
        weights = np.stack([ids_skin[sy, sx, 1], ids_skin[sy, sx, 2], 1 - ids_skin[sy, sx, 1] - ids_skin[sy, sx, 2]], axis=1)
        fall = np.exp(-(dist[gj, gi] / (28.0 * self.u)) ** 2) * (1 - np.clip(hair[gj, gi] * 1.6, 0, 1)) * self.relief["w"]
        moved = np.zeros((len(self.channels), len(gi), 3), np.float32)
        corners = skin_tris[number]
        for k in range(len(self.channels)):
            moved[k] = (self.channels[k][corners] * weights[:, :, None]).sum(1) * fall[:, None]
        moved[np.abs(moved) < 1e-4] = 0
        self.relief["delta"] = moved

    # ================================================================== 7. the rig and its textures

    def rig_and_textures(self) -> None:
        import cv2
        from scipy import ndimage

        W, H, cam, camera, head = self.W, self.H, self.cam, self.camera, self.head
        region, pv, ids_all = self.region, self.pv, self.ids_all
        hair = region["hair"]
        here = np.clip(ids_all[..., 0].astype(int), 0, None)

        # --- where the rigged face is drawn: the skin of the face, without ears, soft at the edge
        face_foot = (ids_all[..., 0] >= 0) & (self.drawn_poly[here] <= bf.FACE_LAST_POLYGON)
        openings = np.zeros((H, W), np.uint8)
        for _name, ring in self._opening_rings():
            cv2.fillPoly(openings, [np.round(ring).astype(np.int32)], 1)
        cv2.fillPoly(openings, [np.round(self.L[bf.OUTER_LIPS]).astype(np.int32)], 1)
        self.openings = openings
        # Hair over the face does not cut the face out any more: the face goes on under it and the hair is drawn on top.
        core = ((region["face_skin"] > 0.5) | (self.cover > 0.3)
                | (cv2.dilate(openings, np.ones((self.odd(41), self.odd(41)), np.uint8)) > 0))
        core = core & face_foot & ((hair < 0.35) | (self.cover > 0.3))
        core = ndimage.binary_fill_holes(core).astype(np.uint8)
        core = cv2.morphologyEx(core, cv2.MORPH_OPEN, self.ellipse(61))
        core = cv2.erode(core, self.ellipse(17))
        _n, labels, stats, _c = cv2.connectedComponentsWithStats(core)
        core = (labels == 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])).astype(np.float32)
        self.face_alpha = face_alpha = np.clip(cv2.GaussianBlur(core, (0, 0), 7 * self.u) * 1.6 - 0.3, 0, 1)

        # --- the rig: one vertex for each (point, texture coordinate) pair
        part_of = np.full(len(cam), -1)
        for (lo, hi), part in ((bf.FACE, PART_SKIN), (bf.MOUTH_SOCKET, PART_SOCKET), (bf.EYE_SOCKET_L, PART_EYE_SOCKET),
                               (bf.EYE_SOCKET_R, PART_EYE_SOCKET), (bf.GUMS, PART_GUMS), (bf.TEETH, PART_TEETH),
                               (bf.EYE_L, PART_EYE_L), (bf.EYE_R, PART_EYE_R)):
            part_of[lo:hi] = part
        part_of[bf.GUMS[0] + np.nonzero(self.tongue_weight > 0.5)[0]] = PART_TONGUE
        chosen = (part_of[head.tris] >= 0).all(1)
        pairs, inverse = np.unique(np.stack([head.tris[chosen].ravel(), head.tri_uv[chosen].ravel()], 1), axis=0,
                                   return_inverse=True)
        src = pairs[:, 0]
        rig_tris = inverse.reshape(-1, 3)
        part = part_of[src]
        alpha = np.ones(len(src))
        skin = part == PART_SKIN
        at = np.clip(np.round(pv[src[skin]]).astype(int), 0, [W - 1, H - 1])
        alpha[skin] = face_alpha[at[:, 1], at[:, 0]]

        uv = head.uv[pairs[:, 1]]
        tile = np.floor(uv[:, 0] + 1e-9)
        frac = np.stack([uv[:, 0] - tile, uv[:, 1]], 1)
        uv_atlas = np.zeros((len(src), 2))
        material = np.zeros(len(src), int)
        material[rig_tris.ravel()] = np.repeat(head.tri_mat[chosen], 3)
        tiles = {}

        def place(mask, x, y, size, name):
            uv_atlas[mask] = (np.array([x, y]) + frac[mask] * size) / [2 * TILE, TILE]
            tiles[name] = (x, y, size)

        index = head.mat_names.index
        place(part == PART_SKIN, 0, 0, TILE, "face")
        place((part == PART_SOCKET) | (part == PART_EYE_SOCKET), TILE, 0, TILE // 2, "sockets")
        place(material == index("M_ScleraLeft"), TILE * 3 // 2, 0, TILE // 4, "sclera_L")
        place(material == index("M_IrisLeft"), TILE * 7 // 4, 0, TILE // 4, "iris_L")
        place(material == index("M_ScleraRight"), TILE * 3 // 2, TILE // 4, TILE // 4, "sclera_R")
        place(material == index("M_IrisRight"), TILE * 7 // 4, TILE // 4, TILE // 4, "iris_R")
        self.tiles = tiles

        textured = np.isin(part, (PART_SKIN, PART_SOCKET, PART_EYE_SOCKET, PART_EYE_L, PART_EYE_R))
        bake_tris = rig_tris[textured[rig_tris].all(1)]
        hero_photo = self._texture_photo(self.views[0])
        baked = self._bake(uv_atlas, cam[src], np.zeros(len(src)), bake_tris)
        covered = baked[..., 3] >= 0
        colour = self._sample(hero_photo, camera, baked, covered)
        seen = self._seen_from(baked, covered, camera, self.rest_depth)
        hair_on = self._cover_at(baked, covered)
        baked[..., 3] = np.where(covered, seen * (1 - hair_on), -1.0)       # skin under hair is not seen either
        known = covered & (baked[..., 3] > 0.75)
        atlas = np.zeros((TILE, 2 * TILE, 3), np.uint8)
        for name, (x, y, size) in tiles.items():
            box = (slice(y, y + size), slice(x, x + size))
            c, k = colour[box].copy(), known[box]
            if name == "sockets":
                tile_img = np.empty_like(c)
                tile_img[:] = (40, 34, 86)                    # inside the mouth and behind the lids: dark and warm
            elif name == "face":
                tile_img = self._face_tile(uv_atlas, src, bake_tris, box, c, baked[box], covered[box])
            elif k.sum() < 50:
                tile_img = np.full_like(c, 128)
            else:
                is_sclera = name.startswith("sclera")
                # the white's visible edge carries lash and lid colour: trim it before anything is filled from it
                safe = cv2.erode(k.astype(np.uint8), np.ones((5, 5) if is_sclera else (3, 3), np.uint8)) > 0
                if safe.sum() < 20:
                    safe = k
                tile_img = cv2.inpaint(c, (~safe).astype(np.uint8), 4, cv2.INPAINT_TELEA)
                if is_sclera:
                    # What the lids hide of the white of the eye, seen when she looks aside: clean white from the
                    # brighter half of what is visible. (It was 78 % of the median and turning the eyes showed
                    # grey and brownish patches, 2026-11-15.)
                    seen_white = c[safe].astype(np.float32)
                    brightness = seen_white.sum(1)
                    white = np.median(seen_white[brightness >= np.median(brightness)], axis=0)
                    near = cv2.GaussianBlur(safe.astype(np.float32), (0, 0), 6 * size / 256)[..., None]
                    tile_img = np.clip(tile_img * near + (white * 0.96) * (1 - near), 0, 255).astype(np.uint8)
            atlas[box] = tile_img
        cv2.imwrite(str(self.out / "atlas.png"), atlas[::-1])
        self.report["texture_from_front_photo"] = round(float(known.sum() / max(covered.sum(), 1)), 2)

        # --- teeth and gums: as bright as the whites of her eyes, a little warmer; gums from the colour of the lips
        photo = self.photo
        lab = cv2.cvtColor(photo, cv2.COLOR_BGR2LAB).astype(np.float32)
        eyes_open = np.zeros((H, W), np.uint8)
        for _name, ring in self._opening_rings():
            cv2.fillPoly(eyes_open, [np.round(ring).astype(np.int32)], 1)
        white_px = (eyes_open > 0) & (np.abs(lab[..., 1] - 128) < 12) & (np.abs(lab[..., 2] - 128) < 14)
        white_px &= lab[..., 0] > np.percentile(lab[..., 0][eyes_open > 0], 60)
        white = np.median(photo[white_px], axis=0)[::-1] / 255 if white_px.sum() > 20 else np.array([0.8, 0.78, 0.76])
        # The whites of the eyes give the photo's light colour; teeth are as light as a lit white (the first build
        # took the shaded eye white itself, 0.54, and the open mouth read as a dark hole).
        tint = white / max(float(white.max()), 1e-6)
        teeth_colour = np.clip(tint * 0.9 * np.array([1.0, 0.97, 0.9]), 0, 1)
        lips = np.zeros((H, W), np.uint8)
        cv2.fillPoly(lips, [np.round(self.L[bf.OUTER_LIPS]).astype(np.int32)], 1)
        lip_colour = np.median(photo[lips > 0], axis=0)[::-1] / 255
        colours = np.zeros((len(src), 3))
        colours[part == PART_TEETH] = teeth_colour
        colours[part == PART_GUMS] = np.clip(lip_colour * [0.92, 0.72, 0.74], 0, 1)
        colours[part == PART_TONGUE] = np.clip(lip_colour * [1.08, 0.80, 0.82], 0, 1)
        self.report["teeth_colour"] = [round(float(v), 2) for v in teeth_colour]

        order = np.argsort(np.where(part[rig_tris[:, 0]] == PART_SKIN, 1, 0), kind="stable")   # skin is drawn last
        rig_tris = rig_tris[order]
        self.rig = {"pos": cam[src], "uv_photo": pv[src] / [W, H], "uv_atlas": uv_atlas, "vis": self.vis[src],
                    "alpha": alpha, "part": part, "normal": self.normals[src], "colour": colours, "tris": rig_tris,
                    "delta": self.channels[:, src, :]}
        self.behind = int((part[rig_tris[:, 0]] != PART_SKIN).sum())
        self.rig_src = src
        self.log(f"rig {len(src)} points, layers {len(self.relief['pos'])} points, "
                 f"{self.report['texture_from_front_photo']:.0%} of the rig's texture straight from the front photo, "
                 f"{self.report.get('texture_from_other_photos', 0):.0%} from the other photos")

    def _texture_photo(self, view: View):
        """A photo at texture size (BGR) and how many of its pixels there are to one measured pixel."""
        import cv2
        from PIL import Image

        image = Image.open(view.source).convert("RGB")
        scale = min(1.0, TEXTURE_LONG / max(image.size))
        image = image.resize((round(image.width * scale), round(image.height * scale)), Image.Resampling.LANCZOS)
        return cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR), image.width / view.camera.width

    @staticmethod
    def _texel_px(baked, covered, camera):
        """Where each texel's point lands in a photo (pixel coordinates, centres at .5)."""
        where = baked[..., :3].astype(np.float64)
        where[~covered] = [0, 0, -100]
        return camera.project(where).astype(np.float32)

    def _seen_from(self, baked, covered, camera, depth, tolerance=0.1):
        """1 for texels whose point is the frontmost surface at its pixel of a photo, else 0."""
        px = self._texel_px(baked, covered, camera)
        column, row = np.floor(px[..., 0]).astype(int), np.floor(px[..., 1]).astype(int)
        inside = covered & (column >= 0) & (column < camera.width) & (row >= 0) & (row < camera.height)
        front = depth[np.clip(row, 0, camera.height - 1), np.clip(column, 0, camera.width - 1)]
        return (inside & (baked[..., 2] >= front - tolerance)).astype(np.float32)

    def _sample_map(self, image, baked, covered, camera, border=0.0):
        """A map of a photo (float, one channel) at each texel's point."""
        import cv2

        px = self._texel_px(baked, covered, camera) - 0.5            # remap counts from pixel centres
        return np.where(covered, cv2.remap(image.astype(np.float32), px[..., 0], px[..., 1], cv2.INTER_LINEAR,
                                           borderMode=cv2.BORDER_CONSTANT, borderValue=border), 0).astype(np.float32)

    def _cover_at(self, baked, covered):
        """How much hair lies over each texel's point in the front photo (0..1)."""
        return self._sample_map(self.cover, baked, covered, self.camera)

    def _sample(self, texture_photo, camera, baked, covered):
        """The colour each texel of the atlas has in a photo, given the camera-space point it shows."""
        import cv2

        photo, ratio = texture_photo
        where = baked[..., :3].astype(np.float64)
        where[~covered] = [0, 0, -100]
        px = (camera.project(where) * ratio - 0.5).astype(np.float32)     # remap counts from pixel centres
        return cv2.remap(photo, px[..., 0], px[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    def _other_view_surface(self, view: View):
        """The refined surface as this photo's camera sees it, slid onto this photo's own landmarks."""
        from scipy.interpolate import RBFInterpolator
        from scipy.spatial.transform import Rotation

        head, fit, hero = self.head, view.fit, self.fit_result
        in_head = (self.cam - self.translation) @ self.rot             # the refined surface, in the head's own frame
        in_head = in_head + np.tensordot(fit.beta - hero.beta, head.expr, 1)
        rot = Rotation.from_rotvec(fit.rvec).as_matrix()
        cam = in_head @ rot.T + fit.t
        leave_out = set(bf.INNER_LIPS) | set(bf.EYES) | set(bf.FACE_OVAL) | set(range(468, 478))
        keep = np.array([i for i in range(468) if i not in leave_out and self.corr_tri[i] >= 0])
        normal = bf.vertex_normals(cam, self.drawn_tris)
        facing = bf.at_surface(normal, head.tris, self.corr_tri[keep], self.corr_bary[keep])[:, 2]
        keep = keep[facing > 0.25]                      # only the landmarks this photo's camera really saw
        if len(keep) >= 12:
            src = view.camera.project(bf.at_surface(cam, head.tris, self.corr_tri[keep], self.corr_bary[keep]))
            warp = RBFInterpolator(src, view.L[keep] - src, kernel="thin_plate_spline",
                                   smoothing=30.0 * (view.camera.width / TUNED_WIDTH) ** 2)
            p = view.camera.project(cam)
            cam = view.camera.unproject(p + warp(p), cam[:, 2])
        return cam

    def _face_tile(self, uv_atlas, src, bake_tris, box, hero_colour, hero_baked, hero_covered):
        """The face's square of the atlas: the front photo where it sees the skin, the other photos elsewhere."""
        import cv2
        from scipy.spatial.transform import Rotation

        hero_weight = smoothstep(np.where(hero_covered, hero_baked[..., 3], 0), 0.5, 0.9).astype(np.float32)
        total_c = hero_colour.astype(np.float32) * (12 * hero_weight)[..., None]
        total_w = 12 * hero_weight
        from_others = np.zeros_like(hero_weight, dtype=bool)
        order = sorted(self.views[1:], key=lambda v: abs(Rotation.from_rotvec(v.fit.rvec).as_euler("xyz")[1]))
        used = {}
        for view in order:
            cam_v = self._other_view_surface(view)
            _vis, _normals, ids_v, _pv, facing_v = self._visibility(cam_v, view.camera)
            # how squarely each point faces this camera, then per texel: frontmost there, on skin, not under hair
            baked = self._bake(uv_atlas, cam_v[src], np.clip(facing_v, 0, 1)[src] ** 1.5, bake_tris)[box]
            covered = baked[..., 3] >= 0
            depth_v = np.where(ids_v[..., 0] >= 0, ids_v[..., 3], -1e4).astype(np.float32)
            seen = self._seen_from(baked, covered, view.camera, depth_v)
            skin = np.clip(self._sample_map(view.region["face_skin"] + view.region["body_skin"], baked, covered,
                                            view.camera), 0, 1)
            hair = self._sample_map(view.region["hair"], baked, covered, view.camera)
            weight = np.where(covered, baked[..., 3] * seen * skin * (1 - np.clip(hair * 2, 0, 1)), 0).astype(np.float32)
            colour = self._sample(self._texture_photo(view), view.camera, baked, covered).astype(np.float32)
            # match this photo's colour to what is already there, smoothly, where both show the skin
            have = total_w > 3.0
            both = (have & (weight > 0.3)).astype(np.float32)
            if both.sum() > 2000:
                reference = total_c / np.maximum(total_w, 1e-6)[..., None]
                ratio = np.log((reference + 4) / (colour + 4))
                smooth = fill_from(ratio, cv2.erode(both, np.ones((5, 5), np.uint8)), sigmas=(TILE / 48, TILE / 16, TILE / 6, TILE / 2))
                colour = np.clip((colour + 4) * np.exp(cv2.GaussianBlur(smooth, (0, 0), TILE / 64)) - 4, 0, 255)
            adds = (weight > 0.05) & (hero_weight < 0.5)
            used[view.name] = round(float(adds.sum() / max(hero_covered.sum(), 1)), 3)
            from_others |= adds
            total_c += colour * weight[..., None]
            total_w += weight
        have = total_w > 0.05
        tile = np.where(have[..., None], total_c / np.maximum(total_w, 1e-6)[..., None], 0)
        tile = fill_from(tile, have.astype(np.float32), sigmas=(2, 4, 8, 16, 40, 100, 300))
        self.report["texture_from_other_photos"] = round(float(from_others.sum() / max(hero_covered.sum(), 1)), 2)
        self.report["texture_added_by_photo"] = used
        self.report["texture_filled_in"] = round(float((hero_covered & ~have).sum() / max(hero_covered.sum(), 1)), 2)
        return np.clip(tile, 0, 255).astype(np.uint8)

    def _bake(self, uv, pos, vis, tris) -> np.ndarray:
        """For each texel of the atlas: the camera-space point it shows and one number about that point."""
        ctx, gl = self.tracer.ctx, self.tracer.gl
        program = ctx.program(vertex_shader="""
            #version 330
            in vec2 in_uv; in vec3 in_pos; in float in_vis; out vec3 v_pos; out float v_vis;
            void main() { gl_Position = vec4(in_uv * 2.0 - 1.0, 0.0, 1.0); v_pos = in_pos; v_vis = in_vis; }""",
                              fragment_shader="""
            #version 330
            in vec3 v_pos; in float v_vis; out vec4 o;
            void main() { o = vec4(v_pos, v_vis); }""")
        vbo = ctx.buffer(np.hstack([uv, pos, vis[:, None]]).astype("f4").tobytes())
        ibo = ctx.buffer(tris.astype("u4").tobytes())
        vao = ctx.vertex_array(program, [(vbo, "2f 3f 1f", "in_uv", "in_pos", "in_vis")], index_buffer=ibo)
        texture = ctx.texture((2 * TILE, TILE), 4, dtype="f4")
        fbo = ctx.framebuffer([texture])
        fbo.use()
        ctx.viewport = (0, 0, 2 * TILE, TILE)
        ctx.disable(gl.DEPTH_TEST | gl.CULL_FACE | gl.BLEND)
        fbo.clear(0.0, 0.0, 0.0, -1.0)
        vao.render()
        out = np.frombuffer(fbo.read(components=4, dtype="f4"), "f4").reshape(TILE, 2 * TILE, 4).copy()
        for obj in (vao, vbo, ibo, fbo, texture, program):
            obj.release()
        return out

    # ================================================================== 8. export

    def export(self) -> None:
        from PIL import Image

        head, cam, camera = self.head, self.cam, self.camera
        rig, relief = self.rig, self.relief
        first_of = {}
        for i, v in enumerate(self.rig_src):
            first_of.setdefault(int(v), i)

        def nearest_rig_vertex(tri, bary):
            corner = head.tris[tri][int(np.argmax(bary))]
            return first_of[int(corner)]

        a, axis, _normal, length = self.mouth
        lips = camera.project(bf.at_surface(cam, head.tris, self.lip_tri, self.lip_bary))
        s = (lips - a) @ axis / length
        probe = {}
        for label, side in (("lip_upper", self.lip_is_upper), ("lip_lower", ~self.lip_is_upper)):
            pick = np.nonzero(side)[0]
            best = pick[np.abs(s[pick] - 0.5).argmin()]
            probe[label] = nearest_rig_vertex(self.lip_tri[best], self.lip_bary[best])
        for label, point in (("mouth_corner_a", 78), ("mouth_corner_b", 308)):
            probe[label] = nearest_rig_vertex(self.corr_tri[point], self.corr_bary[point])
        ids = self.ids_all
        inset = 3.0 * self.u
        for name, (frame, up_p, low_p) in self.eyes.items():
            ea, eaxis, enormal, elength = frame
            middle = len(up_p) // 2
            for label, offset in ((f"lid_upper_{name}", up_p[middle] - inset), (f"lid_lower_{name}", low_p[middle] + inset)):
                at = ea + eaxis * 0.5 * elength + enormal * offset
                row, column = int(round(at[1])), int(round(at[0]))
                number = int(ids[row, column, 0])
                tri = np.nonzero(self.drawn)[0][max(number, 0)]
                bary = np.array([ids[row, column, 1], ids[row, column, 2], 1 - ids[row, column, 1] - ids[row, column, 2]])
                probe[label] = nearest_rig_vertex(tri, bary)

        moved_face = cam[:bf.FACE[1]].mean(0) - (self.shape[:bf.FACE[1]] @ self.rot.T + self.translation).mean(0)
        pivot = np.array([0.0, -2.5, -2.0]) @ self.rot.T + self.translation + moved_face
        texture, _ratio = self._texture_photo(self.views[0])
        size = (texture.shape[1], texture.shape[0])
        head_alpha = Image.fromarray(np.clip(self.head_alpha * 255, 0, 255).astype(np.uint8)).resize(size, Image.Resampling.BICUBIC)
        portrait = Image.fromarray(texture[..., ::-1]).convert("RGB")
        portrait.putalpha(head_alpha)
        portrait.save(self.out / "portrait.png")
        Image.fromarray(np.clip(self.cover * 255, 0, 255).astype(np.uint8)).resize(size, Image.Resampling.BICUBIC).save(
            self.out / "cover.png")
        valid = self.rest_depth > -1e3
        z_far, z_near = float(self.rest_depth[valid].min()) - 1.0, float(self.rest_depth[valid].max()) + 1.0
        scaled = np.where(valid, (self.rest_depth - z_far) / (z_near - z_far), 0.0)
        Image.fromarray(np.round(scaled * 65535).astype(np.uint16)).save(self.out / "rest_depth.png")
        Image.fromarray(self.body_rgba).resize(size, Image.Resampling.BICUBIC).save(self.out / "body.png")
        np.savez_compressed(
            self.out / "face.npz",
            rig_pos=rig["pos"].astype("f4"), rig_uv_photo=rig["uv_photo"].astype("f4"),
            rig_uv_atlas=rig["uv_atlas"].astype("f4"), rig_vis=rig["vis"].astype("f4"), rig_alpha=rig["alpha"].astype("f4"),
            rig_part=rig["part"].astype("u1"), rig_normal=rig["normal"].astype("f4"), rig_colour=rig["colour"].astype("f4"),
            rig_tris=rig["tris"].astype("u4"), rig_delta=rig["delta"].astype("f2"),
            relief_pos=relief["pos"].astype("f4"), relief_uv=relief["uv"].astype("f4"), relief_w=relief["w"].astype("f4"),
            relief_layer=relief["layer"].astype("u1"), relief_tris=relief["tris"].astype("u4"),
            relief_hair=relief["hair"].astype("f4"),
            relief_delta=relief["delta"].astype("f2"), channel_names=np.array(self.channel_names))
        beta = self.fit_result.beta
        face_px = self.L[bf.FACE_OVAL]               # brow line to chin, ear to ear (the mesh's face runs down the neck)
        meta = {
            "version": VERSION,
            "width": self.W, "height": self.H, "focal": camera.focal, "near": camera.NEAR, "far": camera.FAR,
            "behind_triangles": self.behind, "pivot": pivot.tolist(), "probe": probe,
            "eye_centre_L": self.eye_centre["L"].tolist(), "eye_centre_R": self.eye_centre["R"].tolist(),
            "rest_expression": {n: round(float(b), 3) for n, b in zip(head.expr_names, beta, strict=True) if b > 0.02},
            "pixels_per_cm": float(camera.focal / -cam[:bf.FACE[1], 2].mean()),
            "face_box": [float(v) for v in (*(face_px.min(0) / [self.W, self.H]), *(face_px.max(0) / [self.W, self.H]))],
            "eyes_at": [float(v) for v in (self.L[[468, 473]].mean(0) / [self.W, self.H])],
            "rest_depth_range": [z_far, z_near - z_far],
            "build": self.report,
            "sources": {"head_model": f"ICT-FaceKit (MIT), USC Institute for Creative Technologies, commit {bf.ICT_COMMIT[:8]}",
                        "landmarks": "MediaPipe FaceLandmarker and selfie segmenter (Apache-2.0)",
                        "depth": "Depth Anything V2 Small (Apache-2.0)",
                        "photos": [view.source.name for view in self.views]},
        }
        (self.out / "face.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        self.log("written:", {f.name: f"{f.stat().st_size / 1e6:.1f} MB" for f in sorted(self.out.iterdir()) if f.is_file()})

    def run(self) -> dict:
        try:
            self.prepare()
            self.fit()
            self.refine()
            self.place()
            self.make_channels()
            self.visibility()
            self.layers()
            self.rig_and_textures()
            self.export()
        finally:
            tracer = getattr(self, "tracer", None)
            if tracer is not None:
                tracer.close()
        return self.report


def build_face(references: list[Path] | Path, out: Path, work: Path, log=print) -> dict:
    """Make the face asset in `out` from the photos (the front one first); `work` keeps the intermediate files."""
    if isinstance(references, (str, Path)):
        references = [Path(references)]
    return FaceBuilder(list(references), out, work, log).run()
