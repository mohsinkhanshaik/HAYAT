# Court cases, studies and books in a reply

Asked for a source, a language model writes one of the right form whether or not it exists: "Giancanzi v. Borgata", "a
2016 study by Hartwell et al.". HAYAT leaves out the works its brain doesn't know.

Added 22 December 2026. Code: [app/cited_works.py](../app/cited_works.py).

## How it works

- HAYAT finds the court cases, studies and titles a finished reply names. Works you named, or that stand on a page it read
  for the answer, are left alone. A reply that names none, which is nearly all of them, costs no time.
- It asks the brain whether it knows each exact work, about a second for each. More than two are first asked about together.
- An unknown work leaves the reply, with the sentences that only speak of it and the points that stand under its name.
  Lists are renumbered. If the direct answer itself rests on an unknown work, it stays and says so.
- One closing line names what was left out and offers to search for real ones. If you asked for works and half or more of
  the ones the brain named are unknown, HAYAT searches straight away, unless it has to stay offline.

## What it was measured on

65 real and 65 invented works, asked about one at a time: 60 of the real ones were known and none of the invented ones.
Asked about together, only an answer above 90% counts; no invented work reached that in 260 answers.

## What it can not do

- It says whether the brain knows a work, not whether the work says what the reply claims. Read a case or a study before
  you rely on it.
- A real but little-known work can be left out; about 1 in 13 of the real ones above was.
