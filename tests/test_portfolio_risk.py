"""How much the recorded portfolio could move (app/portfolio_risk.py): known price paths give known falls."""
from __future__ import annotations

import time

import numpy as np
import pytest

from app.portfolio import Portfolio, portfolio_request, register_portfolio_tools, report, report_lines, usd
from app.portfolio_risk import FEWEST_DAYS, read, what_if

DAY, START = 86400, 1_700_006_400                      # 2023-11-15 00:00 UTC


class Markets:
    """Daily closes that are known, and a live price equal to the last of them."""

    def __init__(self, **paths):
        self.paths = {name: [float(price) for price in path] for name, path in paths.items()}

    def quote(self, symbol, quote="USD", asset="auto"):
        if symbol not in self.paths:
            raise ValueError(f"Kraken lists no pair for {symbol}.")
        return {"price": self.paths[symbol][-1]}

    def candles(self, symbol, interval=60, asset="auto"):
        assert interval == 1440
        path = self.paths[symbol]
        first = START + (400 - len(path)) * DAY
        return symbol, asset, [{"time": first + index * DAY, "close": price} for index, price in enumerate(path)]


def _book(tmp_path, markets, **amounts):
    book = Portfolio(tmp_path / "p.db", markets)
    for name, amount in amounts.items():
        kind = "cash" if name == "USD" else "stock" if name == "AAPL" else "crypto"
        book.record(kind, name, str(amount), "set")
    return book


#: A hundred for 100 days, down to 50 in ten days, back to 100 after forty more, then flat to day 400.
VALLEY = [100.0] * 100 + [100 - 5 * step for step in range(1, 11)] + [50 + 1.25 * step for step in range(1, 41)] + [100.0] * 250


def test_a_known_fall_is_read_exactly(tmp_path):
    found = read(_book(tmp_path, Markets(BTC=VALLEY), BTC=2))
    assert found["ready"] and (found["days"], found["value_usd"]) == (400, 200.0)
    fall = found["deepest_fall"]
    assert fall["pct"] == -50.0 and fall["days_down"] == 10 and fall["recovered_after"] == 40 and fall["now_pct"] == 0.0
    assert (fall["from"], fall["to"]) == ("2024-02-22", "2024-03-03")
    assert found["worst_day"]["pct"] == -9.1 and found["worst_week"]["pct"] == -41.2 and found["worst_month"]["pct"] == -50.0
    assert found["holdings"] == [{"symbol": "BTC", "kind": "crypto", "value_usd": 200.0, "share_of_value": 100.0, "share_of_moves": 100.0,
                                  "worst_month_pct": -50.0, "typical_day_pct": 0.0}]
    assert min(fall for _day, fall in found["fall_path"]) == -50.0 and len(found["fall_path"]) == 400
    said = "\n".join(report_lines(found))
    assert "−50.0% (−$100.00 on today's value), from 2024-02-22 to 2024-03-03. It was back at the old high 40 days later" in said
    assert "not advice" in said and "--" not in said


def test_a_loss_is_written_with_its_minus_before_the_dollar():
    assert [usd(value) for value in (-954.87, 954.87, 0, -0.001, None)] == ["−$954.87", "$954.87", "$0.00", "$0.00", "—"]


def test_cash_softens_the_fall_and_two_that_move_as_one_count_as_one(tmp_path):
    half = read(_book(tmp_path, Markets(BTC=VALLEY), BTC=1, USD=100))
    assert half["deepest_fall"]["pct"] == -25.0 and half["cash_usd"] == 100.0 and half["holdings"][0]["share_of_value"] == 50.0
    rng = np.random.default_rng(4)
    one, two = (100 * np.exp(np.cumsum(rng.normal(0, 0.03, 400))) for _ in range(2))
    (tmp_path / "same").mkdir()
    same = read(_book(tmp_path / "same", Markets(BTC=one, ETH=one * 2), BTC=2, ETH=1))
    assert all(line.startswith(("- ", "With", "Today")) for line in report_lines(same))
    assert same["acts_like"] == 1.0 and same["pairs"][0]["correlation"] == 1.0 and "move almost as one" in "\n".join(report_lines(same))
    (tmp_path / "apart").mkdir()
    apart = read(_book(tmp_path / "apart", Markets(BTC=one, ETH=two), BTC=1 / one[-1], ETH=1 / two[-1]))
    assert 1.7 < apart["acts_like"] < 2.2 and abs(apart["pairs"][0]["correlation"]) < 0.12
    assert abs(sum(row["share_of_moves"] for row in apart["holdings"]) - 100) < 0.2


