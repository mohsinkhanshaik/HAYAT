"""Freelance work: contract postings from the job feeds, what the platforms' public pages show, and both tracked as leads when asked.

"Find freelance gigs for logo design and track them as leads" used to be one web search per platform, the words "and track them as
leads" included, and its answer was a list of pages that list jobs (23 December 2026). Postings with an employer and a date now come
first, from the feeds HAYAT reads for job searches; a platform's own list page is named as one.

Freelancer.com has an open project search too. Its API terms don't allow its listings to be mixed with those of other sites, so it is left out.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Any
from urllib.parse import urlsplit

from app.concurrency import CALLER, Pool
from app.jobs.sources import relevant
from app.logging import log_swallowed
from app.models.base import HELPER, Message

_log = logging.getLogger(__name__)

DOMAINS = {"upwork": ["upwork.com"], "contra": ["contra.com"], "linkedin": ["linkedin.com"], "fiverr": ["fiverr.com"],
           "job_boards": ["wellfound.com", "weworkremotely.com", "remoteok.com"], "web": None}
#: Fiverr shows what sellers offer, not work to be had: read only when it is asked for.
PLATFORMS = ("upwork", "contra", "linkedin", "job_boards")
NAMES = {"upwork": "Upwork", "contra": "Contra", "linkedin": "LinkedIn", "fiverr": "Fiverr", "job_boards": "job boards", "web": "the web"}
#: One job's own page; everything else of these sites is a page that lists jobs.
_ONE_JOB = re.compile(r"(?i)upwork\.com/(?:freelance-)?jobs/(?:apply/)?[^?#]*~[0-9a-z]+|linkedin\.com/jobs/view/|contra\.com/(?:opportunity|job)/"
                      r"|weworkremotely\.com/(?:listings|remote-jobs)/[^/?#]+$|remoteok\.com/remote-jobs/[\w-]*\d{4,}|wellfound\.com/jobs/\d+")
#: Pages for people who hire: sellers' profiles and offers.
_FOR_HIRING = re.compile(r"(?i)/(?:hire|hiring|freelancers?|profiles?|services?|agencies|o/profiles|in|company|pulse)(?:/|$)")
MOST_LEADS = 10

_LEAD = r"(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:please\s+)?(?:(?:can|could|would|will)\s+(?:you|u)\s+)?(?:please\s+)?"
_VERB = (r"(?:find|search(?:\s+for)?|look(?:ing)?\s+for|get|show|list|any|(?:are|is)\s+there(?:\s+any)?|i(?:['’]m|\s+am)\s+looking\s+for|"
         r"i\s+(?:want|need|would\s+like)(?:\s+to\s+find)?)")
_WORK = r"(?:jobs?|gigs?|work|projects?|contracts?|opportunit(?:y|ies)|assignments?)"
_TRACK = (r"(?P<track>\s*,?\s*(?:and|then)\s+(?:track|save|add|keep|put|store|log)\s+(?:(?:them|it|these|those|all(?:\s+of\s+them)?|the\s+\w+)\s*)?"
          r"(?:(?:as|to|in(?:to)?|on)\s+(?:my\s+|the\s+)?(?:sales\s+|new\s+)?(?:leads?|pipeline|crm|lead\s+list)?)?)?")
_FREELANCE = re.compile(
    rf"(?is)^\s*{_LEAD}{_VERB}\s+(?:me\s+)?(?:(?:some|any|new|good|more|paid|a|an)\s+)*(?P<remote>remote\s+)?"
    rf"(?:freelanc(?:e|ing)\s+(?P<before>[\w+#./&' -]{{2,60}}?\s+)??{_WORK}|(?P<first>[\w+#./&' -]{{2,60}}?)\s+freelance\s+{_WORK})"
    rf"(?:\s+(?P<how>for|in|as|about|doing|with|on)\s+(?:an?\s+|my\s+)?(?P<after>.{{2,120}}?))?{_TRACK}\s*[?.!]*\s*$")
#: "Gigs" alone are concerts too, so they need "for" or "as".
_GIGS = re.compile(rf"(?is)^\s*{_LEAD}{_VERB}\s+(?:me\s+)?(?:(?:some|any|new|good|more|paid)\s+)*gigs\s+(?:for|as)\s+(?:an?\s+|my\s+)?(?P<after>.{{2,120}}?){_TRACK}\s*[?.!]*\s*$")
_TO_LEADS = r"(?:as|to|in(?:to)?|on)\s+(?:my\s+|the\s+|a\s+)?(?:sales\s+|new\s+)?(?:leads?(?:\s+list)?|pipeline|crm)"
#: "Track freelance jobs for logo design as leads": the same request, said the other way round.
_TRACK_FIRST = re.compile(rf"(?is)^\s*{_LEAD}(?:track|save|add|keep(?:\s+track\s+of)?|put|store|log)\s+(?:(?:all|the|any|some|new)\s+)*"
                          rf"(?P<what>(?:remote\s+)?(?:freelanc\w+\s.{{2,140}}?|[\w+#./&' -]{{2,60}}?\sfreelance\s+{_WORK}.{{0,100}}?))\s+{_TO_LEADS}\s*[?.!]*\s*$")
#: "Save the first two to my leads", said after a list of postings.
_KEEP = re.compile(rf"(?is)^\s*(?:(?:ok(?:ay)?|yes|great|good|now|then|and)[\s,]+)*{_LEAD}(?:track|save|add|keep|put|store|log)\s+(?P<which>.{{2,80}}?)\s+{_TO_LEADS}(?:\s+(?:please|too|now))*\s*[?.!]*\s*$")
#: One posting as `lines` writes it.
_ROW = re.compile(r"(?m)^\d{1,2}\. \[(?P<title>[^\]\n]+)\]\((?P<url>https?://[^\s)]+)\)(?: at (?P<company>[^\n]+?))? \((?P<facts>[^\n]+)\)\s*$")
_ORDER = {word: number for number, words in enumerate(("first 1st", "second 2nd", "third 3rd", "fourth 4th", "fifth 5th", "sixth 6th", "seventh 7th", "eighth 8th", "ninth 9th", "tenth 10th"), 1)
          for word in words.split()}
_NUMBER = {word: number for number, word in enumerate("one two three four five six seven eight nine ten".split(), 1)}
_OTHER_WORDS = frozenset("the ones job jobs gig gigs posting postings project projects contract contracts result results number numbers no of freelance also just only please and".split())
#: "Search Upwork for logo design jobs".
_ON_PLATFORM = re.compile(rf"(?is)^\s*{_LEAD}(?:search|check|look\s+(?:on|at)|browse)\s+(?P<name>upwork|contra|linked\s?in|fiverr)\s+for\s+(?:(?:some|any|new|freelance)\s+)*"
                          rf"(?P<after>.{{2,120}}?)(?:\s+{_WORK})?{_TRACK}\s*[?.!]*\s*$")
_SOMEONE = re.compile(r"(?i)^(?:my\s+|our\s+)?(?:wife|husband|partner|son|daughter|kid|friend|brother|sister|mum|mom|dad|mother|father|cousin|nephew|niece)\s+(?:as|in|with|doing)\s+(?:an?\s+)?")
_PLATFORM_SAID = re.compile(r"(?i)\s*\b(?:on|from|at)\s+(?P<name>upwork|contra|linked\s?in|fiverr)\b")


def request(text: str) -> dict[str, Any] | None:
    """The work, place, platform and whether to track it, of a request for freelance work; None for anything else."""
    value = " ".join(str(text or "").split())
    if not value or len(value) > 300:
        return None
    if turned := _TRACK_FIRST.match(value):
        value = f"find {turned['what']} and save them as leads"
    platform = _ON_PLATFORM.match(value)
    if platform:
        return {"goal": platform["after"].strip(), "data": {"platforms": [platform["name"].lower().replace(" ", "")], **({"track": True} if platform["track"] else {})}}
    platform = _PLATFORM_SAID.search(value)
    if platform:
        value = value[:platform.start()] + value[platform.end():]
    match = _FREELANCE.match(value)
    fields = match.groupdict() if match else {}
    if match is None:
        match = _GIGS.match(value)
        if match is None:
            return None
        fields = {"after": match["after"], "track": match["track"]}
    fields["after"] = _SOMEONE.sub("", fields.get("after") or "")
    work = " ".join(part.strip() for part in (fields.get("before") or fields.get("first"), fields.get("after")) if part and part.strip())
    if re.fullmatch(r"(?i)(?:me|us|myself|today|now|online|this\s+week)?", work.strip()):
        work = ""
    place = ""
    if fields.get("how") == "in" and fields.get("after") and (fields.get("before") or fields.get("first")):
        place, work = fields["after"].strip(), (fields.get("before") or fields.get("first")).strip()       # "freelance translation work in Berlin"
    elif said := re.search(r"(?i)\s+in\s+((?:the\s+)?[A-Z][\w .'-]{2,40})$", work):
        place, work = said[1], work[:said.start()]                                                         # "for logo design in Berlin"
    data: dict[str, Any] = {}
    if fields.get("track"):
        data["track"] = True
    if place:
        data["location"] = place
    if fields.get("remote"):
        data["remote"] = True
    if platform:
        data["platforms"] = [platform["name"].lower().replace(" ", "")]
    return {"goal": work.strip(" ,"), "data": data}


def _which(said: str, rows: int) -> list[int] | None:
    """The places, from 1, of "the first two", "number 3", "1, 3 and 5" or "all of them"; [] for "it" among several, None for other words."""
    words = re.findall(r"[a-z]+|\d+(?:st|nd|rd|th)?|,", re.sub(r"\b(?:number|no\.?)\s+one\b", "1", said.casefold()))
    if "both" in words:
        return [1, 2] if rows == 2 else []
    known = [word for word in words if word not in _OTHER_WORDS or word == "and"]
    asked, everything = set(known) - {",", "and"}, list(range(1, rows + 1))
    if asked <= {"them", "these", "those", "all", "everything", str(rows)}:
        return everything if asked or not {"one", "ones"} & set(words) else []
    if asked <= {"it", "this", "that", "one"}:
        return everything if rows == 1 else []
    places: list[int] = []
    at = 0
    while at < len(known):
        word, after = known[at], known[at + 1] if at + 1 < len(known) else ""
        many = int(after) if after.isdigit() else _NUMBER.get(after, 0)
        at += 1
        if word in ("first", "top", "last") and many > 1:
            places += everything[-many:] if word == "last" else range(1, many + 1)
            at += 1
        elif word in _ORDER or word == "last":
            places.append(_ORDER.get(word, rows))
            at += after == "one"
        elif word.isdigit() or word in _NUMBER:
            places.append(int(word) if word.isdigit() else _NUMBER[word])
        elif word not in (",", "and", "them", "these", "those"):
            return None
    return list(dict.fromkeys(places))


_WHICH_ONES = ("Which of the ", "There is no number ")


def chosen(text: str, answers: list[str]) -> dict[str, Any] | None:
    """"Save the first two to my leads" right after a list of postings: which ones to keep, or what to say; None for anything else.

    ``answers`` are HAYAT's last replies, the newest first. After its own question "Which of the 5?", "the first two" is enough.
    """
    said = " ".join(str(text or "").split())
    asked, questioned = _KEEP.match(said), bool(answers) and answers[0].startswith(_WHICH_ONES)
    which = asked["which"] if asked else said.strip(" .!") if questioned and len(said) <= 40 else ""
    answer = next((one for one in answers if not one.startswith(_WHICH_ONES)), "") if which else ""
    rows = [match.groupdict() for match in _ROW.finditer(answer)]
    if not rows or (places := _which(which, len(rows))) is None or not asked and not places:
        return None
    if not places:
        return {"say": f"Which of the {len(rows)}? For example “save number 2 to my leads”, “the first three” or “all of them”."}
    if beyond := [place for place in places if not 1 <= place <= len(rows)]:
        return {"say": f"There is no number {beyond[0]} in that list; it goes up to {len(rows)}."}
    listed = re.search(r"(?m)^\*\*Freelance and contract work: (.+?)\*\*", answer)
    return {"goal": listed[1] if listed else "freelance work", "data": {"postings": [{key: str(rows[place - 1][key] or "") for key in ("title", "url", "company", "facts")} for place in places], "track": True}}


_TITLES = """Under which other job titles is this work advertised by those who need it done? Work: {work}
At most two titles, each one to three words, the most usual first, one per line, nothing else. Answer "-" when there is no other usual title."""


def other_titles(model: Any, work: str) -> list[str]:
    """Up to two other titles the work goes by ("logo design" is asked for as "graphic designer"), from the brain; [] without one."""
    if model is None or len(work.split()) > 6:
        return []
    try:
        reply = str(model.generate([HELPER, Message("user", _TITLES.format(work=work))], temperature=0.0, max_tokens=30).content or "")
    except Exception:
        log_swallowed(_log, "asking the brain for other titles of the work")
        return []
    titles = []
    for line in reply.splitlines():
        title = line.strip(" \t-•*.").lower()
        if re.fullmatch(r"[\w+#./& -]{3,40}", title) and len(title.split()) <= 3 and title not in (work.lower(), *titles):
            titles.append(title)
    return titles[:2]


def _day(value: Any) -> str:
    try:
        day = datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except ValueError:
        return ""
    return f"{day.day} {day:%B}" + ("" if day.year == date.today().year else f" {day.year}")


def _from_feeds(workspace: Any, query: str, data: dict[str, Any]) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Contract postings of the job feeds, how many more don't say what they are, and the other titles searched for."""
    if "job_search" not in workspace.registry.names():
        return [], 0, []
    titles = other_titles(workspace.model, query)
    asked = {"query": ", ".join([query, *titles])[:120], "kind": "contract", "limit": 50}
    if data.get("location"):
        asked["location"] = data["location"]
    if data.get("remote"):
        asked["remote"] = True
    found = workspace._call("job_search", asked)
    rows = [{"title": row["title"], "company": row.get("company") or "", "url": row["url"], "platform": row.get("source_name") or "job feed",
             "posted_at": row.get("posted_at") or "", "place": row.get("location") or "", "mode": row.get("mode") if row.get("mode") != "unknown" else "",
             "pay": row.get("pay") or "", "job_number": row.get("number"), "kind": "posting", "opening_verified": False} for row in found["matches"]]
    rows.sort(key=lambda row: str(row["posted_at"]), reverse=True)
    rows.sort(key=lambda row: not relevant({"title": row["title"]}, [query]))              # what was asked for before its other titles
    once: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:                                                                        # one job, posted again for every country it is open to
        same = once.setdefault((row["title"].casefold(), row["company"].casefold()), row)
        if same is not row and row["place"] and row["place"] not in same["place"]:
            same["place"] = f"{same['place']}, {row['place']}".strip(", ")
    return list(once.values()), int(found.get("kind_not_said") or 0), titles


