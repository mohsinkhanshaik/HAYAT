"""How HAYAT says a reply: speaking style, the owner's mood, pace per sentence, pauses, breaths and pronunciations.

The owner, 2026-11-12: "it still feels like computer, humanize the talking". A voice model reads a whole reply at one
speed with the same gap after every sentence, and that evenness is most of what sounds like a machine. People slow
down for numbers and careful points, speed up for a quick "yeah", leave a longer gap after a question, take a breath
before a long sentence, and match the other person's mood. This module turns a reply into a speech plan with those
choices made; the speech engines (Kokoro, Piper) render it sentence by sentence and start playing after the first.

Pure functions only: no audio libraries are imported here, so every choice is testable.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

_log = logging.getLogger(__name__)


# ----------------------------------------------------------------------------------------------- speaking styles

@dataclass(frozen=True)
class Style:
    key: str
    label: str
    speed: float           # multiplies the owner's speaking speed
    pause: float           # multiplies every gap between sentences
    breaths: bool          # a soft breath before long sentences
    note: str              # how the reply is written, for the model


STYLES: dict[str, Style] = {
    "warm": Style("warm", "Warm and conversational", 1.0, 1.0, True,
                  "Speaking style the owner chose: warm and conversational. Sound like a friend who is good at this: "
                  "relaxed, contractions, plain words, a little humour when it fits, and real interest in what he "
                  "said."),
    "calm": Style("calm", "Calm and professional", 0.94, 1.25, False,
                  "Speaking style the owner chose: calm and professional. Measured and precise, plain sentences, no "
                  "slang, no emoji, no exclamation marks. Do not start small talk yourself; when he does, answer it "
                  "briefly and plainly, without bringing in his work, this computer or its folders."),
    "energetic": Style("energetic", "Expressive and energetic", 1.07, 0.82, True,
                       "Speaking style the owner chose: expressive and energetic. Upbeat and vivid, show enthusiasm "
                       "where it is genuine, react to good news with real excitement, and keep it moving; an "
                       "exclamation mark now and then, not in every sentence."),
}
DEFAULT_STYLE = "warm"

_STYLE_WORDS = {
    "warm": r"warm|friendly|conversational|casual|relaxed|chill",
    "calm": r"calm|professional|formal|serious|business(?:like)?|measured|neutral",
    "energetic": r"energetic|expressive|excited|upbeat|lively|enthusiastic|hype|cheerful|animated",
}


def style_from_words(text: str) -> str | None:
    """'calm and professional', 'be more energetic', 'warm mode' -> the style key, or None."""
    lowered = str(text or "").lower()
    for key, words in _STYLE_WORDS.items():
        if re.search(rf"\b(?:{words})\b", lowered):
            return key
    return None


def style(key: str | None) -> Style:
    return STYLES.get(str(key or "").lower(), STYLES[DEFAULT_STYLE])


# --------------------------------------------------------------------------------------------- the owner's mood

@dataclass(frozen=True)
class Feeling:
    name: str
    note: str              # how to answer someone who feels this, for the model
    speed: float           # speech pace multiplier
    pause: float           # gap multiplier


NEUTRAL = Feeling("neutral", "", 1.0, 1.0)

_FEELINGS: tuple[tuple[Feeling, re.Pattern], ...] = (
    (Feeling("sad", "He sounds sad or hurt. Be gentle and brief: acknowledge what he said in his own terms, no "
                    "pep talk, no list of tips, and leave room for him to say more.", 0.92, 1.25),
     re.compile(r"(?i)\b(?:sad|down today|feel(?:ing)? (?:low|down|empty)|lonely|heartbroken|depress(?:ed|ing)|"
                r"(?:want|wanna) to cry|crying|passed away|died|lost my|miss (?:her|him|them|my)|hurt(?:s|ing)? me|"
                r"broke up|dil toot|udaas|udas)\b")),
    (Feeling("tired", "He sounds tired or worn out. Acknowledge it in a few words, make it easy to stop here or to "
                      "do just one small thing, and keep the reply short. Do not push more work.", 0.95, 1.15),
     re.compile(r"(?i)\b(?:tired|exhausted|worn out|drained|sleepy|burn(?:ed|t) out|long day|so done|done for "
                r"(?:today|the day)|can'?t (?:anymore|think straight)|need (?:a )?(?:break|rest|sleep)|thak gaya|"
                r"thaka hua|thak gayi)\b")),
    (Feeling("frustrated", "He sounds frustrated. Take it seriously in one short line, without cheerfulness, then "
                           "be direct and useful; no 'I understand your frustration'.", 0.98, 1.05),
     re.compile(r"(?i)(?:^|\b)(?:ugh+|argh+|annoy(?:ed|ing)|frustrat\w*|pissed|fed up|sick of|hate (?:this|it|"
                r"that)|wtf|ffs|not working again|still (?:broken|not working)|why (?:won'?t|doesn'?t) (?:it|this)|"
                r"irritat\w*|so stupid|pagal kar)\b")),
    (Feeling("anxious", "He sounds worried or stressed. Be steady and concrete: what is known, what he can do next, "
                        "one step at a time; do not add new worries.", 0.95, 1.15),
     re.compile(r"(?i)\b(?:worried|nervous|anxious|scared|afraid|stress(?:ed|ful)?|panic(?:king)?|overwhelm\w*|"
                r"what if|freaking out|tension (?:ho|hai)|dar lag)\b")),
    (Feeling("excited", "He sounds excited. Share it for real and match his energy in the first words before "
                        "anything practical.", 1.06, 0.9),
     re.compile(r"(?i)\b(?:excited|can'?t wait|guess what|yay+|woo+h?o+|let'?s go+|got the (?:job|offer)|it worked(?!\s+out)|"
                r"nailed it|i did it|we did it|finally (?:got|did|done|works?)|so happy|best day)\b")),
    (Feeling("confused", "He sounds confused. Say it more simply than before, one idea at a time, with a concrete "
                         "example; do not repeat the same explanation.", 0.94, 1.15),
     re.compile(r"(?i)\b(?:confus(?:ed|ing)|don'?t (?:get it|understand)|makes no sense|i'?m lost|what do you mean|"
                r"samajh nahi)\b")),
    (Feeling("bored", "He sounds bored. Suggest one or two specific things he could do right now that fit the time of "
                      "day, lightly and with a bit of fun; do not just ask him what he wants to do.", 1.03, 0.95),
     re.compile(r"(?i)\b(?:bored|boring day|nothing to do|so boring|bore ho raha|bor ho)\b")),
    (Feeling("happy", "He sounds in a good mood. Be easy and light.", 1.03, 0.95),
     re.compile(r"(?i)\b(?:happy|glad|great day|good day|love (?:it|this)|thanks so much|grateful|feeling good)\b")),
)
_NOT_ABOUT_HIM = re.compile(r"(?i)\b(?:how do you feel|are you (?:tired|sad|happy|excited)|what makes you)\b")
#: "I'm not tired", "no longer worried", "never sad" -- unless "never been so happy".
_NEGATED = re.compile(r"(?i)(?:\b(?:not|never|no\s+longer|nahi|nai)|n['’]t)\s+(?:\w+\s+){0,2}$")
_EMPHATIC_NEVER = re.compile(r"(?i)\bnever\s+(?:been|felt)\s+(?:so|this)\s+$")
#: A worry that was settled later in the message: "I was worried but it worked out".
_RESOLVED = re.compile(r"(?i)\b(?:worked\s+out|turned\s+out\s+(?:fine|ok(?:ay)?|well|great)|(?:all\s+)?good\s+now|"
                       r"fine\s+now|ok(?:ay)?\s+now|sorted(?:\s+out)?|relieved|better\s+now|no\s+worries\s+now)\b")
_CLAUSE = re.compile(r"[.;!?]+|,\s*(?:but|though|although)\b|\bbut\b|\bthough\b")
_SOMEONE_ELSE = re.compile(
    r"(?i)\b(?:my\s+(?:\w+\s+)?(?:sister|brother|mom|mum|mother|dad|father|wife|husband|friend|son|daughter|boss|"
    r"manager|colleague|coworker|cousin|kids?|girlfriend|boyfriend|partner|roommate|grandma|grandpa|grandmother|"
    r"grandfather|aunt|uncle|neighbou?r|team|baby|parents?)|\b(?:he|she|they)\b|\bhe's\b|\bshe's\b|\bsomeone\b)")
_FIRST_PERSON = re.compile(r"(?i)(?:^|\b)(?:i|i'm|im|i've|i'd|i'll|me|we|we're)\b")
_HEAVY = {"sad", "tired", "frustrated", "anxious", "confused"}


def _for_someone(feeling: Feeling) -> Feeling:
    if feeling.name in _HEAVY:
        return Feeling("for_someone", f"He is telling you that someone close to him is {feeling.name}, not that he "
                                      "is. Respond to what that person is going through, with care, and ask about "
                                      "them; do not say he sounds " + feeling.name + ".", 0.96, 1.12)
    return Feeling("for_someone_good", "He is sharing someone else's good news. Be glad with him about them.",
                   1.02, 1.0)


def read_feeling(text: str) -> Feeling:
    """How the owner sounds in this message, from his words (never guessed from silence).

    The last feeling he states wins ("happy but exhausted" is tired); a negated one is not his ("I'm not tired,
    just bored"); a worry he says worked out is over; a feeling of someone he names is theirs, not his.
    """
    text = str(text or "")
    if not text.strip() or _NOT_ABOUT_HIM.search(text):
        return NEUTRAL
    found: list[tuple[int, Feeling]] = []
    for feeling, pattern in _FEELINGS:
        for match in pattern.finditer(text):
            starts = [0] + [cut.end() for cut in _CLAUSE.finditer(text) if cut.end() <= match.start()]
            clause_start = max(starts)
            ends = [cut.start() for cut in _CLAUSE.finditer(text) if cut.start() >= match.end()]
            before = text[clause_start:match.start()]
            after = text[match.end():min(ends) if ends else len(text)]
            if (_NEGATED.search(before) and not _EMPHATIC_NEVER.search(before)) or re.search(r"(?i)\banymore\b",
                                                                                               after):
                continue
            if feeling.name in _HEAVY and _RESOLVED.search(text[match.end():]):
                continue
            # "my grandmother passed away" is his loss; "my sister is sad" is hers.
            his_loss = re.match(r"(?i)passed away|died|lost", match.group(0)) and re.search(
                r"(?i)\bmy\s+(?:\w+\s+)?\w+\s+(?:has\s+|just\s+)?$", before)
            if _SOMEONE_ELSE.search(before) and not _FIRST_PERSON.search(before) and not his_loss:
                found.append((match.start(), _for_someone(feeling)))
            else:
                found.append((match.start(), feeling))
    if not found:
        return NEUTRAL
    mine = [item for item in found if not item[1].name.startswith("for_someone")]
    return max(mine or found, key=lambda item: item[0])[1]


class _Recent:
    """The owner's mood from his latest message, for the speech that answers it (forgotten after a few minutes)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._feeling, self._at = NEUTRAL, 0.0

    def note(self, text: str) -> Feeling:
        feeling = read_feeling(text)
        with self._lock:
            self._feeling, self._at = feeling, time.monotonic()
        return feeling

    def current(self, max_age: float = 240.0) -> Feeling:
        with self._lock:
            return self._feeling if time.monotonic() - self._at <= max_age else NEUTRAL


RECENT = _Recent()


# ----------------------------------------------------------------------------------------------- pronunciations

#: How a voice model should say words it gets wrong when read as spelled. Case matters for the acronyms.
BUILTIN_PRONUNCIATIONS: dict[str, str] = {
    "AI": "A.I.", "GPU": "G.P.U.", "CPU": "C.P.U.", "API": "A.P.I.", "APIs": "A.P.I.s", "URL": "U.R.L.",
    "USB": "U.S.B.", "PDF": "P.D.F.", "UI": "U.I.", "SQL": "sequel", "GUI": "gooey", "LLM": "L.L.M.",
    "CSV": "C.S.V.", "JSON": "jason", "OK": "okay", "GB": "gigabytes", "MB": "megabytes", "TB": "terabytes",
    "PCIe": "P.C.I.E.", "Wi-Fi": "wifi", "iOS": "eye O.S.", "macOS": "mac O.S.", "e.g.": "for example", "i.e.": "that is", "etc.": "et cetera",
    "vs.": "versus", "vs": "versus", "approx.": "about", "HAYAT": "Hayaat", "Hayat": "Hayaat",
    # Words he uses from Urdu, Hindi and Arabic, said the way he says them rather than as English spelling.
    "inshallah": "in sha Allah", "InshaAllah": "in sha Allah", "mashallah": "ma sha Allah",
    "MashaAllah": "ma sha Allah", "alhamdulillah": "al hamdu lillah", "Alhamdulillah": "al hamdu lillah",
    "accha": "uh-chah", "acha": "uh-chah", "theek": "teek", "yaar": "yaar", "bhai": "bhai",
}


class Pronunciations:
    """Words the owner taught ("say Mohsin as Moh-sin"), kept in data/memory/pronunciations.json on this computer."""

    def __init__(self, path: Path | str | None) -> None:
        self.path = Path(path) if path else None
        self._lock = threading.Lock()

    def taught(self) -> dict[str, str]:
        if self.path is None:
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {str(key): str(value) for key, value in data.items()
                if isinstance(data, dict) and str(key).strip() and str(value).strip()} if isinstance(data, dict) else {}

    def teach(self, word: str, spoken: str) -> tuple[str, str]:
        word, spoken = " ".join(str(word).split()).strip(" \"'“”"), " ".join(str(spoken).split()).strip(" \"'“”.")
        if not word or not spoken or len(word) > 60 or len(spoken) > 80:
            raise ValueError("Say it as: pronounce WORD as HOW IT SOUNDS.")
        if self.path is None:
            raise ValueError("There is nowhere to keep pronunciations on this computer.")
        with self._lock:
            data = {**self.taught(), word: spoken}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return word, spoken

    def lexicon(self) -> dict[str, str]:
        taught = self.taught()
        replaced = {key.lower() for key in taught}
        return {**{key: value for key, value in BUILTIN_PRONUNCIATIONS.items() if key.lower() not in replaced},
                **taught}


def say_numbers(text: str) -> str:
    """Numbers written the way Kokoro says them right, each found by transcribing its speech (2026-11-12).

    "$49.99" was heard back as "$1.49.99" and "22.5 GB" as "22, 5GB"; "49 dollars 99" and "22 point 5" were heard
    exactly. "Hmm" was heard as "him"; "Hmmm" is a hum.
    """
    names = {"$": "dollars", "€": "euros", "£": "pounds", "₹": "rupees"}
    text = re.sub(r"([$€£₹])\s?(\d[\d,]*)\.(\d\d)\b",
                  lambda m: f"{m[2]} {names[m[1]]}" + ("" if m[3] == "00" else f" {m[3]}"), text)
    text = re.sub(r"(?i)\b(\d[\d,]*)\.(\d\d)\s+(dollars|euros|pounds|rupees|bucks|dirhams|riyals)\b",
                  lambda m: f"{m[1]} {m[3]}" + ("" if m[2] == "00" else f" {m[2]}"), text)
    # "at 9.30", "9.30 pm": a time written with a dot, said as a time.
    text = re.sub(r"(?i)\b((?:at|by|until|till|from|around|before|after)\s+)(\d{1,2})\.([0-5]\d)\b", r"\1\2:\3", text)
    text = re.sub(r"(?i)\b(\d{1,2})\.([0-5]\d)(\s*(?:am|pm|a\.m\.|p\.m\.))", r"\1:\2\3", text)
    text = re.sub(r"(?<![\d.])(\d+)\.(\d+)(?![\d.]|\.\d)",
                  lambda m: f"{m[1]} point {' '.join(m[2]) if len(m[2]) > 1 else m[2]}", text)
    return re.sub(r"\b[Hh]m+\b", lambda m: m[0][0] + "mmm", text)


def pronounce(text: str, lexicon: dict[str, str] | None = None) -> str:
    """Replace whole words with how they should be said. Taught words override the built-in ones."""
    lexicon = BUILTIN_PRONUNCIATIONS if lexicon is None else lexicon
    if not lexicon or not text:
        return text
    # Acronyms match only in capitals ("AI", not "ai" in Hinglish); other words in any case ("Mohsin", "mohsin").
    exact = {key: value for key, value in lexicon.items() if key.isupper() or key in BUILTIN_PRONUNCIATIONS}
    loose = {key.lower(): value for key, value in lexicon.items() if key not in exact}

    def alternatives(words) -> str:
        return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))

    if exact:
        text = re.sub(rf"(?<![\w.])(?:{alternatives(exact)})(?!\w)", lambda match: exact[match.group(0)], text)
    if loose:
        text = re.sub(rf"(?<![\w.])(?:{alternatives(loose)})(?!\w)", lambda match: loose[match.group(0).lower()],
                      text, flags=re.IGNORECASE)
    return text