def test_the_wilder_holding_makes_the_ups_and_downs(tmp_path):
    rng = np.random.default_rng(9)
    calm, wild = (100 * np.exp(np.cumsum(rng.normal(0, size, 400))) for size in (0.01, 0.05))
    found = read(_book(tmp_path, Markets(AAPL=calm, BTC=wild), AAPL=3 / calm[-1], BTC=1 / wild[-1]))
    first = found["holdings"][0]
    assert first["symbol"] == "BTC" and first["share_of_value"] == 25.0 and first["share_of_moves"] > 60


def test_what_cannot_be_read_is_named(tmp_path):
    young = Markets(BTC=VALLEY, SOL=[10.0] * (FEWEST_DAYS - 1))
    found = read(_book(tmp_path, young, BTC=1, SOL=5, NOSUCH=3))
    assert found["ready"] and found["left_out"] == [{"symbol": "NOSUCH", "why": "no price"}, {"symbol": "SOL", "why": "only 89 days of prices"}]
    assert "Not in this: NOSUCH: no price; SOL: only 89 days of prices" in "\n".join(report_lines(found))
    (tmp_path / "only").mkdir()
    assert read(_book(tmp_path / "only", young, SOL=5))["ready"] is False
    (tmp_path / "cash").mkdir()
    empty = read(_book(tmp_path / "cash", young, USD=50))
    assert not empty["ready"] and "only cash" in report_lines(empty)[0] and "Record what you hold" in report_lines(empty)[1]


@pytest.mark.parametrize("question", [
    "how risky is my portfolio?", "How much could I lose on my crypto?", "how much can my portfolio lose in a month", "portfolio risk",
    "am I diversified?", "are my holdings well diversified", "what's the worst case for my investments", "which coin moves my portfolio most?",
    "Hayat, show me the risks of my portfolio", "how far could my stocks fall?", "What could I lose on my coins in a bad week?",
    "What's the worst week my coins had?", "How much could my crypto drop in a month?", "Is my portfolio too risky?", "are my investments safe",
    "how bad can it get for my portfolio", "Which of my coins is the riskiest?", "What's my riskiest holding?", "What is my portfolio's worst day?",
    "Would my portfolio survive a crash?", "What's the risk of my coins?"])
def test_questions_about_the_risk(question):
    from app.intent.router import IntentRouter

    assert portfolio_request(question) == {"tool": "portfolio_risk", "arguments": {}}
    assert IntentRouter().route(question).entities["modality"] == "portfolio"


@pytest.mark.parametrize("question", ["how risky is skydiving", "how much can I lose in a week on a diet", "show my portfolio", "am I well?",
                                      "how much could bitcoin fall?", "should I sell my crypto", "How risky is bitcoin?", "Is it risky to walk alone at night?",
                                      "What if bitcoin halves?", "What happens to my mortgage if the bank rate rises 2%?", "What if she loses 20% of her weight?",
                                      "What would I lose if I quit my job?", "is my password safe", "are my photos safe enough"])
def test_other_questions_are_not(question):
    assert (portfolio_request(question) or {}).get("tool") != "portfolio_risk"


@pytest.mark.parametrize("question, symbol, change", [
    ("What if bitcoin halves, what happens to my portfolio?", "BTC", -50.0),
    ("What happens to my portfolio if bitcoin falls 30%?", "BTC", -30.0),
    ("If ETH crashed by 40 percent, how much would I lose?", "ETH", -40.0),
    ("how much would my holdings be worth if the price of bitcoin doubled", "BTC", 100.0),
    ("What would I have left if the market drops 25%", "EVERYTHING", -25.0),
    ("what happens to my stocks if apple falls 10.5%?", "AAPL", -10.5),
    ("What if solana goes to zero, what would my portfolio be worth?", "SOL", -100.0),
    ("If NVDA rises 20%, what do I gain?", "NVDA", 20.0)])
def test_what_one_move_would_do(question, symbol, change):
    from app.intent.router import IntentRouter

    assert portfolio_request(question) == {"tool": "portfolio_risk", "arguments": {"symbol": symbol, "change_pct": change}}
    assert IntentRouter().route(question).entities["modality"] == "portfolio"


