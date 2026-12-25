"""Named examples in an explanation stay only when something HAYAT holds says so.

Asked "Explain what a Merkle mountain range is and when you'd use one instead of a Merkle tree" (hard probe,
2026-12-15), the brain was right about the structure and then named users it does not have: "MMRs gained prominence
through projects like Sia Skynet, Monero's confidential transaction commitments ..." and "(e.g., Monero's output
commitment scheme, CKB's cell inventory)". For a subject it knows only a little about, the brain fills the "who uses
it" slot with names that fit the field. Definitions and explanations go to the brain without a search
(docs/definitions-and-search-form-2026-12-13.md), so nothing had read those names before the owner did.

This reads a reply to an explanation for the projects, products, companies or users it names as examples of who uses
the subject: "X uses MMRs", "MMRs are used in X", "projects like X", "(e.g., X's ...)", "notable users include X",
and "- X: ..." under a line about who uses it. Each name stays only when something HAYAT already holds puts it in one
sentence with the subject: the knowledge store (searches it ran, the reference packs, pages it read and the answers it
gave from them; KnowledgeStore.names_near) or the owner's own words in the conversation. The rest are left out -- the
name from its list, the aside it sits in, or the sentence that only says it -- and one line says so and offers the
search that would check them ("yes" starts it). The reply's first sentence and a sentence that says what the subject
is never go whole. When the names are what was asked ("which projects use it?"), leaving them out would leave no
answer: they stay, and the reply first says which ones nothing backs.

Only the subject the question asks about is checked, and only names given as its users: "Bitcoin uses standard
Merkle trees" in an answer about Merkle mountain ranges is about something else, and "hash functions such as
SHA-256" names an instance of a kind, not a user. No model is asked anything: the reading is code (a few milliseconds)
and the support is one narrowed query of the local store, made only when a reply names users (about 0.1 s on the
owner's 176 MB store).
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Iterable

from app.logging import log_swallowed
from app.research.sentences import split_sentences

_log = logging.getLogger(__name__)

#: (names, terms) -> the names that something HAYAT holds puts in one sentence with one of the terms.
Support = Callable[[list[str], list[str]], Iterable[str]]

# ---------------------------------------------------------------------------------------------------------- subject

_ARTICLE = r"(?:(?P<art>a|an|the)\s+)?"
#: Where the subject of an explanation starts. After "how does" and "why do" it is followed by what it does ("avoid").
_DOES = re.compile(r"(?i)\b(?:how|why)\s+(?:does|do|did|is|are|can|could|would|should|was|were)\s")
_CUES = [re.compile(pattern, re.I) for pattern in (
    r"\bwhat(?:['’]s|\s+(?:exactly\s+)?(?:is|are|was|were))\s+" + _ARTICLE,
    r"\bwhat\s+(?=(?:a|an|the)\s)" + _ARTICLE,                       # "explain what a Merkle mountain range is"
    r"\bexplain\s+(?:to\s+me\s+)?(?:briefly\s+|simply\s+)?"
    r"(?!(?:what|how|why|when|where|whether|if|this|that|it|them)\b|the\s+difference\b)" + _ARTICLE,
    r"\bhow\s+(?:does|do|did|is|are|can|could|would|should)\s+" + _ARTICLE,
    r"\bwhy\s+(?:does|do|did|is|are|would|should|was|were)\s+" + _ARTICLE,
    r"\b(?:tell\s+me\s+about|describe|define|definition\s+of|meaning\s+of|overview\s+of|introduction\s+to|"
    r"intro\s+to)\s+" + _ARTICLE,
    r"\b(?:when|why)\s+(?:would|should|do|does|might|could)\s+(?:you|i|we|one|people|someone|anyone)\s+(?:ever\s+)?"
    r"(?:use|choose|pick|need|want|prefer)\s+" + _ARTICLE,
    r"\bdifference\s+between\s+" + _ARTICLE,
    r"\b(?:compare|comparing)\s+" + _ARTICLE,
)]
_PHRASE_WORD = re.compile(r"[^\W_][\w'’.+#/-]*")
#: Words a subject never ends with: "a Merkle mountain range is", "Docker used for".
_NOT_LAST = frozenset("""is are was were be been being and or but nor in on at of to for with by from as into than then
between work works working worked mean means do does did used use uses using actually exactly really compare compared
differ differs different instead rather versus vs better worse good bad like help helps need needs have has had that
which who when where why how it its they them their one ones me you i we he she so if please simply briefly anyway
again here there now today""".split())
#: A subject that names nothing to check examples of.
_NOT_A_SUBJECT = frozenset("""it this that these those they them one ones thing things difference differences point
purpose meaning idea deal problem reason way best same use uses time answer question something anything everything
he she you me us we all""".split())
#: A subject never starts with these: "what is on my screen", "explain about what you learned", "what are all ...".
_NOT_FIRST = frozenset("""on in at about of for with from to by into onto over under up down out off my your our his her
their its all any every each some both more most much many what which who whom how why when where whether this that
these those there here it they them you me us we i he she one ones such so very just only really also not no""".split())
#: An explanation asks about one thing; a long message with many requests is something else.
_LONGEST_QUESTION = 45
_MARKUP = re.compile(r"\*\*|__|`")


@dataclass
class Subject:
    """What the question asks about, as it wrote it, and how a text says it."""
    phrase: str
    article: str = ""
    #: Lower-case forms to find it by: "merkle mountain range", "merkle mountain ranges", "mmr", "mmrs".
    terms: list[str] = field(default_factory=list)
    #: Its own capitalised words ("merkle", "mmr"): never an example of it.
    proper: set[str] = field(default_factory=set)


def _plural_forms(phrase: str) -> list[str]:
    value = " ".join(phrase.lower().split())
    forms = [value]
    if re.search(r"(?:ss|us|is)$", value):
        forms.append(value + "es")
    elif value.endswith("ies"):
        forms.append(value[:-3] + "y")
    elif re.search(r"(?:ch|sh|x|ss)es$", value):
        forms.append(value[:-2])
    elif value.endswith("s"):
        forms.append(value[:-1])
    elif re.search(r"(?:ch|sh|x)$", value):
        forms.append(value + "es")
    elif re.search(r"[^aeiou]y$", value):
        forms.append(value[:-1] + "ies")
    else:
        forms.append(value + "s")
    return list(dict.fromkeys(form for form in forms if form))


def _said_in(form: str, text: str) -> bool:
    return bool(re.search(r"(?<![\w-])" + re.escape(form) + r"(?![\w-])", text, re.I))


def subject_of(question: str, answer: str = "") -> Subject | None:
    """The subject an explanation is about ("Merkle mountain range"), or None when the question asks to explain
    nothing in particular. Of the words after a cue, the longest run the answer repeats is the subject ("How does a
    Bloom filter avoid false negatives?" -> "Bloom filter"), else the run before the first word no subject ends with."""
    value = " ".join(str(question or "").split())
    plain = _MARKUP.sub("", str(answer or ""))
    if len(value.split()) > _LONGEST_QUESTION:
        return None
    starts = sorted(((match.end(), match.group("art") or "") for cue in _CUES for match in cue.finditer(value)),
                    key=lambda item: item[0])
    for start, article in starts:
        tail = re.split(r"[?!;:()\[\]\"“”]|[.,](?=\s|$)", value[start:], maxsplit=1)[0]
        words = _PHRASE_WORD.findall(tail)[:6]
        if not words or words[0].lower() in _NOT_FIRST:
            continue
        told = bool(_DOES.search(value[:start]))
        runs = [" ".join(words[:size]) for size in range(len(words), 0, -1)
                if words[size - 1].lower() not in _NOT_LAST and not re.search(r"['’]s?$", words[size - 1])
                and not any(word.lower() in {"and", "or", "vs", "versus"} for word in words[:size])
                and not _half_a_name(words, size, told)]
        # The answer to an explanation names what it explains; a run it never says is not its subject ("Rust's Pin"
        # is said as "Pin").
        phrase = next((run for run in runs if any(_said_in(form, plain) for form in _forms_of(run))), "")
        if not phrase or phrase.lower() in _NOT_A_SUBJECT or not re.search(r"[^\W\d_]{3,}|[A-Z]{2,}", phrase):
            continue
        return _with_aliases(Subject(phrase, article.lower()), plain)
    return None


def _half_a_name(words: list[str], size: int, told: bool) -> bool:
    """"Rosetta" is not what "What is the Rosetta Stone?" asks about, nor "Mary" what "Mary Celeste" does.

    A reply that says "the stone" and "found at Rosetta" ended "I've left out the examples I'd have given of who uses the Rosetta"
    (22 December 2026)."""
    if size >= len(words):
        return False
    here, after = words[size - 1], words[size]
    if here[:1].isupper() and after[:1].isupper():
        return True
    return size == 1 and not told and after.lower() not in _NOT_LAST


def _forms_of(phrase: str) -> list[str]:
    """How a text says the subject: singular and plural, and the thing owned in "Rust's Pin"."""
    forms = _plural_forms(phrase)
    owner = re.match(r".+?['’]s\s+(?P<head>\S.*)$", phrase)
    return forms + _plural_forms(owner.group("head")) if owner else forms


def _with_aliases(subject: Subject, answer: str) -> Subject:
    terms = _forms_of(subject.phrase)
    aliases = []
    for form in list(terms):
        # "A Merkle Mountain Range (MMR) is ...": the short name it is called by from then on.
        for found in re.finditer(r"(?<![\w-])(?i:" + re.escape(form) + r")\s*\(\s*([A-Z][A-Za-z0-9-]*[A-Z][A-Za-z0-9-]*)"
                                 r"\s*\)", answer):
            short = found.group(1)
            aliases.append(short[:-1] if short.endswith("s") and short[:-1].isupper() else short)
    if re.fullmatch(r"[A-Z]{2,8}s?", subject.phrase):
        # Asked "what is an MMR?": the long name the answer spells it out as, one capitalised word per letter.
        short = subject.phrase.rstrip("s")
        found = re.search(r"((?:[A-Z][\w-]*\s+(?:(?:of|and|the|for)\s+)?){1,9})\(\s*" + short + r"s?\s*\)", answer)
        if found:
            capitals = [word for word in found.group(1).split() if word[:1].isupper()]
            if len(capitals) >= len(short):
                aliases.append(" ".join(capitals[-len(short):]))
    for alias in aliases:
        terms += _plural_forms(alias)
    subject.terms = list(dict.fromkeys(term for term in terms if len(term) >= 2))
    proper = re.findall(r"[A-Z][\w.+#-]*", " ".join([subject.phrase, *aliases]))
    subject.proper = {re.sub(r"['’]s$", "", word).lower() for word in proper}
    return subject


#: The examples are what was asked: leaving them out would leave no answer.
_ASKS_FOR_EXAMPLES = re.compile(
    r"(?i)\bwho\s+(?:uses|is\s+using|are\s+using|has\s+adopted|adopted|relies\s+on|built)\b|"
    r"\bwhich\s+(?:\w+\s+){0,2}?(?:projects?|compan(?:y|ies)|products?|systems?|blockchains?|platforms?|apps?|"
    r"applications?|tools?|librar(?:y|ies)|frameworks?|services?|organi[sz]ations?|firms?|startups?|chains?|"
    r"networks?|coins?|wallets?|databases?|languages?|games?|websites?|sites?)\b|"
    r"\bexamples?\s+of\b|\bgive\s+(?:me\s+)?(?:some\s+|a\s+few\s+)?examples?\b|\bany\s+examples?\b|"
    r"\bname\s+(?:some|a\s+few|\d+|two|three|four|five)\b|"
    r"\breal[- ]world\s+(?:uses?|examples?|users?|projects?|applications?|deployments?|adoption)\b|"
    r"\b(?:list|name)\s+(?:the\s+)?(?:projects?|companies|users?|products?)\b|\bused\s+by\s+whom\b|"
    r"\bwhere\s+(?:is|are)\s+[^?]{1,60}?\s+used\b")


def asks_for_examples(question: str) -> bool:
    return bool(_ASKS_FOR_EXAMPLES.search(" ".join(str(question or "").split())))


# ----------------------------------------------------------------------------------------------------- the reading

#: One word of a name: "Monero", "CKB", "Node.js", "C++", "Kate-Zaverucha-Goldberg", "iPhone", "zkSync", "Web3".
_NAME_WORD = r"(?:[A-Z][A-Za-z0-9+#]*(?:[.\-][A-Za-z0-9+#]+)*|[a-z]{1,3}[A-Z][A-Za-z0-9]*)"
_NAME = _NAME_WORD + r"(?:\s+(?:" + _NAME_WORD + r"|\d+(?:\.\d+)*)){0,3}"
_OWNED = r"(?:['’]s(?:\s+[\w-]+){1,3}?)?"
#: Capitalised words that name nothing to check: sentence openers, kinds of thing, months, standards and techniques.
_NOT_A_NAME = frozenset("""the a an this that these those it its in on at by for from with as and or but so if when
while however although because both each most some many several sources source note yes no not today overall still
also even then there here they he she we you your their our what which who why how where unlike like since until
after before during instead rather yet thus therefore meanwhile mr mrs ms dr i all any every few other others another
such one two three four five first second third finally example examples use using used uses project projects system
systems company companies blockchain blockchains user users team teams tool tools app apps application applications
platform platforms service services network networks product products library libraries framework frameworks
database databases implementation implementations client clients wallet wallets exchange exchanges protocol protocols
language languages browser browsers engine engines organization organizations organisation organisations firm firms
startup startups vendor vendors provider providers customer customers design designs developer developers engineer
engineers people researchers banks governments miners nodes validators operators modern traditional standard typical
classic popular major large small big newer older early later real world real-world notably notable famous
well-known similarly additionally moreover furthermore historically originally initially currently recently prior
previously next last single multiple various different certain specific common general simple basic advanced key main
core primary important best good great better new old open public private free true false static dynamic think
imagine consider suppose compared comparison feature features structure proof deletion update step steps stage phase
part section summary conclusion tip warning caution option options case cases approach method methods idea ideas
concept concepts version versions type types kind kinds model models layer layers mode modes level levels
january february march april may june july august september october november december monday tuesday wednesday
thursday friday saturday sunday celsius fahrenheit kelvin ok okay everyone everybody nobody someone somebody anyone
anybody software hardware nothing everything something anything
api apis rest http https html css json xml yaml sql nosql tcp udp ip ipv4 ipv6 dns tls ssl ssh ftp smtp imap url uri
cpu gpu tpu ram rom ssd hdd usb os ui ux ai ml llm llms nlp iot pdf csv utf-8 ascii unicode rsa aes des sha sha-1
sha-2 sha-256 sha-3 md5 hmac ecdsa eddsa ed25519 jwt oauth saml ldap vpn lan wan wifi wi-fi gps nfc rfid bios uefi
raid nas san cdn dom ide sdk cli gui posix lru fifo lifo bfs dfs dag bst avl spv utxo pow pos bft pbft zk zkp snark
snarks stark starks kzg evm l1 l2 dao nft nfts defi dapp dapps p2p crdt crdts acid base cap orm mvc""".split())
#: A capitalised word before one of these is part of a concept's name ("Verkle trees", "Bloom filters", "Pedersen
#: commitments"), not a project.
_CONCEPT_HEAD = re.compile(
    r"\s+(?:trees?|tries?|filters?|hash(?:es|ing)?|functions?|signatures?|commitments?|proofs?|schemes?|algorithms?|"
    r"structures?|theorem|principles?|laws?|effects?|problems?|tests?|distributions?|numbers?|codes?|ciphers?|curves?|"
    r"transforms?|encodings?|formats?|notation|patterns?|methods?|approach(?:es)?|sorts?|graphs?|heaps?|lists?|"
    r"tables?|queues?|stacks?|machines?|consensus|clocks?|accumulators?|ranges?|mountains?)\b")
_MARKER = re.compile(r"(?i)(?:\b(?:such\s+as|including|incl\.|for\s+example|for\s+instance|notably|namely|"
                     r"especially|particularly|like)|(?<![\w.])e\.\s?g\.?)(?=[\s,:])[,:]?\s+")
#: What a list of examples is a list of, when the list is of users.
_CATEGORY = (
    r"(?:projects?|products?|compan(?:y|ies)|firms?|businesses|startups?|organi[sz]ations?|vendors?|"
    r"providers?|services?|platforms?|apps?|applications?|tools?|librar(?:y|ies)|frameworks?|databases?|"
    r"blockchains?|chains?|networks?|protocols?|cryptocurrenc(?:y|ies)|coins?|tokens?|wallets?|exchanges?|"
    r"clients?|implementations?|deployments?|users?|adopters?|customers?|teams?|browsers?|engines?|"
    r"operating\s+systems?|distributions?|distros?|games?|websites?|sites?|systems?|designs?|efforts?|"
    r"initiatives?|ecosystems?|rollups?|bridges?|solutions?|repositories|repos?|codebases?|programs?|languages?|"
    r"runtimes?|kernels?|servers?|stores?|ledgers?)")
_CATEGORY_WORD = re.compile(r"(?i)\b" + _CATEGORY + r"\b")
_SEPARATOR = re.compile(r"\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or|&)\s+")
#: Words that end a list item: the clause goes on.
_CLAUSE_WORD = re.compile(
    r"(?i)\s+(?:because|which|that|who|whom|where|when|while|whose|so|but|since|although|though|whereas|to|for|"
    r"with|thanks|due|as|use|uses|used|rely|relies|have|has|had|is|are|was|were|can|could|will|would|do|does|did|"
    r"store|stores|keep|keeps|in|on|at|by|from|into|via|through|making|allowing|letting|giving|enabling|helping)\b")
_ITEM_END = re.compile(r"\s*(?:[).;:!?]|—|–|\s-\s|$)")
#: After a comma these go on with the sentence, not with the list: "including Grin and Beam, use MMRs".
_AFTER_LIST = re.compile(
    r"(?i)(?:which|who|that|where|while|because|since|although|though|whereas|but|so|as|to|for|with|in|on|by|making|"
    r"allowing|giving|letting|helping|enabling|it|they|this|these|use|uses|used|rely|relies|have|has|had|is|are|was|"
    r"were|can|could|will|would|do|does|did|store|stores|keep|keeps|make|makes|let|lets|allow|allows|need|needs|"
    r"offer|offers|provide|provides|support|supports|rely|all|both|each|among|thanks|due)\b")
_NEGATION = re.compile(r"(?i)\b(?:not|never|no\s+longer|neither|nor|without|rather\s+than|instead\s+of)\b|n['’]t\b")
_CONTRAST_BEFORE = re.compile(r"(?i)\b(?:unlike|except|besides|other\s+than|rather\s+than|instead\s+of|not|nor)"
                              r"\s+(?:the\s+)?$")
#: Verbs that say a named thing uses the subject.
_USES = (r"(?:(?:also|now|already|still|heavily|famously|reportedly|internally|actually)\s+)?"
         r"(?:uses?|used|rel(?:y|ies|ied)\s+(?:up)?on|adopt(?:s|ed)?|employ(?:s|ed)?|implement(?:s|ed)?|"
         r"leverag(?:e|es|ed)|integrat(?:e|es|ed)|deploy(?:s|ed)?|utili[sz](?:e|es|ed)|builds?\s+on|"
         r"(?:is|are|was|were)\s+built\s+(?:on|around)|built\s+(?:on|around)|incorporat(?:e|es|ed)|"
         r"depend(?:s|ed)?\s+on|ha(?:s|ve|d)\s+(?:adopted|used|implemented|integrated|deployed)|"
         r"maintain(?:s|ed)?|keeps?|kept|stor(?:e|es|ed)|track(?:s|ed)?|commit(?:s|ted)?\s+to)")
#: "stores its outputs in an MMR": what it uses the subject for, then the subject.
_BRIDGE = r"(?:\s+(?:[\w'’-]+\s+){0,4}?(?:in|into|inside|with|using|via|through|as))?"
_PASSIVE = (r"(?:(?:is|are|was|were|has\s+been|have\s+been|gets|got|being)\s+)?"
            r"(?:(?:also|now|already|widely|notably|famously|heavily|mostly|primarily|commonly|best)\s+)?"
            r"(?:used|adopted|implemented|deployed|employed|utili[sz]ed|leveraged|integrated|found|featured|"
            r"popularized|popularised|pioneered|introduced|applied|relied\s+(?:up)?on)\s+(?:by|in|within|at|inside|"
            r"across)\s+(?:(?:the\s+)?(?:\w+\s+){0,2}?" + _CATEGORY + r"\s+(?:like|such\s+as|including)\s+)?")
_PRONOUN = (r"(?:it|them|they|(?:the|this|that|such\s+an?|such)\s+(?:concept|idea|structure|data\s+structure|"
            r"technique|approach|scheme|design|construction|pattern|method|mechanism|technology|primitive|"
            r"accumulator)s?)")
_INCLUDES = re.compile(
    r"(?i)\b(?:(?P<who>(?:(?:notable|well-known|famous|prominent|real[- ]world|known)\s+)?(?:users?|adopters?|"
    r"implementations?|deployments?)|projects\s+(?:using|that\s+use)\s+(?:it|them))|(?:notable\s+|well-known\s+)?"
    r"examples?)\s+(?:include|includes|included|are|were)\s*:?\s+|\bone\s+(?:notable\s+|well-known\s+|famous\s+|"
    r"prominent\s+)?(?:example|user|adopter|implementation)\s+is\s+")
#: A line above a list that says the list is of its users.
_USERS_LEAD = re.compile(
    r"(?i)\b(?:used\s+(?:by|in)|who\s+uses|users?|adopters?|adoption|real[- ]world|in\s+practice|in\s+the\s+wild|"
    r"in\s+production|notable|projects?|implementations?|deployments?|examples?\s+of\s+(?:use|users?|projects?)|"
    r"where\s+(?:it['’]?s|they['’]?re|it\s+is|they\s+are)\s+used)\b")
#: A line above a list about where the subject is used ("Common uses:", "Where it's used:"): what is under it is about
#: the subject, though it is not named there.
_USES_LEAD = re.compile(
    r"(?i)\b(?:(?:common|typical|real[- ]world|practical|popular|main|notable|key|everyday)\s+)?(?:uses|use\s+cases|"
    r"applications|users|adopters|deployments|implementations)\s*:?\s*$|\bwhere\s+(?:it['’]?s|they['’]?re|it\s+is|"
    r"they\s+are)\s+used\b|\bused\s+(?:by|in)\b|\bin\s+practice\b|\bin\s+the\s+wild\b|\bwho\s+uses\b")
#: "(BGP, Bitcoin - avoid querying peers ...)": names in brackets, then perhaps what they do with it.
_BRACKET = re.compile(r"\(\s*(?=(?:the\s+)?" + _NAME_WORD + r")")
#: A short name in capitals ("LRU", "BGP") in brackets is as often a technique as a user: not read there.
_SHORT_CAPITALS = re.compile(r"[A-Z0-9]{2,5}s?")
_BULLET = re.compile(r"^(?P<lead>\s*(?:[-*•]|\d{1,2}[.)])\s+)")
#: A sentence that leans on the one before it goes when that one goes.
_LEANS_BACK = re.compile(r"(?i)^\W*(?:(?:and|but|so|also)\s+)?(?:this|that|these|those|it|its|they|their|such|"
                         r"there|the\s+(?:latter|former|same))\b")
#: Longer than any sentence worth reading this way: a run-on "sentence" of a report is not one claim.
_LONGEST = 600
#: Longer than any sentence this check takes out whole: only a name or an aside goes from one.
_LONGEST_DROPPED = 400


@dataclass
class _Item:
    start: int
    end: int
    name: str = ""


@dataclass
class _Finding:
    kind: str                         # list | aside | bracket | use | passive | include
    items: list[_Item]
    #: What can go on its own when none of its names stays ("such as CKB", "(e.g., ...)"); None: the sentence goes.
    span: tuple[int, int] | None = None
    joiner: str = "and"
    verb: tuple[int, int] | None = None


class _Reader:
    """Reads one reply for named users of one subject."""

    def __init__(self, subject: Subject, answer: str) -> None:
        self.subject = subject
        terms = sorted(subject.terms, key=len, reverse=True)
        # "MMR-like structures" is the subject too (live probe, 2026-12-16: "certain Ethereum clients have adopted
        # MMR-like structures").
        named = (r"(?:(?:a|an|the|its|their|standard|such)\s+)?(?:" + "|".join(re.escape(term) for term in terms) +
                 r")(?:-(?:like|style|based|type))?")
        self.explicit = re.compile(r"(?<![\w-])(?i:" + named + r")(?![\w-])")
        # The subject said by name ("Merkle mountain ranges (MMRs)"), or by "it", "the concept", ... (then only where
        # it was named nearby).
        subj = (r"(?i:(?P<term>" + named + r"(?![\w-])(?:\s*\([^()]{1,30}\))?)|(?P<pronoun>" + _PRONOUN +
                r"(?![\w-])))")
        self.concept = re.compile(r"(?i)\b(?:the|this|that|such)\s+(?:concept|idea|structure|data\s+structure|"
                                  r"technique|approach|scheme|design|construction|pattern|method|mechanism|"
                                  r"technology|primitive|accumulator)s?\b")
        names = (r"(?P<names>(?:the\s+)?" + _NAME + _OWNED + r"(?:\s*,\s*(?:the\s+)?" + _NAME + _OWNED +
                 r")*(?:\s*,?\s+(?:and|or)\s+(?:the\s+)?" + _NAME + _OWNED + r")?)")
        # "Grin uses ...", and "Ethereum clients have adopted ...": a name and up to two words of what of it does so.
        self.active = re.compile(names + r"(?P<head>(?:\s+[a-z][\w-]*){0,2}?)\s+(?P<verb>(?i:" + _USES + r"))(?i:" +
                                 _BRIDGE + r")\s+" + subj)
        self.passive = re.compile(subj + r"\s+(?i:" + _PASSIVE + r")(?=" + _NAME_WORD + r"|the\s)")
        # "A Merkle mountain range is ...", "In Python, a decorator is ...": a sentence that says what the subject is
        # never goes whole, whatever it names.
        self.defines = re.compile(r"(?<![\w-])(?i:" + named + r")(?![\w-])(?:\s*\([^()]{1,30}\))?\s+"
                                  r"(?i:is|are|refers\s+to|means|describes)\b")
        self.name_at = re.compile(r"(?:the\s+)?(?P<name>" + _NAME + r")")
        # Words written with a capital in the middle of a sentence somewhere in the reply: names, not openers.
        self.capitalised = set(re.findall(r"(?<=[a-z0-9,;] )([A-Z][\w.+#-]*)", _MARKUP.sub("", answer)))

    def name(self, text: str, *, opens: bool = False) -> str:
        """The name in ``text``, or "" when it names nothing to check ("The", "Projects", "TCP", the subject itself).
        ``opens``: it starts the sentence, where a capital proves nothing unless the reply writes it so elsewhere."""
        words = [re.sub(r"['’]s$", "", word) for word in text.split()]
        while words and words[0].lower() in _NOT_A_NAME:
            words.pop(0)
            opens = False
        if not words or all(word.lower() in _NOT_A_NAME for word in words):
            return ""
        if any(word.lower() in self.subject.proper for word in words) or len(words[0]) < 2:
            return ""
        if opens and len(words) == 1 and not re.search(r"[A-Z].*[A-Z]|\d|[.+#]", words[0]) \
                and words[0] not in self.capitalised:
            return ""
        return " ".join(words)

    def items(self, text: str, start: int, *, named_by_verb: bool = False) -> tuple[list[_Item], str]:
        """The items of a list of examples that starts at ``start``, and the word that joins its last item.
        ``named_by_verb``: a singular verb follows ("Grin uses ..."), so a capital at the sentence's start is a name."""
        items: list[_Item] = []
        joiner = "and"
        position = start
        while len(items) < 8:
            found = self.name_at.match(text, position)
            name = self.name(found.group("name"), opens=position == 0 and not named_by_verb) if found else ""
            if found and name and not _CONCEPT_HEAD.match(text, found.end()):
                end = found.end()
                owner = re.match(r"['’]s((?:\s+[\w-]+){1,4}?)(?=\s*(?:,|\(|\band\b|\bor\b|[).;:!?]|—|–|$))", text[end:])
                if owner:
                    end += owner.end()
                aside = re.match(r"\s*\([^()]{1,80}\)", text[end:])
                if aside:
                    end += aside.end()
                items.append(_Item(position, end, name))
            else:
                if not re.match(r"(?:(?:a|an|the|many|several|various|other|some|most|its|their)\s+)?[a-z]",
                                text[position:]):
                    break
                stops = [spot.start() for spot in (_CLAUSE_WORD.search(text, position), _ITEM_END.search(text, position),
                                                   _SEPARATOR.search(text, position)) if spot is not None]
                end = min(stops) if stops else len(text)
                if end <= position:
                    break
                items.append(_Item(position, end, ""))
            separator = _SEPARATOR.match(text, items[-1].end)
            if separator is None or _AFTER_LIST.match(text, separator.end()):
                break
            if re.search(r"\bor\b", separator.group()):
                joiner = "or"
            position = separator.end()
        return items, joiner

    def findings(self, sentence: str, about_subject: bool, named_nearby: bool, *,
                 uses_lead: bool = False) -> list[_Finding]:
        """Every place in a sentence where named things are given as users of the subject.

        ``about_subject``: the line above (a heading, "Use an MMR when:", "Common uses:") is about the subject;
        ``named_nearby``: the paragraph names it, so an "it" here can be the subject; ``uses_lead``: the line above is
        about where it is used ("Common uses:"), so names in brackets under it are its users."""
        if len(sentence) > _LONGEST:
            return []
        found: list[_Finding] = []
        # Said of the subject: it is named in the sentence ("MMRs gained prominence through projects like ...", "the
        # concept appears in designs such as ...") or the line above is about it.
        mentions = about_subject or bool(self.explicit.search(sentence)) or bool(
            named_nearby and self.concept.search(sentence))
        for marker in _MARKER.finditer(sentence):
            word = marker.group().strip(" ,:").lower()
            before = sentence[:marker.start()]
            clause = re.split(r"[.;:!?]|—|\s–\s", before)[-1]
            category = bool(_CATEGORY_WORD.search(" ".join(clause.split()[-5:])))
            opened = before.rfind("(") > before.rfind(")")
            if word == "like" and not (category and re.search(r"\w\s*$", before)):
                continue
            if not (mentions or (opened and named_nearby)):
                continue                 # "platforms like Upwork" in a sentence about something else
            items, joiner = self.items(sentence, marker.end())
            named = [item for item in items if item.name]
            if not named:
                continue
            owned = any(re.match(r"[^,]*['’]s\s", sentence[item.start:item.end]) for item in named)
            if opened:
                # "(e.g., Monero's output commitment scheme, ...)" or "blockchains (e.g., Grin)" are users;
                # "polynomial commitment schemes (e.g., KZG)" and "quantization (e.g., Q2_K)" are instances of a kind.
                lead, inside = before[:before.rfind("(")], before[before.rfind("(") + 1:]
                if not (owned or (mentions and (_CATEGORY_WORD.search(" ".join(lead.split()[-3:]))
                                                or _CATEGORY_WORD.search(inside)))):
                    continue
                close = sentence.find(")", items[-1].end)
                found.append(_Finding("aside", items, (before.rfind("("), close + 1) if close != -1 else None, joiner))
                continue
            if not (category or re.search(_USES, clause, re.I)):
                continue
            tail = sentence[items[-1].end:]
            comma = re.search(r"\s*,\s*$", before)
            closing = re.match(r"\s*,", tail)
            if comma and closing:
                span = (comma.start(), items[-1].end + closing.end())
            elif re.match(r"\s*(?:[.;:!?]|—|–|$)", tail):
                span = (comma.start() if comma else len(before.rstrip()), items[-1].end)
            else:
                span = None
            found.append(_Finding("list", items, span, joiner))
        nearby = named_nearby or about_subject
        for match in self.active.finditer(sentence):
            if _NEGATION.search(match.group()) or _CONTRAST_BEFORE.search(sentence[:match.start()]) or (
                    match.group("pronoun") and not nearby):
                continue
            # "Grin uses ..." names one thing; "Developers use ..." speaks of many.
            headed = bool(match.group("head").strip())
            singular = not headed and bool(re.search(r"(?i)^(?:\w+\s+)?(?:\w+s|has|is|was)\b", match.group("verb"))) \
                and not re.search(r"(?i)\s(?:and|or)\s|,", match.group("names"))
            # "Grin and Monero wallets have adopted ...": a second name with a capital mid-sentence vouches for the first.
            listed = bool(re.search(r"(?:,|\s(?:and|or))\s+(?:the\s+)?[A-Z]", match.group("names")))
            items, joiner = self.items(sentence, match.start("names"), named_by_verb=singular or listed)
            items = [item for item in items if item.end <= match.end("names")]
            if any(item.name for item in items):
                # The verb agrees with "clients" in "Ethereum clients have adopted", not with the names.
                found.append(_Finding("use", items, None, joiner, None if headed else match.span("verb")))
        for match in self.passive.finditer(sentence):
            if _NEGATION.search(match.group()) or (match.group("pronoun") and not nearby):
                continue
            items, joiner = self.items(sentence, match.end())
            if any(item.name for item in items):
                found.append(_Finding("passive", items, None, joiner))
        for match in _INCLUDES.finditer(sentence):
            if not (mentions or (match.group("who") and nearby)):
                continue
            items, joiner = self.items(sentence, match.end())
            if any(item.name for item in items):
                found.append(_Finding("include", items, None, joiner))
        if uses_lead:
            # Under "Common uses:", "- Network protocols (BGP, Bitcoin - avoid querying peers ...)" names users. A word
            # alone in brackets ("(Estimated)", "(RTX 5060 Laptop GPU)") is a note, not a list of users.
            for bracket in _BRACKET.finditer(sentence):
                items, joiner = self.items(sentence, bracket.end())
                for item in items:
                    if _SHORT_CAPITALS.fullmatch(item.name):
                        item.name = ""
                close = sentence.find(")", items[-1].end) if items else -1
                said = re.match(r"\s*(?:$|(?P<what>[-–—:]\s))", sentence[items[-1].end:close]) if close != -1 else None
                if said is None or not any(item.name for item in items) or not (len(items) > 1 or said.group("what")):
                    continue
                found.append(_Finding("bracket", items, (bracket.start(), close + 1), joiner))
        # One place is read once: a list after "such as" that the passive rule also found is the same list.
        unique: list[_Finding] = []
        for finding in found:
            spans = {(item.start, item.end) for item in finding.items if item.name}
            if not any(spans & {(item.start, item.end) for item in other.items} for other in unique):
                unique.append(finding)
        return unique


# ------------------------------------------------------------------------------------------------------ the rewrite

#: "Grin and Beam use MMRs" -> "Grin uses MMRs" when one of the two goes.
_SINGULAR = {"use": "uses", "rely": "relies", "adopt": "adopts", "employ": "employs", "implement": "implements",
             "leverage": "leverages", "integrate": "integrates", "deploy": "deploys", "utilize": "utilizes",
             "utilise": "utilises", "build": "builds", "incorporate": "incorporates", "depend": "depends",
             "maintain": "maintains", "keep": "keeps", "store": "stores", "track": "tracks", "commit": "commits",
             "have": "has", "are": "is", "were": "was"}


def _joined(parts: list[str], joiner: str = "and") -> str:
    if len(parts) <= 2:
        return f" {joiner} ".join(parts)
    return ", ".join(parts[:-1]) + f" {joiner} " + parts[-1]


def _tidy(text: str) -> str:
    text = re.sub(r"\(\s*[,;]?\s*\)", "", text)
    text = re.sub(r"\s+([,.;:!?)])", r"\1", text)
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r",\s*,", ",", text)
    text = re.sub(r",(\s*[.;:!?])", r"\1", text)
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def _rewritten(sentence: str, findings: list[_Finding], unsupported: set[str]) -> str | None:
    """The sentence without its unsupported examples, or None when it should go as a whole."""
    edits: list[tuple[int, int, str]] = []
    for finding in findings:
        named = [item for item in finding.items if item.name]
        if not any(item.name in unsupported for item in named):
            continue
        kept = [item for item in finding.items if not (item.name and item.name in unsupported)]
        if any(item.name for item in kept) or (finding.kind == "bracket" and kept):
            if finding.kind == "use" and finding.verb and len(named) > 1 and len([i for i in kept if i.name]) == 1:
                start, end = finding.verb
                plural = re.search(r"\b(" + "|".join(_SINGULAR) + r")\b", sentence[start:end], re.I)
                if plural is not None:
                    edits.append((start + plural.start(1), start + plural.end(1), _SINGULAR[plural.group(1).lower()]))
                elif not re.search(r"\w+ed\b|\bkept\b|\bbuilt\b", sentence[start:end]):
                    return None
            edits.append((finding.items[0].start, finding.items[-1].end,
                          _joined([sentence[item.start:item.end].strip() for item in kept], finding.joiner)))
        elif finding.span is not None and (finding.kind in {"aside", "bracket"}
                                           or all(item.name for item in finding.items)):
            edits.append((finding.span[0], finding.span[1], ""))
        else:
            return None
    if not edits:
        return sentence
    for start, end, text in sorted(edits, key=lambda edit: edit[0], reverse=True):
        sentence = sentence[:start] + text + sentence[end:]
    return _tidy(sentence)


