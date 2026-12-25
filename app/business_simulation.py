"""How likely a business plan is to pay for itself: its first year, played thousands of times.

The three scenarios of app/business_model.py say what happens when price and conversion are ten or twenty percent off.
They do not say how likely that is, how much money is needed before the first good month, or which number decides it. Here
every number the owner cannot set gets a range, each lead buys or does not buy as it comes, and the year is played
``RUNS`` times. A recorded paid pilot (app/business_pilot.py) moves the conversion from what was planned to what was seen:
the plan then counts as ``PLAN_COUNTS_AS`` leads against the pilot's.

The same plan gives the same figures every time (a fixed seed), and what would help is measured on the same runs, so the
difference is the change and not luck. Nothing here enters the accounting books.
"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

import numpy as np

from app.business_model import evaluate

RUNS = 4000
MONTHS = 12
#: How far each number may be off, to either side.
CERTAINTY = {"rough": 0.5, "fair": 0.25, "tested": 0.1}
#: The numbers that happen to the owner. The price is theirs to set, so it is not varied; what another price would do is measured.
VARIED = {"conversion_percent": "how many leads buy", "monthly_leads": "how many leads come", "hours_per_sale": "hours per sale",
          "direct_cost": "direct cost per sale", "acquisition_cost": "cost of winning a customer", "fixed_cost": "monthly fixed costs",
          "monthly_sales": "how many are sold", "start_cost": "what the start costs"}
#: A shop's sales are drawn as if this many people came by for each one who buys, so that months differ as they do over a counter.
PASS_BY = 10
#: A recorded pilot is weighed against the planned conversion as if the plan had been seen in this many leads.
PLAN_COUNTS_AS = 10
#: What to try, each on the same runs: (words, field, factor).
CHANGES = (("a price 10% higher, if as many still buy", "price", 1.1), ("one more buyer in every five", "conversion_percent", 1.2),
           ("20% more leads", "monthly_leads", 1.2), ("20% more sales", "monthly_sales", 1.2), ("20% less time per sale", "hours_per_sale", 0.8),
           ("20% cheaper to win a customer", "acquisition_cost", 0.8), ("20% lower fixed costs", "fixed_cost", 0.8))


def _percent(name: str, value: Any, high: float) -> float:
    try:
        number = float(str(value).strip().rstrip("%") or 0)
    except ValueError:
        raise ValueError(f"{name} must be a number.") from None
    if not 0 <= number <= high:
        raise ValueError(f"{name} must be between 0 and {high:g}.")
    return number


def _drawn(plan: dict[str, float], spread: float, pilot: tuple[int, int] | None, rng: np.random.Generator) -> dict[str, np.ndarray]:
    drawn = {}
    for field in VARIED:
        middle = plan.get(field, 0.0)
        if field == "conversion_percent" and pilot:
            leads, buyers = pilot
            share = min(max(middle / 100, 0.001), 0.999)
            drawn[field] = 100 * rng.beta(PLAN_COUNTS_AS * share + buyers, PLAN_COUNTS_AS * (1 - share) + leads - buyers, RUNS)
        else:
            low, high = middle * (1 - spread), middle * (1 + spread)
            values = rng.triangular(low, middle, high, RUNS) if high > low else np.full(RUNS, float(middle))
            drawn[field] = np.minimum(values, 100) if field == "conversion_percent" else values
    return drawn


def _year(plan: dict[str, float], drawn: dict[str, np.ndarray], repeat: float, growth: float, months: int, seed: int) -> dict[str, np.ndarray]:
    """Every run's year, month by month: sales, cash and profit after the owner's own time."""
    rng = np.random.default_rng(seed)
    served = np.zeros((RUNS, months))
    cash, profit = np.zeros_like(served), np.zeros_like(served)
    active = np.zeros(RUNS, dtype=np.int64)
    counted = plan.get("monthly_sales", 0) > 0                  # a shop: so many pieces a month, whatever its hours
    timed = plan["hours_per_sale"] > 0
    room = np.full(RUNS, 10 ** 9) if counted and not (timed and plan["capacity_hours"] > 0) else np.floor(plan["capacity_hours"] / drawn["hours_per_sale"] + 1e-9).astype(np.int64)
    asked, share = (PASS_BY * drawn["monthly_sales"], np.full(RUNS, 1 / PASS_BY)) if counted else (drawn["monthly_leads"], drawn["conversion_percent"] / 100)
    luck = rng.random((RUNS, months, 2))                       # the same luck for every what-if on this plan
    for month in range(months):
        leads = np.rint(asked * (1 + growth / 100) ** month).astype(np.int64)
        coming = _binomial(leads, share, luck[:, month, 0])
        back = _binomial(active, np.full(RUNS, repeat / 100), luck[:, month, 1])
        kept = np.minimum(back, room)
        new = np.minimum(coming, room - kept)
        sales = kept + new
        served[:, month] = sales
        cash[:, month] = (plan["price"] - drawn["direct_cost"]) * sales - drawn["acquisition_cost"] * new - drawn["fixed_cost"]
        profit[:, month] = cash[:, month] - (drawn["hours_per_sale"] * plan["hourly_value"] * sales if timed else plan["capacity_hours"] * plan["hourly_value"])
        active = sales
    return {"sales": served, "cash": cash, "profit": profit}


def _binomial(n: np.ndarray, p: np.ndarray, luck: np.ndarray) -> np.ndarray:
    """How many of ``n`` say yes, from one uniform number each, so that a small change of ``p`` changes little."""
    n, p = n.astype(float), np.clip(p, 0.0, 1.0)
    largest = int(n.max(initial=0))
    if largest <= 0:
        return np.zeros(len(n), dtype=np.int64)
    if largest <= 400:
        # The exact distribution, walked up from none: P(k+1) = P(k) * (n-k)/(k+1) * p/(1-p)
        q = np.where(p < 1, 1 - p, 1.0)
        chance = np.where(p < 1, q ** n, 0.0)
        reached, count = chance.copy(), np.zeros(len(n), dtype=np.int64)
        for k in range(largest):
            open_ = (luck > reached) & (k < n)
            if not open_.any():
                break
            count[open_] += 1
            chance = np.where(k < n, chance * (n - k) / (k + 1) * p / q, 0.0)
            reached = reached + chance
        return np.where(p >= 1, n, count).astype(np.int64)
    from statistics import NormalDist

    normal = np.array([NormalDist().inv_cdf(min(max(u, 1e-9), 1 - 1e-9)) for u in luck])
    return np.clip(np.rint(n * p + normal * np.sqrt(n * p * (1 - p))), 0, n).astype(np.int64)


def _ranks(values: np.ndarray) -> np.ndarray:
    order = np.argsort(values, kind="stable")
    ranks = np.empty(len(values))
    ranks[order] = np.arange(len(values))
    return ranks


def _deciders(drawn: dict[str, np.ndarray], outcome: np.ndarray) -> list[dict[str, Any]]:
    """Each number's share of how different the years came out (squared rank correlation); the rest is who happened to buy."""
    if np.ptp(outcome) == 0:
        return []
    shares = []
    for field, values in drawn.items():
        if np.ptp(values) > 0:
            shares.append({"field": field, "what": VARIED[field],
                           "share": float(np.corrcoef(_ranks(values), _ranks(outcome))[0, 1] ** 2)})
    rest = 1 - sum(item["share"] for item in shares)
    shares.append({"field": "", "what": "luck: who happens to buy", "share": rest})
    return [{**item, "share": round(item["share"], 3)} for item in sorted(shares, key=lambda item: -item["share"]) if item["share"] >= 0.02]


