"""Questions about the owner's tables: the brain writes the query, the figures come from the rows (app/table_questions.py)."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import charts, table_questions, tables
from app.evaluation import table_cases
from app.intent.router import IntentRouter
from app.models.base import ModelResponse
from app.plain_requests import told
from app.safety.permissions import PermissionManager
from app.session import SessionState
from app.table_questions import TableQuestions, answer, described, overview, register_table_tools, remember, request, sentence, shown
from app.tables import NoTable, Result, read
from app.tools.registry import ToolRegistry

SALES = ("Date,Customer,Region,Quantity,Unit Price\n2026-01-05,Acme,North,2,$10.00\n2026-01-20,Birch,South,1,$40.00\n2026-02-03,Acme,North,3,$10.00\n"
         "2026-02-11,Cobalt,East,1,$25.50\n2026-03-01,Birch,South,2,$40.00\n2026-03-09,Acme,East,1,$12.00\n")


class Brain:
    """Gives the scripted answers and keeps what it was asked."""

    def __init__(self, *answers) -> None:
        self.answers, self.asked, self.options = list(answers), [], []

    def generate(self, messages, **options):
        self.asked.append(messages)
        self.options.append(options)
        reply = self.answers.pop(0)
        return ModelResponse(content=reply if isinstance(reply, str) else json.dumps(reply), provider="test", model="test")


def plan(sql: str, say: str = "", **units: str) -> dict:
    return {"sql": sql, "say": say, "units": [{"column": column, "unit": unit} for column, unit in units.items()]}


@pytest.fixture(autouse=True)
def nothing_kept():
    tables._read.clear()
    yield
    tables._read.clear()


@pytest.fixture
def sales(tmp_path) -> Path:
    path = tmp_path / "sales.csv"
    path.write_text(SALES, encoding="utf-8")
    return path


# ------------------------------------------------------------------------------------------------ what is a question about a table
LAST = {"path": "D:/x/sales.csv", "question": "sales by region", "sql": "SELECT region, sum(q) AS s FROM sales GROUP BY region", "rows": 397,
        "words": ["order", "date", "customer", "product", "region", "quantity", "unit", "price", "returned", "north", "south", "acme", "desk", "lamp"]}
BEFORE = {"question": LAST["question"], "sql": LAST["sql"]}


@pytest.mark.parametrize(("text", "wanted"), [
    ("what is the average price in C:\\Users\\me\\My Documents\\sales 2026.csv by region?", {"path": "C:\\Users\\me\\My Documents\\sales 2026.csv", "question": "what is the average price in the table by region?"}),
    ("analyse D:/data/sales.xlsx", {"path": "D:/data/sales.xlsx", "overview": True}),
    ("what's in budget.xlsx?", {"path": "budget.xlsx", "overview": True}),
    ("tell me about sales.csv", {"path": "sales.csv", "overview": True}),
    ("total sales per month in sales.csv", {"path": "sales.csv", "question": "total sales per month in the table"}),
    ("how many rows are in \"my data.csv\"?", {"path": "my data.csv", "question": "how many rows are in the table?"}),
    ("make a chart of revenue by month from D:/x/sales.csv", {"path": "D:/x/sales.csv", "question": "make a chart of revenue by month from the table", "chart": True}),
    ("which product sold most in my sales spreadsheet?", {"words": "sales", "question": "which product sold most in the table?"}),
    ("average salary by department in the staff list spreadsheet", {"words": "staff list", "question": "average salary by department in the table"}),
    ("which customers bought more than 10 times in the workbook called shop orders?", {"words": "shop orders", "question": "which customers bought more than 10 times in the table?"}),
    ("give me an overview of my budget spreadsheet", {"words": "budget", "overview": True}),
])
def test_a_question_about_a_table_is_seen(text, wanted):
    assert request(text, SessionState()) == wanted


@pytest.mark.parametrize("text", [
    "Raise all prices in sales.csv by 10%", "Round the prices in sales.csv to whole euros", "please set every price in sales.xlsx to 5", "Apply a 5% discount to all prices in sales.csv",
    "Read sales.csv, work out the total revenue and write it to total.txt", "clean sales.csv", "convert sales.csv to excel", "open sales.xlsx", "where is sales.xlsx?", "email sales.csv to Ana", "delete the rows without a price in sales.csv",
    "predict revenue from D:/data/sales.csv", "what is the effect of discount on sales in D:/data/sales.csv", "compare sales.csv and targets.csv", "write a python script that sums sales.csv", "how do I make a spreadsheet?", "what is a spreadsheet?",
    "which excel formula adds up a column?", "create a spreadsheet of my expenses", "what is the best spreadsheet program?", "is my spreadsheet safe in the cloud?", "analyse my spending", "what does report.pdf say?", "sales.csv", "what is the weather in Leeds?",
])
def test_other_work_and_other_questions_are_left_alone(text):
    assert request(text, SessionState()) is None


@pytest.mark.parametrize(("text", "wanted"), [
    ("and by month?", {"question": "and by month?"}), ("only for the North", {"question": "only for the North"}), ("which customer bought most?", {"question": "which customer bought most?"}), ("as a chart", {"question": "as a chart", "chart": True}),
    ("and in March 2026?", {"question": "and in March 2026?"}), ("what about 2025?", {"question": "what about 2025?"}), ("top 5 products", {"question": "top 5 products"}), ("sort it by price", {"question": "sort it by price"}),
    ("what is the average of that table?", {"question": "what is the average of that table?"}), ("by weekday", {"question": "by weekday"}),
])
def test_the_conversation_goes_on_about_the_last_table(text, wanted):
    session = SessionState()
    session.last_table = dict(LAST)
    assert request(text, session) == {"path": LAST["path"], "before": BEFORE, **wanted}


@pytest.mark.parametrize("text", ["thanks", "what is the capital of France?", "what's the weather in Leeds?", "remind me to call Acme at 5pm", "who are you?", "write a product description for a lamp", "what is a good price for a desk?", "tell me a joke",
                                  "should I raise the price?", "how are you today?"])
def test_another_subject_leaves_the_table(text):
    session = SessionState()
    session.last_table = dict(LAST)
    assert request(text, session) is None
    session.last_user_input = LAST["question"]                          # not even right after the table's answer
    session.last_table["asked"] = LAST["question"]
    assert request(text, session) is None


@pytest.mark.parametrize("text", ["and who earns the most?", "what did I spend per month on average in 2026?", "how many are there in total?", "who joined first?", "which ones are over 50,000?", "what's the longest?", "and the cheapest?"])
def test_right_after_an_answer_counting_words_mean_the_table(text):
    """"And who earns the most?" names nothing of the table; it went to the brain, which asked what was meant."""
    session = SessionState()
    session.last_table = {**LAST, "asked": "sales by region"}
    session.last_user_input = "sales by region"
    assert request(text, session) == {"path": LAST["path"], "question": text, "before": BEFORE}
    session.last_user_input = "tell me about otters"                    # something else was talked about since
    assert request(text, session) is None


@pytest.mark.parametrize("text", ["give me three tips for saving money on desk costs", "how can I sell more lamps?", "why did the North buy so little?", "any ideas for a better price?", "explain the price of a desk"])
def test_advice_is_not_counted(text):
    session = SessionState()
    session.last_table, session.last_user_input = {**LAST, "asked": "x"}, "x"
    assert request(text, session) is None


def test_what_the_table_does_not_hold_is_answered_as_any_other_message():
    from app.assistant import AssistantService

    def service(offline: bool = False) -> SimpleNamespace:
        return SimpleNamespace(_stays_offline=lambda: offline, _conversation_reply=lambda text: f"brain: {text}", _research_in_background=lambda text, query: f"search: {query}")

    def after(sql: str, success: bool = True) -> SimpleNamespace:
        return SimpleNamespace(cancelled=False, complete=success, history=[{"tool": "table_question", "result": {"success": success, "output": {"table_answer": True, "sql": sql} if success else None}}])

    ask = AssistantService._looked_up_instead
    assert ask(service(), "who is the tallest of the four?", after("")) == "brain: who is the tallest of the four?"
    assert ask(service(), "who won the most medals at the last Olympics?", after("")).startswith("search: ")
    assert ask(service(offline=True), "who won the most medals at the last Olympics?", after("")).startswith("brain: ")
    assert ask(service(), "who is the tallest?", after("SELECT 1")) is None and ask(service(), "who is the tallest?", after("", success=False)) is None
    for named in ("who is the tallest in staff.csv?", "who is the tallest in this table?", "who is the tallest in my staff spreadsheet?"):
        assert ask(service(), named, after("")) is None                 # the table was named: that it doesn't hold it is the answer


def test_the_calculation_can_be_seen():
    session = SessionState()
    session.last_table = dict(LAST)
    for text in ("show the calculation", "how did you work that out?", "show me the query"):
        assert request(text, session) == {"say": f"I ran this on all 397 rows of sales.csv:\n\n```sql\n{LAST['sql']}\n```"}
    assert request("show the calculation", SessionState()) is None


def test_a_spreadsheet_without_a_name_is_asked_for():
    assert "Which table do you mean?" in request("what's the total in this spreadsheet?", SessionState())["say"]


def test_the_router_sends_it_to_the_tool_and_leaves_simple_charts_alone():
    route = lambda text: IntentRouter(None).route(text, SessionState()).entities.get("plain_steps")
    assert route("total sales by month in sales.xlsx") == [("table_question", {"path": "sales.xlsx", "question": "total sales by month in the table"})]
    assert route("make a bar chart of revenue by city from sales.csv") == [("draw_chart", {"path": "sales.csv", "kind": "bar", "column": "revenue", "by": "city"})]
    assert route("chart sales.csv") == [("draw_chart", {"path": "sales.csv"})]
    for text in ("chart average price by city from sales.csv", "chart revenue by month from sales.csv"):              # these need a calculation
        assert route(text)[0][0] == "table_question"
    asked = IntentRouter(None).route("what's the total in this spreadsheet?", SessionState())
    assert "Which table do you mean?" in asked.response


# ------------------------------------------------------------------------------------------------ the answer
def test_the_figures_come_from_the_rows(sales):
    brain = Brain(plan("SELECT sum(quantity * unit_price) AS total_sales FROM sales", "Your total sales are {total_sales}.", total_sales="$"))
    value = answer(read(sales), "what are my total sales?", brain)
    assert value["text"] == "Your total sales are $207.50.\n\nWorked out from 6 rows of sales.csv."
    assert value["table_answer"] and value["sql"].startswith("SELECT sum") and value["rows"] == 6 and {"customer", "acme", "north"} <= set(value["words"])


def test_the_names_stand_before_the_figures(sales):
    text = answer(read(sales), "orders per region", Brain(plan("SELECT count(*) AS orders, region, year(date) AS year FROM sales GROUP BY region, year(date) ORDER BY region", "Orders per region:")))["text"]
    assert "| Region | Year | Orders |\n|---|---:|---:|\n| East | 2026 | 2 |" in text


def test_what_the_brain_is_told(sales):
    brain = Brain(plan("SELECT count(*) AS orders FROM sales", "There are {orders} orders."))
    answer(read(sales), "how many orders from Acme?", brain, before={"question": "total sales", "sql": "SELECT 1"})
    system, asked = brain.asked[0]
    assert system.role == "system" and asked.role == "user" and brain.options[0]["temperature"] == 0 and brain.options[0]["response_schema"]
    text = asked.content
    assert "- unit_price (“Unit Price”): number in $, 10 to 40" in text and "- customer (“Customer”): text, 3 different: Acme, Birch, Cobalt" in text and "- date (“Date”): date, 2026-01-05 to 2026-03-09" in text
    assert text.index('"sql": one SELECT') < text.index("Table sales") < text.index("The question before was: total sales") < text.index("Question (answer in English): how many orders from Acme?")


def test_the_language_is_that_of_the_question(sales):
    """An English question about euros was answered in German, one about marks in Dutch."""
    brain = Brain(*[plan("SELECT count(*) AS n FROM sales", "{n}.")] * 2)
    answer(read(sales), "Did I spend more in 2025 or in 2026, and how much each year?", brain)
    answer(read(sales), "Wie hoch waren unsere gesamten Umsätze im letzten Jahr, und welcher Kunde hat am meisten gekauft?", brain)
    assert "Question (answer in English): Did I" in brain.asked[0][1].content and "Question (answer in German): Wie hoch" in brain.asked[1][1].content


def test_many_different_words_are_shortened_to_those_the_question_may_mean(tmp_path):
    path = tmp_path / "a.csv"
    path.write_text("name,n\n" + "".join(f"Shop {number} {'Leeds' if number == 71 else 'York'},{number}\n" for number in range(90)), encoding="utf-8")
    said = described(read(path), "how much did the shop in Leeds sell?")
    assert "90 different, such as Shop 0 York" in said and "Shop 71 Leeds" in said


def test_one_line_is_enough_when_the_sentence_tells_everything(sales):
    brain = Brain(plan("SELECT region, sum(quantity * unit_price) AS total FROM sales GROUP BY region ORDER BY total DESC LIMIT 2", "The top two are {region} with {total} and {region#2} with {total#2}.", total="$"))
    text = answer(read(sales), "top 2 regions", brain)["text"]
    assert text.startswith("The top two are South with $120 and North with $50.\n\nWorked out") and "|" not in text


def test_a_list_is_never_told_as_its_first_row(sales):
    several = "SELECT customer, count(*) AS orders FROM sales GROUP BY customer HAVING count(*) > 1"
    text = answer(read(sales), "which customers ordered more than once?", Brain(plan(several, "The customers who ordered more than once are {customer}.")))["text"]
    assert text.startswith("The customers who ordered more than once are Acme and Birch.\n\n| Customer | Orders |")
    average = "SELECT region, avg(unit_price) AS average_price FROM sales GROUP BY region"
    text = answer(read(sales), "average price by region", Brain(plan(average, "The average price for each region is {average_price}.", average_price="$")))["text"]
    assert text.startswith("| Region | Average price |") and "| South | $40 |" in text
    text = answer(read(sales), "average price by region", Brain(plan(average, "Average price for each region:", average_price="$")))["text"]
    assert text.startswith("Average price for each region:\n\n| Region | Average price |")


def test_the_first_row_is_the_answer_to_a_question_about_the_most(sales):
    ranked = "SELECT region, sum(quantity * unit_price) AS total FROM sales GROUP BY region ORDER BY total DESC"
    text = answer(read(sales), "which region sold the most?", Brain(plan(ranked, "The region that sold the most is {region} with {total}.", total="$")))["text"]
    assert text.startswith("The region that sold the most is South with $120.\n\n| Region | Total |")


@pytest.mark.parametrize("say", ["Sales are 500.", "It was more than before: {total}.", "Sales increased to {total}.", "The answer is {nothing}.", "The second is {total#2}.", "Yes, {total}.", ""])
def test_a_figure_or_an_outcome_of_the_brains_own_is_not_told(sales, say):
    text = answer(read(sales), "what are the sales?", Brain(plan("SELECT sum(quantity * unit_price) AS total FROM sales", say, total="$")))["text"]
    assert text == "Total: $207.50.\n\nWorked out from 6 rows of sales.csv."


def test_a_fall_is_not_told_as_an_increase(sales):
    sql = "SELECT 100.0 * (sum(CASE WHEN region = 'East' THEN quantity END) - sum(CASE WHEN region = 'North' THEN quantity END)) / sum(CASE WHEN region = 'North' THEN quantity END) AS percent_change FROM sales"
    text = answer(read(sales), "by how much did the quantity increase from North to East?", Brain(plan(sql, "The quantity increased by {percent_change}.")))["text"]
    assert text.startswith("Percent change: -60%.")                     # and the percent sign although the brain forgot it


def test_two_figures_are_compared_here(sales):
    sql = "SELECT sum(CASE WHEN region = 'South' THEN quantity * unit_price END) AS south, sum(CASE WHEN region = 'North' THEN quantity * unit_price END) AS north FROM sales"
    text = answer(read(sales), "did South or North sell more?", Brain(plan(sql, "South sold {south} and North {north}.", south="$", north="$")))["text"]
    assert text.startswith("South sold $120 and North $50.\n\nThe difference is $70, with south 140% higher.\n\nWorked out")


def test_a_change_is_told_from_the_old_figure_to_the_new_one(sales):
    sql = "SELECT sum(CASE WHEN month(date) = 1 THEN quantity * unit_price END) AS sales_in_january, sum(CASE WHEN month(date) = 2 THEN quantity * unit_price END) AS sales_in_february FROM sales"
    text = answer(read(sales), "how did sales change from January to February?", Brain(plan(sql, "Sales were {sales_in_january} and then {sales_in_february}.", sales_in_january="$", sales_in_february="$")))["text"]
    assert text.startswith("Sales were $60 and then $55.50.\n\nFrom sales in january to sales in february that is a fall of $4.50, 7.5%.")
    turned = "SELECT 80 AS sales_2026, 100 AS sales_2025 FROM sales LIMIT 1"           # the older year comes first, however the query lists them
    assert "From sales 2025 to sales 2026 that is a fall of 20, 20%." in answer(read(sales), "how much did sales grow?", Brain(plan(turned)))["text"]


def test_a_query_that_fails_is_written_once_more(sales):
    brain = Brain(plan("SELECT sum(amount) AS total FROM sales", "It is {total}."), plan("SELECT sum(quantity) AS total FROM sales", "It is {total}."))
    assert answer(read(sales), "how many pieces?", brain)["text"].startswith("It is 10.")
    assert "SQLite refused the query: no such column: amount" in brain.asked[1][-1].content
    with pytest.raises(NoTable, match="could not turn that into a calculation"):
        answer(read(sales), "how many pieces?", Brain(plan("SELECT x FROM sales"), plan("SELECT y FROM sales")))


def test_a_misspelt_name_is_found_by_the_closest_one(sales):
    brain = Brain(plan("SELECT count(*) AS orders FROM sales WHERE customer = 'Acmee'", "{orders} orders.") | {"sql": "SELECT region FROM sales WHERE customer = 'Acmee'"},
                  plan("SELECT count(*) AS orders FROM sales WHERE customer = 'Acme'", "There are {orders} orders."))
    assert answer(read(sales), "how many orders from Acmee?", brain)["text"].startswith("There are 3 orders.")
    assert "customer has no “Acmee”; closest: Acme" in brain.asked[1][-1].content


def test_nothing_that_fits_is_said_as_it_is(sales):
    same = plan("SELECT sum(quantity) AS total FROM sales WHERE date > '2027-01-01'", "It is {total}.")
    value = answer(read(sales), "how many pieces in 2027?", Brain(same, same))
    assert value["text"] == "No row of sales.csv fits that.\n\nWorked out from 6 rows of sales.csv."


def test_what_the_table_does_not_hold(sales):
    value = answer(read(sales), "what is the profit?", Brain(plan("", "The table holds no costs, so the profit can't be worked out.")))
    assert value["text"] == "The table holds no costs, so the profit can't be worked out. Its columns are: Date, Customer, Region, Quantity, Unit Price."
    assert "doesn't hold what is needed" in answer(read(sales), "what is the profit?", Brain(plan("", "It is 500.")))["text"]
    assert "doesn't hold what is needed" in answer(read(sales), "what is the profit?", Brain("no JSON at all"))["text"]


def test_a_real_difference_and_a_link_are_told_in_words(tmp_path):
    cases = {case.id: case for case in table_cases.make(tmp_path, 7)}
    book = read(cases["trial-real"].path)
    sql = "SELECT avg(CASE WHEN group_ = 'treated' THEN response END) AS treated, avg(CASE WHEN group_ = 'control' THEN response END) AS control, p_difference(response, group_) AS chance FROM trial"
    text = answer(book, cases["trial-real"].question, Brain(plan(sql, "Treated: {treated}, control: {control}.")))["text"]
    assert "Chance alone would bring about a result like this in about 4 of 1,000 cases, so it is probably real" in text and table_cases.right(cases["trial-real"], text) and "Chance:" not in text
    text = answer(book, cases["trial-link"].question, Brain(plan("SELECT corr(dose_mg, response) AS link, p_corr(dose_mg, response) AS chance", "The link is {link}.")))["text"]
    assert text.startswith("There is a strong link between the two (correlation 0.") and "That alone doesn't show that one causes the other." in text and "|" not in text.split("Worked")[0]
    weak = answer(book, "is sleep different between the batches?", Brain(plan("SELECT p_difference(sleep_hours, batch) AS chance FROM trial", "")))["text"]
    assert "too weak to tell from chance" in weak or "probably real" in weak


@pytest.mark.parametrize(("value", "unit", "name", "said"), [
    (1234.5, "$", "total", "$1,234.50"), (12.0, "", "orders", "12"), (0.1234567, "", "link", "0.123"), (45.678, "%", "share", "45.7%"), (11.96, "%", "share", "12.0%"), (12.0, "%", "share", "12%"), (28.44, "kg", "weight", "28.44 kg"), (2026.0, "", "year", "2026"), (3, "", "month", "March"), (None, "$", "x", "–"),
    ("2026-03-14", "", "day", "14 March 2026"), ("2026-03", "", "month", "March 2026"), ("2026-03-14 09:30:00", "", "when", "14 March 2026, 09:30"), ("2026-Q1", "", "quarter", "2026-Q1"), ("Acme", "", "customer", "Acme"), (10_001.0, "", "order_id", "10001"),
])
def test_values_are_shown_as_people_read_them(value, unit, name, said):
    assert shown(value, unit, name) == said


def test_money_without_a_currency_keeps_its_cents():
    assert [shown(11919.1, "", name) for name in ("total_takings", "revenue", "average_price", "weight", "price_change", "number_of_paid_orders")] == ["11,919.10", "11,919.10", "11,919.10", "11,919.1", "11,919.1", "11,919.1"]
    assert shown(1200.0, "", "total_cost") == "1,200" and shown(0.5, "", "price") == "0.50" and shown(0.0034, "", "price") == "0.0034"


def test_a_sentence_speaks_to_the_owner():
    result = Result(["total"], [(5.0,)])
    assert sentence("My sales are {total}, and I spent {total}.", "?", result, {}, set())[0] == "Your sales are 5, and you spent 5."
    assert sentence("the total is ${total}", "?", result, {"total": "$"}, set())[0] == "The total is $5."
    assert sentence("it is {total} € in all", "?", result, {"total": "€"}, set())[0] == "It is €5 in all."


# ------------------------------------------------------------------------------------------------ charts, overview, files
def test_a_chart_of_the_result(sales, tmp_path, monkeypatch):
    monkeypatch.setattr(charts, "ROOT", tmp_path / "charts")
    sql = "SELECT year_month(date) AS month, sum(quantity * unit_price) AS total_sales FROM sales GROUP BY month ORDER BY month"
    value = answer(read(sales), "chart sales by month", Brain(plan(sql, "Sales by month:", total_sales="$")), chart=True)
    assert Path(value["picture"]).is_file() and value["picture"] in value["text"] and "| January 2026 | $60 |" in value["text"]
    alone = answer(read(sales), "chart total sales", Brain(plan("SELECT sum(quantity) AS total FROM sales", "It is {total}.")), chart=True)
    assert "picture" not in alone                                       # one figure is no chart


def test_an_overview_is_counted_and_its_findings_are_worked_out(sales):
    brain = Brain({"findings": [plan("SELECT region, sum(quantity * unit_price) AS total FROM sales GROUP BY region ORDER BY total DESC LIMIT 1", "{region} leads with {total}.", total="$"),
                                plan("SELECT nothing FROM sales", "This fails: {nothing}."), plan("SELECT count(DISTINCT customer) AS customers FROM sales", "There are {customers} customers, 40% more than before.")]})
    value = overview(read(sales), brain)
    text = value["text"]
    assert text.startswith("**sales.csv**: 6 rows, 5 columns, 5 January 2026 to 9 March 2026.\n\n| Column |")
    assert "| Customer | 3 different, most often Acme (3) |  |" in text and "| Unit Price | $10 to $40, average $22.92 |  |" in text
    assert "**What stands out**\n- South leads with $120." in text and "40%" not in text and "fails" not in text and value["findings"] == 1
    assert "“total Quantity by Customer”" in text and "“chart Quantity by month”" in text


def test_an_overview_needs_no_findings(sales):
    class Silent:
        def generate(self, *_args, **_options):
            raise RuntimeError("the model server is gone")

    text = overview(read(sales), Silent())["text"]
    assert "What stands out" not in text and "6 rows, 5 columns" in text


def _permissions(tmp_path: Path) -> PermissionManager:
    return PermissionManager({"default": "ALLOW", "permissions": {}, "allowed_roots": [".", str(tmp_path)]}, tmp_path)


def test_a_name_with_a_space_begins_before_the_last_word(sales, tmp_path):
    """"... in pottery sales.csv?" was read as "sales.csv" (live, 2026-12-24)."""
    pottery = tmp_path / "pottery sales.csv"
    pottery.write_text(sales.read_text(encoding="utf-8"), encoding="utf-8")
    find = lambda **wanted: {"files": [{"name": "sales.csv", "path": str(sales)}, {"name": "pottery sales.csv", "path": str(pottery)}]}
    brain = Brain(plan("SELECT count(*) AS orders FROM pottery_sales", "There are {orders} orders."))
    asks = TableQuestions(lambda: brain, _permissions(tmp_path), find)
    asked = request("how many orders are in pottery sales.csv?")
    assert asked["path"] == "sales.csv" and asks._whole_name("sales.csv", asked["question"]) == (str(pottery), "how many orders are in the table?")
    assert asks._whole_name("sales.csv", "how many orders are in the table?") == ("sales.csv", "how many orders are in the table?")           # no longer name fits
    assert asks.ask(**asked)["path"] == str(pottery)
    nowhere = TableQuestions(lambda: brain, find=lambda **wanted: {"files": []})
    for said, name in (("which town took the most money in pottery sales.csv?", "pottery sales.csv"), ("how many orders are in sales.csv?", "sales.csv"), ("what is the total of my old pottery sales.csv?", "old pottery sales.csv")):
        with pytest.raises(NoTable, match=f"no table called “{name}” in your folders"):
            nowhere.ask(**request(said))


def test_the_file_is_found_by_its_name(sales, tmp_path):
    old = tmp_path / "sales old.csv"
    old.write_text("a,b\n1,2\n", encoding="utf-8")
    asked = []

    def find(**wanted):
        asked.append(wanted)
        rows = [{"name": "sales.csv", "path": str(sales)}, {"name": "sales old.csv", "path": str(old)}, {"name": "sales.docx", "path": "x"}]
        return {"files": rows if "sales" in wanted["words"] else []}

    asks = TableQuestions(lambda: Brain(plan("SELECT count(*) AS orders FROM sales", "There are {orders} orders.")), _permissions(tmp_path), find)
    text = asks.ask(words="sales", question="how many orders?")["text"]
    assert text.startswith("There are 6 orders.") and text.endswith(f"I took the newest file that fits, {sales}. Others that fit: sales old.csv.")
    assert asked[0] == {"words": "sales", "kind": "spreadsheet"}
    assert "I took" not in asks_for(asks, path="sales.csv")             # named exactly: no other one is meant
    with pytest.raises(NoTable, match="I find no table called “budget”"):
        asks.ask(words="budget", question="total?")


def asks_for(asks: TableQuestions, **wanted) -> str:
    asks.model = lambda: Brain(plan("SELECT count(*) AS orders FROM sales", "There are {orders} orders."))
    return asks.ask(question="how many orders?", **wanted)["text"]


def test_what_is_missing_is_said(sales, tmp_path):
    asks = TableQuestions(lambda: None, _permissions(tmp_path))
    with pytest.raises(NoTable, match="My brain isn't running"):
        asks.ask(path=str(sales), question="total?")
    for wanted, said in (({}, "Which table do you mean"), ({"path": str(sales)}, "What do you want to know"), ({"path": str(sales), "question": "  "}, "What do you want to know")):
        with pytest.raises(NoTable, match=said):
            asks.ask(**wanted)


def test_a_file_outside_the_owners_folders_is_not_read(tmp_path):
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}, "allowed_roots": ["."]}, tmp_path / "own"))
    (tmp_path / "own").mkdir()
    (tmp_path / "secret.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    register_table_tools(registry, lambda: Brain(), registry.permissions)
    result = registry.execute("table_question", {"path": str(tmp_path / "secret.csv"), "question": "total a?"})
    assert not result.success


def test_a_chart_of_what_the_one_was_chosen_from(sales):
    """"Which town took the most?", then "draw that as a bar chart" (live, 2026-12-24: "I find no figures in my last answer")."""
    from app.charts import NO_FIGURES, chart_that

    messages = [{"role": "user", "content": "which region sold most?"}, {"role": "assistant", "content": "The region that sold the most is North, with 11,919.1."}]
    session = SessionState()
    session.last_table = {"path": str(sales), "question": "which region sold most?", "sql": "SELECT region, sum(total) AS total FROM sales GROUP BY region ORDER BY total DESC LIMIT 1", "rows": 6, "words": [], "asked": "which region sold most?"}
    session.last_user_input = "which region sold most?"
    table = chart_that("draw that as a bar chart", session, messages)["table"]
    assert table["path"] == str(sales) and table["chart"] and "every one of them" in table["question"] and table["question"].endswith("as a bar chart") and "LIMIT 1" in table["before"]["sql"]
    session.last_user_input = "thanks"                                       # something else was said in between
    assert chart_that("draw that as a bar chart", session, messages) == {"say": NO_FIGURES}


def test_the_reply_in_the_chat_and_the_next_question(sales, tmp_path):
    registry = ToolRegistry(_permissions(tmp_path))
    register_table_tools(registry, lambda: Brain(plan("SELECT count(*) AS orders FROM sales", "There are {orders} orders.")), registry.permissions)
    result = registry.execute("table_question", {"path": str(sales), "question": "how many orders are there?"})
    history = [{"tool": "table_question", "arguments": {}, "result": {"success": True, "output": result.output}, "verification": {"passed": True}}]
    assert told(history).startswith("There are 6 orders.")
    session = SessionState()
    session.update_from_outcome(SimpleNamespace(history=history, status="completed", goal="x"))
    assert session.last_table["path"] == str(sales) and request("and by region?", session)["before"]["sql"] == "SELECT count(*) AS orders FROM sales"


def test_an_attached_table_can_be_asked_about(sales, tmp_path):
    session = SessionState()
    line = remember(session, sales)
    assert line == "Ask me about its figures; I count them on all rows, for example “total Quantity by Customer”, “chart Quantity by month”, “which Region has the highest average Unit Price?”."
    assert request("which customer bought most?", session) == {"path": str(sales), "question": "which customer bought most?"}
    (tmp_path / "a.txt").write_text("hello", encoding="utf-8")
    (tmp_path / "b.csv").write_text("", encoding="utf-8")
    assert remember(SessionState(), tmp_path / "a.txt") == "" and remember(SessionState(), tmp_path / "b.csv") == ""


def _years(tmp_path: Path) -> Path:
    from openpyxl import Workbook

    book = Workbook()
    book.remove(book.active)
    for year, rows in ((2025, [("2025-01-05", "Rent", 800), ("2025-02-01", "Travel", 100)]), (2026, [("2026-01-05", "Rent", 850), ("2026-03-01", "Travel", 60), ("2026-03-02", "travel", 40)])):
        sheet = book.create_sheet(str(year))
        sheet.append(["Date", "Category", "Amount"])
        for row in rows:
            sheet.append(row)
    notes = book.create_sheet("Limits")
    for row in (("Category", "Limit"), ("Rent", 900), ("Travel", 500)):
        notes.append(row)
    path = tmp_path / "expenses.xlsx"
    book.save(path)
    return path


def test_sheets_with_the_same_columns_are_asked_together(tmp_path):
    """One sheet per year: "in both years together" was answered with two sums, or from one of the sheets."""
    book = read(_years(tmp_path))
    assert book.parts == ("c_2025", "c_2026") and book.rows == 7 and len(book.together.rows) == 5
    said = described(book, "travel in both years")
    assert "The sheets c_2025 (“2025”, 2 rows), c_2026 (“2026”, 3 rows) are tables with the same columns. all_sheets holds the rows of all of them, with the column sheet" in said
    assert said.count("- amount (“Amount”)") == 1 and "- amount (“Amount”): number, 40 to 850" in said and "- category (“Category”): text, 2 different: Travel, Rent" in said and "Table limits (“Limits”), 2 rows" in said
    text = answer(book, "how much on travel in both years?", Brain(plan("SELECT sum(amount) AS total FROM all_sheets WHERE category = 'TRAVEL'", "It is {total}.")))["text"]
    assert text == "It is 200.\n\nWorked out from 5 rows of expenses.xlsx, sheets “2025” and “2026”."
    text = answer(book, "travel per year", Brain(plan("SELECT sheet AS year, sum(amount) AS total FROM all_sheets WHERE category = 'travel' GROUP BY sheet ORDER BY sheet", "Travel per year:")))["text"]
    assert "| 2025 | 100 |" in text and "| 2026 | 100 |" in text
    assert "sheet “2026”" in answer(book, "travel in 2026", Brain(plan("SELECT sum(amount) AS total FROM c_2026 WHERE category = 'travel'", "It is {total}.")))["text"]


def test_an_overview_of_a_workbook_with_a_sheet_per_year(tmp_path):
    text = overview(read(_years(tmp_path)), Brain({"findings": []}))["text"]
    assert text.startswith("**expenses.xlsx, 2 sheets with the same columns**: 5 rows, 3 columns, 5 January 2025 to 2 March 2026.") and "| Sheet | 2 different, most often 2026 (3) |  |" in text and "sheet “Limits”**: 2 rows, 2 columns" in text
    assert "“total Amount by Sheet”" in text


def test_sheets_that_differ_stay_apart(tmp_path):
    from openpyxl import Workbook

    book = Workbook()
    book.remove(book.active)
    for title, rows in (("EU", [("item", "price"), ("a", "€5"), ("b", "€6")]), ("US", [("item", "price"), ("a", "$5"), ("b", "$6")]), ("Stock", [("item", "pieces"), ("a", 5), ("b", 6)])):
        sheet = book.create_sheet(title)
        for row in rows:
            sheet.append(row)
    book.save(tmp_path / "prices.xlsx")
    assert read(tmp_path / "prices.xlsx").together is None              # euros and dollars are not added up


def test_a_plan_is_offered_the_tool_for_questions_only():
    from app.agent.planner import Planner

    planner = Planner.__new__(Planner)
    planner.registry = SimpleNamespace(names=lambda: ["table_question", "read_file", "write_file", "calculate", "python_execute_code"])
    assert "table_question" in planner._candidate_tools("In D:/shop/orders.csv, which customer ordered most often?")
    for goal in ("Read orders.csv, add a column total and save it as totals.csv", "Sort orders.csv by date", "Convert orders.csv into totals.xlsx"):
        assert "table_question" not in planner._candidate_tools(goal), goal


# ------------------------------------------------------------------------------------------------ the benchmark itself
def test_the_benchmark_knows_its_answers(tmp_path):
    """The same seed gives the same questions; the right figures are recognised and wrong ones are not."""
    first, again = table_cases.make(tmp_path / "a", 11), table_cases.make(tmp_path / "b", 11)
    assert [(case.id, case.question, case.expect) for case in first] == [(case.id, case.question, case.expect) for case in again] and len(first) == 45 and len({case.id for case in first}) == 45
    total = next(case for case in first if case.id == "sales-total")
    assert table_cases.right(total, f"Sales were ${total.expect[0]:,.2f}.") and not table_cases.right(total, f"Sales were ${total.expect[0] * 1.01:,.2f}.")
    three = next(case for case in first if case.id == "sales-top3")
    ordered = [*three.expect[0]]
    assert table_cases.right(three, f"{', '.join(ordered)} with {three.expect[1]:,.2f}") and not table_cases.right(three, f"{', '.join(reversed(ordered))} with {three.expect[1]:,.2f}")


def test_the_right_queries_give_the_benchmarks_answers(tmp_path):
    """SQL on the files and plain Python on the rows agree, so a miss in the live run is the brain's."""
    cases = {case.id: case for case in table_cases.make(tmp_path, 23)}
    worth = "quantity * unit_price"
    for case, sql in (("sales-region", f"SELECT region FROM sales GROUP BY region ORDER BY sum({worth}) DESC LIMIT 1"), ("sales-order_value", f"SELECT avg({worth}) AS a FROM sales"), ("sales-median", "SELECT median(unit_price) AS m FROM sales"),
                      ("sales-quarters", f"SELECT year_quarter(order_date) AS q, sum({worth}) AS s FROM sales WHERE year(order_date) = 2026 GROUP BY q ORDER BY q"), ("sales-weekday", f"SELECT weekday(order_date) AS d FROM sales GROUP BY d ORDER BY sum({worth}) DESC LIMIT 1"),
                      ("sales-returned", "SELECT 100.0 * avg(returned = 'yes') AS share FROM sales"), ("staff-sum", "SELECT sum(salary) AS s FROM staff"), ("staff-longest", "SELECT name FROM staff ORDER BY started LIMIT 1"), ("staff-all", "SELECT count(*) AS n FROM staff"),
                      ("marks-best", "SELECT student FROM marks GROUP BY student ORDER BY avg(mark) DESC LIMIT 1"), ("marks-below", "SELECT count(*) AS n FROM marks WHERE mark < 5"), ("marks-march", "SELECT count(*) AS n FROM marks WHERE month(date) = 3"),
                      ("expenses-more", "SELECT (SELECT sum(amount) FROM c_2025) AS a, (SELECT sum(amount) FROM c_2026) AS b"), ("expenses-monthly", "SELECT sum(amount) / count(DISTINCT year_month(date)) AS a FROM c_2026"),
                      ("trial-doses", "SELECT dose_mg, avg(response) AS a FROM trial GROUP BY dose_mg ORDER BY dose_mg"), ("trial-highest", "SELECT patient FROM trial ORDER BY response DESC LIMIT 1")):
        text = answer(read(cases[case].path, day_first=False), cases[case].question, Brain(plan(sql)))["text"]
        assert table_cases.right(cases[case], text), (case, cases[case].expect, text)


def test_the_tool_is_offered_in_the_catalog():
    from app.capabilities import CATALOG

    area = next(area for area in CATALOG if area.key == "tables")
    assert area.tools == table_questions.TOOL_NAMES
    for example in area.examples:
        steps = IntentRouter(None).route(example, SessionState()).entities.get("plain_steps")
        assert steps and steps[0][0] == "table_question", example
