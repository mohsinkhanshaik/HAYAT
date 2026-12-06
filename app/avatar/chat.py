"""Chat's view of the existing face, using the same director as the GUI and voice."""
from __future__ import annotations

import re
import time
from typing import Any


def status() -> dict[str, Any]:
    from app.avatar.asset import available
    from app.avatar.director import DIRECTOR
    from app.avatar.library import PRESETS
    from app.avatar_speech import ANIMATION

    state = DIRECTOR.state()
    return {"asset_ready": available(), "view_recently_active": ANIMATION.watched(),
            "expression_count": len(PRESETS), "held": state["held"][0] if state["held"] else None,
            "control_revision": state["revision"], "last_display_receipt": state["displayed"],
            "chat_expression": state["chat"][0] if state["chat"] else None,
            "behaviours": state["settings"],
            "kind": "animated digital face; displayed emotions do not establish subjective feelings or consciousness",
            "open": "Studios > HAYAT's face (live, lip-synced)"}


#: How a chat message addresses the face, read by structure rather than from memorised sentences (until 2026-11-21
#: this matched a handful of exact test sentences such as "talk while smiling on my laptop"):
#:     [hayat,] [please | can you | could you | would you | will you] <action> [strength] [where] [please | now]
_ADDRESS = re.compile(r"^(?:(?:hey|ok|okay)\s+)?(?:hayat|jarvis)[,!:]?\s+")
_POLITE = re.compile(r"^(?:please\s+|kindly\s+|(?:can|could|would|will)\s+you\s+(?:please\s+)?)")
#: "again" is not stripped: "look up again" repeats a search and "look again" retakes a camera picture.
_WHERE = re.compile(r"\s+(?:(?:on|at|in)\s+(?:my|the|your)\s+(?:laptop|desktop|computer|pc|screen|monitor|face(?:\s+window)?|"
                    r"avatar)|(?:with|using)\s+your\s+(?:face|avatar)|for\s+me|please|now|right\s+now)$")
#: Naming the face or the avatar makes a camera-sounding request a face one: "look at me with your avatar".
_FACE_PLACE = re.compile(r"\b(?:with|using|on|in)\s+(?:your|the|my)\s+(?:face|avatar)\b")
#: "smile at 20%", "smile 20%" and "a 20% smile". "Smile 20%." had no "at", matched nothing, and the brain replied
#: "Done" with the face untouched (red-team audit, 2026-11-22).
_PERCENT = re.compile(r"^(?P<action>.+?)\s+(?:(?:at|to)\s+)?(?P<value>\d{1,3})(?:\s*%|\s+percent)$"
                      r"|^(?:an?\s+)?(?P<value2>\d{1,3})(?:\s*%|\s+percent)\s+(?P<action2>.+)$")
#: "look to your left", "turn to the right": the face's own presets, never the screen or the camera ("Look to your
#: left." was read as a request to look at the screen).
_DIRECTION = re.compile(r"^(?P<verb>look|turn|glance)\s+(?:to(?:wards)?\s+)?(?:your|the|my)\s+(?P<way>left|right)$")
#: A bare "stop" right after a face command, while the face still holds it, means the expression ("Smile." "Stop."
#: answered "There is no speech playing." and kept smiling).
_STOP = re.compile(r"^(?:(?:ok(?:ay)?|now)\s+)?(?:stop|stop it|stop that|enough|that's enough|that is enough)$")
_STRENGTH = ((re.compile(r"^(?P<action>.+?)\s+(?:a\s+little(?:\s+bit)?|a\s+bit|slightly|softly|gently)$"), .35),
             (re.compile(r"^(?P<action>.+?)\s+(?:a\s+lot|widely|broadly|fully|really\s+big)$"), .9))