def _from_platform(workspace: Any, platform: str, query: str, limit: int) -> list[dict[str, Any]]:
    asked: dict[str, Any] = {"query": query, "limit": min(10, limit)}
    if DOMAINS[platform]:
        asked["domains"] = DOMAINS[platform]
    rows = []
    for row in workspace._call("web_search", asked).get("results", []):
        url = str(row.get("url") or "")
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if not host or parts.scheme not in {"http", "https"}:
            continue
        if DOMAINS[platform] and not any(host == domain or host.endswith("." + domain) for domain in DOMAINS[platform]):
            continue
        if platform != "fiverr" and _FOR_HIRING.search(parts.path) and not _ONE_JOB.search(url):
            continue
        rows.append({**row, "platform": platform, "opening_verified": False,
                     "kind": "service_listing_or_market_research" if platform == "fiverr" else "posting" if _ONE_JOB.search(url) else "page_of_jobs"})
    return rows


def search(workspace: Any, query: str, data: dict[str, Any], *, limit: int = 20) -> dict[str, Any]:
    """Postings first (job feeds by date, then single jobs on the platforms), then the platforms' pages that list jobs."""
    if data.get("postings"):                                    # chosen from the list above: nothing is searched again
        return _kept(workspace, query, data["postings"])
    platforms = data.get("platforms") or list(PLATFORMS)
    if not isinstance(platforms, list) or not 1 <= len(platforms) <= 6 or any(platform not in DOMAINS for platform in platforms):
        raise ValueError("platforms must be a subset of upwork, contra, linkedin, fiverr, job_boards or web.")
    limit = min(50, max(1, limit))
    words = query if re.search(r"(?i)\bfreelanc|\bgig\b|\bcontract\b", query) else f"freelance {query} jobs"
    gaps, feeds, silent, pages, titles = [], [], 0, [], []
    with Pool(max_workers=3, context=CALLER, thread_name_prefix="freelance") as pool:
        # The feeds take longest, and a search service that is asked four things at once refuses some: two at a time beside them.
        from_feeds = pool.submit(_from_feeds, workspace, query, data) if not data.get("platforms") else None
        asked = [(platform, pool.submit(_from_platform, workspace, platform, words, limit)) for platform in platforms]
        for platform, answer in asked:
            try:
                pages += answer.result()
            except Exception as exc:
                log_swallowed(_log, f"searching {NAMES[platform]} for freelance work")
                gaps.append(f"{NAMES[platform]}: {exc}")
        if from_feeds is not None:
            try:
                feeds, silent, titles = from_feeds.result()
            except Exception as exc:
                log_swallowed(_log, "searching the job feeds for freelance work")
                gaps.append(f"job feeds: {exc}")
    rows, seen = [], set()
    for row in [*feeds, *pages]:
        if row["url"] not in seen:
            seen.add(row["url"])
            rows.append(row)
    # The pages that list such work are named beside any number of postings.
    listing = [row for row in rows if row["kind"] != "posting"][:min(8, limit)]
    rows = [*[row for row in rows if row["kind"] == "posting"][:limit], *listing]
    result = {"query": query, "also_searched": titles, "results": rows, "count": len(rows), "postings": sum(row["kind"] == "posting" for row in rows), "kind_not_said": silent,
              "location": data.get("location", ""), "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"), "gaps": gaps,
              "basis": "Public postings and search results, not a view behind a sign-in. Whether a job is still open, its pay and its contact "
                       "stay unknown unless the posting says so."}
    if data.get("track"):
        result["tracked"] = _track(workspace, rows)
    return result


