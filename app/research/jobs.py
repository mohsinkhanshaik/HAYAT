"""Research that runs in the background and comes back when it is done.

A search used to run inside the turn that asked for it. Slow sources made
the turn look stuck, and a new message replaced the turn, so the answer was
thrown away when it finally arrived -- Mohsin saw HAYAT "start talking about
something else". Each search is now a job:

* it starts, and the turn waits a short while (``inline_seconds``); a quick
  answer is returned as usual;
* otherwise HAYAT says it is still searching and will come back, and the
  conversation carries on;
* when the job finishes -- or runs past ``timeout_seconds`` -- the result is
  delivered as its own message, in the window, the terminal and voice.

"Did you find anything?" is answered from these jobs, never from a guess.
"""
from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from typing import Any, Callable

from app.logging import log_swallowed
from app import concurrency

_log = logging.getLogger(__name__)


#: A request for a written piece, not only an answer: "... and write a detailed 2,000 word report with sources".
_LONG_FORM = re.compile(
    r"(?i)\b(?:write|draft|produce|prepare|compose)\b[^.?!]{0,40}?\b(?:(?P<words>\d[\d,]{1,6})[- ]words?\s+)?"
    r"(?:(?:detailed|full|long|in-depth|thorough|comprehensive)\s+)*(?P<kind>report|essay|article|paper|write-?up|"
    r"white\s?paper)\b")


def long_form_note(query: str) -> str:
    """Said before a lookup's summary when he asked for a written piece: the summary is not that piece.

    Live stress test, 2026-11-15: "Research the history of tea across five countries and write a detailed 2,000 word
    report with sources" came back as "I finished looking up ..." and six snippets, as if that were the report."""
    match = _LONG_FORM.search(" ".join(str(query or "").split()))
    if not match:
        return ""
    size = f"{match['words'].replace(',', '')}-word " if match["words"] else ""
    kind = match["kind"].lower()
    first = (size or kind)
    # "an essay", "an 800-word report", "a 2000-word report": the article goes by the sound of the next word.
    vowel = first[0] in "aeiou" or re.match(r"8|11-|18-|11\d\d-|18\d\d-", first) is not None
    return (f"You asked for {'an' if vowel else 'a'} {size}{kind}. What follows is a short summary of what the "
            f"sources I could check support; I have not written the {kind} itself.")


#: Search sources by their internal names, as the owner knows them.
_SOURCE_NAMES = {"duckduckgo_html": "DuckDuckGo", "duckduckgo": "DuckDuckGo", "bing_rss": "Bing", "bing": "Bing",
                 "google": "Google", "wikipedia": "Wikipedia", "searxng": "SearXNG", "brave": "Brave",
                 "mojeek": "Mojeek", "mwmbl": "Mwmbl", "europe_pmc": "Europe PMC", "ahmia": "Ahmia (onion index)",
                 # Job boards (app/jobs/sources.py)
                 "remoteok": "RemoteOK", "jobicy": "Jobicy", "himalayas": "Himalayas", "workingnomads": "Working Nomads",
                 "themuse": "The Muse", "arbeitnow": "Arbeitnow", "greenhouse": "Greenhouse", "lever": "Lever",
                 "ashby": "Ashby", "workday": "Workday", "workable": "Workable", "hnhiring": "Hacker News: Who is hiring?",
                 "company_boards": "Company career boards", "jobtech": "Arbetsförmedlingen JobTech",
                 "weworkremotely": "We Work Remotely", "remotefirstjobs": "Remote First Jobs", "fourdayweek": "4 Day Week",
                 "authenticjobs": "Authentic Jobs", "jobspresso": "Jobspresso", "devitjobs": "DevITjobs", "nhsjobs": "NHS Jobs",
                 "teachingvacancies": "Teaching Vacancies", "jobbank_ca": "Job Bank Canada", "pythonorg": "Python.org jobs",
                 "cryptojobslist": "Crypto Jobs List", "recruitee": "Recruitee", "personio": "Personio", "breezy": "Breezy HR",
                 "pinpoint": "Pinpoint", "teamtailor": "Teamtailor", "rippling": "Rippling", "bamboohr": "BambooHR",
                 "jooble": "Jooble", "jooble_in": "Jooble India", "adzuna": "Adzuna", "usajobs": "USAJOBS", "findwork": "Findwork",
                 "reed": "Reed", "jsearch": "JSearch", "google_jobs": "Google Jobs", "careeronestop": "CareerOneStop"}


