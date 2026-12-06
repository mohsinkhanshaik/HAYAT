"""Fitting the head model to the reference photos: the first half of building HAYAT's face.

The head model is ICT-FaceKit (MIT): one neutral head, 100 ways a head can differ from it, and 57 expressions,
all on the same 26,719 points. Fitting means finding the head shape, and for each photo the camera pose and the
(small) expression, whose pictures put MediaPipe's 478 face points where MediaPipe finds them in the photos.

One photo fixes how the face looks from the front but says little about how far the nose, lips and chin stand
out. `fit_views` therefore solves one head shape for all the photos at once (front, three-quarter, profile); in
each photo only the points on the side of the head that faces the camera count.

The rest pose is the front photo with the lips closed. Where the lips meet is measured in the picture itself
(`lip_line`: the dark line between them), because the model's lips must part exactly there when she speaks.
"""
from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
ICT_REPOSITORY = "https://github.com/USC-ICT/ICT-FaceKit.git"
ICT_COMMIT = "da5f95a607f5e6b37755b38d3385d7f2853732e5"
ICT_DIR = ROOT / "data" / "tools" / "ict-facekit"
BUILD_PYTHON = ROOT / "data" / "tools" / "avatar-build" / "Scripts" / "python.exe"

# Parts of the ICT mesh by vertex range, and the last polygon of the face and of the head-and-neck part
# (README of ICT-FaceKit).
FACE, HEADNECK, MOUTH_SOCKET = (0, 9409), (9409, 11248), (11248, 13294)
EYE_SOCKET_L, EYE_SOCKET_R = (13294, 13678), (13678, 14062)
GUMS, TEETH = (14062, 17039), (17039, 21451)
EYE_L, EYE_R = (21451, 23021), (23021, 24591)
IRIS_L, IRIS_R = (22221, 23021), (23791, 24591)
USED_END = 24591                      # tear film, eye blend and occlusion shells and lash cards are not drawn
FACE_LAST_POLYGON, SKIN_LAST_POLYGON = 9229, 11143

# MediaPipe face-mesh point numbers.
OUTER_LIPS = [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146]
INNER_LIPS = [78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95]
INNER_UPPER = [78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308]
INNER_LOWER = [78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308]
EYE_A_UP, EYE_A_LOW = [33, 246, 161, 160, 159, 158, 157, 173, 133], [33, 7, 163, 144, 145, 153, 154, 155, 133]
EYE_B_UP, EYE_B_LOW = [263, 466, 388, 387, 386, 385, 384, 398, 362], [263, 249, 390, 373, 374, 380, 381, 382, 362]
EYES = sorted(set(EYE_A_UP + EYE_A_LOW + EYE_B_UP + EYE_B_LOW))
FACE_OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176,
             149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
IRIS_POINTS = (list(range(468, 473)), list(range(473, 478)))

#: Expression channels the fit leaves alone: eye-look shapes turn the eyeballs, which are placed from the
#: photographed irises instead; the other two are not used by the animation.
FROZEN_PREFIXES = ("eyeLook", "PupilDilate", "cheekRaiser")


@dataclass
class Head:
    """ICT-FaceKit as arrays."""

    neutral: np.ndarray        # (V, 3) centimetres; +x is the head's own left, +y up, +z out of the face
    tris: np.ndarray           # (T, 3)
    tri_uv: np.ndarray         # (T, 3) indices into uv
    uv: np.ndarray             # (U, 2); the whole part of u is the texture tile
    tri_poly: np.ndarray       # (T,) polygon each triangle came from
    tri_mat: np.ndarray        # (T,) index into mat_names
    mat_names: list[str]
    expr_names: list[str]
    expr: np.ndarray           # (E, V, 3) movement of each expression
    ident: np.ndarray          # (100, V, 3) movement of each identity mode

    def frozen(self) -> np.ndarray:
        return np.array([name.startswith(FROZEN_PREFIXES) for name in self.expr_names])


def _read_vertices(path: Path) -> np.ndarray:
    rows = []
    with open(path, "rb") as handle:
        for line in handle:
            if line.startswith(b"v "):
                rows.append(line[2:])
    return np.array(b" ".join(rows).split(), dtype=np.float32).reshape(-1, 3)


