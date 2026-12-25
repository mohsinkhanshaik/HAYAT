"""World prices in one table: metals, energy, farm goods, currencies and share indexes (Trade Center, "World prices").

HAYAT could tell each of these in the chat, but the Trade Center showed crypto and shares only (2026-12-23). One reading takes
nineteen small requests, five at a time; every source keeps its answer for a while (app/money_rates.py), so the next
reading costs little. A price that can't be read is left out and named, never filled in.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from app import concurrency
from app.logging import log_swallowed
from app.money_rates import _BEFORE, _CHART_DAYS, _INDEXES, _METALS, _SERIES, CURRENCIES, MoneyRates, _from_the_day, figure, rate_figure, spelled

_log = logging.getLogger(__name__)

INDUSTRY = ("aluminium", "nickel", "zinc", "tin", "lead", "iron ore")
FARM = ("wheat", "corn", "rice", "soybeans", "coffee", "cocoa", "sugar", "cotton", "palm oil", "olive oil")
FUELS = ("european gas", "coal", "uranium")
MONEY = ("EUR", "GBP", "INR", "AED", "JPY", "CNY", "CHF", "CAD", "AUD", "SGD", "PKR", "BRL")
#: The spans of the chart: a button's words, and the span in app/money_rates.py.
SPANS = (("Month", "month"), ("3 months", "3 months"), ("Year", "year"), ("5 years", "5 years"), ("10 years", "10 years"))
CHANGES = ("day", "week", "month", "year")
SOURCES = ("Sources: gold-api.com (metals), U.S. Energy Information Administration (oil, gas), Frankfurter (central banks' reference rates), "
           "St. Louis Fed (indexes; the IMF's monthly averages for farm goods and industrial metals)")
_MOST = 10                                             # series the St. Louis Fed is asked for at once


def _day_here(at: str) -> str:
    """The day of a figure where the owner is: gold read at 01:07 UTC on the 24th is a price of the 23rd in Los Angeles."""
    return str(datetime.fromisoformat(at).astimezone().date()) if "T" in at else at[:10]


def _row(key: str, name: str, price: float, shown: str, unit: str, changes: dict[str, Any], at: str, *, monthly: bool = False) -> dict[str, Any]:
    moved = {span: (changes.get(span) or {}).get("change_pct") for span in CHANGES}
    return {"key": key, "name": name, "price": price, "shown": shown, "unit": unit, "changes": moved, "at": _day_here(str(at)), "monthly": monthly}


def _goods(kind: str, found: dict[str, Any]) -> dict[str, Any]:
    name = {"european gas": "Natural gas, Europe", "natural gas": "Natural gas, US"}.get(kind, kind[:1].upper() + kind[1:])
    return _row(f"goods:{kind}", name, found["usd"], f"${figure(found['usd'])}", f"per {found['per']}", found["changes"], found["at"], monthly=found["monthly"])


def table(rates: MoneyRates) -> dict[str, Any]:
    """Every group with its rows; ``missing`` names what no source gave."""
    monthly = (*INDUSTRY, *FUELS, *FARM)
    parts = [monthly[at:at + _MOST] for at in range(0, len(monthly), _MOST)]
    jobs: dict[str, Any] = {kind: (lambda kind=kind: rates._metal(kind)) for kind in _METALS}
    jobs |= {"oil": lambda: rates._oil(""), "natural gas": lambda: rates._series("natural gas"),
             "currencies": lambda: rates._history("USD", list(MONEY)),
             "indexes": lambda: rates.many([series for series, *_ in _INDEXES.values()], 430, 1800)}
    jobs |= {f"goods {number}": (lambda part=part: rates.many([_SERIES[kind][0] for kind in part], 460)) for number, part in enumerate(parts)}

    def read(name: str) -> Any:
        try:
            return jobs[name]()
        except Exception:                              # one source missing leaves the others
            log_swallowed(_log, f"reading world prices: {name}")
            return None

    with concurrency.Pool(5, context=concurrency.CALLER, thread_name_prefix="hayat-world-prices") as pool:
        found = dict(zip(jobs, pool.map(read, list(jobs))))
    goods: dict[str, dict[str, Any]] = {}
    for number, part in enumerate(parts):
        for kind in part:
            points = (found[f"goods {number}"] or {}).get(_SERIES[kind][0])
            if points:
                goods[kind] = rates._series(kind, points)
    if found["natural gas"]:
        goods["natural gas"] = found["natural gas"]
    metals = [_row(f"metal:{kind}", kind[:1].upper() + kind[1:], live["usd"], f"${figure(live['usd'])}", f"per {live['per']}", live["changes"], live["at"])
              for kind in _METALS if (live := found[kind])]
    oil = found["oil"] or {"kinds": [], "at": ""}
    energy = [_row(f"oil:{one['name'].casefold()}", f"{one['name']} oil", one["usd"], f"${figure(one['usd'])}", "per barrel", one["changes"], oil["at"]) for one in oil["kinds"]]
    money = [_row(f"money:{code}", spelled(code, 2)[:1].upper() + spelled(code, 2)[1:], one["rate"], rate_figure(one["rate"]), code, one["before"], one["date"])
             for code in MONEY if (one := (found["currencies"] or {}).get(code))]
    indexes = [_row(f"index:{name}", name, points[-1][1], f"{points[-1][1]:,.2f}", "points", rates.changes_of(points), points[-1][0])
               for name, (series, *_) in _INDEXES.items() if (points := (found["indexes"] or {}).get(series))]
    groups = [{"title": "Metals", "rows": metals + [_goods(kind, goods[kind]) for kind in INDUSTRY if kind in goods]},
              {"title": "Energy", "rows": energy + [_goods(kind, goods[kind]) for kind in ("natural gas", *FUELS) if kind in goods]},
              {"title": "Farm goods", "rows": [_goods(kind, goods[kind]) for kind in FARM if kind in goods]},
              {"title": "Currencies, for 1 US dollar", "rows": money}, {"title": "Share indexes", "rows": indexes}]
    wanted = {f"metal:{kind}": kind for kind in _METALS} | {"oil:brent": "Brent oil", "oil:wti": "WTI oil"} | {f"goods:{kind}": kind for kind in ("natural gas", *monthly)}
    wanted |= {f"money:{code}": CURRENCIES[code][1] for code in MONEY} | {f"index:{name}": name for name in _INDEXES}
    held = {row["key"] for group in groups for row in group["rows"]}
    if not held:
        raise ValueError("None of the price sources can be reached at the moment.")
    return {"groups": [group for group in groups if group["rows"]], "missing": [name for key, name in wanted.items() if key not in held], "source": SOURCES}


def history(rates: MoneyRates, key: str, span: str = "year") -> dict[str, Any]:
    """The line for the chart of one row, oldest figure first."""
    kind, _, name = key.partition(":")
    days, over = _CHART_DAYS[span if span in _CHART_DAYS else "year"]
    latest = live = None
    if kind == "metal":
        live = rates._metal(name)
        read, latest = (lambda since: rates._past(name, since)), (str(rates.today()), live["usd"])
    elif kind in ("oil", "goods"):
        def read(since: int) -> list[tuple[str, float]]:
            return rates._past(name, since)
    elif kind == "money":
        def read(since: int) -> list[tuple[str, float]]:
            rows = rates.rows("USD", [name], rates.today() - timedelta(days=since), "", "month" if since > 1000 else "")
            return [(row["date"], float(row["rate"])) for row in rows]
    elif name in _INDEXES:
        def read(since: int) -> list[tuple[str, float]]:
            return rates._csv(_INDEXES[name][0], since, 1800)
    else:
        raise ValueError(f"There is no price called “{key}” in this table.")
    points = _from_the_day(read(days + _BEFORE), latest, days)
    if len(points) < 4:                                # a monthly figure over a month: show its year
        days, over = _CHART_DAYS["year"]
        points = _from_the_day(read(days + _BEFORE), latest, days)
    if len(points) < 2:
        raise ValueError("The source has no earlier figures for this one at the moment.")
    first, last = points[0][1], points[-1][1]
    if live and (day := _day_here(live["at"])) >= points[-2][0]:      # counted from the source's day, as in the table, and named by the owner's
        points[-1] = (day, last)
    return {"key": key, "span": span, "over": over, "points": points, "change_pct": (last - first) / first * 100 if first else None,
            "high": max(points, key=lambda one: one[1]), "low": min(points, key=lambda one: one[1])}
