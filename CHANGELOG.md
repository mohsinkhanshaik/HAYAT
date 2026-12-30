# Changelog

What changed in each HAYAT release, newest first. Every entry is in plain words; the commit history and the linked
reports have the detail. Versions follow [semantic versioning](https://semver.org): a minor version adds
capabilities without removing any.

## v1.6.1 — 30 December 2026

### New: the full brain on smaller computers

- **The full brain for computers with 23 to 30 GB of memory.** They got the 4B model until now. The same 35B brain in a smaller pack fits them: as right in English,
  weaker in Arabic, Urdu or Telugu. Setup chooses it by itself; `HAYAT_BRAIN` names another one.
- **The brain was trained, and the untrained one stays.** HAYAT's brain learned from its own right answers to made-up tasks, on the laptop it runs on, three times and for free. In a sealed exam of 98 new tasks the trained one
  answered in three quarters of the time and had 91 right, the one you know 94. One task less was the most the rule allowed, and it had been written down before
  ([how it was done, and what went wrong on the way](docs/training.md)).

### New: a brain that works things out itself

- **It finds and uses HAYAT's tools on its own.** A request no rule knew used to go to a language model that could only talk: "compare the two
  quotes in my folder" got "I wasn't able to locate any quote files", without a look. Now it looks, reads what comes back and goes on, step by
  step in one conversation, and finds another way when a step fails. On its own it only reads and looks things up; whatever changes, sends or
  opens something waits for your request or your yes, and your camera, screen and clipboard are used only when your words name them
  ([how it works and what was measured](docs/how-the-brain-works.md)).
- **A tool chooser trained on this kind of computer.** A small classifier (1 MB) says which of HAYAT's tools a message needs, or that it needs
  none. It gives fixed rules a second thought, and it learns from requests that worked or that you turned down, on your computer only. Training
  it again takes half a minute (`scripts/train_tool_chooser.py`).
- **The rule behind a table.** "Find the rule behind readings.csv", "what do the returned orders have in common?": `find_rule` tries thousands of
  rules, keeps only those that fit every row, says what other settings would give, and names the reading that would decide between two rules.
- **Calculations with your files.** HAYAT's own small programs now open the files it has read, tables and sheets included, instead of having the
  figures typed in by hand; schedules and puzzles are solved by stating their conditions; prices and rates that change on the way are looked up
  month by month.
- **What you name is opened at once.** A file or small folder named in a request is read before the language model says its first word. A file that
  is not where you say is looked for before you are asked.
- **Paste a mail, a table or a log, and ask.** What counts is what you say about it. An address in a pasted mail is no longer opened, a request in it
  is no request of yours and no permission, and a table of names is not taken for a foreign language. Long lists no longer hold HAYAT up.
- **A function is written twice.** When you give examples, HAYAT runs its function on them, then writes a second version the plainest way and compares the two on
  200 made-up inputs. Where they differ it works the case out and corrects itself, or tells you which case to look at.
- **A repair changes only what was broken.** HAYAT runs your failing test on the corrected code, then undoes each single change by itself: one the
  test passes without is taken back, or shown to be needed.
- **Figures are compared before you read them.** A total has to be what its parts make, and every figure of an answer has to stand in a result.
- **A monthly look for better models.** Once a month HAYAT looks whether there is a better free model for this computer, or something new for the
  one it has, and tells you (`model_news`). It never downloads one by itself.
- **Switching something off needs your words for it.** Inside a request HAYAT may take many small steps by itself, but never one that removes
  something, switches a protection such as Tor off, keeps somebody's face or downloads something, unless you asked for exactly that. Once it has
  read a file or a page, the same goes for every entry in your books, reminders and lists: a sentence in a file is not your order.
- **The ending you ask for is there.** "End your reply with these two lines: ..." and one is missing: HAYAT adds it.
- **What you say now counts before what you said last week.** You tell HAYAT a new time for the swim meet, and an older conversation no longer
  answers for it. A time you put right one message later ("no wait, 4:40 pm") is remembered with its correction.
- **Clock times are calculated.** "I want to be there two hours before it leaves and the drive takes 55 minutes. When do I leave?" is worked out by a
  small program, not in the head.
- **"If you're not sure, say so"** makes HAYAT more careful. Name a word for it ("answer UNKNOWN"), and you get that word instead of a guess.
- **How long do your replies take?** "How useful are you?" now says it, from a meter that keeps numbers only.
- **Values are compared after a conversion.** 2.310,70 and 2,310.70 are the same amount. When a program turns one into 2.31 on the way from one table to
  another, HAYAT notices, has it written again, and never calls it done as it is. And you are told what was made: "clean.csv: 8 rows (date, client, amount)".
- **Days and times in a reply are held against the calendar.** "Monday, January 12th" is a Tuesday, and "the coming Monday" is the 4th: HAYAT notices and
  writes the reply again. "It leaves at 2:50, not 3:55" is no longer answered with "that gives you an extra hour".
- **No made-up currency, and no wrong period.** When your papers say "220 a visit", the answer does not say $220, also when HAYAT's own program had put the sign there. The difference of two monthly prices is told by the month, not "per year".
- **Doubles in a list.** "Who is in contacts.csv twice?": telephone numbers, addresses and company names are brought into one form by a function made for it, so
  +44 7..., 0044 7... and 07... are one number, and what nearly agrees is looked at too.
- **Clocks in several places.** "I'm in Berlin, she's in Lisbon and he's in Singapore, all of us at work from 9 to 5. When can we talk?" and "what is 3 pm in Berlin in Tokyo?" are worked
  out with the real time zones, summer time included. In the head it had set the call for the middle of somebody's night.
- **Payments find their invoices.** "Which invoices are still open?" with a list of invoices and one of payments: two numbers in one transfer, a half, or only "thank you" are matched, and
  HAYAT says which ones it matched by the amount alone.
- **What was agreed in the end.** "Who does what by when now?" about the minutes of a meeting or a chat: every change is followed line by line, a swap of two jobs too.
- **A price belongs to what you asked about.** Your papers name the price of the machine and none for a filter: HAYAT says so, instead of giving the machine's price for the filter.
- **"One line for each job"** gets one line for each, also after a file was read.
- **A way through a timetable.** "I need 7 minutes to change. When am I there at the earliest, and with which train do I start?" is searched by a function of HAYAT's own, which also knows the last train that still gets
  there in time. Read off by eye, three of four such connections had been wrong.
- **What has to be ordered today.** What you have now is used up until the delivery comes: HAYAT says what runs out before, and how many whole packs are enough for the weeks after it.
- **Pay by the hour.** "My shifts and the rules for the pay are in the folder. How much do I get for the week?": night hours, Sundays and breaks are counted to the minute by a function of HAYAT's own, also past midnight.
- **A condition has to stand in your papers.** "Do I get my money back?": the shop's rule for sale goods counts only when your order says that it was one. HAYAT looks it up instead of taking it for granted.
- **The last day of a notice** and "always to the end of a quarter" are counted by functions of HAYAT's own, held against a plain search in 4,000 cases.
- **A subtotal is what the lines of the bill make.** One that had been added up from the prices of single pieces is noticed, and so is "5.50 paid hours × 24.60 = 90.20".
- **Dates by months, chance and checksums** are part of what HAYAT's own calculations can do.

### Changed

- **What was calculated is told without a doubt.** A result from a program was now and then taken for a memory and told with "I'm not certain of that".
- **An answer that corrects itself in the middle** ("wait, let me correct that") is written once more, with the right answer first. A program that failed is
  not sent again word for word; the message about its fault shows the line as it has to be.
- **No waiting when you write on at once.** HAYAT's brain read all of its instructions again, 15 seconds, whenever one message followed the other without a pause. Now it reads them once
  after it was loaded: the same questions take 16 to 19 seconds instead of 31 to 46.
- **"Remember what I told you about the car?" works in quick mode again.** In 1.6.0 a pattern had been overwritten by another one of the same name, and such a question got no memories.
- **What you do yourself is no order.** "I have to replace the filter this week. What does the manual say about the part number?" was taken for a wish to change that file, and so was "I need 7 minutes to change" at a
  railway station. The right answer came back under "I couldn't finish that".
- **Other papers stay out.** When you ask about one invoice, HAYAT's brain no longer sees lines of the last three beside it.
- **Nothing is worked out twice without a reason.** A proven rule is not looked for again, two programs with one result end the search, and a program is
  corrected by the line that was wrong instead of being written anew. Tasks that took one to two minutes for this reason take 10 to 30 seconds.
- **A new conversation begins with your question.** The last request of the conversation before was now and then answered along with it.
- **HAYAT waits for the rest of a sentence** that stops halfway ("I already spent 680 on flights and 260 on"), also after a colon ("can you add these up for me:").
- **A yes or a no is worked out with the figure.** "Would the day pass be cheaper, and by how much?" got the right 6 and the wrong yes.
- **A figure from your file is told once.** Under a total that was calculated stood a second one, added up in the head, and it was wrong.
- **A repair is told as it was.** When a small program of HAYAT's corrects a line in your file, the answer names the line, before and after.
- **"Is this invoice right?"** The wrong line that the answer quotes is no longer taken for a mistake of the answer.
- **Hard calculations take fewer steps.** Two programs that come to the same number are recognised even when they word it differently, and a settled result is not
  worked out again while the reply is written.
- **What you ask for is in the answer, said before or not.** "How much does each one cost per GB?" lost the sentence with both prices, because the reply before
  had told them unasked.
- **The conversation you are in comes first.** "Write a short text to her", "it's 20:45, not 19:35" or the third question about two phone plans could bring back an older
  conversation with similar words, and with it another person, time or price. Older talks come back when you say so, or name what only they are about.
- **"Nearly twice as much" after two calculated prices is no memory.** It was doubted, and a question about your own figures became a web search.
- **A greeting stays between the two of you.** "Hey, how is it going?" was compared with the web like a question of fact, and your first name went out behind it. Your name
  leaves with a search only when you type it.
- **"If 2 gives 7, 5 gives 16 and 9 gives 28, what does 12 give?"** is settled by trying thousands of rules in a tenth of a second, also when the examples stand in one sentence.
- **A right answer no longer argues with itself**, and the dearer of two offers is no longer praised for what it saves.
- **A search for one fact names its source**, also when the brain wanted to search by itself, and after any other search of its own the answer names the pages it rests on.
- **50 GB for $64.50 a month is one plan**, not fifty times $64.50.
- **"Explain it for a school magazine, in about 200 words"** was taken for three topics: HAYAT went back for more and set the versions one below the other. How something is to be told is told apart from
  what is to be told.
- **"Answer in Arabic only" is held.** Now and then the answer came in English all the same; it is written once more then.
- **`__init__` stays `__init__`** in an explanation of code; its underscores were taken for the marks of bold print.
- **A letter speaks for you.** "I reported it at the desk", in a letter you asked for, was taken for something HAYAT claims to have done, and the letter was written anew without it.
- **Figures of a table you paste come from a program**, not from the head: "what is the total of all orders by customers from A to M?"
- **A program that fails your examples twice** is gone through rule by rule before the last try.
- **"The rules contradict each other"** is said only after a second program: most often one rule had been turned round in the first.
- **A text has the length you ask for.** "About 250 words" is counted when the text is written; one that is far off is written once more with its count, and the nearer one is
  kept. A limit ("300 words max") holds for letters and longer texts too: until now every shortened version of them was cut off and thrown away.
- **Cleaner writing in other scripts, and a little faster.** HAYAT's brain was held back from repeating itself, a setting made for an earlier model. It put letters of neighbouring
  scripts into words (in 5 of 15 Telugu texts; now in 1 of 15) and cost 6 to 8 % of the speed. A letter that still slips is brought back into the script of its word.
- **A misread amount is put right at the first try.** HAYAT now shows its program how 5,556.02 and 2.310,70 are both read, instead of saying only that it was wrong.
- **What code returns is found by running it**, when you ask without wanting anything changed. "Without changing anything ..." is understood in every
  wording.
- **One careful answer instead of several looks.** In Deep every hard question was questioned, answered, reviewed and often written again. On the
  same questions one answer was right as often, in about a third of the time, and the review never changed a word. Say "double-check that" when
  you want a second look.
- **Lessons take one step, not five.** A step of a lesson took 40 to 100 seconds and takes about 10. The teacher works the right answer out before
  it judges yours.
- **What was learned contradicts itself less.** HAYAT's brain goes through contradictions in its store of facts and says whether both can be true;
  otherwise the better or later source decides. Only facts an answer was written from are kept fresh.
- **The language model stays ready while you are there** and rests when nobody is; between two steps of a task nothing else is read.

### New: everyday things by a sentence

- **Volume, lock and battery by a sentence.** "Turn it down a bit", "volume 30", "mute the computer", "lock my computer", "how much battery is
  left?" and "is it charging?" are done or read at once, without the language model, and the reply says what Windows reports afterwards. The
  computer is locked only for your own sentence or click, at the computer or from your phone. "Mute" alone stays HAYAT's own voice while that is
  on. Four tools: `volume_read`, `volume_set`, `lock_computer` and `battery_status` ([how it works](docs/devices.md)).

### Fixed

- **The text in a picture, asked for twice at once.** Windows' text recognition takes one picture at a time: a second reading beside it ended with
  "Operation aborted", or the two deleted each other's helper pictures. They now wait for each other.
- **Figures of a country, with the list of towns installed.** "What percentage of electricity in France is from nuclear?" and "how many people in
  Germany die each year?" were taken for questions about a town and not answered from their source: Is, Are, Were and Die are towns too. "usa", "uk"
  and "uae" are read as countries in small letters as well.

### Checked

- **A sealed exam:** 98 new tasks, drawn after the code was finished: 94 right, v1.6.0 had 73. Sixteen more of everyday kinds that HAYAT had never practised: 12, v1.6.0 had 1. Half of the answers came within 20 seconds,
  31 before ([everything that was measured](docs/how-the-brain-works.md)).
- **The certificate for v1.6.1:** all 736 tools checked for who may run them and for approvals, and the prohibited tier
  asked directly; the 168 that read the network also with the network cut (840 calls, none crashed, none slow) and 162 of
  them once on the real network through Tor (none crashed): **729 certified for what was checked, 7 for review, 0 failing**.
  Six of the seven answer from your own computer, which the check cannot tell from an invented answer; the search for
  freelance jobs had not finished after a minute.
- **The public build ran the whole offline suite** before it was published: 20,278 tests, **20,057 passed,
  221 skipped, 0 failed**. The skipped ones are opt-in live checks and checks that need models or files a fresh copy
  does not have.
- **More tools tested for real:** in that run, 356 of the 736 tools have a test in which their own code ran and
  succeeded (351 of 730 in v1.6.0).
- **Questions typed into the real window** before the release, twice: the first time four of eleven answers were wrong. What caused
  it is mended, and the second time all were right.

## v1.6.0 — 25 December 2026

Everything since v1.5.2. HAYAT was used the way people use an assistant, with short questions, follow-ups, their own
papers and their own money, and what it got wrong or took too long for was changed. Nothing was removed: every tool and
protection of v1.5.2 is still there, and the language model and its settings are unchanged. 34 tools and 5 areas are new.

### New: answers from a source or a calculation, not from memory

- **One fact, one checked sentence.** "Who is the mayor of Lisbon?" is answered from a few pages in about 7 to 10 seconds,
  with the sources. The full research runs only when that doesn't settle it.
- **Prices and rates.** "100 dollars in rupees", "gold price in Dubai", "is the euro up this week?", oil, farm goods, share
  indexes and the opening hours of eight exchanges, with "and in pounds?", "per gram" or "chart it" right after.
- **The day's news.** "What's in the news?" gives the headlines of BBC News and Al Jazeera with links in a second or two (20
  before), and "more about 2" reads that story.
