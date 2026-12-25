"""What is asked about the clipboard, in plain words (app/perception/clipboard.py does it).

"Copy 'see you at 5' to the clipboard" stands in HAYAT's own list of examples, and it only looked at what kind of thing was on the
clipboard and said that this "returned nothing to show you"; so did "what is on my clipboard?" and "analyze the copied image" (all
found on 22 December 2026). Now text is copied, HAYAT's last reply or its code can be copied, what is there is shown, a copied
picture is looked at with the question asked, and "translate what I copied" is worked on.
"""
from __future__ import annotations

import re
from typing import Any

_CLIP = r"clip\s?board"
_LEAD = r"^\W*(?:(?:please|hayat|hey|hi|ok|okay|now|and|then|so|(?:can|could|would|will)\s+you)\b[\s,]*)*"
_ANY = re.compile(rf"(?i)\b{_CLIP}\b|\bwhat\s+(?:did\s+)?i\s+(?:have\s+|just\s+|['’]?ve\s+)*cop(?:y|ied)\b|\b(?:copied|pasted)\s+(?:image|picture|photo|screen\s?shot|text|link|table)\b|\b(?:image|picture|photo|screen\s?shot|text|link|table)\s+(?:that\s+)?i\s+(?:have\s+|just\s+|['’]?ve\s+)*copied\b|"
                  rf"{_LEAD}copy\s+your\s+(?:last\s+)?(?:answer|reply|response|message)\b")
_PUT_FIRST = re.compile(rf"(?is){_LEAD}(?:copy|put|save|place|paste|write)\s+(?:this|the\s+following|it)?\s*(?:on|onto|in|into|to)\s+(?:my|the|your)?\s*{_CLIP}\s*[:,–-]\s*(?P<what>.+?)\s*$")
_PUT = re.compile(rf"(?is){_LEAD}(?:copy|put|save|place|send|write|add)\s+(?P<what>.+?)\s+(?:on|onto|in|into|to)\s+(?:my|the|your)?\s*{_CLIP}\b(?:\s+(?:please|for\s+me|now))*\W*$")
_PUT_REPLY = re.compile(rf"(?i){_LEAD}copy\s+(?P<what>your\s+(?:last\s+)?(?:answer|reply|response|message))(?:\s+(?:please|for\s+me|now))*\W*$")
_CLEAR = re.compile(rf"(?i){_LEAD}(?:clear|empty|wipe|erase|delete|clean)\s+(?:out\s+)?(?:everything\s+(?:on|in)\s+)?(?:my|the)?\s*{_CLIP}\b(?:\s+(?:please|for\s+me|now|contents?))*\W*$")
_MY_REPLY = re.compile(r"(?i)^(?:that|it|this|them|everything|all\s+(?:of\s+)?(?:that|it|this)|(?:your|the)\s+(?:whole\s+|entire\s+|last\s+|previous\s+|above\s+)*(?:answer|reply|response|message|text|list|table|summary|translation|result|letter|e-?mail\s+text|above))$")
_PART = {"code": r"(?i)^(?:the|your|that|this)\s+(?:\w+\s+)?(?:code|script|snippet|function|command|commands|query|program)$", "link": r"(?i)^(?:the|that|this|your)\s+(?:first\s+)?(?:link|url|web\s*address|web\s*site)$",
         "email": r"(?i)^(?:the|that|this|their|his|her)\s+e-?mail(?:\s+address)?$", "number": r"(?i)^(?:the|that|this|their|his|her)\s+(?:phone|telephone|mobile)?\s*number$"}
_PICTURE = re.compile(rf"(?i)\b(?:copied|pasted)\s+(?:image|picture|photo|screen\s?shot)\b|\b(?:image|picture|photo|screen\s?shot)\s+(?:that\s+)?i\s+(?:have\s+|just\s+|['’]?ve\s+)*copied\b|\b(?:image|picture|photo|screen\s?shot)\s+(?:that\s+is\s+)?(?:on|in|from)\s+(?:my|the)\s+{_CLIP}\b")
#: "Read my clipboard anyway": after HAYAT left alone what a password manager had copied.
_ANYWAY = re.compile(r"(?i)[\s,]+(?:anyway|anyhow|regardless|nevertheless|even\s+(?:if|though)\s+(?:it\s+is|it['’]?s)\s+(?:marked\s+)?(?:as\s+)?private)\b")
_STATUS = re.compile(rf"(?i)\b{_CLIP}\s+status\b|^\W*(?:is|are)\s+(?:there\s+)?(?:anything|something|my\s+{_CLIP}|the\s+{_CLIP}|any\w*)\b[^?.!]*\b(?:empty|{_CLIP})\W*$|\b(?:is|are)\b[^?.!]*\b{_CLIP}\s+(?:empty|full|free)\b|\bwhat\s+(?:kind|type|sort)\b[^?.!]*\b{_CLIP}\b")
_READ = re.compile(rf"(?i){_LEAD}(?:(?:tell|show|read)\s+me\s+)?(?:what(?:['’]?s|\s+is|\s+do\s+i\s+have)?\s+(?:there\s+)?(?:currently\s+|now\s+)?(?:on|in)\s+(?:my|the)\s+{_CLIP}|what\s+(?:did\s+)?i\s+(?:have\s+|just\s+|['’]?ve\s+)*cop(?:y|ied)|"
                   rf"(?:read|show|get|see|open|display|print|paste|check|look\s+at)\s+(?:me\s+)?(?:out\s+)?(?:(?:the\s+)?(?:text|contents?)\s+(?:of|on|in|from)\s+)?(?:my|the)\s+{_CLIP}(?:\s+(?:contents?|text))?|(?:read|show|get|see|print)\s+(?:me\s+)?(?:the\s+)?(?:text|link|table|what)\s+(?:that\s+)?i\s+(?:have\s+|just\s+|['’]?ve\s+)*copied)"
                   r"(?:\s+(?:a\s+moment\s+ago|just\s+now|right\s+now|now|please|for\s+me|aloud|out\s+loud|to\s+me|earlier|before|last))*\W*$")


