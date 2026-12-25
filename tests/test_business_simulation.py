"""The odds of a business plan (app/business_simulation.py): exact chances, the pilot, what decides it, chat and the window."""
from __future__ import annotations

from math import comb

import numpy as np
import pytest

from app.business_simulation import (
    RUNS, _binomial, _drawn, _year, direct_plan, money, odds, report, report_lines, simulate, simulation_request,
)

PLAN = {"price": 150, "direct_cost": 10, "acquisition_cost": 15, "hours_per_sale": 4, "hourly_value": 20, "capacity_hours": 80,
        "monthly_leads": 40, "conversion_percent": 10, "fixed_cost": 120, "target_profit": 300}
PILOT = {"observations": {"leads": "40", "customers": "3"}}


def _exact(n: int, p: float, at_least: int) -> float:
    return sum(comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(at_least, n + 1))


def test_the_number_of_buyers_is_drawn_as_it_comes():
    luck = np.random.default_rng(5).random(200_000)
    few = _binomial(np.full(200_000, 20), np.full(200_000, 0.1), luck)
    assert abs((few >= 3).mean() - _exact(20, 0.1, 3)) < 0.004 and few.max() <= 20
    many = _binomial(np.full(200_000, 900), np.full(200_000, 0.03), luck)
    assert abs(many.mean() - 27) < 0.1 and abs(many.var() - 26.19) < 0.5
    assert _binomial(np.array([5, 5]), np.array([0.0, 1.0]), np.array([0.5, 0.5])).tolist() == [0, 5]
    assert _binomial(np.zeros(3, dtype=int), np.full(3, 0.5), np.full(3, 0.5)).tolist() == [0, 0, 0]


def test_with_certain_numbers_the_odds_are_the_exact_ones():
    plan = {**{key: 0.0 for key in ("direct_cost", "acquisition_cost", "hourly_value", "target_profit")},
            "price": 100.0, "hours_per_sale": 1.0, "capacity_hours": 1000.0, "monthly_leads": 20.0, "conversion_percent": 10.0, "fixed_cost": 250.0}
    year = _year(plan, _drawn(plan, 0.0, None, np.random.default_rng(1)), 0, 0, 12, 2)
    assert abs((year["profit"] >= 0).mean() - _exact(20, 0.1, 3)) < 0.01                 # 250 of fixed costs need three sales
    crowded = _year({**plan, "capacity_hours": 2.0}, _drawn(plan, 0.0, None, np.random.default_rng(1)), 0, 0, 12, 2)
    assert crowded["sales"].max() == 2                                                    # no more than there are hours for


def test_a_plan_gets_its_odds_and_the_same_ones_every_time():
    found = simulate(PLAN)
    assert found == simulate(PLAN) and found["ready"] and sum(found["histogram"]["counts"]) == RUNS
    assert 0.6 < found["covers_costs"] < 0.8 and found["profit"] == sorted(found["profit"]) and len(found["path"]) == 12
    assert abs(sum(item["share"] for item in found["deciders"]) - 1) < 0.1 and "luck: who happens to buy" in [item["what"] for item in found["deciders"]]
    rough, tested = simulate(PLAN, certainty="rough"), simulate(PLAN, certainty="tested")
    width = lambda value: value["profit"][2] - value["profit"][0]
    assert width(rough) > width(found) > width(tested)
    assert simulate({**PLAN, "price": 60})["covers_costs"] < 0.01


def test_a_paid_pilot_replaces_the_planned_conversion():
    planned, seen = simulate(PLAN), simulate(PLAN, pilot=PILOT)
    assert seen["pilot"] == {"leads": 40, "customers": 3} and seen["conversion_percent"][1] < 9 < planned["conversion_percent"][1]
    assert seen["covers_costs"] < planned["covers_costs"]
    assert simulate(PLAN, pilot={"available": False}) == planned == simulate(PLAN, pilot={"observations": {"leads": "0", "customers": "0"}})
    large = simulate(PLAN, pilot={"observations": {"leads": "400", "customers": "80"}})
    assert 18 < large["conversion_percent"][1] < 21                                      # 400 real leads outweigh a plan of 10%


