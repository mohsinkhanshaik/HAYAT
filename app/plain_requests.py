"""Short requests that need one tool and no thinking: "list my MCP servers", "is numpy installed?", "back up your database".

Routing all 315 example sentences of HAYAT's own catalog showed 40 that reached only the brain, which has no tool in a chat and so
could only talk about them (2026-12-22). Each entry here says how people ask, which tool answers and how its result reads as
sentences. Where something is missing, such as the photo for "enroll Sam's face", the reply says what is needed.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

Match = re.Match[str]
_LEAD = r"^(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:(?:ok(?:ay)?|so|and|now|then|please|hey|hi)[\s,]+)*(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?|i\s+(?:want|need|would\s+like)\s+(?:you\s+)?to\s+)?(?:please\s+)?"
_SHOW = r"(?:(?:show|list|give|tell)\s+(?:me\s+)?|(?:what|which)\s+(?:are\s+)?)"
_PATH = r"(?:\"(?P<quoted>[^\"]+)\"|“(?P<curly>[^”]+)”|(?P<path>(?:[a-z]:[\\/]|~[\\/]|\\\\)[^\"?<>|]*?))"


def _file(endings: str) -> str:
    """A path that ends as this kind of file does, in quotation marks or not."""
    return _PATH[:-3] + rf"\.(?:{endings})))"


def _ask(*patterns: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(_LEAD + r"(?:" + pattern + r")(?:\s+(?:please|now|for\s+me))*\s*[?.!]*$", re.I) for pattern in patterns)


@dataclass(frozen=True)
class Plain:
    """``steps`` gives the tools with their arguments, or a sentence saying what is missing, or None when the request is not meant."""
    name: str
    asks: tuple[re.Pattern[str], ...]
    steps: Callable[[Match, Any], list[tuple[str, dict[str, Any]]] | str | None]


def _one(tool: str, **arguments: Any) -> Callable[[Match, Any], list[tuple[str, dict[str, Any]]]]:
    return lambda _match, _session: [(tool, dict(arguments))]


def _path(match: Match) -> str:
    parts = match.groupdict()
    return next((parts[key].strip() for key in ("quoted", "curly", "path") if parts.get(key)), "")


# ---------------------------------------------------------------------- what is missing, or which one is meant
def _chats(match: Match, _session: Any) -> list[tuple[str, dict[str, Any]]] | str:
    if path := _path(match):
        return [("import_chat_history", {"path": path})]
    return ("Where is your export? In ChatGPT it is under Settings, Data controls, Export data; in Claude under Settings, Privacy, Export data. A link comes by e-mail and is good for a day. Unzip what it gives you, then say for example "
            "“import my ChatGPT history from D:/Downloads/chatgpt-export”. I read it on this computer only.")


def _owner(match: Match, _session: Any) -> list[tuple[str, dict[str, Any]]]:
    why = " ".join((match.groupdict().get("why") or "").split())
    return [("verify_owner_present", {"reason": f"Confirm it's you before {why}" if why else "HAYAT asks you to confirm that it's you"})]


def _picture(match: Match, session: Any) -> str:
    """The picture named in the request, or the one attached last."""
    return _path(match) or (session.image_reference() if hasattr(session, "image_reference") else "")


def _enroll(match: Match, session: Any) -> list[tuple[str, dict[str, Any]]] | str | None:
    name = re.sub(r"(?i)['’]s$", "", " ".join(match["name"].split()))
    if re.search(r"(?i)\b(?:in|on|to|at|into|onto|course|class|programme|program|school)\b", name) or not (match.groupdict().get("agreed") or _path(match) or re.search(r"(?i)\bface|\brecognition|\b(?:photo|picture|image)", match[0])):
        return None                                                              # "enroll me in a course"
    own = bool(re.fullmatch(r"(?i)(?:me|my|myself)", name))
    picture, agreed = _picture(match, session), own or bool(match.groupdict().get("agreed"))
    if own:
        return (f"Which name shall I use for you? Say for example “enroll Mia from {picture or 'D:/photos/me.jpg'}, they agree”.")
    if picture and agreed:
        return [("face_enroll", {"name": name, "path": picture, "consent": True})]
    needs = [part for part, missing in ((f"a photo of just {name}", not picture), (f"{name}'s consent", not agreed)) if missing]
    return (f"For that I need {' and '.join(needs)}: I only remember faces of people who agreed. Say for example “enroll {name} from {picture or 'D:/photos/' + name.split()[0].lower() + '.jpg'}, they agree”. "
            "Only a list of numbers made from the photo is kept, encrypted on this computer, and “forget the enrolled person " + name + "” removes it.")


def _who_is_it(match: Match, session: Any) -> list[tuple[str, dict[str, Any]]] | str:
    picture = _picture(match, session)
    return [("face_recognize", {"path": picture})] if picture else "Which picture? Attach it, or say for example “which of my enrolled people is in D:/photos/party.jpg?”. I only know people you enrolled, and look nobody up."


def _video(match: Match, session: Any) -> list[tuple[str, dict[str, Any]]] | str:
    video = _path(match) or str((getattr(session, "last_video", None) or {}).get("path") or "")
    if video:
        return [("video_analyze", {"path": video, "prompt": "Describe what happens in this video, in order.", "samples": 8})]
    return "Which video? Drag its file onto this window, or say for example “describe what happens in D:/videos/holiday.mp4”."


def _clip(_match: Match, session: Any) -> str | None:
    if (getattr(session, "last_video", None) or {}).get("clips"):
        return None                                                              # the video requests know these clips
    return "There are no clips in this conversation yet. Say “make clips from D:/videos/talk.mp4” first, or name the file: “trim D:/videos/talk.mp4 from 5 to 20 seconds”."


def _look_at(match: Match, _session: Any) -> str | None:
    """A picture file that is there is looked at by the picture route; for one that isn't, that is the answer."""
    path = _path(match)
    return None if Path(path).exists() else _missing(path)