def load_ict(source: Path, cache: Path) -> Head:
    """Read the OBJ files once (about ten seconds) and keep them as one array file."""
    source, cache = Path(source), Path(cache)
    if not cache.is_file():
        folder = source / "FaceXModel"
        if not (folder / "generic_neutral_mesh.obj").is_file():
            raise FileNotFoundError(
                f"ICT-FaceKit is not in {source}. Clone {ICT_REPOSITORY} there and check out {ICT_COMMIT[:8]} "
                "(docs/avatar-2026-11-14.md, 'Setting it up on another computer').")
        verts, uvs, faces, face_uv, materials, polygon, names, count = [], [], [], [], [], [], [], 0
        with open(folder / "generic_neutral_mesh.obj", "rb") as handle:
            for line in handle:
                if line.startswith(b"v "):
                    verts.append(line[2:])
                elif line.startswith(b"vt "):
                    uvs.append(line[3:])
                elif line.startswith(b"usemtl"):
                    names.append(line.split()[1].decode())
                elif line.startswith(b"f "):
                    corners = line[2:].split()
                    vi = [int(c.split(b"/")[0]) - 1 for c in corners]
                    ti = [int(c.split(b"/")[1]) - 1 for c in corners]
                    for k in range(1, len(vi) - 1):
                        faces.append([vi[0], vi[k], vi[k + 1]])
                        face_uv.append([ti[0], ti[k], ti[k + 1]])
                        materials.append(len(names) - 1)
                        polygon.append(count)
                    count += 1
        neutral = np.array(b" ".join(verts).split(), dtype=np.float32).reshape(-1, 3)
        expr_names = sorted(p.stem for p in folder.glob("*.obj")
                            if not p.stem.startswith("identity") and p.stem != "generic_neutral_mesh")
        expr = np.stack([_read_vertices(folder / f"{name}.obj") - neutral for name in expr_names])
        ident = np.stack([_read_vertices(folder / f"identity{i:03d}.obj") - neutral for i in range(100)])
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            cache, neutral=neutral, uv=np.array(b" ".join(uvs).split(), dtype=np.float32).reshape(-1, 2),
            tris=np.array(faces, np.int32), tri_uv=np.array(face_uv, np.int32), tri_mat=np.array(materials),
            tri_poly=np.array(polygon), mat_names=np.array(names), expr_names=np.array(expr_names),
            expr=expr.astype(np.float32), ident=ident.astype(np.float32))
    with np.load(cache) as data:
        # A cache written by the first exploration holds the same triangles under quad_* names; it is read as it
        # is instead of being rebuilt (found by Codex on 2026-11-14: the loader asked for names the file lacked).
        names = {wanted: wanted if wanted in data else old
                 for wanted, old in (("tris", "quads"), ("tri_uv", "quad_uv"), ("tri_mat", "quad_mat"))}
        missing = [name for name in (*names.values(), "neutral", "uv", "tri_poly", "mat_names", "expr_names", "expr",
                                     "ident") if name not in data]
        if missing:
            raise ValueError(f"The head model cache {cache} is incomplete (no {', '.join(missing)}). "
                             "Delete it; the next build writes it again.")
        return Head(data["neutral"].astype(np.float64), data[names["tris"]], data[names["tri_uv"]],
                    data["uv"].astype(np.float64), data["tri_poly"], data[names["tri_mat"]],
                    [str(n) for n in data["mat_names"]], [str(n) for n in data["expr_names"]],
                    data["expr"].astype(np.float64), data["ident"].astype(np.float64))