#: What a site's status number means, in words.
_SITE_SAID = {"401": "wants a sign-in", "403": "refused to answer", "404": "has no such page", "410": "has taken that page away",
              "429": "asked for fewer requests"}


def plain_errors(error: str) -> str:
    """Provider failures as one sentence: which sources failed and why, said once.

    "duckduckgo_html: ConnectError: [WinError 10061] No connection could be made
    because the target machine actively refused it; bing_rss: ConnectError: ..."
    reached the owner verbatim on 2026-10-25.
    """
    import re

    text = " ".join(str(error or "").split())
    if not text:
        return ""
    pairs = []
    for part in re.split(r";\s+(?=[A-Za-z][\w .()-]{1,40}:\s)", text):
        source, sep, detail = part.partition(": ")
        if not sep or " " in source.strip() and source.strip().lower() not in _SOURCE_NAMES:
            source, detail = "", part
        pairs.append((source, detail))
    return plain_source_errors(pairs)


def plain_source_errors(pairs) -> str:
    """The same sentence from (source, error) pairs, for callers that already know each source's name.

    Parsing "Offline source: Request timed out" back out of one string lost
    multi-word names such as "Working Nomads" and "The Muse".
    """
    import re

    pairs = [(str(source or ""), " ".join(str(detail or "").split())) for source, detail in pairs]
    if not pairs:
        return ""
    reasons: dict[str, list[str]] = {}
    for source, detail in pairs:
        detail = re.sub(r"^(?:httpx\.)?[A-Z]\w*(?:Error|Exception|Timeout|Refused|Disallowed)\s*:\s*", "", detail)  # exception class
        detail = re.sub(r"^\[[a-z_]+;\s*route=\w+\]\s*", "", detail)  # diagnostic tag
        refused = re.search(r"(?:Client|Server) error '(\d{3})\b.*?' for url '\w+://([^'/?#]+)", detail)
        if refused:  # httpx's sentence, with a link to a developers' page (seen in the Web3 window, 24 December 2026)
            detail = f"the site {refused[2]} {_SITE_SAID.get(refused[1], 'has a fault of its own now' if refused[1] >= '500' else 'refused the request')} ({refused[1]})"
        elif closed := re.search(r"robots\.txt disallows retrieval: \w+://([^/?#\s]+)", detail):
            detail = (f"the site {closed[1]} closes this address to automatic readers (robots.txt). "
                      "Studios → Research access decides whether HAYAT may read such pages when you ask for them")
        elif re.search(r"WinError 10061|actively refused|connection_refused", detail):
            detail = "the connection was refused (the network, a firewall, or a Tor/proxy route that isn't running)"
        elif re.search(r"(?i)timed? ?out|ReadTimeout|ConnectTimeout", detail):
            detail = "it took too long to answer"
        elif re.search(r"(?i)getaddrinfo|Name or service not known|nodename nor servname|11001", detail):
            detail = "the address could not be looked up (no internet or DNS)"
        detail = detail.strip().rstrip(".")
        name = _SOURCE_NAMES.get(source.strip().lower(), source.strip().replace("_", " ")) if source else ""
        reasons.setdefault(detail, []).append(name)
    sentences = []
    for detail, names in reasons.items():
        named = [name for name in names if name]
        who = (" and ".join(named) if len(named) <= 2 else ", ".join(named[:-1]) + " and " + named[-1]) if named else ""
        # Our own reasons are already lower-case; a provider's keeps its capitals ("Tor is on ...").
        sentences.append(f"{who} failed: {detail}." if who else f"{detail[:1].upper() + detail[1:]}.")
    if len(reasons) == 1 and len(pairs) > 1 and sentences[0].count(" and ") >= 1:
        sentences[0] = "Every search source tried (" + sentences[0].split(" failed:")[0] + ") failed:" + sentences[0].split(" failed:")[1]
    return " ".join(sentences)


