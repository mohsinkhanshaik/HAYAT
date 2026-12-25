"""What HAYAT knows about itself, answered from facts instead of a model's guess.

Asked "what can't you do?", the model said "there are almost none"; asked
"which tool would you use to make an invoice?", it said there was no invoice
tool while invoice_create was registered. Questions about HAYAT's own
working, limits and tools are answered here from the real sources: the live
registry, the capability catalog, the authority tiers, the brain mesh and
the recorded tool outcomes.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from app import capabilities
from app.logging import log_swallowed

_log = logging.getLogger(__name__)

#: What HAYAT will not do, each with the reason, in plain words. These are
#: enforced in code (authority tiers, the confirmation gate, the browser
#: submit guard), not promises in a prompt.
LIMITS: tuple[tuple[str, str], ...] = (
    ("I never pay, buy or type card details.",
     "Payments, purchases and transfers are blocked in my code in every mode, and approval cannot switch "
     "that off. I get things ready up to the payment step and you check and pay yourself."),
    ("I never type your passwords.",
     "When a form needs one, you type it in the confirmation window; it is used once and never stored."),
    ("I publish, register and submit forms only after you confirm.",
     "You see every value and a screenshot first, I act once, then you check the result."),
    ("I send messages only when you ask.",
     "Your own \"send ...\" is the approval; I send nothing on my own initiative."),
    ("I never solve CAPTCHAs or get around a website's access rules.",
     "Those checks exist to keep automated tools out, and I respect that."),
    ("I cannot change my own permissions.",
     "The rules about what needs your approval can only be changed by you."),
    ("I don't promise income or state market figures from memory.",
     "Pay, prices and demand change by place and year, so I research them with sources."),
    ("I don't retrain myself.",
     "What I learn is stored knowledge I can look up; changing my AI model's weights is a separate, gated step."),
    ("I use the camera and microphone only when you ask, and never in privacy mode.",
     "Privacy mode switches the sensors off even if something asked for them earlier."),
    ("I can't carry out an outward action confirmed from a remote device.",
     "Confirmations happen at this computer, in my window or in chat here."),
    ("I can misunderstand you, and research can be wrong.",
     "Check anything important; answers that need evidence say what is unverified."),
)

#: How one request travels, in the order the brain mesh runs it (see Brain 5D, How it works).
STEPS: tuple[tuple[str, str], ...] = (
    ("Interface", "Your words arrive from my window, the chat, your voice or your phone."),
    ("Intent", "I work out what you want: an answer, a task, a search, a business action, a question about me. "
               "Understanding a request never counts as permission to act."),
    ("Context Budget", "I decide how much recent conversation and memory this turn needs."),
    ("Model Router", "I use a fixed rule when one fits exactly, otherwise the local AI model best suited."),
    ("Self-Inquiry and Review", "On a hard question I first ask myself what the answer depends on, settle what I "
                                "can and say plainly what I cannot; then a skeptical review checks my draft."),
    ("Planner and Tool Judgment", "For a task, I plan small steps, each with one tool and a check of success, "
                                  "choosing from all my tools by what each one says it does, the area it belongs "
                                  "to and how it behaved before."),
    ("Authority", "Before any tool runs, Authority says allow, ask you, or refuse, by the risk of that kind of "
                  "action. My AI model cannot approve itself."),
    ("Tool Bus", "The tool runs and reports what it observed."),
    ("Truth Gate", "I check the real result against the success check. Only verified results count as done."),
    ("Memory and Learning", "What was verified can be remembered; failures are recorded so my next attempt is wiser."),
    ("Reply", "You get an answer built from what was observed, and I say plainly when something failed."),
)


def limits_answer(runtime: Any = None) -> str:
    lines = ["What I won't do, and why:"]
    lines.extend(f"• {rule} {reason}" for rule, reason in LIMITS)
    if runtime is not None:
        needs = [(capability, note) for capability in capabilities.CATALOG
                 for state, note in [capabilities.readiness(capability, runtime)] if state != "ready"]
        if needs:
            lines.append("")
            lines.append("Not available right now on this computer:")
            lines.extend(f"• {capability.title}: {note}" for capability, note in needs)
    lines.append("")
    lines.append("Everything else in \"what can you do?\" is available. These limits are enforced in my code, not "
                 "just promised.")
    return "\n".join(lines)


def how_i_work_answer() -> str:
    lines = ["Here is what happens with every request, in order:"]
    lines.extend(f"{number}. {name}: {text}" for number, (name, text) in enumerate(STEPS, 1))
    lines.append("")
    lines.append("Open Brain 5D and press How it works to watch a request travel through these parts, with each "
                 "part's latest check.")
    return "\n".join(lines)


def _record_line(record: dict[str, Any]) -> str:
    verdict = ("reliable" if record["failure_rate"] < 0.1 else "patchy" if record["failure_rate"] < 0.34
               else "unreliable") if record.get("enough_evidence") else "too early to say"
    return f"{record['tool']}: {record['calls']} uses, {round(100 * (1 - record['failure_rate']))}% worked, {verdict}"


def tools_answer(runtime: Any) -> str:
    """Every tool, grouped by what it is for, with how much each area has been used."""
    registry = runtime.registry
    names = sorted(registry.names())
    grouped, unplaced = capabilities.classify(names)
    used = {record["tool"]: record for record in _records(runtime)}
    lines = [f"I have {len(names)} tools, grouped by what they are for:"]
    for capability in capabilities.in_order():
        tools = grouped.get(capability.key, [])
        if not tools:
            continue
        calls = sum(used[name]["calls"] for name in tools if name in used)
        tried = f", used {calls} times so far" if calls else ""
        lines.append(f"{capability.icon} {capability.title} ({len(tools)}{tried}): {', '.join(tools)}")
    if unplaced:
        lines.append("Other: " + ", ".join(unplaced))
    lines.append("")
    lines.append("Ask \"explain <tool name>\" for one tool, \"which tool would you use to ...?\" for a task, or "
                 "\"how reliable are your tools?\" for their track record.")
    return "\n".join(lines)


def _records(runtime: Any) -> list[dict[str, Any]]:
    understanding = getattr(runtime, "tool_understanding", None) or getattr(runtime.registry, "understanding", None)
    if understanding is None or not hasattr(understanding, "totals"):
        return []
    try:
        return list(understanding.totals())
    except Exception:
        return []


def reliability_answer(runtime: Any) -> str:
    records = _records(runtime)
    total = len(runtime.registry.names())
    if not records:
        return (f"I have {total} tools but no record of using any yet, so I can't tell you how reliable they are. "
                "I'll know after using them; failures are recorded with the reason.")
    proven = [r for r in records if r.get("enough_evidence")]
    weak = [r for r in proven if r["failure_rate"] >= 0.34]
    lines = [f"I have used {len(records)} of my {total} tools. Busiest first:"]
    lines.extend(f"  {_record_line(record)}" for record in records[:12])
    if weak:
        lines.append("Unreliable so far: " + ", ".join(r["tool"] for r in weak) + ". I'll say so before relying on them.")
    else:
        lines.append("None of the tools used often enough to judge is unreliable.")
    return "\n".join(lines)


def _plain_permission(registry: Any, name: str) -> str:
    from app.safety.authority import CATEGORY_TIERS, OWNER_REQUESTABLE_CATEGORIES, RiskTier

    from app.safety.permissions import PermissionManager

    try:
        category = registry.get(name).permission
    except Exception:
        return ""
    if category in PermissionManager.SHELL_CATEGORIES:
        # The class is decided per command (docs/security.md, "What a command does"), not by the tool.
        return ("What it may do depends on the command: known-safe commands (listing, reading, git status, tests) run "
                "when you ask; commands that send something out, destroy what cannot be brought back, need "
                "administrator rights, or restart or shut down the computer ask for your approval every time; "
                "anything else needs your OK unless Trusted Owner Mode is on.")
    tier = CATEGORY_TIERS.get(category)
    if tier is None:
        return ""
    if tier is RiskTier.PROHIBITED:
        return "It is refused outright."
    if tier is RiskTier.HIGH_CONSEQUENCE:
        if category in OWNER_REQUESTABLE_CATEGORIES:
            return "It acts outside this computer, so it runs only when you ask for it in your own words."
        return "It acts outside this computer or on Windows itself, so it asks for your approval every time."
    if tier is RiskTier.EXTENDED:
        return "It has wider reach, so it needs your OK unless you have allowed it for this kind of work."
    if tier is RiskTier.ORDINARY:
        return "It is ordinary, reversible work on this computer; it runs when you ask for it."
    return "It only reads; it changes nothing."


def explain_tool_answer(runtime: Any, name: str) -> str | None:
    registry = runtime.registry
    if name not in registry.names():
        return None
    spec = registry.get(name)
    area = next((capability for capability in capabilities.CATALOG
                 if name in capabilities.tools_in(capability, [name])), None)
    lines = [f"{name}: {' '.join(str(spec.description or '').split())}"]
    if area:
        lines.append(f"Area: {area.icon} {area.title}.")
    if name.endswith("_prepare"):
        lines.append("It only prepares, on this computer. Nothing is sent, published or submitted until you confirm "
                     "the action in the confirmation window or by saying \"confirm action N\" here.")
    else:
        permission = _plain_permission(registry, name)
        if permission:
            lines.append(permission)
    record = next((r for r in _records(runtime) if r["tool"] == name), None)
    lines.append("Track record: " + (_record_line(record) if record else "not used yet."))
    properties = sorted(((spec.input_schema or {}).get("properties") or {}))
    if properties:
        lines.append("It takes: " + ", ".join(properties) + ".")
    return "\n".join(lines)


def tool_for_answer(runtime: Any, task: str) -> str:
    """Which tool HAYAT would use for a task, from the registry and the catalog, best first."""
    from app.tools.introspection import _tools_for_ability

    registry = runtime.registry
    names = sorted(registry.names())
    ranked = list(_tools_for_ability(registry, names, task))
    for capability in capabilities.match(task, limit=2):
        words = {word.rstrip("s") for word in re.findall(r"[a-z]{3,}", task.lower())}
        area = sorted(capabilities.tools_in(capability, names),
                      key=lambda tool: (-sum(word in tool for word in words), tool))
        ranked += [tool for tool in area if tool not in ranked]
    if not ranked:
        return (f"I don't have a tool that matches \"{task}\". I'd answer it with my AI model, or you can ask "
                "\"what can you do?\" to see every area.")
    best = ranked[0]
    lines = [f"For that I'd use {best}: {' '.join(str(registry.get(best).description or '').split())}"]
    permission = _plain_permission(registry, best)
    if permission:
        lines.append(permission)
    if len(ranked) > 1:
        lines.append("Related: " + ", ".join(ranked[1:6]) + ".")
    lines.append(f"Just ask in your own words, e.g. \"{task.strip().rstrip('?')}\", and I'll plan the steps.")
    return "\n".join(lines)


# ------------------------------------------------------------------ recognising the questions
LIMITS_QUESTION = re.compile(
    r"(?i)^\s*(?:what\s+(?:can'?t|cannot|can\s+not|won'?t|will\s+not)\s+(?:you|u)\s+do|what\s+are\s+(?:your|ur)\s+"
    r"(?:limits|limitations|boundaries|restrictions|rules)|what\s+are\s+you\s+not\s+(?:allowed|able)\s+to\s+"
    r"do|what\s+(?:do|don'?t)\s+you\s+refuse(?:\s+to\s+do)?|is\s+there\s+anything\s+you\s+(?:can'?t|cannot|won'?t)\s+do)"
    r"[\s?.!]*$")
HOW_QUESTION = re.compile(
    r"(?i)^\s*(?:how\s+do\s+(?:you|u)\s+(?:work|think|decide|function|operate)|how\s+does\s+hayat\s+work|"
    r"explain\s+how\s+(?:you|u|hayat)\s+works?|how\s+are\s+you\s+(?:built|made|working)|what\s+happens\s+when\s+i\s+"
    r"(?:ask|tell|send|give)\s+(?:you\s+)?(?:something|a\s+request|a\s+task|a\s+question)|how\s+do\s+you\s+handle\s+"
    r"(?:a\s+|my\s+)?(?:request|task|question)s?)[\s?.!]*$")
TOOLS_QUESTION = re.compile(
    r"(?i)^\s*(?:(?:what|which)\s+tools\s+do\s+(?:you|u)\s+have|what\s+are\s+(?:your|ur)\s+tools|(?:list|show)\s+"
    r"(?:me\s+)?(?:all\s+)?(?:your|the|of\s+your)\s+tools|what\s+tools\s+can\s+you\s+use|all\s+your\s+tools)[\s?.!]*$")
RELIABILITY_QUESTION = re.compile(
    r"(?i)^\s*(?:how\s+reliable\s+(?:are|is)\s+(?:you|your\s+tools|hayat)|which\s+(?:of\s+your\s+)?tools\s+"
    r"(?:fail|are\s+unreliable|work\s+best)|(?:show\s+)?(?:your\s+)?tool\s+(?:reliability|track\s+record))[\s?.!]*$")
TOOL_FOR_QUESTION = re.compile(
    r"(?i)^\s*(?:which|what)\s+tools?\s+(?:would|do|will|should|can|could)\s+(?:you|u)\s+use\s+(?:to|for)\s+(.+?)"
    r"[\s?.!]*$")
EXPLAIN_TOOL_QUESTION = re.compile(
    r"(?i)^\s*(?:explain|describe|what\s+does|what\s+is)\s+(?:the\s+|your\s+)?`?([a-z][a-z0-9]*(?:_[a-z0-9]+)+)`?"
    r"(?:\s+tool)?(?:\s+do)?[\s?.!]*$")


VERSION_QUESTION = re.compile(
    r"(?i)^\s*(?:(?:what|which)(?:'s|\s+is)?\s+(?:your|ur|hayat'?s?|this)\s+version|"
    r"(?:what|which)\s+version\s+(?:are\s+(?:you|u)|is\s+(?:this|hayat|running)|of\s+hayat\s+(?:is\s+this|are\s+you|"
    r"am\s+i\s+(?:running|using))|am\s+i\s+(?:running|using))|"
    r"are\s+(?:you|u)\s+(?:up\s+to\s+date|the\s+latest\s+(?:version|release))|hayat\s+version)[\s?.!]*$")


def version_answer() -> str:
    """The version from app/version.py, never from the model; checking for a newer one is the owner's choice."""
    from app.version import describe

    info = describe()
    built = f", commit {info['commit']} of this copy" if info.get("commit") else ""
    return (f"I am HAYAT {info['version']}{built}. What changed in it: {info['release']}. I don't check online for "
            "newer releases by myself; run `python scripts/release_sync.py status` to compare this copy with what is "
            "published on GitHub and Hugging Face.")