# ------------------------------------------------------------------------------------------------- the speech plan

@dataclass
class Segment:
    text: str              # what the voice model says ("" for a pause or breath only)
    speed: float           # pace for this sentence
    pause_after: float     # seconds of silence after it
    breath_before: bool = False
    sigh_before: bool = False
    tags: list[str] = field(default_factory=list)


_LAUGH = re.compile(r"(?i)[*(\[]\s*(?:laughs?|laughing|chuckles?|giggles?)\s*[*)\]]|\blol\b|\blmao\b")
_SIGH = re.compile(r"(?i)[*(\[]\s*(?:sighs?|exhales?|deep breath)\s*[*)\]]")
_STAGE = re.compile(r"[*(\[]\s*(?:smiles?|grins?|nods?|winks?|shrugs?|pauses?)\s*[*)\]]", re.IGNORECASE)
_QUICK = re.compile(r"(?i)^(?:yeah|yep|yes|no|nope|oh|ah|hmm+|mm+|okay|ok|sure|right|nice|wow|haha|ha|ouch|oof|"
                    r"got it|fair|true|exactly|totally|of course|no way|aw+)\b")


#: Words whose full stop is not the end of a sentence ("a.m.", "U.S.", "Jan.", "vs.", "e.g.").
_ABBREVIATION_END = re.compile(
    r"(?:\b(?:[A-Za-z]\.){1,4}|\b(?:Dr|Mr|Mrs|Ms|St|Jr|Sr|Prof|No|Inc|Ltd|Co|vs|etc|approx|Jan|Feb|Mar|Apr|Jun|Jul|"
    r"Aug|Sep|Sept|Oct|Nov|Dec|Mon|Tue|Wed|Thu|Fri|Sat|Sun|Fig|ca|cf)\.)$")


