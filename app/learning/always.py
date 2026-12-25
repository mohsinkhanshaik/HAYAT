"""Learning round the clock: what the owner says about it, their switch for it, and what HAYAT is curious about.

The background learner (app/learning/continuous.py) ran only after "Start Learning" was pressed in the window, once per
start: "Keep learning 24/7" was answered with a promise and nothing happened, and "Learn about tidal energy while I
sleep" opened a lesson for the owner instead (checked 2026-12-21). The switch here is their own word, kept between runs in
data/learning/always-on.json. It changes when the learner runs and nothing else: the same public-read-only principal,
budgets, stop file, privacy mode and "you come first" gates apply.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from app.logging import log_swallowed

_log = logging.getLogger(__name__)
FILE = "always-on.json"

_LEAD = (r"^\W*(?:(?:hey|ok(?:ay)?|hayat|jarvis|please|and|now|so|yes|just|can\s+you|could\s+you|would\s+you|will\s+you|you\s+(?:can|may|should|must)|"
         r"i(?:\s+(?:want|need)|['’]d\s+like)\s+(?:you|u|hayat|it)\s+to|let['’]?s|go\s+ahead\s+and)[\s,.!:]+)*")
#: All the time, whether or not the owner is there.
_ALWAYS = (r"(?:24\s*/?\s*7|24\s+hours(?:\s+a\s+day)?|(?:a)?round[\s-]the[\s-]clock|all\s+the\s+time|always|non[\s-]?stop|continuous(?:ly)?|constantly|"
           r"day\s+and\s+night|(?:all\s+)?day\s+(?:long|and\s+night)|every\s*day|forever|whenever\s+(?:you\s+can|you['’]?re\s+(?:open|on|running|idle|free)|hayat\s+is\s+(?:open|on|running)))")
#: On its own, now.
_ALONE = (r"(?:(?:on|by)\s+(?:your\s+own|yourself|its\s+own|itself)|in\s+the\s+background|automatically|"
          r"while\s+i(?:['’]?m|\s+am)?\s+(?:away|asleep|sleeping|sleep|out|gone|not\s+(?:here|there)|at\s+work|busy|work|rest)|when(?:ever)?\s+i(?:['’]?m|\s+am)?\s+"
          r"(?:away|asleep|sleeping|sleep|out|gone|not\s+(?:here|there)|at\s+work|busy)|over\s*night|tonight|when(?:ever)?\s+you(?:['’]?re|\s+are|\s+have)\s+(?:idle|free|time|nothing\s+to\s+do))")
_ALONE = _ALONE + r"(?:[\s,]+(?:and\s+)?" + _ALONE + r")?"
_THINGS = r"(?:\s+(?:new\s+)?(?:things|stuff|something\s+new|anything|more|everything))?"
_END = r"[\s,]*(?:please|now|hayat|from\s+now\s+on)?[\s.!]*$"
_KIND = r"(?:your\s+|the\s+|my\s+)?(?:(?:24\s*/?\s*7|background|continuous|always[\s-]on|round[\s-]the[\s-]clock|automatic|idle|self|independent|autonomous)[\s-]+)?(?:self[\s-])?"

_ON = (
    ("always", re.compile(_LEAD + r"(?:(?:keep|start|begin|continue|be|stay|always\s+be)\s+(?:on\s+)?learning|learn|keep\s+on\s+learning)" + _THINGS
                          + r"\s+(?:" + _ALONE + r"[\s,]+)?" + _ALWAYS + r"(?:[\s,]+" + _ALONE + r")?" + _END, re.I)),
    ("always", re.compile(_LEAD + r"(?:always\s+(?:keep\s+|be\s+)?learn(?:ing)?|(?:never|don['’]?t(?:\s+ever)?|do\s+not)\s+stop\s+learning)" + _THINGS + _END, re.I)),
    ("always", re.compile(_LEAD + r"(?:turn|switch|put)\s+(?:on\s+" + _KIND + r"learn(?:ing|er)|" + _KIND + r"learn(?:ing|er)\s+on)" + _END, re.I)),
    ("always", re.compile(_LEAD + r"(?:enable|activate|allow)\s+" + _KIND + r"learn(?:ing|er)" + _END, re.I)),
    ("start", re.compile(_LEAD + r"(?:start|begin|keep|continue|resume)\s+(?:" + _KIND + r")?learning" + _THINGS + r"(?:\s+" + _ALONE + r")?" + _END, re.I)),
    ("start", re.compile(_LEAD + r"(?:start|run|launch)\s+" + _KIND + r"learner" + _END, re.I)),
    ("start", re.compile(_LEAD + r"learn" + _THINGS + r"\s+" + _ALONE + _END, re.I)),
)
_OFF = (
    ("stop", re.compile(_LEAD + r"(?:turn|switch)\s+(?:off\s+" + _KIND + r"learn(?:ing|er)|" + _KIND + r"learn(?:ing|er)\s+off)" + _END, re.I)),
    ("stop", re.compile(_LEAD + r"(?:disable|deactivate|end)\s+" + _KIND + r"learn(?:ing|er)" + _END, re.I)),
    ("stop", re.compile(_LEAD + r"(?:stop|quit|halt)\s+" + _KIND + r"learn(?:ing|er)" + r"(?:\s+(?:" + _ALONE + "|" + _ALWAYS + r"))?" + _END, re.I)),
    ("stop", re.compile(_LEAD + r"(?:don['’]?t|do\s+not|never)\s+(?:keep\s+)?learn(?:ing)?" + _THINGS + r"\s+(?:" + _ALONE + "|" + _ALWAYS + ")" + _END, re.I)),
)
#: "Learn about tidal energy while I sleep": a subject for the learner, not a lesson for the owner.
_TOPIC = re.compile(
    _LEAD + r"(?:(?:learn|read(?:\s+up)?|study|research|find\s+out|look\s+into|teach\s+yourself|educate\s+yourself)(?:\s+(?:more|something|everything))?(?:\s+(?:about|on|into))?\s+"
    r"(?P<topic>[^?!]{4,200}?)[\s,]+" + _ALONE
    + r"|(?:add|put)\s+(?P<listed>[^?!]{4,200}?)\s+(?:to|on)\s+(?:your|the)\s+(?:learning\s+(?:list|queue)|list\s+of\s+things\s+to\s+learn))" + _END, re.I)
_THING_ONLY = re.compile(r"(?i)^(?:new\s+)?(?:things?|stuff|something(?:\s+new)?|anything|more|everything|it|that|this|about\s+(?:it|that|this))$")
#: "What are you curious about?", "What do you want to learn next?", "What is on your learning list?"
CURIOUS = re.compile(
    r"(?i)^\W*(?:(?:hey|hayat|so|and|ok(?:ay)?)[\s,]+)*(?:what(?:['’]s|\s+is|\s+are|\s+else\s+are)?\s+(?:you\s+(?:most\s+)?(?:curious|wondering)\s+about|(?:do|would|will|are)\s+you\s+(?:like\s+to|want\s+to|going\s+to|"
    r"planning\s+to|hope\s+to)?\s*(?:learn(?:ing)?|study|find\s+out|explore|know)\s+(?:about\s+)?(?:next|later|tonight|more)|(?:on|in)\s+your\s+learning\s+(?:list|queue)|your\s+(?:open|unanswered)\s+questions)"
    r"|(?:are|r)\s+you\s+curious(?:\s+about\s+(?:anything|something))?|what\s+(?:open|unanswered)\s+questions\s+do\s+you\s+have|what\s+would\s+you\s+like\s+to\s+(?:learn|know))[\s?!.]*$")


def learning_order(text: str) -> dict[str, str] | None:
    """What a message orders about HAYAT's own learning, or None: {"do": "always" | "start" | "stop" | "topic", "topic": ...}."""
    value = " ".join(str(text or "").split())
    if not value or len(value) > 260 or "?" in value and not re.match(r"(?i)^\W*(?:can|could|would|will)\s+you\b", value):
        return None
    value = value.rstrip(" ?")
    for do, pattern in (*_OFF, *_ON):
        if pattern.match(value):
            return {"do": do}
    if found := _TOPIC.match(value):
        topic = (found["topic"] or found["listed"]).strip(" .,;:'\"“”")
        if not _THING_ONLY.match(topic):
            return {"do": "topic", "topic": topic}
    return None