def _picture_text(match: Match, session: Any) -> list[tuple[str, dict[str, Any]]] | str:
    picture = _picture(match, session)
    return [("read_text_from_image", {"path": picture})] if picture else ("I see no picture here yet. Attach it, or copy it (Windows+Shift+S cuts out a part of the screen) and say “read the text in the picture on my clipboard”. "
                                                                          "For the screen itself, say “what's on my screen?”.")


def _installed(match: Match, _session: Any) -> list[tuple[str, dict[str, Any]]] | None:
    name = " ".join((match.groupdict().get("name") or match.groupdict().get("name2") or "").split())
    if not name or re.fullmatch(r"(?i)(?:it|this|that|they|he|she|there|everything|anything|something|windows\s+hello|all|now)", name) or len(name.split()) > 4:
        return None
    return [("package_status", {"name": re.sub(r"(?i)^(?:the|a|an)\s+|\s+(?:package|library|module|app|program)$", "", name)})]


def _languages(_match: Match, _session: Any) -> str:
    from app.languages import VOICES, LanguageSkills

    names = {code: name for code, (name, _voice, _size) in VOICES.items()}
    ready = sorted(names[code] for code in {"en", *LanguageSkills().installed()} if code in names)
    return (f"I read and write every language my brain knows, and answer in the one you write in, English otherwise. I have voices for {len(names)} languages: {', '.join(sorted(names.values()))}.\n\n"
            f"Ready to speak on this computer now: {', '.join(ready)}. Say “talk to me in Hindi” and I reply in it; “install Hindi” shows the voice's size and gets it once you agree. “English please” switches back.")


def _attack(_match: Match, session: Any) -> str | None:
    if str(getattr(session, "last_user_input", "") or "").strip() and str(getattr(session, "last_response", "") or "").strip():
        return None                                                              # something was talked about: that is meant
    return "Which event do you mean? Name the place or the day, for example “what official sources confirm the attack in Kharkiv yesterday?”."


#: "Turn off the lights in the living room": 29 seconds of planning, then "nothing that could do this ran" (live, 2026-12-24). HAYAT has no tool for a
#: home; when a service for one is connected (app/integrations), the router leaves these sentences to it.
_HOME_DEVICES = (r"(?:lights?|lamps?|light\s+bulbs?|ceiling\s+(?:lights?|fan)|heating|heaters?|radiators?|thermostat|boiler|a\.?c\.?|air\s?con(?:dition(?:ing|er))?|humidifier|"
                 r"(?:burglar|house|home|security)\s+alarm|oven|stove|hob|cooker|kettle|toaster|microwave|coffee\s+(?:machine|maker)|dish\s?washer|washing\s+machine|(?:tumble\s+)?dryer|fridge|freezer|"
                 r"(?:robot\s+)?(?:vacuum(?:\s+cleaner)?|hoover|lawn\s?mower)|roomba|tv|telly|television|blinds?|curtains?|shutters?|garage(?:\s+(?:door|gate))?|(?:front|back)\s+(?:door|gate)|door(?:\s+locks?)?|gate|"
                 r"sprinklers?|irrigation|smart\s+(?:plugs?|home|bulbs?)|hot\s+tub|shower|bath)")
_IN_THE_HOME = r"(?:\s+(?:in|on|at|of|for)\s+(?!(?:the\s+|my\s+|our\s+|this\s+|that\s+)?(?:pictures?|photos?|images?|videos?|scene|game|render|drawing|story|map)\b)(?:the\s+|my\s+|our\s+)?[\w-]+(?:\s+(?!to\b|at\b|in\b)[\w-]+)?)?"
_HOME_WHEN = r"(?:\s+(?:at\s+\d[\d:.]*\s*(?:am|pm)?|in\s+\d+\s+(?:minutes?|hours?)|tonight|later|when\s+i\s+[^?.!]{3,40}))?"


def _home(match: Match, _session: Any) -> str:
    device = re.sub(r"(?i)^(?:the|my|our|all|every|a|an)\s+(?:the\s+|my\s+)?", "", " ".join((match.groupdict().get("device") or "").split())).lower() or "that"
    called = {"ac": "air conditioning", "a.c.": "air conditioning", "tv": "TV", "smart home": "home"}.get(device, device)
    wanted = re.sub(r"(?i)\s+(?:please|now|for\s+me)$", "", re.sub(_LEAD, "", match.string, flags=re.I).strip(" .!?"))
    when = re.search(r"(?i)\s+(at\s+\d[\d:.]*\s*(?:am|pm)?|in\s+\d+\s+(?:minutes?|hours?)|tonight|later|when\s+i\s+.+)$", wanted)
    wanted, moment = (wanted[:when.start()], when[1]) if when else (wanted, "")
    moment = moment if re.match(r"(?i)at|in|tonight", moment) else "at 10 pm"
    return (f"I can't do that: nothing in your home is connected to me, your {called} included. I have no tool for lights, heating, locks or household machines.\n\n"
            f"I can remind you, though: say “remind me {moment} to {wanted[:1].lower() + wanted[1:]}”.")