def _sentences(text: str) -> list[str]:
    out = []
    for paragraph in re.split(r"\n\s*\n", text):
        # A sentence ends at . ! ? … followed by a space: "2.5", "x.com" and "U.S." are never split inside.
        pieces = [piece.strip() for piece in re.split(r"(?<=[.!?…])[\"'”’)]*\s+", " ".join(paragraph.split()))
                  if piece.strip()]
        merged: list[str] = []
        for piece in pieces:
            previous = merged[-1] if merged else ""
            # "etc." and "approx." often do end a sentence: a capital after them starts a new one.
            ends_list = re.search(r"\b(?:etc|approx)\.$", previous) and piece[:1].isupper()
            if previous and _ABBREVIATION_END.search(previous) and not ends_list:
                merged[-1] = previous + " " + piece
            else:
                merged.append(piece)
        if merged:
            merged[-1] += "\n"  # paragraph end marker, removed below
        out.extend(merged)
    return out


def _complexity(sentence: str) -> float:
    """Pace for what the sentence carries: slower for numbers and dense words, quicker for a short casual line."""
    words = re.findall(r"[^\W_]+(?:['’][^\W_]+)?", sentence)
    if not words:
        return 1.0
    numbers = len(re.findall(r"\d[\d,.:/%]*", sentence))
    long_words = sum(len(word) >= 9 for word in words)
    average = sum(len(word) for word in words) / len(words)
    if numbers >= 2 or long_words >= 3 or average >= 6.2 or len(words) >= 26:
        return 0.93
    if len(words) <= 6 and not numbers and (_QUICK.search(sentence) or len(words) <= 4):
        return 1.06
    return 1.0


