# Your own books, in everyday words

"Who owes me money?", "I spent 38.50 on printer ink yesterday", "How many hours did I work this week?": HAYAT keeps the hours,
invoices, payments and expenses of your business and answers from them at once, without a search and without guessing.

Added 23 December 2026, extended on 24 December. Code: [app/own_books.py](../app/own_books.py) (the sentences and the replies),
[app/own_documents.py](../app/own_documents.py) (invoices, quotes and reminders),
[app/books_reworded.py](../app/books_reworded.py) (your own way of saying it),
[app/books_advice.py](../app/books_advice.py) (your figures beside a question for advice),
[app/plan_in_words.py](../app/plan_in_words.py) (a business plan told in a sentence),
[app/rate_sums.py](../app/rate_sums.py) (money per hour, per month and hours per week),
[app/said_period.py](../app/said_period.py) (which days you mean), [app/tools/business.py](../app/tools/business.py) (the books).

## Why

HAYAT has kept business records for a while, but only a few fixed phrases reached them. "Which invoices are still unpaid?",
"How much have I spent this month?" and "Harbour Cafe has paid the invoice" didn't, and "How many hours did I work this week?"
was searched for on the web. An entry could not be taken back either.

## Ask

| You say | You get |
|---|---|
| Who owes me money? / Which invoices are still unpaid? | each open invoice with its client, amount and due date |
| How much have I spent this month? / What did I spend on software this year? | the sum and the expenses behind it |
| How much did I earn this year? / What's my profit this month? | money received, expenses, and what is left before tax |
| How many hours did I work this week? / … for Harbour Cafe? | the hours, what they are worth and what isn't invoiced yet |
| Who's my best client? / Show my clients | what each client was invoiced and still owes |
| How is my business doing? | the overview |
| What's left for Mrs Okafor to pay? | what is open on her invoices, and your hours for her that no invoice has yet |

"This week", "last month", "in March", "since Monday", "this year so far" and "between 3 and 14 November" are understood. "And last
month?" or "as a chart" goes on from the answer before. Any other question about the books goes the way of
[questions about a spreadsheet](table-questions.md): the brain writes one query, SQLite counts, code puts in the figures.

## Tell

| You say | What happens |
|---|---|
| Note an expense of 120 pounds for Adobe on 3 December | It is noted at once. |
| I spent 38.50 pounds on printer ink at Staples yesterday | HAYAT asks first: "Shall I note that in your books, under “office”?" |
| Log 2.5 hours for Harbour Cafe today on the menu design | Noted, with what the hours are worth at that client's rate. |
| Harbour Cafe has paid the invoice | The payment goes to the open invoice. With several open ones HAYAT asks which. |
| Add a client: Harbour Cafe, dana@harbour.example, 45 pounds an hour | Added, or updated when it exists. |
| My business is called Northlight Design, the address is … | Used on your quotes and invoices. |
| My rate is 30 pounds an hour | HAYAT asks whether to keep it as your usual rate. New clients get it unless you give them another. |
| Picked up a new client today, Mrs Okafor, okafor@garden.example | HAYAT asks whether to add her. |
| Mrs Okafor paid me 40 pounds (and there is no invoice yet) | HAYAT offers to write the invoice for your logged hours and to note the £40 on it. |
| it was 48.50 / it was 2 hours / oh, and the treats were actually 7.50 | The entry is corrected. |
| undo that | The entry you just made is taken out again. |

A private expense ("I spent 40 pounds on dinner yesterday") is only talk, and stays that.

**Nobody answers every question.** Go on telling, and HAYAT keeps a list of what you told and it hasn't noted: a new client, hours, a
purchase, a payment. One "yes" notes all of it, in the right order. Ask "how much have I spent this month?" before you said yes, and the
answer names what isn't noted yet.

**In your own words.** "Clay cost me 62.40 euros", "they transferred 100 yesterday", "give them a nudge about the money": there are a
hundred ways to say these things. When no rule of HAYAT's reads the sentence, the brain puts it into one that the rules know, in about two
seconds. Code then checks it: every amount, name, currency and day has to be one you said, "three times" is no three hours, and a sentence
that isn't sure is thrown away. Questions are answered at once. Whatever would change your books is asked first, with the figures in the
question. This works in English, and while you talk about your business or name one of your clients.

## Invoices, quotes and reminders