def _is_heading(line: str) -> bool:
    plain = _MARKUP.sub("", line).strip()
    if not plain or _BULLET.match(line) or plain.startswith("|"):
        return False
    return bool(re.match(r"#{1,6}\s", plain) or plain.endswith(":") or (
        len(plain.split()) <= 8 and not re.search(r"[.!?;,]$", plain) and plain[:1].isupper()))


@dataclass
class _Line:
    text: str
    sentences: list[str] = field(default_factory=list)
    found: dict[int, list[_Finding]] = field(default_factory=dict)
    #: Sentences that never go whole: the reply's first (its direct answer) and any that says what the subject is.
    whole: set[int] = field(default_factory=set)
    lead: str = ""                     # the bullet's mark, kept when the line's text changes
    bullet_name: str = ""              # "- Grin: ..." under a line about who uses it


def _read(answer: str, reader: _Reader) -> list[_Line]:
    lines = [_Line(text) for text in str(answer or "").split("\n")]
    fenced = False
    lead_line = ""
    previous = ""
    answered = False                   # the reply's first sentence has been read
    for line in lines:
        raw = line.text
        if raw.strip().startswith("```"):
            fenced = not fenced
            continue
        if fenced or raw.strip().startswith("|") or not raw.strip():
            continue
        if _is_heading(raw):
            lead_line = previous = raw
            continue
        bullet = _BULLET.match(raw)
        if not bullet:
            lead_line = raw if raw.rstrip().endswith(":") else ""
        line.lead = bullet.group("lead") if bullet else ""
        # An item that ends with ":" leads the items under it: in a quick reply run together, "4. To check membership:
        # verify all k bit positions are 1 Common uses:" heads the uses (live probe, 2026-12-16).
        leads_next = bool(bullet) and _MARKUP.sub("", raw).rstrip().endswith(":")
        body = _MARKUP.sub("", raw[len(line.lead):])
        lead_plain = _MARKUP.sub("", lead_line)
        uses = bool(lead_plain and _USES_LEAD.search(lead_plain))
        about = uses or bool(lead_plain and reader.explicit.search(lead_plain))
        if bullet and lead_plain and _USERS_LEAD.search(lead_plain) and (
                about or reader.explicit.search(body) or reader.explicit.search(_MARKUP.sub("", previous))):
            head = re.match(r"(?P<name>" + _NAME + r")\s*(?:[:–—(]|\s-\s)", body)
            name = reader.name(head.group("name")) if head else ""
            if name and not _CONCEPT_HEAD.match(body, head.end("name")):
                line.bullet_name = name
                previous = raw
                continue
        nearby = bool(reader.explicit.search(body) or reader.explicit.search(_MARKUP.sub("", previous)))
        line.sentences = [part.strip() for part in split_sentences(body) if part.strip()]
        for index, sentence in enumerate(line.sentences):
            found = reader.findings(sentence, about, nearby, uses_lead=uses)
            if found:
                line.found[index] = found
            if (index == 0 and not answered) or reader.defines.search(sentence):
                line.whole.add(index)
        answered = answered or bool(line.sentences)
        if leads_next:
            lead_line = raw
        previous = raw
    return lines


