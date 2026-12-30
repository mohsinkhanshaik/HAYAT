"""Requests to call or contact somebody who cannot be called: a character of a film, an extraterrestrial.

Only the reading is done here, so that no calling, account or memory tool takes the words for a real contact ("Can you please call Jadu from the
film?" was once answered with a list of tools). The answer is the brain's: until 2026-12-28 two of them stood here word for word.
"""
from __future__ import annotations

import re

_CONTACT = re.compile(
    r"(?i)^(?:(?:can|could|would|will)\s+you\s+)?(?:please\s+)?"
    r"(?:call|phone|ring|contact|connect|reach|put\s+(?:me|us)\s+in\s+touch)\b")
_PRETEND = re.compile(r"(?i)\b(?:pretend|role[ -]?play|imagine|fictional\s+conversation|write\s+a\s+scene|script)\b")
_MADE_UP = re.compile(r"(?i)\b(?:film|movie|series|cartoon|comic|novel|fairy\s*tale|video\s*game|fictional|imaginary|made[- ]up)\b")
_NOT_OF_THIS_WORLD = re.compile(r"(?i)\b(?:extraterrestrials?|aliens?|ghosts?|martians?)\b")
_A_REAL_ONE = re.compile(r"(?i)\b(?:account|api|server|service|company|studio|cinema|app|software|contact\s+named|person|friend|colleague|brother|sister|number|director|actor|actress)\b")


def nobody_to_reach(text: str) -> bool:
    """Whether the message asks to contact a made-up character or a being nobody can reach (and not to play it)."""
    value = " ".join(str(text or "").split())
    if not _CONTACT.match(value) or _PRETEND.search(value) or _A_REAL_ONE.search(value):
        return False
    return bool(_MADE_UP.search(value) or _NOT_OF_THIS_WORLD.search(value))
