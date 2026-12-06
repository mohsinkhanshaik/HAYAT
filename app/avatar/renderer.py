"""Drawing HAYAT's face with OpenGL, off screen.

A hidden OpenGL 3.3 context draws five things back to front: the backdrop, the two photo layers (body, then head),
what lies behind the skin (mouth, teeth, eyeballs), the skin of the face, and last the hair that falls over the
face. Every expression channel is a row of movements in one float texture; the vertex shader adds the active ones,
so a frame costs the computer a few dozen numbers, a handful of draws and one read-back of the finished picture.

On a laptop with two graphics chips, a hidden context made by python.exe lands on the integrated one, which is why
the face takes no video memory from the brain (measured on the owner's machine: AMD Radeon, not the RTX 5060).
`FaceRenderer.info` says which chip is drawing.

The context belongs to the thread that made it: create, draw and close a renderer on one thread.
"""
from __future__ import annotations

import math
from typing import Any
from dataclasses import dataclass, field

import numpy as np

from app.avatar.asset import (PART_EYE_L, PART_EYE_R, PART_EYE_SOCKET, PART_GUMS, PART_SKIN, PART_SOCKET,
                              PART_TEETH, PART_TONGUE, FaceAsset)

#: Most expression channels the shader adds in one frame; a talking, blinking, smiling face uses about a dozen.
MAX_ACTIVE = 24
DELTA_WIDTH = 4096
#: Texture units.
UNIT_PORTRAIT, UNIT_ATLAS, UNIT_DELTAS, UNIT_BACKDROP, UNIT_BODY, UNIT_COVER, UNIT_DEPTH = range(7)

_COMMON = """
uniform sampler2D deltas;
uniform int vertex_total;
uniform int vertex_base;
uniform int n_active;
uniform int active_channel[%d];
uniform float active_weight[%d];
uniform mat4 clip;
uniform mat3 head_rot;
uniform vec3 pivot;
uniform vec3 head_shift;
uniform vec4 view;
uniform float breath;

vec3 deform(vec3 rest) {
    vec3 p = rest;
    for (int i = 0; i < n_active; i++) {
        int idx = active_channel[i] * vertex_total + vertex_base + gl_VertexID;
        p += active_weight[i] * texelFetch(deltas, ivec2(idx %% %d, idx / %d), 0).xyz;
    }
    return p;
}

vec3 place(vec3 p, float head) {
    vec3 turned = head_rot * (p - pivot) + pivot + head_shift;
    p = mix(p, turned, head);
    p.y += breath * (1.0 - head) * 0.22;
    return p;
}

vec3 posed(vec3 rest, float head) {
    return place(deform(rest), head);
}

vec4 on_screen(vec3 p) {
    vec4 c = clip * vec4(p, 1.0);
    c.xy = c.xy * view.xy + view.zw * c.w;
    return c;
}
""" % (MAX_ACTIVE, MAX_ACTIVE, DELTA_WIDTH, DELTA_WIDTH)

_GLOW = """
uniform float glow;
vec3 lit(vec3 c) {
    // cyan lights in the picture, if it has any, brighten with the level of her voice
    float cyan = smoothstep(0.18, 0.5, c.b - c.r) * smoothstep(0.14, 0.42, c.g - c.r);
    return c + c * cyan * glow;
}
"""

RIG_VERTEX = "#version 330\n" + _COMMON + """
in vec3 in_pos; in vec2 in_uv; in vec2 in_uv2; in float in_vis; in float in_alpha;
in vec3 in_normal; in vec3 in_colour; in float in_part;
out vec2 v_uv; out vec2 v_uv2; out float v_vis; out float v_alpha; out vec3 v_normal; out vec3 v_colour;
out float v_depth; out vec3 v_local; out vec3 v_camera; out vec3 v_rest_normal; flat out int v_part;
void main() {
    v_local = deform(in_pos);
    vec3 p = place(v_local, 1.0);
    v_camera = p;
    gl_Position = on_screen(p);
    v_uv = in_uv; v_uv2 = in_uv2; v_vis = in_vis; v_alpha = in_alpha;
    v_normal = head_rot * in_normal; v_colour = in_colour; v_part = int(in_part + 0.5);
    v_rest_normal = in_normal;
    v_depth = in_pos.z;                       // at rest: what the photo saw
}
"""