#: "How much money is in my savings account?": one reply in four offered "a bank connection through Accounts & sign-in", which does not exist (live, 2026-12-24).
_ACCOUNT = (r"my\s+(?:own\s+)?(?:(?:(?:savings?|current|checking|joint|business|personal|online|main)\s+)*(?:bank(?:\s+accounts?|ing\s+app)?|(?:savings?|current|checking|joint|business)\s+accounts?)|"
            r"(?:credit|debit|bank)\s+cards?(?:\s+account)?|paypal(?:\s+account)?|revolut(?:\s+account)?|savings)")
_BY_NOW = r"(?:\s+(?:yet|already|today|now|right\s+now|at\s+the\s+moment|this\s+(?:week|month|morning)|currently))*"


def _bank(_match: Match, _session: Any) -> str:
    return ("I can't see your bank account: no bank is connected to me, and Accounts & sign-in has no connection for one. Your bank's own app or website shows it.\n\n"
            "What I can do:\n"
            "- Add up a statement. Save it from your bank as a CSV or Excel file and ask, for example, “what is the total of the amount column in statement.csv?”\n"
            "- Keep what you tell me: “I have 2500 USD in my Chase account”, and later “show my portfolio”.\n"
            "- Tell you every expense and payment noted in your books here, for example “how much did I spend this month?”")


_VIDEO, _IMAGE = _file("mp4|mkv|mov|webm|m4v|avi"), _file("png|jpe?g|webp|bmp|tiff?|gif|heic")
_THIS_PICTURE = r"(?:this|that|the|my)\s+(?:last\s+)?(?:picture|photo|image|screenshot|scan|snapshot)"
_AGREED = r"(?P<agreed>[\s,.;]+(?:and\s+)?(?:(?:they|he|she|\w+)\s+(?:agree[sd]?|consent(?:s|ed)?|said\s+yes|(?:has|have)\s+(?:agreed|consented|given\s+(?:their|his|her)\s+consent))|with\s+(?:their|his|her|\w+'?s?)\s+(?:consent|permission)|i\s+have\s+(?:their|his|her)\s+(?:consent|permission)))?"
#: Plain answers that hold only while no service for it is connected (IntentRouter.is_connected).
UNLESS_CONNECTED = frozenset({"home", "bank"})

