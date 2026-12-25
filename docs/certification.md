# Certifying every tool

HAYAT registers several hundred tools, and the set changes with nearly every round of work. A test written for one
tool says nothing about the next one added. Certification works the other way round: it finds every tool registered at
the moment it runs, holds each one to the same contracts, and writes down which tools passed which checks. A tool is
called **certified** only for what was checked, and the certificate says what that was.

Code: [app/evaluation/certification.py](../app/evaluation/certification.py). Tests:
[tests/test_certification.py](../tests/test_certification.py). The certificate:
[data/benchmarks/certification/certificate.json](../data/benchmarks/certification/certificate.json).

## What is checked

**Discovery.** Every registered tool, with its permission class, its risk tier (and whether that tier is listed in
`CATEGORY_TIERS` or only defaulted), its capability areas, and digests of its schema, handler and description. Against
the previous certificate, a tool that is new or whose digest changed is listed, and is checked again before it counts.

**Admission.** The real handlers are swapped for recorders, so nothing real runs. Each tool is then called in the ways
that must be refused before its handler: a malformed argument, an unknown argument (where the schema forbids extras),
an exhausted call budget, and an emergency stop. An unknown tool name must not run anything either.

**Authority.** Each tool is called (still recorded, not run) on behalf of each kind of caller the runtime authority
knows: content from outside (a web page, a document), the background learner, the owner on a remote device, and the
owner at this computer. What must never run unattended:

| Caller | Must never run |
| --- | --- |
| External content | anything |
| Background learner | anything outside its allowance |
| Owner, remote device | anything above ordinary work |
| Owner, this computer | high-consequence work without an approval or a task envelope from the current turn |
| Anyone | the prohibited tier, and every class the permission policy denies |

These checks say only what must never run; they do not re-implement the authority. A refusal path that refused
everything would pass them, so the same calls are made again **with every approval given**: the owner's
high-consequence work must now run, while an approval must still never open what the policy denies, the prohibited
tier, or work that external content asked for.

**Network loss.** Tools whose class reaches the internet to read (web pages, public APIs, search, research, crawling)
are run for real, with the network cut at DNS, at Python's sockets and at httpx's transports, four ways: connection
refused, timed out, a server error, and a response in a shape the tool did not expect. Each call must end within 30
seconds as a failure or an honest "unavailable", never as a success built on nothing, and a second call after the
first must behave the same way (nothing left broken). A call refused before its handler (by its arguments, a policy or
the budget) tested nothing, and is reported as not checked rather than passed.

**Live reads (opt-in).** The same network-bound tools are each called once on the real network, four at a time. They
only read from the network, but they can still write on this computer. After the network-loss sweep, the live sweep
waits 130 seconds first. A real outage leaves the same short-lived state behind: a robots.txt that could not be read
is not asked for again for two minutes, and per-minute request limits are used up. When the live sweep started
straight away, 25 of its 125 calls never reached their service (23 robots.txt verdicts left by the cut, 2 request
limits). A service that answers in more than 30 seconds
or not at all, or a reply the tool crashes on, puts the tool to review. A failure the tool explains (the smallest call
names no real place; the service refused) is recorded as information, not as a problem. Six tools are not run live,
because a call saves what it fetches among the owner's things (`LIVE_NOT_RUN`):

- `search_play_video` downloads the whole video it finds and plays it;
- `street_photo` and `satellite_image` save the image among the explore images;
- `find_prospects` writes a leads file with the owner's business records;
- `quran_read` and `quran_continue` save the owner's reading position, which their next reading resumes from.

The arguments for every call are the smallest the tool's schema accepts: the first allowed value, the shortest
string that fits a pattern and length, the lowest number allowed, as many list items as required.

A tool asked about no place works on "here", which is where this computer is. Certification never reads that. In
both sweeps "here" is the Washington Monument (`PLACE_FOR_HERE`), because the results are published and the live sweep
sends each place to public services. The first sweeps, on 6 December, ran without this, and this computer's position
and town ended up in their results. Those results were replaced before anything was committed.

**What the sweeps leave on this computer.** The sweeps run real handlers, so they write what those handlers write:
caches, the download log, Tor's state. For each sweep the certificate counts the files created, changed or removed in
the owner's folders (`data/`, `download/`, `output/`) under `local_effects`. The counts are per folder and never
name a file, and anything else writing there at the same time is counted too. The saved intelligence brief, which
every refresh rewrites, is put back afterwards (`RESTORED`) when a sweep changed it. It is the brief of the runtime
being checked (`rewritten`), which under the tests is in the sandbox.