#: Everyday words for the presets (app/avatar/library.py BY_NAME); a preset's own name always works too.
_ALIASES = {
    "smile": "Happy", "give me a smile": "Happy", "give a smile": "Happy", "big smile": "Happy", "look happy": "Happy",
    "grin": "Toothy smile", "show your teeth": "Toothy smile", "show teeth": "Toothy smile", "smirk": "Half smile",
    "laugh": "Laughing", "blink": "Blink", "blink slowly": "Slow blink", "wink": "Wink", "wink at me": "Wink",
    "nod": "Nod (yes)", "nod your head": "Nod (yes)", "nod yes": "Nod (yes)", "shake your head": "Shake (no)",
    "shake your head no": "Shake (no)", "raise your eyebrows": "Brow raise", "raise your brows": "Brow raise",
    "raise one eyebrow": "One brow raise", "raise an eyebrow": "One brow raise", "frown": "Brow furrow",
    "furrow your brow": "Brow furrow", "puff your cheeks": "Cheek puff", "stick out your tongue": "Tongue out",
    "stick your tongue out": "Tongue out", "tilt your head left": "Head tilt left",
    "tilt your head right": "Head tilt right", "turn left": "Turn left", "turn right": "Turn right",
    "turn your head left": "Turn left", "turn your head right": "Turn right", "yawn": "Yawning", "pout": "Pout",
    "look thoughtful": "Thinking", "look surprised": "Surprised", "look shocked": "Shocked",
    "look straight ahead": "Focused", "show your face": "Neutral", "show me your face": "Neutral",
    **{f"look {direction}": f"Look {direction}" for direction in ("left", "right", "up", "down")},
}
#: Words that ask the camera to look unless the face is named ("look at me" takes a picture of the owner).
_FACE_ONLY = {"look at me": "Focused", "look at the camera": "Focused"}
#: Said to make the face talk while it holds the expression (the voice speaks one line).
_WHILE_TALKING = re.compile(r"^(?:talk|speak)\s+while\s+(?:smiling|you\s+smile)|smile\s+while\s+(?:you\s+)?(?:talk|speak)(?:ing)?$")
#: "back to normal" alone ends a standing instruction about answers; the face needs naming for it.
_RELEASE = re.compile(r"^(?:stop\s+smiling|stop\s+(?:holding\s+)?(?:your|the)\s+(?:expression|face)|release\s+(?:your\s+|the\s+)?"
                      r"(?:expression|face)|reset\s+(?:your\s+)?face|(?:put\s+)?(?:your\s+)?face\s+back\s+to\s+normal|"
                      r"return\s+to\s+normal)$")
_STATUS = re.compile(r"^(?:do\s+you\s+have\s+(?:a\s+face|expressions|emotions)|(?:your\s+|hayat'?s?\s+)?(?:avatar|face)\s+status|"
                     r"(?:show|list)\s+(?:me\s+)?(?:all\s+)?your\s+(?:facial\s+)?expressions|what\s+can\s+your\s+face\s+do|"
                     r"what\s+expressions\s+(?:can|do)\s+you\s+(?:make|do|show|have)|check\s+(?:all\s+)?your\s+facial\s+functions)$")
#: "show me your thinking" asks for the reasoning view: after "your" (or a bare "me") the face word is required, as in
#: "show me your thinking face"; "make a sad face" and "show me a curious expression" need none.
_NAMED = re.compile(r"^(?:(?:show|make|hold|play|do)\s+(?P<me>me\s+)?(?P<article>a\s+|an\s+|the\s+|your\s+)?|look\s+)"
                    r"(?P<name>.+?)(?P<suffix>\s+(?:face|expression|gesture|look))?$")
_SIZED = re.compile(r"^(?:give\s+(?:me\s+)?)?an?\s+(?P<size>big|huge|wide|small|little|tiny)\s+(?P<action>.+)$")
_ADJUST = re.compile(r"^(?:smile\s+)?(?:a\s+(?:little\s+|bit\s+)?)?(?P<way>more|less|stronger|softer|bigger|smaller)$")