def _names(lines: list[_Line]) -> list[str]:
    names = []
    for line in lines:
        if line.bullet_name:
            names.append(line.bullet_name)
        for found in line.found.values():
            names += [item.name for finding in found for item in finding.items if item.name]
    return list(dict.fromkeys(names))


def _apply(lines: list[_Line], unsupported: set[str]) -> tuple[str, set[str]]:
    """The reply without the unsupported examples, and the names that went from it."""
    out: list[str | None] = []
    removed: set[str] = set()
    for line in lines:
        if line.bullet_name:
            gone = line.bullet_name in unsupported
            out.append(None if gone else line.text)
            removed |= {line.bullet_name} if gone else set()
            continue
        if not line.found:
            out.append(line.text)
            continue
        kept: list[str] = []
        leaning = changed = False
        for index, sentence in enumerate(line.sentences):
            if leaning and _LEANS_BACK.match(sentence):
                continue                 # "Grin uses an MMR for its outputs. This lets ...": about Grin too
            leaning = False
            found = line.found.get(index, [])
            names = {item.name for finding in found for item in finding.items if item.name in unsupported}
            new = _rewritten(sentence, found, unsupported) if found else sentence
            if new is None and (len(sentence) > _LONGEST_DROPPED or index in line.whole):
                # A run-on "sentence" is more than one claim, and the direct answer or a definition is worth more than
                # the name in it: it stays as it is.
                new = sentence
                names = set()
            if new is None or not re.search(r"\w", new):
                changed = True
                removed |= names
                # Only a sentence whose subject was the example takes the next one about it along.
                leaning = any(finding.kind == "use" for finding in found
                              if any(item.name in unsupported for item in finding.items))
                continue
            if new != sentence:
                changed = True
                removed |= names
            kept.append(new)
        out.append(line.text if not changed else (line.lead + " ".join(kept)) if kept else None)
    # A heading or a lead line whose whole section went goes too: a heading's section runs to the next heading, a
    # lead line's ("Notable projects that use it:") to the end of the list under it.
    for index, line in enumerate(lines):
        if out[index] is None or not _is_heading(line.text):
            continue
        lead = _MARKUP.sub("", line.text).rstrip().endswith(":")
        below = []
        for later in range(index + 1, len(lines)):
            text = lines[later].text
            if text.strip() and (_is_heading(text) or (lead and not _BULLET.match(text) and below)):
                break
            if text.strip():
                below.append(later)
        if below and all(out[later] is None for later in below):
            out[index] = None
    return re.sub(r"\n{3,}", "\n\n", "\n".join(item for item in out if item is not None)).strip(), removed


