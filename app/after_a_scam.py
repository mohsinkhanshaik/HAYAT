"""It has happened: a link opened, a password typed, money sent, a stranger on the computer. What to do now, in the order that counts.

The steps are those of the authorities, not a model's: the US Federal Trade Commission (https://consumer.ftc.gov/articles/what-do-if-you-were-scammed,
https://consumer.ftc.gov/consumer-alerts/2019/10/sim-swap-scams-how-protect-yourself), the UK's National Cyber Security Centre
(https://www.ncsc.gov.uk/collection/phishing-scams/what-to-do, https://www.ncsc.gov.uk/guidance/recovering-a-hacked-account), the UK's Payment Systems
Regulator for refunds of bank transfers (https://www.psr.org.uk/information-for-consumers/app-fraud-reimbursement-protections/), and StopNCII and Take It
Down for threatened pictures (https://stopncii.org/, https://takeitdown.ncmec.org/). All read on 2026-12-22. Who to report it to comes from
app/message_check.py, by country.
"""

from __future__ import annotations

import re

from app.message_check import REPORT, country_of

#: What happened, the most urgent first: how the reply calls it, and its steps ({bank} is filled in by country).
CASES: dict[str, tuple[str, tuple[str, ...]]] = {
    "remote": ("Somebody was let onto the computer", (
        "**Take it off the internet now**: Wi-Fi off or cable out. That ends their session.",
        "End and remove the program they used (AnyDesk, TeamViewer, Quick Assist, ScreenConnect and the like).",
        "From **another** device, change the passwords you used on this computer, first your email and your bank, and turn on two-step sign-in.",
        "Tell your bank if you opened its site while they watched.",
        "Back online, let me look: “scan my computer for viruses”, then “is my computer safe?”.")),
    "paid": ("Money was sent", (
        "**{bank}** Tell the bank it was fraud and ask them to stop the payment or call it back. The first hours count.",
        "Card: ask the card company for the money back. Gift card: call the number on the card, and keep card and receipt. App (PayPal, Venmo, Cash App): report it in the app. Crypto: tell the exchange; that money seldom comes back.",
        "Keep everything: messages, names, account numbers, the time.",
        "Whoever now offers to get the money back for a fee is the next scam.")),
    "card": ("Card or bank details were given away", (
        "**{bank}** Have the card blocked and a new one sent.",
        "Look through the last payments, small ones too: a thief tries a card with a small amount first.",
        "If a password or code went with it, change that as well.")),
    "code": ("A one-time code was given away", (
        "Somebody is signing in with it right now. **Open that account yourself and change its password**; choose “sign out everywhere”.",
        "If it was the bank's code: {bank_low}",
        "Was it WhatsApp's or another messenger's? Register your number in the app again: that throws them out. Warn your contacts.")),
    "sim": ("The phone lost its number", (
        "**Call your phone company from another phone now**: somebody may have moved your number to their SIM. Ask them to take it back.",
        "{bank} Whoever has your number gets its codes.",
        "When the number is yours again, change your passwords, email first, and use an authenticator app instead of codes by text.",
        "A dead zone or a broken SIM looks the same; if the phone company sees no change, it was that.")),
    "password": ("A password was given away", (
        "**Change it now** on the real site: type its address yourself, never use the link.",
        "Change it everywhere else you used it, too. That is what they try next.",
        "Turn on two-step sign-in, first for your email.",
        "New ones come from Studios → Security → Passwords, which also tells whether an old one is known to thieves.")),
    "account": ("An account was taken over", (
        "Start the provider's own recovery: open its help page yourself and look for “hacked account”.",
        "Back in: change the password, choose “sign out everywhere”, turn on two-step sign-in.",
        "In a mailbox, look at its forwarding and filters: thieves leave a rule there that keeps sending them your mail.",
        "Tell your contacts that messages from you may not be from you.",
        "Look through purchases and payments; if something is missing, tell your bank.")),
    "identity": ("Identity papers or numbers were given away", (
        "{identity}",
        "Watch for letters about accounts, loans or contracts you don't know, and dispute them at once in writing.",
        "A passport or identity card: tell the office that issued it; it can mark it as misused.")),
    "blackmail": ("Somebody threatens to share pictures", (
        "**Don't pay, and don't answer any more.** Paying brings the next demand. You have done nothing wrong; this is a crime against you, and it happens to very many people.",
        "Take screenshots of the threats and the profile, then block them. Don't delete anything yet.",
        "Real pictures: [StopNCII.org](https://stopncii.org/) (you are 18 or older) and [Take It Down](https://takeitdown.ncmec.org/) (you were under 18 in them) keep them off the big platforms, free of charge and without seeing them.",
        "A mail that claims to have filmed you and only quotes an old password has no film: it comes from a leak.",
        "Tell somebody you trust today. If you are under 18, tell an adult; you are not in trouble.")),
    "leaked": ("Your details were in a leak", (
        "See what was taken: ask the company through its own site, or look your address up on [haveibeenpwned.com](https://haveibeenpwned.com/).",
        "A password: change it there and everywhere else you used it. You can make a new one in Studios → Security → Passwords.",
        "Turn on two-step sign-in, first for your email: whoever has your mailbox can reset the rest.",
        "Expect calls and messages that know things about you, even months later. They know it from the leak, not from your bank. Paste one here and I'll check it.",
        "Card number in it? Ask your bank for a new card. Money gone? Call the bank now.")),
    "scammed": ("What to do first", (
        "Money, card or bank details: **{bank}** Say it was fraud.",
        "A password or a code: change it now on the real site, and wherever else you used it.",
        "They were on your computer: take it off the internet, then tell me.",
        "Stop answering them, keep their messages, and don't believe anyone who offers to get the money back for a fee.")),
    "link": ("A link was opened", (
        "You typed nothing and ran nothing? Close the page and you are done.",
        "Typed something there? Tell me what (a password, card details, a code) and I'll go on from there.",
        "Something was downloaded? Don't open it, delete it, then say “scan my computer for viruses”.",
        "On a work computer, tell your IT department now, even if nothing seems wrong.")),
}
#: What can be ticked in the Security window ("What did they get?"); the names are those of CASES.
CHOICES = {"card": "Card or bank details", "paid": "Money I sent", "remote": "Access to a computer", "password": "A password", "code": "A code from a text message", "account": "A whole account",
           "sim": "My phone number", "identity": "Passport, ID or tax number", "blackmail": "Pictures they threaten to share", "leaked": "My details were in a leak", "link": "Only a click on a link"}