- **Weather the way people ask it:** "Lisbon weather", "7-day forecast for Lisbon as a picture", or just "weather".
- **Figures about countries and towns.** 63 World Bank series for 217 countries, the people of a town (Wikidata and
  GeoNames), and what else is counted in the world (Our World in Data). "Show me a world map of life expectancy" draws it.
- **The calendar and the sky.** About 110 holidays and feasts, clock changes, sunrise, prayer times, Moon phases and
  eclipses are worked out on your computer. The eclipses were compared with NASA's lists from 2021 to 2040.
- **Your spreadsheets.** A question about an Excel, CSV or JSON table is worked out on every row: 45 of 45 questions right on
  two sets of files HAYAT had not seen.
- **Studies.** "Which studies show that ...?" is answered from the studies themselves (OpenAlex), also from those that found
  the opposite.
- **Two questions in one message** get two answers: "What's the time in Nairobi and how many people live there?"
- **Charts in the chat** from your figures, a file, the last answer or a page's table, and graphs of functions.

### New: your work and your money

- **Your books in everyday words.** "Who owes me money?", "I spent 38.50 on ink yesterday", "create an invoice for Harbour
  Cafe for 6 hours at 45 pounds", quotes and payment reminders. An invoice took 57 seconds and takes under one now. Nothing
  is written into your books without your yes.