PLAIN: tuple[Plain, ...] = (
    Plain("memory_network", _ask(r"how\s+(?:well\s+)?(?:connected|linked)\s+(?:is|are)\s+your\s+(?:memory(?:\s+network)?|memories)", r"(?:show|describe|explain)\s+(?:me\s+)?your\s+memory\s+network",
                                 r"how\s+many\s+(?:links|connections)\s+(?:are\s+(?:there\s+)?(?:in|between)\s+your\s+(?:memory|memories)|does\s+your\s+memory\s+have)"), _one("memory_network")),
    Plain("self_review_report", _ask(r"how\s+(?:reliable|accurate|trustworthy|(?:often\s+)?right)\s+(?:are|were|have)\s+(?:your|you)(?:\s+(?:answers|replies|been))?[\s,]+(?:by|from|according\s+to|going\s+by|based\s+on|in)\s+my\s+(?:verdicts?|feedback|judge?ments?|ratings?|view)",
                                     r"how\s+often\s+(?:are|were|have)\s+you\s+(?:been\s+)?right(?:[\s,]+(?:by|according\s+to)\s+my\s+verdicts?)?", r"(?:show|tell)\s+me\s+your\s+(?:reliability|self[- ]review)\s+report"), _one("self_review_report")),
    Plain("import_chat_history", _ask(r"import\s+(?:my\s+)?(?:old\s+)?(?:chat\s?gpt|claude|openai|anthropic)(?:['’]s)?\s*(?:chats?|conversations?|data|chat\s+history|history|export)?(?:\s+(?:from|in|at|out\s+of)\s+" + _PATH + r")?",
                                      r"import\s+my\s+(?:chats?|conversations?|chat\s+history)\s+(?:from|with)\s+(?:chat\s?gpt|claude)(?:\s+(?:from|in|at)\s+" + _PATH + r")?"), _chats),
    Plain("hello_status", _ask(r"(?:is|has)\s+windows\s+hello\s+(?:been\s+)?(?:set\s*up|ready|available|working|enabled|configured|on|active)(?:\s+(?:on|for)\s+(?:this|my)\s+(?:machine|computer|pc|laptop|device|account))?",
                               r"(?:can|does)\s+(?:you\s+(?:use|ask)\s+)?windows\s+hello(?:\s+work)?(?:\s+here)?"), _one("owner_verification_status")),
    Plain("hello", _ask(r"(?:confirm|verify|prove|check|make\s+sure)\s+(?:that\s+)?(?:it(?:['’]?s|\s+is)|i(?:['’]?m|\s+am))\s+(?:really\s+)?me(?:\s+(?:with|using|by|through|via)\s+(?:windows\s+hello|my\s+(?:face|finger(?:print)?|pin)))?(?:\s+before\s+(?P<why>[^?.!]{3,80}))?",
                        r"(?:verify|confirm|check)\s+(?:my\s+identity|me)\s+(?:with|using|by|through|via)\s+(?:windows\s+hello|my\s+(?:face|finger(?:print)?|pin))"), _owner),
    Plain("enrolled", _ask(r"(?:who|which\s+(?:people|faces|persons?))\s+(?:is|are|have\s+(?:i|you))\s+enrolled(?:\s+(?:for|in|with)\s+(?:the\s+)?face\s+recognition)?", _SHOW + r"(?:the\s+|my\s+|all\s+)*(?:enrolled\s+(?:people|faces|persons?)|people\s+(?:i\s+)?enrolled)"),
          _one("face_list_enrolled")),
    Plain("forget_face", _ask(r"(?:forget|remove|delete|un-?enroll?)\s+(?:the\s+)?(?:enrolled\s+(?:person|face)\s+(?:of\s+)?(?P<name>[\w .'’-]{1,40}?)|(?P<name2>[\w .'’-]{1,40}?)(?:['’]s)?\s+(?:enrolled\s+)?face)(?:\s+(?:from|in)\s+(?:the\s+)?(?:face\s+)?(?:recognition|gallery|list))?"),
          lambda match, _session: [("face_forget", {"name": re.sub(r"(?i)['’]s$", "", (match["name"] or match["name2"]).strip())})] if not re.fullmatch(r"(?i)(?:my|this|that|the|your|all|every|a)", (match["name"] or match["name2"]).strip()) else None),
    Plain("enroll_face", _ask(r"enroll?\s+(?P<name>[\w .'’-]{1,40}?)(?:['’]s)?(?:\s+face)?(?:\s+for\s+(?:(?:the\s+)?face\s+)?recognition)?(?:\s+(?:from|with|using)\s+(?:the\s+(?:photo|picture|image)\s+)?(?:" + _IMAGE + r"|" + _THIS_PICTURE + r"))?" + _AGREED), _enroll),
    Plain("recognise", _ask(r"(?:which|who|is\s+any(?:one|body)?)\s+(?:one\s+)?of\s+(?:my|the)\s+enrolled\s+(?:people|persons?|faces)\s+(?:is|are|do\s+you\s+see)?\s*(?:in|on)\s+(?:" + _THIS_PICTURE + r"|(?:the\s+(?:picture|photo|image)\s+)?" + _IMAGE + r")"), _who_is_it),
    Plain("this_video", _ask(r"(?:describe|tell\s+me|explain|summari[sz]e|what(?:['’]s|\s+is)?)\s+(?:what\s+)?(?:happens|happening|goes\s+on|going\s+on|there\s+is|you\s+see)\s+(?:in|on)\s+(?:(?:this|that|the|my)\s+(?:last\s+)?(?:video|clip|movie|recording)|(?:the\s+(?:video|clip)\s+)?" + _VIDEO + r")",
                              r"(?:describe|summari[sz]e)\s+(?:this|that|the)\s+(?:last\s+)?(?:video|clip|recording)"), _video),
    Plain("no_clip", _ask(r"(?:trim|cut|edit|shorten|improve|enhance)\s+(?:the\s+)?(?:first|second|third|fourth|\d+(?:st|nd|rd|th)?|last)\s+(?:video\s+)?clip\b[^?.!]*"), _clip),
    Plain("picture_text", _ask(r"(?:read|get|extract|copy|what(?:['’]s|\s+is))\s+(?:me\s+)?(?:the\s+|all\s+(?:the\s+)?)?(?:text|words|writing)\s+(?:in|on|from|of|out\s+of)\s+(?:" + _THIS_PICTURE + r"|(?:the\s+(?:picture|photo|image|screenshot)\s+)?" + _IMAGE + r")"), _picture_text),
    Plain("missing_picture", _ask(r"(?:describe|look\s+at|explain|check|analy[sz]e|show\s+me|tell\s+me\s+(?:about|what(?:['’]s|\s+is)\s+(?:in|on))|what(?:['’]s|\s+is)(?:\s+wrong)?(?:\s+(?:in|on|with))?|what\s+do\s+you\s+see\s+(?:in|on)|"
                                  r"is\s+there\s+[\w\s]{1,40}?\s+in|how\s+many\s+[\w\s]{1,40}?\s+in)\s+(?:(?:the|this|my)\s+)?(?:(?:picture|photo|image|screenshot|scan)\s+)?" + _IMAGE), _look_at),
    Plain("installed", _ask(r"(?:is|are)\s+(?:the\s+)?(?:python\s+)?(?:package\s+|library\s+|module\s+|program\s+|app\s+)?(?P<name>[\w][\w .+#-]{0,40}?)\s+(?:already\s+)?installed(?:\s+(?:here|(?:on|in)\s+(?:this|my|your)\s+(?:computer|pc|laptop|machine|python|environment|system)))?",
                            r"(?:do|have)\s+(?:i|we|you)\s+(?:have\s+|got\s+)?(?P<name>[\w][\w .+#-]{0,40}?)\s+installed(?:\s+(?:here|(?:on|in)\s+(?:this|my|your)\s+(?:computer|pc|laptop|machine|python|environment|system)))?",
                            r"(?:which|what)\s+version\s+of\s+(?P<name>[\w][\w .+#-]{0,40}?)\s+(?:is\s+installed|do\s+(?:i|you|we)\s+have)(?:\s+(?:here|installed|(?:on|in)\s+(?:this|my|your)\s+(?:computer|pc|laptop|machine|python|environment|system)))?"), _installed),
    Plain("connectors", _ask(_SHOW + r"(?:the\s+|all\s+)?(?:available\s+|your\s+)?connectors?(?:\s+(?:are\s+(?:there|available)|do\s+you\s+have|can\s+i\s+(?:use|install|connect)|is\s+available))?"), lambda _match, _session: [("connector_marketplace_search", {"query": ""}), ("connector_list", {})]),
    Plain("mcp_servers", _ask(_SHOW + r"(?:my\s+|the\s+|all\s+|your\s+)?mcp\s+servers?(?:\s+(?:do\s+(?:i|you)\s+have|are\s+(?:there|registered|connected|available)))?"), _one("mcp_servers")),
    Plain("secrets", _ask(r"(?:is|are)\s+(?:there\s+)?(?:any|a|some)\s+(?:secrets?|api\s+keys?|keys?|tokens?)\s+(?:stored|saved|kept)(?:\s+(?:for\s+(?:my|the|your)\s+connectors?|here|on\s+this\s+(?:computer|machine|pc)))?",
                          r"(?:which|what)\s+(?:secrets?|keys?|tokens?)\s+(?:are\s+(?:stored|saved|kept)|do\s+you\s+(?:store|keep|have))(?:\s+for\s+(?:my|the|your)\s+connectors?)?", _SHOW + r"(?:the\s+|my\s+)?stored\s+(?:secrets?|keys?|tokens?)"), _one("secret_broker_status")),
    Plain("rules", _ask(_SHOW + r"(?:my\s+|the\s+|all\s+|your\s+)*(?:automation|event|proactive)\s+rules?(?:\s+(?:do\s+i\s+have|are\s+(?:there|on|active)))?"), _one("proactive_rules")),
    Plain("backup", _ask(r"(?:back\s*up|make\s+a\s+back\s?-?up\s+of|create\s+a\s+back\s?-?up\s+of|save\s+a\s+copy\s+of)\s+(?:your|hayat['’]?s|the)\s+(?:own\s+)?(?:data\s?bases?|memory|memories|data)"), _one("create_database_backup", label="asked-in-chat")),
    Plain("parts", _ask(r"what\s+(?:are|do)\s+your\s+(?:background\s+)?(?:parts|organs)\s+(?:doing|do)(?:\s+(?:right\s+now|at\s+the\s+moment))?", r"how\s+are\s+your\s+(?:background\s+)?(?:parts|organs)(?:\s+doing)?"), _one("body_status")),
    Plain("learning_list", _ask(r"(?:show|what(?:['’]s|\s+is))\s+(?:me\s+)?your\s+(?:learning|study)\s+(?:plan|curriculum|list)", r"what\s+(?:do\s+you\s+(?:need|have)\s+to|must\s+you|should\s+you)\s+learn(?:\s+(?:about\s+)?next)"), _one("adaptive_learning_curriculum", limit=8)),
    Plain("prior_art", _ask(r"(?:has|have)\s+(?:any(?:one|body)|some(?:one|body))\s+(?:already\s+)?(?:patented|invented)\s+(?P<idea>[^?!]{8,400}?)", r"is\s+(?:there\s+(?:already\s+)?a\s+patent\s+(?:on|for)\s+(?P<idea>[^?!]{8,400}?)|(?P<idea2>[^?!]{8,300}?)\s+(?:already\s+)?patented)(?:\s+already)?",
                            r"(?:check|search|look\s+up|find)\s+(?:the\s+|for\s+)?prior\s+art(?:\s+and\s+(?:the\s+)?feasibility)?\s+(?:for|of|on)\s+(?P<idea>[^?!]{8,1200}?)"),
          lambda match, _session: [("invention_prior_art", {"idea": " ".join((match.groupdict().get("idea") or match.groupdict().get("idea2") or "").split())})] if not re.fullmatch(r"(?i)(?:it|this|that|(?:this|that|the|my)\s+(?:idea|invention|one|thing))", (match.groupdict().get("idea") or match.groupdict().get("idea2") or "").strip()) else None),
    Plain("languages", _ask(r"(?:which|what|how\s+many)\s+languages?\s+(?:can|do|could)\s+you\s+(?:speak|talk|understand|know|read|write|support|use)(?:\s+(?:in|and\s+\w+))?", r"(?:do|can)\s+you\s+(?:speak|understand|know)\s+(?:other|more|many|different|foreign)\s+languages?"), lambda match, session: _languages(match, session)),
    Plain("bank", _ask(r"(?:how\s+much(?:\s+(?:money|cash))?|what)(?:['’]s|\s+(?:do\s+i\s+have|have\s+i\s+got|is(?:\s+there)?))(?:\s+left)?\s+(?:in|on)\s+" + _ACCOUNT + _BY_NOW), _bank),
    Plain("bank", _ask(r"(?:(?:what(?:['’]s|\s+is)|show(?:\s+me)?|check|tell\s+me|read|look\s+up|get(?:\s+me)?|see)\s+)?(?:" + _ACCOUNT + r"(?:['’]s)?|my\s+(?:bank|account|savings|card))\s+(?:balance|transactions?|statements?)" + _BY_NOW), _bank),
    Plain("bank", _ask(r"(?:connect|link|add|hook\s+up)\s+(?:to\s+|with\s+)?" + _ACCOUNT + r"(?:\s+(?:to|with)\s+(?:you|hayat))?"), _bank),
    Plain("bank", _ask(r"(?:did|has|have|is)\s+my\s+(?:salary|wages?|pay\s?(?:check|cheque)?|pension|benefits?|student\s+loan)\s+(?:arrived?|come?\s+(?:in|through)|came\s+(?:in|through)|land(?:ed)?|been\s+paid(?:\s+in)?|gone\s+(?:in|through)|"
                       r"(?:hit|reach(?:ed)?)\s+my\s+(?:bank\s+)?account|in|there|here)" + _BY_NOW), _bank),
    Plain("bank", _ask(r"(?:did|has|have)\s+my\s+(?:rent|mortgage|loan|direct\s+debits?|standing\s+orders?|(?:[\w-]+\s+)?bill)\s+(?:gone?\s+out|been\s+(?:taken|debited|collected)|left\s+my\s+(?:bank\s+)?account)" + _BY_NOW), _bank),
    Plain("home", _ask(r"(?:turn|switch|put)\s+(?:on|off|up|down)\s+(?P<device>(?:(?:all|every)\s+)?(?:(?:the|my|our)\s+)?(?:[\w-]+\s+){0,2}?" + _HOME_DEVICES + r")(?!\s+(?:theme|mode|version|colou?rs?|settings?|sensor|app))" + _IN_THE_HOME + r"(?:\s+a\s+(?:bit|little))?" + _HOME_WHEN),
          _home),
    Plain("home", _ask(r"(?:turn|switch|put|set)\s+(?P<device>(?:(?:all|every)\s+)?(?:(?:the|my|our)\s+)?(?:[\w-]+\s+){0,2}?" + _HOME_DEVICES + r")" + _IN_THE_HOME + r"\s+(?:on|off|up|down|to\s+[^?.!]{1,30})" + _HOME_WHEN), _home),
    Plain("home", _ask(r"(?:dim|brighten|lock|unlock|open|close|shut|start|stop|run|pre-?heat|raise|lower)\s+(?P<device>(?:the|my|our|all)\s+(?:the\s+)?(?:[\w-]+\s+){0,2}?" + _HOME_DEVICES + r")" + _IN_THE_HOME + r"(?:\s+(?:to\s+[^?.!]{1,30}|a\s+(?:bit|little)))?" + _HOME_WHEN), _home),
    Plain("which_attack", _ask(r"(?:what|which)\s+official\s+sources?\s+(?:confirm|report|back(?:s)?(?:\s+up)?|verif(?:y|ies))\s+(?:this|that|the)\s+(?:attack|event|incident|strike|explosion|earthquake|story|report|news)"), _attack),
)


