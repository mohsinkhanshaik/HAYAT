"""A reply that writes out a tool call and its result has made both up.

Asked whether a page mentions a holiday, the brain wrote ``<invoke name="fetch_url">`` and, below it, sixty lines of the
page it had supposedly fetched (live, 2026-12-22). Asked for the colour of a car outside, it wrote "toolName: camera_devices", "Status:
completed" and a list of cameras (held-out set, 2026-12-24). Nothing runs because a reply says it: HAYAT's tools are called by its
planner, and the one tool a reply can use (its calculator) arrives as a call, never as text. So such a reply is cut where
the markup begins and asked for again in plain words; what follows the markup is never shown.
"""
from __future__ import annotations

import re

_NAMES = r"function_calls?|tool_calls?|tool_use|tool_code|tool_results?|tool_responses?|tool_outputs?|function_results?|function_response|invoke|antml:\w+"
_MARK = re.compile(
    rf"<\s*/?\s*(?:{_NAMES})\b[^>\n]*>?|<\s*function\s*=[^>\n]*>|<\s*parameter\s*(?:=|name\s*=)[^>\n]*>|<\|\s*(?:tool|python_tag|call|function)[^>\n]*>|\[TOOL_CALLS?\]"
    r"|(?m:^\s*(?:```(?:json|tool_code|tool_call)?\s*\n\s*)?\{\s*\"(?:name|tool|tool_name|function)\"\s*:\s*\"[\w.-]+\"\s*,\s*\"(?:arguments|parameters|args|input|tool_input)\"\s*:)"
    # "toolName: camera_devices", "Tool: web_search {...}", "Action: read_file": a tool's name is letters joined by underscores.
    r"|(?m:^[ \t>*_`-]*(?:tool(?:[\s_-]?name)?|function(?:[\s_-]?name)?|action)[*_`]*\s*:[ \t*_`]*[a-z][a-z0-9]*(?:_[a-z0-9]+)+[*_`]*[ \t]*(?:[({]|$))"
    r"|(?m:^[ \t>*_`-]*\[\s*tool[\s_-]*(?:results?|responses?|outputs?|calls?)\s*\])",
    re.IGNORECASE)
#: Asked about such markup itself, showing it is the answer.
_ABOUT_IT = re.compile(r"(?i)tool[\s_-]*(?:call|use)|function[\s_-]*call|<\s*\w+|\bxml\b|\bmarkup\b|\bjson\b|\bschema\b|\bmcp\b|\bapi\b|\bprompt\s+format")

AGAIN = ("Your last reply wrote out a tool call and what it returned. Nothing was called and nothing came back: a tool never runs because a reply writes it, so everything after "
         "that point was made up. Answer the message again in plain sentences, from this conversation and from what you know. If it needs something you do not have here (a page, a "
         "file, today's figures), say in one sentence what is missing and that you can look it up when asked to. No tags and no made-up results.")
#: Said when the second attempt does the same.
NOTHING_RAN = "I don't have what that needs in front of me, and I won't make it up. Ask me to look it up or to read the page or file, and I will answer from what I find."


def made_up_call(reply: str, question: str = "") -> int | None:
    """Where a reply begins to write out a tool call, or None. Markup inside a code block is an example being shown."""
    text = str(reply or "")
    if _ABOUT_IT.search(str(question or "")):
        return None
    for found in _MARK.finditer(text):
        fence = text.count("```", 0, found.start()) % 2
        if fence and not found.group(0).lstrip().startswith(("```", "{")):
            continue
        return found.start()
    return None


def before_it(reply: str, start: int) -> str:
    """What a reply said before the made-up call, without the sentence that announces it."""
    kept = re.sub(r"```\w*\s*$", "", str(reply)[:start].rstrip()).rstrip()
    return re.sub(r"(?is)(?:^|(?<=[.!?\n]))[^.!?\n]*\b(?:let\s+me|i(?:['’]ll|\s+will|['’]m\s+going\s+to)|i\s+need\s+to|checking|fetching|looking|reading|searching)\b[^.!?\n]*[.!?:…]*\s*$", "", kept).strip()