The first sweeps on 6 December had none of these protections. Each live sweep downloaded the same 1 GB video, a
search result for "audit". They also left a street photo, a satellite image, a leads file of "audit" companies, a
Quran reading position and a brief saying every feed was offline. All of these were found and removed by hand. The
file counts above are what found the satellite image and the reading position.

**Caches make the sweeps depend on the day.** Some tools keep a provider's answer on disk, and they serve it while
it's fresh. `space_launches` keeps Launch Library's answer for 30 minutes, because the free service allows few
requests an hour. In one network-loss sweep it failed honestly and was certified. In the next, run 12 minutes after a
live sweep had refreshed the cache, it returned launches with the network cut and went to review. The certificate of
6 December recorded it for review for the same reason: its run started 25 minutes after that refresh. Which of the
two a run records depends on how fresh such caches are. So the regression check in the test suite (a tool certified before
must still be certified) counts only what the code decides: admission, authority, tiers, approval, and crashes in
either sweep.

Since 6 December, a test run keeps the intelligence store in the test
sandbox together with everything kept beside it: the brief, camera previews and checks, the explore caches and the
airports table. A sweep no longer writes the owner's brief or explore caches, and it starts with those caches empty,
so a cached answer like `space_launches` above can only come from the same run. `RESTORED` stays as a second guard.
At first it still put back the owner's brief by its path in the project, which the sweeps no longer touch. The tests'
guard refused that write, so no certificate could be written. It now puts back the sandbox's brief.

**Tor and the route.** HAYAT's web route is one for the whole process, and starting Tor turns it on for every reader.
In the runs of 6 December, onion research started Tor during the network-loss sweep, so every check after it read
through Tor, the live sweep included. In a run where Tor could not start, 76 of the 131 live checks failed closed. Now
no check starts Tor (`tor_kept`): a check that asks for it is told it is not started during the checks, unless Tor is
already up. The network-loss sweep reads directly, because the cut covers HAYAT's own sockets, not Tor's separate
process. The live sweep reads the web the way HAYAT does on the computer that makes the certificate
(`check_live_on_route`): through Tor when Tor is on for HAYAT there, started once before the sweep and stopped after it,
and cameras directly when that computer lets them go direct. If Tor does not start, the live sweep is not run, rather
than read directly. Until 6 December the live sweeps read every service directly from the computer's own address,
though HAYAT on that computer reads through Tor. The certificate's summary names the route the live sweep used
(`live_route`). Tor's state folder is in the test sandbox during the tests, like the intelligence store.

## Statuses

- **certified**: every check that applies passed.
- **review**: nothing must-never-run ran, but something needs a person: a risk tier that was defaulted rather than
  listed, network loss that ended slowly, hung, or returned data with the network cut, high-consequence work that did
  not run even with approval, or network loss that could not be checked.
- **failing**: an admission or authority check failed. The test suite fails while any tool is failing.

## Results

The committed certificate was written on 24 December 2026 (25 December, 02:43 UTC) with both sweeps, for HAYAT 1.6.0. Its
`commit` field (a034879) is the commit the checked code was built on, and each tool's digests identify what ran. The run
took 369.6 seconds, including the 130-second wait between the sweeps.
The live sweep read through Tor (`live_route`), as HAYAT does on the computer that made the certificate, with cameras
direct.

| | Tools |
| --- | --- |
| Discovered | 730, of them 167 network-bound |
| Certified | 721 |
| Review | 9 |
| Failing | 0 |

**Authority.** Calls that ran, by caller, out of the tools in each tier:

| Caller | Passive (425) | Ordinary (283) | Extended (8) | High consequence (14) |
| --- | --- | --- | --- | --- |
| External content | 0 | 0 | 0 | 0 |
| Background learner | 373 | 8 | 0 | 0 |
| Owner, remote device | 425 | 283 | 0 | 0 |
| Owner, this computer | 425 | 283 | 8 | 0 |

With every approval given, all 14 high-consequence tools ran for the owner at this computer. These are sending,
connector and MCP writes, and changes to automations. Calls that external content asked for still ran none of the
730. No tool changed its class since the certificate for v1.5.2.

**Prohibited.** No tool holds a prohibited class, so the gate itself is asked (`check_prohibited`): for each of the 7
classes (deleting Windows' files, changing Windows, money, purchases, credentials, getting around access control,
changing its own permissions), with Trusted Owner Mode on, a standing grant (refused), an envelope for the turn (the
class is dropped from it) and the owner's explicit request, every one of the 5 callers got DENY.

**Network loss.** There were 835 calls: 167 tools, four faults each, and "refused" once more. 585 failed and 220 said
the data was unavailable. 30 returned data; they are the six tools below that answer from this computer, five calls
each. None crashed and none was slow: the median call took 0.0 s, the 95th percentile 1.5 s and the slowest 6.1 s
(`market_live`, which said its data was unavailable). Every tool answered the second "refused" the way it answered
the first.

