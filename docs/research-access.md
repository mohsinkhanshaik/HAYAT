# Research access: what HAYAT may read, and why a page refused

HAYAT reads public pages for research through its active privacy route (Tor when the mask is on). When a page
refuses, HAYAT says why in plain words. When the same publisher offers a permitted channel for programs (its API or
its own feed), HAYAT reads the same item there; otherwise the answer uses other sources.

It never gets around a refusal. It does not pretend to be a browser, switch Tor circuits, proxies or routes to escape a
block or a rate limit, read caches, mirrors or archive copies of a page that refused it, solve CAPTCHAs or other human
checks, or use a sign-in it was not given.

Code: [app/research/access.py](../app/research/access.py) (why a read failed),
[app/research/access_routes.py](../app/research/access_routes.py) (publishers, alternatives, your choices, the three
tools), [app/research/robots.py](../app/research/robots.py) (robots.txt as RFC 9309 reads it),
[app/research/fetcher.py](../app/research/fetcher.py) (robots, pauses, cooldowns) and
[app/research/request_budget.py](../app/research/request_budget.py) (each run's request limit). Tests:
[tests/test_research_access.py](../tests/test_research_access.py) and
[tests/test_research_robots_choice.py](../tests/test_research_robots_choice.py).

## Why a read failed

Every refusal becomes one diagnosis with the publisher's own words when it gave any, when a retry is allowed, what
HAYAT may do next and what only you can do. A run's refusals are listed under the answer ("Sources that refused
HAYAT") and in Searches → diagnostics.

| Kind | What it means | What HAYAT does |
| --- | --- | --- |
| Closed by robots.txt | The site's robots.txt asks automated readers not to fetch the page (the deciding rule is quoted) | Reads the publisher's documented API when that API's own robots.txt allows it, else other sources; see [robots.txt](#robotstxt-your-choice) |
| robots.txt unreadable | A server error or no answer for robots.txt; RFC 9309 says to treat the site as closed | Checks again after two minutes |
| Asked to slow down | HTTP 429, a 503 with Retry-After, or a GitHub-style rate-limit reset | Waits once when the pause is short (8 s or less); otherwise sends nothing to that host until the pause ends |
| Asks for long gaps | robots.txt Crawl-delay or a publisher's documented spacing longer than the run can wait | Leaves the page for later |
| Automated-traffic check | Cloudflare, DataDome, PerimeterX, Imperva, Sucuri, AWS WAF or Google's "unusual traffic" page | Names the vendor; never solves or gets around it |
| Refuses this network | The site blocks the address the request came from (common for Tor exits) | Does not switch addresses or routes |
| Wants contact details | The publisher's User-Agent policy (Wikimedia, the US SEC) | Tells you that a research contact would identify HAYAT |
| Needs a sign-in / sign-in refused | A sign-in wall, or a sign-in that expired | Reads anonymously; tells you to sign in again in Accounts & sign-in |
| Region, legal, paywall | Not offered in the request's region (HTTP 451), withheld for legal reasons, or for subscribers | Reads only what is public |
| Not found / removed | HTTP 404 / 410 | Other sources |
| Network trouble | Timeout, DNS, TLS, refused connection, a privacy-route change | Other sources; not remembered, because it says nothing about the publisher |

A 200 answer that is really a refusal (a "Just a moment..." challenge, a sign-in form) is caught before it is
accepted, so it is never saved as a source. A page marked `noarchive` is used for that answer and not kept in the
source cache.

Refusals are remembered per route, so the next run goes straight to an alternative instead of asking again:
robots.txt and legal blocks for a day, automated-traffic checks, network blocks, sign-in walls, region blocks and plain
403s for six hours, a missing page for three days and a removed one for a week. A refused page gives its slot to the
next search result on a host that has not refused this run.

## The publisher's own channels

Built in and checked on 2026-11-15 through HAYAT's Tor route (each answered, and each one's robots.txt allows it):

| Page | Read instead through |
| --- | --- |
| Stack Overflow and the Stack Exchange sites | The Stack Exchange API (CC BY-SA; 300 keyless requests a day per address) |
| Papers: doi.org, PubMed, arXiv, Nature, ScienceDirect, Wiley, Springer, IEEE and others | The OpenAlex record (CC0) and the publisher's Crossref metadata |
| GitHub repositories, issues and files | The GitHub API: 60 requests an hour anonymously, 5,000 with your GitHub sign-in when you allow research to use it (GET only, to api.github.com only) |
| Mastodon and fediverse posts | That server's own API |
| Hacker News items | The Hacker News API (it refuses Tor connections) |
| Medium, Substack, the New York Times | Their RSS feeds |
| TikTok, YouTube | Their embed services (title and author only) |
| Any other site | The feeds its home page announces, or its WordPress API: one request for the home page, once per site per session |