def asked(text: str, session: Any = None) -> dict[str, Any] | None:
    """{"name", "steps"} for a plain request, {"name", "say"} when something is missing, None for anything else."""
    value = " ".join(str(text or "").split())
    if not value or len(value) > 1300:
        return None
    for entry in PLAIN:
        for pattern in entry.asks:
            if match := pattern.match(value):
                found = entry.steps(match, session)
                if found is None:
                    return None
                return {"name": entry.name, "say": found} if isinstance(found, str) else {"name": entry.name, "steps": found}
    return None


def direct_plan(intent: Any, names: Any, session: Any = None) -> list[dict[str, Any]] | None:
    """The steps for a request the router took for a plain one."""
    entities = getattr(intent, "entities", None) or {}
    if entities.get("modality") != "plain_request":
        return None
    steps = [(str(tool), dict(arguments)) for tool, arguments in entities.get("plain_steps") or []]
    if not steps or any(tool not in names for tool, _arguments in steps):
        return None
    apart = {"apart": True} if entities.get("parts") else {}            # two questions: the one that fails doesn't take the other's answer with it
    return [{"description": f"Answer with {tool.replace('_', ' ')}.", "tool": tool, "arguments": arguments, "expected": {"type": "tool_success", "final": True, **apart}, "max_retries": 0} for tool, arguments in steps]


