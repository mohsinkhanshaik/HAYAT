"""Does HAYAT find what it was told, when it is asked in other words, and does it leave its memory alone when it was not?

A store is filled with things an owner might have said and with hundreds of records that have nothing to do with them.
Each question asks for one of those things without its words ("Where did I leave my vehicle?" for "I park the car on
level 3 of the Elm Street garage"). Other questions ask for something nobody ever said: what is shown for them can only
mislead the reply. Everything here is invented; no owner's memory is read.

``measure(memory)`` returns how often the right record came first, was among those shown, and how many shown records had
nothing to do with the question.
"""
from __future__ import annotations

import random
import time
from typing import Any

#: (what was said, the question in other words)
CASES: tuple[tuple[str, str], ...] = (
    ("I park the car on level 3 of the Elm Street garage.", "Where did I leave my vehicle?"),
    ("We named the puppy Biscuit.", "What is our dog called?"),
    ("I'm learning Portuguese because we are moving to Lisbon in June.", "Which language am I studying, and what for?"),
    ("My knee operation was on 4 March and I can't run until September.", "When am I allowed to go jogging again?"),
    ("The landlord is Mr Ferreira and the rent is due on the 5th.", "Who owns the flat I live in?"),
    ("I always take the window seat on long flights.", "Where do I like to sit on a plane?"),
    ("Our wedding was on 12 October 2015.", "Which day is our anniversary?"),
    ("The blue folder in the hall cupboard holds the tax papers.", "Where are my fiscal documents?"),
    ("Amina, my sister, gets a rash from peanuts.", "Is there anything my sibling must not eat?"),
    ("My violin teacher charges 40 euros an hour.", "What do I pay for music lessons?"),
    ("I gave up coffee in January and drink rooibos now.", "What hot drink do I have in the morning these days?"),
    ("The boiler was serviced last on 3 November by Dieter.", "Who looked after the heating?"),
    ("I want to write a novel about a lighthouse keeper.", "What is the book I am planning about?"),
    ("Grandma's soup needs a pinch of nutmeg and no garlic.", "Which spice goes into the family broth?"),
    ("My first job was at a bakery in Ghent.", "Where did I start working when I was young?"),
    ("Tomas broke his arm skiing in Austria.", "How did my friend get hurt on holiday?"),
    ("The spare key is with Mrs Okafor on the second floor.", "Which neighbour can let me in when I am locked out?"),
    ("I am colour-blind for red and green.", "Is there something wrong with my eyesight?"),
    ("Our company switched from Slack to Teams in May.", "What do we chat with at the office now?"),
    ("The cat only eats the salmon food, never the chicken one.", "Which flavour should I buy for my pet?"),
    ("My flight to Osaka leaves from terminal 2.", "Where at the airport do I go for my trip to Japan?"),
    ("I still owe Rafael 60 dollars for the concert.", "Do I have any debts to friends?"),
    ("Physics was the subject I was worst at in school.", "What was I bad at as a pupil?"),
    ("The tent leaks at the front zip since last summer.", "What do I have to repair before we go camping?"),
    ("I run the farmers' market stall with my cousin Lena.", "Who do I sell vegetables with?"),
    ("My passport expires in February 2027.", "Until when is my travel document valid?"),
    ("The kids are at swimming club on Tuesdays and Thursdays.", "On which afternoons are my children busy with sport?"),
    ("I sleep badly when I eat after nine in the evening.", "What keeps me awake at night?"),
    ("The bank said the mortgage rate is fixed until 2031.", "How long will my home loan stay at the same interest?"),
    ("Hugo from accounting is leaving at the end of the month.", "Which colleague is going to quit?"),
)

#: The second half: run once before a change to recall and once after, not read in between.
SEALED: tuple[tuple[str, str], ...] = (
    ("The bike is chained behind the library.", "Where can I find my bicycle?"),
    ("My son is called Mateo and he is nine.", "How old is my child?"),
    ("I have been a nurse at Saint Vincent's for eleven years.", "What do I do for a living?"),
    ("Never call me before ten, I work nights.", "At what time may people ring me?"),
    ("The red wine stain on the sofa came from Paolo's party.", "How did the couch get dirty?"),
    ("I donated the old piano to the primary school.", "What happened to my keyboard instrument?"),
    ("My doctor told me to cut down on salt.", "What should I eat less of for my health?"),
    ("We are saving for a kitchen, 8,000 so far.", "What is the money in our savings account for?"),
    ("The gym contract runs until 30 June.", "When can I cancel my fitness membership?"),
    ("Ingrid and I met on a train to Hamburg.", "How did I get to know my wife?"),
    ("I am afraid of heights.", "Would a glass-floor viewing deck be a good idea for me?"),
    ("The printer only works with the USB cable, not over the air.", "How do I get a page onto paper at home?"),
    ("My brother-in-law runs a garage in Leeds.", "Who in the family could fix my engine?"),
    ("I collect stamps from islands.", "What is my hobby?"),
    ("We buried the time capsule under the apple tree.", "What did we hide in the garden, and where?"),
    ("Yasmin is vegetarian and her husband does not drink.", "What do I have to think of when I cook for our guests?"),
    ("The heating oil tank holds 2,000 litres.", "How much fuel fits in our cellar?"),
    ("I failed my driving test twice before I passed in 2009.", "Since when do I have a licence?"),
    ("The meeting with the architect moved to Friday at four.", "When do we talk about the plans for the house?"),
    ("My favourite film is Spirited Away.", "Which movie could we watch that I love?"),
)

