"""Letting HAYAT look at its own toolbox and answer honestly about it.

Asked "what tools do you have and how do they work", HAYAT could previously
only reproduce the descriptions written on them -- claims, not knowledge. It
had no way to say "I have used that one forty times and it works", or "I have
never once used that", or "that one fails a third of the time so I plan around
it". Those are the answers that are actually worth having, and they were
unreachable from inside a conversation even though the registry knew half of
them and nothing recorded the other half.

This tool is deliberately PASSIVE. It reads names, descriptions, and outcome
counts. It cannot run a tool, and it exposes no argument or output ever passed
to one -- the understanding record does not store them, precisely so that
introspection cannot become a way to read back what Mohsin did earlier.
"""
from __future__ import annotations

import re
from typing import Any

from app.tools.registry import ToolRegistry


#: Asking HAYAT about its own toolbox in the ways a person actually asks.
_ASKING_ABOUT_TOOLS = re.compile(
    r"(?i)\b(?:what|which|how many)\s+(?:\w+\s+){0,2}tools?\b"
    r"|\byour\s+(?:\w+\s+){0,2}tools?\b"
    r"|\btools?\s+(?:do|can|are)\s+you\b"
    r"|\bwhat\s+can\s+you\s+(?:do|use)\b"
    r"|\bhow\s+do\s+(?:your|you\s+use)\s+tools?\b"
)

#: Asking whether HAYAT *can do* something, which is a question about its
#: tools even when the word never appears.
_ASKING_ABOUT_ABILITY = re.compile(
    r"(?i)\b(?:can|could|are|do)\s+(?:you|u)\b(?:\s+(?:not|able\s+to|have|really))?"
    r"|\byou\s+(?:can'?t|cannot|are\s+unable)\b"
    r"|\bdo\s+(?:you|u)\s+have\s+(?:access|the\s+ability)\b"
    r"|\bis\s+it\s+possible\s+for\s+(?:you|u)\b"
)

#: Words that carry no capability meaning, so they do not pull in unrelated
#: tools when the question is matched against tool names and descriptions.
_ABILITY_NOISE = frozenset({
    "can", "could", "you", "your", "are", "and", "the", "for", "not", "have",
    "with", "from", "that", "this", "able", "really", "actually", "please",
    "help", "want", "need", "would", "should", "does", "did", "any", "some",
    "what", "which", "how", "when", "why", "where", "who", "there", "them",
    "into", "out", "get", "got", "use", "using", "used", "make", "made",
    "tell", "give", "show", "know", "like", "just", "also", "still", "yet",
    "through", "about", "over", "under", "live", "own", "one", "all", "more", "us", "me", "an",
})


def ability_words(text: str) -> set[str]:
    """Whole words, with conservative plural matching; never call → recall."""
    return {word[:-1] if len(word) > 3 and word.endswith('s') and not word.endswith('ss') else word
            for word in re.findall(r"[a-z]{2,}", text.lower()) if word not in _ABILITY_NOISE}


def word_forms(text: str) -> set[str]:
    return {word[:-1] if len(word) > 3 and word.endswith('s') and not word.endswith('ss') else word
            for word in re.findall(r"[a-z]{2,}", text.lower())}

#: His vocabulary, mapped onto the words the tools were registered with.
#: Deliberately small: it exists because a real question missed by a real
#: capability, not as a general thesaurus.
_ABILITY_SYNONYMS: dict[str, tuple[str, ...]] = {
    "scrape": ("crawl", "fetch", "extract", "web"),
    "scraping": ("crawl", "fetch", "extract", "web"),
    "browse": ("browser", "web", "navigate"),
    "internet": ("web", "public"),
    "online": ("web", "public"),
    "website": ("web", "page"),
    "site": ("web", "page"),
    "google": ("search", "web"),
    "webcam": ("camera",),
    "see": ("camera", "screen", "vision"),
    "watch": ("camera", "screen"),
    "hear": ("voice", "microphone", "audio"),
    "speak": ("voice", "speech"),
    "talk": ("voice", "speech"),
    "remember": ("memory", "recall"),
    "install": ("package", "dependency", "install"),
}


#: Beside a question for something no tool does. It says what is so before what to do: in its first wording, sent under "These are the real tools ... Answer
#: only from this", the brain read it out as the answer (live, 2026-12-24).
NO_TOOL_NOTE = ("None of HAYAT's tools does what this message asks for, also when words of it stand in the name of one. So the honest answer is that you can't do it, said in your own "
                "words about this very request (it may be meant as a joke, or be about something fictional), together with what you can do for it, if anything really helps. "
                "The list of accounts is no help here, and nothing has been done.")