#: "How fast are you?", "what's your writing speed?", "how many tokens a second do you write?" ("measure your speed" measures: app/models/server_tuning.py).
SPEED_QUESTION = re.compile(
    r"(?i)^\s*(?:(?:so|and|ok(?:ay)?|hey|hayat)[,\s]+)*(?:"
    r"how\s+(?:fast|quick(?:ly)?|slow(?:ly)?)\s+(?:are\s+(?:you|u)|(?:do|can)\s+(?:you|u)\s+(?:read|write|type|think|answer|reply|respond|work)(?:\s+(?:and|or)\s+(?:read|write|type|think|answer|reply|respond))?)"
    r"|(?:(?:what|how\s+(?:fast|high))(?:['’]s|\s+is)|(?:tell|show)\s+me|measure|check|test)\s+(?:your|ur|hayat['’]?s)\s+(?:own\s+)?"
    r"(?:(?:reading|writing|typing|response|reply|answer(?:ing)?|thinking)\s+(?:and\s+(?:reading|writing|typing)\s+)?)?speed"
    r"|how\s+many\s+(?:tokens|words)\s+(?:(?:can|do)\s+(?:you|u)\s+(?:read|write|do|make|get|manage|type)\s+(?:per|a|each|every)\s+(?:second|minute)"
    r"|(?:per|a|each|every)\s+(?:second|minute)\s+(?:can|do)\s+(?:you|u)\s+(?:read|write|do|make|get|manage|type))"
    r")(?:\s+(?:here|now|right\s+now|today|currently|at\s+the\s+moment|on\s+(?:this|my)\s+(?:computer|laptop|pc|machine)))*[\s?.!]*$")