def plan_speech(text: str, *, style_key: str | None = None, feeling: Feeling | None = None,
                lexicon: dict[str, str] | None = None, base_speed: float = 1.0) -> list[Segment]:
    """A reply as the sentences to say, each with its pace, the gap after it, and any breath before it."""
    chosen, mood = style(style_key), feeling or NEUTRAL
    text = str(text or "").strip()
    if not text:
        return []
    segments: list[Segment] = []
    words_since_breath = 0
    for raw in _sentences(text):
        paragraph_end = raw.endswith("\n")
        sentence = raw.strip()
        sigh = bool(_SIGH.search(sentence))
        sentence = _SIGH.sub(" ", sentence)
        sentence = _LAUGH.sub(" haha, ", sentence)
        sentence = _STAGE.sub(" ", sentence)
        sentence = re.sub(r"(?i)\b(ha(?:ha)+)(?:[\s,]+ha(?:ha)+)+\b", r"\1", " ".join(sentence.split()))
        sentence = sentence.strip(" ,")
        if sentence in {"haha", "haha,"}:
            sentence = "haha!"
        if not re.search(r"[^\W_]", sentence):
            if sigh and segments:
                segments[-1].pause_after += 0.35
            continue
        # "GPU." -> "G.P.U." not "G.P.U.."; an ellipsis ("Well...") is kept.
        spoken = re.sub(r"(?<!\.)\.\.(?!\.)", ".", pronounce(say_numbers(sentence), lexicon))
        word_count = len(sentence.split())
        speed = base_speed * chosen.speed * mood.speed * _complexity(sentence)
        if sentence.endswith("?"):
            speed *= 0.98
        ending = "…" if sentence.rstrip("\"'”’)").endswith("...") else sentence.rstrip("\"'”’)")[-1:]
        gap = {"?": 0.38, "!": 0.26, ".": 0.3, "…": 0.45, ":": 0.24, ";": 0.22}.get(ending, 0.28)
        if paragraph_end:
            gap += 0.18
        if word_count <= 3:
            gap *= 0.75
        breath = (chosen.breaths and bool(segments) and word_count >= 14 and words_since_breath >= 18)
        if breath:
            words_since_breath = 0
        words_since_breath += word_count
        segments.append(Segment(spoken, round(max(0.75, min(1.3, speed)), 3), round(gap * chosen.pause * mood.pause, 3),
                                breath_before=breath and not sigh, sigh_before=sigh,
                                tags=[mood.name] if mood is not NEUTRAL else []))
    if segments:
        segments[-1].pause_after = 0.0
    return segments