_BANK = {"GB": "Call your bank now: 159 connects you to most of them.", "IN": "Call 1930 now, and your bank.", "": "Call your bank now, on the number on your card."}
_IDENTITY = {"US": "Report it at [IdentityTheft.gov](https://www.identitytheft.gov/); it writes a plan for exactly what was taken.",
             "GB": "Tell your bank, and ask the credit agencies (Experian, Equifax, TransUnion) to watch for new accounts in your name.",
             "": "Tell your bank, and ask your country's credit bureau to block new loans in your name."}
_WHERE = {"GB": "at reportfraud.police.uk or on 0300 123 2040 (in Scotland: 101).", "US": "at ReportFraud.ftc.gov.", "AE": "to the police on 901, or in Dubai Police's app and site (dubaipolice.gov.ae, eCrime).",
          "IN": "at cybercrime.gov.in or on 1930.", "": "to your country's police; your bank will ask for the report."}
_REFUND = ("Bank transfers between UK accounts are covered: your bank decides about a refund of up to £85,000, usually within five working days. Claim within 13 months; if they refuse, the Financial Ombudsman decides.")

_BAD = (r"(?:scam(?:s|med|mer|mers)?|fraud(?:sters?|ulent)?|phish(?:ing|ed|y)?|fake|hack(?:ed|ers?)?|thie(?:f|ves)|crook|criminal|suspicious|dodgy|shady|spoof(?:ed)?|bogus|imposters?|impostors?|con\s?(?:man|artist)|false\s+(?:site|website|shop|bank)|"
        r"strangers?\s+(?:on|who|from)|not\s+(?:really\s+)?(?:my\s+bank|from|genuine|real))")