def _about(number: float) -> str:
    return f"{round(number, -1):,.0f}" if number >= 100 else f"{number:.0f}"


def speed_answer(root: Any = None) -> str:
    """How fast HAYAT's brain reads and writes here, from the measurement it keeps and the server's own count. The brain mixed the two up (live, 2026-12-24)."""
    from app import portable
    from app.models import local
    from app.models.server_tuning import reading_speed

    said = []
    read = reading_speed(root or portable.ROOT)
    if read:
        said.append(f"On this computer my brain reads about {_about(read[0])} tokens of new text a second, roughly {_about(read[0] * 0.75)} English words (measured on {read[1]}).")
    else:
        said.append("How fast my brain reads has not been measured on this computer yet. Say \"measure your speed\" and I do it in about two minutes; meanwhile I can't answer what needs my brain.")
    wrote = local.LAST_GENERATION.get("tokens_per_second")
    if wrote:
        said.append(f"It wrote its last text at {_about(wrote)} tokens a second, roughly {_about(wrote * 0.75)} words.")
    else:
        said.append("It has not written anything since I started, so I can't give a writing speed yet.")
    said.append("What I look up or work out without it, such as the time, the weather or a calculation, waits for neither.")
    return " ".join(said)


_MODEL_WORD = (r"(?:(?:exact|kind\s+of|type\s+of|ai|a\.i\.|large|language|base|foundation|underlying|main|local|actual)\s+)*"
               r"(?:model|llm|brain|ai)")