_MATERIALS = "".join(f"const int {name} = {part};\n" for name, part in (
    ("SKIN", PART_SKIN), ("MOUTH", PART_SOCKET), ("TEETH", PART_TEETH), ("GUMS", PART_GUMS),
    ("TONGUE", PART_TONGUE), ("EYE_L", PART_EYE_L), ("EYE_R", PART_EYE_R), ("EYE_SOCKET", PART_EYE_SOCKET),
))

RIG_FRAGMENT = "#version 330\n" + _GLOW + _MATERIALS + """
uniform sampler2D portrait;
uniform sampler2D atlas;
uniform sampler2D cover;
uniform sampler2D rest_depth;
uniform vec2 depth_range;
uniform float mouth_light;
uniform float lip_gap;
uniform float lip_depth;
uniform vec3 lid_left;
uniform vec3 lid_right;
uniform vec4 aperture_mouth;
uniform vec4 aperture_left;
uniform vec4 aperture_right;
uniform vec3 crease_left;
uniform vec3 crease_right;
uniform vec2 pixel_uv;
uniform vec4 crop_uv;
uniform vec2 gaze;
in vec2 v_uv; in vec2 v_uv2; in float v_vis; in float v_alpha; in vec3 v_normal; in vec3 v_colour;
in float v_depth; in vec3 v_local; in vec3 v_camera; in vec3 v_rest_normal; flat in int v_part;
out vec4 colour;

vec2 photo_pixel() {
    return crop_uv.xy + gl_FragCoord.xy * pixel_uv * crop_uv.zw;
}

float aperture(vec4 bounds, vec2 pad) {
    vec2 p = photo_pixel();
    vec2 outside = max(bounds.xy - p, p - bounds.zw) / pad;
    return 1.0 - smoothstep(0.35, 1.0, max(outside.x, outside.y));
}

vec3 lid_colour(vec3 base, vec3 lid, vec4 bounds, vec3 rim_curve) {
    float amount = smoothstep(0.28, 0.92, lid.z);
    vec2 offset = v_uv - lid.xy;
    float region = (1.0 - smoothstep(0.037, 0.054, abs(offset.x)))
                 * smoothstep(-0.039, -0.025, offset.y)
                 * (1.0 - smoothstep(0.027, 0.040, offset.y));
    // Sample the skin below the lower lashes, preserving fine colour
    // variation without stretching the photographed eye through the lid.
    vec2 donor = vec2(v_uv.x, lid.y + 0.057 + offset.y * 0.35);
    vec3 skin = textureLod(portrait, donor, 1.25).rgb * vec3(0.96, 0.92, 0.92);
    float hair = texture(cover, donor).r;
    vec2 p = photo_pixel();
    float span = max(bounds.z - bounds.x, 0.001);
    float u = clamp((p.x - bounds.x) / span, 0.0, 1.0);
    float arch = 4.0 * u * (1.0 - u);
    float rim = mix(rim_curve.x, rim_curve.z, u) + arch * (rim_curve.y - (rim_curve.x + rim_curve.z) * 0.5);
    float crease = exp(-pow((p.y - rim) / 0.0022, 2.0)) * arch;
    skin *= 1.0 - 0.43 * crease * smoothstep(0.82, 0.97, lid.z);
    return mix(base, skin, amount * region * (1.0 - hair));
}
void main() {
    if (v_alpha <= 0.002) discard;
    float admission = 1.0;
    bool eyeball = v_part == EYE_L || v_part == EYE_R;
    if (eyeball || v_part == EYE_SOCKET) {
        admission = max(aperture(aperture_left, vec2(0.008, 0.008)),
                        aperture(aperture_right, vec2(0.008, 0.008)));
    } else if (v_part != SKIN) {
        admission = aperture(aperture_mouth, vec2(0.013, 0.016));
    }
    if (admission < 0.01) discard;
    vec3 seen = texture(portrait, v_uv).rgb;
    // The photo shows this point only if, at rest, it was the frontmost surface at its pixel; and where hair
    // lies over the face, the photo shows the hair, not the point. Elsewhere the atlas has its colour.
    float front = depth_range.x + texture(rest_depth, v_uv).r * depth_range.y;
    float vis = smoothstep(-0.22, -0.045, v_depth - front) * (1.0 - texture(cover, v_uv).r);
    vec3 hidden;
    if (v_part == TEETH || v_part == GUMS || v_part == TONGUE) {
        vec3 normal = normalize(v_normal);
        vec3 key = normalize(vec3(-0.32, 0.65, 0.74));
        float diffuse = max(dot(normal, key), 0.0);
        float deep = max(lip_depth - v_local.z, 0.0);
        bool enamel = v_part == TEETH;
        float occlusion = mix(1.0, enamel ? 0.46 : 0.32, smoothstep(0.1, 3.0, deep));
        float roughness = enamel ? 30.0 : 20.0;
        float shine = pow(max(dot(normal, normalize(key + normalize(-v_camera))), 0.0), roughness);
        vec3 diffuse_linear = v_colour * v_colour * (0.26 + 0.74 * diffuse);
        vec3 scatter = enamel ? vec3(0.028, 0.017, 0.010) : vec3(0.022, 0.005, 0.004);
        float incoming = mix(0.26, 1.0, smoothstep(0.14, 0.72, lip_gap));
        hidden = sqrt(max(vec3(0), (diffuse_linear + scatter + vec3(0.11 * shine))
                         * occlusion * mouth_light * incoming));
        vis = 0.0;
    } else if (v_part == MOUTH) {
        float deep = smoothstep(0.0, 3.4, lip_depth - v_local.z);
        vec2 span = max(aperture_mouth.zw - aperture_mouth.xy, vec2(0.001));
        vec2 inside = (photo_pixel() - aperture_mouth.xy) / span;
        float floor_light = smoothstep(0.35, 0.95, inside.y);
        float side_light = smoothstep(0.12, 0.50, abs(inside.x - 0.5));
        float reflected = 0.35 + 0.35 * floor_light + 0.18 * side_light;
        hidden = texture(atlas, v_uv2).rgb * reflected * mix(0.95, 0.31, deep) * mouth_light;
        vis = 0.0;
    } else {
        hidden = texture(atlas, v_uv2).rgb;
        if (eyeball) {
            float movement = v_part == EYE_L ? gaze.x : gaze.y;
            float turning = smoothstep(0.06, 0.54, movement);
            vec4 eye = v_part == EYE_L ? aperture_left : aperture_right;
            float lid_shadow = 1.0 - smoothstep(eye.y, eye.y + max(0.0001, 0.47 * (eye.w - eye.y)), photo_pixel().y);
            hidden *= 1.0 - 0.18 * lid_shadow * turning;
            vis *= 1.0 - turning;
        }
    }
    vec3 surface = mix(hidden, seen, vis);
    float alpha = v_alpha;
    if (v_part == SKIN) {
        surface = lid_colour(surface, lid_left, aperture_left, crease_left);
        surface = lid_colour(surface, lid_right, aperture_right, crease_right);
        // The photograph supplies continuous colour at the cheek/hairline.
        // Fade grazing or back-facing triangles into that layer.
        float facing = dot(normalize(v_normal), normalize(-v_camera));
        alpha *= smoothstep(0.05, 0.46, facing);
        vec3 key = normalize(vec3(-0.32, 0.65, 0.74));
        float moved_light = max(dot(normalize(v_normal), key), 0.0) - max(dot(normalize(v_rest_normal), key), 0.0);
        surface *= 1.0 + 0.16 * moved_light;
    }
    if (alpha < 0.002) discard;
    colour = vec4(lit(surface), alpha * admission);
}
"""