def tool_reference(registry: Any, understanding: Any, text: str) -> str:
    """Ground truth for a question about HAYAT's own tools, or "".

    Asked "how does your explain_my_tools tool work?", HAYAT answered with an
    invention: tool discovery, capability analysis, rate limits, a worked
    example featuring a `code_interpreter` it does not have. Nothing in that
    reply came from the registry, because nothing in the prompt did -- the
    question named a real tool and the model was left to imagine it.

    A model has no way to know what tools this machine registered, so asking
    it is asking it to guess, and it will. The registry knows, and the record
    knows how they behave. This puts both in front of the model as fact, the
    same deterministic treatment identity already gets.
    """
    value = str(text or "")
    if not value.strip() or registry is None:
        return ""
    try:
        names = list(registry.names())
    except Exception:
        return ""

    # A tool named outright is the strongest signal, and the one that produced
    # the invention above.
    named = [name for name in names
             if re.search(rf"\b{re.escape(name)}\b", value, re.IGNORECASE)]
    if named:
        return "\n\n".join(_one(registry, understanding, name) for name in named[:3])
    if _ASKING_ABOUT_TOOLS.search(value):
        try:
            return understanding.overview(registry)
        except Exception:
            return ""

    # "Can you scrape websites?" never contains the word "tool", so nothing
    # was put in front of the model and it answered from a general model's
    # priors: "I don't have a built-in tool to browse or scrape live websites.
    # If you provide me with specific text, I can analyze it deeply." It has
    # thirty-four of them -- web_search, public_web_fetch, bounded_crawl and a
    # full browser -- and they work. Asking about an ability is asking about
    # the tools that provide it, whether or not the word is used.
    if _ASKING_ABOUT_ABILITY.search(value):
        relevant = _tools_for_ability(registry, names, value)
        if relevant:
            listed = "\n\n".join(_one(registry, understanding, name) for name in relevant[:8])
            return ("These are the real tools on this machine for what he is asking about. "
                    "They are registered capabilities. Use the recorded outcomes below to assess reliability; "
                    "registration alone does not prove that the current device, service or permission is ready:\n\n" + listed)
        return NO_TOOL_NOTE

    if _ASKING_ABOUT_TOOLS.search(value) or _ASKING_ABOUT_ABILITY.search(value):
        try:
            return understanding.overview(registry)
        except Exception:
            return ""
    return ""


def _tools_for_ability(registry: Any, names: list[str], text: str) -> list[str]:
    """Tools that serve the ability being asked about, best first.

    Matched on the question's own words against tool names and descriptions,
    rather than a hand-kept map of capability to tool, so a tool registered
    later is found without anyone remembering to list it here.
    """
    original_words = ability_words(text)
    words = set(original_words)
    if not words:
        return []
    # The word he uses is not always the word the tool was registered with.
    # "Scrape" appears in no description here, yet it is exactly what he asked
    # about, and matching nothing is what sent the question to the model.
    for word in list(words):
        words.update(_ABILITY_SYNONYMS.get(word, ()))
    if not words:
        return []

    scored: list[tuple[int, str]] = []
    for name in names:
        try:
            description = str(registry.get(name).description or "")
        except Exception:
            description = ""
        name_words = word_forms(name.replace('_', ' '))
        description_words = word_forms(description)
        # Require coverage of the actual subject, not a single incidental verb.
        # Synonyms can cover a request word, but cannot introduce new targets.
        if any(not ({word, *_ABILITY_SYNONYMS.get(word, ())} & (name_words | description_words))
               for word in original_words):
            continue
        # A name match is the strong signal. Description matches alone let
        # "see through the camera" select a browser scroll tool, because the
        # word "through" happened to appear in its description.
        hits = 3 * len(words & name_words)
        # A general invoice/quote request favors that tool family over a
        # customer-specific wrapper. Explicit customer wording still matches
        # both words and ranks the scoped workflow first.
        hits += int(name.lower().split('_', 1)[0] in words)
        hits += len(words & description_words)
        if hits:
            scored.append((hits, name))
    if not scored:
        return []
    scored.sort(key=lambda item: (-item[0], item[1]))
    best = scored[0][0]
    if best < 3:
        # Nothing matched by name. Too weak to present as "the tools for this".
        return []
    return [name for hits, name in scored if hits >= best - 1][:8]