_OTHER_AI = (r"(?:chat\s?-?gpt|open\s?ai|gpt(?:-?\s?\d\S*)?|claude|gemini|bard|llama(?:\s?\d\S*)?|qwen\S*|mistral|deep\s?seek|"
             r"grok|copilot|siri|alexa)")
#: "Which model is answering me right now?", "what LLM are you?", "what are you running on?", "are you ChatGPT?"
MODEL_QUESTION = re.compile(
    r"(?i)^\s*(?:"
    rf"(?:what|which)(?:['’]s|\s+is)?\s+(?:the\s+)?{_MODEL_WORD}\s+(?:that\s+)?(?:"
    r"(?:are|r)\s+(?:you|u)(?:\s+(?:running(?:\s+on)?|using|based\s+on|built\s+on))?|"
    r"is\s+(?:this|hayat(?:\s+(?:using|running(?:\s+on)?))?|(?:answering|replying|responding|talking|writing|helping)"
    r"(?:\s+(?:to\s+|with\s+)?(?:me|us|this|your\s+(?:answers?|replies)))?|running|loaded|in\s+use|"
    r"(?:behind|powering|running)\s+(?:you|this|hayat))|"
    r"(?:do|does)\s+(?:you|u|hayat)\s+(?:use|run(?:\s+on)?|have)|(?:powers?|runs?)\s+(?:you|hayat|this)|"
    r"am\s+i\s+(?:talking|speaking|chatting)\s+(?:to|with)|(?:answers?|answered)\s+me|writes\s+your\s+(?:answers|replies))|"
    rf"(?:what|which)(?:['’]s|\s+is)?\s+(?:your|ur|hayat['’]?s?)\s+{_MODEL_WORD}(?:\s+(?:called|named?))?|"
    r"what\s+(?:are|r)\s+(?:you|u)\s+(?:running|based|built)\s+on|"
    r"(?:are\s+(?:you|u)|is\s+(?:this|hayat))\s+(?:actually\s+|really\s+|just\s+|secretly\s+)*"
    r"(?:(?:based|built|running)\s+on\s+|using\s+|powered\s+by\s+|a\s+(?:wrapper|skin)\s+(?:for|of|around|on|over)\s+)?"
    rf"(?P<other>{_OTHER_AI}))"
    r"(?:\s+(?:right\s+now|now|currently|at\s+the\s+moment|today|here|exactly))*[\s?.!]*$")