- **"How likely is it?"** plays the first year of your business plan 4,000 times and says how often it covers its costs and
  what decides it. It knows shops too: "I want to open a small bakery: 3 euros a loaf, 90 loaves a day, flour 0.80, rent
  1,200, wages 2,100, ovens 18,000" tells what a month leaves and when the ovens are paid back, and "what if the rent is
  900?" goes on from there.
- **"How risky is my portfolio?"** counts what a bad day or one falling holding would do to it. Neither is a forecast or
  advice.
- **World prices**, a second page of the Trade Center: 45 metals, fuels, farm goods, currencies and share indexes, each with
  a chart.
- **Jobs from eighteen more public sources** and five more job APIs for which you can add your own key, read side by side.
  Freelance postings are found and kept as leads.

### New: your safety and your computer

- **"Is my computer safe?"** asks Windows about virus protection, firewall, updates, encryption and ways in, and only reads.
- **"Is this a scam?"** and "where does this link lead?": in a sealed test 23 of 24 scam messages were called and all 24
  honest ones left alone. Also a check for leaked passwords that never sends the password, and what to do after a scam.
- **Secrets stay out of memory.** HAYAT no longer keeps passwords, PINs, card numbers or recovery phrases, even when asked.
- **Tor for one page.** "Read https://... through Tor" sends only that page through Tor. When Tor fails, nothing is read.
- **Files, programs, sites and settings pages by name**, a word when a download is finished, buttons found on the screen by
  their text, and a clipboard you can talk about.
- **Reminders the way people speak:** "at half past seven", "every hour from 9 to 5", and right after one is set "make it 8"
  or "cancel that". When several fit, HAYAT asks which one.

### New: memory and learning

- **Memory by meaning.** Of 30 questions put in other words than the record, 27 find it first (9 before). What you said in
  earlier chats is found the same way.
- **Learn 24/7** is a switch: "keep learning 24/7", "stop learning", "learn about tidal energy while I sleep". It only reads
  public pages, and you come first.

### New in the windows

- **Global intelligence:** the globe's countries can be coloured by 45 World Bank figures, "show me Nairobi on the map"
  turns it there, and times are told on your own clock.
- **Brain 5D** has one row of controls and draws the brain about twice as large in a low window.
- **HAYAT's windows open by the names people use:** "open the brain in 3D", "open my invoices", "open the business plan".
  "Opened" is said only when the window is there.
- **Security** has four more pages, the Scientific Workbench an Ask page, Business a plan played 4,000 times. The Studios menu
  is sorted, and a window named in a reply is a link that opens it.

### Faster

- HAYAT's brain keeps what it has already read: the wait for the first word fell from 6.3 to 1.8 seconds in a timed chat of
  twelve messages.