#: Questions about HAYAT's own feelings or awareness, and whether its face is "only" an animation. They ask about the
#: face rather than for an expression, and they used to miss it: "Can you really feel happy, or is your face only an
#: animation?" read as "can you <ability>?", found no catalog area and waited 69 s on the brain (live, 2026-11-21).
#: They are answered from the face's own record, the same way every time.
_EMOTION = (r"happy|happiness|sad|sadness|unhappy|angry|anger|mad|upset|lonely|loneliness|pain|hurt|joy|love|fear|"
            r"afraid|scared|bored|boredom|jealous|jealousy|excited|excitement|anxious|anxiety|nervous|stressed|stress|"
            r"tired|sleepy|worried|guilt|guilty|proud|pride|ashamed|shame|embarrassed|hate|hatred|frustrated|"
            r"frustration|annoyed|disappointed|grateful|empathy|sympathy|emotions?|feelings?")
_HEDGE = r"(?:(?:really|actually|truly|even|ever|genuinely|honestly|still)\s+)?"
_FEELING_TAIL = (r"(?:\s+(?:when|while|if|about|for|towards?|at\s+all|inside|too|yourself|like\s+(?:a\s+)?(?:person|"
                 r"human|we\s+do|i\s+do|people\s+do))\b.*)?")
_FEELINGS = (
    # "can you feel happy", "do you really have feelings", "do you get lonely when I'm away", "can you be angry"
    re.compile(rf"^(?:(?:but|so|and|then|ok(?:ay)?)\s+)?(?:can|could|do|does|did|will|would)\s+(?:you|u)\s+{_HEDGE}"
               rf"(?:feel|experience|have|get|be(?:come)?)\s+(?:(?:any|real|true|your\s+own|actual)\s+)?"
               rf"(?P<what>{_EMOTION}){_FEELING_TAIL}$"),
    # "can you feel anything" -- the general words only with feel/experience: "can you get something" is an errand.
    re.compile(rf"^(?:(?:but|so|and|then)\s+)?(?:can|could|do|does|did)\s+(?:you|u)\s+{_HEDGE}(?:feel|experience)\s+"
               rf"(?P<what>anything|something|nothing|things){_FEELING_TAIL}$"),
    # "are you conscious", "are you really self-aware", "are you alive or just a program"
    re.compile(rf"^(?:(?:but|so|and|then)\s+)?(?:are|r)\s+(?:you|u)\s+{_HEDGE}(?P<what>conscious|sentient|self[- ]aware|"
               r"alive)(?:\s+(?:at\s+all|in\s+any\s+way|like\s+(?:a\s+)?(?:person|human|us|me)|or\s+(?:just\s+|only\s+)?"
               r"(?:a\s+|an\s+)?(?:program|software|machine|code|ai|bot|computer)))?$"),
    # "is your face only an animation", "are your expressions real", "are your smiles fake"
    re.compile(rf"^(?:(?:but|so|and|then)\s+)?(?:is|are)\s+(?:your|hayat'?s?)\s+(?P<what>face|faces|expressions?|"
               rf"emotions?|feelings?|smiles?)\s+{_HEDGE}(?:(?:only|just|merely|simply)\s+)?(?:an?\s+)?"
               rf"(?P<how>animations?|animated|real|fake|genuine|acting|pretend(?:ing)?|simulated|programmed|for\s+show)$"),
    # "do you mean it when you smile"
    re.compile(rf"^(?:do|does)\s+(?:you|u)\s+{_HEDGE}(?P<how>mean)\s+it\s+when\s+(?:you|u)\s+"
               rf"(?P<what>smile|frown|laugh|look\s+\w+)$"),
)
_AWARE = {"conscious", "sentient", "self-aware", "self aware", "alive"}
_FACE_WORDS = {"face", "faces", "expression", "expressions", "smile", "smiles", "frown", "laugh"}
_GENERAL = {"emotion", "emotions", "feeling", "feelings", "anything", "something", "things"}
_TRUE_WORDS = {"real", "genuine"}
#: The face can show these when asked ("look sad"); a feeling it has no face for is not offered.
_SHOWN = {"happy": "Happy", "happiness": "Happy", "joy": "Joyful", "sad": "Sad", "sadness": "Sad", "unhappy": "Sad",
          "upset": "Sad", "angry": "Angry", "anger": "Angry", "mad": "Angry", "annoyed": "Annoyed",
          "frustrated": "Annoyed", "frustration": "Annoyed", "bored": "Bored", "boredom": "Bored", "excited": "Excited",
          "excitement": "Excited", "tired": "Tired", "sleepy": "Sleepy", "stressed": "Stressed", "stress": "Stressed",
          "proud": "Proud", "pride": "Proud", "grateful": "Grateful", "disappointed": "Disappointed",
          "worried": "Concerned", "anxious": "Concerned", "anxiety": "Concerned", "nervous": "Concerned"}


