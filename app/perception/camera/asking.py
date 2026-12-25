"""What is asked of the camera, and which of its frames are shown for it (app/perception/camera/manager.py).

"How many fingers am I holding up?" opened the camera and came back with a description of the room: the question never
reached the picture. Every look was also paid for three times, one for each of three frames of the same scene, and two of
the three answers were thrown away (both found 22 December 2026). Now the question goes along, the clearest frame is shown
first and another one only when the first does not answer it, and a question about movement is shown several frames at once,
but only when HAYAT's own comparison (change.py) says that something moved.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from app.logging import log_swallowed

_log = logging.getLogger(__name__)

_CAMERA = r"(?:web\s*)?cam(?:era)?"
#: "Can you open the camera and ...", "look through your camera and tell me ...": how it is to look, not what is asked.
_LEAD = re.compile(rf"(?i)^\W*(?:(?:hey|hi|ok|okay|so|now|and|please|hayat|(?:can|could|would|will)\s+you|i\s+want\s+you\s+to)\b[\s,]*)*"
                   rf"(?:(?:access|open|use|using|turn\s+on|switch\s+on|start|activate|check|look\s+(?:through|with|at|into|from)|through|with|from|on)\s+(?:your|the|my|this)\s+{_CAMERA}\b(?:\s+on)?[\s,:.]*(?:(?:and|to|then)\s+)*)+")
_TRAIL = re.compile(rf"(?i)(?:(?:[,.;?!]|\band\b)\s*(?:please\s+)?(?:use|open|turn\s+on|switch\s+on|look\s+(?:through|with))\s+|"
                    rf"[\s,.;?!]*(?<!turn )(?<!turned )(?<!turning )(?<!switch )(?<!switched )(?<!switching )(?:in\s+front\s+of|on|in|through|with|using|via|to|at|into|for|from)\s+)"
                    rf"(?:your|the|my|this)\s+{_CAMERA}\b\s*(?:to\s+(?:look|see|check))?\s*[.!?]*$")
#: "how do I turn on the camera?", "should I cover my webcam?": about using one, and no reason to switch it on.
_USING = re.compile(rf"(?i)\b(?:how\s+(?:(?:do|can|could|would|should|did)\s+(?:i|we|you|people)|to)|(?:should|may|must|can|could|do|did)\s+(?:i|we)(?:\s+(?:need|have|want)\s+to)?)\s+(?:\w+ly\s+)?"
                    rf"(?:turn|switch|use|open|start|stop|enable|disable|connect|install|set|choose|pick|change|fix|repair|test|clean|plug|cover|block|access|allow|check|update|buy|get)\b[^?.!,]*\b{_CAMERA}s?\b")
#: Nothing particular is asked: it says what it sees.
_JUST_LOOK = re.compile(r"(?i)^\W*(?:(?:hey|hi|ok|okay|so|now|and|please|hayat|(?:can|could|would|will)\s+you)\b[\s,]*)*(?:just\s+)?(?:(?:tell|show)\s+me\s+)?(?:look(?:\s+again|\s+back|\s+now)?(?:\s+at\s+(?:me|this|that|us|it))?|see(?:\s+me|\s+us|\s+this)?|watch(?:\s+(?:me|us|this|that|the\s+room))?|"
                        r"what\s+(?:do|can)?\s*you\s+(?:can\s+)?see|what(?:['’]?s|\s+is)\s+(?:there|in\s+front(?:\s+of\s+(?:you|it))?)|what\s+am\s+i\s+showing(?:\s+you)?|(?:show\s+me\s+)?the\s+room|describe(?:\s+(?:it|this|the\s+(?:scene|room|view)|what\s+you\s+see))?|observe|analy[sz]e(?:\s+(?:it|this))?)"
                        r"(?:\s+(?:now|right\s+now|again|here|please|today|for\s+me))*\s*[.!?]*$|^\W*$")
#: About the camera itself: whether it runs, which there are.
_ITSELF = re.compile(rf"(?i)\b(?:is|are|was|does|do|did|can|how|why|what|which|who)\b[^?.!]*\b{_CAMERA}s?\b|\b{_CAMERA}s?\s+(?:is|are|was|off|status|settings?|permissions?|works?|working|quality|resolution|driver|index|device)\b")
_ASKS = re.compile(r"(?i)^\W*(?:(?:hey|hi|ok|okay|so|now|and|please|hayat|(?:can|could|would|will)\s+you)\b[\s,]*)*(?:what|which|who|whose|how|where|why|is|are|am|do|does|did|can|could|should|has|have|count|read|describe|tell|find|check|look|see|show|say|explain|identify|recogni[sz]e|translate|compare|guess|estimate|analy[sz]e|watch)\b")
#: One frame cannot show it.
_MOVEMENT = re.compile(r"(?i)\b(?:doing|happen(?:s|ing|ed)?|going\s+on|mov(?:e|es|ed|ing|ement)|wav(?:e|es|ing)|walk(?:s|ing)?|run(?:s|ning)|danc(?:e|es|ing)|jump(?:s|ing)?|fall(?:s|ing)?|chang(?:e|es|ed|ing)|gestur(?:e|es|ing)|nod(?:s|ding)?|shak(?:e|es|ing)|blink(?:s|ing)?|turn(?:s|ing)|"
                       r"pour(?:s|ing)?|open(?:s|ing)|clos(?:es|ing)|com(?:es|ing)|leav(?:es|ing)|which\s+(?:way|direction)|faster|slower|exercise|reps?|sign\s+language)\b")


def asked_of_camera(text: str) -> str | None:
    """The question for the picture ("" for a plain look), or None when nothing is asked about what the camera sees."""
    asked = " ".join(str(text or "").split())
    if _USING.search(asked):
        return None
    led = _LEAD.sub("", asked)
    rest = _TRAIL.sub("", led).strip(" ,;:")
    if len(rest) < len(led.strip(" ,;:")):
        rest = re.sub(r"(?i)(?<=\w)(\s+(?:is|are)|['’]s)$", r"\1 there", rest)      # "how many people are on the camera?"
    if re.match(r"(?i)^\W*look(?:\s+again)?\s+at\s+me\s*[,.;:]\s*\w", rest):                  # "look at me, do I look tired?"
        rest = re.sub(r"(?i)^\W*look(?:\s+again)?\s+at\s+me\s*[,.;:]\s*(?:and\s+)?", "", rest)
    rest = re.sub(r"(?i)^\W*look(?:\s+again)?\s+at\s+me\s+and\s+(?=\w)", "", rest)
    if rest != asked and not rest:
        return None if re.match(rf"(?i)^\W*(?:please\s+)?(?:open|turn\s+on|switch\s+on|start|activate|use|access)\b[^,.]*{_CAMERA}\W*$", asked) else ""
    if _JUST_LOOK.match(rest):
        return ""
    if _ITSELF.search(rest) or not _ASKS.match(rest):
        return None
    return rest + ("?" if re.match(r"(?i)^(?:what|which|who|how|where|is|are|am|do|does)\b", rest) and rest[-1:] not in "?.!" else "")


def best(looks: list[dict[str, Any]]) -> dict[str, Any]:
    """The look that answered; when none did, the one at the clearest frame."""
    from app.perception.looking import is_unclear

    return next((item for item in looks if not is_unclear(str(item["analysis"].get("interpretation") or ""))), looks[0])


def about_movement(question: str) -> bool:
    return bool(_MOVEMENT.search(str(question or "")))


def movement(frames: list[Path]) -> dict[str, Any]:
    """What HAYAT itself measured between the first frame and those after it: the clearest change, or {}."""
    try:
        import cv2

        from app.perception.camera.change import compare, prepare

        pictures = [image for image in (cv2.imread(str(path), cv2.IMREAD_GRAYSCALE) for path in frames) if image is not None]
        if len(pictures) < 2:
            return {}
        first = prepare(pictures[0])
        found = [compare(first, prepare(picture)) for picture in pictures[1:] if picture.shape == pictures[0].shape]
        rank = {"none": 0, "lighting": 1, "whole_picture": 2, "movement": 3}
        return max(found, key=lambda item: (rank[item["kind"]], item["changed_area_pct"])) if found else {}
    except Exception:
        log_swallowed(_log, "comparing the camera's frames")
        return {}


def sheet(frames: list[Path], target: Path) -> Path | None:
    """Up to four frames as one picture, numbered in the order they were taken, no bigger than one frame of the camera."""
    try:
        from PIL import Image, ImageDraw, ImageFont

        chosen = frames if len(frames) <= 4 else [frames[round(at * (len(frames) - 1) / 3)] for at in range(4)]
        pictures = []
        for path in chosen:
            with Image.open(path) as opened:
                pictures.append(opened.convert("RGB"))
        if len(pictures) < 2:
            return None
        wide, high = pictures[0].size
        across = 1 if len(pictures) == 2 and wide > high else 2
        cell = (wide // 2, high // 2) if len(pictures) > 2 else (round(wide * .7), round(high * .7))
        page = Image.new("RGB", (cell[0] * across, cell[1] * -(-len(pictures) // across)), (20, 20, 20))
        draw = ImageDraw.Draw(page)
        size = max(16, cell[1] // 11)
        try:
            font = ImageFont.truetype("arialbd.ttf", size)
        except OSError:
            font = ImageFont.load_default(size)
        for at, picture in enumerate(pictures):
            x, y = at % across * cell[0], at // across * cell[1]
            page.paste(picture.resize((cell[0] - 4, cell[1] - 4)), (x + 2, y + 2))
            draw.rectangle((x + 2, y + 2, x + size + 8, y + size + 8), fill=(255, 196, 0))
            draw.text((x + 8, y + 3), str(at + 1), font=font, fill=(20, 20, 20))
        page.save(target, quality=92)
        return target
    except Exception:
        log_swallowed(_log, "putting the camera's frames on one sheet")
        return None


def look_at(vision: Any, question: str, frames: list[dict[str, Any]], ranked: list[dict[str, Any]], most: int, apart_ms: float, sheet_path: Path) -> tuple[list[dict[str, Any]], dict[str, Any], str]:
    """Ask about the frames: (one entry for each look, the movement measured between them, why it stopped early).

    ``frames``: in the order they were taken; ``ranked``: the clearest first; ``most``: how many looks at the most.
    """
    from app.perception.looking import is_unclear, look

    note = (" It is a frame from the owner's camera, taken a moment ago. If it is too dark, blurred or blank to make things out, say exactly that in one sentence; "
            "do not describe darkness or noise as an abstract pattern.")
    moved: dict[str, Any] = {}
    looks: list[dict[str, Any]] = []
    try:
        if about_movement(question) and len(frames) > 1:
            moved = movement([item["path"] for item in frames])
            if moved.get("moved") and sheet([item["path"] for item in frames], sheet_path):
                told = look(vision, sheet_path).answer(question, (
                    f" The picture is a sheet of frames from one camera, numbered in the order they were taken, {apart_ms / 1000:.1f} seconds apart. It is one scene, not several: "
                    f"answer with what changes from 1 to the last. HAYAT measured between them: {moved['summary']}"))
                looks.append({"frame_index": 0, "quality": ranked[0]["quality"], "analysis": told})
                if not is_unclear(str(told.get("interpretation") or "")):
                    return looks, moved, ""
            elif moved:
                note += f" HAYAT compared the frames before and after it: {moved['summary']}"
        for item in ranked[:max(1, most - len(looks))]:
            told = look(vision, item["path"]).answer(question, note)
            looks.append({"frame_index": item["index"], "quality": item["quality"], "analysis": told})
            if not is_unclear(str(told.get("interpretation") or "")):
                break
    except Exception as exc:
        # A busy vision model (it timed out while the GPU served ANPR or the brain) used to fail the whole
        # observation and lose the text already read. Keep what succeeded; stop asking a busy model.
        return looks, moved, f"{type(exc).__name__}: {str(exc)[:160]}"
    return looks, moved, ""
