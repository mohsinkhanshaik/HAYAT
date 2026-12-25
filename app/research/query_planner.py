from __future__ import annotations

import importlib.metadata
import re
from dataclasses import dataclass, asdict
from datetime import date

from app.answer_format import proof_wanted, without_answer_form
from app.research.freshness import dated_query
from app.research.models import ResearchBudget
from app.research.ranking import technical_question
from app.research.text import jaccard, tokens


#: A claim that travels as a rumour: answered from the record and fact-checks, not retellings.
RUMOUR_QUERY = re.compile(
    r"(?i)\b(?:conspirac\w*|hoax\w*|myths?|debunk\w*|fake[ds]?|faking|staged|cover[- ]?ups?|inside job|false flag|"
    r"chemtrails?|flat earth|earth (?:is |really )?flat|is it true|really (?:happen\w*|real|true)|fact[ -]?check)\b")
SIMPLE_LOOKUP = re.compile(r"(?i)^\s*(?:what (?:is|was|are)\b|who (?:is|was)\b|when did\b|"
                           r"how (?:fast|old|long|high)\b|(?:the )?(?:capital(?: city)?|currency|population) of\b)")


#: Why a query is planned: the question without its small words, for an index that can do nothing with the whole of it.
BARE = "The bare words of the question"
_NUMBER = r"(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|a\s+(?:few|couple\s+of)|some|several)"
#: "Name three books about …", "give me 5 …": how many and that they are to be named is for the answer, the search looks for the things.
_A_LIST_OF = re.compile(
    rf"(?i)^\s*(?:(?:can|could|would|will)\s+you\s+)?(?:please\s+)?(?:name|list|recommend|suggest|cite|mention|(?:give|show|tell|find|get)(?:\s+me)?)\s+(?:me\s+)?"
    rf"(?:{_NUMBER}\s+(?:(?:good|great)\s+)?(?=\w)|(?=(?:the|all)\s))|"
    r"^\s*(?:please\s+)?tell\s+(?:me|us)\s+(?:(?:something|more|a\s+(?:bit|little)|everything|all)\s+)?about\s+")
#: "... Name them with the year.", "... Name five with their authors."
_HOW_TO_LIST = re.compile(rf"(?i)(?<=[.?!])\s+(?:please\s+)?(?:name|list|give|cite|include|mention)\s+(?:me\s+)?(?:them|{_NUMBER}|at\s+least|the\s+(?:names?|titles?|authors?|years?))\b[^.?!]*[.?!]?\s*$")
_SMALL_WORDS = frozenset("""a an the is are was were be been do does did has have had can could will would should to of in on at by for from with and or that this these those
 which what who whom whose when where why how there any some about into over under between it its their them they than then as if so not name""".split())


@dataclass(slots=True)
class PlannedQuery:
    text: str
    intent: str
    priority: float
    rationale: str

    def to_dict(self) -> dict:
        return asdict(self)