def _part_of(reply: str, kind: str) -> str:
    """The code, the first link, address or number of a reply."""
    if kind == "code":
        return "\n\n".join(block.strip("\n") for block in re.findall(r"```[^\n`]*\n(.*?)```", reply, re.S))
    if kind == "link":
        return (re.search(r"https?://[^\s<>()\"'\]]+[^\s<>()\"'\].,;:!?]", reply) or [""])[0]
    if kind == "email":
        return (re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", reply) or [""])[0]
    return next((found.strip() for found in re.findall(r"\+?\d[\d ()./-]{6,}\d", reply)), "")


def _text_to_copy(what: str, reply: str) -> dict[str, Any]:
    what = what.strip()
    if quoted := re.fullmatch(r"(?s)(?:the\s+(?:text|words?|line|sentence|following)\s*:?\s*)?(?P<open>[\"“”„«'‘’`])(?P<text>.+?)[\"“”»'‘’`]", what):
        return {"text": quoted["text"], "said": quoted["text"]}
    if _MY_REPLY.match(what):
        return {"text": reply, "said": "my last reply"} if reply.strip() else {"missing": "There is no reply of mine to copy yet."}
    for kind, pattern in _PART.items():
        if re.match(pattern, what):
            found = _part_of(reply, kind)
            named = {"code": "code", "link": "link", "email": "e-mail address", "number": "number"}[kind]
            return {"text": found, "said": found if kind != "code" else "the code from my last reply"} if found else {"missing": f"My last reply holds no {named} to copy."}
    if re.match(r"(?i)(?:the|my|your|all|those|these|his|her|their|our|both|every)\b", what):
        return {"missing": f"I'm not sure which text you mean by “{what}”. Put the words in quotes, or say “copy your answer to the clipboard” for my last reply."}
    return {"text": what, "said": what}


def clipboard_request(text: str, last_reply: str = "") -> dict[str, Any] | None:
    """What to do with the clipboard: {"tool", "arguments"} and, where it matters, "said" (what was copied), "work" (the request is about
    the copied text) or "missing" (a sentence for the owner); None when the message is not about it."""
    raw = str(text or "").strip()
    if not _ANY.search(raw) or len(raw) > 4000 and not _PUT_FIRST.match(raw):
        return None
    if re.search(rf"(?i)\b(?:don['’]?t|do\s+not|never|without)\b[^.!?]{{0,30}}\b(?:copy|read|look|open|use|touch|{_CLIP})\b", raw):
        return None
    if _CLEAR.match(raw):
        return {"tool": "clipboard_write_text", "arguments": {"text": ""}, "said": ""}
    if match := _PUT_FIRST.match(raw) or _PUT.match(raw) or _PUT_REPLY.match(raw):
        copied = _text_to_copy(match["what"], last_reply)
        return copied if copied.get("missing") else {"tool": "clipboard_write_text", "arguments": {"text": copied["text"]}, "said": copied["said"]}
    if _PICTURE.search(raw):
        question = " ".join(re.sub(rf"(?i)\b(?:the|this|my|a)\s+(?:copied|pasted)\s+(?=image|picture|photo|screen)|\s+(?:that\s+)?i\s+(?:have\s+|just\s+|['’]?ve\s+)*copied\b|\s+(?:that\s+is\s+)?(?:on|in|from)\s+(?:my|the)\s+{_CLIP}\b", lambda found: "this " if "copied" in found[0].lower() and found[0][-1:] == " " else "", raw).split())
        return {"tool": "clipboard_analyze_image", "arguments": {"prompt": question}}
    if _STATUS.search(raw):
        return {"tool": "clipboard_status", "arguments": {}}
    insisted = {"even_if_private": True} if _ANYWAY.search(raw) else {}
    if _READ.match(_ANYWAY.sub("", raw)):
        return {"tool": "clipboard_read_text", "arguments": insisted}
    if re.match(rf"(?i){_LEAD}(?:what|how|why|does|do|is|can|where)\b[^?.!]*\b(?:a|the)\s+{_CLIP}\b(?:\s+(?:work|do|manager|history|for|mean)\w*)", raw) or re.search(rf"(?i)\b{_CLIP}\s+(?:manager|history|api|permission|tools?|settings?|bug|code|feature|works?)\b", raw):
        return None                                                            # about clipboards, not about what is on this one
    return {"tool": "clipboard_read_text", "arguments": insisted, "work": True}


def copied_reply(request: dict[str, Any], output: dict[str, Any]) -> str:
    """What to say after copying."""
    said = str(request.get("said") or "")
    if not output.get("characters"):
        return "Your clipboard is empty now."
    named = said if said.startswith(("my last reply", "the code from")) else f"“{said if len(said) <= 120 else said[:117].rstrip() + '…'}”"
    size = f" ({output['characters']:,} characters)" if said.startswith(("my last reply", "the code from")) or len(said) > 120 else ""
    return f"Copied {named}{size} to your clipboard." if output.get("verified") else f"I put {named} on your clipboard, but reading it back gave something else; another program may have used it in between."
