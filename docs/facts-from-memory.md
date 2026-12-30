# Facts told from memory

A language model writes a wrong year, name or side detail in the same voice as a right one. HAYAT therefore goes over a
reply it told from memory once more before you see it, and takes what it isn't sure of to the web.

Added 22 December 2026. Code: [app/from_memory.py](../app/from_memory.py),
[app/research/details.py](../app/research/details.py) and [app/assistant.py](../app/assistant.py).

## What happens to a reply

1. **HAYAT picks out the statements.** Sentences that state a name, a figure or a date count, unless you said it
   yourself or HAYAT read it for this answer. A figure that follows from yours by one or two steps of arithmetic ("$2.13
   per GB", from your $10.65 for 5 GB) counts as said by you, and one that a program printed for this answer is a result
   and no memory. Talk, code, advice, stories and answers from tools, files or pages are left alone and cost no time.
   What you say beside the question ("If you're not sure, say so", "Answer in one word") does not switch the check off.
2. **The brain is asked about its own sentences.** One short question asks whether every name, number, date and place in
   each of them is right. HAYAT uses how likely the brain finds "true", not only what it answers. This takes 1 to 2 seconds.
3. **What follows depends on your question:**

| You asked for | What HAYAT does when it isn't sure |
| --- | --- |
| Anything, with a word for "don't know" ("If you are not sure, answer UNKNOWN") | It says that word, without a guess and without a search. |
| One fact ("Who won the FA Cup in 1966?") | It looks the question up instead ([quick facts](quick-facts.md)). A doubtful side detail beside a sure answer is left out. |
| An account ("Tell me about Gotland") | It compares the opening and the least sure sentences with three or four pages, corrects them and names the sources. |
| Either, offline or in private mode | It leaves the doubtful detail out. When the answer itself is in doubt, it says so and asks you to check it. |

## How an account is put right

The brain writes each of these sentences again as the pages have it, with the numbers of the pages. It sees the rest of
the reply, so that nothing is told twice. Sentences it is at least 95% sure of are left as they are. Three checks follow:

- **Code** checks that every name and figure of a new sentence stands on the pages it cites. "Kodeš" and "Kodes" count as
  the same name.
- **The brain** checks that a detail wasn't moved from one thing to another. All words of "The Bartered Bride, a success
  at its premiere in 1866" stood on the page, but about a different opera.
- **Code** drops a new sentence that repeats what another sentence of the reply already tells.

A sentence that fails is written once more, and dropped if it fails again. A sentence no page mentions stays only if the
brain is at least 80% sure of it.

## How careful it is

The **Speed** button next to the message box decides how often an account is compared:

| Speed | Compared with pages |
| --- | --- |
| Fast, and spoken replies | only when HAYAT doubts the whole account |
| Auto, Medium | when it is less than 60% sure of a sentence |
| Deep | when it is less than 90% sure of a sentence |

`research.quick_facts: false` in [config/settings.yaml](../config/settings.yaml) switches the comparison off; the brain
still goes over its own sentences. A comparison takes 8 to 18 seconds, most of them about 10.

## What it was measured on

- **39 sentences marked by hand (19 false, 20 true).** With the question that is used now, 13 of the 19 false sentences
  and 2 of the 20 true ones came below 30%.
- **52 questions of fact through the whole assistant.** 49 were right before and 50 after. Both misses have been fixed since.
- **16 "Tell me about ..." questions, before and after.** About 10 false sentences before, 8 with the brain's own check
  alone, 1 with the comparison.
- **16 further questions the code had not been tried on.** 14 accounts had no false statement. Median 15 seconds in the
  Deep setting.
- **8 more, asked once after the last changes.** 7 accounts had no false statement. Median 20 seconds in the Deep setting.
  The eighth took a wrong month from a page that contradicts itself.
- **Details moved to the wrong thing: 21 such sentences and 36 right ones.** The brain's check rejects 19 of the 21, and
  2 of the 36 right ones.

These are small sets, checked by hand while the code was written. They show that the check helps, not how often HAYAT is
right in general.

## No empty promises

"Let me pull out the monthly totals. Give me one moment." ends a reply, and then nothing happens: a tool or a search runs
before a reply or not at all. A reply that ends like that is asked for once more, with the promise named. When the brain
promises again, the promise is cut off, and what is left is shown. Code:
[app/empty_promise.py](../app/empty_promise.py).

## What leaves this computer

Only the subject you asked about, and the subject with a few words of the sentences in doubt, go to the search service.
The pages found are read as in any other search ([privacy](privacy.md)).

## What it can not do

- It can't find a false sentence the brain is sure of. "Lake Baikal rarely freezes completely" was rated 87% to 96% sure.
- It doesn't check opinions, advice or explanations.
- It works with the local brain, which tells how likely each word was. With another provider only its yes or no counts.