def test_what_would_help_is_measured_and_not_guessed():
    found = simulate(PLAN)
    helps = {item["field"]: item for item in found["helps"]}
    assert found["helps"][0]["gain"] == max(item["gain"] for item in found["helps"]) > 0
    again = simulate({**PLAN, "price": 165})
    assert abs(helps["price"]["covers"] - again["covers_costs"]) < 0.002                  # the same luck on the changed plan
    assert "acquisition_cost" not in {item["field"] for item in simulate({**PLAN, "acquisition_cost": 0})["helps"]}


def test_returning_customers_and_growth():
    once, back = simulate(PLAN), simulate(PLAN, repeat_percent="60%", growth_percent=5)
    assert back["typical_month"] == 6 and back["sales"][1] > once["sales"][1] and back["customer_worth"] == 150.0 == once["customer_worth"] / 0.4
    assert "A customer is worth" in "\n".join(report_lines(back)) and "A customer is worth" not in "\n".join(report_lines(once))
    for wrong in ({"repeat_percent": 100}, {"growth_percent": "many"}, {"certainty": "sure"}):
        with pytest.raises(ValueError):
            simulate(PLAN, **wrong)


def test_the_answer_is_plain_and_says_what_it_is():
    said = "\n".join(report_lines(simulate(PLAN, pilot=PILOT)))
    assert "with your pilot's 3 buyers from 40 leads in it" in said and "What decides it" in said and "not a forecast of the market" in said
    assert "Nothing in this has been seen yet" not in said and "Nothing in this has been seen yet" in "\n".join(report_lines(simulate(PLAN)))
    empty = simulate({})
    assert not empty["ready"] and report_lines(empty)[0].startswith("Your business plan still needs a price, leads per month")
    assert [odds(share) for share in (0.999, 0.97, 0.38, 0.1, 0.02, 0.001)] == [
        "practically always (over 99%)", "more than 9 in 10 (97%)", "about 4 in 10 (38%)", "about 1 in 10 (10%)", "about 1 in 50 (2%)",
        "practically never (under 1%)"]
    assert [money(value, "USD") for value in (-96.07, 3.35, 0, -0.01, 1234.56)] == ["−96 USD", "3.4 USD", "0 USD", "0 USD", "1,235 USD"]
    assert "The plan needs a bigger change" in "\n".join(report_lines(simulate({**PLAN, "price": 60})))


@pytest.mark.parametrize("question, arguments", [
    ("how likely is my business to make a profit?", {}), ("How likely is it that my business will survive the first year", {}),
    ("simulate my business plan", {}), ("Hayat, please stress test my business model", {}),
    ("what are the odds that my business breaks even?", {}), ("will my business plan be profitable", {}),
    ("Run a Monte Carlo simulation on my business", {}), ("how much money do I need up front for my business", {}),
    ("what are the chances of my business making money with rough numbers", {"certainty": "rough"}),
    ("how likely is my business to make a profit if 40% of customers come back", {"repeat_percent": "40"})])
def test_questions_about_the_odds_play_the_plan(question, arguments):
    assert simulation_request(question) == {"tool": "business_model_simulate", "arguments": arguments}
    assert direct_plan(question, {"business_model_simulate"})["tool"] == "business_model_simulate" and direct_plan(question, set()) is None


@pytest.mark.parametrize("question", ["how is my business doing?", "what are the odds of rain tomorrow", "will my package arrive", "simulate a coin toss",
                                      "how likely is a recession?", "how much money do I need", "start a business"])
def test_other_questions_do_not(question):
    assert simulation_request(question) is None


