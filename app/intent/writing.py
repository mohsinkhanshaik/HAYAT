"""Requests for a piece of writing: "write me a four line poem about rain", "create a workout plan for beginners".

These are answered in the chat, by the brain. The router knew them by a list of adjectives and nouns, so "write a poem"
was a poem and "write me a four line poem about rain in the city" was a computer task: the planner made an invoice
quote for a client called "Poem: Rain in the City", and the reply was that the client is unknown (live, 2026-12-09).

What decides is the thing asked for, the last word of the phrase after the verb: "a bedtime story about a fox" is a
story, "a quiz app" is an app, "a story video" is a video. A request that names a file, a program or an app to put it
in stays a task (IntentRouter.CREATIVE_TO_FILE, and _ELSEWHERE here).
"""
from __future__ import annotations

import re

from app.code_completion import other_program

_LEAD = re.compile(
    r"(?i)^\W*(?:(?:hey|hi|hello|ok(?:ay)?|so|and|now|then|also|please|hayat|alright|right|well|quick(?:ly)?|just|maybe)\b[\s,!.:-]+)*"
    r"(?:(?:can|could|would|will)\s+(?:you|u)\s+(?:please\s+|maybe\s+|just\s+)?|"
    r"(?:i(?:['’]d|\s+would)?\s+(?:want|need|like|love)\s+(?:you|u)\s+to\s+)|"
    r"(?:help\s+me\s+(?:to\s+)?)|(?:please\s+)|(?:go\s+ahead\s+and\s+)|(?:try\s+to\s+))?")
_VERB = re.compile(
    r"(?i)(?P<verb>write|compose|create|draft|pen|generate|make\s+up|come\s+up\s+with|think\s+(?:of|up)|dream\s+up|make|"
    r"put\s+together|draw\s+up|give\s+me|tell\s+me|do\s+me|craft)\s+(?:(?:me|us)\s+)?(?:(?:up|out)\s+)?")
#: Words that end the phrase naming what is wanted: "a short apology | to my landlord", "three names | for a cat".
_ENDS = re.compile(
    r"(?i)[,.;:?!()\n\"“”]|\s[-–—]\s|(?<![\w-])(?:about|on|for|to|of|with|that|which|who|whose|whom|where|when|in|into|from|by|and|or|"
    r"but|so|as|at|using|saying|explaining|describing|telling|asking|thanking|inviting|congratulating|wishing|based|"
    r"between|comparing|featuring|starring|titled|called|named|like|without|before|after|while|if|because|how|why|what|"
    r"i|we|you|he|she|it|they|my|his|her|their|our|please|now|today|tonight|tomorrow)(?![\w-])")

#: Pieces with a natural length of their own: a couplet is two lines however "detailed" the answers are set to be.
_SHORT = (
    "poem|poems|poetry|haiku|haikus|limerick|limericks|sonnet|sonnets|ode|odes|couplet|couplets|verse|verses|stanza|stanzas|"
    "ballad|ballads|rhyme|rhymes|lullaby|lullabies|acrostic|acrostics|joke|jokes|pun|puns|riddle|riddles|one-liner|"
    "one-liners|song|songs|lyrics|rap|raps|chorus|jingle|jingles|tagline|taglines|slogan|slogans|motto|mottos|mottoes|"
    "toast|toasts|twister|twisters|apology|apologies|invitation|invitations|greeting|greetings|caption|captions|"
    "blurb|blurbs|headline|headlines|title|titles|name|names|nickname|nicknames|sentence|sentences|line|lines|message|messages|"
    "compliment|compliments|metaphor|metaphors|analogy|analogies|mnemonic|mnemonics|fable|fables|wish|wishes|hashtags")
_LONG = (
    "story|stories|tale|tales|fairytale|fairytales|anecdote|anecdotes|eulogy|eulogies|vow|vows|monologue|monologues|"
    "dialogue|dialogues|dialog|scene|scenes|skit|skits|screenplay|screenplays|review|reviews|synopsis|synopses|"
    "agenda|agendas|timetable|menu|menus|pitch|pitches|routine|routines|workout|workouts|letter|letters|speech|speeches|"
    "recipe|recipes|bio|bios|biography|biographies|itinerary|itineraries|checklist|checklists|announcement|announcements|"
    "obituary|testimonial|testimonials|manifesto|"
    # "Write a dark, tense paragraph describing a bank heist for my thriller novel" went to the planner, which wrote
    # a file or did nothing: only the plurals were listed (the unfamiliar set's sealed half, 2026-12-19).
    "paragraph|essay|article|passage|description")
