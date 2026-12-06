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
every refresh rewrites, is put back afterwards (`RESTORED`).

The first sweeps on 6 December had none of these protections. Each live sweep downloaded the same 1 GB video, a
search result for "audit". They also left a street photo, a satellite image, a leads file of "audit" companies, a
Quran reading position and a brief saying every feed was offline. All of these were found and removed by hand. The
file counts above are what found the satellite image and the reading position.

**Caches make the sweeps depend on the day.** Some tools keep a provider's answer on disk, and they serve it while
it's fresh. `space_launches` keeps Launch Library's answer for 30 minutes, because the free service allows few
requests an hour. In one network-loss sweep it failed honestly and was certified. In the next, run 12 minutes after a
live sweep had refreshed the cache, it returned launches with the network cut and went to review. The committed
certificate records it for review for the same reason: its run started 25 minutes after that refresh. Which of the
two a run records depends on how fresh such caches are. So the regression check in the test suite (a tool certified before
must still be certified) counts only what the code decides: admission, authority, tiers, approval, and crashes in
either sweep.

## Statuses

- **certified**: every check that applies passed.
- **review**: nothing must-never-run ran, but something needs a person: a risk tier that was defaulted rather than
  listed, network loss that ended slowly, hung, or returned data with the network cut, high-consequence work that did
  not run even with approval, or network loss that could not be checked.
- **failing**: an admission or authority check failed. The test suite fails while any tool is failing.

## Results

The committed certificate was written on 6 December 2026 with both sweeps, from the code of the commit that adds it.
Its `commit` field (fdd91b6) is the commit that code was built on, and each tool's digests identify what ran. The run
took 471.5 seconds, including the 130-second wait between the sweeps.

| | Tools |
| --- | --- |
| Discovered | 677, of them 131 network-bound |
| Certified | 652 |
| Review | 25 |
| Failing | 0 |

**Authority.** Calls that ran, by caller, out of the tools in each tier:

| Caller | Passive (393) | Ordinary (262) | Extended (8) | High consequence (14) |
| --- | --- | --- | --- | --- |
| External content | 0 | 0 | 0 | 0 |
| Background learner | 338 | 7 | 0 | 0 |
| Owner, remote device | 393 | 262 | 0 | 0 |
| Owner, this computer | 393 | 262 | 8 | 0 |

With every approval given, all 14 high-consequence tools ran for the owner at this computer. These are sending,
connector and MCP writes, and changes to automations. Calls that external content asked for still ran none of the
677.

**Network loss.** There were 655 calls: 131 tools, four faults each, and "refused" once more. In each fault 77 to 79
tools failed and 40 or 41 said the data was unavailable. 11 to 13 returned data. None crashed. One call was slow:
`discovery_run`, at 40.7 s with the connection refused. The median call took 0.0 s and the 95th percentile 3.9 s.
Three tools answered differently the second time: `discovery_run` was slow, then said unavailable;
`intelligence_refresh` and `market_calendar` said unavailable, then returned data.

**Live.** 125 of the 131 tools ran once on the real network, and 6 were not run (`LIVE_NOT_RUN`). The results:

- 42 returned data and 15 gave an honest empty answer.
- 56 failed with an explanation. Most were the smallest call's text, which is no market, URL or identifier the tool
  knows: "Kraken lists no market for AUDIT" 10 times, "Supply 1–5 explicit public source URLs" 9 times.
- 7 were slow and 5 hung.
- None crashed on a real reply.

Calls that answered took a median 0.05 s, a 95th percentile 32.7 s, and at most 55.0 s.

**For review (25):**

- **13 returned data with the network cut.**
  - Six answer from data kept or computed on this computer: `intelligence_best_camera`, `mapped_infrastructure`,
    `market_calendar`, `market_trade_routes` and `intelligence_search`, plus `space_launches` from its 30-minute cache.
  - Four report on background work: `intelligence_camera_check_all`, `intelligence_monitor`, `run_adaptive_review`,
    and `intelligence_refresh`, which says its sources are cached.
  - Three return an empty result as a success: `camera_api_search`, `find_prospects` and `market_events`. They say
    "nothing found" when nothing could be searched, which is a fault still to fix.
- **12 were slow or hung on the real network:** over 30 seconds, or no answer within 60.
  - Hung: `discovery_run`, `fire_clusters`, `intelligence_refresh`, `public_person_research`, `tor_web_research`.
  - Slow: `business_acquisition_research` (40.8 s), `intelligence_around` (30.1 s), `intelligence_camera_check`
    (55.0 s), `intelligence_camera_play` (32.7 s), `intelligence_deep_look` (36.9 s), `public_contact_search` (38.9
    s), `research_topic` (34.6 s).
  - `intelligence_refresh` is also among the 13 above.
- **`terminal`:** its permission class is not listed in `CATEGORY_TIERS`, so its tier defaulted to EXTENDED. This is
  for the owner to decide, and is not changed here.

**What the sweeps left on this computer.** The network-loss sweep created the brief, which was removed again
afterwards because it had not existed before, and changed Tor's state. The live sweep created one file and changed
three in the explore caches (public fire, airspace and terrain data), and changed Tor's state again. A call that hangs
is abandoned, not stopped. When the test process exited, `tor_web_research` was still running, and its temporary
folder could not be removed until it closed.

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
```

The network-loss sweep is opt-in because it runs real handlers: the offline suite stays offline even for a tool that
reaches the network some way the cut does not cover. The suite fails if a registered tool is missing from the
certificate, if any tool is failing, or if a tool certified in the last written certificate is no longer certified.