class Camera:
    """A photo's camera: at the origin, looking down -Z, `focal` pixels long."""

    NEAR, FAR = 20.0, 400.0

    def __init__(self, width: int, height: int, focal: float) -> None:
        self.width, self.height, self.focal = int(width), int(height), float(focal)

    def project(self, cam: np.ndarray) -> np.ndarray:
        return np.stack([self.width / 2 + self.focal * cam[..., 0] / -cam[..., 2],
                         self.height / 2 - self.focal * cam[..., 1] / -cam[..., 2]], axis=-1)

    def unproject(self, px: np.ndarray, z: np.ndarray) -> np.ndarray:
        return np.stack([(px[..., 0] - self.width / 2) * -z / self.focal,
                         -(px[..., 1] - self.height / 2) * -z / self.focal, z], axis=-1)

    def clip_matrix(self) -> np.ndarray:
        matrix = np.zeros((4, 4), np.float32)
        matrix[0, 0], matrix[1, 1] = 2 * self.focal / self.width, 2 * self.focal / self.height
        matrix[2, 2] = -(self.FAR + self.NEAR) / (self.FAR - self.NEAR)
        matrix[2, 3] = -2 * self.FAR * self.NEAR / (self.FAR - self.NEAR)
        matrix[3, 2] = -1
        return matrix


class Tracer:
    """Says which triangle is seen at each pixel (an OpenGL depth-tested draw, read back as numbers)."""

    def __init__(self) -> None:
        import moderngl

        self.gl = moderngl
        self.ctx = moderngl.create_context(standalone=True, require=330)
        self.program = self.ctx.program(vertex_shader="""
            #version 330
            in vec3 in_pos; in vec2 in_bary; in float in_tid; uniform mat4 clip;
            out vec2 v_bary; flat out float v_tid; out float v_z;
            void main() { gl_Position = clip * vec4(in_pos, 1.0); v_bary = in_bary; v_tid = in_tid; v_z = in_pos.z; }
            """, fragment_shader="""
            #version 330
            in vec2 v_bary; flat in float v_tid; in float v_z; out vec4 o;
            void main() { o = vec4(v_tid, v_bary, v_z); }""")

    def ids(self, points: np.ndarray, tris: np.ndarray, clip: np.ndarray, size: tuple[int, int]) -> np.ndarray:
        """(H, W, 4): triangle number in `tris`, two of its three weights, depth; -1 where nothing is seen."""
        ctx, gl = self.ctx, self.gl
        width, height = size
        self.program["clip"].write(np.asarray(clip, np.float32).T.tobytes())
        pos = points[tris].reshape(-1, 3).astype("f4")
        bary = np.tile(np.array([[1, 0], [0, 1], [0, 0]], "f4"), (len(tris), 1))
        number = np.repeat(np.arange(len(tris), dtype="f4"), 3)[:, None]
        vbo = ctx.buffer(np.hstack([pos, bary, number]).tobytes())
        vao = ctx.vertex_array(self.program, [(vbo, "3f 2f 1f", "in_pos", "in_bary", "in_tid")])
        texture = ctx.texture((width, height), 4, dtype="f4")
        depth = ctx.depth_renderbuffer((width, height))
        fbo = ctx.framebuffer([texture], depth)
        fbo.use()
        ctx.viewport = (0, 0, width, height)
        ctx.enable(gl.DEPTH_TEST)
        ctx.disable(gl.CULL_FACE | gl.BLEND)
        fbo.clear(-1.0, 0.0, 0.0, 0.0)
        vao.render()
        out = np.frombuffer(fbo.read(components=4, dtype="f4"), "f4").reshape(height, width, 4)[::-1].copy()
        for obj in (vao, vbo, fbo, texture, depth):
            obj.release()
        return out

    def shaded(self, points: np.ndarray, tris: np.ndarray, colours: np.ndarray, clip: np.ndarray,
               size: tuple[int, int]) -> np.ndarray:
        """A plain lit picture of the mesh (RGB), for the landmark finder to look at."""
        ctx, gl = self.ctx, self.gl
        width, height = size
        normals = vertex_normals(points, tris)
        program = ctx.program(vertex_shader="""
            #version 330
            in vec3 in_pos; in vec3 in_nor; in vec3 in_col; uniform mat4 clip; out vec3 v_nor; out vec3 v_col;
            void main() { gl_Position = clip * vec4(in_pos, 1.0); v_nor = in_nor; v_col = in_col; }""",
                              fragment_shader="""
            #version 330
            in vec3 v_nor; in vec3 v_col; out vec4 o;
            void main() {
                float light = 0.35 + 0.65 * max(dot(normalize(v_nor), normalize(vec3(0.25, 0.35, 1.0))), 0.0);
                o = vec4(v_col * light, 1.0);
            }""")
        program["clip"].write(np.asarray(clip, np.float32).T.tobytes())
        packed = np.hstack([points[tris].reshape(-1, 3), normals[tris].reshape(-1, 3), np.repeat(colours, 3, axis=0)])
        vbo = ctx.buffer(packed.astype("f4").tobytes())
        vao = ctx.vertex_array(program, [(vbo, "3f 3f 3f", "in_pos", "in_nor", "in_col")])
        texture = ctx.texture((width, height), 3)
        depth = ctx.depth_renderbuffer((width, height))
        fbo = ctx.framebuffer([texture], depth)
        fbo.use()
        ctx.viewport = (0, 0, width, height)
        ctx.enable(gl.DEPTH_TEST)
        ctx.disable(gl.CULL_FACE | gl.BLEND)
        fbo.clear(0.55, 0.6, 0.66, 1.0)
        vao.render()
        out = np.frombuffer(fbo.read(components=3), np.uint8).reshape(height, width, 3)[::-1].copy()
        for obj in (vao, vbo, fbo, texture, depth, program):
            obj.release()
        return out

    def close(self) -> None:
        self.ctx.release()