#: Pieces about something, whose parts are all asked for: "an explanation of taxation and tax returns" owes both.
_ABOUT = (
    "quiz|quizzes|trivia|question|questions|puzzle|puzzles|timeline|timelines|abstract|explanation|explanations|"
    "definition|definitions|instructions|suggestions|arguments|paragraphs|essays|articles|outlines|summaries|"
    "descriptions|idea|summary|outline")
_PIECE = re.compile(rf"(?i)^(?:(?P<short>{_SHORT})|(?P<long>{_LONG})|(?P<about>{_ABOUT}))$")
#: Words that make one of these a piece of writing only together with what stands before it.
_WITH_A_KIND = {
    "plan": r"workouts?|training|exercise|fitness|gym|running|meals?|diet|eating|food|study|studying|revision|reading|learning|"
            r"lesson|cleaning|savings?|weekly|daily|monthly|trip|travel|holiday|vacation|weekend|party|garden(?:ing)?|recovery|"
            r"morning|evening|bedtime|\d+[- ]?(?:day|week|month|minute|hour)s?|(?:one|two|three|four|five|six|seven|eight|ten|twelve)[- ]"
            r"(?:day|week|month)",
    "schedule": r"workouts?|training|exercise|study|revision|cleaning|chores?|sleep|feeding|reading|running|meals?",
    "note": r"thank[- ]?you|thanks|sick|apology|love|farewell|goodbye|leaving|welcome|condolence|sympathy|congratulations?|"
            r"absence|birthday|get[- ]well",
    "card": r"thank[- ]?you|birthday|farewell|leaving|sympathy|anniversary|wedding|valentine(?:['’]?s)?|christmas|eid|get[- ]well",
    "script": r"movie|film|play|comedy|sketch|podcast|radio|tv|theatre|theater|sales|call|phone|voicemail|puppet|drama",
    "post": r"blog",
    "release": r"press",
    "tale": r".*",
}
#: A text or a reply to someone: "write a short text to her confirming Thursday", "draft a reply to my boss". What is
#: asked for is the words. The first was taken for a question about HAYAT's abilities ("I don't have a tool that sends
#: texts"), and "write a text to my landlord about the heating" for a message to send that said "about the heating"
#: (field exam and probe, 2026-12-21). "Write some text in Notepad" and "write a text file" are not this.
_TO_SOMEONE = re.compile(
    r"(?i)^(?:(?:her|him|them|my\s+\w+|[a-z]+)\s+)?(?:an?|the|one|another)\s+(?:[\w-]+[\s,]+){0,4}?"
    r"(?P<piece>text|sms|dm|reply|response|answer|e-?mail\s+reply)(?:\s+(?:message|back))?"
    r"(?:\s+(?:to|for|saying|confirming|asking|telling|thanking|about|that\s+(?:says|tells|asks)|inviting|letting|declining|accepting|"
    r"apologi[sz]ing|reminding)\b|[\s.?!]*$)")
_WRITES = re.compile(r"(?i)^(?:write|compose|draft|pen|craft|draw\s+up|put\s+together)$")
#: Verbs that only ever ask for words: "come up with a name", "make up a game for the car", "think of a gift".
_ONLY_WORDS = re.compile(r"(?i)^(?:make\s+up|come\s+up\s+with|think\s+(?:of|up)|dream\s+up)$")
#: Where it would go if it is not the chat: programs, services and the business tools' own objects. Those keep their routes.
_ELSEWHERE = re.compile(
    r"(?i)\b(?:whatsapp|telegram|slack|discord|teams|notion|excel|powerpoint|word|google\s+docs?|gmail|outlook|linkedin|"
    r"instagram|facebook|twitter|tweet|tiktok|youtube|bluesky|mastodon|threads|reddit|pinterest|spotify|calendar|"
    r"spreadsheets?|slides?|presentations?|website|web\s*page|app|database|repo(?:sitory)?|codebase|clipboard|screen|"
    r"leads?|prospects?|contacts?|customers?|clients?|invoices?|tasks?|to-?dos?|reminders?|invention|mp3|voice\s+note|"
    r"print(?:er)?)\b|[\\/]\w|\w\.(?:txt|md|docx?|pdf|csv|json|html?|py)\b"
    # "A caption for a sunset photo" is words; "a caption for this photo" needs the picture itself.
    r"|\b(?:this|that|these|those|the|my|attached|uploaded)\s+(?:image|picture|photo|screenshot|video|audio|recording|clip)s?\b")