def access_section(result: Any) -> str:
    """Which sources refused HAYAT, why, and what was read instead (app/research/access_routes.py), or ""."""
    notes = (getattr(result, "trace", None) or {}).get("access") or []
    if not notes:
        return ""
    from app.research.access_routes import access_lines

    lines = access_lines(notes)
    return ("Sources that refused HAYAT:\n" + "\n".join(f"- {line}" for line in lines)) if lines else ""


def no_answer(job: Any) -> bool:
    """Whether the search ran, and nothing it read answers the question (a lost connection, a person or an onion search is another matter)."""
    from app.research.models import NOTHING_READ, NOTHING_VALIDATED

    return (job.status == "failed" and job.result is not None and job.person is None and job.public_data is None
            and not (job.onion or job.tor_web) and (NOTHING_READ in job.answer or NOTHING_VALIDATED in job.answer))


def nothing_answers_it(job: Any, from_memory: str = "") -> str:
    """What is told when no page answers the question: what was read, who refused, and what the brain itself is certain of.

    "I retrieved pages but could not validate any factual claim against their contents." was the whole reply to "Who scored the
    winning goal in the 1978 FA Cup Final?", though the brain knew parts of it (2026-12-22)."""
    read: dict[str, str] = {}
    for source in getattr(job.result, "sources", None) or []:
        if url := str(getattr(source, "final_url", "") or ""):
            read.setdefault(url, " ".join(str(getattr(source, "title", "") or "").split()) or url)
    shown = [f"- [{title.replace('[', '(').replace(']', ')')[:90]}]({url})" for url, title in list(read.items())[:4]]
    if len(read) == 1:
        parts = ["I looked this up, but the one page I could read doesn't answer it:\n" + shown[0]]
    elif read:
        parts = [f"I looked this up, but none of the {len(read)} pages I could read answers it"
                 + (", these among them" if len(read) > len(shown) else "") + ":\n" + "\n".join(shown)]
    else:
        parts = ["I looked this up, but found no page I could read that answers it."]
    if refused := access_section(job.result):
        parts.append(refused)
    if from_memory:
        parts.append(f"From memory, not checked on a page: {from_memory}")
    parts.append(("" if from_memory else "I won't guess at it. ")
                 + "Give me one more detail (a full name, a place, a year), or say \"search again\" and I'll try other sources.")
    return "\n\n".join(parts)


def compose_answer(query: str, asked: str, result: Any) -> str:
    """The sourced answer, how far to trust it, and -- for a book -- where copies are catalogued."""
    from app.research.catalogs import books_section
    from app.research.verdict import verdict

    parts = [str(getattr(result, "answer", "") or "").strip()]
    if getattr(result, 'trace', {}).get('person_scope') or getattr(result, 'trace', {}).get('public_data_scope'):
        return parts[0]  # its source-by-source identity limitations are already explicit
    try:
        parts.append(verdict(result))
    except Exception:
        log_swallowed(_log, "judging research claims")
    if getattr(result, 'trace', {}).get('onion_scope'):
        rounds = result.trace.get('search_rounds', [])
        coverage = [f"{item['provider']}: {item['status']} ({item['usable_results']} leads)"
                    for run in rounds for item in run.get('indexes', [])]
        if coverage:
            parts.append('Discovery coverage:\n' + '\n'.join(coverage))
        if getattr(result, 'errors', []):
            parts.append('Unavailable or blocked sources:\n' + '\n'.join(str(item)[:400] for item in result.errors[:8]))
        parts.append('Onion research requires Tor. Temporary evidence caches are removed, but local search history and transfer logs can retain request URLs.')
        return '\n\n'.join(part for part in parts if part)
    if getattr(result, 'trace', {}).get('tor_web_scope'):
        if getattr(result, 'errors', []):
            parts.append('Unavailable or blocked sources:\n' + '\n'.join(str(item)[:400] for item in result.errors[:8]))
        parts.append('Public internet sources through Tor; onion-only discovery is a separate mode. No direct fallback was used.')
        return '\n\n'.join(part for part in parts if part)
    parts.append(books_section(getattr(result, "trace", {}).get("catalogue_results", [])))
    return "\n\n".join(part for part in parts if part)