RELIEF_VERTEX = "#version 330\n" + _COMMON + """
in vec3 in_pos; in vec2 in_uv; in float in_head; in float in_layer; in float in_hair;
uniform vec2 hair_sway;      // centimetres the hair tips lag behind the head (a damped spring, app/avatar/animation.py)
uniform float hair_flutter;  // centimetres of the light ripple through the hair
uniform float hair_time;
out vec2 v_uv; flat out int v_layer;
void main() {
    vec3 p = posed(in_pos, in_head);
    // in_hair: 0 off the hair, small at the roots beside the face, 1 at the tips
    vec2 ripple = vec2(sin(hair_time * 2.3 + in_pos.y * 0.9 + in_pos.x * 0.4),
                       cos(hair_time * 1.9 + in_pos.x * 0.7 + in_pos.y * 0.3));
    p.xy += in_hair * (hair_sway + hair_flutter * ripple);
    gl_Position = on_screen(p);
    v_uv = in_uv; v_layer = int(in_layer + 0.5);
}
"""

RELIEF_FRAGMENT = "#version 330\n" + _GLOW + """
uniform sampler2D portrait;
uniform sampler2D body;
uniform float oblique;
in vec2 v_uv; flat in int v_layer;
out vec4 colour;
void main() {
    // layer 0 is the body (neck, shoulders, and what lies behind the head), layer 1 the head (hair, face)
    vec4 c = v_layer == 0 ? texture(body, v_uv) : texture(portrait, v_uv);
    if (v_layer == 1) c.a = mix(c.a, smoothstep(0.025, 0.97, c.a), oblique);
    colour = vec4(lit(c.rgb), c.a);
}
"""

