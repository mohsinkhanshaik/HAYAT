# Changelog

What changed in each HAYAT release, newest first. Every entry is in plain words; the commit history and the linked
reports have the detail. Versions follow [semantic versioning](https://semver.org): a minor version adds
capabilities without removing any.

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