def breath_sound(sample_rate: int, *, seconds: float = 0.24, level: float = 0.006, exhale: bool = False, seed: int = 7):
    """A soft breath: band-limited noise with a breath-shaped envelope, far quieter than speech (about -44 dBFS)."""
    import numpy as np

    length = max(1, int(sample_rate * (seconds * (1.6 if exhale else 1.0))))
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal(length).astype(np.float32)
    spectrum = np.fft.rfft(noise)
    freqs = np.fft.rfftfreq(length, 1 / sample_rate)
    band = ((freqs >= 350) & (freqs <= 2600)).astype(np.float32) * (1.0 / np.maximum(1.0, freqs / 800.0))
    shaped = np.fft.irfft(spectrum * band, n=length).astype(np.float32)
    position = np.linspace(0.0, 1.0, length, dtype=np.float32)
    envelope = (np.sin(np.pi * position ** (1.6 if exhale else 0.7)) ** 2).astype(np.float32)
    shaped *= envelope
    rms = float(np.sqrt(np.mean(shaped ** 2))) or 1.0
    return (shaped * (level / rms)).astype(np.float32)


# ------------------------------------------------------------------------------------- acknowledgments and turns

_ACKS = {
    "lookup": ("Let me check.", "One sec, checking.", "Sure, looking that up.", "Okay, let me see."),
    "action": ("On it.", "Sure, one moment.", "Okay, doing that now.", "Got it, give me a sec."),
    "think": ("Hmm, let me think about that.", "Good question. Give me a moment.", "Okay, let me work that out.",
              "Let me think."),
}
_LOOKUP = re.compile(r"(?i)\b(?:weather|news|price|score|search|look up|find|who is|what is|when is|where is|how much|"
                     r"latest|today|tonight|tomorrow|check)\b")