def diagnostics_text(job: Any) -> str:
    result = getattr(job, "result", None)
    if result is None:
        return plain_errors(getattr(job, "error", "")) if getattr(job, "error", "") else "No run diagnostics available."
    trace = getattr(result, "trace", {}) or {}
    metrics = getattr(result, "metrics", None)
    lines = [f"Outcome · {str(getattr(result, 'stop_reason', '')).replace('_', ' ')}"]
    if metrics is not None:
        lines.extend([
            f"Elapsed {metrics.total_ms / 1000:.2f} s · {metrics.searches} index searches · "
            f"{metrics.pages_retrieved} pages read · {metrics.cache_hits} cache hits",
            f"{getattr(metrics, 'http_requests', 0)} measured HTTP attempts · "
            f"{getattr(metrics, 'browser_navigations', 0)} browser navigations",
            f"{metrics.claims_supported} directly supported · {metrics.claims_disputed} disputed · "
            f"{metrics.claims_unsupported} unsupported claims",
        ])
        if getattr(metrics, "model_usage_reported", False):
            lines.append(f"Model usage · {metrics.model_input_tokens} input and {metrics.model_output_tokens} output tokens")
        elif metrics.model_calls:
            lines.append("The local model did not report token usage.")
    queries = [item.get("query", "") for item in trace.get("search_rounds", []) if isinstance(item, dict)]
    gaps = list(getattr(result, "knowledge_gaps", ()) or ())
    pages = []
    for source in (getattr(result, "sources", ()) or ())[:12]:
        # A source may be a SourceDocument or, in a result rebuilt from saved data, its dictionary.
        url = (source.get("final_url") or source.get("url")) if isinstance(source, dict) else getattr(source, "final_url", "")
        if url:
            pages.append(str(url))
    for label, items in (("Queries run", queries), ("Pages read", pages), ("Open questions", gaps),
                         ("Retrieval issues", [plain_errors(str(error)) for error in getattr(result, "errors", [])[:8]])):
        if items:
            lines.extend(("", label, *(f"• {item}" for item in dict.fromkeys(items) if item)))
    access = access_section(result)
    if access:
        lines.extend(("", access))
    return "\n".join(lines)


@dataclass
class ResearchJob:
    job_id: str
    query: str
    asked: str
    level: str
    started_at: str
    status: str = "running"            # running | done | failed | cancelled
    answer: str = ""
    confidence: float = 0.0
    sources: int = 0
    error: str = ""
    finished_at: str = ""
    delivered: bool = False
    overdue_noted: bool = False
    result: Any = field(default=None, repr=False)
    person: dict[str, str] | None = None
    public_data: dict[str, str] | None = None
    onion: bool = False
    tor_web: bool = False
    #: The question when a quicker way comes first: one value, name or date (app/research/quick_fact.py), or what published studies found
    #: (app/research/studies.py).
    fact: str = ""
    #: A reply told from memory that is compared with pages (app/research/details.Told). It is said in its own turn or not at all.
    told: Any = field(default=None, repr=False)
    #: Where he wants to be asked whether the answer is saved, "" for no file named, None for no such wish.
    offer_save: str | None = field(default=None, repr=False)
    _started: float = field(default_factory=time.monotonic, repr=False)
    _done: threading.Event = field(default_factory=threading.Event, repr=False)
    _cancel: threading.Event = field(default_factory=threading.Event, repr=False)
    _context: Any = field(default=None, repr=False)
    _delivering: bool = field(default=False, repr=False)

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self._started

    def to_dict(self) -> dict[str, Any]:
        data = {item.name: getattr(self, item.name) for item in fields(self)
                if item.name not in ('result', 'offer_save', 'told', '_started', '_done', '_cancel', '_context', '_delivering')}
        if self.person is not None:
            data['person'] = dict(self.person)
        if self.public_data is not None:
            data['public_data'] = dict(self.public_data)
        data["elapsed_seconds"] = round(self.elapsed, 1)
        return data