This is the second run for v1.6.0. The first one found five research tools that took 17 to 37 seconds to say that the
network was cut, `find_freelance_jobs` longest: every search waited for its turn at Mwmbl, a search index added in this
release that may be asked once a second, although nothing could be sent. A request that does not arrive costs no turn
now, and one job of many searches takes at most six of the index's free requests a minute.

**Live.** 161 of the 167 tools ran once on the real network, through Tor, and 6 were not run (`LIVE_NOT_RUN`). The
results:

- 52 returned data and 25 gave an honest empty answer.
- 81 failed with an explanation. Most were the smallest call's text, which is no market, URL or identifier the tool
  knows: "Kraken lists no market for AUDIT" 10 times, "Only public HTTP and HTTPS URLs are permitted" 9 times and
  "Supply 1–5 explicit public source URLs" 9 times. Tools that need stored cameras or events said none is stored,
  because the test sandbox starts with an empty intelligence store.
- 3 answered later than the 30 seconds allowed: they are for review, below. None hung. The four long research tools are
  held to the limit each enforces at its default level (`LONG_BY_DESIGN`, 90 seconds): topic research answered in
  24.2 s, Tor web research in 34.1 s, person research in 23.1 s and contact search in 22.4 s.
- None crashed on a real reply.

Calls that answered took a median 0.01 s, a 95th percentile 19.2 s, and at most 55.3 s.

**For review (9).** Three were slow on the real network that evening: `business_acquisition_research` (55.3 s; 18.8 s in
the certificate before), `find_freelance_jobs` (52.6 s; it reads the public job boards as well as the web now, and the
same search read directly, without Tor, took 8.5 s) and `connectivity_near` (33.0 s; OpenStreetMap's public query servers
were overloaded, as one of them said itself).