def vertex_normals(points: np.ndarray, tris: np.ndarray) -> np.ndarray:
    normals = np.zeros_like(points, dtype=np.float64)
    face = np.cross(points[tris[:, 1]] - points[tris[:, 0]], points[tris[:, 2]] - points[tris[:, 0]])
    for k in range(3):
        np.add.at(normals, tris[:, k], face)
    return normals / (np.linalg.norm(normals, axis=1, keepdims=True) + 1e-12)


def find_landmarks(image: Path, out_dir: Path, models: Path) -> dict:
    """Run MediaPipe in its own environment; returns the saved landmarks."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if not BUILD_PYTHON.is_file():
        raise FileNotFoundError(
            f"The face-building environment is missing ({BUILD_PYTHON}): a separate Python environment with "
            "MediaPipe (docs/avatar-2026-11-14.md, 'Setting it up on another computer').")
    result = subprocess.run([str(BUILD_PYTHON), str(ROOT / "scripts" / "avatar_landmarks.py"), str(image), str(out_dir),
                             str(models)], capture_output=True, text=True, timeout=300,
                            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
    if result.returncode:
        raise RuntimeError(f"Finding the face in {image.name} failed: {result.stderr.strip()[-400:]}")
    return json.loads((out_dir / "landmarks.json").read_text(encoding="utf-8"))


def surface_correspondences(head: Head, tracer: Tracer, work: Path, models: Path, size: int = 1024):
    """Where each of MediaPipe's 478 points lies on the head model: a triangle and three weights.

    The neutral head is drawn, MediaPipe looks at the drawing, and each point it reports is traced back to the
    surface it sits on. That ties MediaPipe's own idea of "corner of the mouth" to this mesh, with no hand-made table.
    """
    cache = work / "correspondences.npz"
    if cache.is_file():
        with np.load(cache) as data:
            return data["tri"], data["bary"]
    from PIL import Image

    colours = {"M_Face": (0.86, 0.66, 0.56), "M_BackHead": (0.86, 0.66, 0.56), "M_GumsTongue": (0.7, 0.3, 0.3),
               "M_Teeth": (0.92, 0.9, 0.85), "M_ScleraLeft": (0.95, 0.95, 0.95), "M_ScleraRight": (0.95, 0.95, 0.95),
               "M_IrisLeft": (0.2, 0.3, 0.45), "M_IrisRight": (0.2, 0.3, 0.45)}
    keep = np.array([head.mat_names[m] in colours for m in head.tri_mat])
    tris = head.tris[keep]
    tint = np.array([colours[head.mat_names[m]] for m in head.tri_mat[keep]], np.float32)
    face = head.neutral[:FACE[1]]
    centre_y = (face[:, 1].max() + face[:, 1].min()) / 2
    scale = 1.6 / (face[:, 1].max() - face[:, 1].min())
    clip = np.array([[scale, 0, 0, 0], [0, scale, 0, -centre_y * scale], [0, 0, -0.5 * scale, 0], [0, 0, 0, 1]], np.float32)
    picture = tracer.shaded(head.neutral, tris, tint, clip, (size, size))
    neutral_dir = work / "neutral"
    neutral_dir.mkdir(parents=True, exist_ok=True)
    Image.fromarray(picture).save(neutral_dir / "neutral.png")
    found = find_landmarks(neutral_dir / "neutral.png", neutral_dir, models)
    ids = tracer.ids(head.neutral, tris, clip, (size, size))
    original = np.nonzero(keep)[0]
    tri = np.full(478, -1)
    bary = np.zeros((478, 3))
    for i, (x, y, _z) in enumerate(found["points"]):
        px, py = int(round(x * size)), int(round(y * size))
        for radius in range(0, 7):
            y0, y1 = max(py - radius, 0), min(py + radius + 1, size)
            x0, x1 = max(px - radius, 0), min(px + radius + 1, size)
            window = ids[y0:y1, x0:x1]
            hit = np.argwhere(window[..., 0] >= 0)
            if len(hit):
                hy, hx = hit[np.abs(hit - [py - y0, px - x0]).sum(1).argmin()]
                best = window[hy, hx]
                tri[i] = original[int(round(best[0]))]
                bary[i] = (best[1], best[2], 1 - best[1] - best[2])
                break
    np.savez(cache, tri=tri, bary=bary)
    return tri, bary


def at_surface(field: np.ndarray, tris: np.ndarray, tri: np.ndarray, bary: np.ndarray) -> np.ndarray:
    """Values of a per-vertex field (..., V, 3) at surface points given as triangle + weights."""
    return (field[..., tris[tri], :] * bary[..., None]).sum(-2)


def polyline_offsets(points, a, axis, normal, length, samples=160):
    """A polyline as offsets from the line a -> a + axis * length, at evenly spaced places along it."""
    rel = points - a
    s, off = (rel @ axis) / length, rel @ normal
    order = np.argsort(s)
    return np.interp(np.linspace(0, 1, samples), s[order], off[order])


def mouth_frame(points: np.ndarray):
    """The line between the inner mouth corners: start, direction, the direction down the picture, length."""
    a, b = points[78], points[308]
    length = float(np.linalg.norm(b - a))
    axis = (b - a) / length
    normal = np.array([-axis[1], axis[0]])
    if normal[1] < 0:
        normal = -normal
    return a, axis, normal, length


def lip_line(photo_bgr: np.ndarray, points: np.ndarray, samples: int = 160, reach: float = 7.0):
    """Where the closed lips meet in the portrait.

    Returned as offsets (pixels, positive = down the picture) from the straight line between the inner mouth
    corners, at `samples` places along it, together with how far apart MediaPipe sees the lips (the same units).
    MediaPipe's inner-lip points give the place to within a few pixels; the line itself is the darkest row of
    pixels between the lips, searched `reach` pixels either side of that.
    """
    import cv2

    height, width = photo_bgr.shape[:2]
    a, axis, normal, length = mouth_frame(points)
    upper = polyline_offsets(points[INNER_UPPER], a, axis, normal, length, samples)
    lower = polyline_offsets(points[INNER_LOWER], a, axis, normal, length, samples)
    middle = (upper + lower) / 2
    lum = cv2.GaussianBlur(cv2.cvtColor(photo_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32), (0, 0), max(reach / 6, 0.8))
    offsets = np.linspace(-reach, reach, int(4 * reach) + 1)
    line = middle.copy()
    for i, s in enumerate(np.linspace(0, 1, samples)):
        at = a + axis * s * length + normal[None, :] * (middle[i] + offsets)[:, None]
        values = cv2.remap(lum, at[:, 0].astype(np.float32).reshape(1, -1), at[:, 1].astype(np.float32).reshape(1, -1),
                           cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).ravel()
        # the darkest place, but not one bought by walking far from where MediaPipe puts the lip line
        line[i] = middle[i] + offsets[int(np.argmin(values + 0.6 * np.abs(offsets)))]
    line = cv2.GaussianBlur(line.reshape(1, -1).astype(np.float32), (9, 1), 2.0,      # along the row
                            borderType=cv2.BORDER_REPLICATE).ravel().astype(np.float64)
    ends = np.minimum(np.linspace(0, 1, samples), np.linspace(1, 0, samples)) / 0.06
    line *= np.clip(ends, 0, 1)                       # the line runs into both corners
    return (a, axis, normal, length), line, float((lower - upper).max())


@dataclass
class Fit:
    rvec: np.ndarray
    t: np.ndarray
    alpha: np.ndarray
    beta: np.ndarray
    error_px: float
    used: int = 0


def landmark_normals(head: Head, tri: np.ndarray, bary: np.ndarray) -> np.ndarray:
    """The neutral head's surface normal at surface points (triangle + weights)."""
    drawn = (head.tris < USED_END).all(1)
    normals = vertex_normals(head.neutral, head.tris[drawn])
    out = (normals[head.tris[tri]] * bary[:, :, None]).sum(1)
    return out / (np.linalg.norm(out, axis=1, keepdims=True) + 1e-12)