_KIN = r"(?:mother|mum|mom|father|dad|parents?|wife|husband|partner|son|daughter|brother|sister|grand\w+|gran|nan|aunt|uncle|cousin|friend|girlfriend|boyfriend|boss|colleague|neighbou?r|client|employee|assistant|accountant)"
_ME = rf"(?:i|we|my\s+{_KIN}|he|she)"
_WHAT: tuple[tuple[str, str], ...] = (
    ("remote", rf"\b(?:someone|somebody|a\s+{_BAD}|{_BAD}|the\s+caller|they|he|she)\b.{{0,40}}\b(?:access(?:ed)?|control(?:led|s)?|took\s+over|remote(?:d|ly)?|connected\s+to)\b.{{0,40}}\b(?:computer|pc|laptop|screen|phone)\b|"
               rf"\b{_ME}\b.{{0,40}}\b(?:let|allowed|gave)\b.{{0,40}}\b(?:into|onto|on|access|control)\b.{{0,30}}\b(?:computer|pc|laptop|phone|screen)\b|\b{_ME}\b.{{0,30}}\binstalled\s+(?:anydesk|teamviewer|quick\s*assist|ultraviewer|rustdesk|screenconnect|supremo)\b"),
    ("paid", rf"\b{_ME}\b.{{0,40}}\b(?:sent|paid|transferred|wired|transfered|lost|bought)\b.{{0,60}}\b(?:money|\$|£|€|₹|aed|usd|gbp|dollars?|pounds?|euros?|dirhams?|rupees|gift\s+cards?|crypto|bitcoin|usdt|deposit|payment|savings|\d[\d,.]*k?)"),
    ("card", rf"\b{_ME}\b.{{0,40}}\b(?:gave|entered|typed|put\s+in|filled\s+in|shared|sent|told|submitted|provided)\b.{{0,40}}\b(?:card|cvv|iban|bank(?:ing)?\s+(?:details|account|info\w*|login)|account\s+number|credit\s+card|debit\s+card)\b"),
    ("code", rf"\b{_ME}\b.{{0,40}}\b(?:gave|shared|sent|told|read|entered|typed)\b.{{0,40}}\b(?:otp|one[- ]time|verification\s+code|security\s+code|(?:the|a|my)\s+code|(?:4|6|six|four)[- ]digit\s+code|2fa\s+code)\b"),
    ("sim", r"\b(?:my|the)\s+(?:phone|mobile|sim)\b.{0,40}\b(?:no|lost)\s+(?:signal|service|network)\b.{0,80}\b(?:bank|account|logged|password|code|sim|suddenly)|\bsuddenly\b.{0,20}\bno\s+(?:signal|service)\b.{0,80}\b(?:bank|account|logged|password|code)\b|"
            r"\bsim\s*-?\s*swap(?:ped)?\b.{0,40}\b(?:me|my|i|happened|victim)\b|\b(?:i|my\s+\w+)\b.{0,30}\bsim\s*-?\s*swap(?:ped)?\b"),
    ("password", rf"\b{_ME}\b.{{0,40}}\b(?:gave|entered|typed|put|filled\s+in|shared|sent|told|submitted|provided)\b.{{0,40}}\b(?:passwords?|log-?in(?:\s+details)?|credentials|pin)\b"),
    ("account", r"\b(?:someone|somebody|a\s+hacker|hackers?|they)\b.{0,30}\b(?:hacked|took\s+over|stole|got\s+into|broke\s+into|logged\s+into|is\s+(?:in|using))\b.{0,30}\b(?:my|our)\b.{0,30}\b(?:account|instagram|facebook|whatsapp|telegram|snapchat|tiktok|gmail|e-?mail|"
                r"outlook|twitter|x\s+account|linkedin|youtube|discord|steam|paypal|amazon)\b|\bmy\s+(?:\w+\s+){0,2}(?:account|instagram|facebook|whatsapp|telegram|snapchat|tiktok|gmail|e-?mail|outlook|twitter|linkedin|youtube|discord|steam|paypal|amazon)\s+"
                r"(?:\w+\s+){0,2}(?:hacked|hijacked|stolen|taken\s+over|compromised)\b"),
    ("identity", rf"\b{_ME}\b.{{0,40}}\b(?:gave|sent|shared|uploaded|entered|typed|told|submitted|provided)\b.{{0,40}}\b(?:passport|social\s+security|ssn|emirates\s+id|aadha?ar|national\s+insurance|id\s+card|identity\s+card|driv(?:er'?s|ing)\s+licen[cs]e|date\s+of\s+birth)\b"),
    ("blackmail", r"\b(?:someone|somebody|he|she|they|a\s+\w+|this\s+\w+|scammers?)\b.{0,40}\b(?:blackmail(?:s|ing|ed)?|threaten(?:s|ing|ed)?|extort(?:s|ing|ed)?)\b.{0,80}\b(?:photos?|pictures?|pics|videos?|nudes?|images?|me)\b|\bsextort(?:ion|ed)\b.{0,60}\b(?:me|my|i|happen\w*|victim|what)\b|"
                  r"\bbeing\s+(?:blackmailed|sextorted)\b"),
    ("leaked", r"\b(?:my|our)\s+(?:\w+\s+){0,2}(?:passwords?|data|details|e-?mail(?:\s+address)?|info(?:rmation)?|account|number)\s+(?:was|were|has\s+been|have\s+been|got|is|are|appeared|showed\s+up|turned\s+up)\s+(?:\w+\s+){0,2}"
               r"(?:leaked|breached|exposed|pwned|(?:in|part\s+of)\s+(?:a|the|an?other)\s+(?:\w+\s+){0,2}(?:leak|breach)|on\s+the\s+dark\s*web)\b|"
               r"\b(?:what|how)\b.{0,30}\b(?:do|handle|steps|respond|react)\b.{0,30}\b(?:after|if|when|about|to)\b.{0,40}\b(?:data\s+(?:breach|leak)|(?:data|password|details|email)\s+(?:was|were|is|are|has\s+been|have\s+been|got|gets)\s+(?:breached|leaked|stolen))\b"),
    ("scammed", rf"\b{_ME}\b.{{0,30}}\b(?:was|were|got|been|being|gotten|be|fell\s+for|think)\b.{{0,30}}\b(?:scammed|defrauded|phished|conned|ripped\s+off|tricked|(?:a|an|the|this)\s+(?:\w+\s+){{0,2}}(?:scam|fraud|con))\b(?!\s+(?:by|in|on|at)\s+the\s+(?:film|movie|book|game))"),
    ("link", rf"\b{_ME}\b.{{0,30}}\b(?:clicked|opened|tapped|followed|pressed)\b.{{0,30}}\b(?:link|attachment|site|page|email|qr)\b"),
)
#: These say by themselves that something bad happened; the others need a word like "scam" or "fake" beside them.
_PLAIN = {"remote", "account", "blackmail", "sim", "scammed", "leaked"}
#: Somebody asks as a business, a student or a reader of the news, not as the one it happened to.
_AS_COMPANY = re.compile(r"(?i)\b(?:compan(?:y|ies)|business(?:es)?|organi[sz]ations?|firms?|employers?|gdpr|regulators?|notify|customers?|hospitals?|governments?|policy|law|legally)\b")
_NOT_NOW = re.compile(r"(?i)\b(?:story|novel|essay|script|film|movie|write|poem|quiz|example|imagine|pretend|hypothetical\w*|explain\s+how|how\s+do\s+(?:scammers|hackers|criminals|thieves)|statistics|why\s+do\s+people)\b")