HAIR_FRAGMENT = "#version 330\n" + _GLOW + """
uniform sampler2D portrait;
uniform sampler2D cover;
in vec2 v_uv; flat in int v_layer;
out vec4 colour;
void main() {
    // the hair that falls over the face, drawn over it
    float a = texture(cover, v_uv).r;
    if (v_layer != 1 || a < 0.004) discard;
    colour = vec4(lit(texture(portrait, v_uv).rgb), a);
}
"""

BACKDROP_VERTEX = """
#version 330
uniform vec4 view;
in vec2 in_xy;
out vec2 v_uv;
void main() {
    gl_Position = vec4(in_xy * view.xy + view.zw, 0.0, 1.0);
    v_uv = vec2(in_xy.x * 0.5 + 0.5, 0.5 - in_xy.y * 0.5);
}
"""

BACKDROP_FRAGMENT = """
#version 330
uniform sampler2D backdrop;
in vec2 v_uv;
out vec4 colour;
void main() { colour = vec4(texture(backdrop, v_uv).rgb, 1.0); }
"""


@dataclass
class FacePose:
    """One moment of the face: channel weights, where the head is turned, and two live levels."""

    weights: np.ndarray
    yaw: float = 0.0            # radians; positive turns the face to the viewer's right
    pitch: float = 0.0          # positive nods down
    roll: float = 0.0           # positive tilts the head to the viewer's right
    shift: tuple[float, float, float] = (0.0, 0.0, 0.0)   # centimetres
    breath: float = 0.0         # 0..1, shoulders
    glow: float = 0.0           # 0..1, the level of the voice
    mouth_light: float = 0.85   # how much light reaches the inside of the mouth
    hair_sway: tuple[float, float] = (0.0, 0.0)   # centimetres the hair tips lag behind the head's movement
    hair_flutter: float = 0.0   # centimetres of light ripple through the hair
    time: float = 0.0           # seconds, for the ripple
    extra: dict = field(default_factory=dict)

    def rotation(self) -> np.ndarray:
        cy, sy, cp, sp = math.cos(self.yaw), math.sin(self.yaw), math.cos(self.pitch), math.sin(self.pitch)
        cr, sr = math.cos(self.roll), math.sin(self.roll)
        turn = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
        nod = np.array([[1, 0, 0], [0, cp, sp], [0, -sp, cp]])
        tilt = np.array([[cr, sr, 0], [-sr, cr, 0], [0, 0, 1]])
        return (turn @ nod @ tilt).astype(np.float32)


def cover_crop(asset_size: tuple[int, int], out_size: tuple[int, int], centre=(0.5, 0.5), zoom: float = 1.0):
    """The part of the portrait (fractions x0, y0, x1, y1) that fills an output of this shape."""
    aw, ah = asset_size
    ow, oh = out_size
    want = ow / max(oh, 1)
    have = aw / ah
    width, height = (1.0, have / want) if want >= have else (want / have, 1.0)
    width, height = width / zoom, height / zoom
    x0 = min(max(centre[0] - width / 2, 0.0), 1.0 - width)
    y0 = min(max(centre[1] - height / 2, 0.0), 1.0 - height)
    return x0, y0, x0 + width, y0 + height