def test_the_router_sends_it_there():
    from app.intent.router import IntentRouter

    intent = IntentRouter().route("How likely is my business to make a profit?")
    assert intent.intent.value == "ACTION" and intent.entities["modality"] == "business_deep"


def _ledger(tmp_path):
    from app.safety.permissions import PermissionManager
    from app.tools.business import BusinessLedger

    return BusinessLedger(tmp_path / "books.db", tmp_path / "books", PermissionManager({"default": "ALLOW"}, tmp_path))


def test_the_books_tool_uses_the_saved_plan_and_pilot(tmp_path):
    ledger = _ledger(tmp_path)
    assert ledger.simulate_business_model()["ready"] is False
    ledger.save_business_model({**PLAN, "currency": "EUR"})
    before = ledger.simulate_business_model()
    ledger.save_business_pilot({"leads": 40, "customers": 3, "revenue": 450})
    after = ledger.simulate_business_model()
    assert before["currency"] == "EUR" and before["pilot"] is None and after["pilot"]["customers"] == 3
    assert ledger.simulate_business_model({"price": 60})["covers_costs"] < 0.01 and ledger.business_model()["assumptions"]["price"] == "150"
    history = [{"tool": "business_model_simulate", "result": {"success": True, "output": after}, "verification": {"passed": True}}]
    assert report(history).startswith("I went through your plan 4,000 times") and report([{"tool": "business_model"}]) is None


SHOP = {"currency": "EUR", "price": "3", "monthly_sales": "2340", "direct_cost": "0.80", "fixed_cost": "3300", "start_cost": "18000"}


def test_a_shop_is_played_on_what_it_sells():
    from app.business_model import evaluate

    base = evaluate(SHOP)["scenarios"][1]                                                  # 2,340 × (3 − 0.80) − 3,300 = 1,848; 18,000 / 1,848 = 9.7
    assert (base["sales"], base["cash_surplus"], base["break_even_sales"], base["payback_months"], base["capacity"]) == (2340, "1,848.00 EUR", 1500, 10, None)
    assert {row["field"] for row in evaluate(SHOP)["sensitivity"]} == {"price", "direct_cost", "acquisition_cost", "monthly_sales", "fixed_cost"}
    found = simulate(SHOP)
    assert found["ready"] and found["sells"] and abs(found["profit"][1] - 1848) < 60 and found["payback"][1] == 10.0 and found["start"][1] < -17000
    assert found["money_first"] >= 18000 and found["path"][0][1] < -14000 < 0 < found["path"][-1][1] and "monthly_leads" not in {item["field"] for item in found["deciders"]}
    assert simulate(SHOP, pilot=PILOT) == found                                             # a pilot counts leads, a shop has none
    never = "\n".join(report_lines(simulate({**SHOP, "price": "2"})))
    assert "they don't come back in the middle case" in never and "in front for good" not in never


def test_the_months_of_a_shop_differ_as_customers_do():
    plan = {**{key: 0.0 for key in ("acquisition_cost", "hourly_value", "target_profit", "monthly_leads", "conversion_percent", "capacity_hours", "hours_per_sale", "start_cost")}, "price": 10.0, "direct_cost": 4.0, "fixed_cost": 300.0, "monthly_sales": 100.0}
    sales = _year(plan, _drawn(plan, 0.0, None, np.random.default_rng(1)), 0, 0, 12, 2)["sales"]
    assert abs(sales.mean() - 100) < 0.5 and 9 < sales.std() < 10                            # about the root of a hundred
    behind = {**plan, "capacity_hours": 160.0, "hourly_value": 20.0}                         # hours behind the counter cost the same whatever is sold
    year = _year(behind, _drawn(behind, 0.0, None, np.random.default_rng(1)), 0, 0, 12, 2)
    assert np.allclose(year["cash"] - year["profit"], 3200)
    by_hand = {**behind, "hours_per_sale": 2.0}                                              # 160 hours at two each are eighty pieces
    assert _year(by_hand, _drawn(by_hand, 0.0, None, np.random.default_rng(1)), 0, 0, 12, 2)["sales"].max() == 80