def fit_views(head: Head, cameras: list[Camera], targets: list[np.ndarray], tri: np.ndarray, bary: np.ndarray,
              weights: np.ndarray, hints: list[np.ndarray], identity_modes: int = 50, shape_prior: float = 3.0,
              expression_prior: float = 6.0, facing_limit: float = -0.05, rounds: int = 3, log=print):
    """One head shape for all the photos, and a pose and a small expression for each.

    `targets[v]` are the pixels of the surface points (tri, bary) in photo v. A point counts in a photo only while
    the surface there faces that photo's camera (points on the far side of a turned head are MediaPipe's guess,
    not something it saw); which points face the camera is worked out again after each round. Every photo counts
    the same however large the face is in it. Returns the shape (identity weights) and one `Fit` per photo.
    """
    from scipy.optimize import least_squares
    from scipy.sparse import lil_matrix
    from scipy.spatial.transform import Rotation

    n_views, n_id = len(cameras), int(identity_modes)
    live = np.nonzero(~head.frozen())[0]
    n_live, n_points = len(live), len(tri)
    corners = head.tris[tri]
    base = (head.neutral[corners] * bary[:, :, None]).sum(1)
    by_ident = (head.ident[:n_id][:, corners, :] * bary[None, :, :, None]).sum(2)
    by_expr = (head.expr[live][:, corners, :] * bary[None, :, :, None]).sum(2)
    normal = landmark_normals(head, tri, bary)
    root = np.sqrt(weights)[:, None]
    per = 6 + n_live

    def split(x):
        return x[:n_id], x[n_id:].reshape(n_views, per)

    def pixels(v, alpha, row):
        pts = base + np.tensordot(alpha, by_ident, 1) + np.tensordot(row[6:], by_expr, 1)
        return cameras[v].project(pts @ Rotation.from_rotvec(row[:3]).as_matrix().T + row[3:6])

    def facing(row):
        return (normal @ Rotation.from_rotvec(row[:3]).as_matrix().T)[:, 2]

    # ---- a first pose for each photo, from the neutral head alone
    x = np.zeros(n_id + n_views * per)
    _alpha, rows = split(x)
    scale = np.ones(n_views)
    seen = np.ones((n_views, n_points), bool)
    for v in range(n_views):
        hint = Rotation.from_matrix(hints[v])
        starts = [hint.as_rotvec()]
        pitch, yaw, roll = hint.as_euler("xyz")
        if abs(yaw) > np.radians(35):
            # MediaPipe reads a profile as a head turned about 55 degrees with its far side squeezed in. Try the
            # photo as the profile it may be as well, and keep the reading that fits the points it would then see.
            starts.append(Rotation.from_euler("xyz", [pitch, np.sign(yaw) * np.radians(85), roll]).as_rotvec())
        best = None
        for start in starts:
            row = np.zeros(per)
            row[:3] = start
            for _ in range(4):
                pick = facing(row) > facing_limit
                turned = base[pick] @ Rotation.from_rotvec(row[:3]).as_matrix().T
                spread_px = np.linalg.norm(targets[v][pick] - targets[v][pick].mean(0), axis=1).mean()
                spread_cm = np.linalg.norm(turned[:, :2] - turned[:, :2].mean(0), axis=1).mean()
                tz = -cameras[v].focal * spread_cm / spread_px
                centre, middle = targets[v][pick].mean(0), turned.mean(0)
                row[3:6] = [(centre[0] - cameras[v].width / 2) * -tz / cameras[v].focal - middle[0],
                            -(centre[1] - cameras[v].height / 2) * -tz / cameras[v].focal - middle[1], tz]

                def pose_miss(z, v=v, pick=pick, row=row):
                    trial = row.copy()
                    trial[:6] = z
                    return ((pixels(v, np.zeros(n_id), trial) - targets[v])[pick] * root[pick]).ravel()

                row[:6] = least_squares(pose_miss, row[:6], method="lm", max_nfev=400).x
            pick = facing(row) > facing_limit
            miss = float(np.linalg.norm((pixels(v, np.zeros(n_id), row) - targets[v])[pick], axis=1).mean())
            if best is None or miss < best[0]:
                best = (miss, row)
        rows[v] = best[1]
        scale[v] = -rows[v, 5] / cameras[v].focal            # centimetres per pixel at the face
    scale = scale / scale[0]

    # ---- the shape, with every pose and expression, in rounds
    low = np.concatenate([np.full(n_id, -np.inf)] + [np.concatenate([[-np.pi] * 3, [-np.inf] * 3, np.zeros(n_live)])
                                                      for _ in range(n_views)])
    high = np.concatenate([np.full(n_id, np.inf)] + [np.concatenate([[np.pi] * 3, [np.inf] * 3, np.ones(n_live)])
                                                     for _ in range(n_views)])
    prior_weight = shape_prior * np.sqrt(n_views)
    for round_number in range(rounds):
        seen = np.stack([facing(rows[v]) > facing_limit for v in range(n_views)])
        counts = seen.sum(1)
        starts = np.concatenate([[0], np.cumsum(counts * 2)])

        def residual(x, seen=seen):
            alpha, rws = split(x)
            parts = [((pixels(v, alpha, rws[v]) - targets[v])[seen[v]] * root[seen[v]] * scale[v]).ravel()
                     for v in range(n_views)]
            return np.concatenate(parts + [prior_weight * alpha, expression_prior * rws[:, 6:].ravel()])

        n_rows = int(starts[-1]) + n_id + n_views * n_live
        sparsity = lil_matrix((n_rows, len(x)), dtype=np.int8)
        for v in range(n_views):
            sparsity[starts[v]:starts[v + 1], :n_id] = 1
            sparsity[starts[v]:starts[v + 1], n_id + v * per:n_id + (v + 1) * per] = 1
        for j in range(n_id):
            sparsity[starts[-1] + j, j] = 1
        for v in range(n_views):
            for j in range(n_live):
                sparsity[starts[-1] + n_id + v * n_live + j, n_id + v * per + 6 + j] = 1
        found = least_squares(residual, np.clip(x, low, high), jac_sparsity=sparsity, bounds=(low, high), method="trf",
                              x_scale="jac", max_nfev=60)
        x = found.x
        _alpha, rows = split(x)
        errors = [float(np.linalg.norm((pixels(v, _alpha, rows[v]) - targets[v])[seen[v]], axis=1).mean())
                  for v in range(n_views)]
        log(f"fit round {round_number + 1}: points used per photo {counts.tolist()}, "
            f"average miss {[round(e, 2) for e in errors]} px")

    alpha, rows = split(x)
    fits = []
    for v in range(n_views):
        beta = np.zeros(len(head.expr_names))
        beta[live] = rows[v, 6:]
        fits.append(Fit(rows[v, :3].copy(), rows[v, 3:6].copy(), alpha.copy(), beta, errors[v], int(seen[v].sum())))
    return alpha.copy(), fits