def what_happened(text: str) -> list[str]:
    """Which of CASES a message tells about ("I gave my card details to a fake site"), the most urgent first; [] when it is none."""
    raw = " ".join(str(text or "").replace("’", "'").split())
    if not 3 <= len(raw.split()) <= 90 or _NOT_NOW.search(raw):
        return []
    bad = re.search(rf"\b{_BAD}\b", raw, re.I)
    found = [name for name, pattern in _WHAT if (bad or name in _PLAIN) and re.search(pattern, raw, re.I)]
    if "leaked" in found and _AS_COMPANY.search(raw):
        found.remove("leaked")
    if "remote" in found and not bad and not re.search(r"(?i)\b(?:someone|somebody|stranger|caller|installed)\b", raw):
        found.remove("remote")
    return [name for name in CASES if name in found and not (name in ("link", "scammed") and len(found) > 1 and found != ["scammed", "link"])]


def reply(cases: list[str], country: str | None = None, most: int = 3) -> str:
    """The steps for what happened, with where to report it in the owner's country; at most ``most`` of the cases."""
    country = country_of("") if country is None else country
    bank = _BANK.get(country, _BANK[""])
    known = {"bank": bank, "bank_low": bank[0].lower() + bank[1:], "identity": _IDENTITY.get(country, _IDENTITY[""])}
    parts = ["If you only opened it, there is probably no harm done." if cases == ["link"] else "That happens to almost everyone who has accounts. What counts is what was in it." if cases == ["leaked"] else "I'm sorry that happened. Do these now, in this order." if cases != ["scammed"] else
             "I'm sorry that happened. What did they get from you: money, card details, a password, a code, your papers, or access to your computer? Tell me, and I'll go through it with you."]
    told = False                                    # the bank is called once
    for name in cases[:max(1, most)]:
        title, steps = CASES[name]
        written = []
        for step in steps:
            if "{bank}" in step and told:
                step = re.sub(r"\*\*\{bank\}\*\*\s*|\{bank\}\s*", "", step)
            told = told or "{bank}" in step
            if step:
                written.append(step.format(**known))
        parts.append(f"### {title}\n" + "\n".join(f"{at}. {step}" for at, step in enumerate(written, 1)))
    if "paid" in cases and country == "GB":
        parts.append(_REFUND)
    if cases == ["leaked"]:
        return "\n\n".join(parts)
    parts.append(f"**Report the message.** {REPORT.get(country, REPORT[''])[0]}" if cases == ["link"] else f"**Report it** {_WHERE.get(country, _WHERE[''])}")
    if cases not in (["link"], ["scammed"], ["leaked"]):
        parts.append("If they had more from you than that, tell me and I'll say what else to change. You can paste their message too: I'll look at what they were after.")
    return "\n\n".join(parts)