#: Nobody ever said this. Whatever is shown for it is not an answer.
NEVER_SAID: tuple[str, ...] = (
    "What is my blood type?", "What did I name my boat?", "How tall is my daughter?", "Which school did my father go to?",
    "What was the name of my first teacher?", "When is my dentist appointment?", "What is my shoe size?", "Which team do I support?",
    "What did I get for my birthday?", "Who is my insurance with?", "What is the capital of Mongolia?", "How do I sort a list in Python?",
    "Write a short poem about autumn.", "Why is the sky blue?", "What is the boiling point of ethanol?", "Give me a tip for a job interview.",
    "How many people live in Canada?", "Explain photosynthesis to a child.", "What does the word ephemeral mean?", "Is a tomato a fruit?",
)

_PEOPLE = ("Marek", "Sofia", "Kenji", "Lucia", "Owen", "Priya", "Nils", "Zeynep", "Carlos", "Hana")
_THINGS = ("invoice", "website header", "inventory list", "newsletter", "quote for the fence", "backup script", "slide deck", "price table",
           "contact list", "landing page", "survey", "purchase order", "delivery note", "logo draft", "podcast notes", "photo album")
_DONE = ("Created the {thing} for {person} and saved it as {file}.", "Research task finished: compared three suppliers for the {thing}; {person} picked the second.",
         "Opened the {thing}, changed the date and sent it to {person}.", "The {thing} could not be saved: the disk was full. {person} was told.",
         "Meeting note: {person} wants the {thing} by the end of week {number}.", "Learned: a {thing} with fewer than {number} lines is read more often.",
         "Checked {number} links in the {thing}; two were broken and {person} fixed them.", "Summary of the call with {person}: the {thing} needs a new cover.",
         "Downloaded {number} pictures for the {thing}.", "Converted the {thing} to PDF for {person} ({number} pages).")


def filler(count: int, seed: int = 7) -> list[tuple[str, str]]:
    """(kind, text) of records that answer none of the questions."""
    rng = random.Random(seed)
    made = []
    for index in range(count):
        text = rng.choice(_DONE).format(thing=rng.choice(_THINGS), person=rng.choice(_PEOPLE), number=rng.randrange(2, 60),
                                        file=f"D:\\work\\{rng.choice(_THINGS).replace(' ', '_')}_{index}.xlsx")
        if rng.random() < 0.3:
            text += " " + " ".join(rng.choice(_DONE).format(thing=rng.choice(_THINGS), person=rng.choice(_PEOPLE), number=rng.randrange(2, 60),
                                                            file=f"part_{index}.txt") for _ in range(rng.randrange(2, 9)))
        made.append((rng.choice(("episodic", "episodic", "learning", "semantic")), text))
    return made


def fill(memory: Any, cases: tuple[tuple[str, str], ...], others: int = 600, seed: int = 7) -> dict[str, int]:
    """Store what was said, oldest first, with the unrelated records after it; returns the memory id of each statement."""
    ids = {said: int(memory.store_memory("semantic", said, 0.6, "user", None)) for said, _question in cases}
    for kind, text in filler(others, seed):
        memory.store_memory(kind, text, 0.7, "task", None)
    return ids


def measure(find: Any, ids: dict[str, int], cases: tuple[tuple[str, str], ...], never: tuple[str, ...] = NEVER_SAID, limit: int = 5) -> dict[str, Any]:
    """``find(question, limit)`` returns memories, best first."""
    first = shown = beside = 0
    missed, times, for_nothing = [], [], []
    for said, question in cases:
        started = time.perf_counter()
        found = [int(item["id"]) for item in find(question, limit)]
        times.append((time.perf_counter() - started) * 1000)
        first += bool(found) and found[0] == ids[said]
        shown += ids[said] in found
        beside += sum(one != ids[said] for one in found)
        if ids[said] not in found:
            missed.append(question)
    for question in never:
        for_nothing.append(len(find(question, limit)))
    times.sort()
    return {"questions": len(cases), "first": first, "shown": shown, "others_shown": round(beside / max(1, len(cases)), 2),
            "never_said": len(never), "shown_for_nothing": round(sum(for_nothing) / max(1, len(for_nothing)), 2),
            "left_alone": sum(count == 0 for count in for_nothing), "median_ms": round(times[len(times) // 2], 1) if times else 0.0,
            "missed": missed}