#: A reply disowning a capability this machine has. Each of these is a real
#: sentence HAYAT produced while holding thirty-four working web tools.
_DENIAL = re.compile(
    r"(?i)"
    r"\bI\s+(?:cannot|can'?t|am\s+not\s+able\s+to|do\s+not\s+have\s+(?:the\s+)?"
    r"(?:ability|access|a\s+(?:built-?in\s+)?tool|any\s+way))\b"
    r"|\bI\s+(?:do\s+not|don'?t)\s+have\s+(?:the\s+|any\s+|an?\s+)?(?:ability|access|way|(?:live\s+|real-?time\s+|direct\s+)?(?:internet|web)\s+(?:access|connection))\b"
    r"|\bI\s+have\s+no\s+(?:way|access|internet|web|live|tools?|ability|camera|webcam)\b"
    r"|\bI\s+(?:do\s+not|don'?t)\s+have\s+(?:a\s+)?(?:built-?in\s+)?tools?\b"
    r"|\bnot\s+something\s+I\s+can\s+(?:enable|do|change)\b"
    r"|\bmy\s+(?:learning|knowledge)\s+(?:process\s+)?relies\s+entirely\s+on\b"
    r"|\byou\s+(?:will\s+)?(?:need\s+to|have\s+to|must)\s+(?:copy\s+and\s+paste|provide|paste|give)\b"
    r"|\bcore\s+operational\s+limitations\b"
    r"|\b(?:training|knowledge)\s+cut-?off\s+date\b"
    # Plain statements, no "cannot" anywhere. "No, Mohsin. I don't learn on my
    # own when you aren't around... Nothing happens in the background without a
    # prompt from you" -- said ninety seconds after the learner had added
    # seventeen claims off the live web.
    r"|\bI\s+(?:do\s+not|don'?t)\s+(?:learn|read|research|browse|update)\b"
    r"|\bnothing\s+happens\s+in\s+the\s+background\b"
    r"|\bwithout\s+a\s+prompt\s+from\s+you\b"
    r"|\bI(?:'m|\s+am)\s+just\s+waiting\s+for\s+(?:your|you)\b"
    r"|\bonly\s+(?:process|learn|update)\w*\s+(?:information\s+)?(?:based\s+on\s+)?"
    r"what\s+(?:we|you)\b"
)

#: The abilities such a denial is usually about: what it is called, how it is
#: denied, and the probe that decides whether the denial is false.
#:
#: The probe matters. "Background learning" is not the name of any tool -- it
#: is a running loop -- so searching the registry for those words finds
#: nothing and the denial would stand. What makes the claim false is that the
#: web tools exist and something automated can call them, so the probe asks
#: for those instead of for the phrase.
#: Each pattern names the ability as a whole. A word of it is not enough: "I can't see your balance in real time" was read as "I can't learn in the
#: background", and all 13 alarms in 1,629 real replies were such true limits; one ended in a list of tools instead of an answer (held-out set, 2026-12-24).
_LEARNS = r"(?:learn\w*|research\w*|stud(?:y|ies|ying)|updat\w+\s+(?:my|its)|improv\w+\s+(?:my|its|myself))"
_ALONE = (r"(?:autonomous(?:ly)?|real[-\s]?time|continuously|on\s+my\s+own|by\s+myself|when\s+you\s+(?:aren['’]?t|are\s+not)|"
          r"outside\s+(?:of\s+)?our\s+(?:direct\s+)?chat)")