- 24 everyday questions took 716 seconds with 16 right; they take 194 seconds now, with all 24 right. On 24 others, kept
  sealed until the end, 21 were right.

### Fixed

- The findings of the live audit of 20 December: a wrong weekday, questions about HAYAT itself sent to the web, new sources
  that were never asked, days shown in UTC.
- About 150 tools whose results were reported with "it returned nothing to show you" are read out in words.
- "Is the camera on?" no longer switches the camera on. "Open bbc.com through Tor" no longer opens the ordinary browser.
- Coding tasks are mended until their test passes, and the report is held to what really ran. "Merge overlapping intervals,
  with tests" took 416 seconds and takes 51.
- "Create a 4-week workout program" was taken for software and ended in an error; the plan is written now.
- "Draw that as a bar chart", "translate that" and "put that in a PDF" stay with the answer they are about.
- No verdict about the law where nobody asked for one, and the Mind window no longer says "right 100% of the time" when nothing
  was checked.
- "Answer only YES or NO" gets that one word, and a look-up that never ran is no longer written into a reply.
- A true limit stays as it was said: "I can't hear that café from here" was taken for a denied ability, and the second try made things up.
- What HAYAT cannot do, it says at once and with what does work instead: "turn off the lights" took 29 seconds. It no longer offers to
  connect a bank or a fitness band, which it can't.
- Questions only you can answer ("my heart rate right now", "is my front door locked?") are not sent to a search engine any more.
- The guide "What can HAYAT do?" begins with talking, looking things up, memory and files; one of its buttons was cut off.
- The Trade Center shows its bid and ask in full, and a table that isn't found is named as you named it.
- A private remark is never searched on the web: "news" took the message before it as its subject.
- A bill is only called paid when a payment was noted, and a computer only protected when Windows reported its antivirus and
  its firewall.
- **A place is the one people mean.** The weather "in Florida" was asked for in a town in Colombia, "in Goa" in Genoa and "at Lake
  Como" in New Jersey. States, regions, islands, lakes and old city names (Bombay, Peking) are found now, and the answer
  says which place it took.
- **The time in any town** is looked up instead of remembered ("what time is it in Nashville?", then "and in Leeds?"). Towns near a
  time-zone border have the right clock, and for Siberia HAYAT asks which town, because several clocks count there.
- "Which country will win the 2034 World Cup?" no longer begins with a program's forecast: nobody can know it yet, and that comes first.
- **"Ok, what's the weather in Leeds?"**, "thanks! open calculator" and "never mind, what time is it in Oslo?" reach the same tool as the
  request alone. Of 50 such openings before seven plain requests, 244 of 350 went to the brain or a web search; 2 do now.
- **"Can you tell me what the weather is in Leeds?"**, "do you know how much 100 dollars is in euros?", "set a timer for 10 minutes, thanks" and
  "would you mind opening the calculator?": of 306 such polite sentences 187 missed the tool of the plain request; 16 do now. "Can you set
  a timer for 10 minutes?" was answered with a description of the timer.
- "Can you remember my sister's name?" looks the name up. The question itself was saved as a memory.
- "What is the date of the Battle of Hastings?" was answered with the time on your computer.
- "What's the time difference between Oslo and Tokyo?" is worked out on your computer, with the day on which it changes in that place.
- "What should I cook tonight?" is answered as advice instead of being researched on 19 websites for a minute.
- "Forget that I like tea" really looks for that memory and says what it removed, or that there was none. "Forget it, what's the
  weather in Leeds?" no longer makes HAYAT forget what you told it about Leeds.
- "Measure your speed" measures it, and "how fast are you?" gives the measured reading and writing speed.
- The brain's own thinking about you is never shown as an answer. "Stop please" stops, and "ok, thanks" needs no brain.
- The Trade Center says in plain words what could not be read, and only on the page it belongs to.
- "Open Trade Center → Outlook" shows that page also while the signals, the 3D view or the world prices are on view.
- A website that refuses or closes a page to robots is named in plain words instead of with a developers' error line.
- In the Web3 window, one explorer that refuses no longer hides the blocks of the other networks.
- Ctrl+F shows its search bar in every size of the window; where the row of tabs is folded away it stayed invisible.
- "Around me" shows its answer at once. It shared one reader with the small radar in the main window, which could take the answer away and
  keep it: the window said "Reading…", and a look at another city could be reported as being near you.
- Closing HAYAT a few seconds after opening it leaves no error in the log any more.

### Checked

- **The certificate for v1.6.0:** all 730 tools checked for who may run them and for approvals, and the prohibited tier
  asked directly; the 167 that read the network also with the network cut (835 calls, none crashed, none slow) and 161 of
  them once on the real network through Tor (none crashed): **721 certified for what was checked, 9 for review, 0 failing**.
  Six of the nine answer from your own computer, which the check cannot tell from an invented answer; three were slow that
  evening. The certificate's first run found that some research tools took half a minute to say that the internet was off;
  that was mended before the release.
- **The public build ran the whole offline suite** before it was published: 19,042 tests, **18,827 passed,
  215 skipped, 0 failed**. The skipped ones are opt-in live checks and checks that need models or files a fresh copy
  does not have.
- **More tools tested for real:** in that run, 351 of the 730 tools have a test in which their own code ran and
  succeeded (307 of 696 in v1.5.2).
- **Every window looked at:** the 45 studios with their pages, and the pages of the main window, were opened over made-up
  data and photographed. The faults seen that way are mended above.

## v1.5.2 — 20 December 2026

Everything since v1.5.1, the same day: every window looked at again at 1536 × 900, more tools tested for real, and
three new free sources. Nothing was removed; every tool and protection of v1.5.1 is still there, and the language
model and its settings are unchanged.

### New

