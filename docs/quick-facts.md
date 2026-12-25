# Quick facts

A question for one fact ("Who is the mayor of Lisbon?", "Who won Wimbledon this year?") gets one checked sentence with its
sources in about 7 to 10 seconds. The full research runs only when the quick look can't settle it.

Added 22 December 2026. Code: [app/research/quick_fact.py](../app/research/quick_fact.py).

## How it works

1. HAYAT decides that one fact is asked for. Lists, comparisons, opinions and "tell me about ..." take other ways.
2. It runs two searches at once, with today's date worked in: "this year" becomes 2026.
3. It reads up to six pages at once and keeps only the lines that speak of the question, including the row of a table with
   the year asked about. A page that takes longer than 8 seconds is left out.
4. The brain answers in one sentence with the numbers of the pages.
5. Code checks the sentence: its names and figures have to stand on the pages it cites, and be about the right year. When
   only one page has the fact, the answer says so.

Some facts are always looked up, not remembered:

- what changes: who holds an office, prices, results, central-bank rates
- what comes next, and the last of something that comes again: elections, Olympics, films
- what the law allows: speed limits, drink-driving limits, legal ages
- records of what people make: the tallest building, the longest tunnel, the richest person

A page can still call something "the next" after it is over. HAYAT compares the dates with today and asks again when the
answer lies in the past.

## Asking the same thing again

HAYAT keeps the answer. Asked again while it is still fresh, it answers from there, as a sentence and with the sources.

## How high a mountain is

"How high is Mount Rainier?" gives the surveyed height from Wikidata (4,389 m). The terrain model HAYAT uses for other
places averages over cells of about 30 m and reads summits too low.

## Settings

`research.quick_facts: false` in [config/settings.yaml](../config/settings.yaml) sends every question through the full
research. It also switches off the comparison of remembered accounts with pages ([facts from memory](facts-from-memory.md)).

## What it was measured on

| Questions, through the whole assistant in the Deep setting | Before | After |
| --- | --- | --- |
| 24 everyday questions of fact, used while the code was written | 16 right, median 27.6 s | 24 right, median 8.8 s |
| 24 further ones, asked once after that | not run | 21 right, median 9.2 s |
| 24 more, asked once after the next changes | not run | 21 right, median 8.2 s |

The causes of the misses have been fixed since. In the second set, "this year" was taken for the subject before it, a
central-bank rate was told from memory, and a governor-elect was called the governor. In the third, an expo that was over
was given as the next one, France's motorway limit was the one for rain, and an invented tunnel stood in a list beside
the right answer. A set that has been used for fixing can't measure the result, so the figures above are first runs.

Every question HAYAT put to its own brain also read the list of trusted certificates twice, which took 0.24 seconds each
time. It is read once now ([app/http_trust.py](../app/http_trust.py)).

## What it can not do

- Sites that refuse automatic readers, Wikipedia among them, are not read. HAYAT respects that.
- When the pages disagree, the full research takes over, which can take a minute or more.