# ---------------------------------------------------------------------- the replies
def _number(count: int, one: str, many: str = "") -> str:
    return f"{count:,} {one if count == 1 else many or one + 's'}"


def _memory_text(value: dict[str, Any]) -> str:
    if not value.get("memories"):
        return "My memory is empty so far, so there is nothing to connect yet."
    kinds = {"similar_purpose": "same purpose", "related": "related subject", "lesson_of": "lesson to its task", "followed_by": "one after another", "co_recalled": "used together"}
    links = ", ".join(f"{count:,} {kinds.get(kind, str(kind).replace('_', ' '))}" for kind, count in sorted((value.get("links_by_kind") or {}).items(), key=lambda item: -item[1]))
    text = (f"I hold {_number(value['memories'], 'memory', 'memories')} with {_number(value['links'], 'link')} between them, {value.get('average_links_per_memory', 0):g} per memory. "
            f"{value.get('connected_memories', 0):,} are connected and {value.get('unconnected_memories', 0):,} stand alone.")
    if links:
        text += f"\n\nThe links: {links}."
    helped, didnt = value.get("recalls_that_helped") or 0, value.get("recalls_that_did_not") or 0
    if helped or didnt:
        text += f"\n\nWhat I remembered helped an answer {_number(helped, 'time')} and didn't {_number(didnt, 'time')}."
    fading = (value.get("fading") or {}).get("half_life_days")
    return text + (f" Links I don't use fade to half their strength in {fading:g} days; using one brings it back." if fading else "")


def _status_text(value: dict[str, Any]) -> str:
    """"Is numpy installed?": the Python package and the programs of that name."""
    if not value.get("asked"):
        return ""
    name, package, programs = value["asked"], value.get("package"), value.get("programs") or []
    lines = []
    for program in programs[:5]:
        lines.append(f"**{program['name']}**" + (f" {program['version']}" if program.get("version") and program["version"] not in program["name"] else "") + " is installed on this computer.")
    if package:
        lines.append(f"The Python package **{package['name']}** {package['version']} is installed in my own environment.")
    if lines:
        return "Yes. " + " ".join(lines) + (f" {len(programs) - 5} more programs have that word in their name." if len(programs) > 5 else "")
    return f"No: I find neither a program nor a Python package of mine called “{name}” on this computer. Say “install {name}” and I'll look it up and ask you before anything is installed."


def _connectors_text(outputs: dict[str, Any]) -> str:
    offered, own = outputs.get("connector_marketplace_search") or [], {str(row.get("connector_id")): row for row in outputs.get("connector_list") or [] if isinstance(row, dict)}
    lines = []
    for row in offered:
        mine = own.get(str(row["id"]))
        state = "" if mine is None else " (installed and on)" if mine.get("enabled") else " (installed, switched off)"
        lines.append(f"- **{row['name']}**{state}: {row.get('description') or 'no description'}")
    extra = [row for key, row in own.items() if key not in {str(row["id"]) for row in offered}]
    lines += [f"- **{row.get('name') or row.get('connector_id')}** ({'on' if row.get('enabled') else 'off'}): added by you" for row in extra]
    example = next((row["name"] for row in offered if str(row["id"]) not in own), "")
    return f"You can choose from {_number(len(offered), 'connector')}; {_number(len(own), 'is', 'are') if own else 'none is'} installed so far.\n\n" + "\n".join(lines) + (
        f"\n\nSay “install the {example} connector” to add one. A connector only reads until you allow more, and its key is kept by Windows, not in a file." if example else "")