def simulate(assumptions: dict[str, Any], *, certainty: str = "fair", repeat_percent: Any = 0, growth_percent: Any = 0,
             pilot: dict[str, Any] | None = None, months: int = MONTHS, seed: int = 1) -> dict[str, Any]:
    """The odds of a plan: a month that covers everything, the target, the money needed first, and what decides it."""
    certainty = str(certainty or "fair").strip().casefold()
    if certainty not in CERTAINTY:
        raise ValueError(f"Say how sure the numbers are: {', '.join(CERTAINTY)}.")
    repeat = _percent("The share of customers who buy again each month", repeat_percent, 99)
    growth = _percent("The monthly growth of leads", growth_percent, 50)
    months = max(1, min(36, int(months)))
    base = evaluate(assumptions)
    plan = {key: float(value) for key, value in base["assumptions"].items() if key in _NUMBERS}
    currency = base["assumptions"]["currency"]
    counted = plan["monthly_sales"] > 0
    needed = (("price", "a price"), *(() if counted else (("monthly_leads", "leads per month"), ("conversion_percent", "the share of leads that buy"), ("capacity_hours", "delivery hours per month"))))
    missing = [words for key, words in needed if plan[key] <= 0]
    if missing:
        return {"business_simulation": True, "ready": False, "missing": missing, "assumptions": base["assumptions"]}
    seen = None
    if pilot and pilot.get("observations") and not counted:
        leads, buyers = (int(Decimal(str(pilot["observations"].get(key) or 0))) for key in ("leads", "customers"))
        seen = (leads, buyers) if leads > 0 else None
    rng = np.random.default_rng(seed)
    drawn = _drawn(plan, CERTAINTY[certainty], seen, rng)
    year = _year(plan, drawn, repeat, growth, months, seed + 1)
    settled = min(months - 1, 5) if repeat or growth else 0        # with returning customers the first month says little
    typical = year["profit"][:, settled]
    spent = drawn["start_cost"]
    running = np.cumsum(year["cash"], axis=1) - spent[:, None]
    deepest = np.minimum(running.min(axis=1), -spent)
    under = running < 0
    ahead_for_good = np.where(under.any(axis=1), months - np.argmax(under[:, ::-1], axis=1), 0)     # months with a hole in them
    paid_back = running[:, -1] >= 0
    points = lambda values, wanted=(10, 50, 90): [round(float(item), 2) for item in np.percentile(values, wanted)]
    covers = float((typical >= 0).mean())
    monthly = year["cash"].mean(axis=1)
    again = np.sort(np.divide(spent, monthly, out=np.full(RUNS, np.inf), where=monthly > 0))    # the months until the money of the start is back
    helps = []
    for words, field, factor in CHANGES:
        if plan[field] <= 0:
            continue
        changed_plan, changed = dict(plan), {key: values for key, values in drawn.items()}
        if field == "price":
            changed_plan["price"] *= factor
        else:
            changed[field] = np.minimum(drawn[field] * factor, 100) if field == "conversion_percent" else drawn[field] * factor
        there = _year(changed_plan, changed, repeat, growth, months, seed + 1)["profit"][:, settled]
        helps.append({"change": words, "field": field, "covers": round(float((there >= 0).mean()), 3),
                      "gain": round(float((there >= 0).mean()) - covers, 3), "middle_gain": round(float(np.median(there) - np.median(typical)), 2)})
    helps.sort(key=lambda item: (-item["gain"], -item["middle_gain"]))
    contribution = plan["price"] - plan["direct_cost"] - plan["hours_per_sale"] * plan["hourly_value"]
    worth = contribution / (1 - repeat / 100)
    counts, edges = np.histogram(typical, bins=min(24, max(1, len(np.unique(typical)))))
    return {
        "business_simulation": True, "ready": True, "runs": RUNS, "months": months, "currency": currency, "certainty": certainty,
        "spread_percent": round(CERTAINTY[certainty] * 100), "repeat_percent": repeat, "growth_percent": growth,
        "pilot": {"leads": seen[0], "customers": seen[1]} if seen else None,
        "conversion_percent": points(drawn["conversion_percent"]), "typical_month": settled + 1,
        "covers_costs": round(covers, 3), "reaches_target": round(float((typical >= plan["target_profit"]).mean()), 3) if plan["target_profit"] else None,
        "target": plan["target_profit"], "no_sale": round(float((year["sales"][:, settled] == 0).mean()), 3),
        "sales": points(year["sales"][:, settled]), "profit": points(typical),
        "year_cash": points(running[:, -1]), "money_first": round(-float(np.percentile(deepest, 10)), 2),
        "money_first_middle": round(-float(np.median(deepest)), 2), "paid_back": round(float(paid_back.mean()), 3),
        "ahead_from_month": int(np.median(ahead_for_good[paid_back])) + 1 if paid_back.any() else None,
        "sells": counted, "start_cost": plan["start_cost"], "start": points(-spent),
        "payback": [float(np.ceil(again[int(RUNS * at)])) if np.isfinite(again[int(RUNS * at)]) else None for at in (0.1, 0.5, 0.9)] if plan["start_cost"] else None,
        "path": [points(running[:, month]) for month in range(months)], "deciders": _deciders(drawn, year["profit"].sum(axis=1)),
        "helps": helps, "customer_worth": round(worth, 2), "win_cost": plan["acquisition_cost"],
        "histogram": {"counts": counts.tolist(), "edges": [round(float(edge), 2) for edge in edges]},
        "assumptions": base["assumptions"], "costs_known": any(plan[key] > 0 for key in ("direct_cost", "acquisition_cost", "fixed_cost", "hourly_value")),
        "basis": (f"{RUNS:,} played years. Every number except your price may be up to {round(CERTAINTY[certainty] * 100)}% off either way"
                  + (f"; the share of leads that buy comes from your pilot, with the plan counted as {PLAN_COUNTS_AS} more leads" if seen else "")
                  + ("; how many come in differs from month to month" if counted else "; each lead buys or does not") + ". Profit counts your own time at your hourly value, cash does not. Not counted: taxes, "
                    "late payment, seasons, competitors, and fewer buyers at a higher price. These are the odds of this plan as "
                    "written, not a forecast of the market."),
    }