# ---------------------------------------------------------------------------------------------------------- check


@dataclass
class ExampleCheck:
    """What the check did to one reply."""
    text: str
    subject: str = ""
    kept: list[str] = field(default_factory=list)
    left_out: list[str] = field(default_factory=list)
    marked: list[str] = field(default_factory=list)
    #: The search that would check what was left out or marked ("Which projects use a Merkle mountain range?").
    search: str = ""
    milliseconds: float = 0.0

    @property
    def changed(self) -> bool:
        return bool(self.left_out or self.marked)

    def record(self) -> dict[str, object]:
        return {"subject": self.subject, "kept": self.kept, "left_out": self.left_out, "marked": self.marked,
                "ms": round(self.milliseconds, 1)}


#: Ends the note, so that "yes" starts the search (assistant._note_search_offer reads the offer).
OFFER = "Want me to search for them?"


def left_out_note(subject: Subject, *, some_kept: bool) -> str:
    if some_kept:
        return f"I've left out other examples I'd have given: nothing I've read backs them up. {OFFER}"
    what = f"{subject.article} {subject.phrase}".strip()
    return f"I've left out the examples I'd have given of who uses {what}: nothing I've read backs them up. {OFFER}"


def marked_note(names: list[str]) -> str:
    return ("Nothing I've read backs " + ("this name" if len(names) == 1 else "these names") + " up, so treat "
            + ("it" if len(names) == 1 else "them") + " as unverified: " + _joined(names) + ".")