def feelings_question(text: str) -> str | None:
    """What a question about HAYAT's inner life asks about, or None.

    A feeling ("happy", "feelings", "anything"), an awareness word ("conscious") or, for a question about the face
    itself, "<face word>:<how>" ("face:real", "smiles:fake", "smile:mean"). "Can you really feel happy, or is your face
    only an animation?" -> "happy": each half of an "X, or Y" question is read on its own, and a feeling asked about
    comes before the face.
    """
    value = " ".join(str(text or "").casefold().replace("’", "'").split()).strip(" .!?")
    value = _ADDRESS.sub("", value)
    if not value or re.search(r"[\"“”‘]|(?:^|\s)'|'(?:\s|$)", value):
        return None
    # "are you conscious?", "do you experience anything?" have their own answer (app/self_knowledge.py SELF_EXPERIENCE).
    from app.self_knowledge import recognise

    if recognise(value) is not None:
        return None
    found = []
    for part in re.split(r",?\s+or\s+|,\s*(?:and\s+)?|;\s*|\s+and\s+(?=(?:is|are|do|does|can|could)\b)", value):
        part = part.strip(" .!?")
        for pattern in _FEELINGS:
            if match := pattern.fullmatch(part):
                what = " ".join(match["what"].split())
                how = (match.groupdict().get("how") or "").split(" ")[0]
                if how and what in _FACE_WORDS:
                    what = f"{what}:{how}"
                elif how and what in _GENERAL:     # "are your feelings real?" asks about feelings, not the face
                    what = "feelings"
                found.append(what)
                break
    if not found:
        return None
    return next((word for word in found if word.split(":")[0] not in _FACE_WORDS), found[0])


def _feelings_message(word: str, expression_count: int) -> str:
    face, _, how = word.partition(":")
    if word in _AWARE:
        lead = (f"Nothing shows that I am {word}, so I won't claim it. I'm software: a language model and tools "
                "running on this computer.")
    elif face in _FACE_WORDS and how == "mean":
        lead = f"Not the way a person would. When my face shows a {face}, that is an animation, not a feeling behind it."
    elif face in _FACE_WORDS and how in _TRUE_WORDS:
        lead = "It's a real 3D face drawn live on this computer, but what it shows is animation, not feeling."
    elif face in _FACE_WORDS:
        lead = "Yes. My face is an animation: what it shows is drawn by software, not felt."
    else:
        lead = ("Not the way a person does. Nothing in how I work gives me feelings I could check, so I won't claim "
                + ("to have them." if word in _GENERAL - {"anything", "something", "things"} else f"to feel {word}."))
    shown = _SHOWN.get(word)
    return (f"{lead} " + ("It has" if face in _FACE_WORDS else "What I do have is an animated digital face with")
            + f" {expression_count} expressions. It shows what I'm doing (listening, thinking, speaking), follows the "
            "mood of our conversation and moves its mouth with my voice"
            + (f", and it can look {shown.lower()} when you ask (\"look {shown.lower()}\")" if shown else "")
            + ". Those faces are animations chosen by software, not evidence of feelings or consciousness.")


