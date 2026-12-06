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
| "Remind me every day at 9 am to drink water", "remind me every hour to stretch" | A repeating reminder |

"At 7" without am or pm means the next 7 o'clock, whichever comes first; the reply says which ("7:00 PM"), so you
can correct it. "Remind me to call Ana" without a time is answered with "When should I remind you?", and a reply
such as "in 20 minutes" sets it.

## Working on them

"What timers are running?", "do I have any alarms?", "what reminders do I have?" list them with when each goes off.
"How long is left on the tea timer?" says the time left. "Stop the tea timer", "cancel my alarm", "cancel the
reminder about Ana" and "cancel all my reminders" cancel them; with nothing named, the soonest one is cancelled.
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

Code: [app/reminders.py](../app/reminders.py) (reading requests, the store, the waiting thread) and
[app/tools/reminders.py](../app/tools/reminders.py) (the tools). Tests:
[tests/test_reminders.py](../tests/test_reminders.py).