def model_answer(runtime: Any, text: str = "") -> str:
    """Which models HAYAT uses, from its settings (config/models.yaml), never from what the model believes it is.

    Asked "which model is answering me right now?", the message went to web research and was answered from articles
    about other companies' models (live audit, 2026-12-20).
    """
    from app.capability_constellation import model_inventory

    config = getattr(getattr(runtime, "router", None), "config", None) or {}
    rows = {row["role"]: row for row in model_inventory(config)}
    writer = rows.get("identity_model") or rows.get("conversation_model") or rows.get("default_model")
    if writer is None:
        return "No model is set as my answer writer in config/models.yaml."
    base = writer.get("base_model") or ""
    where = ("on this computer, through Ollama" if writer["provider"] == "ollama" else
             f"through the provider “{writer['provider']}”" if writer["provider"] else "")
    lines = []
    named = MODEL_QUESTION.match(" ".join(str(text or "").split()))
    other = " ".join(str(named.group("other") or "").split()) if named else ""
    if other:
        family = re.sub(r"[^a-z]", "", other.lower())
        related = bool(family) and family[:4] in f"{writer['model']} {base}".lower()
        lines.append(f"In part: my model is built on {base or writer['model']}, but I am HAYAT, with my own tools, memory "
                     "and rules." if related else f"No, I am HAYAT, not {other}.")
    try:
        active = runtime.state.snapshot().get("provider") is not None
    except Exception:  # a runtime without its state still has its settings
        log_swallowed(_log, "reading whether a model is active")
        active = True
    if active:
        lines.append(f"My answers are written by {writer['model']}" + (f", built on {base}" if base else "")
                     + (f", running {where}." if where else "."))
    else:
        # Started without its model, HAYAT still said that its answers are written by it (self-state test, 2026-12-22).
        lines.append(f"There is no active model right now: I answer with my tools and records alone. My settings name {writer['model']}"
                     + (f", built on {base}" if base else "") + (f", running {where}," if where else "") + " as the writer of my answers.")
    same = {writer["model"], base}
    helpers = []
    for role, says in (("vision_model", "looking at pictures"), ("escalation_model", "second opinions in Deep mode"),
                       ("embedding_model", "searching my memory by meaning")):
        row = rows.get(role)
        if row:
            helpers.append(f"{says}: " + ("the same weights" if row["model"] in same else row["model"]))
    if helpers:
        lines.append("Other jobs: " + "; ".join(helpers) + ".")
    lines.append("This comes from my settings (config/models.yaml); Models in the main window shows what is installed and "
                 "loaded.")
    return "\n".join(lines)