| You say | What happens |
|---|---|
| Create an invoice for Harbour Cafe for 6 hours at 45 pounds for logo design | The PDF is made, with its number, its lines and the day it is due. |
| Make a quote for Harbour Cafe for a website for 1200 pounds plus 20% VAT, valid for 2 weeks | The same for a quote. |
| Create an invoice for Harbour Cafe for the logged hours | Every hour that isn't billed yet, at that client's rate. |
| Create an invoice for Harbour Cafe | HAYAT asks what for: "6 hours of logo design" is enough when the client has a rate. |
| Harbour Cafe accepted the quote | HAYAT offers to turn it into an invoice. |
| Write a polite payment reminder to Harbour Cafe | A letter with the open invoice, its amount, the day it was due and the days since. Words like "firm" or "final" change its tone. |

These took 45 to 57 seconds before, because the brain read every tool first. Now they take under a second. The figures and dates in a
reminder are the recorded ones, and a client who owes nothing gets none. Nothing is sent: you check it and send it, or ask HAYAT to
email it, and it asks before it does. A sentence with more in it ("with a 50% deposit") still goes to the brain.

"Invoice them for that" after "I did 4 hours on their tiles today" means those hours, noted or only told.

## Rates and plans

| You say | You get |
|---|---|
| Is 45 pounds an hour enough if I want 2500 a month? | 55.6 hours you can bill each month, about 13 a week, and what other weeks would bring |
| What if I raise my prices by 10 percent? / and at 70? / and with 30 hours? | the same sum again with the new figure |
| How many hours would I need for 2000 a month at my rate? | the sum with your usual rate |
| My plan: price 450, 20 leads a month, 10 percent buy, 80 hours a month, 6 hours per sale | what an average month brings, what one sale leaves, and what is missing |
| I'd like to sell mugs at 24 euros, clay costs 5 euros per mug, 90 people a month, one in six buys. Would that work? | the same, for the thing you make |
| What if I charge 500? / What if I get 30 leads? | both plans side by side; the saved one stays as it is |
| Save it as my business plan | saved, and used by the [business simulation](business.md) |

These sums are done by code: the brain said 139 hours where 55.6 are right. As soon as tax, costs or a second rate comes in, the question
goes to the brain and its tools.

**Advice with your own figures.** Ask "should I raise my prices?" or "more mugs or more tile jobs?", and the brain is given what your
books and your plan hold: your clients and their rates, the month and the year, what is open, and what one sale leaves for an hour of
work. All of it stays on this computer.

## What to know

- **HAYAT knows what you tell it.** It can't see your bank account, and says so when you report a payment.
- Several currencies are never added up. Each has its own sum. If you haven't chosen a currency, an amount without one counts in the
  currency most of your books are in, and in empty books in the one you named last ("I walk dogs, 12 euros a walk"). The question shows it.
- When the brain says that it noted something and no entry was made, HAYAT takes that sentence out and tells you that nothing was noted.
- An hour logged before a client has a rate is worth nothing until you give one. Then it counts at that rate, if it isn't on
  an invoice yet.
- What is taken back is kept in a list of its own in the same file, so nothing is lost by mistake.
- "Profit" is money received minus expenses noted, before tax. It is no tax advice.
- Everything stays on this computer.

## Measured

The same questions, asked of the whole assistant with its real brain on empty books (24 December 2026). The time is that of all answers
together:

| List | HAYAT 1.5.2 | HAYAT 1.6.0 |
|---|---|---|
| a designer, 21 sentences | 414 s; expenses noted nowhere, "Which invoices are still unpaid?" searched for on the web | 26 s, all 21 right |
| a photo studio, 21 sentences | not asked; the first version of this round took 181 s with nine kinds of faults | 21 s, all 21 right |
| a gardener who leaves the questions unanswered at first, 10 sentences | not asked; 169 s and mostly chat on the first try | 16 s, all 10 right after what the first tries showed was mended |

Tests: [tests/test_own_books.py](../tests/test_own_books.py), [tests/test_own_documents.py](../tests/test_own_documents.py), [tests/test_said_period.py](../tests/test_said_period.py),
[tests/test_business_talk.py](../tests/test_business_talk.py), [tests/test_books_reworded.py](../tests/test_books_reworded.py), [tests/test_business.py](../tests/test_business.py).