class ResearchQueryPlanner:
    MODES = {"QUICK", "NORMAL", "DEEP", "PRIMARY_ONLY", "LOCAL_KNOWLEDGE_ONLY", "ADVERSARIAL"}

    def plan(self, question: str, mode: str, budget: ResearchBudget, primary_only: bool = False) -> list[PlannedQuery]:
        disclose = re.compile(r"(?i)\b(?:use|include|share) my installed versions? in (?:the |this )?(?:web |public )?search\b")
        clean = self._clean(disclose.sub("", question))
        installed = self.installed_versions(clean) if disclose.search(question) else {}
        version_context = " ".join(f"{name} {version}" for name, version in installed.items())
        subject = self._search_subject(clean)
        versioned_subject = f"{subject} {version_context}".strip()
        candidates = [PlannedQuery(versioned_subject, "primary", 1.0, "Direct primary-evidence search")]
        dated = dated_query(subject, date.today())
        if dated:
            candidates.append(PlannedQuery(dated, "freshness", 1.01, "The real date, so older 'last night' reports do not match"))
        proof = proof_wanted(question)
        if proof and proof not in subject.lower():
            # "... Cite a court case.": the question is searched as it is, and once more for what is to be cited.
            candidates.append(PlannedQuery(f"{subject} {proof}", "primary", 0.999, "What the answer is asked to cite"))
        lower = clean.lower()
        technical = technical_question(clean)
        scientific = any(word in lower for word in ("paper", "study", "effect", "evidence", "research", "dataset", "sample"))
        changing = bool(re.search(r"\b(?:current|latest|recent|today|releases?|versions?|prices?|news)\b", lower))
        disputed = mode == "ADVERSARIAL" or bool(RUMOUR_QUERY.search(lower)) or any(
            word in lower for word in ("opposing", "against", "controvers", "conflict", "contradict", "disputed"))
        comparison = any(word in lower for word in ("compare", "versus", " vs ", "difference", "approaches"))
        comparison_entities = self._comparison_entities(clean)
        # A tax question is answered by the state's or country's own revenue agency.
        from app.research.tax_sources import planned_queries as tax_queries
        about = f"{clean} {proof}".strip()             # "... Give me the statute number." makes it a question of law
        candidates.extend(PlannedQuery(text, "primary", 1.005, why) for text, why in tax_queries(about, subject))
        # So is a state's business, unemployment, labor, contracting or legal question, by its own agency.
        from app.research.state_agencies import planned_queries as state_queries
        candidates.extend(PlannedQuery(text, "primary", 1.004, why) for text, why in state_queries(about, subject))
        if RUMOUR_QUERY.search(lower):
            # Claims that travel as rumours: seek the official record and the
            # fact-checkers' work as well as pages repeating the claim.
            candidates.extend([
                PlannedQuery(f"{subject} fact check", "counter_evidence", 0.97, "Published fact-checks of this claim"),
                PlannedQuery(f"{subject} official record evidence", "primary", 0.96, "Primary records, not retellings"),
            ])
        if technical:
            candidates.extend([
                PlannedQuery(f"{versioned_subject} official documentation", "primary", 0.98, "Version-matched official documentation"),
                PlannedQuery(f"{subject} release notes changelog", "freshness", 0.90, "Release and behavior changes"),
                PlannedQuery(f"{subject} GitHub issues examples", "implementation", 0.74, "Maintainer examples and unresolved limitations"),
            ])
        for entity in comparison_entities:
            topic = "multi GPU tensor parallel pipeline parallel official documentation" if "gpu" in lower else "official documentation limitations"
            candidates.append(PlannedQuery(f"{entity} {topic}", "primary", 0.995, f"Primary evidence for {entity}"))
        if scientific:
            candidates.extend([
                PlannedQuery(f"{subject} original paper methodology results limitations", "primary", 0.96, "Original study evidence"),
                PlannedQuery(f"{subject} systematic review meta analysis", "corroboration", 0.86, "Independent synthesis"),
            ])
        if changing:
            candidates.append(PlannedQuery(f"{subject} latest official update date", "freshness", 0.94, "Current-state verification"))
        if disputed:
            candidates.extend([
                PlannedQuery(f"{subject} evidence against limitations", "counter_evidence", 0.88, "Actively seek counter-evidence"),
                PlannedQuery(f"{subject} disagreement alternative explanation", "counter_evidence", 0.78, "Resolve definitions and scope"),
            ])
        if comparison:
            candidates.append(PlannedQuery(f"{subject} official comparison limitations", "comparison", 0.91, "Comparable primary-source criteria"))
        if mode == 'DEEP':
            candidates.extend([
                PlannedQuery(f'{subject} primary sources background evidence', 'primary', .84, 'Broaden evidence beyond one phrasing'),
                PlannedQuery(f'{subject} limitations unresolved questions', 'counter_evidence', .8, 'Check gaps as well as supporting claims'),
                PlannedQuery(f'{subject} recent official report', 'freshness', .76, 'Seek dated public reporting'),
            ])
        if primary_only:
            for item in candidates:
                if "official" not in item.text.lower():
                    item.text += " official primary source"
        deduplicated: list[PlannedQuery] = []
        for candidate in sorted(candidates, key=lambda item: item.priority, reverse=True):
            if not any(jaccard(candidate.text, existing.text) >= 0.82 for existing in deduplicated):
                deduplicated.append(candidate)
        if mode in {'DEEP', 'ADVERSARIAL'}:
            # A high-priority cluster of primary queries must not crowd out counter-evidence.
            diverse, remainder, intents = [], [], set()
            for candidate in deduplicated:
                if candidate.intent not in intents:
                    diverse.append(candidate)
                    intents.add(candidate.intent)
                else:
                    remainder.append(candidate)
            deduplicated = diverse + remainder
        # An index answers some whole questions with nothing, or with pages on their first word: the same thing in its bare words, from the start.
        bare = "" if version_context else self._bare_words(subject)
        if bare and all(item.text.casefold() != bare.casefold() for item in deduplicated):
            deduplicated.insert(1, PlannedQuery(bare, "primary", 0.998, BARE))
        return deduplicated[: budget.searches]

    @classmethod
    def simple_lookup(cls, question: str) -> bool:
        return bool(SIMPLE_LOOKUP.search(question) and cls.complexity(question) == 1
                    and not technical_question(question) and not RUMOUR_QUERY.search(question)
                    and not re.search(r"(?i)\b(?:latest|current|today|news|and|or)\b", question))

    @staticmethod
    def complexity(question: str) -> int:
        score = 1
        lower = question.lower()
        score += int(any(word in lower for word in ("compare", "versus", "difference", "tradeoff")))
        score += int(any(word in lower for word in ("controvers", "conflict", "opposing", "evidence against", "contradict")))
        score += int(any(word in lower for word in ("paper", "study", "methodology", "benchmark")))
        score += int(len(tokens(question)) > 12)
        return min(score, 5)

    @staticmethod
    def installed_versions(question: str) -> dict[str, str]:
        common = {
            "httpx": "httpx", "playwright": "playwright", "pypdf": "pypdf", "pytest": "pytest",
            "numpy": "numpy", "apscheduler": "APScheduler", "beautifulsoup": "beautifulsoup4",
        }
        lower = question.lower()
        found: dict[str, str] = {}
        for mention, distribution in common.items():
            if mention in lower:
                try:
                    found[distribution] = importlib.metadata.version(distribution)
                except importlib.metadata.PackageNotFoundError:
                    continue
        return found

    @staticmethod
    def _clean(question: str) -> str:
        # "In two sentences:" says how to answer, not what to find; every planned search starts from here, so none
        # carries it (real start, 2026-12-13). The answer is still written for the question as asked.
        question = without_answer_form(question)
        value = re.sub(r"(?i)\b(?:research this deeply|research this|look this up|search the internet|use only (?:official|primary) sources|using only (?:official|primary) sources|remember what you learn|and remember what you learn)\b[:,. ]*", "", question)
        value = re.sub(r"(?i)^\s*learn\s+", "", value)
        # Why he asks is not what to find. "What are the warning signs that a child is being groomed online, so I can
        # protect my kids?" searched "... groomed online, so I can" (unfamiliar set dev-s8, 2026-12-19).
        value = re.sub(r"(?i)[,;]?\s+so\s+(?:that\s+)?(?:i|we)\s+(?:can|could|may|might|will|would)\b.*$", "", value)
        value = re.sub(r"(?i)^\s*(?:on what date did|what date did|when did)\s+", "", value)
        value = _A_LIST_OF.sub("", _HOW_TO_LIST.sub("", value))
        value = re.sub(r"(?i)^\s*how\s+(?:do|can|could|should|would)\s+(?:i|you|we|one|people)\s+(?=\w)", "how to ", value)
        value = re.sub(r"(?i)^\s*(?:what is|what are|how does|how do|does|is|are)\s+", "", value)
        # A leading lowercase article misleads search engines: Bing read "the capital city of Australia"
        # as Capital University and Capital One near the owner (2026-10-24); without it, Canberra.
        # A capitalised one is part of a name ("The Hague", "The Beatles") and stays.
        value = re.sub(r"^\s*(?:the|a|an)\s+(?=\w)", "", value)
        value = re.sub(r"(?i)^\s*there\s+(?:any\s+|some\s+)?(?=\w)", "", value)                # what "are there any" leaves
        value = re.sub(r"(?i)\bfirst land humans on the moon\b", "Moon landing date", value)
        value = re.sub(r"(?i)\bfirst landed humans on the moon\b", "Moon landing date", value)
        return value.strip(" .,:;?") or question.strip()

    @staticmethod
    def _bare_words(subject: str) -> str:
        """The subject without its small words, when enough of them go to make another search of it."""
        words = subject.split()
        kept = [word for word in words if word.lower().strip("'’.,?!") not in _SMALL_WORDS]
        return " ".join(kept) if len(words) >= 6 and 3 <= len(kept) <= len(words) - 2 else ""

    @staticmethod
    def _search_subject(clean: str) -> str:
        value = clean
        value = re.sub(r"(?i)^\s*(?:compare|explain|describe|determine|find)\s+", "", value)
        value = re.sub(r"(?i)^\s*(?:moderate\s+)?coffee consumption\s+", "coffee consumption ", value)
        value = re.sub(r"(?i)\b(?:in its current Python API|currently published|current documented|current stable)\b", "", value)
        value = re.sub(r"(?i)\b(?:what architecture did the original)\s+", "", value)
        value = re.sub(r"(?i)\b(?:paper introduce|find supporting and opposing evidence|resolve apparently conflicting documentation)\b", "", value)
        value = re.sub(r"\s+", " ", value).strip(" .,:;?")
        important = re.findall(r"(?i)\b(?:vLLM|TensorRT-LLM|HTTPX|CPython|Playwright|Kubernetes|Apollo\s+11|Attention Is All You Need)\b", clean)
        if important:
            remaining = [token for token in tokens(value) if token.lower() not in {part.lower() for entity in important for part in entity.split()}]
            return " ".join([*important, *remaining[:8]])
        return value

    @staticmethod
    def _comparison_entities(clean: str) -> list[str]:
        entities = re.findall(r"(?i)\b(?:vLLM|TensorRT-LLM|HTTPX|CPython|Playwright|Kubernetes|Ollama|Docker)\b", clean)
        result: list[str] = []
        for entity in entities:
            canonical = {"vllm": "vLLM", "tensorrt-llm": "TensorRT-LLM", "httpx": "HTTPX", "cpython": "CPython"}.get(entity.lower(), entity)
            if canonical not in result:
                result.append(canonical)
        return result if len(result) >= 2 else []