def kept_layout(program: Any, buffer: Any, fmt: str, *names: str) -> tuple:
    """A vertex layout of the attributes this driver kept; any it optimised away are skipped as padding bytes.

    in_vis reaches no shader output. AMD's compiler keeps such an input and NVIDIA's drops it, so on the NVIDIA GPU
    moderngl raised KeyError: 'in_vis' and the face never drew (red-team audit, 2026-11-22: image generation had used
    that GPU in the same process). The buffer's stride is unchanged either way.
    """
    parts: list[str] = []
    kept: list[str] = []
    for spec, name in zip(fmt.split(), names, strict=True):
        if program.get(name, None) is not None:
            parts.append(spec)
            kept.append(name)
        else:
            count = int(spec[:-1] or 1)
            parts.append(f"{count * {'f': 4, 'i': 4, 'u': 4}[spec[-1]]}x")
    return (buffer, " ".join(parts), *kept)


class _Dropped:
    """A uniform this driver's compiler removed because no shader output uses it: writing it changes nothing."""

    def write(self, data: Any) -> None:
        return None

    @property
    def value(self) -> None:
        return None

    @value.setter
    def value(self, data: Any) -> None:
        return None


_DROPPED = _Dropped()


def _uniform(program: Any, name: str) -> Any:
    """A program's uniform, or a stand-in when the driver optimised it away.

    NVIDIA's compiler also drops uniforms that reach no output: after kept_layout fixed the vertex inputs, the face
    failed on "program['breath']" with KeyError: 'breath' (red-team audit, 2026-11-22, final run).
    """
    found = program.get(name, None)
    return found if found is not None else _DROPPED


def face_crop(asset: FaceAsset, out_size: tuple[int, int], face_share: float = 0.5):
    """The part of the photo (fractions x0, y0, x1, y1) for a head-and-shoulders view of this shape.

    The face (its box from the build) takes `face_share` of the height and sits a little above the middle.
    """
    x0, y0, x1, y1 = asset.meta.get("face_box", (0.25, 0.15, 0.75, 0.85))
    aw, ah = asset.size
    ow, oh = out_size
    height = min((y1 - y0) / max(face_share, 0.05), 1.0)
    width = height * ah * ow / max(oh, 1) / aw
    if width > 1.0:                                   # wider than the photo: fit the width instead
        width, height = 1.0, aw * oh / max(ow, 1) / ah
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2 + 0.08 * height
    left = min(max(cx - width / 2, 0.0), 1.0 - width)
    top = min(max(cy - height / 2, 0.0), 1.0 - height)
    return left, top, left + width, top + height


