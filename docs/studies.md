# What studies found

"Which studies show that taking notes by hand is better than typing?", "What does the research say about intermittent
fasting?" and "Is there any evidence that vitamin D prevents colds?" are answered from published studies, each named with
its authors, year and link, in about 13 to 20 seconds.

Added 23 December 2026. Code: [app/research/studies.py](../app/research/studies.py).

## Why

The first of these questions used to be answered from the brain's memory. It named one study under a title it doesn't
have, gave findings nobody could check, and left the best-known study out because it wasn't sure of it. The same question
now brings the 2021 replication that found no advantage, a meta-analysis that found a small one, and three more.

## How it works

1. HAYAT sees that studies are asked for. "Do some research on Rome", "find the papers in my Documents folder", "past
   papers for GCSE maths" and "is there evidence that King Arthur existed?" take other ways.
2. The brain writes three short searches, one of them the title of the best-known paper when it is sure of one.
3. All three go to [OpenAlex](https://openalex.org), an open catalogue of scholarly works (CC0, no key). For "latest" or
   "recent" research only the last three years are searched.
4. The brain picks up to five works that speak to the question: meta-analyses and reviews first, and also works that found
   the opposite. "Cite three papers" gives three.
5. It tells what they found from the summaries the authors published. Code checks every name, year and figure against those
   summaries, and that each study named is one that was read.

## What to know

- Only the summaries are read, not the full papers, and every answer says so.
- A work its journal has withdrawn is never used as evidence.
- "Reviewed by", "a meta-analysis" and "a preprint, not yet reviewed" say how much a study weighs. The brain is told to
  give reviews more weight; it doesn't grade the quality of a study.
- Without a key OpenAlex allows each network about 100 searches a day, enough for some 33 questions. After that, or when
  it can't be reached, the question goes to the ordinary web research.
- In private or local-only mode nothing is looked up. The answer then comes from memory and says so.
- "Deep research on …" still runs the long research over web pages.

## Measured

Ten questions on 23 December 2026: ten answered, all with works that exist, median 16.6 seconds. After the answers were
kept to about 150 words, six of them took 12.8 to 18.5 seconds.

Tests: [tests/test_studies.py](../tests/test_studies.py).
