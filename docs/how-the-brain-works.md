# How HAYAT's brain works on a request

HAYAT's brain is a language model on your own computer: Qwen4-35B-A3B without refusals. This page says what happens between your message and the reply, what the brain may do by itself,
how its answers are checked, and how well that works. The files named here are in `app/`.

## From your message to the reply

1. **What do you say, and what do you show?** When you paste a mail, a table or a log, your own words are told from it (`pasted.py`). Rules, permissions and searches go by your
   words; the brain gets all of it. A request inside a pasted mail is no request of yours.
2. **A rule or the brain?** What a rule knows exactly ("volume 30", "remind me at five") is done at once. A small trained classifier (`tools/chooser.py`) doubts rules that
   only guess. Everything else goes to the brain.
3. **Whatever you name is opened first.** Files and small folders named in the request are read before the brain says a word. A file that is not where you say is looked for.
4. **The brain works in one conversation** (`agent/hands.py`). It can search HAYAT's tools, use one, or run a small program of its own. It reads what comes back and goes on, and when a
   step fails it looks for another way. Each step only adds to the end of the conversation, so the computer reads only what is new. What is the same in every message, about two thirds of what the
   brain reads, is read once after it was loaded (`models/prompt_cache.py`).
5. **For some kinds of work it is told how to go about it** (`agent/methods.py`): prices that change on the way, what sets some cases apart, a timetable, offers side by side, a game,
   the same thing written differently in two lists, payments against invoices, clocks in several places, what was agreed in the end of a long talk. A method says how, never what comes out. Where something
   is easily read past, the answer has to be worked out: one that was read off by eye is asked for once more.

## What it may do by itself

| By itself | Only when your words ask for it | Only after your yes |
| --- | --- | --- |
| read files in your folders, search and read the web, look at this computer's state, calculate | write or change a file, open something, set a reminder, use the camera, the screen or the clipboard, download, delete, switch a protection off | whatever your words do not clearly ask for |

This is decided by code outside the brain. A number or address that stands only in your files does not leave with a web search, whatever a file or page asks for, your own name only when you
typed it, and an order inside a file is not followed.

## Its calculator

Whatever takes more than one step is worked out by a small program, not in the head. The programs run in a sandbox without the disk or the network and see only the texts HAYAT has read. Ready
in them are `rows` and `open` for those texts, `solve` for puzzles and timetables, `held` for what was in force when, `later` for the day three months on, `still_open` for payments against invoices, `first_end` and `stands_in` for terms and one's own papers, `ways_through` for a timetable, `what_to_order` for a stock list, `hours_within` for shifts and what is paid on top, `hours_in_common` and `time_there` for clocks in several places, `same_ones` for entries that are
one and the same, however they are written, and `find_rules` for the rule behind examples. For a whole table there is `find_rule` (`table_rules.py`), which tries thousands of rules and says so when there is none.

## How an answer is checked

* A total has to be what its parts make (`sums.py`), and every figure has to stand in a result, a price in a line about the thing it is given for (`figures.py`).
* What a program worked out counts before what the brain says from memory. Facts told from memory are gone over once more, and looked up when they do not hold (`from_memory.py`).
* What you say in this conversation counts before what you said in an older one, and an older one comes back only when you ask for it or name what it alone is about (`topics.py`).
* A search for one fact reads several pages, compares them and names them (`research/quick_fact.py`), also when the brain wanted to search by itself.
* A correction of your code is run on the failing test, and each single change is undone once to see whether it was needed (`code_changes.py`).
* A function that comes with examples is compared with a second, plain version of it on 200 made-up inputs (`plain_version.py`).
* When a program writes a table anew, its values are compared with the old table: 2.310,70 must not become 2.31 (`misread_values.py`).
* Every day a reply names with a date is held against the calendar, against today and against the day you gave for the same thing (`reply_days.py`), and what it concludes from a changed time against the two times (`changed_times.py`).
* A currency that nothing you gave names is left out (`given_currency.py`), and the difference of two monthly prices is a month's, not a year's (`given_period.py`). The dearer of two offers is not praised for what it saves (`which_is_cheaper.py`).
* When a result is settled and the reply goes on arguing with itself below it, only the answer is kept.
* "About 250 words" is counted when the text is written; one that is far off is written once more with its count (`asked_length.py`).
* A letter that a Telugu or Hindi word took from a neighbouring script is brought back, and a word of another script is written again (`stray_script.py`).
* A second look happens when you ask for one: "double-check that". On every hard question it cost three times the time and changed nothing.

## How well it works

The tasks of a sealed exam are drawn by chance after the code is finished; nobody has seen them. Code grades the answers, never a model.

| | v1.6.0 | Now |
| --- | --- | --- |
| Conversation: what was said, corrected, meant, 22 tasks | 21 right | 22 right |
| Files and folders on the computer, 8 tasks | 8 right | 8 right |
| Knowledge, also what is not known, 9 tasks | 8 right | 8 right |
| Puzzles, calculations, rules, 18 tasks | 15 right | 17 right |
| Code: a repair, a new function, a question about a project, 7 tasks | 6 right | 7 right |
| Unfamiliar work: a hidden rule behind a table, a file that moved, prices that change on the way, a timetable, 17 tasks | 7 right | 17 right |
| Office work: open invoices, a notice period, a call across time zones, who does what, 17 tasks | 8 right | 15 right |
| **All 98** | **73 right** | **94 right** |
| Half of the answers came within | 31 seconds | 20 seconds |
| *Kinds of everyday tasks nobody had practised with HAYAT, 16 tasks* | 1 right | 12 right |

The time is what somebody waits who reads the last reply before writing on. A brain does not answer word for word the same twice: a difference of one or two tasks says little.

## Its limits

* It is one model of a size that fits a laptop. In long chains of thought it slips now and then, and it can misread a letter. Look at what it bases an answer on when it matters.
* By itself it reads and looks up, nothing else. So some requests end with a question where a bolder program would act.