def _kept(workspace: Any, query: str, postings: Any) -> dict[str, Any]:
    """The postings the owner picked out of the last list, as leads."""
    if not isinstance(postings, list) or not all(isinstance(row, dict) and row.get("title") and re.match(r"(?i)https?://", str(row.get("url") or "")) for row in postings):
        raise ValueError("postings needs a title and a web address for each.")
    rows = []
    for row in postings:
        source, _, facts = str(row.get("facts") or "the web").partition(", ")
        rows.append({"title": str(row["title"]), "company": str(row.get("company") or ""), "url": str(row["url"]), "platform": source, "facts": facts, "kind": "posting"})
    return {"query": query, "results": rows, "count": len(rows), "postings": len(rows), "chosen": True, "gaps": [], "tracked": _track(workspace, rows, len(rows))}


def _track(workspace: Any, rows: list[dict[str, Any]], most: int = MOST_LEADS) -> dict[str, Any]:
    """Every single posting as a lead of the owner's own list, once: pages that only list jobs are not leads."""
    known = {str(lead.get("url") or "") for lead in workspace.ledger.leads("all")["leads"]}
    postings = [row for row in rows if row["kind"] == "posting"]
    fresh = [row for row in postings if row["url"] not in known][:most]
    added = []
    for row in fresh:
        notes = row.get("facts") or ", ".join(filter(None, (f"posted {_day(row.get('posted_at'))}" if _day(row.get("posted_at")) else "found by web search, may be closed", row.get("mode"), row.get("place"), row.get("pay"))))
        lead = {"title": row["title"] + (f" at {row['company']}" if row.get("company") else ""), "source": NAMES.get(row["platform"], row["platform"]),
                "url": row["url"], "notes": notes[:1].upper() + notes[1:]}
        added.append((workspace._call("lead_add", lead) if "lead_add" in workspace.registry.names() else workspace.ledger.add_lead(**lead))["lead_id"])
    return {"added": len(added), "lead_ids": added, "already_there": sum(row["url"] in known for row in postings)}