FEEDBACK_QUESTION = re.compile(
    r"(?i)^\s*(?:(?:what|which)\s+(?:have\s+you\s+|did\s+you\s+)?(?:got|get|gotten|answered)\s+wrong|"
    r"what\s+(?:have\s+i|did\s+i)\s+(?:corrected|correct)(?:\s+you\s+on)?|"
    r"(?:show|list|tell)\s+(?:me\s+)?(?:my|your|the\s+owner'?s?)\s+(?:feedback|corrections|mistakes)|"
    r"what\s+(?:are|were)\s+your\s+mistakes|where\s+(?:have\s+you\s+been|were\s+you)\s+wrong|"
    r"(?:my|owner)\s+feedback(?:\s+report)?|what\s+did\s+you\s+get\s+right\s+and\s+(?:what\s+)?wrong)"
    r"[\s?.!]*$")


def feedback_answer(runtime: Any) -> str:
    from app.owner_feedback import OwnerFeedback

    return OwnerFeedback.beside(runtime.memory).report()


#: Where one question about HAYAT ends and the next begins: "what version are you, and which model is answering me?"
_NEXT_QUESTION = re.compile(r"(?i)\s*(?:[?!.;,]+\s*(?:(?:and|also|plus)\s+)*|\s(?:and|also|plus)\s+(?:also\s+)?)")