class ResearchJobs:
    def __init__(self, research: Callable[[], Any], *, deliver: Callable[[ResearchJob, str], None] | None = None,
                 inline_seconds: float = 20.0, timeout_seconds: float = 180.0, keep: int = 30,
                 events=None, failures=None, interlock=None) -> None:
        self.research = research
        self.deliver = deliver or (lambda job, text: None)
        self.inline_seconds = inline_seconds
        self.timeout_seconds = timeout_seconds
        self.keep = keep
        self.events = events
        self.failures = failures
        #: The tools' execution interlock (app/emergency.py). While Emergency stop is active no search starts: it
        #: cancelled the searches running when it was pressed, and one started a moment later used to run anyway.
        self.interlock = interlock
        self._jobs: list[ResearchJob] = []
        self._lock = threading.Lock()
        self._deliver_lock = threading.Lock()
        self._listeners: list[Callable[[ResearchJob], None]] = []

    # ------------------------------------------------------------ observers
    def add_listener(self, callback: Callable[[ResearchJob], None]) -> Callable[[], None]:
        self._listeners.append(callback)
        return lambda: self._listeners.remove(callback) if callback in self._listeners else None

    def _changed(self, job: ResearchJob) -> None:
        for callback in list(self._listeners):
            try:
                callback(job)
            except Exception:
                log_swallowed(_log, "notifying a research-job observer")

    def _publish(self, event: str, job: ResearchJob) -> None:
        if self.events is None:
            return
        from app.execution import current_context

        context = current_context()
        try:
            self.events.publish(event, "research", {"job_id": job.job_id, "status": job.status, "count": job.sources,
                                                    "query": "public research"},
                                turn_id=context.turn_id, session_id=context.session_id, task_id=job.job_id)
        except Exception:
            log_swallowed(_log, "recording research job status")

    # ------------------------------------------------------------ jobs
    def start(self, query: str, *, asked: str = "", level: str = "normal", person: dict[str, str] | None = None,
              public_data: dict[str, str] | None = None, onion: bool = False, tor_web: bool = False, fact: str = "", told: Any = None) -> ResearchJob:
        if self.interlock is not None:
            self.interlock.ticket()  # PermissionError while Emergency stop is active
        if (type(onion) is not bool or type(tor_web) is not bool or (onion and tor_web)
                or ((onion or tor_web) and (person is not None or public_data is not None))):
            raise ValueError('Choose onion research separately from person or registry searches.')
        if public_data is not None:
            if person is not None or set(public_data) != {'kind'} or public_data['kind'] not in ('all', 'datasets', 'publications', 'literature'):
                raise ValueError('Choose one public metadata kind: all, datasets or publications.')
            public_data = dict(public_data)
        if person is not None:
            from app.research.people import PersonRequest
            request = PersonRequest(**person)
            person = {'name': request.name, 'context': request.context, 'profile_url': request.profile_url}
            query = request.query
        job = ResearchJob(f"job-{uuid.uuid4().hex[:8]}", query, asked or query, level, datetime.now(UTC).isoformat())
        job.person = person
        job.public_data = public_data
        job.onion = onion
        job.tor_web = tor_web
        job.fact = "" if person is not None or public_data is not None or onion or tor_web else fact
        job.told = told
        with self._lock:
            self._jobs.append(job)
            del self._jobs[:-self.keep]
        from app.execution import current_context
        context = current_context()
        job._context = context
        self._publish("RESEARCH_STARTED", job)
        concurrency.thread(target=self._run, args=(job, context), name=f"hayat-research-{job.job_id}", daemon=True, context=concurrency.FRESH).start()
        concurrency.thread(target=self._watch, args=(job, context), name=f"hayat-research-watch-{job.job_id}", daemon=True, context=concurrency.FRESH).start()
        self._changed(job)
        return job

    def _run(self, job: ResearchJob, context=None) -> None:
        from app.execution import execution_scope
        from app.models.streaming import private_answer_stream

        # Every page and search this job makes is tagged with it, so its report can say what was sent out.
        with execution_scope(context=context, task_id=job.job_id), private_answer_stream(job._cancel):
            self._run_job(job)

    def _run_job(self, job: ResearchJob) -> None:
        try:
            manager = self.research()
            if job.tor_web:
                result = manager.research_tor_web(job.query, level=job.level)
            elif job.onion:
                result = manager.research_onion(job.query, level=job.level)
            elif job.person is not None:
                result = manager.research_person(**job.person, level=job.level)
            elif job.public_data is not None:
                result = manager.research_data(job.query, **job.public_data, level=job.level)
            else:
                from app.research.catalogs import looks_like_a_book

                options = {"_told": job.told} if job.told is not None else {"_catalog": True} if looks_like_a_book(job.query, job.asked) else {}
                if job.fact and job.told is None:
                    options["_fact"] = job.fact
                result = manager.research(job.query, level=job.level, remember=True, **options)
            if job.status == "cancelled":
                return
            answer = result.answer if job.told is not None else compose_answer(job.query, job.asked, result)
            from app.outbound import describe as outbound_lines, summary as outbound_summary

            activity = outbound_summary(task_id=job.job_id)
            if activity.get("nothing_sent") and getattr(result, "sources", None):
                sent = ["This research used public-source evidence."]
            else:
                sent = outbound_lines(activity)
            with self._lock:
                if job.status == "cancelled":
                    return
                job.result = result
                job.answer = answer.rstrip() + "\n\n" + " ".join(sent) if sent and answer else answer
                job.confidence = float(getattr(result, "confidence", 0.0) or 0.0)
                job.sources = len(getattr(result, "sources", []) or [])
                complete = getattr(result, 'complete', None)
                supported = complete is True if complete is not None else bool(job.answer)
                job.status = 'done' if job.answer and supported else 'failed'
                if job.status == 'failed':
                    job.error = '; '.join(str(item) for item in getattr(result, 'errors', [])[:2]) or 'The retrieved evidence did not establish a supported answer.'
                    if self.failures is not None and getattr(result, "errors", None):
                        from app.failures import FailureClass

                        self.failures.record(stage="research_retrieval", service="research",
                                             exception_message=job.error, failure_class=FailureClass.VERIFICATION_FAILED)
        except Exception as exc:
            with self._lock:
                if job.status != "cancelled":
                    log_swallowed(_log, "running a background research job", level=logging.WARNING)
                    job.status, job.error = "failed", f"{type(exc).__name__}: {exc}"
                    if self.failures is not None:
                        self.failures.from_exception(exc, stage="research")
        finally:
            job.finished_at = datetime.now(UTC).isoformat()
            if job.status != "cancelled":
                self._publish("RESEARCH_RESULT", job)
            job._done.set()
            self._changed(job)
            if job.status != "cancelled" and not job.delivered and job.told is None and self._handed_off(job):
                self._deliver(job)

    def _handed_off(self, job: ResearchJob) -> bool:
        """The turn stopped waiting (or was replaced), so the result needs its own message."""
        return job.elapsed >= self.inline_seconds or getattr(job, "_released", False)

    def _watch(self, job: ResearchJob, context=None) -> None:
        if job._done.wait(self.timeout_seconds):
            return
        if job.status == "running" and not job.overdue_noted:
            from app.execution import execution_scope
            job.overdue_noted = True
            with execution_scope(context=context, task_id=job.job_id):
                self.deliver(job, f"I'm still searching for \"{job.query}\". "
                                  "Say \"cancel the search\" to stop it.")

    def wait_inline(self, job: ResearchJob, *, still_wanted: Callable[[], bool] = lambda: True) -> bool:
        """Wait briefly for a quick answer. True when the search has ended and what came of it belongs into the turn: an answer, or why there is none (``result_text``).

        Stop reaches the search while its turn waits. The turn's stop events (app.models.streaming.cancel_events: the
        window's Stop reply, the cancel or correction that took the turn back, a cancelled task) are watched here; when
        one is set the search is cancelled and GenerationCancelled raised. The owner was never told it would go on, so
        it must not report back later. Before 2026-12-13 the turn waited out the whole inline wait (20 s) after Stop,
        and the search then reported back as a message of its own. A turn that only stopped waiting -- its time ran
        out, or it ended some other way -- hands the search to background delivery, as before.
        """
        from app.models.streaming import GenerationCancelled, cancel_events, cancelled

        stops = cancel_events()
        deadline = time.monotonic() + self.inline_seconds
        while time.monotonic() < deadline and not cancelled(stops):
            if job._done.wait(0.05):
                if job.status in ("done", "failed") and still_wanted() and not cancelled(stops):
                    job.delivered = True
                    return True
                break
            if not still_wanted():
                break
        if stops and not cancelled(stops) and not still_wanted():
            # A turn taken back is first marked ended, then its cancel event is set, in one step under the turn's lock
            # (app/turns.py TurnRecord.transition). That step gets its moment, so a taking back is not read as a
            # hand-off.
            settle = time.monotonic() + 0.05
            while not cancelled(stops) and time.monotonic() < settle:
                time.sleep(0.005)
        if cancelled(stops):
            self.cancel(job.job_id)
            raise GenerationCancelled("Response cancelled")
        self.release(job)
        return False

    def release(self, job: ResearchJob) -> None:
        """Hand a job to background delivery, including one that already finished."""
        job._released = True
        if job._done.is_set() and job.status != "cancelled" and job.told is None:
            self._deliver(job)

    def redeliver(self, job_id: str) -> None:
        """A turn returned the answer but was replaced before it was shown."""
        job = self.get(job_id)
        if job is not None and job._done.is_set():
            job.delivered = False
            self._deliver(job)

    def _deliver(self, job: ResearchJob) -> None:
        # The job finishing and the turn giving up can race; one message only.
        from app.execution import execution_scope

        with self._deliver_lock:
            if job.delivered or job._delivering:
                return
            job._delivering = True
        delivered = False
        try:
            with execution_scope(context=job._context, task_id=job.job_id):
                try:
                    self.deliver(job, self.result_text(job))
                except Exception as exc:
                    if self.failures is not None:
                        self.failures.from_exception(exc, stage="research_delivery", service="research")
                    log_swallowed(_log, "dispatching the research result")
                    return
                delivered = True
        finally:
            with self._deliver_lock:
                job.delivered = delivered
                job._delivering = False
        self._changed(job)

    def result_text(self, job: ResearchJob) -> str:
        if job.status == "done":
            note = long_form_note(job.asked)
            return job.answer + ("\n\n" + note if note else "")
        from app.research.network_diagnostics import failed_search_guidance

        # Search services that could not be reached are told as that, not as a question without an answer.
        if no_answer(job) and (job.sources or not failed_search_guidance(job.error)):
            return nothing_answers_it(job)
        if job.result is not None and job.answer and not (job.onion or job.tor_web or no_answer(job)):
            return job.answer
        if not job.sources:
            guidance = failed_search_guidance(job.error, tor_required=job.onion or job.tor_web)
            if guidance:
                return (f'I could not retrieve search evidence for "{job.query}".\n\n'
                        + guidance + '\n\nWhat went wrong: ' + plain_errors(job.error))
        if job.onion:
            return (f'No supported onion answer was retrieved for "{job.query}".\n\n'
                    + (job.answer or 'The configured providers returned no usable evidence.')
                    + '\n\nTry a specific service/organization or a known public v3 URL in Onion pages. '
                    'For a general topic such as AI, choose Tor web (public internet) in Searches; '
                    'it researches ordinary websites through Tor. Browse search opens the user-operated index. '
                    'Provider failure is not proof that no matching service exists.\nWhat went wrong: ' + plain_errors(job.error))
        if job.tor_web:
            return (f'No supported public-web answer through Tor was retrieved for "{job.query}".\n'
                    + (job.answer or plain_errors(job.error)) + '\nNo direct-network fallback was used. Try a more specific question or Browse search.')
        if job.sources and job.result is not None:
            uncovered = (getattr(job.result, "trace", {}) or {}).get("uncovered_sections") or []
            if uncovered and getattr(job.result, "claims", None):
                return (f"Research {job.job_id} found evidence for part of \"{job.query}\". "
                        f"Open questions include {', '.join(uncovered)}.\n\n{job.answer}")
            pages = ['- ' + str(source.final_url) + ' (retrieved ' + str(getattr(source, 'retrieved_at', 'unknown')) + ')'
                     for source in getattr(job.result, 'sources', [])[:8] if getattr(source, 'final_url', None)]
            return (f'I read {job.sources} source page(s) for "{job.query}", but could not establish a supported answer.\n\n'
                    + job.answer + ('\n\nPages actually read:\n' + '\n'.join(pages) if pages else '')
                    + '\n\nRetrieval is not a verified finding. Narrow the question or use search again.\nWhat went wrong: ' + plain_errors(job.error))
        refused = access_section(job.result) if job.result is not None else ""
        if refused:
            return (f"I couldn't find a reliable answer for \"{job.query}\".\n\n{refused}\n\n"
                    "Tell me more about what you're after, or say \"search again\" and I'll try different sources.")
        return "Research ended before a supported answer was available. See Searches for the error details."

    def cancel(self, job_id: str | None = None) -> ResearchJob | None:
        with self._lock:
            job = self.get(job_id) if job_id else next((item for item in reversed(self._jobs) if item.status == "running"), None)
            if job is None or job.status != "running":
                return None
            job.status = "cancelled"
            job._cancel.set()
        self._publish("RESEARCH_RESULT", job)
        job.finished_at = datetime.now(UTC).isoformat()
        job._done.set()
        self._changed(job)
        return job

    def get(self, job_id: str) -> ResearchJob | None:
        return next((job for job in self._jobs if job.job_id == job_id), None)

    def running(self) -> list[ResearchJob]:
        return [job for job in self._jobs if job.status == "running"]

    def recent(self, limit: int = 10) -> list[ResearchJob]:
        return list(reversed(self._jobs[-limit:]))

    def status_text(self) -> str:
        running = self.running()
        if running:
            lines = [f"Still searching: \"{job.query}\" ({job.job_id}, {int(job.elapsed)} s so far)." for job in running]
            return " ".join(lines) + " I'll tell you as soon as it's done."
        finished = [job for job in reversed(self._jobs) if job.status in {"done", "failed"}]
        if not finished:
            return ("I haven't searched for anything yet in this session. Tell me what to look up -- for example "
                    "\"search for Shams al-Ma'arif\" -- and I'll start right away.")
        latest = finished[0]
        return ("Here's what my last search found:\n\n" if latest.status == "done" else "") + self.result_text(latest)
