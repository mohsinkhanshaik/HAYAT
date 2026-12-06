"""HAYAT's expression and motion library: every face she can make, by name, in the categories of her reference sheet.

Each entry is either an **expression**, held until something else replaces it, or a **gesture**, played once over its
duration (a nod, a wink, a yawn). Both are built from the face's own expression channels (ICT-FaceKit's ARKit-style
shapes plus HAYAT's four tongue channels), following the Facial Action Coding System: happiness is the cheek raiser
and lip-corner puller (AU6+12), sadness the inner brow raiser and lip-corner depressor (AU1+15), anger the brow
lowerer, lid tightener and lip pressor (AU4+7+24), and so on. Some expressions move while held (laughing, sleepy,
overthinking); their `motion` gives the face at each moment.

The faces are displays. They show what HAYAT is doing and saying; they are not evidence of feelings.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

from app.avatar.visemes import SHAPES

CATEGORIES = ("Core emotions", "Extended emotional states", "Mouth & tongue", "Eyes & eyebrows", "Head & gaze",
              "Speaking & interaction", "States & conditions", "Micro-expressions")


@dataclass
class Frame:
    """One moment of an expression or gesture, before intensity."""

    weights: dict[str, float] = field(default_factory=dict)
    yaw: float = 0.0          # degrees, positive turns to the viewer's right
    pitch: float = 0.0        # degrees, positive nods down
    roll: float = 0.0         # degrees, positive tilts to the viewer's right
    gaze: tuple[float, float] | None = None    # x to her left (viewer's right), y up; -1..1
    lean: float = 0.0         # centimetres toward the viewer
    breath: float | None = None                # shoulders, 0..1, when the gesture breathes


@dataclass(frozen=True)
class Preset:
    name: str
    category: str
    kind: str = "expression"                    # "expression" (held) or "gesture" (plays once)
    frame: Frame = field(default_factory=Frame)
    motion: Callable[[float], Frame] | None = None   # seconds since it started -> the face then
    duration: float = 0.0                       # gestures
    peak: float = 0.5                           # the moment (share of the duration) a preview shows
    keywords: str = ""

    def at(self, t: float) -> Frame:
        return self.motion(t) if self.motion is not None else self.frame


def bump(t: float, start: float, top: float, end: float) -> float:
    """0 before start, rising smoothly to 1 at top, back to 0 at end."""
    if t <= start or t >= end:
        return 0.0
    if t < top:
        return math.sin(0.5 * math.pi * (t - start) / (top - start)) ** 2
    return math.cos(0.5 * math.pi * (t - top) / (end - top)) ** 2


def mix(*parts: tuple[float, dict[str, float]]) -> dict[str, float]:
    out: dict[str, float] = {}
    for amount, weights in parts:
        if amount:
            for name, value in weights.items():
                out[name] = out.get(name, 0.0) + amount * value
    return out


SMILE = {"mouthSmile": 0.62, "cheekSquint": 0.42, "eyeSquint": 0.22}
BROWS_UP = {"browInnerUp": 0.65, "browOuterUp": 0.6}


def _expr(name, category, weights=None, *, yaw=0.0, pitch=0.0, roll=0.0, gaze=None, lean=0.0, keywords="", motion=None):
    return Preset(name, category, "expression", Frame(dict(weights or {}), yaw, pitch, roll, gaze, lean), motion,
                  keywords=keywords)


def _gesture(name, category, duration, motion, *, peak=0.5, keywords=""):
    return Preset(name, category, "gesture", Frame(), motion, duration, peak, keywords)


# ---------------------------------------------------------------------- moving expressions and gestures

def _laughing(t):
    burst = abs(math.sin(2 * math.pi * 2.3 * t))
    return Frame(mix((1, {"mouthSmile": 0.85, "cheekSquint": 0.7, "eyeSquint": 0.55, "mouthUpperUp": 0.3,
                          "browInnerUp": 0.15}),
                     (1, {"jawOpen": 0.22 + 0.2 * burst, "mouthLowerDown": 0.25 + 0.1 * burst})),
                 pitch=-2.5 - 1.2 * burst, roll=2.0)


def _speaking(rate):
    order = "BCDBACEBHCDBAFCBGCDB"

    def motion(t):
        position = t * rate
        index = int(position) % len(order)
        blend = position - int(position)
        now, after = SHAPES[order[index]], SHAPES[order[(index + 1) % len(order)]]
        weights = mix((1 - blend, now), (blend, after), (1, {"mouthSmile": 0.12}))
        return Frame(weights, yaw=1.2 * math.sin(0.7 * t), pitch=0.8 * math.sin(1.9 * t))
    return motion


def _emphasizing(t):
    phase = t % 2.4
    flash = bump(phase, 0.1, 0.25, 0.7)
    weights = mix((1, _speaking(7.5)(t).weights), (flash, {"browInnerUp": 0.5, "browOuterUp": 0.55, "eyeWide": 0.2}))
    return Frame(weights, pitch=3.0 * bump(phase, 0.45, 0.65, 1.0) - 0.5, yaw=1.5 * math.sin(0.6 * t))


def _listening(t):
    nod = bump(t % 3.6, 1.6, 1.9, 2.4)
    return Frame({"browInnerUp": 0.15, "eyeWide": 0.08, "mouthSmile": 0.12}, pitch=2.5 * nod, roll=2.5)


def _thinking(t):
    return Frame({"browDown_R": 0.18, "browInnerUp_L": 0.25, "mouthPress": 0.22, "mouthLeft": 0.15, "eyeSquint": 0.1},
                 roll=3.0, pitch=-1.0, gaze=(0.32 + 0.03 * math.sin(1.7 * t), 0.3 + 0.02 * math.sin(2.3 * t)))


def _sleepy(t):
    drift = 0.5 + 0.5 * math.sin(2 * math.pi * 0.18 * t)
    return Frame({"eyeBlink": 0.45 + 0.3 * drift, "browInnerUp": 0.12, "jawOpen": 0.04, "mouthSmile": 0.05},
                 pitch=2.0 + 2.5 * drift, roll=2.5 * drift, gaze=(0.0, -0.2))


def _stressed(t):
    blink = bump(t % 1.3, 0.0, 0.07, 0.2)
    return Frame({"browDown": 0.25, "browInnerUp": 0.45, "mouthPress": 0.4, "eyeSquint": 0.2, "eyeBlink": blink},
                 pitch=1.0)


def _overthinking(t):
    return Frame({"browInnerUp": 0.38, "mouthRollLower": 0.28, "eyeSquint": 0.1, "mouthLeft": 0.08},
                 gaze=(0.32 * math.sin(1.3 * t) + 0.1 * math.sin(4.1 * t), 0.12 * math.sin(0.9 * t) + 0.05),
                 roll=1.5 * math.sin(0.4 * t))


def _bored(t):
    return Frame({"eyeBlink": 0.3, "mouthLeft": 0.12, "mouthPress": 0.12, "browInnerUp": 0.05},
                 roll=4.0, pitch=1.5, gaze=(-0.25 + 0.08 * math.sin(0.35 * t), -0.05))


def _relieved(t):
    sigh = bump(t, 0.0, 0.5, 1.6)
    return Frame(mix((1, {"browInnerUp": 0.3, "mouthSmile": 0.25}),
                     (sigh, {"eyeBlink": 0.45, "mouthFunnel": 0.12, "jawOpen": 0.04})),
                 pitch=1.5 * sigh, breath=None if t > 1.6 else 1.0 - sigh)


def _blink(t):
    return Frame({"eyeBlink": bump(t, 0.0, 0.09, 0.28)})


def _slow_blink(t):
    return Frame({"eyeBlink": bump(t, 0.0, 0.45, 1.0), "mouthSmile": 0.12 * bump(t, 0.0, 0.5, 1.0)})


def _wink(t):
    amount = bump(t, 0.0, 0.18, 0.6)
    return Frame({"eyeBlink_R": amount, "mouthSmile_R": 0.3 * amount, "cheekSquint_R": 0.35 * amount,
                  "mouthSmile_L": 0.1 * amount}, roll=2.0 * amount)


def _nod(t):
    envelope = bump(t, 0.0, 0.25, 1.1)
    return Frame(pitch=4.0 * envelope * max(0.0, math.sin(2 * math.pi * t / 0.55)) + 1.0 * envelope)


def _shake(t):
    envelope = bump(t, 0.0, 0.3, 1.3)
    return Frame(yaw=4.5 * envelope * math.sin(2 * math.pi * t / 0.5), weights={"mouthPress": 0.15 * envelope})


def _yawn(t):
    wide = bump(t, 0.2, 1.4, 2.9)
    return Frame({"jawOpen": 0.85 * wide, "mouthLowerDown": 0.3 * wide, "mouthFunnel": 0.2 * wide,
                  "eyeSquint": 0.65 * wide, "eyeBlink": 0.55 * wide, "browInnerUp": 0.45 * wide,
                  "noseSneer": 0.15 * wide}, pitch=-4.0 * wide, breath=0.5 + 0.5 * wide)


def _waking(t):
    # the eyes close over a third of a second first, so starting it never snaps them shut, then open slowly
    closed = min(1.0, t / 0.35) if t < 0.35 else 1.0 - min(1.0, (t - 0.35) / 1.35)
    flutter = bump(t, 1.7, 1.78, 1.9) + bump(t, 2.0, 2.08, 2.2)
    return Frame({"eyeBlink": max(closed, flutter), "browInnerUp": 0.45 * bump(t, 0.8, 1.4, 2.6),
                  "browOuterUp": 0.35 * bump(t, 0.8, 1.4, 2.6), "eyeWide": 0.3 * bump(t, 1.2, 1.6, 2.6)},
                 pitch=3.0 * closed)


def _lip_lick(t):
    out = bump(t, 0.0, 0.25, 1.4)
    side = math.sin(math.pi * min(1.0, t / 1.3))
    sweep = (t / 1.3) * 2 - 1                      # -1 her right -> +1 her left
    return Frame({"jawOpen": 0.22 * out, "mouthLowerDown": 0.15 * out, "tongueOut": 0.65 * out, "tongueUp": 0.35 * out,
                  "tongueLeft": max(0.0, sweep) * 0.7 * side, "tongueRight": max(0.0, -sweep) * 0.7 * side,
                  "mouthUpperUp": 0.1 * out})


def _blow(t):
    puff = bump(t, 0.0, 0.6, 1.0)
    blow = bump(t, 0.7, 1.0, 1.7)
    return Frame({"cheekPuff": 0.8 * puff + 0.3 * blow, "mouthPucker": 0.55 * (puff + blow),
                  "mouthFunnel": 0.45 * blow, "jawOpen": 0.04 * blow, "mouthPress": 0.25 * puff},
                 breath=0.8 * puff)


def _short(weights, top=0.35, end=0.9):
    return lambda t: Frame({name: value * bump(t, 0.0, top, end) for name, value in weights.items()})


def _eye_twitch(t):
    return Frame({"eyeSquint_L": 0.55 * (bump(t, 0.0, 0.05, 0.14) + bump(t, 0.2, 0.25, 0.36)), "cheekSquint_L": 0.1})


def _inhale(t):
    amount = bump(t, 0.0, 0.7, 1.3)
    return Frame({"jawOpen": 0.045 * amount, "mouthLowerDown": 0.08 * amount, "eyeWide": 0.1 * amount},
                 pitch=-1.0 * amount, breath=amount)


def _exhale(t):
    amount = bump(t, 0.0, 0.4, 1.4)
    return Frame({"mouthFunnel": 0.2 * amount, "eyeBlink": 0.15 * amount}, pitch=1.0 * amount, breath=1.0 - amount)


def _sigh(t):
    breath_in = bump(t, 0.0, 0.7, 1.0)
    out = bump(t, 0.8, 1.2, 2.3)
    return Frame({"browInnerUp": 0.3 * (breath_in + out), "eyeBlink": 0.4 * out, "mouthFunnel": 0.15 * out,
                  "jawOpen": 0.03 * (breath_in + out)}, pitch=2.0 * out - 1.0 * breath_in,
                 breath=max(breath_in, 1.0 - out) if t < 2.3 else None)


def _reacting(t):
    amount = bump(t, 0.0, 0.2, 1.0)
    return Frame({"browInnerUp": 0.45 * amount, "browOuterUp": 0.45 * amount, "eyeWide": 0.3 * amount,
                  "mouthSmile": 0.35 * amount, "jawOpen": 0.08 * amount}, pitch=-2.0 * amount)


C, X, M, E, H, S, ST, MI = CATEGORIES
PRESETS: tuple[Preset, ...] = (
    # ---------------------------------------------------------------- core emotions
    _expr("Neutral", C, {}, keywords="rest default plain"),
    _expr("Toothy smile", C, {"mouthSmile": .82, "mouthUpperUp": .63, "mouthLowerDown": .23,
                              "jawOpen": .14, "cheekSquint": .42}, keywords="show teeth grin"),
    _expr("Happy", C, SMILE, keywords="smile glad pleased"),
    _expr("Laughing", C, motion=_laughing, keywords="laugh haha funny"),
    _expr("Excited", C, mix((1, BROWS_UP), (1, {"eyeWide": 0.35, "mouthSmile": 0.7, "jawOpen": 0.22,
                                                 "mouthUpperUp": 0.2, "cheekSquint": 0.3})), pitch=-1.5,
          keywords="thrilled eager wow"),
    _expr("Joyful", C, {"mouthSmile": 0.82, "cheekSquint": 0.6, "eyeSquint": 0.45, "jawOpen": 0.12,
                        "mouthUpperUp": 0.18, "browInnerUp": 0.15}, roll=2.5, keywords="delighted beaming"),
    _expr("Confident", C, {"mouthSmile": 0.25, "mouthPress": 0.1, "eyeSquint": 0.12}, pitch=-3.0,
          keywords="assured self-assured"),
    _expr("Serious", C, {"browDown": 0.22, "mouthPress": 0.22, "eyeSquint": 0.1}, keywords="stern grave"),
    _expr("Curious", C, {"browOuterUp_L": 0.5, "browInnerUp": 0.3, "eyeWide": 0.15, "mouthSmile": 0.12}, roll=4.0,
          keywords="interested wondering"),
    _expr("Thinking", C, motion=_thinking, keywords="ponder considering"),
    _expr("Concerned", C, {"browInnerUp": 0.6, "browDown": 0.18, "mouthFrown": 0.2, "mouthPress": 0.15}, roll=3.0,
          keywords="worried caring"),
    _expr("Surprised", C, mix((1.1, BROWS_UP), (1, {"eyeWide": 0.6, "jawOpen": 0.3, "mouthFunnel": 0.1})),
          keywords="astonished oh"),
    _expr("Shocked", C, mix((1.4, BROWS_UP), (1, {"eyeWide": 0.9, "jawOpen": 0.55, "mouthStretch": 0.3})),
          pitch=-2.0, keywords="stunned aghast"),
    _expr("Doubtful", C, {"browDown_R": 0.4, "browOuterUp_L": 0.45, "mouthPress_L": 0.3, "mouthLeft": 0.18,
                          "eyeSquint_R": 0.3}, roll=-2.5, keywords="unsure hesitant"),
    _expr("Determined", C, {"browDown": 0.45, "eyeSquint": 0.3, "mouthPress": 0.4, "jawForward": 0.15}, pitch=1.5,
          keywords="resolute focused firm"),
    # ---------------------------------------------------------------- extended emotional states
    _expr("Calm", X, {"mouthSmile": 0.12, "eyeBlink": 0.12}, keywords="peaceful serene"),
    _expr("Relaxed", X, {"mouthSmile": 0.2, "eyeBlink": 0.25}, roll=3.0, pitch=-1.0, keywords="easy at ease"),
    _expr("Relieved", X, motion=_relieved, keywords="phew relief"),
    _expr("Grateful", X, {"mouthSmile": 0.45, "eyeSquint": 0.2, "browInnerUp": 0.25, "cheekSquint": 0.2},
          roll=2.5, pitch=1.5, keywords="thankful thanks"),
    _expr("Proud", X, {"mouthSmile": 0.32, "eyeSquint": 0.15, "mouthPress": 0.1}, pitch=-4.0,
          keywords="pleased accomplished"),
    _expr("Playful", X, {"mouthSmile_L": 0.6, "mouthSmile_R": 0.3, "browOuterUp_L": 0.4, "eyeSquint_R": 0.2,
                         "cheekSquint_L": 0.3}, roll=3.5, keywords="cheeky fun"),
    _expr("Teasing", X, {"mouthSmile": 0.45, "jawOpen": 0.12, "tongueOut": 0.35, "eyeBlink_R": 0.85,
                         "cheekSquint_R": 0.3}, roll=3.0, keywords="tongue wink joking"),
    _expr("Flirty (subtle)", X, {"mouthSmile_L": 0.38, "mouthSmile_R": 0.12, "eyeSquint": 0.15}, roll=4.0, pitch=1.5,
          gaze=(0.32, -0.05), keywords="coy side glance"),
    _expr("Comforted", X, {"mouthSmile": 0.25, "eyeBlink": 0.35, "browInnerUp": 0.2}, roll=3.0,
          keywords="soothed reassured"),
    _expr("Nostalgic", X, {"mouthSmile": 0.2, "browInnerUp": 0.3, "eyeSquint": 0.1}, roll=2.0, gaze=(-0.25, 0.25),
          keywords="remembering wistful"),
    _expr("Skeptical", X, {"browOuterUp_L": 0.55, "browDown_R": 0.35, "mouthPress_R": 0.3, "mouthRight": 0.15,
                           "eyeSquint_R": 0.25}, roll=-2.0, yaw=-2.0, keywords="doubt suspicious"),
    _expr("Sad", X, {"browInnerUp": 0.7, "mouthFrown": 0.45, "eyeBlink": 0.2, "mouthPress": 0.1}, pitch=2.5,
          gaze=(0.0, -0.2), keywords="unhappy down sorrow"),
    _expr("Disappointed", X, {"browInnerUp": 0.4, "mouthFrown": 0.35, "mouthPress": 0.3, "mouthShrugLower": 0.3},
          pitch=1.5, gaze=(0.0, -0.15), keywords="let down"),
    _expr("Annoyed", X, {"browDown": 0.5, "eyeSquint": 0.3, "mouthPress": 0.35, "noseSneer": 0.15, "mouthLeft": 0.1},
          keywords="irritated"),
    _expr("Angry", X, {"browDown": 0.9, "eyeSquint": 0.45, "eyeWide": 0.2, "noseSneer": 0.3, "mouthPress": 0.5,
                       "mouthUpperUp": 0.1, "jawForward": 0.1}, pitch=2.0, keywords="mad furious"),
    # ---------------------------------------------------------------- mouth & tongue
    _expr("Tongue out", M, {"jawOpen": 0.35, "mouthLowerDown": 0.3, "mouthUpperUp": 0.1, "tongueOut": 0.95},
          keywords="stick out"),
    _expr("Tongue left", M, {"jawOpen": 0.3, "mouthLowerDown": 0.25, "tongueOut": 0.6, "tongueLeft": 0.8}),
    _expr("Tongue right", M, {"jawOpen": 0.3, "mouthLowerDown": 0.25, "tongueOut": 0.6, "tongueRight": 0.8}),
    _expr("Tongue up", M, {"jawOpen": 0.4, "mouthLowerDown": 0.25, "mouthUpperUp": 0.2, "tongueOut": 0.65,
                           "tongueUp": 0.9}),
    _expr("Tongue press", M, {"tongueOut": 0.25, "tongueLeft": 0.6, "cheekPuff_L": 0.6, "mouthPress": 0.2,
                              "mouthLeft": 0.2}, keywords="cheek bulge"),
    _gesture("Lip lick", M, 1.4, _lip_lick, peak=0.35, keywords="lick lips"),
    _expr("Bite lip", M, {"mouthRollLower": 0.55, "mouthUpperUp": 0.12, "jawOpen": 0.06, "mouthSmile_L": 0.2},
          keywords="nervous"),
    _expr("Cheek puff", M, {"cheekPuff": 0.85, "mouthPress": 0.3, "mouthPucker": 0.2}, keywords="puffed"),
    _expr("Whistle", M, {"mouthPucker": 0.8, "mouthFunnel": 0.55, "jawOpen": 0.05, "cheekPuff": 0.1}),
    _expr("Pout", M, {"mouthPucker": 0.5, "mouthShrugLower": 0.5, "mouthFrown": 0.2}, keywords="sulk"),
    _gesture("Blow (air)", M, 1.7, _blow, peak=0.62, keywords="blow air"),
    # ---------------------------------------------------------------- eyes & eyebrows
    _gesture("Blink", E, 0.3, _blink, peak=0.3),
    _gesture("Slow blink", E, 1.0, _slow_blink, peak=0.45),
    _gesture("Wink", E, 0.6, _wink, peak=0.3),
    _expr("Wide open", E, {"eyeWide": 0.8, "browInnerUp": 0.3, "browOuterUp": 0.3}),
    _expr("Squint", E, {"eyeSquint": 0.7, "cheekSquint": 0.3, "browDown": 0.1}),
    _expr("Brow raise", E, BROWS_UP),
    _expr("Brow furrow", E, {"browDown": 0.8, "eyeSquint": 0.15}),
    _expr("One brow raise", E, {"browOuterUp_L": 0.8, "browInnerUp_L": 0.4, "browDown_R": 0.2}),
    _expr("Focused", E, {"eyeSquint": 0.3, "browDown": 0.25}, keywords="concentrate"),
    _expr("Side glance", E, {"eyeSquint": 0.08}, gaze=(0.5, 0.0), keywords="look aside"),
    # ---------------------------------------------------------------- head & gaze
    _expr("Look left", H, {}, yaw=-4.0, gaze=(-0.38, 0.0)),
    _expr("Look right", H, {}, yaw=4.0, gaze=(0.38, 0.0)),
    _expr("Look up", H, {"eyeWide": 0.1}, pitch=-3.5, gaze=(0.0, 0.38)),
    _expr("Look down", H, {}, pitch=3.5, gaze=(0.0, -0.38)),
    _expr("Head tilt left", H, {}, roll=-5.0),
    _expr("Head tilt right", H, {}, roll=5.0),
    _gesture("Nod (yes)", H, 1.1, _nod, peak=0.15, keywords="agree yes"),
    _gesture("Shake (no)", H, 1.3, _shake, peak=0.12, keywords="disagree no"),
    _expr("Lean in", H, {"eyeWide": 0.05}, pitch=2.0, lean=2.5, keywords="closer"),
    _expr("Lean back", H, {}, pitch=-2.0, lean=-2.0, keywords="away"),
    _expr("Turn right", H, {}, yaw=5.5, gaze=(0.15, 0.0)),
    _expr("Turn left", H, {}, yaw=-5.5, gaze=(-0.15, 0.0)),
    # ---------------------------------------------------------------- speaking & interaction
    _expr("Speaking (natural)", S, motion=_speaking(7.0), keywords="talk"),
    _expr("Speaking (fast)", S, motion=_speaking(11.0), keywords="talk quick"),
    _expr("Emphasizing", S, motion=_emphasizing, keywords="stress point"),
    _expr("Listening", S, motion=_listening, keywords="attentive hear"),
    _gesture("Reacting", S, 1.0, _reacting, peak=0.2, keywords="react oh"),
    # ---------------------------------------------------------------- states & conditions
    _expr("Working (deep)", ST, {"browDown": 0.3, "eyeSquint": 0.25, "mouthPress": 0.2}, pitch=2.5, gaze=(0.0, -0.22),
          keywords="busy concentrating"),
    _expr("Tired", ST, {"eyeBlink": 0.35, "browInnerUp": 0.2, "jawOpen": 0.03, "mouthFrown": 0.08}, pitch=2.0),
    _expr("Sleepy", ST, motion=_sleepy, keywords="drowsy"),
    _gesture("Yawning", ST, 3.0, _yawn, peak=0.5, keywords="yawn"),
    _gesture("Waking up", ST, 2.6, _waking, peak=0.6, keywords="wake"),
    _expr("Fatigued", ST, {"eyeBlink": 0.3, "mouthFrown": 0.15, "browInnerUp": 0.3}, pitch=2.5, keywords="exhausted"),
    _expr("Stressed", ST, motion=_stressed, keywords="tense anxious"),
    _expr("Overthinking", ST, motion=_overthinking, keywords="worry ruminating"),
    _expr("Bored", ST, motion=_bored, keywords="uninterested"),
    _expr("Confused", ST, {"browDown_R": 0.4, "browOuterUp_L": 0.45, "eyeSquint_R": 0.2, "mouthLeft": 0.15},
          roll=5.0, keywords="puzzled"),
    _expr("Sick / unwell", ST, {"eyeBlink": 0.35, "browInnerUp": 0.35, "mouthFrown": 0.2}, pitch=3.0,
          keywords="ill poorly"),
    _expr("Recovering", ST, {"mouthSmile": 0.15, "eyeBlink": 0.2, "browInnerUp": 0.2}, pitch=1.0,
          keywords="better"),
    # ---------------------------------------------------------------- micro-expressions
    _gesture("Eye twitch", MI, 0.4, _eye_twitch, peak=0.12),
    _gesture("Nose scrunch", MI, 0.8, _short({"noseSneer": 0.65, "cheekSquint": 0.3, "eyeSquint": 0.2,
                                              "mouthUpperUp": 0.2}), peak=0.4),
    _gesture("Cheek raise", MI, 1.0, _short({"cheekSquint": 0.6, "eyeSquint": 0.15}, 0.4, 1.0), peak=0.4),
    _gesture("Micro smile", MI, 1.1, _short({"mouthSmile": 0.28, "cheekSquint": 0.1}, 0.4, 1.1), peak=0.36),
    _expr("Half smile", MI, {"mouthSmile_L": 0.42, "cheekSquint_L": 0.15}, keywords="smirk"),
    _gesture("Lip press", MI, 0.9, _short({"mouthPress": 0.6}), peak=0.38),
    _gesture("Lip stretch", MI, 0.9, _short({"mouthStretch": 0.55}), peak=0.38),
    _gesture("Lip pucker", MI, 0.9, _short({"mouthPucker": 0.6}), peak=0.38),
    _gesture("Inhale", MI, 1.3, _inhale, peak=0.54),
    _gesture("Exhale", MI, 1.4, _exhale, peak=0.3),
    _gesture("Jaw clench", MI, 0.9, _short({"mouthPress": 0.5, "mouthShrugLower": 0.25, "browDown": 0.1}), peak=0.38),
    _gesture("Jaw relax", MI, 1.2, _short({"jawOpen": 0.07, "eyeBlink": 0.12}, 0.4, 1.2), peak=0.34),
    _gesture("Sigh", MI, 2.3, _sigh, peak=0.5),
)
#: Presets whose channels are subtle on this head model at the weights above: looked at side by side
#: (scripts/build_avatar.py --library, 2026-11-15), these were hard to tell from Neutral, so they are made stronger.
STRONGER = {"Confident": 1.6, "Serious": 1.7, "Curious": 1.5, "Thinking": 1.5, "Concerned": 1.4, "Doubtful": 1.5,
            "Determined": 1.5, "Calm": 1.5, "Relaxed": 1.4, "Grateful": 1.3, "Proud": 1.5, "Comforted": 1.4,
            "Nostalgic": 1.5, "Skeptical": 1.4, "Disappointed": 1.4, "Annoyed": 1.4, "Bite lip": 1.4,
            "Cheek puff": 1.25, "Tongue press": 1.5, "Focused": 1.5, "Working (deep)": 1.4, "Confused": 1.4}


def _stronger(preset: Preset, factor: float) -> Preset:
    from dataclasses import replace

    def scaled(frame: Frame) -> Frame:
        return Frame({name: max(-1.0, min(1.0, value * factor)) for name, value in frame.weights.items()},
                     frame.yaw, frame.pitch, frame.roll, frame.gaze, frame.lean, frame.breath)

    if preset.motion is None:
        return replace(preset, frame=scaled(preset.frame))
    inner = preset.motion
    return replace(preset, motion=lambda t: scaled(inner(t)))


PRESETS = tuple(_stronger(preset, STRONGER[preset.name]) if preset.name in STRONGER else preset for preset in PRESETS)
BY_NAME = {preset.name: preset for preset in PRESETS}
#: Small gestures her idle face makes now and then, with how often (relative) each is picked.
IDLE_MICRO = (("Micro smile", 4), ("Cheek raise", 2), ("Lip press", 3), ("Slow blink", 3), ("Inhale", 2),
              ("Half smile", 0), ("Eye twitch", 1), ("Nose scrunch", 1), ("Sigh", 1))
#: The conversation's mood (the feeling HAYAT read in the owner's words, app/voice/expression.py) shown as a
#: gentle, empathetic face: his sadness gets concern, not sadness of her own.
MOOD_FACES = {"neutral": ("Calm", 0.5), "happy": ("Happy", 0.45), "excited": ("Excited", 0.35),
              "for_someone_good": ("Happy", 0.4), "sad": ("Concerned", 0.55), "for_someone": ("Concerned", 0.35),
              "tired": ("Calm", 0.8), "frustrated": ("Concerned", 0.3), "anxious": ("Concerned", 0.35),
              "confused": ("Curious", 0.35), "bored": ("Playful", 0.3)}


def find(text: str) -> list[Preset]:
    """Presets whose name, category or keywords contain every word of `text`."""
    words = [word for word in str(text or "").casefold().split() if word]
    if not words:
        return list(PRESETS)
    found = []
    for preset in PRESETS:
        haystack = f"{preset.name} {preset.category} {preset.keywords}".casefold()
        if all(word in haystack for word in words):
            found.append(preset)
    return found


# ---------------------------------------------------------------------- what she is saying, as a face

def _words(*phrases: str):
    import re

    return re.compile(r"(?<![\w'])(?:" + "|".join(phrases) + r")(?![\w'])", re.IGNORECASE)


_CUES = (
    ("Laughing", 0.5, _words("ha(?:ha)+", "he(?:he)+", "lol", "😂", "🤣")),
    ("Grateful", 0.55, _words("thanks?", "thank you", "grateful", "appreciate[sd]?")),
    ("Concerned", 0.5, _words("sorry", "apologi[sz]e", "unfortunately", "i couldn't", "i could not", "failed",
                              "an error", "i'm afraid", "i am afraid", "can't help", "cannot")),
    ("Excited", 0.45, _words("congratulations", "congrats", "amazing", "fantastic", "great news", "awesome",
                             "wonderful")),
    ("Happy", 0.45, _words("hello", "hi", "hey", "good morning", "good evening", "good afternoon", "welcome",
                           "glad", "happy to", "nice to", "all set")),
    ("Serious", 0.45, _words("careful", "warning", "danger", "dangerous", "risky?", "important", "do not",
                             "don't", "must not")),
    ("Doubtful", 0.35, _words("not sure", "i'm unsure", "might", "possibly", "maybe", "uncertain",
                              "i don't know")),
    ("Thinking", 0.35, _words("let me think", "let me check", "hmm+", "considering", "on the other hand")),
)


def cue_for_text(text: str) -> tuple[str, float] | None:
    """The face to show while saying this sentence, read from its words; None for an ordinary sentence.

    It follows what she says (an apology looks concerned, thanks looks grateful, a question ends curious), so the
    face never contradicts the words. Whole words only ("hi" is not found in "sushi"), in a fraction of a millisecond.
    """
    sentence = str(text or "")
    for name, intensity, pattern in _CUES:
        if pattern.search(sentence):
            return name, intensity
    stripped = sentence.rstrip()
    if stripped.endswith("?"):
        return "Curious", 0.35
    if stripped.endswith("!"):
        return "Happy", 0.35
    return None