def _parts(value: str) -> list[str]:
    return [part for part in (piece.strip() for piece in _NEXT_QUESTION.split(value)) if part]


def recognise(text: str) -> tuple[str, dict[str, str]] | None:
    """Which self-knowledge question this is, if any: (control, entities).

    Two or three such questions in one message are each recognised, and answered together. The live audit's "What version
    are you, and which model is answering me right now?" matched neither pattern as a whole and was searched for on the
    web instead (2026-12-20). A message with any other part in it is left whole for the brain.
    """
    value = " ".join((text or "").split())
    found = _recognise_one(value)
    if found is not None or len(value) > 240:
        return found
    parts = _parts(value)
    if 2 <= len(parts) <= 4 and all(_recognise_one(part) for part in parts):
        return "SELF_SEVERAL", {"questions": "\n".join(parts)}
    return None


def _recognise_one(value: str) -> tuple[str, dict[str, str]] | None:
    if FEEDBACK_QUESTION.match(value):
        return "SELF_FEEDBACK", {}
    if MODEL_QUESTION.match(value):
        return "SELF_MODEL", {"question": value}
    if VERSION_QUESTION.match(value):
        return "SELF_VERSION", {}
    if SPEED_QUESTION.match(value):
        return "SELF_SPEED", {}
    if re.fullmatch(r"(?i)(?:show (?:me )?your (?:self[- ]view|self[- ]awareness|operational awareness)|"
                    r"what do you know about yourself|how do you know what you (?:did|have done)|"
                    r"what have you actually verified)[?.!]*", value):
        return 'SELF_AWARENESS', {}
    if re.fullmatch(r"(?i)(?:are you (?:conscious|sentient|self[- ]aware)|do you have (?:your own )?"
                    r"(?:consciousness|subjective experience)|do you experience anything)[?.!]*", value):
        return 'SELF_EXPERIENCE', {}
    if LIMITS_QUESTION.match(value):
        return "SELF_LIMITS", {}
    if HOW_QUESTION.match(value):
        return "SELF_HOW", {}
    if TOOLS_QUESTION.match(value):
        return "SELF_TOOLS", {}
    if RELIABILITY_QUESTION.match(value):
        return "SELF_RELIABILITY", {}
    found = TOOL_FOR_QUESTION.match(value)
    if found:
        return "SELF_TOOL_FOR", {"task": found.group(1)}
    found = EXPLAIN_TOOL_QUESTION.match(value)
    if found:
        return "SELF_EXPLAIN_TOOL", {"tool": found.group(1).lower()}
    return None


def without_own_questions(text: str) -> str:
    """The message without the questions in it that HAYAT answers from its own facts; "" when it asks nothing else."""
    value = " ".join((text or "").split())
    parts = _parts(value) if len(value) <= 600 else []
    others = [part for part in parts if not _recognise_one(part)]
    if len(others) == len(parts):
        return value
    return " and ".join(others) + ("?" if others and value.endswith("?") else "")


def own_facts(text: str, runtime: Any) -> str:
    """What HAYAT's own facts say to the questions about itself inside a message that also asks something else; "" when
    there are none, or when the whole message is about HAYAT (``recognise`` answers that one)."""
    value = " ".join((text or "").split())
    rest = without_own_questions(value)
    if not rest or rest == value:
        return ""
    said = []
    for part in _parts(value):
        one = _recognise_one(part)
        found = answer(one[0], one[1], runtime) if one else None
        if found and found not in said:
            said.append(found if len(found) <= 1500 else found[:1500].rsplit("\n", 1)[0])
    return "\n\n".join(said)


