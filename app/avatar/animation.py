"""What HAYAT's face does over time, frame by frame.

`FaceAnimator.pose(t, cue)` turns a moment and what is going on (`Cue`) into a `FacePose` for the renderer. The face is
built in layers that add up, so she can speak while smiling, blink while thinking, or turn her head while her hair
follows:

1. **expression**: the one asked for (held from the expression library, app/avatar/library.py), else the face for
   the sentence she is saying, else a gentle face for the conversation's mood. Changes blend over about a quarter
   of a second, never jump;
2. **gestures**: one-shot movements (a nod, a wink, a yawn) on top, several at once if asked;
3. **speech**: the mouth from the mouth track of the sentence being spoken, opened wider when the voice is louder;
   speech shares control with the expression, with lip closures given precedence over jaw opening;
4. **life**: blinks at a person's rate, the small jumps of the eyes, a slow drift of the head, small nods with the
   stresses of her speech and while someone talks to her, breathing, and now and then a micro-expression;
5. **the person in front of her**: her eyes and head follow the pointer, a click gets an eyebrow flash and a smile,
   dragging turns her head, a finished request a small nod;
6. **hair**: the tips lag behind the head's movement on a damped spring and ripple lightly, cheaper than simulating
   strands and close to it at this size.

Every autonomous layer can be switched off (app/avatar/director.py settings). Randomness comes from a seeded
generator, so a test sees the same face for the same seed. States follow what HAYAT is really doing (speaking,
working on a request, hearing the microphone), and the faces are displays, not evidence of feelings.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from app.avatar.library import BY_NAME, IDLE_MICRO, MOOD_FACES, Frame
from app.avatar.renderer import FacePose
from app.avatar.visemes import NAMES as VISEME_NAMES, MouthTrack, shape_table

DEG = math.pi / 180
#: Largest head turn the animation uses (radians); the photo layers start to tear beyond about 8 degrees.
MAX_YAW, MAX_PITCH, MAX_ROLL = 5.5 * DEG, 4.0 * DEG, 3.0 * DEG
#: Leaning toward or away from the viewer, centimetres.
MAX_LEAN = 3.0
#: Seconds an expression takes to blend into the next (time constant).
BLEND = 0.22
#: Everything on by default (the director's settings switch them).
DEFAULT_SETTINGS = {"blink": True, "gaze": True, "head": True, "breath": True, "hair": True, "micro": True,
                    "pointer": True, "mood": True, "speech_faces": True, "chat_faces": True}
_MOUTH = ("jaw", "mouth", "tongue", "cheekPuff")
_CLOSURE = VISEME_NAMES.index("A")


@dataclass
class Cue:
    """What is going on at one moment."""

    speaking: bool = False
    level: float = 0.0                  # loudness of her voice, 0..1
    track: MouthTrack | None = None     # mouth cues of the sentence being spoken
    elapsed: float = 0.0                # seconds since that sentence's sound started
    hearing: float = 0.0                # loudness of the microphone, 0..1 (someone talking to her)
    thinking: bool = False              # working on a request
    mood: str = "neutral"
    look_at: tuple[float, float] | None = None   # the viewer's pointer relative to her eyes, -1..1 (x right, y up)
    turn: tuple[float, float] = (0.0, 0.0)       # yaw, pitch (radians) the viewer is turning her head to
    poked_at: float = -1e9              # when the viewer last clicked her
    done_at: float = -1e9               # when HAYAT last finished a request
    direction: dict = field(default_factory=dict)   # the director's state: held, gestures, speech face, settings


def _smooth_noise(t: float, phases: np.ndarray, rates: tuple[float, ...]) -> float:
    """A slow, smooth wobble between about -1 and 1 (three sines at unrelated rates)."""
    return float(sum(math.sin(2 * math.pi * rate * t + phase) for rate, phase in zip(rates, phases, strict=True))
                 / len(rates) * 1.6)


class FaceAnimator:
    BLINK_CLOSE, BLINK_HOLD, BLINK_OPEN = 0.075, 0.035, 0.13

    def __init__(self, channel_names: list[str], seed: int | None = None) -> None:
        self.names = list(channel_names)
        self.index = {name: i for i, name in enumerate(self.names)}
        self.rng = np.random.default_rng(seed)
        self.shapes = shape_table(self.names)
        self.mouth_mask = np.array([name.startswith(_MOUTH) for name in self.names], np.float32)
        self.open_mask = np.array([name.startswith(("jawOpen", "mouthUpperUp", "mouthLowerDown", "tongue"))
                                   for name in self.names], np.float32)
        self.phases = self.rng.uniform(0, 2 * math.pi, size=(4, 3))
        self.blinks: list[float] = []
        self.next_blink = float(self.rng.uniform(0.8, 3.0))
        self.gaze = np.zeros(2)                          # x: her left (viewer's right) +, y: up +
        self.gaze_target = np.zeros(2)
        self.next_saccade = float(self.rng.uniform(0.4, 1.5))
        self.nod_until, self.next_nod = -1.0, float(self.rng.uniform(3, 6))
        self.level = 0.0
        self.emphasis = 0.0
        self.mouth = np.zeros(len(self.names), np.float32)
        self.was_speaking = False
        self.turned = np.zeros(2)
        # the blended expression layer
        self.expr = np.zeros(len(self.names), np.float32)
        self.expr_head = np.zeros(3)                     # yaw, pitch, roll in degrees
        self.expr_gaze = np.zeros(2)
        self.expr_gaze_weight = 0.0
        self.expr_lean = 0.0
        self._static: dict[str, np.ndarray] = {}
        self._idle_micro: list[tuple[str, float]] = []   # (gesture name, start)
        self.next_micro = float(self.rng.uniform(6.0, 12.0))
        self.idle_since = 0.0
        # hair on a damped spring
        self.hair = np.zeros(2)
        self.hair_velocity = np.zeros(2)
        self.last_head = np.zeros(2)
        self.last_t: float | None = None

    def vector(self, weights: dict[str, float]) -> np.ndarray:
        out = np.zeros(len(self.names), np.float32)
        for name, weight in weights.items():
            for channel in ((name,) if name in self.index else (name + "_L", name + "_R")):
                if channel in self.index:
                    out[self.index[channel]] += weight
        return out

    def _add(self, out: np.ndarray, name: str, amount: float) -> None:
        for channel in ((name,) if name in self.index else (name + "_L", name + "_R")):
            if channel in self.index:
                out[self.index[channel]] += amount

    def _frame_vector(self, name: str, frame: Frame, static: bool) -> np.ndarray:
        if static:
            found = self._static.get(name)
            if found is None:
                found = self._static[name] = self.vector(frame.weights)
            return found
        return self.vector(frame.weights)

    # ------------------------------------------------------------------ parts

    def _blink_amount(self, t: float, cue: Cue, enabled: bool) -> float:
        if enabled and t >= self.next_blink:
            self.blinks.append(t)
            if self.rng.random() < 0.12:                 # now and then, two in a row
                self.blinks.append(t + 0.32)
            gap = float(np.clip(self.rng.exponential(2.9), 1.0, 7.5))
            self.next_blink = t + (gap * 0.8 if cue.speaking else gap)
        amount, keep = 0.0, []
        length = self.BLINK_CLOSE + self.BLINK_HOLD + self.BLINK_OPEN
        for start in self.blinks:
            u = t - start
            if u > length:
                continue
            keep.append(start)
            if u < 0:
                continue
            if u < self.BLINK_CLOSE:
                value = math.sin(0.5 * math.pi * u / self.BLINK_CLOSE)
            elif u < self.BLINK_CLOSE + self.BLINK_HOLD:
                value = 1.0
            else:
                value = 0.5 + 0.5 * math.cos(math.pi * (u - self.BLINK_CLOSE - self.BLINK_HOLD) / self.BLINK_OPEN)
            amount = max(amount, value)
        self.blinks = keep
        return amount

    def _gaze(self, t: float, dt: float, cue: Cue, settings: dict) -> None:
        look_at = cue.look_at if settings["pointer"] else None
        if look_at is not None and not cue.thinking:
            # following the pointer: a jump when it is far from where she looks, small corrections otherwise
            target = np.clip(np.array(look_at, dtype=float) * 0.42, -0.42, 0.42)
            if np.linalg.norm(target - self.gaze_target) > 0.06 or t >= self.next_saccade:
                if np.linalg.norm(target - self.gaze_target) > 0.3 and self.rng.random() < 0.2 and settings["blink"]:
                    self.blinks.append(t)
                self.gaze_target = target + self.rng.normal(0, 0.012, 2)
                self.next_saccade = t + float(self.rng.uniform(0.25, 0.7))
        elif t >= self.next_saccade:
            if cue.thinking and settings["gaze"]:
                # recalling: up and to one side, and back to the viewer now and then
                if self.rng.random() < 0.75:
                    target = np.array([self.rng.choice([-1.0, 1.0]) * self.rng.uniform(0.25, 0.4),
                                       self.rng.uniform(0.2, 0.38)])
                else:
                    target = np.zeros(2)
                wait = self.rng.uniform(0.9, 2.2)
            elif cue.speaking and settings["gaze"]:
                # speakers glance away briefly, mostly at the start of a thought, and come back
                target = (self.rng.normal(0, [0.16, 0.08]) if self.rng.random() < 0.3
                          else self.rng.normal(0, [0.04, 0.03]))
                wait = self.rng.uniform(0.6, 1.8)
            elif settings["gaze"]:
                target = self.rng.normal(0, [0.05, 0.035])      # holding the gaze: small jumps between the eyes
                wait = self.rng.uniform(0.5, 2.0)
            else:
                target, wait = np.zeros(2), 1.0
            if np.linalg.norm(target - self.gaze_target) > 0.22 and self.rng.random() < 0.35 and settings["blink"]:
                self.blinks.append(t)                            # a big glance often carries a blink
            self.gaze_target = np.clip(target, -0.45, 0.45)
            self.next_saccade = t + float(wait)
        # an expression that looks somewhere (thinking, a side glance) pulls the eyes there
        target = self.gaze_target * (1 - self.expr_gaze_weight) + self.expr_gaze * self.expr_gaze_weight
        self.gaze += (target - self.gaze) * (-math.expm1(-dt / 0.032))

    def _head(self, t: float, dt: float, cue: Cue, settings: dict) -> tuple[float, float, float]:
        alive = 1.0 if settings["head"] else 0.0
        n = [_smooth_noise(t, self.phases[k], (0.07, 0.13, 0.23)) for k in range(3)]
        yaw, pitch, roll = alive * 2.0 * DEG * n[0], alive * 1.2 * DEG * n[1], alive * 1.0 * DEG * n[2]
        # stresses of her own speech: a quick rise in loudness becomes a small nod that eases off
        rise = max(0.0, cue.level - self.level) if cue.speaking else 0.0
        self.emphasis = max(self.emphasis * math.exp(-dt / 0.35), min(1.0, rise * 3.0))
        self.level += (cue.level - self.level) * min(1.0, dt / 0.08)
        if cue.speaking:
            yaw += alive * 1.6 * DEG * _smooth_noise(t, self.phases[3], (0.31, 0.47, 0.71))
            pitch += alive * 2.2 * DEG * self.emphasis
        # listening: a slow nod now and then while someone is talking
        if cue.hearing > 0.12 and not cue.speaking and t >= self.next_nod:
            self.nod_until, self.next_nod = t + 0.7, t + float(self.rng.uniform(3.5, 7.0))
        if t < self.nod_until:
            pitch += alive * 2.6 * DEG * math.sin(math.pi * (1 - (self.nod_until - t) / 0.7))
        if cue.thinking:
            pitch -= 1.2 * DEG                                     # chin up a little
            roll += 1.5 * DEG * (1 if self.gaze_target[0] >= 0 else -1)
        # the head goes a little way after the eyes when she follows the pointer, and where she is turned to
        look_at = cue.look_at if settings["pointer"] else None
        follow = np.zeros(2) if look_at is None else np.clip(np.array(look_at, dtype=float), -1, 1)
        want = np.array([3.2 * DEG * follow[0] + cue.turn[0], -2.4 * DEG * follow[1] + cue.turn[1]])
        self.turned += (want - self.turned) * min(1.0, dt / 0.25)
        yaw, pitch = yaw + float(self.turned[0]), pitch + float(self.turned[1])
        # a click: head back a touch with the eyebrow flash; a finished request: a small nod
        pitch -= 1.4 * DEG * self._flash(t - cue.poked_at)
        since = t - cue.done_at
        if 0 <= since < 0.8:
            pitch += 2.4 * DEG * math.sin(math.pi * since / 0.8)
        return yaw, pitch, roll

    @staticmethod
    def _flash(u: float) -> float:
        """An eyebrow flash: up in 0.15 s, held briefly, down over about half a second (0..1)."""
        if u < 0 or u > 1.4:
            return 0.0
        if u < 0.15:
            return math.sin(0.5 * math.pi * u / 0.15)
        return math.exp(-max(0.0, u - 0.3) / 0.25) if u >= 0.3 else 1.0

    def _expression_target(self, t: float, cue: Cue, settings: dict):
        """The expression asked for now: (preset name, intensity, seconds since it began) or None."""
        held = cue.direction.get("held")
        if held:
            name, intensity, since = held
            return name, intensity, t - since
        speech = cue.direction.get("speech")
        if speech and cue.speaking and settings["speech_faces"]:
            name, intensity, start, end = speech
            if start - 0.2 <= t <= end:
                return name, intensity, t - start
        chat = cue.direction.get("chat")
        if chat and not cue.speaking and not cue.thinking and settings["chat_faces"]:
            name, intensity, start, end = chat
            if start <= t <= end:
                return name, intensity, t - start
        if settings["mood"]:
            name, intensity = MOOD_FACES.get(cue.mood, MOOD_FACES["neutral"])
            return name, intensity, t
        return None

    def _gestures(self, t: float, cue: Cue, settings: dict) -> list[tuple[str, float, float]]:
        """Gestures under way: (name, intensity, seconds since start), asked-for ones and idle micro-expressions."""
        out = []
        for _serial, name, intensity, start in cue.direction.get("gestures", ()):
            preset = BY_NAME.get(name)
            if preset is not None and 0 <= t - start <= preset.duration:
                out.append((name, intensity, t - start))
        idle = not cue.speaking and not cue.thinking and not cue.direction.get("held") and cue.hearing <= 0.12
        if settings["micro"] and idle and t >= self.next_micro:
            names = [name for name, weight in IDLE_MICRO for _ in range(weight)]
            if names:
                self._idle_micro.append((str(self.rng.choice(names)), t))
            self.next_micro = t + float(self.rng.uniform(7.0, 16.0))
        keep = []
        for name, start in self._idle_micro:
            if t - start <= BY_NAME[name].duration:
                keep.append((name, start))
                out.append((name, 0.4, t - start))
        self._idle_micro = keep
        return out

    def _hair(self, dt: float, yaw: float, pitch: float, settings: dict) -> tuple[tuple[float, float], float]:
        if not settings["hair"]:
            self.hair[:] = 0
            self.hair_velocity[:] = 0
            self.last_head = np.array([yaw, pitch])
            return (0.0, 0.0), 0.0
        head = np.array([yaw, pitch])
        rate = (head - self.last_head) / max(dt, 1e-3)
        self.last_head = head
        # the tips lag the head: a turn to her right swings them the other way, then they settle (about 1 Hz)
        target = np.clip(np.array([-rate[0] * 1.1, rate[1] * 0.7]), -0.6, 0.6)
        stiffness, damping = 40.0, 8.5
        self.hair_velocity += (stiffness * (target - self.hair) - damping * self.hair_velocity) * dt
        self.hair += self.hair_velocity * dt
        self.hair = np.clip(self.hair, -0.7, 0.7)
        flutter = min(0.12, 0.03 + 0.12 * float(np.linalg.norm(rate)))
        return (float(self.hair[0]), float(self.hair[1])), flutter

    # ------------------------------------------------------------------ the pose

    def pose(self, t: float, cue: Cue) -> FacePose:
        if self.last_t is None:
            self.next_blink += t
            self.next_saccade += t
            self.next_nod += t
            self.next_micro += t
            self.idle_since = t
        dt = 1 / 30 if self.last_t is None else float(np.clip(t - self.last_t, 0.0, 0.25))
        self.last_t = t
        settings = {**DEFAULT_SETTINGS, **{k: v for k, v in (cue.direction.get("settings") or {}).items()
                                           if k in DEFAULT_SETTINGS}}
        weights = np.zeros(len(self.names), np.float32)

        # 1. the expression, blended toward what is asked for now
        target = np.zeros(len(self.names), np.float32)
        target_head, target_gaze, gaze_weight, target_lean, breath_override = np.zeros(3), np.zeros(2), 0.0, 0.0, None
        asked = self._expression_target(t, cue, settings)
        if asked is not None and asked[0] in BY_NAME:
            name, intensity, since = asked
            preset = BY_NAME[name]
            frame = preset.at(max(0.0, since))
            target = self._frame_vector(name, frame, preset.motion is None) * intensity
            target_head = np.array([frame.yaw, frame.pitch, frame.roll]) * intensity
            if frame.gaze is not None:
                target_gaze, gaze_weight = np.array(frame.gaze, dtype=float) * min(1.0, intensity), 1.0
            target_lean = frame.lean * intensity
            breath_override = frame.breath
        blend = -math.expm1(-dt / BLEND)
        self.expr += (target - self.expr) * blend
        self.expr_head += (target_head - self.expr_head) * blend
        self.expr_gaze += (target_gaze - self.expr_gaze) * blend
        self.expr_gaze_weight += (gaze_weight - self.expr_gaze_weight) * blend
        self.expr_lean += (target_lean - self.expr_lean) * blend
        expression = self.expr.copy()

        # 2. gestures on top
        gesture_head, gesture_lean = np.zeros(3), 0.0
        gesture_gaze = None
        for name, intensity, since in self._gestures(t, cue, settings):
            preset = BY_NAME[name]
            frame = preset.at(since)
            edge = min(1.0, since / 0.06, max(0.0, preset.duration - since) / 0.06)
            weights += self.vector(frame.weights) * intensity * edge
            gesture_head += np.array([frame.yaw, frame.pitch, frame.roll]) * intensity * edge
            gesture_lean += frame.lean * intensity * edge
            if frame.gaze is not None:
                gesture_gaze = np.array(frame.gaze, dtype=float) * intensity
            if frame.breath is not None:
                breath_override = frame.breath

        # 3. speech
        weights += expression
        if cue.speaking and cue.track is not None:
            shares = cue.track.shares(cue.elapsed)
            mouth = shares @ self.shapes
            jaw = self.index.get("jawOpen")
            if jaw is not None:
                mouth[jaw] *= 0.8 + 0.45 * float(np.clip(cue.level, 0, 1))
            speech = 1.0 - float(shares[0])  # quiet gaps in audio ease back toward the held face
            weights *= (1.0 - self.mouth_mask * .48 * speech)
            weights *= (1.0 - self.open_mask * .98 * float(shares[_CLOSURE]))
            self.mouth = mouth
        else:
            self.mouth = self.mouth * math.exp(-dt / 0.06)           # closes softly at the end of a sentence
        weights += self.mouth
        if self.was_speaking and not cue.speaking and self.rng.random() < 0.5 and settings["blink"]:
            self.blinks.append(t + 0.05)                               # end of a phrase
        self.was_speaking = cue.speaking

        # 4. life: brows with stressed words and when listening closely
        idle_yaw, idle_pitch, idle_roll = self._head(t, dt, cue, settings)
        self._add(weights, "browInnerUp", 0.22 * self.emphasis + (0.08 if cue.hearing > 0.12 else 0.0))
        self._add(weights, "browOuterUp", 0.14 * self.emphasis)
        if cue.thinking and not cue.direction.get("held"):
            self._add(weights, "browDown", 0.08)
            self._add(weights, "mouthPress", 0.08)

        # 5. the person in front of her
        flash = self._flash(t - cue.poked_at)
        if flash:
            self._add(weights, "browInnerUp", 0.32 * flash)
            self._add(weights, "browOuterUp", 0.36 * flash)
            self._add(weights, "eyeWide", 0.12 * flash)
        warmth = max(min(1.0, 1.3 * self._flash(t - cue.poked_at - 0.1)),
                     math.sin(math.pi * (t - cue.done_at) / 1.2) if 0 <= t - cue.done_at < 1.2 else 0.0)
        if warmth and not cue.speaking:
            self._add(weights, "mouthSmile", 0.26 * warmth)
            self._add(weights, "cheekSquint", 0.12 * warmth)

        # eyes: where they look, then the lids
        self._gaze(t, dt, cue, settings)
        x, y = self.gaze if gesture_gaze is None else gesture_gaze
        if x >= 0:
            self._add(weights, "eyeLookOut_L", x)
            self._add(weights, "eyeLookIn_R", x)
        else:
            self._add(weights, "eyeLookIn_L", -x)
            self._add(weights, "eyeLookOut_R", -x)
        self._add(weights, "eyeLookUp" if y >= 0 else "eyeLookDown", abs(y))
        blink = self._blink_amount(t, cue, settings["blink"])
        lid = max(0.0, -y) * 0.35                                       # lids follow the eyes down
        for side in ("_L", "_R"):
            name = "eyeBlink" + side
            if name in self.index:
                k = self.index[name]
                weights[k] = max(float(weights[k]) + lid, blink)
                closed = float(np.clip(weights[k], 0.0, 1.0))
                for conflicting in ("eyeWide", "eyeSquint", "eyeLookUp", "eyeLookDown"):
                    other = self.index.get(conflicting + side)
                    if other is not None:
                        weights[other] *= 1.0 - closed * closed

        # head: the living drift, the expression's and the gestures' own turn, within what the photo layers allow
        yaw = idle_yaw + (self.expr_head[0] + gesture_head[0]) * DEG
        pitch = idle_pitch + (self.expr_head[1] + gesture_head[1]) * DEG
        roll = idle_roll + (self.expr_head[2] + gesture_head[2]) * DEG
        yaw, pitch, roll = (float(np.clip(yaw, -MAX_YAW, MAX_YAW)), float(np.clip(pitch, -MAX_PITCH, MAX_PITCH)),
                            float(np.clip(roll, -MAX_ROLL, MAX_ROLL)))
        lean = float(np.clip(self.expr_lean + gesture_lean, -MAX_LEAN, MAX_LEAN))

        # 6. hair and breath
        sway, flutter = self._hair(dt, yaw, pitch, settings)
        if breath_override is not None:
            breath = float(breath_override)
        elif settings["breath"]:
            breath = 0.5 + 0.5 * math.sin(2 * math.pi * t / 4.4 + self.phases[0, 0])
        else:
            breath = 0.5
        return FacePose(np.clip(weights, -0.2, 1.0).astype(np.float32), yaw=yaw, pitch=pitch, roll=roll,
                        shift=(0.0, -0.1 * lean, lean), breath=breath, glow=float(np.clip(cue.level, 0, 1)),
                        hair_sway=sway, hair_flutter=flutter, time=float(t))