_DENIED_ABILITIES: tuple[tuple[str, "re.Pattern[str]", str], ...] = (
    ("browse or scrape the web", re.compile(
        r"(?i)\bscrap(?:e|ing)\b|\bcrawl(?:ing)?\b|\bsurf(?:ing)?\b|\blive\s+websites?\b|\bweb\s+search\b|\bbrows(?:e|ing)\b(?!\s+(?:history|logs?|sessions?|records?|data)\b)"
        r"|\b(?:internet|web)\s+(?:access|connection|browsing)\b|\baccess\s+(?:to\s+)?(?:the\s+)?(?:live\s+)?(?:internet|web)\b|\bfrom\s+the\s+(?:internet|web)\b"
        r"|\bonline\s+(?:sources?|information|data|content|articles?|resources?|search(?:es)?)\b"
        r"|\b(?:look\w*|search\w*|check\w*|go|going|connect\w*|reach|use|using)\s+(?:(?:for|to)\s+)?(?:(?:it|that|this|things|anything|them)\s+)?(?:up\s+)?(?:on\s+)?(?:the\s+(?:internet|web)|online)\b"),
     "fetch a public web page"),
    ("run background learning", re.compile(
        r"(?i)\bbackground\s+(?:process\w*|tasks?|jobs?|learning|research|work\w*|loops?|activity)\b|\bwaiting\s+for\s+you(?:r)?\b"
        r"|\b(?:happens?|run(?:s|ning)?|work(?:s|ing)?|learn(?:s|ing)?|operat\w+)\b[^.!?\n]{0,40}\bin\s+the\s+background\b"
        rf"|\b{_LEARNS}\b[^.!?\n]{{0,90}}\b{_ALONE}\b|\b{_ALONE}\b[^.!?\n]{{0,90}}\b{_LEARNS}\b"),
     "fetch a public web page"),
    # Asking to be handed content is itself the denial. "You will need to copy
    # and paste that content into our chat for me to process it" names no web
    # word at all, yet it is the same false claim: that it cannot go and get
    # the article, document or page for itself.
    ("fetch that for yourself", re.compile(
        r"(?i)\bpaste\s+(?:(?:it|that|this|the|its)\s+)?(?:\w+\s+)?(?:articles?|pages?|websites?|sites?|contents?|links?|urls?)\b"
        r"|\bprovide\s+me\s+with\s+(?:the\s+|that\s+)?(?:articles?|pages?|websites?|links?)\b"),
     "fetch a public web page"),
    ("see through the camera", re.compile(r"(?i)\b(?:camera|webcam|see\s+you|look\s+at\s+(?:you|your\s+(?:face|room|desk|screen|surroundings)))\b"),
     "capture a camera frame"),
    ("read files on this machine", re.compile(
        r"(?i)\b(?:read\s+(?:a\s+)?(?:files?|documents?|pdfs?)|open\s+(?:a\s+)?files?|"
        r"access\s+(?:your\s+)?files?)\b(?!\s+(?:on\s+(?:another|other|your\s+(?:phone|old|other|work))|that|which|without|you\s+haven['’]?t)\b)"),
     "read a file"),
    # "I don't have a built-in image generation tool, use DALL-E or Stable
    # Diffusion and share the result with me" -- said with generate_image and
    # generate_video registered and a local diffusion engine installed.
    ("generate images and video", re.compile(
        r"(?i)\bimage\s+generation\b|\b(?:generat(?:e|ing)|creat(?:e|ing)|mak(?:e|ing))\s+(?:an?\s+)?(?:images?|pictures?|videos?|clips?)\b"
        r"(?!\s+(?:of|that|which|with|without|like|showing|from)\b)|\b(?:dall-?e|midjourney|stable\s+diffusion)\b"),
     "generate an image"),
)

#: The area of the guide that says how each of these works, for the reply when the brain denies it twice.
AREA_OF_ABILITY = {"browse or scrape the web": "research", "run background learning": "learning", "fetch that for yourself": "research",
                   "see through the camera": "senses", "read files on this machine": "files", "generate images and video": "media"}


#: "I can't see your street from here" is true while this computer's camera is off or shows a room: told that this is false, the brain answered
#: "You're right, I do have a camera" and made up a list of cameras (held-out set, 2026-12-24).
_THIS_SIGHT = re.compile(r"(?i)\b(?:outside|outdoors|street|driveway|parked|parking|window|garden|yard|neighbou?r\w*|behind\s+you|next\s+to\s+you|your\s+(?:house|home|car|flat|door|room|surroundings|location|location's)|"
                         r"from\s+here|unless|until|if\s+you|(?:switch|turn)(?:ed)?\s+(?:it\s+|the\s+camera\s+)?on|is\s+off|isn['’]t\s+on|is\s+not\s+on|pointed|pointing|right\s+now|at\s+the\s+moment|at\s+this\s+moment)\b")
_NO_CAMERA_AT_ALL = re.compile(r"(?i)\b(?:have|got|has|with)\s+(?:no|(?:not\s+)?(?:a|any|access\s+to\s+(?:a|any|your|the)))\s+(?:camera|webcam|eyes)s?\b(?!\s+(?:feed|outside|there|pointed|pointing|on|that|which|view|looking|at)\b)")


def _only_out_of_sight(text: str) -> bool:
    """Every sentence that denies something is about one place or moment, and none says there is no camera."""
    denials = [sentence for sentence in re.split(r"(?<=[.!?])\s+|\n+", text) if _DENIAL.search(sentence)]
    return bool(denials) and all(_THIS_SIGHT.search(sentence) for sentence in denials) and not any(_NO_CAMERA_AT_ALL.search(sentence) for sentence in denials)


