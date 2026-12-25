"""The figures of the owner's own business beside a question for advice: "which is smarter for me, more mugs or more tile jobs?".

The brain compared both at the price of a mug, although the client's hourly rate stood three messages above (2026-12-24). What the books and the plan
hold is counted here and goes into that one turn, so that the advice is built on it. It stays on this computer like the books themselves.
"""
from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any

from app import own_books, plan_in_words
from app.logging import log_swallowed
from app.own_books import _SIGN, _Counted, _joined, _within, books
from app.said_period import said_period
from app.table_questions import shown

_log = logging.getLogger(__name__)
_MY_BUSINESS = re.compile(r"(?i)\b(?:my|our)\s+(?:\w+\s+)?(?:business|company|studio|shop|workshop|agency|firm|clients?|customers?|prices?|pricing|(?:hourly\s+|day\s+)?rates?|invoices?|profits?|income|revenue|sales|leads|(?:business\s+)?(?:plan|model))\b")
_ADVICE = re.compile(r"(?i)\?|\b(?:should|better|best|worth|advise|advice|recommend|suggest|smarter|wiser|focus|improve|grow|raise|lower|discount|more\s+(?:clients|customers|sales|money|profit)|what\s+(?:next|now)|next\s+step)\b")


def wanted(text: str, session: Any) -> bool:
    said = " ".join(str(text or "").replace("’", "'").split())
    if not said or len(said.split()) > 90 or _ADVICE.search(said) is None:
        return False
    return _MY_BUSINESS.search(said) is not None or bool(own_books.lately(session) or plan_in_words.fresh(session, said)) and own_books._OWN.search(said) is not None


def _so_far(count: _Counted, label: str, words: str) -> str:
    period, parts = said_period(words, count.today), []
    for key, column, verb in (("income", "amount", "received"), ("expenses", "amount", "spent")):
        if key in count.held:
            total, number, _sums = count.sums(key, column, _within(period))
            parts.append(f"{total} {verb}" if number else f"nothing {verb}")
        else:
            parts.append(f"nothing {verb}")
    if "hours" in count.held:
        hours = count.run(f"SELECT sum(hours) AS hours FROM hours{_within(period)}").rows[0][0]
        parts.append(f"{shown(round(hours, 2))} hours worked" if hours else "no hours worked")
    return f"- {label}: {', '.join(parts)}."


def facts_note(text: str, session: Any, ledger: Any, today: date | None = None) -> str:
    """The figures for a question about the owner's business, or "" when it asks for none or nothing is known."""
    if ledger is None or not wanted(text, session):
        return ""
    try:
        return _note(session, ledger, today or date.today(), text)
    except Exception:
        log_swallowed(_log, "reading the books for a question about the business")
        return ""


def _note(session: Any, ledger: Any, today: date, text: str) -> str:
    lines: list[str] = []
    book = books(ledger) if ledger.path.is_file() else None
    if book is not None:
        rows = ledger.clients()["clients"]
        named = [f"{row['name']}" + (f" ({_rate(row)} an hour)" if row.get("rate_cents") else "") for row in rows[:8]]
        if usual := ledger.profile()["hourly_rate"]:
            lines.append(f"- Their usual rate: {shown(float(usual), _SIGN.get(unit := ledger.profile()['default_currency'], unit))} an hour.")
        if named:
            lines.append(f"- Clients: {', '.join(named)}{f' and {len(rows) - 8} more' if len(rows) > 8 else ''}.")
        if book.tables:
            count = _Counted(book, today)
            try:
                if {"income", "expenses", "hours"} & set(count.held):
                    lines += [_so_far(count, f"{today:%B %Y} so far", "this month"), _so_far(count, f"The year {today.year} so far", "this year")]
                if "invoices" in count.held and (waiting := count.sums("invoices", "still_owed", " WHERE still_owed > 0"))[1]:
                    late = count.sums("invoices", "still_owed", " WHERE status = 'overdue'")
                    lines.append(f"- Billed and not paid yet: {waiting[0]}" + (f", {late[0]} of it overdue." if late[1] else ", none of it overdue."))
                if "hours" in count.held and (unbilled := count.run("SELECT sum(hours) AS hours FROM hours WHERE billed = 'no'").rows[0][0]):
                    lines.append(f"- Worked and not billed yet: {shown(round(unbilled, 2))} hours.")
            finally:
                count.query.close()
    if open_entries := own_books.lately(session).get("open") or []:
        lines.append(f"- Told in this conversation and not noted yet: {_joined([str(one['words']) for one in open_entries])}.")
    plan = plan_in_words._filled((plan_in_words.fresh(session, text) or {}).get("assumptions")) or (plan_in_words._filled(ledger.business_model()["assumptions"]) if ledger.path.is_file() else {})
    if plan:
        lines.append(f"- The plan they talk about: {plan_in_words.in_words(plan)}.{_per_hour(plan)}")
    if not lines:
        return ""
    return ("The owner's own business, counted from their books and their plan just now:\n" + "\n".join(lines) +
            "\nBuild the advice on these figures and compare like with like (an hour with an hour, a month with a month). Name the figures that decide it. "
            "If one that would decide it is missing, say which one. Make none up, and claim no change to the books.")


def _rate(row: dict[str, Any]) -> str:
    return shown(row["rate_cents"] / 100, _SIGN.get(row["currency"], row["currency"]))


def _per_hour(plan: dict[str, Any]) -> str:
    """What one sale leaves, and what that is for an hour of work: the brain got such sums wrong."""
    price, costs, hours = float(plan.get("price") or 0), float(plan.get("direct_cost") or 0) + float(plan.get("acquisition_cost") or 0), float(plan.get("hours_per_sale") or 0)
    if not price:
        return ""
    sign, left = _SIGN.get(str(plan.get("currency") or ""), str(plan.get("currency") or "")), price - costs
    said = f" One sale leaves {shown(round(left, 2), sign)}" + (f" after {shown(round(costs, 2), sign)} of its own costs" if costs else "")
    if hours:
        said += f", for {shown(hours)} {'hour' if hours == 1 else 'hours'} of work: {shown(round(left / hours, 2), sign)} an hour"
    leads, buy = float(plan.get("monthly_leads") or 0), float(plan.get("conversion_percent") or 0)
    if leads and buy:
        sales = leads * buy / 100
        said += f". An average month has {shown(round(sales, 1))} sales, which leave {shown(round(sales * left - float(plan.get('fixed_cost') or 0), 2), sign)}{' after the fixed costs' if float(plan.get('fixed_cost') or 0) else ''}"
        if hours:
            said += f" and take {shown(round(sales * hours, 1))} hours"
    return f"{said}."