_NUMBERS = ("price", "direct_cost", "acquisition_cost", "hours_per_sale", "hourly_value", "capacity_hours", "monthly_leads",
            "conversion_percent", "fixed_cost", "target_profit", "monthly_sales", "start_cost")


# ---------------------------------------------------------------------- in words
def odds(share: float) -> str:
    """0.38 -> "about 4 in 10 (38%)"; 0.02 -> "about 1 in 50 (2%)"."""
    if share >= 0.995:
        return "practically always (over 99%)"
    if share <= 0.005:
        return "practically never (under 1%)"
    if share < 0.15:
        return f"about 1 in {round(1 / share)} ({share * 100:.0f}%)"
    tenths = round(share * 10)
    return f"{'more than 9' if tenths > 9 else f'about {tenths}'} in 10 ({share * 100:.0f}%)"


def money(value: float, currency: str) -> str:
    """Whole money: a simulated month is not known to the cent."""
    size = f"{abs(value):,.0f}" if abs(value) >= 10 else f"{abs(value):.1f}".removesuffix(".0")
    return f"{'−' if value < 0 and size != '0' else ''}{size} {currency}"


def report_lines(value: dict[str, Any]) -> list[str]:
    if not value.get("ready"):
        return [f"Your business plan still needs {', '.join(value.get('missing') or ['its numbers'])} before I can play it through.",
                "Say for example “save my business model: price 150, leads 40, conversion 10, delivery hours 80, hours per sale 5”, for a shop "
                "“price 3, 90 sold a day, 26 days a month, 0.80 each to make, rent 1200, wages 2100”, or fill in Business → Business model."]
    cash = value["currency"]
    low, middle, high = value["profit"]
    no_costs, own = value.get("costs_known") is False, float((value.get("assumptions") or {}).get("hourly_value") or 0) > 0
    covers = ("- **No costs are in the plan, so no month in it can lose money.** Tell me your fixed costs a month and what an hour of your own time is worth, and the odds say something."
              if no_costs else f"- **A month covers everything, your own time included:** {odds(value['covers_costs'])}." if own else
              f"- **A month covers the costs in the plan:** {odds(value['covers_costs'])}. Your own hours aren't among them: tell me what one is worth to count them.")
    lines = [f"I went through your plan {value['runs']:,} times, each time with different luck" + (f", with your pilot's {value['pilot']['customers']} buyers from {value['pilot']['leads']} leads in it" if value["pilot"] else "") + ".",
             covers + (f" It reaches your target of {money(value['target'], cash)}: {odds(value['reaches_target'])}." if value["reaches_target"] is not None else ""),
             f"- **The middle month:** {money(middle, cash)}{' after your time' if own else ''}; eight months in ten fall between {money(low, cash)} and {money(high, cash)}."
             + (f" No sale at all: {odds(value['no_sale'])}." if value["no_sale"] > 0.005 else "")]
    first = value["money_first"]
    lines.append((f"- **Money you need first:** {money(first, cash)} is enough in nine years out of ten." if first > 0 else
                  "- **Money you need first:** none in nine years out of ten: sales pay the costs from the start.")
                 + (f" In the middle case the plan is in front for good from month {value['ahead_from_month']}."
                    if (value["ahead_from_month"] or 0) > 1 and first > 0 and not value.get("payback") else "")
                 + (f" It is still behind after {value['months']} months: {odds(1 - value['paid_back'])}." if value["paid_back"] < 0.995 else ""))
    if back := value.get("payback"):
        early, middling, late = back
        lines.append(f"- **The {money(value['start_cost'], cash)} spent at the start:** " + ("they don't come back in the middle case: an average month leaves nothing." if middling is None else
                     f"back after about {middling:.0f} {'month' if middling == 1 else 'months'} in the middle case; in the best tenth of the cases after {early:.0f}, in the worst tenth " + ("never." if late is None else f"after {late:.0f} or later.")))
    if value["deciders"]:
        lines.append("- **What decides it:** " + "; ".join(f"{item['what']} {item['share'] * 100:.0f}%" for item in value["deciders"][:4]) + ".")
    useful = [item for item in value["helps"] if item["gain"] >= 0.01][:3]
    if useful:
        lines.append("- **What would help most:** " + "; ".join(f"{item['change']} → {item['covers'] * 100:.0f}%" for item in useful)
                     + f" (now {value['covers_costs'] * 100:.0f}%).")
    elif value["helps"] and value["covers_costs"] < 0.5:
        lines.append("- **What would help:** none of these alone, tried one by one: "
                     + "; ".join(item["change"].split(",")[0] for item in value["helps"][:6]) + ". The plan needs a bigger change.")
    if value["repeat_percent"]:
        lines.append(f"- **A customer is worth** {money(value['customer_worth'], cash)} over all their purchases, after your time; winning one costs "
                     f"{money(value['win_cost'], cash)}.")
    if not value["pilot"]:
        lines.append("Nothing in this has been seen yet, it is all planned. " + ("A few market days or a week of orders taken in advance say more about the sales than any plan." if value.get("sells") else
                     "A paid pilot with 20 to 40 leads (Business model → Check paid pilot) replaces the most uncertain number with a real one."))
    lines.append(value["basis"])
    return lines