def denies_a_real_capability(registry: Any, text: str) -> str:
    """The ability a reply wrongly disowns, or "".

    Asked to enable background learning, HAYAT answered: "I cannot change my
    core operational limitations through conversation... I cannot autonomously
    browse the web or run background processes to learn more in real-time...
    you will need to copy and paste that content into our chat." Every clause
    of that is false on this machine. It has a continuous learner and a
    registry full of web tools, and it had just been watched using them.

    A capability *question* can be routed before it reaches the model. A
    volunteered denial in the middle of an ordinary reply cannot, so it is
    caught here instead -- the same treatment identity leaks already get.

    Only fires when the registry contradicts the claim. HAYAT refusing to
    spend money, or saying it cannot do something it genuinely cannot, is a
    true sentence and must survive untouched.
    """
    value = str(text or "").replace("’", "'")
    if not value.strip() or registry is None or not _DENIAL.search(value):
        return ""
    try:
        names = list(registry.names())
    except Exception:
        return ""
    # "I can't read your inbox -- paste the email here" is true: there is no
    # inbox tool. Treated as a false denial, it was "corrected" into "I can
    # fetch your latest email directly". Sentences about abilities HAYAT really
    # lacks are set aside, and with them the request to paste.
    from app.capabilities import about_missing_ability

    sentences = re.split(r"(?<=[.!?])\s+|\n+", value)
    if any(about_missing_ability(sentence, names) for sentence in sentences):
        value = " ".join(sentence for sentence in sentences
                         if not about_missing_ability(sentence, names)
                         and not re.search(r"(?i)\bpaste\b|\bopen\s+(?:it|your|the)\b", sentence))
        if not _DENIAL.search(value):
            return ""
    # The denial and the ability stand in one sentence: "I don't know who sells it. Browse the shop's page" denies nothing.
    denials = [sentence for sentence in re.split(r"(?<=[.!?])\s+|\n+", value) if _DENIAL.search(sentence)]
    for ability, pattern, probe in _DENIED_ABILITIES:
        if not any(pattern.search(sentence) for sentence in denials) or ability == "see through the camera" and _only_out_of_sight(value):
            continue
        if _tools_for_ability(registry, names, probe):
            return ability
    return ""


def _one(registry: Any, understanding: Any, name: str) -> str:
    try:
        spec = registry.get(name)
    except Exception:
        return ""
    detail = understanding.explain(name, spec)
    schema = (spec.input_schema or {}).get("properties") or {}
    if schema:
        detail += f"\n  takes: {', '.join(sorted(schema))}"
    return detail


def register_introspection_tools(registry: ToolRegistry, understanding: Any) -> None:
    """Give HAYAT read access to what it knows about its own tools."""
    from app.tools.contracts import audit_tool_contracts
    registry.register('audit_tool_contracts',
                      'Inspect all registered tool schemas and handler signatures for incompatible arguments, missing required inputs and invalid defaults. '
                      'Static checks only; never executes tools and does not establish live service or device readiness.',
                      {'type': 'object', 'properties': {}, 'additionalProperties': False},
                      'low', 'system_read', lambda: audit_tool_contracts(registry))

    def explain_my_tools(tool: str = "") -> dict[str, Any]:
        if tool:
            try:
                spec = registry.get(tool)
            except Exception:
                known = ", ".join(sorted(registry.names())[:20])
                return {"known": False,
                        "answer": f"I have no tool called {tool!r}. Some I do have: {known}"}
            return {
                "known": True, "tool": tool,
                "answer": understanding.explain(tool, spec),
                "purpose": spec.description, "risk": spec.risk,
                "permission": spec.permission,
                "schema": spec.input_schema,
                "record": understanding.record_for(tool),
            }
        return {
            "answer": understanding.overview(registry),
            "count": len(registry.names()),
            "tools": registry.describe(),
            "record": understanding.totals(),
        }

    registry.register(
        "explain_my_tools",
        "Read what tools this assistant has, what each one is for, and how each has actually "
        "behaved when used -- call counts, success and failure rates, typical duration, and the "
        "usual failure type. Pass a tool name for detail on one, or omit it for an overview. "
        "Use this to answer questions about your own capabilities instead of guessing, and to "
        "decide whether a tool is reliable enough to plan around. Reads counts only; it never "
        "exposes the arguments or output of any earlier call.",
        {
            "type": "object",
            "properties": {
                "tool": {"type": "string",
                         "description": "A specific tool name, or omit for an overview of all."},
            },
            "required": [],
            "additionalProperties": False,
        },
        "low",
        "system_read",
        explain_my_tools,
    )
