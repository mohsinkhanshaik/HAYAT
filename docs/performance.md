# Performance and observability

All telemetry is local. `/system` reports CPU, RAM, GPU/VRAM, disk, and timestamp. `/performance` summarizes measured action/tool/benchmark data. `/health` joins component health with resources.

Important terms:

- **Latency:** elapsed time before/result completion.
- **Tokens per second:** model generation throughput.
- **Cold model:** available but not loaded; first response can be slower.
- **Warm model:** recently loaded and ready.
- **VRAM/RAM:** GPU/system memory capacity used by models and applications.

The resource-aware router checks fit before loading and prefers a warm model where measured quality is comparable. Automatic eviction is currently disabled to avoid unverified unload behavior. Local event records include task and resource alerts without paid telemetry.

Downloaded-document recall is also profiled. Query-side synonym expansion runs
once instead of scanning the full linguistic rule set over every candidate
chunk. Exact identifiers use bounded FTS/hashed ranking without waking a cold
embedding model. A standards-requirement query over the retained RFC 8785
source returned five verified normative claims with no web or model call in a
ten-run mean of 86.293 ms. The earlier general document-recall benchmark was
309.84 ms, down from a 3.84-second pre-optimization profile that spent 2.89
seconds in redundant regex searches. These are workstation measurements, not
latency guarantees.

The same query through the complete assistant boundary—including intent
routing, turn bookkeeping, truth gates, and response formatting—measured a
110.391 ms ten-run mean (101.931–118.163 ms) and returned five cited claims.

Fast reuse is deliberately conditional. Exact-answer records still have to
meet the current confidence floor and match narrow facets such as requirements,
security, diagnosis, or performance. Conflicted, stale, low-confidence, or
facet-mismatched material takes the slower verification/research path rather
than producing a fast but unsupported answer.

The anticipatory-learning gate keeps up to 200 learned predicted questions in
a compact RAM index and uses deterministic subject/facet matching before any
retrieval. On this workstation, a 200-candidate benchmark measured 7.407 ms
mean for an unrelated question and 12.534 ms mean for an exact match including
the SQLite `FULL`-synchronous usage-counter commit. An accepted prepared answer
then uses verified local knowledge without a model or web call. Related but
different questions deliberately pay for fresh research rather than trading
correctness for latency.

## Live intelligence (v1.2.0)

Live intelligence reads public services, so its timings depend on the services, the route (direct or through Tor) and
what is already cached. Every figure below says which of these it measures:

- **Answer time**: from the request to HAYAT's answer.
- **Completed by then**: the work actually finished when the answer came.
- **Sample**: a check of part of a set. A sample is never presented as a check of all of it.
- **Background**: work that goes on after the answer, and how its result reaches you.

**Measured before and after each change** on the development machine (8 GB GPU, 48 GB memory), in the test sandbox,
reading directly rather than through Tor, with public places only, unless the row says otherwise:

| What | Before | After | What the answer covers |
| --- | --- | --- | --- |
| Feed refresh, 117 feeds | 109 to 411 s per full round in HAYAT's own records; the certification stopped waiting at 60 s | answer at 25.7 s | Completed by then: 108 feeds updated, 6 failed at their publishers. Background: 3 still downloading, which finished afterwards and were recorded by the next refresh. The next two refreshes answered in 0.2 s. |
| Look around Boston | 22.2 s | 16.6 s | Every source that answered within 15 s. River gauges took 21 s that time and were named as not answering within 15 s. |
| Look around Denver | 14.0 s | 11.2 s | All sources. |
| Look around Helsinki | 2.7 s | 3.3 s | All sources; the difference is network variance, not a change. |
| Deep look at Kansas City, cold | not measured this way | 10.9 s | Every deep source finished while the look around ran. |
| Camera playback | not measured this way | 4.0 s, then 0.0 s once checked | The best-ranked camera that plays. |
| Quick camera check | about 55 s in the certification's live read, through Tor | at most 25 s, by a deadline in the code | Sample: four stills and two streams per network. Networks not finished are named and go first next time. A network being checked at 25 s finishes in the background and records what it found. |
| Source discovery, with the network cut | 41 to 50 s | 1.5 to 2.0 s | Each simulated fault (refused, timed out, a server error, a changed reply, refused again), in two runs; every answer said what could not be read. |

**The same tools in the certification's live reads.** Both certificates read through Tor at the same public place
(the Washington Monument); the later run started with empty caches, the earlier one with the development machine's.
One smallest call each, so these say how long a tool takes, not how much it found:

| Tool | 6 December (fdd91b6) | 7 December (8a9c091) |
| --- | --- | --- |
| `intelligence_refresh` | no answer within 60 s | 25.3 s |
| `intelligence_deep_look` | 36.9 s | 15.1 s |
| `intelligence_around` | 30.1 s | 15.2 s |
| `discovery_run` | no answer within 60 s | 6.8 s |
| `tor_web_research` | no answer within 60 s | 42.3 s (its budget is 150 s) |
| `fire_clusters` | no answer within 60 s | 40.0 s, waiting for NASA FIRMS's robots.txt, which could not be read through Tor |
| `intelligence_camera_check`, `intelligence_camera_play` | 55.0 s, 32.7 s | not comparable: the test sandbox has no stored cameras, so both said so at once |

How the time was cut:

- **Feed refresh** reads publishers in parallel instead of one feed after another: at most six publishers at a time,
  never two feeds of one publisher together, and one at a time until the network has answered at all, so an outage on
  this side is still recognised. It answers at 25 s. A feed still downloading then finishes in the background and is
  saved by the next refresh, and a feed not started stays due, so nothing is lost.
- **A look around a place** waits at most 15 s for its sources. USGS elevation (12 to 20 s) and river gauges were the
  slow parts.
- **A deep look** reads its own sources (fires, sky, launches, GPS interference, airspace, fire perimeters) beside the
  look around instead of after it, and resolves the place once.
- **Camera playback** checks streams and stills side by side instead of one after another; the best-ranked camera
  that works is still the one chosen.
- **Source discovery** runs its cycles inside a 25 s budget, and its status no longer walks the whole project to
  measure storage (1.86 million entries, 45 s on a cold cache).
- **Fire clusters** use a k-d tree instead of 400 million pairwise distances.
- Parallel work runs in a copy of the caller's context, so **Stop** and the owner's robots.txt choice reach every
  worker.
