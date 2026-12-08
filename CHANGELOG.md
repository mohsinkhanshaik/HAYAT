# Changelog

What changed in each HAYAT release, newest first. Every entry is in plain words; the commit history and the linked
reports have the detail. Versions follow [semantic versioning](https://semver.org): a minor version adds
capabilities without removing any.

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
