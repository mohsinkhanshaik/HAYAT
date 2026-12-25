"""Saved business assumptions and bounded monthly unit-economics scenarios.

These are planning estimates, never entries in the owner's accounting books.
Money uses Decimal throughout; owner time is priced explicitly.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, localcontext
from typing import Any

TEXT_FIELDS = {
    "customer": "", "problem": "", "offer": "", "channel": "",
    "advantage": "", "experiment": "",
}
NUMERIC_FIELDS = {
    "price": "0", "direct_cost": "0", "acquisition_cost": "0",
    "hours_per_sale": "1", "hourly_value": "0", "capacity_hours": "0",
    "monthly_leads": "0", "conversion_percent": "0", "fixed_cost": "0",
    "target_profit": "0",
    # A shop counts what it sells and knows no leads; ovens and fittings are paid once, before the first sale.
    "monthly_sales": "0", "start_cost": "0",
}
DEFAULTS = {**TEXT_FIELDS, **NUMERIC_FIELDS, "currency": "USD"}


def normalize(values: dict[str, Any]) -> dict[str, str]:
    if not isinstance(values, dict) or set(values) - set(DEFAULTS):
        raise ValueError("Use the supported business-model fields.")
    result = dict(DEFAULTS)
    for key in TEXT_FIELDS:
        result[key] = str(values.get(key, DEFAULTS[key])).strip()
        if len(result[key]) > 2000:
            raise ValueError(f"{key.replace('_', ' ')} must be under 2,000 characters.")
    currency = str(values.get("currency", "USD")).strip().upper()
    if len(currency) != 3 or not currency.isascii() or not currency.isalpha():
        raise ValueError("Currency must be a three-letter code.")
    result["currency"] = currency
    counted = str(values.get("monthly_sales", "0")).strip() not in ("", "0", "0.0")
    for key, default in NUMERIC_FIELDS.items():
        if key == "hours_per_sale" and counted:
            default = "0"                                       # a loaf over the counter takes no hour of its own unless they say so
        try:
            raw = str(values.get(key, default))
            if len(raw) > 64:
                raise ValueError
            value = Decimal(raw)
        except (InvalidOperation, ValueError):
            raise ValueError(f"{key.replace('_', ' ')} must be a number.") from None
        if not value.is_finite() or value < 0 or value > 1_000_000_000:
            raise ValueError(f"{key.replace('_', ' ')} must be finite and between 0 and 1 billion.")
        if value.as_tuple().exponent < -6:
            raise ValueError(f"{key.replace('_', ' ')} supports up to six decimal places.")
        if key == "conversion_percent" and value > 100:
            raise ValueError("Conversion must be between 0 and 100 percent.")
        if key == "hours_per_sale" and value <= 0 and not counted:
            raise ValueError("Hours per sale must be greater than zero.")
        if key in ("monthly_leads", "monthly_sales") and value != value.to_integral_value():
            raise ValueError(f"{key.replace('_', ' ').capitalize()} must be a whole number.")
        result[key] = format(value, "f")
    return result


def _money(value: Decimal, currency: str) -> str:
    return f"{value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,.2f} {currency}"


def room(n) -> int | None:
    """How many sales the hours of a month allow; None when nothing limits them (a shop that named no hours per sale)."""
    if n['monthly_sales'] > 0 and (n['capacity_hours'] <= 0 or n['hours_per_sale'] <= 0):
        return None
    return int((n['capacity_hours'] / n['hours_per_sale']).to_integral_value(rounding=ROUND_FLOOR))


def fixed(n) -> Decimal:
    """What a month costs however much is sold: with it the owner's own hours behind the counter, when they gave them a value."""
    return n['fixed_cost'] + (n['capacity_hours'] * n['hourly_value'] if n['hours_per_sale'] <= 0 else 0)


def _projection(n, price=None, conversion=None, share=Decimal(1)):
    price = n['price'].quantize(Decimal('.01'), rounding=ROUND_HALF_UP) if price is None else price
    conversion = n['conversion_percent'] if conversion is None else conversion
    capacity = room(n)
    wanted = n['monthly_sales'] * share if n['monthly_sales'] > 0 else n['monthly_leads'] * conversion / 100
    demand = int(wanted.to_integral_value(rounding=ROUND_FLOOR))
    sales = demand if capacity is None else min(demand, capacity)
    cash = price - n['direct_cost'] - n['acquisition_cost']
    contribution = cash - n['hours_per_sale'] * n['hourly_value']
    return sales, demand, capacity, cash, contribution, contribution * sales - fixed(n)


def evaluate(values: dict[str, Any]) -> dict[str, Any]:
    with localcontext() as context:
        context.prec = 48
        return _evaluate(values)