def lines(value: dict[str, Any]) -> list[str]:
    """The answer in plain sentences."""
    rows, work = value["results"], value["query"]
    if value.get("chosen"):
        added, there = value["tracked"]["added"], value["tracked"]["already_there"]
        names = [f"[{_plain(row['title'])}]({row['url']})" + (f" at {row['company']}" if row.get("company") else "") for row in rows]
        said = [f"I added {'it' if added == 1 else added} to your leads" + (f"; {there} {'was' if there == 1 else 'were'} there already." if there else ".")] if added else [
            f"{'It was' if there == 1 else f'All {there} were'} in your leads already."]
        return [*said, "", *(f"- {name}" for name in names), "", "“Show my leads” lists them all. Whether a job is still open stands on its page."]
    place = f" in {value['location']}" if value.get("location") else ""
    postings, pages = [row for row in rows if row["kind"] == "posting"], [row for row in rows if row["kind"] != "posting"]
    said = []
    if postings:
        said.append(f"**Freelance and contract work: {work}{place}**\n")
        for number, row in enumerate(postings[:12], 1):
            facts = ", ".join(filter(None, (NAMES.get(row["platform"], row["platform"]), f"posted {_day(row.get('posted_at'))}" if _day(row.get("posted_at")) else "",
                                            row.get("mode"), str(row.get("place") or "")[:40], row.get("pay"))))
            said.append(f"{number}. [{_plain(row['title'])}]({row['url']})" + (f" at {row['company']}" if row.get("company") else "") + f" ({facts})")
        if len(postings) > 12:
            said.append(f"… and {len(postings) - 12} more.")
    else:
        said.append(f"I found no posting that says it is freelance or contract work for “{work}”{place}.")
    if titles := value.get("also_searched"):
        said.append(f"\nI also searched for {' and '.join(titles)}.")
    if silent := value.get("kind_not_said"):
        said.append(f"\n{silent} more posting{'s' if silent != 1 else ''} fit{'s' if silent == 1 else ''} the words but {'does' if silent == 1 else 'do'}n't say what kind of work it is: “find {work} jobs” lists {'it' if silent == 1 else 'them'}.")
    if pages:
        said.append("\nPages that list such work, from a web search:")
        said += [f"- [{_plain(row.get('title') or row['url'])}]({row['url']}) ({NAMES.get(row['platform'], row['platform'])})" for row in pages[:8]]
    if tracked := value.get("tracked"):
        added, there = tracked["added"], tracked["already_there"]
        said.append(f"\nI added {added} posting{'s' if added != 1 else ''} to your leads" + (f"; {there} {'was' if there == 1 else 'were'} there already" if there else "")
                    + ". “Show my leads” lists them." if added or there else "\nThere was no single posting to track; pages that only list jobs are not leads.")
    if value.get("gaps"):
        said.append("\nNot searched: " + "; ".join(str(gap).split("\n")[0][:160] for gap in value["gaps"]) + ".")
    said.append("\nCheck on the page that a job is still open. I can't see what a platform shows only after signing in.")
    return said


def _plain(title: str) -> str:
    return " ".join(str(title).replace("[", "(").replace("]", ")").split())[:110]