def _normalise(text: str) -> str:
    value = " ".join(str(text or "").casefold().split()).strip(" .!?")
    value = _ADDRESS.sub("", value)
    while (stripped := _POLITE.sub("", value)) != value:
        value = stripped
    while (stripped := _WHERE.sub("", value)) != value:
        value = stripped
    return value.strip(" .!?,")


def _preset(name: str) -> str | None:
    from app.avatar.library import BY_NAME

    name = name.strip()
    if name in _ALIASES:
        return _ALIASES[name]
    return next((item for item in BY_NAME if item.casefold() == name), None)


def request(text: str, session=None) -> dict[str, Any] | None:
    """Whole requests only: quoted text, negations, questions about faces and hypothetical faces are not commands."""
    value = _normalise(text)
    # Quoted words are talk about a face ("she said 'wink'"); an apostrophe inside a word ("hayat's") is not a quote.
    if not value or re.search(r"[\"“”‘’]|(?:^|\s)'|'(?:\s|$)", value):
        return None
    if feeling := feelings_question(text):
        return {"tool": "avatar_status", "arguments": {"feeling": feeling}}
    if _STATUS.fullmatch(value):
        arguments: dict[str, Any] = {"list_expressions": "expressions" in value or "functions" in value}
        if re.match(r"what\s+(?:can\s+your\s+face\s+do|expressions\s+)|check\s+", value):
            arguments["abilities"] = True
        return {"tool": "avatar_status", "arguments": arguments}
    if _RELEASE.fullmatch(value):
        return {"tool": "avatar_expression", "arguments": {"name": "release"}}
    adjust = _ADJUST.fullmatch(value)
    face_turn = getattr(getattr(session, "last_intent", None), "entities", {}).get("modality") == "avatar"
    if face_turn and _STOP.fullmatch(value):
        from app.avatar.director import DIRECTOR

        if DIRECTOR.state()["held"]:
            return {"tool": "avatar_expression", "arguments": {"name": "release"}}
    if direction := _DIRECTION.fullmatch(value):
        verb = "turn" if direction["verb"] == "turn" else "look"
        value = f"{verb} {direction['way']}"
    if adjust and (value.startswith("smile") or face_turn):
        from app.avatar.director import DIRECTOR

        held = DIRECTOR.state()["held"]
        stronger = adjust["way"] in {"more", "stronger", "bigger"}
        if held and (face_turn or held[0] in {"Happy", "Toothy smile"}):
            strength = min(1.0, max(0.0, held[1] + (.25 if stronger else -.25)))
            return {"tool": "avatar_expression", "arguments": {"name": held[0], "intensity": strength}}
        if value.startswith("smile"):
            return {"tool": "avatar_expression", "arguments": {"name": "Happy", "intensity": .9 if stronger else .4}}
        return None
    if _WHILE_TALKING.fullmatch(value):
        return {"tool": "avatar_expression", "arguments": {"name": "Happy", "intensity": .65, "speak": True}}
    intensity = None
    if sized := _SIZED.fullmatch(value):
        value, intensity = sized["action"], (.9 if sized["size"] in {"big", "huge", "wide"} else .35)
    if percent := _PERCENT.fullmatch(value):
        amount = int(percent["value"] or percent["value2"])
        if amount > 100:
            return None
        value, intensity = percent["action"] or percent["action2"], amount / 100
    else:
        for pattern, strength in _STRENGTH:
            if found := pattern.fullmatch(value):
                value, intensity = found["action"], strength
                break
    name = _preset(value)
    if name is None and value in _FACE_ONLY and _FACE_PLACE.search(" ".join(str(text or "").casefold().split())):
        name = _FACE_ONLY[value]
    if name is None and (named := _NAMED.fullmatch(value)):
        loose = (named["article"] or "").strip() == "your" or (named["me"] and not named["article"])
        if not (loose and not named["suffix"]):
            name = _preset(named["name"]) or _preset(named["name"].removesuffix(" smile") + " smile")
    if name is None:
        return None
    arguments: dict[str, Any] = {"name": name}
    if intensity is not None:
        arguments["intensity"] = intensity
    elif name == "Happy":
        arguments["intensity"] = .65
    return {"tool": "avatar_expression", "arguments": arguments}