def _evaluate(values: dict[str, Any]) -> dict[str, Any]:
    assumptions = normalize(values)
    n = {key: Decimal(assumptions[key]) for key in NUMERIC_FIELDS}
    currency = assumptions["currency"]
    capacity, counted, own_hours = room(n), n["monthly_sales"] > 0, fixed(n) - n["fixed_cost"]
    rows = []
    for name, price_factor, conversion_factor in (
        ("Downside", Decimal("0.9"), Decimal("0.8")),
        ("Base", Decimal(1), Decimal(1)),
        ("Upside", Decimal("1.1"), Decimal("1.2")),
    ):
        price = (n["price"] * price_factor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        conversion = min(Decimal(100), n["conversion_percent"] * conversion_factor)
        sales, demand, capacity, cash_unit, contribution, profit = _projection(n, price, conversion, conversion_factor)
        cash_month = cash_unit * sales - n["fixed_cost"]
        break_even = (int((fixed(n) / contribution).to_integral_value(rounding=ROUND_CEILING))
                      if contribution > 0 else None)
        target_sales = (int(((fixed(n) + n["target_profit"]) / contribution).to_integral_value(rounding=ROUND_CEILING))
                        if contribution > 0 else None)
        rows.append({
            "name": name, "sales": sales, "demand": demand, "capacity": capacity,
            "price": _money(price, currency), "revenue": _money(price * sales, currency),
            "cash_surplus": _money(cash_month, currency),
            "owner_time_cost": _money(n["hours_per_sale"] * n["hourly_value"] * sales + own_hours, currency),
            "profit": _money(profit, currency), "contribution": _money(contribution, currency),
            "margin_percent": float((contribution / price * 100).quantize(Decimal("0.1"))) if price else None,
            "break_even_sales": break_even, "target_sales": target_sales,
            "target_feasible": target_sales is not None and target_sales <= sales,
            "capacity_limited": capacity is not None and demand > capacity,
            "payback_months": int((n["start_cost"] / cash_month).to_integral_value(rounding=ROUND_CEILING)) if n["start_cost"] > 0 and cash_month > 0 else None,
        })
    base = rows[1]
    actions = []
    if n["price"] == 0:
        actions.append("Set a price and test whether customers will pay it.")
    if base["break_even_sales"] is None:
        actions.append("Each sale has no positive contribution after delivery, acquisition and owner time. Test a higher price or lower unit costs.")
    elif base["break_even_sales"] > base["sales"]:
        actions.append(f"Break-even needs {base['break_even_sales']} sales; the base case supports {base['sales']}. Reduce fixed costs or test demand and capacity.")
    if base["capacity_limited"]:
        actions.append(f"Delivery capacity limits sales to {capacity}. Reduce hours per sale or add delivery capacity.")
    if not assumptions["customer"] or not assumptions["problem"]:
        actions.append("Define one customer segment and the problem they will pay to solve.")
    if not assumptions["experiment"]:
        actions.append("Choose a measurable next experiment: who, how many, what offer, deadline and success threshold.")
    if not actions:
        actions.append("Validate price, conversion and delivery time with paid pilots before scaling.")
    sales, _, _, _, _, base_profit = _projection(n)
    sensitivity = []
    left_out = ({'conversion_percent', 'monthly_leads'} | ({'hours_per_sale'} if n['hours_per_sale'] <= 0 else set())) if counted else {'monthly_sales'}
    for field, factors in (('price', ('.9', '1.1')), ('direct_cost', ('1.2',)), ('acquisition_cost', ('1.2',)),
                           ('conversion_percent', ('.8', '1.2')), ('hours_per_sale', ('.8', '1.2')),
                           ('monthly_leads', ('.8', '1.2')), ('monthly_sales', ('.8', '1.2')), ('fixed_cost', ('1.2',))):
        if field in left_out:
            continue
        for factor in factors:
            changed = {**n, field: n[field] * Decimal(factor)}
            if field == 'conversion_percent':
                changed[field] = min(Decimal(100), changed[field])
            if field in ('monthly_leads', 'monthly_sales'):
                changed[field] = changed[field].to_integral_value(rounding=ROUND_FLOOR)
            units, _, _, _, _, profit = _projection(changed)
            sensitivity.append({'field': field, 'factor': factor, 'assumed_value': format(changed[field], 'f'),
                                'sales': units, 'profit': _money(profit, currency),
                                'profit_change': _money(profit - base_profit, currency)})
    minimum_price = (n['direct_cost'] + n['acquisition_cost'] + n['hours_per_sale'] * n['hourly_value']
                     + (fixed(n) + n['target_profit']) / sales) if sales else None
    max_cac = (n['price'].quantize(Decimal('.01'), rounding=ROUND_HALF_UP) - n['direct_cost']
               - n['hours_per_sale'] * n['hourly_value'] - (fixed(n) + n['target_profit']) / sales) if sales else None
    target_conversion = (Decimal(base['target_sales']) / n['monthly_leads'] * 100
                         if base['target_sales'] is not None and n['monthly_leads'] else None)
    return {"assumptions": assumptions, "scenarios": rows, "next_actions": actions, 'sensitivity': sensitivity,
            'requirements': {'price_for_target_at_base_sales': _money(minimum_price.quantize(Decimal('.01'), rounding=ROUND_CEILING), currency) if minimum_price is not None else None,
                             'max_acquisition_cost_for_target': _money(max_cac.quantize(Decimal('.01'), rounding=ROUND_FLOOR), currency) if max_cac is not None else None,
                             'conversion_percent_for_target': float(target_conversion.quantize(Decimal('.01'), rounding=ROUND_CEILING)) if target_conversion is not None else None,
                             'capacity_can_deliver_target': base['target_sales'] is not None and (capacity is None or base['target_sales'] <= capacity),
                             'basis': 'One input changes at a time; other assumptions stay fixed. Price changes do not model demand elasticity. '
                                      'Target thresholds assume the base sales volume; negative acquisition allowance means the target is not viable at that volume.'},
            "basis": "Monthly planning estimates. " + ("Sales are the pieces a month you count on. " if counted else "Sales = floor(leads × conversion), capped by delivery hours. ")
                     + f"Profit includes owner time; cash surplus excludes it. Downside uses 10% lower price and 20% lower {'sales' if counted else 'conversion'}; upside uses 10% higher price and 20% higher {'sales' if counted else 'conversion'}. "
                     + ("Money spent once at the start is not in a month; how long it takes to come back is. " if n["start_cost"] > 0 else "") + "Acquisition cost is per paid sale. Taxes, refunds and payment timing are excluded."}