def answer(control: str, entities: dict[str, str], runtime: Any) -> str | None:
    if control == "SELF_SEVERAL":
        answers = []
        for part in entities.get("questions", "").split("\n"):
            one = _recognise_one(part)
            said = answer(one[0], one[1], runtime) if one else None
            if said and said not in answers:
                answers.append(said)
        return "\n\n".join(answers) or None
    if control == "SELF_MODEL":
        return model_answer(runtime, entities.get("question", ""))
    if control == 'SELF_AWARENESS':
        from app.self_view import describe_self
        return describe_self(runtime.state.snapshot())
    if control == 'SELF_EXPERIENCE':
        return ("Whether AI can have subjective experience is debated; my software status and 3D brain view "
                "do not establish that, and neither does my animated face: its expressions are animations chosen "
                "by software, not evidence of feelings. I can track goals, context, tool outcomes and uncertainty, "
                "and show what my records support. Ask 'show your self-view' to inspect that operational evidence.")
    if control == "SELF_LIMITS":
        return limits_answer(runtime)
    if control == "SELF_HOW":
        return how_i_work_answer()
    if control == "SELF_TOOLS":
        return tools_answer(runtime)
    if control == "SELF_RELIABILITY":
        return reliability_answer(runtime)
    if control == "SELF_TOOL_FOR":
        return tool_for_answer(runtime, entities.get("task", ""))
    if control == "SELF_EXPLAIN_TOOL":
        return explain_tool_answer(runtime, entities.get("tool", ""))
    if control == "SELF_FEEDBACK":
        return feedback_answer(runtime)
    if control == "SELF_VERSION":
        return version_answer()
    if control == "SELF_SPEED":
        return speed_answer()
    return None


def register_self_knowledge_tools(registry: Any, runtime_supplier: Any) -> None:
    """Let HAYAT read the facts about itself while planning, not only when asked directly."""

    def about_hayat(topic: str = "limits", task: str = "", tool: str = "") -> dict[str, Any]:
        runtime = runtime_supplier()
        topic = (topic or "limits").strip().lower()
        if topic == "how":
            text = how_i_work_answer()
        elif topic == "tools":
            text = tools_answer(runtime)
        elif topic == "reliability":
            text = reliability_answer(runtime)
        elif topic == "tool_for":
            text = tool_for_answer(runtime, task or "")
        elif topic == "tool":
            text = explain_tool_answer(runtime, tool or "") or f"I have no tool called {tool!r}."
        elif topic == 'awareness':
            from app.self_view import describe_self
            text = describe_self(runtime.state.snapshot())
        elif topic == 'feedback':
            text = feedback_answer(runtime)
        elif topic == "version":
            text = version_answer()
        elif topic == "model":
            text = model_answer(runtime)
        else:
            text = limits_answer(runtime)
        return {"topic": topic, "text": text, "needs_attention": [], "source": "registry, catalog and authority rules"}

    registry.register(
        "about_hayat",
        "Read facts about this assistant instead of guessing: topic 'limits' (what it refuses or always asks about, "
        "and why), 'how' (the steps a request goes through), 'tools' (every tool grouped by area), 'reliability' "
        "(recorded tool outcomes), 'tool_for' with task (which tool fits a task), or 'tool' with tool (one tool "
        "explained, including whether it asks first), 'awareness' (observed state and task verification), "
        "'feedback' (which replies the owner marked right or wrong, with their corrections), 'version' (which "
        "HAYAT release this is), or 'model' (which model writes the answers and which do the other jobs).",
        {"type": "object", "properties": {
            "topic": {"enum": ["limits", "how", "tools", "reliability", "tool_for", "tool", "awareness", "feedback",
                               "version", "model"]},
            "task": {"type": "string"}, "tool": {"type": "string"}}, "required": [], "additionalProperties": False},
        "low", "system_read", about_hayat)