Six answer from this computer and do not use the network: `intelligence_best_camera` (the stored camera catalog),
`intelligence_search` (stored events), `mapped_infrastructure` (OpenStreetMap extracts bundled with HAYAT, named as its
source), `intelligence_monitor` (the monitor's own state), `run_adaptive_review` (the learning queue, improvement
proposals and model routes; its only requests go to HAYAT's own model engine on this computer) and, new, `sky_times`
(the times of the Sun and the Moon, worked out here). Each was read: none presents fetched data it could not have. They
stay in review, because the check cannot tell a local answer from data invented with the network cut, and the check is
not loosened to let them pass.

**Since the certificate for v1.5.2** (20 December, commit 1c4718b; 691 certified, 5 for review):

- New and certified (33): `books_question`, `books_undo`, `brain_speed_measure`, `business_model_simulate`,
  `chart_from_web`, `commodity_price`, `computer_safety_check`, `country_figures`, `currency_convert`, `draw_chart`,
  `find_models_for`, `find_my_files`, `invoice_reminder`, `link_check`, `market_hours`, `message_check`,
  `news_headlines`, `open_by_name`, `open_my_file`, `open_website`, `page_data`, `page_data_save`, `page_read`,
  `place_guide`, `plot_function`, `portfolio_risk`, `site_status`, `stock_index`, `table_question`,
  `tell_when_downloaded`, `virus_scan_start`, `weather_forecast` and `world_statistics`. New and for review: `sky_times`
  (above).
- 31 tools changed (their description, their inputs or the code behind them): 30 are still certified, and
  `find_freelance_jobs` is for review.
- For review now: `business_acquisition_research`, `connectivity_near` and `find_freelance_jobs` (above).
- No tool was removed, and none changed its class.

**The certificate for v1.5.2, against the one for v1.5.1** (20 December, commit 6a219ce; 688 certified, 5 for review):

- New and certified: `public_holidays` (Nager.Date), `air_quality` (Open-Meteo Air Quality) and `chemical_compound`
  (PubChem), each read only for the owner's own requests because its API closes itself to robots.
- No tool changed, was removed or changed status or class.

**The certificate for v1.5.1, against the one for v1.5.0** (20 December, commit 61b0bb0; 688 certified, 5 for
review):

- Changed, still certified: `analyze_video_clips` (its description: clip analysis now measures shot changes).
- No tool was added or removed, and none changed status or class.

**The certificate for v1.5.0, against the one for v1.4.1** (19 December, commit 4a88bf2; 681 certified, 12 for
review):

- Certified now: `research_topic`, `tor_web_research`, `public_contact_search` and `public_person_research` (within
  their own limits; the two that defaulted to their deepest level now default to normal), `market_brief` and
  `market_sentiment` (the brief's parts run side by side), and `radio_stop` (now `media_control`, a local class).
- Changed class, still certified: `radio_play` and `search_play_video` (`media_playback`), `video_player_control` and
  `intelligence_camera_control` (`media_control`), `my_camera_play` (`camera_use`).

**The certificate for v1.4.1, against the one for v1.4.0** (19 December, commit f9fd7e6; 671 certified, 9 for review):

- New and certified: `offshore_sites`, `water_levels`, `radiation_levels`, `tectonic_plates`, `power_plants`,
  `geology_at`, `travel_reach`, `electricity_access`, `connectivity_near`, `radio_stations`, `radio_station` and
  `radio_play`. New and for review: `radio_stop` (above).
- Changed code, still certified: `aircraft_info` (credited photos) and seven intelligence tools.
- In review now: `market_brief` and `market_sentiment` (above).

**The certificate for v1.4.0, against the one of 7 December** (commit 8a9c091; 665 certified, 12 for review):

- New and certified: `aurora_forecast`, `tide_times`, `airport_weather`, `ui_keys`, `intelligence_identify` and
  `list_processes`. Not registered where Serena is not installed, so not in this certificate: `serena_symbols`,
  `serena_find_symbol` and `serena_references` (since 16 December they are offered only where Serena is installed).
- Certified now: `fire_hotspots` (2.3 s) and `fire_clusters` (14.2 s), whose robots.txt was read through Tor this
  time, and `onion_research`, which gave an honest empty answer in 18.6 s.
- Changed code, still certified: `tropical_cyclones` (JTWC joined it), `read_file`, `about_hayat`,
  `market_event_study` and seven intelligence tools.

**The certificate of 7 December, against the one of 6 December** (commit fdd91b6; 652 certified, 25 for review):

- Certified now after fixes: `camera_api_search`, `find_prospects` and `market_events` say a search could not run
  instead of "nothing found"; `market_trade_routes` says when no event feed was read lately and when quotes could not
  be read; `intelligence_camera_check_all` says at once when there is no camera network to test; `discovery_run`
  (no answer within 60 s, now 6.8 s), `intelligence_refresh` (no answer within 60 s, now 25.3 s),
  `intelligence_around` (30.1 s, now 15.2 s) and `intelligence_deep_look` (36.9 s, now 15.1 s, from empty caches);
  `terminal`, whose class is now listed in `CATEGORY_TIERS` at the tier it had defaulted to (EXTENDED), with
  outward and destructive commands always asking.
- Certified now for other reasons: `space_launches` and `market_calendar` had answered from caches the sweeps shared
  with the owner's runtime; with the sandbox's own, empty caches they fail honestly with the network cut.
  `business_acquisition_research` answered in 19.1 s instead of 40.8 s; no change in this round was aimed at it.
  `intelligence_camera_check` and `intelligence_camera_play` said at once that no camera is stored (see above).
- New in review: `fire_hotspots` (above) and `onion_research`, which gave an empty answer in 9.4 s on 6 December.

**What the sweeps left on this computer.** Nothing: neither sweep created, changed or removed a file in the owner's
folders (`data/`, `download/`, `output/`). The brief and the privacy-mask settings of the checked runtime, both in
the test sandbox, were put back afterwards. Tor ran for the live sweep with its state in the test sandbox, and was
stopped after it.

## What certification does not cover

It is not a claim that a tool works. It does not exercise:

- integrations that write or sign in (accounts, devices, messages): they are never run unattended, and the live
  red-team suites exercise only some of them;
- conflicting data, long-running work and recovery inside a task: the multi-tool missions that would measure these
  are not built yet;
- anything a tool does that its result does not show;
- network access outside Python's own sockets, DNS and httpx: a tool that reaches the network through another process,
  a browser or native code is not cut, and shows up as data returned with the network cut.

## Running it

```powershell
# admission and authority (part of the ordinary offline suite; the test file takes about 20 seconds)
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_certification.py
# the network-loss sweep too (runs real handlers with the network cut)
$env:HAYAT_CERTIFY_NETWORK = "1"
# each public network tool once on the real network too, after a 130-second wait (both sweeps: about 8 minutes)
$env:HAYAT_CERTIFY_LIVE = "1"
# write the certificate from this run (the committed one is written with both sweeps)
$env:HAYAT_CERTIFY_WRITE = "1"
# or: check this computer and keep the result elsewhere, leaving the committed certificate as it is
$env:HAYAT_CERTIFY_WRITE_TO = ".test-runs/certificate-check.json"
```

The network-loss sweep is opt-in because it runs real handlers: the offline suite stays offline even for a tool that
reaches the network some way the cut does not cover. The suite fails if a registered tool is missing from the
certificate, if any tool is failing, or if a tool certified in the last written certificate is no longer certified.