class LearningSwitch:
    """The owner's choice about the learner, and doing what they say about it."""

    def __init__(self, runtime: Any, *, configured: bool = False, interval: float = 30.0) -> None:
        self.runtime, self.configured, self.interval = runtime, configured, interval
        self.path = Path(runtime.learner.root) / FILE

    @property
    def always(self) -> bool:
        """Whether the learner starts with HAYAT: the owner's word when they gave one, else the settings file's."""
        try:
            return bool(json.loads(self.path.read_text(encoding="utf-8"))["on"])
        except (OSError, ValueError, KeyError, TypeError):
            return self.configured

    def choose(self, on: bool) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        partial = self.path.with_suffix(".partial")
        partial.write_text(json.dumps({"on": bool(on), "chosen": datetime.now().astimezone().isoformat(timespec="seconds")}), encoding="utf-8")
        os.replace(partial, self.path)

    def start(self) -> bool:
        """Start the learner now (also after a stop file or a pause of theirs); False when it was running already."""
        learner = self.runtime.learner
        learner.clear_stop_file()
        learner.resume()
        if learner.running and learner.stopped_because:
            learner.stop(timeout=10)                       # told to stop a moment ago: it ends first, then starts afresh
        return learner.start(topics=learner.next_topic, interval=self.interval)

    def stop(self) -> bool:
        """Stop after the page it is reading; whether it was running."""
        learner = self.runtime.learner
        was = bool(learner.running) and not learner.stopped_because
        learner.stop(timeout=2)
        learner.stopped_because = "you turned it off"
        return was

    def state(self) -> dict[str, Any]:
        learner = self.runtime.learner
        counts = (learner.queue_status(1) or {}).get("counts", {})
        return {"always": self.always, "running": bool(learner.running), "paused": bool(learner.paused), "waiting": int(counts.get("pending", 0)),
                "learned": int(counts.get("learned", 0))}

    # ------------------------------------------------------------------------------------------- what the owner is told
    def obey(self, order: dict[str, str]) -> str:
        """Do it, and say what is true now."""
        do = order["do"]
        if do == "topic":
            return self._topic(order["topic"])
        if do == "stop":
            always, was = self.always, self.stop()
            if always:
                self.choose(False)
            return ("Learning on my own is off" + (", and it stays off when HAYAT starts" if always else "") + ". What I learned is kept."
                    if was or always else "I wasn't learning on my own, so there is nothing to stop.")
        if do == "always":
            self.choose(True)
        started = self.start()
        lines = ["Round-the-clock learning is on: it runs whenever HAYAT is open, and starts with it." if do == "always"
                 else "I'm learning in the background now, until HAYAT closes. Say \"keep learning 24/7\" and it starts with HAYAT every time."
                 if started else "I'm already learning in the background."]
        lines.append(self._how())
        return " ".join(part for part in lines if part)

    def _how(self) -> str:
        learner, waiting = self.runtime.learner, self.state()["waiting"]
        if bool(getattr(getattr(self.runtime, "authority", None), "privacy_mode", False)):
            return "Privacy mode is on, so it waits until you turn that off."
        minutes = int(getattr(learner.budget, "min_idle_seconds", 0) // 60)
        queue = (f"{waiting} questions are waiting." if waiting > 1 else "One question is waiting." if waiting
                 else "No question is waiting yet; the ones I can't answer fully go on the list.")
        return (f"I read public pages only, once you've left the computer alone{f' for {minutes} minutes' if minutes >= 2 else ''}, and you always come "
                f"first. {queue} \"Stop learning\" turns it off.")

    def _topic(self, topic: str) -> str:
        learner = self.runtime.learner
        if not learner.enqueue(topic, source="owner", priority=90, retry_failed=True):
            from app.learning.continuous import public_learning_topic

            if not public_learning_topic(topic):
                return (f"On my own I only read public pages, so \"{topic}\" can't go on my learning list: it is about you, a person or this "
                        "computer, or too short to look up.")
            return f"I've already learned about \"{topic}\". Ask me about it, or name the part you want me to go deeper into."
        started = self.start()
        return (f"\"{topic}\" is first on my learning list" + (", and I've started learning in the background" if started else "")
                + ". I read about it once you leave the computer alone. Ask \"what did you learn today?\" when you're back.")

    def curious(self, limit: int = 5) -> str:
        """What HAYAT is curious about: the open questions really on its list, and where each came from."""
        learner = self.runtime.learner
        rows = [row for row in learner.queue_status(60).get("topics", []) if row.get("status") in {"pending", "learning"}]
        if not rows:
            return ("Nothing is on my list right now. A question goes on it when I can't answer it fully, when sources disagree, or when you tell me "
                    "to learn about something; \"learn about ... while I'm away\" puts it first.")
        lines = [f"What I'd like to find out next ({len(rows)} on my list):", ""]
        lines += [f"- {row['topic']} ({_why(str(row.get('source') or ''))})" for row in rows[:limit]]
        lines += ["", "I'm reading about them while you're away." if self.runtime.learner.running
                  else "I'm not learning on my own at the moment. Say \"keep learning 24/7\" and I'll work through them."]
        return "\n".join(lines)


#: Where a question on the list came from, in words.
_WHY = {
    "owner": "you asked me to", "owner_knowledge_library": "you asked me to", "owner_retry": "you asked me to try again",
    "open_question": "research left it open", "anticipated_follow_up": "you may ask this next", "follow_up": "it goes on from what you ask about",
    "configured_learning_seed": "from my settings", "runtime_failure": "something failed over it", "unfinished_task": "a task was left unfinished",
    "reflection_conflict": "my sources disagree", "reflection_stale": "what I know may be out of date", "stale_refresh": "what I know may be out of date",
    "forecast_check": "to check a forecast of mine", "language_skill": "to speak a language better",
}


def _why(source: str) -> str:
    return _WHY.get(source) or ("a gap I measured in myself" if source.startswith("adaptive") else "you asked about it" if source.startswith("user_")
                                else "from my own review")


def start_if_chosen(switch: LearningSwitch) -> bool:
    """Start the learner with HAYAT when the owner chose that."""
    try:
        return switch.start() if switch.always else False
    except Exception:
        log_swallowed(_log, "starting round-the-clock learning")
        return False