Closed to programs by their own robots.txt, so not built in: export.arxiv.org and NCBI E-utilities (`Disallow: /`),
Reddit including oauth.reddit.com, and X's embed endpoint (`Disallow: /oembed`).

A page closed by robots.txt may still be read through the publisher's documented API when that API's own robots.txt
allows it: a page's crawl rule is not the API's access policy, and the API is checked on its own address. A feed is
not used for a robots.txt refusal. Recovery spends at most four requests on one refused page, inside the time the run
has left.

## Your choices

Kept in `data/research-access.json` on this computer only (ignored by git). Say it in chat, or edit the file.

| Choice | Say | Effect |
| --- | --- | --- |
| Research contact | "set my research contact to https://example.org/me", "remove my research contact" | Added to the User-Agent of every research request, through Tor too. Wikimedia and the SEC refuse readers without one. A web address or e-mail you choose, up to 120 characters. |
| Sign-ins research may use | "let research use my GitHub sign-in", "stop letting research use my GitHub" | Used only for reads, only on that provider's API host; a refused token is reported, never retried |
| Site rules | "never read example.com", "wait 10 seconds between requests to example.org" | Skip a site (and its subdomains) entirely, or space requests to it |
| robots.txt | "ignore robots.txt", "allow robots.txt" (asks for your approval), "obey robots.txt again" | See [below](#robotstxt-your-choice) |
| Show them | "show my research access settings" | The contact, sign-ins, site rules and robots.txt choice |

## robots.txt, your choice

robots.txt is read as RFC 9309 says: the matching groups combined, the longest matching rule deciding, Allow winning
a tie, `*` and `$` as wildcards, percent-encoding normalised, and "closed for now" when the file cannot be read (a
server error or no answer; a missing file means no rules). Each origin's file is read once and kept for a day, a
failed read for two minutes, and again whenever the privacy route changes. A Crawl-delay is obeyed; one longer than a
run can wait leaves the page for later.

There are two choices. **obey**, the default, applies robots.txt to every read. **skip_for_owner** draws the line
between what you ask for and what HAYAT does on its own (on HAYAT's original computer the owner chose it on
2026-11-20):

- **Research you ask for reads pages robots.txt closes**, from the desktop or the phone: searches (including those
  that report back later), page reads, documents you ask HAYAT to learn, onion and people-contact pages. robots.txt
  is not fetched for those reads.
- **HAYAT's unattended work still obeys robots.txt**: background learning, source discovery, scheduled and
  event-triggered work, internal maintenance, and anything caused by untrusted content.
- **Crawls that follow links by themselves still obey it, whoever started them**: the bounded crawler
  (`bounded_crawl`) and the onion link-follower. That is the kind of reading robots.txt is written for.
- **Nothing that is an access control changes**: rate limits and Retry-After pauses, publishers' documented spacing,
  automated-traffic checks, sign-in walls, paywalls, region and legal blocks and `noarchive` are all still respected,
  and a browser is still never sent past one of them.
- A read counts as yours only with evidence: it runs for one of your messages (every desktop and phone turn records
  its turn, and searches that report back later carry it), it comes from a window you used (Searches) or the
  terminal's `/research`, or HAYAT knows the request is you at the desktop or phone. A background loop that records
  no turn at all obeys robots.txt.
- Turning robots.txt off asks for your approval once, so HAYAT cannot switch it off by itself; turning it back on
  never asks. A copy of HAYAT on another computer starts at "obey".

"why can't you read …" shows both sides: what robots.txt says about the page and that you chose not to apply it to
research you ask for.

## Checking one address

"why can't you read https://…", "can you read …", "check access to nytimes.com" or "what does robots.txt say about
…" runs `research_access_check`: the robots.txt verdict with its rule and Crawl-delay, a live read through the active
route, the publisher's note, and the alternative tried if the page refuses. "which sites refused you" and "show the
access history for wikipedia.org" list recent refusals (`research_access_history`).

## Each run's limits

Every research run has a request budget shared by its worker threads: by default five requests per page plus three
per search plus two (settable as `research.max_http_requests`), and its time limit. Simple lookups (one search, three
pages) and status questions stop at the first direct primary-source answer. The run's diagnostics list the HTTP
attempts, browser navigations, index searches, pages read, cache hits, supported and disputed claims and, when the
local model reports it, its token use. Setting `research.external_requests: false` keeps research on stored local
evidence.