_ACTION = re.compile(r"(?i)^(?:please\s+)?(?:open|close|start|launch|send|write|create|make|set|schedule|remind|"
                     r"play|turn|move|copy|delete|save|download|install|run|call|text|email)\b")


class Acknowledger:
    """A short, varied 'I heard you' for requests that take a while, never the same twice running."""

    def __init__(self) -> None:
        self._last = ""
        self._turn = 0

    def kind(self, request: str) -> str:
        if _ACTION.search(request.strip()):
            return "action"
        if _LOOKUP.search(request):
            return "lookup"
        return "think"

    def pick(self, request: str) -> str:
        options = [line for line in _ACKS[self.kind(request)] if line != self._last]
        self._turn += 1
        self._last = options[(self._turn + len(request)) % len(options)]
        return self._last


_TRAILING_OFF = re.compile(
    r"(?i)(?:\b(?:and|but|so|because|cause|or|um+|uh+|er+|like|the|a|an|to|with|of|my|your|for|then|which|that|if|"
    r"when|i mean|you know|also|maybe|about|is|are|was|i was|i think|kind of|sort of)|,|\.\.\.|…|-)\s*$")


def sounds_unfinished(transcript: str) -> bool:
    """He paused mid-thought ("so I was thinking about the, um"): wait for the rest instead of answering."""
    text = " ".join(str(transcript or "").split())
    if not text or len(text.split()) > 60 or text.endswith("?"):
        return False
    # "what are you thinking about", "who are you talking to": a question may end on a small word and be complete.
    if _ASKS.match(text) and not _TRAILING_CONJUNCTION.search(text):
        return False
    # Whisper ends a finished sentence with a full stop; one that trails off gets "..." or nothing.
    if re.search(r"(?<!\.)\.$", text):
        return bool(_TRAILING_CONJUNCTION.search(text.rstrip(".")))
    return bool(_TRAILING_OFF.search(text))


_ASKS = re.compile(r"(?i)^\s*(?:(?:hey|ok(?:ay)?|so|and|hayat|jarvis)[,\s]+)*(?:what|who|whom|whose|where|when|why|how|"
                   r"which|is|are|was|were|do|does|did|can|could|would|will|should|shall|may|have|has)\b")
_TRAILING_CONJUNCTION = re.compile(r"(?i)\b(?:and|but|so|because|cause|or|um+|uh+|er+|i\s+mean|you\s+know)\s*[,.…-]*$")


def join_turn(first: str, rest: str) -> str:
    """The two halves of one thought, without the filler where they meet."""
    first = re.sub(r"(?i)[\s,]*(?:\b(?:um+|uh+|er+)\b|\.\.\.|…)[\s,.]*$", "", first.strip())
    return " ".join(f"{first} {rest.strip()}".split())