# ---------------------------------------------------------------------- chat
TOOL_NAME = "business_model_simulate"
_LEAD = r"^(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:please\s+)?(?:(?:can|could|would)\s+(?:you|u)\s+)?(?:please\s+)?"
_PLAN = r"(?:my|the|this|our)\s+(?:business(?:\s+(?:plan|model|idea))?|plan|company|start-?up)"
_ASKS = re.compile(
    _LEAD + r"(?:"
    rf"(?:simulate|play\s+through|stress[\s-]?test|monte[\s-]?carlo)\s+{_PLAN}"
    rf"|run\s+(?:a\s+)?(?:monte[\s-]?carlo(?:\s+simulation)?|simulation)s?\s+(?:on|of|for)\s+{_PLAN}"
    rf"|how\s+(?:likely|probable)\s+is\s+(?:it\s+(?:that\s+)?)?{_PLAN}\s+(?:will\s+|to\s+|can\s+|ever\s+)*(?:be\s+|makes?\s+|making\s+|turns?\s+|cover\w*\s+|succeeds?|survives?|works?|pays?|breaks?)[^?.!]*"
    rf"|how\s+(?:likely|probable)\s+(?:am\s+i|are\s+we)\s+to\s+(?:make\s+(?:money|a\s+profit)|break\s+even|earn\s+(?:money|something))\s+with\s+{_PLAN}[^?.!]*"
    rf"|(?:is|are)\s+(?:{_PLAN}|my\s+(?:business\s+)?numbers)\s+(?:realistic|viable|any\s+good|good\s+enough|worth\s+it)[^?.!]*"
    rf"|what\s+(?:are|is)\s+(?:the\s+|my\s+|our\s+)?(?:odds|chances?|probability)\s+(?:of|that|for|with)\s+{_PLAN}[^?.!]*"
    rf"|(?:will|would|does|can)\s+{_PLAN}\s+(?:be\s+profitable|make\s+(?:a\s+)?(?:profit|money)|break\s+even|cover\s+its\s+costs|pay\s+(?:for\s+itself|off))[^?.!]*"
    rf"|how\s+much\s+(?:money|cash|capital)\s+(?:do\s+i|will\s+i|would\s+i)\s+need\s+(?:up\s*front|first|in\s+advance|to\s+start)(?:\s+(?:for|with)\s+{_PLAN})?"
    r")\s*[?.!]*$", re.I)