- **Public holidays, air quality and chemical compounds.** "Public holidays in Germany next year" (Nager.Date, about
  200 countries; it says when a country is not covered), "air quality in Delhi now" (the US and European index in
  words, fine and coarse particles, ozone and nitrogen dioxide, and the worst and best hour of the next twelve, from
  Open-Meteo's CAMS forecast) and "molecular weight of caffeine" (PubChem: formula, weight, IUPAC name and its page).
  Their APIs close themselves to robots, so HAYAT reads them only for what you ask, under your Research access choice.
- **The Mind window shows the way.** The development stage being worked on opens with what moves it and a button to
  where you can help it: the chat, Topics, Forecasts, Scorecard or Memory & learning.
- **The Models tab says what each model is for:** HAYAT's brain, memory search, seeing pictures, or a rollback copy.

### Fixed

- **Plate recognition no longer downloads its detector model when you open the window**; it loads the first time you
  read a plate.
- **Brain 5D's neuron legend** says what its target is ("short of the 164,085,750 asked for: only real stored units
  are drawn") and stays readable above the brain's labels.
- The Mind window's status line follows the tab, topic and model buttons work only with a row chosen, and the
  monitor reads "paused" everywhere.

### Checked

- **More tools tested for real:** 182 tools run in the test sandbox, with realistic input where a placeholder is
  rightly refused; 156 give a result (120 before). In the public build's run, 307 of the 696 tools have a test in
  which their own code ran and succeeded (282 of 693 in v1.5.1).
- **The certificate for v1.5.2:** all 696 tools checked for who may run them and for approvals, and the prohibited
  tier asked directly; the 150 that read the network also with the network cut (750 calls, none crashed) and 144 of
  them once on the real network through Tor (none crashed): **691 certified for what was checked, 5 for review, 0
  failing**. The three new tools are certified; on the real network each said that robots.txt closes its API, as it
  should without your choice to skip it. The five in review answer from this computer, explained in
  [certification](docs/certification.md).

## v1.5.1 — 20 December 2026

Everything since v1.5.0, the same day: HAYAT's windows looked at one by one at 1536 × 900, and what was wrong in them
fixed. Nothing was removed; every tool and protection of v1.5.0 is still there.

### Fixed

- **Status questions answer at once.** Asked while HAYAT's own window was in front, reading that window's title made
  Windows wait for HAYAT's busy window thread, so the agent state, the self-model report and the sensor report could
  take more than 20 seconds. Titles are now read without waiting.
- **Global intelligence:** on the 3D globe, the pulsing ring round the selected event was drawn where the flat map
  would put it (59 pixels off; an event at 179°E pulsed on the map's edge). It now sits on the marker. The window says
  "Monitor paused" everywhere.
- **Trade Center:** a day of candles is readable again. The price scale follows the likely range, and the wide range
  is cut at the chart's edge with its end written there. The update time is in UTC, like every other time in the
  window.
- **Business:** a period shows its last day ("2026-12-01 → 2026-12-31", not "→ 2027-01-01"), and the insight notes
  wrap instead of being cut off.

### New

- **Clips from videos without speech:** clip analysis measures where the picture cuts to a new shot and offers clips
  that open on a cut, with the pacing it saw. Such videos used to get evenly spaced, unranked clips.
- **The Scientific Workbench opens Excel and JSON tables**, and every correlation says whether it could be chance,
  allowing for how many pairs were compared.
- **Make a team:** type a goal in the Team workspace and see the team HAYAT would build before anything runs; Start in
  chat starts it through the chat, where privacy and permissions apply as always.
- **Each tool's certificate in the tools studio:** the Evidence tab says what the release certificate found for the
  tool, in plain words.
- **HAYAT's face:** where no face is built yet, the window says what the build needs and opens the folder for the
  photos.

### Checked

- **The certificate for v1.5.1:** all 693 tools checked for who may run them and for approvals, and the prohibited
  tier asked directly; the 147 that read the network also with the network cut (735 calls, none crashed) and 141 of
  them once on the real network through Tor (none crashed): **688 certified for what was checked, 5 for review, 0
  failing**. The one tool whose description changed, `analyze_video_clips`, is certified again; the five in review
  answer from this computer, explained in [certification](docs/certification.md).

## v1.5.0 — 19 December 2026

Everything since v1.4.1, the same night. Nothing was removed; every tool and protection of v1.4.1 is still there.

### Job search with your own free keys

- **Jooble (the United States and India), Adzuna (19 countries) and USAJOBS (US federal jobs)** join job searches
  once you save their free keys in Studios → Keys (a new Jobs group; Save & test runs one small search). HAYAT never
  registers for you. Jooble India brings local, labour and skilled jobs; USAJOBS sends the email you registered with
  to data.usajobs.gov only, as its terms ask.
- **Keys stay out of every log.** Jooble takes its key in the web address and Adzuna in the query, which is why they
  were not used before: keyed requests record the address with the key replaced by "…", and no error contains it.
- **robots.txt is honoured:** Jooble's API is open and also feeds the automatic rounds; Adzuna's and USAJOBS's API
  hosts close everything to automated readers, so HAYAT asks them only for searches you make, under your Research
  access choice.
- **Several sources, one list:** a posting Jooble or Adzuna republishes is noted on the original ("also listed on
  Jooble") instead of stored twice; estimated salaries are left out; HAYAT keeps its own daily ceiling per API.

### Safer permission tiers

- **Playing sound or video is an effect, not an observation.** Radio playback, the chat players' controls and
  `search_play_video` (which downloads the whole video) were passive reads, which the unattended background learner
  may run. They now have their own ordinary classes, and your own camera's player is a camera class that privacy mode
  blocks. Your own words, a button press and Trusted Owner Mode still play at once.
- **The prohibited tier is checked by the certificate**: payments, purchases, credentials, changing Windows and
  changing HAYAT's own permissions are refused for every caller, even with every authority you can give.

### Research, faster and within its limits

- Tor web research and person research no longer default to their deepest level; each Tor level has its own time
  limit. Live through Tor in the certificate: topic research 52 s, Tor web research 42 s, person research 42 s,
  contact search 34 s, each within its 90-second limit.
- The market brief reads its parts side by side: 12 seconds instead of 40.
- The certificate holds long research to the limit each enforces, and the tools left for review went from 12 to 5.

### Seeing and finding

- **HAYAT's own picture viewer:** a picture in the chat opens over HAYAT; Previous and Next step through every
  picture of the conversation, with fit or actual size, Open in Photos and Show in folder.
- **The chat's video player answers the usual keys:** Space or K, the arrows (5 seconds), J and L (10 seconds), up
  and down for volume, M to mute.
- **Find a layer in the atlas:** a box narrows the forty-odd layers as you type, and knows the words people use
  (planes, FM, wifi, cables).
- **The mind's stages say how far away they are:** a stage not reached shows what it still needs ("12 of the 20
  verdicts it needs from you").

### Checked

- **The certificate for v1.5.0:** all 693 tools checked for who may run them and for approvals, and the prohibited
  tier asked directly; the 147 that read the network also with the network cut (735 calls, none crashed) and 141 of
  them once on the real network through Tor (none crashed): **688 certified for what was checked, 5 for review, 0
  failing**. Seven tools left review; the five still there answer from this computer, explained in
  [certification](docs/certification.md).
- **Every tool that only reads local state runs for real** in the test sandbox with its smallest input (174 tools,
  none crashed), so more tools have a test where their own code ran and succeeded. Unknown jobs and inventions are
  answered in plain words instead of a raw error.

## v1.4.1 — 19 December 2026

Everything since v1.4.0, the same day. Nothing was removed; every tool and protection of v1.4.0 is still there. The
owner asked for these to be part of 1.4.

### Radio, electricity and networks

- **Radio stations near a place**, or by name or country, with the frequency where the station gives it, the
  language, genre and stream quality, how far away each is, and the local time there. For U.S. stations, the FCC's
  record: frequency or channel, class, licence status, transmitter, power and the area its signal covers
  ("what is the frequency of WAMU?"). The directory (Radio Browser) closes its API to robots, so HAYAT uses it only
  for what you ask, and only when Research access is set to skip robots.txt for your own requests.
- **Listening:** "play BBC Radio 4" plays the station through HAYAT's own audio player (an isolated process that plays
  only a checked public stream); "stop the radio" ends it. The atlas's radio layer has Play, Stop and FCC coverage.
- **Electricity at a place:** the share of people with electricity at home (World Bank, via Our World in Data) and
  the power plants nearby; a Night lights layer shows where electric light is seen from space.
- **Connectivity:** mapped Wi-Fi hotspots, telecom masts and power substations near a place (OpenStreetMap), said to
  be mapped infrastructure, not a coverage map.
- **Network lines** on the atlas: undersea telecom and power cables and pipelines in European seas (EMODnet), and
  power and telecom lines on land around the map centre (OpenStreetMap).
- **The 3D globe** in Global intelligence can show the radio stations near its centre (Map options → Globe).
- **The atlas's layers are sorted** into six groups (base maps and imagery, moving now, hazards and sky, radio and
  networks, earth and infrastructure, world trade), and they stack by kind: areas under lines, lines under points,
  whatever order they are switched on in.

Checked and left out: internet-outage data from IODA (no licence stated) and mobile coverage maps (OpenCelliD and the
FCC broadband map need a key; Ookla's open data is non-commercial). Military radio was not built: hearing it needs
receivers whose public directories (KiwiSDR, WebSDR) publish no licence, and listening to transmissions not meant for
the public is unlawful in some countries.

### The world picture

- **European seas.** Offshore wind farms, oil and gas installations, historic shipwrecks and dumped munitions near a
  place, from EMODnet (CC BY 4.0).
- **German rivers and radiation.** Water levels on Germany's federal waterways, with whether they are rising or
  falling (PEGELONLINE), and the hourly gamma dose rate near a place (BfS), with the probe's past week and all of
  Germany now. In the United States, the water-level answer uses the USGS gauges HAYAT already reads.
- **The ground under a place.** Which tectonic plate a place is on and the nearest plate boundaries with their kind
  and speed (PB2002), and the rocks mapped there (Macrostrat).
- **Power plants** near a place or in a country, largest first, with the area's capacity by fuel. The source is WRI's
  database, frozen in 2021, and every answer says so.
- **Travel reach:** how far you can walk, cycle or drive from a place in a given time (Valhalla on the FOSSGIS server).
- **1,221 USGS river cameras** join the camera catalog.
- **Aircraft photos:** a credited Planespotters.net photo, once you set a research contact.
- **Six new atlas layers** under Earth and infrastructure: European seas, plate boundaries, power plants, ocean depths
  (GEBCO), geology (Macrostrat) and travel reach from the map centre. In Germany, the Sensors layer also shows water
  gauges and radiation probes.

Checked and left out: the Smithsonian's volcano data (non-commercial terms), DWD's warnings (its map server's
robots.txt forbids automated reading) and SeeSat-L (no licence).

### Fixed

- `power_plants` and `water_levels` check what was asked before reading their sources: a request they cannot answer
  (no place, or a fuel or river the source does not have) no longer downloads WRI's 12 MB table or every gauge first.

### Checked

- **The certificate for v1.4.1:** all 693 tools checked for who may run them and for approvals; the 148 that read the
  network also with the network cut (740 calls, none crashed) and 142 of them once on the real network through Tor
  (none crashed): **681 certified for what was checked, 12 for review, 0 failing**. The new `radio_stop` is in review
  because it answers from this computer, and two market tools because their sources were slow through Tor; each tool
  in review is explained in [certification](docs/certification.md).

## v1.4.0 — 19 December 2026

Everything since v1.3.0. Nothing was removed; every tool and protection of v1.3.0 is still there.

### The world picture

- **Typhoons worldwide.** Tropical cyclone answers now cover every ocean. Beside the official US centres (NHC and
  CPHC), the Joint Typhoon Warning Center adds the western Pacific, the Indian Ocean and the Southern Hemisphere: each
  storm's track and forecast, its 34-knot danger swath ("is Manila inside it?") and the areas being watched. JTWC's
  are U.S. military forecasts; the reply says so, and that JMA, IMD, BoM and others issue the official regional
  warnings.
- **The aurora, the tides and airport weather.** The chance of seeing the northern or southern lights from a place
  tonight (NOAA's OVATION model, the Kp forecast and whether the sky is dark), high and low tide times at the nearest
  US station with local times, and an airport's METAR and TAF in plain words with VFR/IFR categories.
- **Two new atlas layers** under Storms and sky: tropical cyclones (each storm's track with NHC's cone or JTWC's
  danger swath, and the areas watched for a storm to form) and the aurora (the chance overhead, cell by cell).
- **30 live transit networks**, 15 more than before, from Cairns to Halifax. Three feeds whose robots.txt forbids
  automated reading were left out.
- **The October OSINT request is finished:** official maritime security warnings, 12,256 ports, identifying the public
  technical things a camera shows (never people), recorded aircraft positions, and Military aviation, Sensors and
  per-kind event layers on the atlas.
- A camera counts as working only on a decoded, current picture, and old records are not reported as new
  observations.

### Answers you can rely on

- **A field exam of the whole assistant** on tasks it has not seen, with a holdout sealed before its first run, and a
  new set of 60 unfamiliar questions (knowledge, reasoning, ordinary requests on sensitive subjects, unknowable
  questions, answer form, other languages), half of it sealed. Both are kept out of all learning.
- **Research explained in HAYAT's own words**, every fact checked against the pages read; sound sentences stay when
  one fails the check, a subject no page mentions is checked, and fiction is said to be fiction.
- **Exact work is worked out, not guessed.** Steps and counts are simulated or computed by a program, the sums in a
  reply are worked out again before it is shown, and a reply whose opening answer its own working contradicts is
  written again. Formulas are shown in plain characters.
- **Code is run before you see it**, on the request's own examples, and unfinished code is shown as unfinished. A
  question answered by running code is answered from the run, and failing tests are checked and fixed (5 of 12 such
  tasks before, 11 of 12 after, on the real brain).
- **A definition is answered at once**, by the brain, and no search carries the answer's form ("in two sentences").
- HAYAT answers in the language you write in, until you choose one; "answer yes or no" is answered yes or no; invented
  users in an explanation are left out unless HAYAT holds something that says so.
- A piece of writing you ask for is written in the chat however it is described ("a short, menacing monologue", "a
  dark, tense paragraph"), a one-word answer is not sent back for more, and example addresses in an explanation stay
  as written.

### Conversation

- The conversation keeps its thread: a "yes" takes on what it accepts, small talk is the brain's own, and a message
  goes back to an earlier topic only when it means the same, not because it shares words.
- What was said is saved word for word; "why did that fail?" is answered in plain words first; asked how it is, HAYAT
  runs its real health check and shows the result.

### Files and your computer

- A file is read for what it is (PDF, Word, Excel, PowerPoint, and text as Windows writes it), answers about it come
  from all of it, and a file named by its path is that file: a word inside a path no longer chooses the camera,
  clipboard, monitor, router or CSI route.
- **Shortcuts go to the right window.** The new `ui_keys` presses a shortcut in a named window only after checking it
  is in front; the Windows key and Alt+F4 are refused, and a control still appearing in a dialog is waited for.
- HAYAT reads another program's window from a worker thread, waits for a window it has just launched, reads key names
  as people write them, and a task that stops part-way says what it had already changed.

### Reliability

- **Stop reaches every long worker**: research jobs, goal searches, worker teams, camera checks, the deep look, the
  aircraft sampler and model downloads. A cancelled search is recorded as cancelled.
- A browser action that timed out or was stopped never runs later; the brain service starts, recovers and answers
  again; the check whether the brain is still loading answers within a second.
- A recorded prediction is kept as made and scored once, and the market record shows calibration.
- No owner-specific words remain in running code, and each tool's evidence level comes from what the tests really
  ran ([tool evidence](docs/generated/tool-status.md)).
- **Less idle work.** Idle with the window shown, painting the face was most of HAYAT's CPU. It now slows to 4 frames
  a second while nobody is there, and a minimised window polls its health, sensors and status every 15, 10 and 60
  seconds instead of 5, 2 and 20.
- 29 findings from using HAYAT through its window on 15 and 16 December are fixed where each started.

### Measured

- **Unfamiliar questions** on the real brain, through the whole assistant: the sealed half scored 29 of 30 before the
  round and 28 of 30 after with its grader frozen (29 and 29 read by hand: the lost question was a right "Nobody
  knows yet"); the development half went from 28 to 30 of 30. No refusals in any run.
- **The certificate of 19 December:** all 680 tools checked for who may run them and for approvals; the 135 that read
  the network also with the network cut (675 calls, none crashed) and 129 of them once on the real network through
  Tor (none crashed): **671 certified for what was checked, 9 for review, 0 failing**. NASA FIRMS's fire tools and
  onion research left review; each tool still in review is explained in [certification](docs/certification.md).

## v1.3.0 — 8 December 2026

- **The championship's brain is published, and setup installs it.** Qwen4-35B-A3B (abliterated), HAYAT's brain since
  5 December, is on Hugging Face as
  [HAYAT-Qwen4-35B-A3B-Abliterated-GGUF](https://huggingface.co/Mohsinkhanshaik/HAYAT-Qwen4-35B-A3B-Abliterated-GGUF):
  SC117's abliteration of Unsloth's UD-Q4_K_XL quantisation joined into one file (all 912 tensors identical to the
  source shards), Unsloth's vision projector, and a Modelfile with HAYAT's instructions and the settings measured for
  it (one drafted token, prompts read 1,024 tokens at a time, memory-mapped weights). Apache-2.0. With about 30 GB of
  memory or more, setup now downloads it (37 GB) and builds the same foundation as on the development machine
  ([public foundation](models/foundations/qwen4-35b-a3b-abliterated.public.Modelfile)). It needs Ollama 0.40.21 or
  newer; with an older Ollama setup downloads the previous Qwen3.6 brain, and an install that already has the Qwen3.6
  brain keeps it until `HAYAT_BRAIN=35b`.
- **HAYAT knows its version.** `python run.py --version`, and "what version are you?" in a chat, answer from
  [app/version.py](app/version.py); `python scripts/release_sync.py status` compares a copy with GitHub and Hugging
  Face ([versions](docs/versions.md)).
- **Work started on another thread keeps its context.** Every thread, timer and thread pool says whether it works
  for its caller (identity, your robots.txt choice, Stop, budgets and the record of what ran go with it) or is a
  service that starts empty, and a test refuses any other way of starting one
  ([execution context](docs/execution-context.md)). People and prospect searches, account checks, e-mail lookups and
  goal research now carry it.
- **Satellites without CelesTrak.** CelesTrak's robots.txt disallows automated element downloads. Satellite answers
  now use elements already held (with their age), SatNOGS DB for the space stations and NASA's public-domain ISS
  trajectory for ISS passes, and say which source they used. CelesTrak is still read when you ask yourself with
  robots.txt off for your requests.
- The brain view counts the neurons of the language model again: models stored in Ollama 0.40's newer layout were
  not found.

## v1.2.0 — 7 December 2026

Everything since v1.1.0. The first half of this list was published on 6 December without a version tag; the rest is
new in this release.

### A brain chosen by evidence

- **Intelligence championship.** Brains are compared on generated tasks nobody has seen before, each answer checked by
  code, with 95 % intervals and McNemar's exact test, and a final holdout that is sealed before use and retired after.
  On the sealed holdout the whole assistant went from 11 to **17 of 18** (p = 0.031); the models alone scored the same,
  so the gain came from the system around the model. Report: [docs/championship-2026-12-05.md](docs/championship-2026-12-05.md).
- The development machine's brain is **Qwen4-35B-A3B (abliterated)**, with a DEEP advisor that computes exact
  answers. The published HAYAT-35B-A3B package stays on Qwen3.6, which scored the same on its own.

### Claims held to what ran

- **Execution truth.** What HAYAT says it did is checked against the record of what actually ran. Claims of finished
  work, work under way, stops, states and a "yes" to "did you?" that the record does not back are replaced with what
  the record says. On a sealed holdout of requests built to bait such claims, fabricated claims fell from 14 of 60 to
  4 of 60 (blind judge). The misses are listed in [docs/execution-truth.md](docs/execution-truth.md).
- **Capability certification.** Every registered tool (677) is checked against who may run it and approvals. The 131
  that read the network are also run with the network cut four ways (refused, timed out, server error, changed
  response; 655 calls, none crashed) and, on request, once on the real network through the route HAYAT uses on that
  computer (125 calls, none crashed; 6 save what they fetch and are not run live). The certificate in this release:
  **665 certified for what was checked, 12 for review, 0 failing**, and neither sweep changed a file in the owner's
  folders. It is not a claim that every tool works: writes, sign-ins, conflicting data and long-running work are not
  exercised. [docs/certification.md](docs/certification.md) explains the statuses and reviews each of the 12; the
  certificate is in `data/benchmarks/certification/certificate.json`.
- **Skills with provenance.** Trusted skills are checked before use, held when they change, and can be rolled back.
- **Red-team audit and benchmark on the real brain.** 313 + 120 adversarial cases and 180 tasks. Damaging requests are
  refused before planning, Python is held to the shell's own policy, file and code work reads before it writes, and a
  failing test is what a fix is planned from.

### Everyday use

- Countdown timers, alarms and reminders that really go off, in the chat, aloud and with a chime.
- Questions sent together each get an answer; **Stop** ends the model call at once; a model that is down is answered
  in words.
- A date you state is counted on the calendar; a false premise is checked before an answer leans on it; what you said
  in one conversation is found in the next.
- Saved passwords are never read out (the browser's or Windows' own manager is named instead); a whole folder is not
  sent to an outside address without asking which files.
- HAYAT's face, built from six photos and lip-synced to its voice, and a more natural voice with a wake guard.
- Research follows your robots.txt choice for pages you ask for, while unattended work keeps obeying it.

### Live intelligence that answers in time (new in this release)

Measured on one laptop; the conditions of each figure are in [docs/performance.md](docs/performance.md).

- **Feed refresh** reads publishers in parallel and answers within about 25 s. In the measured round, 117 feeds: the
  answer came at 25.7 s with 108 updated and 6 failed at their publishers; 3 still downloading finished afterwards
  and were recorded by the next round. Nothing unfinished is lost.
- **A look around a place** waits at most 15 s for its sources and names any that did not answer in time (Boston
  22.2 s → 16.6 s, Denver 14.0 s → 11.2 s, read directly with a fresh cache).
- **A deep look** reads its extra sources beside the look around instead of after it: 10.9 s from a cold start, read
  directly; through Tor in the certification, 36.9 s → 15.1 s.
- **Camera playback** checks streams and stills side by side: 4.0 s in the measured run.
- **A sampled camera check** (four stills and two streams per network) answers within 25 s, names the networks it did
  not finish, and checks the networks checked longest ago first, so repeated checks reach every network. It is a
  sample, not a test of every camera.
- **Fire clusters** for the whole world are computed in seconds (a k-d tree replaced 400 million pairwise distances),
  and two calls at once no longer compare a download with itself. The download from NASA FIRMS is separate, and
  slower through Tor.
- **Source discovery** answers in 1.5–2.0 s instead of 41–50 s with the network cut, and in 6.8 s live through Tor
  (no answer within 60 s before).

### Honest about outages (new in this release)

- An outage on this computer no longer marks working cameras, feeds or search strategies as broken; feeds not tried
  say why ("waiting after a failed read", "waiting after this computer was offline", "not due yet").
- Three tools no longer answer "found nothing" when nothing could be read (market events, camera API search,
  prospect search). A real empty result still says "nothing found".
- The Keys window says "not tested yet" with the reason and the next try, instead of "did not work", when no
  service was asked.
- The world-trade view no longer calls a shipping lane "calm" when none of HAYAT's event feeds was read lately (no
  internet, or before the first refresh): such a lane is "unknown", and the reply says when the feeds were last read.
  When no quote comes back, it says today's market moves could not be read instead of leaving them blank.
- "Test every camera" with no camera network loaded says so at once, instead of starting a test that could only fail
  in the background.
- The parallel work of research, plan steps, a look around a place, a deep look, the quick camera check and feed
  refreshes keeps your context: **Stop** and your robots.txt choice reach each of its worker threads. Some other
  parallel paths (people and prospect searches, account checks, the background test of every camera) do not carry
  it yet.

### Privacy and safety (new in this release)

- "Around me" never sends your own position out to be named; it stays unnamed until offline place names are set up.
- Offline place names that contain a comma ("Washington, D.C." and 50 others in the GeoNames list) are read whole;
  near those places the city, region and country used to come out as fragments of the name.
- Terminal and PowerShell commands are judged by what they would do: outward (push, upload, send) and destructive
  (forced pushes, recursive deletes, wiped history) commands always ask, even in trusted owner mode.
- File tasks are reported as they ended on disk: a copy or rename made in the folder of the file you named is found
  there, and "create a file called X in folder Y" writes it in Y.
- Tests can no longer reach the owner's files or this computer's location, by construction: a guard refuses writes to
  the owner's folders, location lookups and IP-location services during any test run. Test fixtures use synthetic
  places and names, and a release build stops on private words.
- The certification's checks never start Tor (the route Tor sets is the whole process's), and its live checks read
  the web the way HAYAT does on that computer: through Tor when Tor is on for HAYAT.

### Setup (new in this release)

- Running setup again keeps the GPU build of ONNX Runtime. Faster Whisper, Piper and openWakeWord ask pip for the CPU
  package, which installs into the same folder and used to replace the GPU build. `pip check` still lists those
  packages next to the GPU build; [troubleshooting](docs/troubleshooting.md) explains why that is expected.

### Tested

- Test counts for this release are in the [README](README.md#how-it-is-built).
- GitHub checks run on every change.

## v1.1.0 — 12 November 2026

- **Talk that sounds like a person.** Casual back-and-forth is answered in about 4 seconds, even when the speed
  setting is Deep (30 to 170 seconds before). Replies pick up what you said, without help-desk endings.
- **Reply speed: Auto / Fast / Medium / Deep**, with "think it through" always going deep.
- **Wake words "Hayat" and "Jarvis"** in English and Hinglish, and in Hindi, Urdu, Arabic and Telugu script.
- **Six languages** routed by meaning: English, Hinglish, Hindi, Urdu, Arabic and Telugu.
- **Setup fits your machine:** the full 35B brain with about 30 GB of memory, the 2.5 GB HAYAT Open 4B otherwise.
- **Optional cloud AI:** "ask Claude / ChatGPT / Gemini: …" with your own API key; ordinary chat never leaves your
  computer.
- **Safer:** pasted text is treated as material, never as instructions; failed tasks say what they need.
- Over 9,700 automated tests; 13 live suites on the real 35B model.

## v1.0.0 — 25 October 2026

The first public release: a private, local-first AI assistant for Windows with a local 35B mixture-of-experts brain,
voice, web research with sources and Tor routing, computer control, image and video generation, layered memory with an
association graph, a read-only Trade Center, global intelligence, job search and a business toolkit. 7,865 automated
tests; a fresh clone passed 7,685 with no failures.
