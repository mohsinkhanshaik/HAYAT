# Timers, alarms and reminders

HAYAT keeps countdown timers, alarms and reminders, and says each one when it goes off: a message in the chat and
the terminal, spoken aloud at a pause when voice is on, and the window's alert sound. Ask in your own words; the
phrases below are examples, not commands.

## Setting them

| You say | What is set |
| --- | --- |
| "Start a timer for 3 minutes called tea" | A 3-minute countdown named tea |
| "Set a 10 minute timer", "timer for 90 seconds", "count down from 30 seconds" | A countdown |
| "Set an alarm for 7:30", "wake me up at 6am", "set an alarm for 6 tomorrow to go running" | An alarm at the next such time |
| "Set an alarm for 7 am every weekday" | An alarm that repeats Monday to Friday |
| "Remind me in 20 minutes to call Ana" | A reminder with your words |
| "Remind me to take my pills at 5pm", "remind me tomorrow at 9 to email the landlord" | A reminder at that time |
| "Remind me on 3 March at 5pm to pay the tax", "remind me about the dentist on 14 January at 9:30", "remind me on the 15th to send the invoice" | A reminder on that date |
| "Remind me the day before Diwali to buy sweets", "remind me two weeks before Easter to book the flights", "remind me on the first Monday of March to check the budget" | A reminder on the day that works out to |
| "Remind me in three days to water the plants", "remind me next Monday", "this evening", "at the end of the month" | A reminder then |
| "Remind me every day at 9 am to drink water", "remind me every hour to stretch" | A repeating reminder |
| "Remind me on Mondays and Thursdays at 6 to train", "every weekday at 8", "every day except Sunday at 7", "every other day", "every two weeks" | One that comes back on those days |
| "Remind me on the 1st of every month to pay the rent", "every last Friday of the month", "every 3 months", "every year on 3 March", "every Christmas" | One that comes back each month or year |
| "Remind me every day at 9 and 21 to take my pills" | Two reminders, one for each hour |
| "Remind me every 30 minutes until 5pm to drink water", "every hour from 9 to 5", "every day for the next two weeks", "every Friday until March", "every 10 minutes, 3 times" | One that ends by itself; the last one says that it was the last |

Hours can be said as people say them: "at half past seven", "at quarter to eight", "at seven in the evening", "at 11 at
night", "in a couple of hours".

"At 7" without am or pm means the next 7 o'clock, whichever comes first. On a day you name, and for a reminder that
repeats, an hour from 7 to 11 is the morning and one from 1 to 6 the afternoon ("on Friday at 5" is 5:00 PM); an alarm
on a named day is always the morning unless you say otherwise. With a day and no hour it is 9:00 AM ("in the evening"
6:00 PM, "tonight" 8:00 PM). The reply says the day and the hour, so you can correct it.

When something is missing or can be read two ways, HAYAT asks instead of guessing, and your answer sets it:

- "Remind me to call Ana" → "When should I remind you?" → "in 20 minutes", "5pm" or "every Friday at 5".
- "Remind me every month to pay the rent" → "On which day of the month?" → "on the 1st at 10".
- "Remind me on 03/04 to pay the tax" → "Do you mean 3 April 2027 or 4 March 2027?" → "April".
- "Set an alarm" → "What time should the alarm go off?" → "7:30".

A reminder that repeats goes on until you cancel it, or until the end you give. "Until Friday" includes Friday; "until
March" ends with February. An end that has already passed is asked about.

Only the day that belongs to the reminder is used: "remind me at 5pm to book the flight for 3 March" goes off at 5pm
today, and "remind me to finish the report by Friday" asks when. Hours are kept on the wall clock, so nine in the
morning is still nine after the clocks have changed. Dates of feasts are worked out as in
[dates, holidays, Sun and Moon](calendar-and-sky.md).

## Changing one that is set

Right after one was set, say only what should be different:

| You say | What happens |
| --- | --- |
| "Make it 10", "actually at 6", "no, Saturday", "in an hour" | It comes then instead; "10" said about 9 in the evening is 10 in the evening |
| "Push it back an hour", "30 minutes earlier", "postpone it by a day" | It moves by that much |
| "Make it every week", "on the 5th" (one that comes every month) | It keeps coming back, in the new way |
| "Make it 15 minutes", "add 5 minutes" (a timer) | The timer runs that long |
| "Cancel that", "never mind", "I don't need it any more" | It is cancelled |

At any other time name the one you mean: "move my dentist reminder to Friday at 3", "postpone the 7 am alarm by half an
hour", "add 5 minutes to the tea timer". A name can be its words, its hour, its day or how often it comes ("daily").
"Move it forward an hour" is asked about, because people mean both earlier and later by it.

## Listing and cancelling

"What timers are running?", "do I have any alarms?", "what reminders do I have?" list them with when each goes off.
"How long is left on the tea timer?" says the time left. "Stop the tea timer", "cancel my 7 am alarm", "cancel the
reminder about Ana" cancel that one; "cancel my reminders" cancels all of them and names them. When several fit
("cancel the water reminder", with "drink water" and "water the plants" set), nothing is cancelled and HAYAT asks which
one: "the second one", "the plants", "both" or "neither".
"Snooze" (or "snooze for 5 minutes") brings back the one that went off in the last 15 minutes, 9 minutes later.

## What to rely on

- They go off while HAYAT is running. One that comes due while HAYAT is closed is said as soon as HAYAT starts
  again, with the time it was due. They are kept in `data/memory/reminders.db`, so a restart loses nothing.
- A reminder says its words; it never runs them as a task. "Remind me to delete the old backups" reminds you, it
  deletes nothing.
- A client's billable work timer is a different thing: "start a work timer for Acme" and "stop my work timer" still
  go to the business tools.
- Setting and cancelling are local tools (`countdown_timer_start`, `countdown_timer_cancel`, `alarm_set`,
  `alarm_cancel`, `reminder_set`, `reminder_cancel`, `reminder_snooze`; `reminders_list` reads). They pass the same
  permission check as other local writes, so a web page or background work cannot set one.

Code: [app/reminders.py](../app/reminders.py) (reading requests, the store, the waiting thread),
[app/said_day.py](../app/said_day.py) and [app/said_hour.py](../app/said_hour.py) (the day and the hour a sentence
names), [app/repeats.py](../app/repeats.py) (how often one comes back),
[app/reminder_changes.py](../app/reminder_changes.py) (what is said about one that is set) and
[app/tools/reminders.py](../app/tools/reminders.py) (the tools and what is said about their work). Tests:
[tests/test_reminders.py](../tests/test_reminders.py),
[tests/test_reminder_days.py](../tests/test_reminder_days.py),
[tests/test_reminder_ends.py](../tests/test_reminder_ends.py) and
[tests/test_reminder_changes.py](../tests/test_reminder_changes.py).