_SURE = re.compile(r"(?i)\b(rough|fair|tested)\b")
_BACK = re.compile(r"(?i)\b(\d{1,2}(?:\.\d+)?)\s*(?:%|percent)\s+(?:of\s+(?:the\s+|my\s+)?customers\s+)?(?:come\s+back|return|stay|renew|repeat|buy\s+again)")


def simulation_request(text: str) -> dict[str, Any] | None:
    value = " ".join(str(text or "").split())
    if not value or len(value) > 240 or not _ASKS.match(value):
        return None
    sure, back = _SURE.search(value), _BACK.search(value)
    return {"tool": TOOL_NAME, "arguments": {**({"certainty": sure.group(1).lower()} if sure else {}),
                                             **({"repeat_percent": back.group(1)} if back else {})}}


def direct_plan(text: str, names: Any) -> dict[str, Any] | None:
    found = simulation_request(text)
    if not found or TOOL_NAME not in names:
        return None
    return {"description": "Play the saved business plan thousands of times and read off its odds.",
            **found, "expected": {"type": "tool_success"}, "max_retries": 0}


def report(history: list[dict[str, Any]]) -> str | None:
    from app.plan_in_words import played_lines

    for event in history or []:
        result = event.get("result") or {}
        if event.get("tool") == TOOL_NAME and result.get("success") and (event.get("verification") or {}).get("passed"):
            return played_lines(result.get("output") or {})
    return None