class FaceRenderer:
    def __init__(self, asset: FaceAsset, size: tuple[int, int] = (480, 440), crop=None, samples: int = 4) -> None:
        import moderngl

        self._gl = moderngl
        self.asset = asset
        self._eye_uv = {side: asset.eye_uv(side) for side in ("L", "R")}
        self._blink_channel = {side: asset.channel(f"eyeBlink_{side}") for side in ("L", "R")}
        self._look_channels = [[index for index, name in enumerate(asset.channel_names)
                                if name.startswith("eyeLook") and name.endswith(f"_{side}")] for side in ("L", "R")]
        self.ctx = moderngl.create_context(standalone=True, require=330)
        self.info = {"vendor": self.ctx.info.get("GL_VENDOR", ""), "renderer": self.ctx.info.get("GL_RENDERER", ""),
                     "version": self.ctx.info.get("GL_VERSION", "")}
        self.samples = max(0, min(int(samples), int(self.ctx.info.get("GL_MAX_SAMPLES", 0) or 0)))
        self._targets = None
        self._load_textures()
        self._load_geometry()
        self.resize(size, crop)

    # ------------------------------------------------------------------ set-up

    def _texture(self, image, components: int, mipmaps: bool = True):
        texture = self.ctx.texture(image.size, components, image.tobytes())
        if mipmaps:
            texture.build_mipmaps()
            texture.filter = (self._gl.LINEAR_MIPMAP_LINEAR, self._gl.LINEAR)
        else:
            texture.filter = (self._gl.LINEAR, self._gl.LINEAR)
        texture.repeat_x = texture.repeat_y = False
        return texture

    def _load_textures(self) -> None:
        from PIL import Image

        folder = self.asset.folder
        self.portrait = self._texture(Image.open(folder / "portrait.png").convert("RGBA"), 4)
        self.portrait.anisotropy = min(4.0, float(self.ctx.info.get("GL_MAX_TEXTURE_MAX_ANISOTROPY", 1.0) or 1.0))
        self.body = self._texture(Image.open(folder / "body.png").convert("RGBA"), 4)
        self.cover = self._texture(Image.open(folder / "cover.png").convert("L"), 1)
        depth = np.asarray(Image.open(folder / "rest_depth.png"), dtype=np.uint16)
        self.rest_depth = self.ctx.texture((depth.shape[1], depth.shape[0]), 1, depth.tobytes(), dtype="nu2")
        self.rest_depth.filter = (self._gl.NEAREST, self._gl.NEAREST)
        self.rest_depth.repeat_x = self.rest_depth.repeat_y = False
        atlas = Image.open(folder / "atlas.png").convert("RGB").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        self.atlas = self._texture(atlas, 3)
        self.atlas.anisotropy = self.portrait.anisotropy
        self.backdrop = self._texture(Image.open(folder / "backdrop.png").convert("RGB"), 3, mipmaps=False)

    def _load_geometry(self) -> None:
        ctx, asset = self.ctx, self.asset
        rig, relief = asset.rig, asset.relief
        n_rig, n_relief = len(rig["pos"]), len(relief["pos"])
        total, channels = n_rig + n_relief, asset.channel_count
        rows = math.ceil(channels * total / DELTA_WIDTH)
        table = np.zeros((rows * DELTA_WIDTH, 3), np.float16)
        for k in range(channels):
            table[k * total:k * total + n_rig] = rig["delta"][k]
            table[k * total + n_rig:(k + 1) * total] = relief["delta"][k]
        self.deltas = ctx.texture((DELTA_WIDTH, rows), 3, table.tobytes(), dtype="f2")
        self.deltas.filter = (self._gl.NEAREST, self._gl.NEAREST)

        self.rig_program = ctx.program(vertex_shader=RIG_VERTEX, fragment_shader=RIG_FRAGMENT)
        self.relief_program = ctx.program(vertex_shader=RELIEF_VERTEX, fragment_shader=RELIEF_FRAGMENT)
        self.hair_program = ctx.program(vertex_shader=RELIEF_VERTEX, fragment_shader=HAIR_FRAGMENT)
        self.backdrop_program = ctx.program(vertex_shader=BACKDROP_VERTEX, fragment_shader=BACKDROP_FRAGMENT)
        packed = np.hstack([rig["pos"], rig["uv_photo"], rig["uv_atlas"], rig["vis"][:, None], rig["alpha"][:, None],
                            rig["normal"], rig["colour"], rig["part"][:, None].astype(np.float32)]).astype("f4")
        self._rig_vbo = ctx.buffer(packed.tobytes())
        behind = int(asset.meta["behind_triangles"])
        self._behind_ibo = ctx.buffer(rig["tris"][:behind].astype("u4").tobytes())
        self._skin_ibo = ctx.buffer(rig["tris"][behind:].astype("u4").tobytes())
        layout = [kept_layout(self.rig_program, self._rig_vbo, "3f 2f 2f 1f 1f 3f 3f 1f", "in_pos", "in_uv", "in_uv2",
                              "in_vis", "in_alpha", "in_normal", "in_colour", "in_part")]
        self.behind = ctx.vertex_array(self.rig_program, layout, index_buffer=self._behind_ibo)
        self.skin = ctx.vertex_array(self.rig_program, layout, index_buffer=self._skin_ibo)
        layer = relief["layer"].astype(np.float32)
        hair = relief.get("hair", np.zeros(len(layer), np.float32)).astype(np.float32)
        packed = np.hstack([relief["pos"], relief["uv"], relief["w"][:, None], layer[:, None], hair[:, None]]).astype("f4")
        self._relief_vbo = ctx.buffer(packed.tobytes())
        self._relief_ibo = ctx.buffer(relief["tris"].astype("u4").tobytes())
        relief_names = ("in_pos", "in_uv", "in_head", "in_layer", "in_hair")
        relief_layout = [kept_layout(self.relief_program, self._relief_vbo, "3f 2f 1f 1f 1f", *relief_names)]
        self.relief = ctx.vertex_array(self.relief_program, relief_layout, index_buffer=self._relief_ibo)
        head_tris = relief["tris"][(layer[relief["tris"]] > 0.5).all(1)]
        self._hair_ibo = ctx.buffer(head_tris.astype("u4").tobytes())
        hair_layout = [kept_layout(self.hair_program, self._relief_vbo, "3f 2f 1f 1f 1f", *relief_names)]
        self.hair = ctx.vertex_array(self.hair_program, hair_layout, index_buffer=self._hair_ibo)
        self._quad_vbo = ctx.buffer(np.array([-1, -1, 1, -1, -1, 1, 1, 1], "f4").tobytes())
        self.quad = ctx.vertex_array(self.backdrop_program, [(self._quad_vbo, "2f", "in_xy")])

        clip = asset.clip_matrix().T.tobytes()
        pivot = tuple(float(v) for v in asset.meta["pivot"])
        lips = asset.meta["probe"]
        lip_depth = float(rig["pos"][[lips["lip_upper"], lips["lip_lower"]], 2].mean())
        self.programs = (self.rig_program, self.relief_program, self.hair_program)
        for program, base in zip(self.programs, (0, n_rig, n_rig), strict=True):
            _uniform(program, "clip").write(clip)
            _uniform(program, "pivot").value = pivot
            _uniform(program, "vertex_total").value = total
            _uniform(program, "vertex_base").value = base
            _uniform(program, "deltas").value = UNIT_DELTAS
            _uniform(program, "portrait").value = UNIT_PORTRAIT
        _uniform(self.rig_program, "atlas").value = UNIT_ATLAS
        _uniform(self.rig_program, "cover").value = UNIT_COVER
        _uniform(self.rig_program, "rest_depth").value = UNIT_DEPTH
        _uniform(self.rig_program, "depth_range").value = tuple(float(v) for v in asset.meta["rest_depth_range"])
        _uniform(self.rig_program, "lip_depth").value = lip_depth
        _uniform(self.relief_program, "body").value = UNIT_BODY
        _uniform(self.hair_program, "cover").value = UNIT_COVER
        _uniform(self.backdrop_program, "backdrop").value = UNIT_BACKDROP

    def resize(self, size: tuple[int, int], crop=None) -> None:
        """Change the output size and, optionally, which part of the portrait is shown (x0, y0, x1, y1 fractions)."""
        width, height = max(16, int(size[0])), max(16, int(size[1]))
        ctx = self.ctx
        if self._targets:
            for obj in self._targets:
                obj.release()
        colour = ctx.renderbuffer((width, height), 3, samples=self.samples)
        depth = ctx.depth_renderbuffer((width, height), samples=self.samples)
        self._draw = ctx.framebuffer([colour], depth)
        resolved = ctx.texture((width, height), 3)
        self._resolve = ctx.framebuffer([resolved])
        self._targets = (self._draw, colour, depth, self._resolve, resolved)
        self.size = (width, height)
        self.crop = tuple(crop) if crop else cover_crop(self.asset.size, self.size)
        x0, y0, x1, y1 = self.crop
        _uniform(self.rig_program, "pixel_uv").value = (1.0 / width, 1.0 / height)
        _uniform(self.rig_program, "crop_uv").value = (x0, y0, x1 - x0, y1 - y0)
        sx, sy = 1.0 / (x1 - x0), 1.0 / (y1 - y0)
        xc, yc = x0 + x1 - 1.0, 1.0 - (y0 + y1)
        # y is flipped so the picture is read back top row first
        self._view = (sx, -sy, -xc * sx, yc * sy)

    # ------------------------------------------------------------------ drawing

    def render(self, pose: FacePose) -> bytes:
        """Draw one pose; returns width*height RGB bytes, top row first."""
        gl, ctx = self._gl, self.ctx
        weights = np.asarray(pose.weights, dtype=np.float32)
        active = np.nonzero(np.abs(weights) > 1e-4)[0]
        if len(active) > MAX_ACTIVE:
            active = active[np.argsort(-np.abs(weights[active]))[:MAX_ACTIVE]]
        channels = np.zeros(MAX_ACTIVE, "i4")
        amounts = np.zeros(MAX_ACTIVE, "f4")
        channels[:len(active)] = active
        amounts[:len(active)] = weights[active]
        rotation = pose.rotation()
        rotation_bytes = rotation.T.tobytes()
        for program in self.programs:
            _uniform(program, "n_active").value = int(len(active))
            _uniform(program, "active_channel").write(channels.tobytes())
            _uniform(program, "active_weight").write(amounts.tobytes())
            _uniform(program, "head_rot").write(rotation_bytes)
            _uniform(program, "head_shift").value = tuple(float(v) for v in pose.shift)
            _uniform(program, "view").value = self._view
            _uniform(program, "breath").value = float(pose.breath)
            _uniform(program, "glow").value = float(pose.glow)
        _uniform(self.rig_program, "mouth_light").value = float(pose.mouth_light)
        _uniform(self.rig_program, "gaze").value = tuple(float(np.max(np.abs(weights[indices]), initial=0.0))
                                               for indices in self._look_channels)
        effective = np.zeros_like(weights)
        effective[active] = amounts[:len(active)]
        _uniform(self.rig_program, "lip_gap").value = self.asset.lip_gap(effective)
        bounds, curves = self.asset.aperture_projection(effective, rotation, pose.shift)
        for name, box in zip(("mouth", "left", "right"), bounds, strict=True):
            _uniform(self.rig_program, f"aperture_{name}").value = tuple(float(number) for number in box)
        for name, curve in zip(("left", "right"), curves, strict=True):
            _uniform(self.rig_program, f"crease_{name}").value = tuple(float(number) for number in curve)
        for uniform, side in (("lid_left", "L"), ("lid_right", "R")):
            _uniform(self.rig_program, uniform).value = (*self._eye_uv[side], float(weights[self._blink_channel[side]]))
        for program in (self.relief_program, self.hair_program):
            _uniform(program, "hair_sway").value = (float(pose.hair_sway[0]), float(pose.hair_sway[1]))
            _uniform(program, "hair_flutter").value = float(pose.hair_flutter)
            _uniform(program, "hair_time").value = float(pose.time % 10_000.0)
        _uniform(self.backdrop_program, "view").value = self._view
        _uniform(self.relief_program, "oblique").value = min(1.0, max(0.0, (abs(pose.yaw) - 0.045) / 0.20))

        self._draw.use()
        ctx.viewport = (0, 0, *self.size)
        self._draw.clear(0.02, 0.03, 0.05, 1.0, depth=1.0)
        for texture, unit in ((self.portrait, UNIT_PORTRAIT), (self.atlas, UNIT_ATLAS), (self.deltas, UNIT_DELTAS),
                              (self.backdrop, UNIT_BACKDROP), (self.body, UNIT_BODY), (self.cover, UNIT_COVER),
                              (self.rest_depth, UNIT_DEPTH)):
            texture.use(unit)
        ctx.disable(gl.DEPTH_TEST | gl.CULL_FACE | gl.BLEND)
        self.quad.render(gl.TRIANGLE_STRIP)
        ctx.enable(gl.BLEND)
        ctx.blend_func = (gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA)
        self.relief.render()
        ctx.enable(gl.DEPTH_TEST)
        self.behind.render()
        self.skin.render()
        ctx.disable(gl.DEPTH_TEST)
        self.hair.render()
        ctx.copy_framebuffer(self._resolve, self._draw)
        return self._resolve.read(components=3)

    def frame(self, pose: FacePose):
        """The same as a PIL image."""
        from PIL import Image

        return Image.frombuffer("RGB", self.size, self.render(pose), "raw", "RGB", 0, 1)

    def close(self) -> None:
        ctx, self.ctx = self.ctx, None
        if ctx is not None:
            ctx.release()

    def eye_parts(self) -> tuple[int, int]:
        return PART_EYE_L, PART_EYE_R