def test_a_supposed_fall_is_worked_out_alone_and_with_what_moves_along(tmp_path):
    rng = np.random.default_rng(4)
    steps = rng.normal(0, 0.03, 400)
    lead, twice = 100 * np.exp(np.cumsum(steps)), 100 * np.exp(np.cumsum(2 * steps))
    book = _book(tmp_path, Markets(BTC=lead, ETH=twice, SOL=[5.0] * 40), BTC=100 / lead[-1], ETH=50 / twice[-1], SOL=6, USD=20)
    found = what_if(book, "BTC", -30)
    assert found["value_usd"] == 200.0 and found["alone_usd"] == 170.0 and found["alone_pct"] == -15.0
    other = found["others"][0]
    assert other["symbol"] == "ETH" and 19 < other["per_ten_pct"] < 23                     # it moves about twice as far
    assert found["together_usd"] == pytest.approx(170 - 50 * 0.3 * other["per_ten_pct"] / 10, abs=0.2)
    assert found["left_out"] == [{"symbol": "SOL", "why": "too few days of prices together with BTC"}]
    said = "\n".join(report_lines(found))
    assert "If BTC falls 30% and nothing else moves, your portfolio goes from $200.00 to **$170.00** (−15.0%, $30.00 less)." in said
    assert "a week in which BTC lost 10% went with ETH losing about 2" in said and "not advice" in said and "--" not in said
    down = what_if(book, "everything", -50)
    assert down["alone_usd"] == 110.0 and "If every coin and share in it halves, your portfolio goes from $200.00 to **$110.00** (−45.0%, $90.00 less)." in "\n".join(report_lines(down))
    up = "\n".join(report_lines(what_if(book, "ETH", 100)))
    assert "If ETH doubles" in up and "**$250.00** (+25.0%, $50.00 more)" in up and "a week in which ETH gained 10% went with BTC gaining about" in up
    none = what_if(book, "DOGE", -50)
    assert none["held"] is False and "You have no DOGE recorded, so on its own it changes nothing" in "\n".join(report_lines(none))
    (tmp_path / "cash").mkdir()
    assert what_if(_book(tmp_path / "cash", Markets(), USD=50), "BTC", -50)["ready"] is False


def test_the_tool_takes_a_supposed_move(tmp_path):
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    registry = ToolRegistry(PermissionManager({"default": "ALLOW"}, tmp_path))
    register_portfolio_tools(registry, _book(tmp_path, Markets(BTC=VALLEY), BTC=2))
    assert registry.execute("portfolio_risk", {"symbol": "BTC", "change_pct": -50}).output["alone_usd"] == 100.0
    assert registry.execute("portfolio_risk", {"symbol": "BTC", "change_pct": -500}).success is False


def test_the_tool_reads_and_the_reply_is_its_reading(tmp_path):
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    registry = ToolRegistry(PermissionManager({"default": "ALLOW"}, tmp_path))
    register_portfolio_tools(registry, _book(tmp_path, Markets(BTC=VALLEY), BTC=2))
    result = registry.execute("portfolio_risk", {})
    assert result.success and result.output["deepest_fall"]["pct"] == -50.0
    said = report([{"tool": "portfolio_risk", "result": {"success": True, "output": result.output}, "verification": {"passed": True}}])
    assert said.startswith("With what you hold today ($200.00), over the last 400 days:")


def test_the_window_draws_every_day_and_reads_it_back(shared_tk, tmp_path):
    from types import SimpleNamespace

    from app.gui_portfolio import PortfolioWindow
    from app.gui_theme import Palette

    class Gui(Palette):
        def __init__(self, root, book):
            self.root, self.runtime = root, SimpleNamespace(portfolio=book)

    window = PortfolioWindow(Gui(shared_tk, _book(tmp_path, Markets(BTC=VALLEY), BTC=2)))
    try:
        window.risk()
        until = time.monotonic() + 8
        while window.risk_window is None and time.monotonic() < until:
            window.update()
            time.sleep(0.02)
        shown = window.risk_window
        shown.update()
        assert shown.falls.find_withtag("fall") and len(shown.falls.coords("edge")) == 800 and len(shown.shares.find_withtag("share")) == 2
        lowest = [index for index, (_day, fall) in enumerate(shown.value["fall_path"]) if fall == -50.0][0]
        x = shown._left + (shown._right - shown._left) * lowest / 399
        shown._over_day(SimpleNamespace(x=x))
        assert shown.readout.get() == "2024-03-03: −50.0% under its highest point; the same fall from today's value is $100.00"
        assert "• A normal day" in shown.words.get("1.0", "end")
        first = window.risk_window
        window.risk()
        until = time.monotonic() + 3
        while time.monotonic() < until and window.status.cget("text"):
            window.update()
            time.sleep(0.02)
        assert window.risk_window is first
    finally:
        window.close()