def search_question(subject: Subject) -> str:
    return f"Which projects use {subject.article + ' ' if subject.article else ''}{subject.phrase}?"


def _mentioned(name: str, text: str) -> bool:
    return bool(text) and bool(re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", text, re.I))


def check(answer: str, question: str, support: Support | None, *, context: str = "") -> ExampleCheck:
    """``answer`` with the named examples of who uses the question's subject that nothing HAYAT holds supports left
    out (or, when the question asks for them, marked as unverified). ``support`` looks the names up; ``context`` is
    what the owner said and gave in this conversation: a name he brought up is his, not the brain's."""
    started = time.perf_counter()
    result = ExampleCheck(answer)
    subject = subject_of(question, answer) if support is not None and answer else None
    if subject is None:
        return result
    result.subject = subject.phrase
    reader = _Reader(subject, answer)
    lines = _read(answer, reader)
    names = [name for name in _names(lines) if not _mentioned(name, question) and not _mentioned(name, context)]
    if names:
        try:
            supported = {str(name) for name in support(names, list(subject.terms))}
        except Exception:
            log_swallowed(_log, "looking up the named examples of an explanation")
            return result
        unsupported = [name for name in names if name not in supported]
        result.kept = [name for name in names if name in supported]
        result.search = search_question(subject)
        if unsupported and asks_for_examples(question):
            result.marked = unsupported
            result.text = f"{marked_note(unsupported)}\n\n{answer.rstrip()}\n\n{OFFER}"
        elif unsupported:
            text, removed = _apply(lines, set(unsupported))
            if text and removed:
                result.left_out = [name for name in unsupported if name in removed]
                result.text = f"{text}\n\n{left_out_note(subject, some_kept=bool(result.kept))}"
            elif not text:              # nothing would be left: said plainly instead
                result.marked = unsupported
                result.text = f"{marked_note(unsupported)}\n\n{answer.rstrip()}\n\n{OFFER}"
    result.milliseconds = (time.perf_counter() - started) * 1000
    return result


def together(text: str, names: Iterable[str], terms: Iterable[str]) -> set[str]:
    """The names ``text`` puts in one sentence with one of the terms, not as a contrast ("unlike Monero, ...")."""
    names = [name for name in names if name]
    lowered = [term.lower() for term in terms if term]
    found: set[str] = set()
    if not names or not lowered:
        return found
    for sentence in split_sentences(str(text or "")):
        low = sentence.lower()
        if not any(re.search(r"(?<![\w-])" + re.escape(term) + r"(?![\w-])", low) for term in lowered):
            continue
        for name in names:
            if name in found:
                continue
            spots = list(re.finditer(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", sentence))
            words = [word for word in name.split() if len(word) >= 3]
            if not spots and len(words) > 1 and all(
                    re.search(r"(?<![\w-])" + re.escape(word) + r"(?![\w-])", sentence) for word in words):
                spots = list(re.finditer(r"(?<![\w-])" + re.escape(words[0]) + r"(?![\w-])", sentence))
            for spot in spots:
                before = sentence[max(0, spot.start() - 30):spot.start()]
                after = sentence[spot.end():spot.end() + 40]
                if _CONTRAST_BEFORE.search(before) or re.match(
                        r"(?i)\s+(?:does|do|did|is|are|was|were|has|have)\s*(?:not|n['’]t)\b|\s+(?:never|no\s+longer|"
                        r"lacks?)\b", after):
                    continue
                found.add(name)
                break
    return found