def direct_plan(text: str, names: Any) -> list[dict[str, Any]] | None:
    command = request(text)
    if command and command["tool"] in names:
        return [{**command, "description": "Read or direct HAYAT's animated face.",
                 "expected": {"type": "tool_success"}, "max_retries": 0}]
    return None


def register_tools(registry: Any, runtime_supplier=None) -> None:
    from app.avatar.director import DIRECTOR
    from app.avatar.library import BY_NAME

    def read(list_expressions: bool = False, feeling: str = "", abilities: bool = False) -> dict[str, Any]:
        from app.avatar.director import BEHAVIOURS
        from app.avatar.library import CATEGORIES, PRESETS

        value = status()
        ready = ("The face assets are ready. " if value["asset_ready"] else "The face assets need building. ")
        if feeling:
            value["feeling_asked"] = " ".join(str(feeling).casefold().split())[:40]
            value["message"] = (_feelings_message(value["feeling_asked"], value["expression_count"])
                                + " You can see it in " + value["open"] + ".")
        elif abilities:
            def examples(category: str) -> str:
                names = [preset.name for preset in PRESETS if preset.category == category]
                return ", ".join(names[:3]) + (", …" if len(names) > 3 else "")

            groups = "; ".join(f"{category.lower()} ({examples(category)})" for category in CATEGORIES)
            # The settings name her in the third person; this reply is in her own voice.
            on = [label.split(" (")[0].lower().replace("her face", "my face").replace("she is saying", "I'm saying")
                  for key, label in BEHAVIOURS.items() if (value["behaviours"] or {}).get(key, True)]
            value["message"] = (
                f"My face is an animated 3D face with {value['expression_count']} expressions and gestures in "
                f"{len(CATEGORIES)} groups: {groups}. "
                + (f"On its own it does this now: {', '.join(on)}. " if on else "Its own movements are all switched off. ")
                + "Ask for any expression by name or in plain words: \"smile\", \"look surprised\", \"wink\", \"nod\", "
                "\"smile at 40%\", \"talk while smiling\", and \"reset your face\" to let it follow the chat again. "
                "These are animations, not evidence of subjective feelings or consciousness. "
                + ready + "Open it from " + value["open"] + ".")
        else:
            value["message"] = (
                f"I have an animated digital face with {value['expression_count']} expressions and gestures: smiles, "
                "blinks, eye and head movements, hair motion, and a mouth synchronized with my voice. "
                "My displayed expressions follow chat and speech; you can also choose one. "
                "These are animations, not evidence of subjective feelings or consciousness. "
                + ready + "Open it from " + value["open"] + ".")
        if list_expressions:
            value["expressions"] = list(BY_NAME)
            value["message"] += "\nExpressions: " + ", ".join(BY_NAME) + "."
        return value

    def express(name: str, intensity: float = 1.0, speak: bool = False) -> dict[str, Any]:
        from app.execution import current_context
        context = current_context()
        runtime = runtime_supplier() if runtime_supplier else None
        remote = context.principal == "REMOTE_OWNER"
        gui = getattr(runtime, "gui", None)
        if name != "release" and not status()["asset_ready"]:
            raise RuntimeError("The face assets need building before an expression can be shown.")
        if remote:
            prepare = getattr(gui, "prepare_remote_avatar", None)
            if not callable(prepare):
                raise RuntimeError("The desktop renderer is disconnected.")
            prepared = prepare()
            if prepared != "displayed":
                raise RuntimeError(f"The desktop renderer is {prepared.replace('_', ' ')}.")
        before = DIRECTOR.state()["held"]
        unchanged = False
        if name == "release":
            action = "released"
            evidence = {"control_revision": DIRECTOR.release()}
        elif BY_NAME[name].kind == "gesture":
            action = "played"
            gesture = DIRECTOR.play(name, intensity)
            evidence = {"gesture_id": gesture, "control_revision": DIRECTOR.gesture_revision(gesture)}
        else:
            action = "held"
            # "More." at 100 % re-held the same face and answered "Held Sad at 100%" as if it had changed (red-team
            # audit, 2026-11-22): the same expression at the same strength is said to be unchanged.
            unchanged = bool(before) and before[0] == name and abs(float(before[1]) - float(intensity)) < 1e-6
            evidence = {"control_revision": DIRECTOR.hold(name, intensity)}
        receipt = None
        if remote:
            deadline = time.monotonic() + 4
            revision = evidence["control_revision"]
            while time.monotonic() < deadline:
                state = DIRECTOR.state()
                if revision != state["revision"] or getattr(gui, "_closed", True):
                    break
                displayed = state.get("displayed")
                if displayed and displayed[0] == revision:
                    receipt = displayed
                    break
                time.sleep(.025)
            if receipt is None:
                raise RuntimeError("The face controller accepted the action, but no desktop frame confirmed it.")
        if speak:
            voice = getattr(runtime, "voice", None)
            if getattr(voice, "muted", False):
                raise RuntimeError("The expression is set. Desktop voice is muted.")
            if not getattr(voice, "tts", None):
                raise RuntimeError("The expression is set but speech is unavailable.")
            voice.tts.speak("I'm smiling as I speak.", wait=True)
        message = ("Released the held expression. My face follows the conversation again."
                   if action == "released" else f"{action.capitalize()} {name} at {intensity:.0%} on my animated face.")
        if unchanged:
            message = (f"{name} is already at {intensity:.0%}"
                       + (", as strong as my face shows it." if intensity >= 1 else
                          ", as light as it goes." if intensity <= 0 else ", so nothing changed."))
        message += (" The desktop renderer confirmed a frame." if receipt else
                    " Open Studios > HAYAT's face to view it.")
        return {"name": name, "action": action, "intensity": intensity, **evidence,
                "request_id": context.turn_id, "target_renderer": "desktop", "display_receipt": receipt, "message": message}

    registry.register("avatar_status", "Read the real state of your animated digital face and optionally list its "
                      "expressions, describe what it can do, or answer whether you feel what it shows (pass the "
                      "feeling asked about, such as happy, or conscious).",
                      {"type": "object", "properties": {"list_expressions": {"type": "boolean"},
                                                        "feeling": {"type": "string", "maxLength": 40},
                                                        "abilities": {"type": "boolean"}},
                       "additionalProperties": False}, "low", "system_read", read)
    registry.register("avatar_expression", "Show an expression or play a gesture on your digital face, or release a held expression.",
                      {"type": "object", "properties": {"name": {"type": "string", "enum": [*BY_NAME, "release"]},
                       "speak": {"type": "boolean"}, "intensity": {"type": "number", "minimum": 0, "maximum": 1}}, "required": ["name"],
                       "additionalProperties": False}, "low", "application_launch", express)


def report(history: list[dict[str, Any]]) -> str | None:
    messages = []
    for event in history or []:
        result = event.get("result") or {}
        if event.get("tool") in {"avatar_status", "avatar_expression"} and result.get("success"):
            message = (result.get("output") or {}).get("message")
            if message:
                messages.append(message)
    return "\n\n".join(messages) or None