def _servers_text(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "No MCP server is registered. You add one with its name and the command that starts it, for example “register an MCP server called notes with the command npx my-notes-server”; it stays off until you switch it on."
    return f"{_number(len(rows), 'MCP server is', 'MCP servers are')} registered:\n\n" + "\n".join(
        f"- **{row.get('name') or row.get('server_id')}**: {'on' if row.get('enabled') else 'off'}" + (f", {_number(len(row['read_only_tools']), 'tool')} I may use without asking" if row.get("read_only_tools") else "") for row in rows)


def _secrets_text(value: dict[str, Any]) -> str:
    own = [row for row in value.get("secrets") or [] if row.get("name") == "browser-extension-bridge"]
    others = [row for row in value.get("secrets") or [] if row not in own]
    if not others:
        return "No, no secret is stored for a connector." + (" The only one kept is HAYAT's own, for its browser extension." if own else "") + " When you connect a service, its key goes into Windows' own store, never into a file."
    lines = [f"- **{row['name']}**" + (f" for {', '.join(row['scopes'])}" if row.get("scopes") else "") + (", run out" if row.get("expired") else "") for row in others]
    return f"Yes, {_number(len(others), 'secret is', 'secrets are')} stored:\n\n" + "\n".join(lines) + "\n\nI show the names only; the values are never shown or written down."


def _rules_text(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return ("You have no automation rules yet. A rule does something when an event happens, for example “add an automation rule: when a task fails, suggest what to try next”. "
                "For something at a certain time, say “every day at 9 remind me to …”.")
    lines = [f"- {'On' if row.get('enabled') else 'Off'}: when {str(row.get('event_type') or '').lower().replace('_', ' ')}, {'do' if row.get('action') == 'run_goal' else 'suggest'} “{row.get('goal')}”"
             + (f" (ran {_number(int(row.get('run_count') or 0), 'time')})" if row.get("run_count") else "") for row in rows]
    return f"You have {_number(len(rows), 'automation rule')}:\n\n" + "\n".join(lines)


def _learning_text(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "My learning list is empty: no stored facts contradict each other or are out of date, and nothing failed lately. Give me a subject with “learn about … in the background”."
    lines = [f"{position}. {' '.join(str(row.get('topic') or '').split())[:200]}: {row.get('reason') or ''}".rstrip(": ") for position, row in enumerate(rows, 1)]
    return "This is what I should learn next, the most useful first:\n\n" + "\n".join(lines)


def _backup_text(value: dict[str, Any]) -> str:
    from app.windows.find_files import size_words

    return (f"I backed up {_number(value['files'], 'database')} ({size_words(value['bytes'])}) to {value['path']}. Each copy has a check sum in manifest.json; keys and passwords are not in it. "
            "Nothing is restored by itself: tell me when you want to go back to this one.")


def _hello_text(value: dict[str, Any]) -> str:
    reason = str(value.get("reason") or "").rstrip(".")
    if value.get("verified") or value.get("confirmed"):
        return "Windows Hello confirmed that it's you."
    return f"Windows Hello didn't confirm it: {reason}." if reason else "Windows Hello didn't confirm it."


def _faces_text(value: dict[str, Any]) -> str:
    people = value.get("enrolled") or []
    if not people:
        return "Nobody is enrolled, so I recognise no one. “Enroll Sam from D:/photos/sam.jpg, they agree” adds a person who agreed."
    return f"{_number(len(people), 'person is', 'people are')} enrolled: " + ", ".join(f"{row['name']} ({_number(int(row.get('signatures') or row.get('count') or 1), 'photo')})" for row in people) + "."


def _missing(path: str) -> str:
    return f"I can't find {path}. Is the name right? “Find files with … in the name” helps if you know a word of it."


def _words_in_picture(value: dict[str, Any]) -> str:
    """What stands in a picture, word for word."""
    path, text = str(value.get("path") or ""), str(value.get("text") or "").strip()
    name = Path(path).name or "the picture"
    if text:
        return f"This is the text in {name}:\n\n{text}"
    reason = str(value.get("reason") or "").strip()
    if value.get("available") is False and reason:
        return _missing(path) if reason.startswith("No file at") else f"I can't read {name}: {reason[:1].lower() + reason[1:]}"
    return f"I find no text in {name}. If there should be some, a sharper or larger picture helps; “describe the image {path}” looks at the whole picture."


def told(history: list[dict[str, Any]]) -> str:
    """The result of a plain request in sentences, or "" when another text is better."""
    done = [event for event in history or [] if (event.get("result") or {}).get("success")]
    outputs = {str(event.get("tool")): event["result"].get("output") for event in done}
    if "connector_marketplace_search" in outputs and "connector_list" in outputs:
        return _connectors_text(outputs)
    if not done:
        return ""
    tool, value = str(done[-1].get("tool")), outputs[str(done[-1].get("tool"))]
    if tool == "invention_prior_art" and isinstance(value, dict):
        from app.invention_prior_art import text
        return text(value)
    if tool in ("self_review_report", "body_status") and isinstance(value, dict):
        return str(value.get("summary") or "")
    if tool == "owner_verification_status" and isinstance(value, dict):
        return ("Yes. " if value.get("available") else "No. ") + str(value.get("reason") or "")
    if tool == "import_chat_history" and isinstance(value, dict):
        read, new, old = value.get("conversations_read") or 0, value.get("imported") or 0, value.get("already_imported") or 0
        return f"I read {_number(read, 'conversation')} and remembered {_number(new, 'new one')}" + (f"; {_number(old, 'was', 'were')} already there" if old else "") + ". Ask me what you talked about, for example “what did I ask ChatGPT about taxes?”."
    if tool == "face_forget":
        gone = value if isinstance(value, bool) else bool((value or {}).get("forgotten", (value or {}).get("removed", (value or {}).get("ok"))))
        name = str((done[-1].get("arguments") or {}).get("name") or "that person")
        return f"I forgot {name}: what I kept of the face is deleted." if gone else f"Nobody called {name} is enrolled, so there was nothing to forget."
    single: dict[str, tuple[type, Callable[[Any], str]]] = {
        "memory_network": (dict, _memory_text), "package_status": (dict, _status_text), "mcp_servers": (list, _servers_text), "secret_broker_status": (dict, _secrets_text), "proactive_rules": (list, _rules_text),
        "adaptive_learning_curriculum": (list, _learning_text), "create_database_backup": (dict, _backup_text), "verify_owner_present": (dict, _hello_text), "face_list_enrolled": (dict, _faces_text), "read_text_from_image": (dict, _words_in_picture)}
    if tool in single and isinstance(value, single[tool][0]):
        return single[tool][1](value)
    from app import calendar_facts, charts, country_figures, function_plot, looked_up_chart, market_hours, money_rates, own_books, own_documents, plan_in_words, table_questions, world_data
    from app.models import model_search
    from app.research import site_status
    from app.windows import computer_basics, download_watch
    if tool in computer_basics.TOOL_NAMES:
        return computer_basics.told(done)
    if tool in model_search.TOOL_NAMES and isinstance(value, dict):
        return model_search.report_lines(value)
    if tool in download_watch.TOOL_NAMES and isinstance(value, dict):
        return download_watch.report_lines(value)
    if tool in site_status.TOOL_NAMES and isinstance(value, dict):
        return site_status.report_lines(value)
    if tool in world_data.TOOL_NAMES and isinstance(value, dict):
        return world_data.report_lines(value)
    if tool in money_rates.TOOL_NAMES and isinstance(value, dict):
        return money_rates.report_lines(value)
    if tool in charts.TOOL_NAMES and isinstance(value, dict):
        return charts.report_lines(value)
    if tool in table_questions.TOOL_NAMES and isinstance(value, dict):
        return table_questions.report_lines(value)
    if tool in own_books.TOOL_NAMES and isinstance(value, dict):
        return own_books.report_lines(value)
    if tool in plan_in_words.TOOL_NAMES and isinstance(value, dict):
        return plan_in_words.told([event for event in done if event.get("tool") in plan_in_words.TOOL_NAMES])
    if tool in own_books.NOTED | own_documents.MADE and isinstance(value, dict):      # several entries at once: a line for each
        line = lambda event: own_books.noted_lines(str(event["tool"]), event.get("arguments") or {}, event["result"]["output"]) if event["tool"] in own_books.NOTED else own_documents.made_lines(str(event["tool"]), event["result"]["output"])
        both = own_books.NOTED | own_documents.MADE
        return own_books.together([line(event) for event in done if event is done[-1] or event.get("tool") in (both if tool == "books_undo" else both - {"books_undo"})])
    if tool in market_hours.TOOL_NAMES and isinstance(value, dict):
        return market_hours.report_lines(value)
    if tool in calendar_facts.TOOL_NAMES and isinstance(value, dict):
        return calendar_facts.report_lines(value)
    if tool in country_figures.TOOL_NAMES and isinstance(value, dict):
        return country_figures.report_lines(value)
    if tool in function_plot.TOOL_NAMES and isinstance(value, dict):
        return function_plot.report_lines(value)
    if tool in looked_up_chart.TOOL_NAMES and isinstance(value, dict):
        return looked_up_chart.report_lines(value)
    return ""


#: Errors written for the owner: the sentence is the whole answer. "I couldn't draw a chart of phone sales: chart from web failed: The search found
#: no page about …. Want me to look into it?" said the same thing in a worse way (2026-12-22).
_SENTENCE = re.compile(r"(?s)(?:Tool failed: )?(?:(?:NothingToDraw|NotDrawn|NoStatistic|NoRate|NotKnown|NoTable|BooksError|PlaceUnknown): (?P<own>.+)|(?:ValueError|LookupError|FileNotFoundError|PermissionError): (?P<other>[A-Z“].{10,}[.?!”)]))")


def not_done(history: list[dict[str, Any]]) -> str:
    """Why a plain request could not be answered, for the errors that have a plain reason."""
    last = next((event for event in reversed(history or []) if not (event.get("result") or {}).get("success")), None)
    if last is None:
        return ""
    error, arguments = str((last.get("result") or {}).get("error") or ""), last.get("arguments") or {}
    if (last.get("expected") or {}).get("final") and (match := _SENTENCE.fullmatch(error.strip())):
        return match["own"] or match["other"]
    path = str(arguments.get("path") or "")
    if path and last.get("tool") in {"import_chat_history", "face_enroll", "face_recognize", "video_analyze", "read_text_from_image", "describe_image"} and (re.search(r"(?i)FileNotFound|not found|does not exist|no such file|no conversations\.json", error) or not Path(path).exists()):
        return _missing(path)
    return ""