def piece_wanted(text: str) -> str:
    """The piece of writing a request asks for ("poem", "workout plan"), or "" when it asks for something else."""
    return _read(text)[0]


def short_piece(text: str) -> bool:
    """Whether that piece has a natural length of its own (a couplet, a caption), however long answers are set to be."""
    return _read(text)[1] == "short"


def one_piece(text: str) -> bool:
    """Whether what is asked for is one thing, with nothing in it that a good one has to name (a story, a speech)."""
    return _read(text)[1] in {"short", "long"}


def _business_ideas(head: str, value: str) -> bool:
    """Whether the idea wanted is a business to start: those come from the ideas tool, with his skills and what they earn."""
    from app.tools.launch import idea_request

    return head == "idea" and idea_request(value) is not None


#: "A script for a YouTube video", "a title for my Instagram reel": the words for it are wanted, not the site.
_FOR_A_VIDEO = re.compile(r"(?i)\bfor\s+(?:an?|my|the|our|some)\s+(?:[\w-]+\s+){0,3}?(?:youtube|tiktok|instagram|facebook)\s+(?:video|short|reel|channel|clip)s?\b")


def _read(text: str) -> tuple[str, str]:
    value = re.sub(r"(?i)\bthank\s+you\b(?=\s+(?:note|card|letter|message|speech|poem|email))", "thank-you",
                   " ".join(str(text or "").split()))
    if not value or len(value) > 1200 or _ELSEWHERE.search(_FOR_A_VIDEO.sub(" ", value)):
        return "", ""
    rest = value[_LEAD.match(value).end():]
    verb = _VERB.match(rest)
    if verb is None:
        return "", ""
    wanted = rest[verb.end():]
    if _WRITES.match(" ".join(verb["verb"].split())) and (someone := _TO_SOMEONE.match(wanted)):
        return someone["piece"].lower(), "short"
    end = _ENDS.search(wanted)
    phrase = (wanted[:end.start()] if end else wanted).strip().lower().split()
    # "A short, menacing monologue": a comma between words that describe the thing does not end the phrase. Until
    # 2026-12-19 the phrase stopped at "a short", and the request went to the planner, which made an invoice quote for
    # a client called "Fantasy Novel - Villain Monologue" (the unfamiliar set's dev-s5). The comma is read through
    # only while what stands before it names no piece, so "a story, then save it" is still a story.
    for _ in range(3):
        if not (end and end[0] == "," and phrase and not _PIECE.match(phrase[-1].strip("'’*_"))
                and re.match(r",\s*[A-Za-z]", wanted[end.start():])):
            break
        wanted = wanted[:end.start()] + " " + wanted[end.end():].lstrip()
        end = _ENDS.search(wanted)
        phrase = (wanted[:end.start()] if end else wanted).strip().lower().split()
    # "A couple of jokes", "a list of names", "two sentences of praise": the thing is what comes after "of".
    while end and end[0].lower() == "of" and phrase and phrase[-1] in {
            "couple", "bunch", "few", "lot", "set", "series", "handful", "pair", "dozen", "list", "kind", "sort", "bit", "piece"}:
        wanted = wanted[end.end():].strip()
        end = _ENDS.search(wanted)
        phrase = (wanted[:end.start()] if end else wanted).strip().lower().split()
    if not phrase or len(phrase) > 7:
        return "", ""
    if end and re.match(r"(?i)\W*of\s+(?:[\w+#.-]+\s+)?(?:code|text|output|csv|json|data)\b", wanted[end.start():]):
        return "", ""                                 # "a line of Python code", "two lines of text in the header"
    head = phrase[-1].strip("'’*_")
    found = _PIECE.match(head)
    if found:
        # "Give me the names" and "tell me the title" ask for something that is already there.
        there = phrase[0] in {"the", "this", "that", "these", "those", "its"} and verb["verb"].lower().startswith(("give", "tell"))
        return ("", "") if there or _business_ideas(head, value) else (head, found.lastgroup or "")
    if head in _WITH_A_KIND and re.search(rf"(?i)(?:^|\s)(?:{_WITH_A_KIND[head]})\s+{head}$", " ".join(phrase)):
        return " ".join(phrase[-2:]), "long"
    if re.fullmatch(r"(?:script|program|programme)s?", head) and other_program(value):   # a workout program, the script of a video
        return " ".join(phrase[-2:]), "long"
    if (_ONLY_WORDS.match(" ".join(verb["verb"].split())) and phrase[0] not in {"the", "this", "that", "these", "those"}
            and not _business_ideas("idea", value)):
        return head, "about"
    return "", ""