@pytest.fixture
def tab(shared_tk, tmp_path):
    from app.gui_business import BusinessStudio
    from tests.test_gui_business import FakeGUI

    ledger = _ledger(tmp_path)
    ledger.save_business_model(PLAN)
    window = BusinessStudio(FakeGUI(shared_tk, ledger))
    window.geometry("1000x720")
    window.show_tab("Business model")
    window.update()
    yield window.model_tab
    window.destroy()


def test_the_window_plays_the_plan_when_it_is_first_seen(tab):
    odds_panel = tab.odds
    tab.studio.update()
    assert odds_panel.value["ready"] and "A month covers everything" in odds_panel.words.get() and "**" not in odds_panel.words.get()
    bars = odds_panel.months.find_withtag("bar")
    assert len(bars) == len(odds_panel.value["histogram"]["counts"]) and odds_panel.year.find_withtag("band") and odds_panel.year.find_withtag("middle")
    losses = {odds_panel.months.itemcget(bar, "fill") for bar in bars}
    assert losses == {tab.studio.palette.ALERT, tab.studio.palette.OLIVE_SOFT}


def test_the_pointer_reads_a_bar_and_a_month_of_the_year(tab):
    odds_panel = tab.odds
    tab.studio.update()
    counts, edges = odds_panel.value["histogram"]["counts"], odds_panel.value["histogram"]["edges"]
    tallest = counts.index(max(counts))
    odds_panel._over_month(type("E", (), {"x": odds_panel._x((edges[tallest] + edges[tallest + 1]) / 2), "y": 60})())
    assert f"{max(counts):,} of 4,000 months" in odds_panel.readout.get()
    odds_panel._over_year(type("E", (), {"x": max(200, odds_panel.year.winfo_width()) - 14, "y": 60})())
    assert odds_panel.readout.get().startswith("After month 12: ")


def test_a_changed_draft_and_a_new_pilot_are_played_again(tab):
    odds_panel = tab.odds
    tab.studio.update()
    before = odds_panel.value["covers_costs"]
    tab.variables["price"].set("60")
    assert tab.calculate() and odds_panel.value["covers_costs"] < 0.01 < before
    tab.variables["price"].set("150")
    odds_panel.sure.set("Rough guesses (±50%)")
    odds_panel.repeat.set("60")
    odds_panel.play()
    assert odds_panel.value["certainty"] == "rough" and odds_panel.value["typical_month"] == 6
    odds_panel.repeat.set("often")
    odds_panel.play()
    assert "must be a number" in odds_panel.words.get()
    odds_panel.repeat.set("0")
    form = tab.pilot_form()
    for key, value in (("leads", "40"), ("customers", "3"), ("revenue", "450")):
        form.values[key].set(value)
    assert form.save() and odds_panel.value["pilot"] == {"leads": 40, "customers": 3}


def test_the_form_plays_a_shop(tab):
    for key, value in {**SHOP, "acquisition_cost": "0", "hours_per_sale": "0", "hourly_value": "0", "capacity_hours": "0", "monthly_leads": "0", "conversion_percent": "0", "target_profit": "0"}.items():
        tab.variables[key].set(value)
    assert tab.calculate()
    tab.odds.play()
    tab.frame.update()
    assert "capacity: not limited by your hours" in tab.detail.get() and "back after about 10 months" in tab.detail.get() and "Sales needed for the target" in tab.thresholds.get()
    assert "spent at the start: back after about 10 months" in tab.odds.words.get() and tab.odds.year.find_withtag("band")
    assert [tab.results.item(row, "values")[0] for row in tab.results.get_children()] == [1872, 2340, 2808] or [str(tab.results.item(row, "values")[0]) for row in tab.results.get_children()] == ["1872", "2340", "2808"]
