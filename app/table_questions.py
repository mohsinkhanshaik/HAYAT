"""Questions about the owner's own tables, answered with figures the computer worked out.

"Which region sold most in sales.xlsx?", "the average price per month", "is the difference between the two groups real?",
"analyse expenses.csv": the brain writes one SELECT for the question and a sentence with places for the figures, SQLite works
the SELECT out on all rows (app/tables.py), and the figures are put into the sentence here. Before, the brain got the first
part of the file as text and added up in its head.
"""
from __future__ import annotations

import csv
import difflib
import json
import logging
import re
import statistics
import threading
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from app.charts import in_time, with_unit
from app.logging import log_swallowed
from app.models.base import HELPER, Message
from app.tables import KINDS, NoTable, Query, Refused, Result, Table, Workbook, read

_log = logging.getLogger(__name__)
TOOL_NAMES = ("table_question", "find_rule")
#: The name under which the owner's own books are asked like a table (app/own_books.py).
OWN_BOOKS = "your books"
#: Rows of a result shown in the chat, and different words of a column the brain is told.
SHOWN, TOLD = 25, 25
FINDINGS = 4

# ------------------------------------------------------------------------------------------------ what is asked
_ENDING = r"\.(?:xlsx|xlsm|csv|tsv|jsonl|ndjson)"
_FILE = re.compile(rf"(?:\"(?P<quoted>[^\"]+{_ENDING})\"|“(?P<curly>[^”]+{_ENDING})”|(?P<full>[a-z]:[\\/][^\"<>|*?\n]*?{_ENDING})|(?<![^\s\"“”<>|*?()\[\]])(?P<plain>[^\s\"“”<>|*?()\[\]]{{1,260}}{_ENDING}))(?![\w.])", re.I)
_SHEET = r"(?:spread\s?sheets?|excel(?:\s+(?:file|sheet|table|workbook|document))?|work\s?books?|(?:csv|xlsx)(?:\s+file)?)"
_NAMED = re.compile(rf"\b(?:in|from|of|with|using|at|on|for|to|about|analy[sz]e|summari[sz]e|describe|explore)\s+(?P<whose>my|the|our|this|that|these|attached|his|her|their)?\s*(?:attached\s+|latest\s+|newest\s+)?"
                    rf"(?P<words>(?:[\w&'’-]+\s+){{0,4}}?)(?:{_SHEET})\b(?:\s+(?:called|named)\s+[\"“]?(?P<called>[\w &'’-]{{2,60}}?)[\"”]?(?=\s*[?.!,]|\s*$))?", re.I)
_IT = re.compile(rf"\b(?:this|that|the|attached|it|its)\s+(?:attached\s+)?(?:{_SHEET}|table|file|data)\b|\b(?:in|of|from)\s+(?:it|there)\b", re.I)
#: Work on the file, or with a script: other tools do that.
_OTHER_WORK = re.compile(r"\b(?:write|save|creat\w*|convert\w*|export\w*|renam\w*|mov(?:e|ing)|cop(?:y|ies)|delet\w*|remov\w*|send\w*|e-?mail\s+(?:it|this|the)|upload\w*|clean(?:\s+up|\s+the|\s+it)|cleanup|fix|add\s+(?:a|an|the|this|these|another|new|"
                         r"\d+)\s+\w+|append\w*|updat\w*|replac\w*|merg\w*|import\w*|insert\w*|fill\s+in|translat\w*|python|script|code|macro|formula\s+for|predict\w*|forecast\w*|causal\w*|(?:the\s+)?effects?\s+of|train\w*|model\s+(?:from|on|with)|"
                         r"open|close|print|attach|find\s+(?:my|the|a)\s+(?:file|spreadsheet)|where\s+is|zip|compress|learn\s+(?:from|this)|remember\s+(?:this|that|the))\b", re.I)
#: An order to change what the file holds: "Raise all prices in data/prices.csv by 10%" was answered with the prices per 10%.
_CHANGES_IT = re.compile(r"^\W*(?:(?:please|now|then|and|also|can\s+you|could\s+you|would\s+you|i\s+(?:want|need)\s+you\s+to|let['’]?s)\s+)*(?:raise|lower|increase|decrease|reduce|cut|multiply|divide|double|halve|"
                         r"triple|round|change|set|correct|edit|modify|adjust|swap|mark|label|highlight|strip|trim|normali[sz]e|dedup\w*|anonymi[sz]e|mask|blank|drop|apply|put(?!\s+together)|turn)\b", re.I)
_ASKS = re.compile(r"\?|\b(?:what|which|who|whom|whose|how\s+(?:many|much|often|long|old|high|big)|when|where|is|are|does|do|did|was|were|has|have|average|mean|median|totals?|sums?|add\s+up|counts?|number\s+of|top|bottom|highest|lowest|"
                   r"largest|smallest|biggest|most|least|fewest|best|worst|compar\w+|differen\w+|correlat\w+|relationship|relation|link|trends?|per|by|shares?|percent\w*|proportion|list|show|give|tell|rank\w*|group\w*|break\s*down|"
                   r"analy[sz]\w*|summar\w*|describe|overview|insights?|explore|chart|graph|plot|draw|calculate|work\s+out|unique|distinct|duplicates?|maximum|minimum|max|min|growth|change)\b", re.I)
_OVERVIEW = re.compile(r"(?:(?:please|can\s+you|could\s+you|would\s+you|hayat,?|now|quickly)\s+)*(?:(?:analy[sz]e|summari[sz]e|describe|explore|examine|look\s+(?:at|into|through)|check\s+out|go\s+through|(?:give|show)\s+me\s+(?:an?\s+|the\s+|some\s+)?"
                       r"(?:overview|summary|analysis|insights?|description)\s+(?:of|from|on|into|about)|(?:an?\s+)?(?:overview|summary|analysis)\s+of|insights?\s+(?:from|on|into)|what(?:['’]s|\s+is|\s+are|\s+does|\s+do)?(?:\s+there)?\s+in|tell\s+me\s+about|"
                       r"what\s+(?:does|do|can\s+you\s+tell\s+me\s+(?:about|from)))\s+)?\s*(?:the\s+(?:data|table|file)\s+(?:in|from)\s+)?(?:my\s+|the\s+|this\s+|that\s+|attached\s+)*@(?:\s+(?:contain|show|say|tell\s+(?:me|us)|for\s+me|please|and\s+tell\s+me\s+(?:what|anything)"
                       r"[\w\s]{0,40}))*\s*[?.!]*", re.I)
#: "What is a good price for a desk?" and "tips for saving money on office costs" ask for an opinion, even when the last table had desks and an office in it.
_ADVICE = re.compile(r"\b(?:good|fair|normal|typical|reasonable|usual)\s+(?:price|salary|pay|rate|amount|number|mark|grade)\b|\bshould\s+(?:i|we|you)\b|\b(?:recommend\w*|definition\s+of|meaning\s+of|what\s+does\s+[\w\s]{1,30}\s+mean|tips?|advice|advise|ideas?|"
                     r"suggest\w*|how\s+(?:can|could|do|would|might)\s+(?:i|we|you|one)|how\s+to|why|explain|reasons?\s+(?:for|why|behind)|what\s+(?:can|could)\s+(?:i|we|you)\s+do)\b", re.I)
#: "What if I raise my prices by 10 percent?" and "is 45 pounds an hour enough if I want 2500 a month?" were answered from the last hours worked, and
#: "make a quote for Harbour Cafe" with "your books have no table for quotes" (2026-12-23): thinking ahead and making something new are no
#: questions about rows. "What if I leave out Dubai?" is one.
_THINKS_AHEAD = re.compile(r"\b(?:what\s+(?:if|happens\s+(?:if|when))|if\s+(?:i|we|you|he|she|they|it|the|my|our|prices?|everyone|nobody)|suppos(?:e|ing)|assum(?:e|ing)|imagine|enough|worth\s+(?:it|doing)|realistic\w*|afford)\b", re.I)
_LEAVES_OUT = re.compile(r"\b(?:without|exclud\w*|leav\w+\s+out|only|ignor\w*|except|count\w*|includ\w*|filter\w*)\b", re.I)
_MAKES_NEW = re.compile(r"^\W*(?:(?:please|now|then|and|also|ok(?:ay)?|hayat|can\s+you|could\s+you|would\s+you|i\s+(?:want|need)(?:\s+you\s+to)?)[\s,]+)*(?:make|create|write|draft|prepare|generate|compose|give\s+me|do)\s+(?:me\s+)?(?:an?|the|another|one)\s+(?:[\w-]+\s+){0,3}?"
                        r"(?:quote|quotation|estimate|offer|invoice|bill|receipt|reminder|letter|e-?mail|message|post|contract|proposal|agreement|poem|story|joke|song|essay|article|plan|picture|image|logo|website|page|presentation|slides?|reminder)\b", re.I)
#: A whole question about the owner's books is recognised by itself (app/own_books.question), so after one of their answers only words that hang on it go on
#: from there: "and how much on software?", "as a chart", "which of them is overdue?". "My plan: price 450, 20 leads a month … save it as my business model" and
#: "which is better for me: two big clients or ten small ones?" were answered with what the table doesn't hold (2026-12-23).
_OF_THE_ANSWER = re.compile(r"^\W*(?:(?:hayat|please|now|ok(?:ay)?|so)[\s,]+)*(?:and|but|or|also|what\s+about|how\s+about|only|just|(?:the\s+)?same|by|per|for|in|on|without|excluding|except|including|since|until|before|after|sort\w*|order\w*|group\w*|break|split|top|bottom|as\s+an?|"
                            r"which\s+(?:one|of|month|week|day|year|was|category)|(?:show|draw|give|make|plot|put|list)\s+(?:me\s+)?(?:it|that|this|them|those|these|the\s+same))\b|\b(?:of\s+(?:them|those|these|that)|(?:that|those|these|them|it)\s+(?:as|by|per|in|for)|(?:that|this|last)\s+one)\b", re.I)
#: Right after an answer about a table these words mean its rows: "and who earns the most?", "what did I spend per month on average in 2026?".
_COUNTING = re.compile(r"\b(?:how\s+(?:many|much|often)|averages?|mean|median|totals?|sum|most|least|fewest|highest|lowest|largest|smallest|biggest|best|worst|oldest|youngest|longest|shortest|tallest|earliest|latest|newest|first|last|"
                       r"cheapest|dearest|top\s+\w+|bottom\s+\w+|per\s+\w+|by\s+\w+|percent\w*|shares?|proportion|growth|trends?|compared?|difference|each|every|(?:over|under|above|below|more\s+than|less\s+than|fewer\s+than|at\s+least|between)\s+[$€£₹]?\d[\d.,]*)\b", re.I)
#: … unless they speak of something no table of the owner's holds.
_ELSEWHERE = re.compile(r"\b(?:weather|forecast|news|remind\w*|alarms?|timers?|you|your|yourself|hayat|world|earth|countr(?:y|ies)|planets?|history|capital|president|population|joke|movies?|films?|songs?|album|recipe|price\s+of\s+(?:gold|oil|bitcoin)|"
                        r"thank\w*|please\s+stop|in\s+(?:english|german|french|spanish|hindi|arabic|urdu))\b", re.I)
_CHART = re.compile(r"\b(?:charts?|graphs?|plot(?:ted)?|draw|diagrams?|pie|visuali[sz]e)\b", re.I)
_CALCULATION = re.compile(r"(?:(?:please|can\s+you|could\s+you)\s+)*(?:(?:show|give|tell)(?:\s+me)?\s+(?:the\s+|your\s+)?(?:calculation|query|sql|workings?|working\s+out)|(?:what|which)\s+(?:query|sql|calculation)\s+(?:was\s+(?:it|that)|did\s+you\s+(?:use|run))|"
                          r"how\s+(?:did|do)\s+you\s+(?:work|calculate|compute|figure|get|find|count|come\s+(?:up\s+with|to))\s*(?:that|this|it|these|those)?(?:\s+(?:out|figures?|numbers?|results?))*)\s*[?.!]*", re.I)
_GOES_ON = re.compile(r"^\s*(?:and|but|also|now|only|just|then|or|what\s+about|how\s+about|same|the\s+same|by|per|for|in|on|without|excluding|except|including|sort\w*|order\w*|top|bottom|show|list|make|as\s+an?|break|split|group\w*|compared?|since|until|"
                      r"which|who|how\s+(?:many|much)|what|when|is|are|does|did|draw|chart|plot)\b", re.I)
_SMALL = frozenset("the and for with what which who how many much when where are was were does did from that this these those per by top show list give tell average mean total sum count number most least best worst highest lowest "
                   "about only just also now without each every all any our your his her their them they have has had can could would should will not than then there here into over under between among more less".split())


def _table_in(text: str) -> tuple[str, str] | None:
    """(the file named in the sentence, the sentence with "@" in its place)."""
    match = _FILE.search(text)
    if not match:
        return None
    path = (match["quoted"] or match["curly"] or match["full"] or match["plain"]).strip().rstrip(".,;")
    return path, f"{text[:match.start()]}@{text[match.end():]}"


def request(text: str, session: Any = None) -> dict[str, Any] | None:
    """The arguments of ``table_question`` for a question about a table file, {"say": ...} when the table is missing, or None."""
    said = " ".join(str(text or "").split())
    if not said or len(said) > 1200:
        return None
    last = dict(getattr(session, "last_table", None) or {})
    if _ADVICE.search(said):
        return None
    if last and _CALCULATION.fullmatch(said) and last.get("sql"):
        return {"say": f"I ran this on all {last['rows']:,} {'records' if last['path'] == OWN_BOOKS else 'rows'} of {Path(last['path']).name}:\n\n```sql\n{last['sql']}\n```"}
    found = _table_in(said)
    if found:
        path, rest = found
        if _FILE.search(rest) or _OTHER_WORK.search(rest) or _CHANGES_IT.search(rest):   # two files, or something to be done with it
            return None
        if rest.strip(" ?.!") == "@":                                    # a name alone may be the answer to "which file?"
            return None
        if _OVERVIEW.fullmatch(rest.strip()):
            return {"path": path, "overview": True}
        return {"path": path, "question": rest.replace("@", "the table"), **({"chart": True} if _CHART.search(rest) else {})} if _ASKS.search(rest) else None
    if _OTHER_WORK.search(said) or _CHANGES_IT.search(said):
        return None
    if match := _NAMED.search(said):
        words = " ".join(match["called"].split() if match["called"] else [word for word in match["words"].split() if word.casefold() not in ("own", "new", "old", "last", "latest", "attached", "same", "following", "an", "a")])
        rest = f"{said[:match.start('whose') if match['whose'] else match.start('words')]}@{said[match.end():]}"
        overview = _OVERVIEW.fullmatch(rest.strip()) is not None
        if words and (match["whose"] or match["called"]) and (overview or _ASKS.search(rest)):
            return {"words": words, **({"overview": True} if overview else {"question": rest.replace("@", "the table"), **({"chart": True} if _CHART.search(rest) else {})})}
        if not words and match["whose"] and (overview or _ASKS.search(rest)):
            if last:
                return {"path": last["path"], **({"overview": True} if overview else {"question": rest.replace("@", "the table"), **({"chart": True} if _CHART.search(rest) else {}), **_before(last)})}
            return {"say": "Which table do you mean? Give me its name or attach it, for example “total sales by month in sales.xlsx”."}
        return None
    if not last or len(said.split()) > 24 or _MAKES_NEW.match(said) or _THINKS_AHEAD.search(said) and not _LEAVES_OUT.search(said):
        return None
    if last["path"] == OWN_BOOKS and (len(said.split()) > 12 or not _OF_THE_ANSWER.search(said) or re.search(r"(?i)\b(?:better|worse|smarter|wiser)\s+(?:for|to)\b", said)):
        return None
    # The conversation is about a table: "and by month?", "which customer bought most?", "only for Dubai", "as a chart".
    named = {word for word in re.findall(r"[^\W_]{3,}", said.casefold()) if word not in _SMALL}
    known = set(last.get("words") or ())
    near = {word for word in named if word in known or word.rstrip("s") in known or word + "s" in known}
    if (near and (_ASKS.search(said) or _GOES_ON.search(said))) or (_IT.search(said) and _ASKS.search(said)) or (last.get("sql") and _GOES_ON.search(said) and re.fullmatch(
            r"(?i)\W*(?:and\s+|but\s+|now\s+|only\s+|just\s+|what\s+about\s+|how\s+about\s+|show\s+(?:me\s+)?|the\s+)*(?:(?:by|per|for\s+each)\s+(?:day|week|month|quarter|year|weekday)|(?:(?:in|for|since|until|before|after)\s+)?(?:(?:january|february|march|april|may|june|july|august|"
            r"september|october|november|december)(?:\s+\d{4})?|(?:19|20)\d\d|last\s+(?:year|month|quarter)|this\s+(?:year|month|quarter))|(?:top|bottom)\s+\d+|(?:as\s+)?an?\s+(?:bar|line|pie)?\s*(?:chart|graph|table))\W*", said)):
        if _OVERVIEW.fullmatch(_IT.sub("@", said).strip()):
            return {"path": last["path"], "overview": True}
        return {"path": last["path"], "question": said, **({"chart": True} if _CHART.search(said) else {}), **_before(last)}
    if _follows(last, session) and _ASKS.search(said) and _COUNTING.search(said) and not _ELSEWHERE.search(said):
        return {"path": last["path"], "question": said, **({"chart": True} if _CHART.search(said) else {}), **_before(last)}
    return None


def whole_of(kind: str, session: Any) -> dict[str, Any] | None:
    """"Draw that as a bar chart" right after "which of the three sold least?" (live, 2026-12-24): one row is no chart, the rows it was chosen from are."""
    last = dict(getattr(session, "last_table", None) or {})
    if not last.get("sql") or not _follows(last, session):
        return None
    question = f"{str(last['question']).rstrip(' ?.!')}: the figure of every one of them, not only of the one, as a {f'{kind} ' if kind else ''}chart"
    return {"path": last["path"], "question": question, "chart": True, **_before(last)}


def _follows(last: dict[str, Any], session: Any) -> bool:
    """Whether the message before this one was the one the table was asked with, or attached after."""
    return "asked" in last and last["asked"] == " ".join(str(getattr(session, "last_user_input", "") or "").split())


def by_guess(text: str) -> bool:
    """Whether the question names no table: it was taken for one about the last table, and the table may turn out not to hold it."""
    said = " ".join(str(text or "").split())
    return _table_in(said) is None and _NAMED.search(said) is None and _IT.search(said) is None


def not_held(text: str, outcome: Any) -> bool:
    """Whether the message was taken for a question about the last table and the table turned out not to hold it."""
    steps = [event for event in getattr(outcome, "history", None) or [] if event.get("tool")]
    made = (steps[0].get("result") or {}).get("output") if len(steps) == 1 and steps[0]["tool"] == TOOL_NAMES[0] else None
    return isinstance(made, dict) and not made.get("sql") and by_guess(text)


def _before(last: dict[str, Any]) -> dict[str, Any]:
    return {"before": {"question": str(last["question"])[:400], "sql": str(last["sql"])[:1500]}} if last.get("sql") else {}


# ------------------------------------------------------------------------------------------------ what the brain is told
_RULES = """You turn a question about a table into one SQLite query. The program runs the query on all rows and puts the figures into your sentence.

"sql": one SELECT (WITH is allowed), or "" when the table can't answer the question.
- Use only the tables and columns listed, spelled as listed.
- Give every result column a short plain name in the language named beside the question, words joined by "_": total_sales, average_price.
- Dates are text such as 2026-03-14. year(d), quarter(d) and month(d) are numbers, month_name(d) is "March", weekday(d) is "Monday". For a development over time use year_month(d), "2026-03", year_quarter(d), "2026-Q1", or year_week(d). For a period compare the text: d >= '2026-03-01' AND d < '2026-04-01'.
- Comparing text ignores upper and lower case. Use the listed values as they are spelled; for a part of a text use LIKE '%word%'.
- Further functions: median(x), stdev(x), percentile(x, 90), corr(x, y).
- "Is the difference real, significant?": p_difference(x, group) beside the averages, for example SELECT avg(CASE WHEN g = 'a' THEN x END) AS average_a, avg(CASE WHEN g = 'b' THEN x END) AS average_b, p_difference(x, g) AS chance FROM the_table. "Is there a link between x and y?": SELECT corr(x, y) AS link, p_corr(x, y) AS chance FROM the_table.
- Two whole numbers divide without decimals: write 1.0 * a / b. A share in percent is 100.0 * part / whole, a change in percent 100.0 * (new - old) / old: give it as a column of its own beside both amounts.
- Count every row. Leave rows out only when the question sets the condition, never because it seems sensible.
- "Per month on average" is the total divided by the number of months: 1.0 * sum(x) / count(DISTINCT year_month(d)). The same for weeks, days, customers.
- "Which ... most": sort and LIMIT 1. "Top 5": LIMIT 5. A list over time is sorted by time. Leave out rows whose group is NULL. Don't show rows one by one unless the question asks for them.
- Amounts in a row are for one piece when the column is a price and there is a quantity: the sales are then quantity * price.

"say": one sentence that answers the question, in that language, spoken to the one who asked ("the sales" or "your sales", never "my sales"), with {column_name} wherever a value of the first result row goes, {column_name#2} for the second row. You have not seen the result: write no figure and no outcome yourself, and say only what will be true whatever comes out ("{a} in 2025 and {b} in 2026", not "more in 2025"). For a list that is shown as a table write what it shows and no place: "Sales per quarter in 2026:". When "sql" is "", say in one sentence what the table lacks.

"units": the unit of each result column that is an amount in a column's unit or a percentage, for example {"column": "total_sales", "unit": "$"} or {"column": "share", "unit": "%"}. Counts have none.

Answer with JSON on one line."""
_UNITS = {"type": "array", "maxItems": 12, "items": {"type": "object", "properties": {"column": {"type": "string"}, "unit": {"type": "string"}}, "required": ["column", "unit"]}}
_PLAN = {"type": "object", "properties": {"sql": {"type": "string"}, "say": {"type": "string"}, "units": _UNITS}, "required": ["sql", "say", "units"]}
_PLANS = {"type": "object", "properties": {"findings": {"type": "array", "maxItems": FINDINGS, "items": _PLAN}}, "required": ["findings"]}


def _spoken(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value))[:60]


def _meant(wanted: set[str], values: list[str]) -> list[str]:
    """The values that share a word with the question, those with the rarest word first: "Leeds" says more than the "shop" in every name."""
    held = [(value, wanted & set(re.findall(r"[^\W_]{3,}", value.casefold()))) for value in values]
    often = {word: sum(word in words for _value, words in held) for word in wanted}
    ranked = sorted(((sum(1 / often[word] for word in words), value) for value, words in held if words), key=lambda one: -one[0])
    return [value for score, value in ranked if score >= ranked[0][0] / 3][:8]


def described(book: Workbook, question: str = "") -> str:
    """The tables as the brain needs them: names, kinds, ranges, and the words a condition can be spelled with."""
    wanted = {word for word in re.findall(r"[^\W_]{3,}", question.casefold()) if word not in _SMALL}
    lines = []
    if book.together is not None:
        parts = [table for table in book.tables if table.key in book.parts]
        lines.append(f"The sheets {', '.join(f'{table.key} (“{table.title}”, {len(table.rows):,} rows)' for table in parts)} are tables with the same columns. {book.together.key} holds the rows of all of them, with the column "
                     f"{book.together.columns[0].key} for the sheet's name: use it unless the question is about one sheet.")
    for table in ([book.together] if book.together is not None else []) + [table for table in book.tables if table.key not in book.parts]:
        lines.append(f"Table {table.key} (“{table.title}”), {len(table.rows):,} rows:")
        for column in table.columns:
            empty = len(table.rows) - column.filled
            if column.kind == "text":
                if column.different <= TOLD:
                    what = f"text, {column.different} different: " + ", ".join(_spoken(word) for word, _count in column.values)
                else:
                    meant = _meant(wanted, [word for word, _count in column.values])
                    what = f"text, {column.different:,} different, such as " + ", ".join(_spoken(word) for word, _count in column.values[:5]) + (f"; the question may mean: {', '.join(_spoken(word) for word in meant)}" if meant else "")
            elif column.kind == "number":
                what = f"number{' of hours, 7:30 is 7.5' if column.unit == 'h' else f' in {column.unit}' if column.unit else ''}, {column.low:g} to {column.high:g}"
            else:
                what = f"{'months as text such as 2026-03' if column.kind == 'month' else 'date'}, {column.low} to {column.high}"
            lines.append(f"- {column.key} (“{_spoken(column.name)}”): {what}" + (f"; {empty:,} empty" if empty else ""))
    return "\n".join(lines)


def _language(question: str) -> str:
    """The language to answer in. Left to the brain, euros in the table were enough for an English question to be answered in German."""
    from app.languages import detect

    found = detect(question)
    return found.name if found is not None and found.reliable and found.code != "en" else "English"


def _asked(model: Any, messages: list[Message], schema: dict[str, Any], most: int) -> dict[str, Any]:
    reply = str(model.generate(messages, temperature=0.0, response_schema=schema, max_tokens=most).content or "")
    try:
        found = json.loads(reply[reply.index("{"):reply.rindex("}") + 1])
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


# ------------------------------------------------------------------------------------------------ the figures in words
_LONG_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
_PLAIN_NUMBER = re.compile(r"(?i)(?:^|_)(?:id|nr|no|number|code|zip|postcode|year|jahr|año|année|phone|week_number)(?:$|_)")
_STATISTIC = re.compile(r"(?i)\b(p_difference|p_corr|corr)\s*\((?:[^()]|\([^()]*\))*\)\s*(?:AS\s+)?\"?([a-z_]\w*)\"?")
_PLACE = re.compile(r"\{\s*([^{}#]+?)\s*(?:#\s*(\d{1,2}))?\s*\}")


#: A column of money whose table names no currency: "11,919.10", not "11,919.1".
_MONEY_NAME = re.compile(r"(?i)(?:^|_)(?:money|takings|revenue|turnover|income|earnings|earned|amount|prices?|costs?|spent|spending|paid|profit|expenses?|fees?|wages?|salar(?:y|ies)|total_sales|sales_(?:total|value|amount))(?:_|$)")
_NO_MONEY_NAME = re.compile(r"(?i)percent|share|ratio|rate|change|growth|count|number|quantity|units|pieces|items")


def shown(value: Any, unit: str = "", name: str = "") -> str:
    """A value as people read it: "$1,234.50", "14 March 2026", "March 2026", "12.5%"."""
    if value is None or value == "":
        return "–"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if re.fullmatch(r"(?i)month(?:_(?:number|nr|of_year))?", name) and value in range(1, 13):
            return _LONG_MONTHS[int(value) - 1]
        if _PLAIN_NUMBER.search(name) and float(value).is_integer() and not unit:
            return str(int(value))
        amount = float(value)
        if amount.is_integer() and unit != "%":
            said = f"{int(amount):,}"
        elif unit in ("$", "€", "£", "₹", "¥", "AED", "SAR") or (not unit and abs(amount) >= .1 and _MONEY_NAME.search(name) and not _NO_MONEY_NAME.search(name)):
            said = f"{amount:,.2f}"
        elif abs(amount) < 1 and unit != "%":
            said = f"{amount:.3g}" if abs(amount) >= 1e-4 or not amount else f"{amount:.1e}"
        elif unit == "%":
            said = f"{amount:.0f}" if abs(amount - round(amount)) < 1e-9 else f"{amount:,.1f}"          # 11.96 is "12.0", not a full 12
        else:
            said = f"{amount:,.2f}".rstrip("0").rstrip(".")
        return with_unit(said, unit)
    said = str(value)
    if match := re.fullmatch(r"(\d{4})-(\d{2})(?:-(\d{2}))?(?: (\d{2}:\d{2})(?::\d{2})?)?", said):
        month = _LONG_MONTHS[int(match[2]) - 1] if 1 <= int(match[2]) <= 12 else ""
        return said if not month else f"{int(match[3])} {month} {match[1]}" + (f", {match[4]}" if match[4] and match[4] != "00:00" else "") if match[3] else f"{month} {match[1]}"
    return said


def _name(column: str) -> str:
    said = column.replace("_", " ").strip()
    return said[:1].upper() + said[1:]


def _units(plan: dict[str, Any], book: Workbook, columns: Sequence[str]) -> dict[str, str]:
    """The units the brain gave, as far as the table has them; a share worked out as "100.0 * …" is a percentage in any case."""
    real = {column.unit for table in book.tables for column in table.columns if column.unit} | {"%"}
    given = {str(one.get("column", "")).casefold(): str(one.get("unit", "")).strip() for one in plan.get("units") or [] if isinstance(one, dict)}
    found = {column: given[column.casefold()] for column in columns if given.get(column.casefold()) in real}
    if re.search(r"\b100(?:\.0+)?\s*\*|\*\s*100(?:\.0+)?\b", str(plan.get("sql") or "")):
        found.update({column: "%" for column in columns if column not in found and re.search(r"(?i)percent|share|rate|pct", column)})
    return found


#: Which row a sentence about several rows means: "the most", "the top 3", "the oldest" name the first ones.
_FIRST_ROWS = re.compile(r"\b(?:most|least|fewest|highest|lowest|best|worst|top|bottom|biggest|largest|smallest|longest|shortest|first|last|newest|oldest|earliest|latest|max(?:imum)?|min(?:imum)?|leading|cheapest|hardest|easiest|strongest|weakest)\b", re.I)
#: An outcome the brain could not know when it wrote its sentence.
_CLAIMS = re.compile(r"\b(?:more|less|fewer|higher|lower|better|worse|larger|smaller|greater|exceed\w*|increas\w*|decreas\w*|grew|grow\w*|fell|rose|dropped|declin\w*|significant\w*|outperform\w*|yes|unfortunately|only)\b", re.I)


def _joined(words: Sequence[str]) -> str:
    return " and ".join([", ".join(words[:-1]), words[-1]]) if len(words) > 1 else "".join(words)


def sentence(say: str, question: str, result: Result, units: dict[str, str], hidden: set[str], first: bool = False) -> tuple[str, set[tuple[int, int]]]:
    """The brain's sentence with the figures in their places, and the cells it told, as (row, column). ("", ...) when it can't be used:
    a place that isn't in the result, a figure or an outcome of the brain's own, or one row named where all of them are the answer."""
    if not say.strip():
        return "", set()
    at = {column.casefold(): number for number, column in enumerate(result.columns)}
    told: set[tuple[int, int]] = set()
    places = list(_PLACE.finditer(say))
    seen = [number for number, column in enumerate(result.columns) if column.casefold() not in hidden]
    together = False
    if len(result.rows) > 1 and places and not any(match[2] for match in places) and not first and not _FIRST_ROWS.search(question):
        # "The customers who ordered more than 17 times are {customer}": all of them, not the first.
        together = len(places) == 1 and len(result.rows) <= 8 and seen[:1] == [at.get(places[0][1].strip().casefold().replace(" ", "_"))]
        if not together:
            return "", set()

    def put(match: re.Match[str]) -> str:
        name, row = match[1].strip().casefold().replace(" ", "_"), int(match[2] or 1) - 1
        if name not in at or row >= len(result.rows) or name in hidden:
            raise LookupError(name)
        column = result.columns[at[name]]
        rows = range(len(result.rows)) if together else (row,)
        told.update((one, at[name]) for one in rows)
        return _joined([shown(result.rows[one][at[name]], units.get(column, ""), column) for one in rows])

    bare = _PLACE.sub(" ", say)
    if any(figure.rstrip(".,") not in question for figure in re.findall(r"\d[\d.,]*", bare)) or any(word.casefold() not in question.casefold() for word in _CLAIMS.findall(bare)):
        return "", set()
    try:
        said = " ".join(_PLACE.sub(put, say).split())
    except LookupError:
        return "", set()
    if _CLAIMS.search(bare) and any(isinstance(value := result.rows[row][number], (int, float)) and value < 0 for row, number in told):
        return "", set()                                                 # "Sales increased by -3.2%"
    said = re.sub(r"\bI\b(?!['’.])", "you", re.sub(r"\bmy\b", "your", re.sub(r"\bMy\b", "Your", said)))
    said = said[:1].upper() + said[1:]
    said = re.sub(r"([$€£₹¥])([-\d.,]+)\s*\1", r"\1\2", re.sub(r"([$€£₹¥%])\s*\1", r"\1", said))                      # "${total}" and "{share}%": the unit is already with the figure
    return (said if said.endswith((".", "!", "?", ":")) else said + "."), told


def _compared(question: str, result: Result, units: dict[str, str], hidden: set[str]) -> str:
    """"Did I spend more in 2025 or in 2026?": two figures beside each other, and here which is higher and by how much."""
    changed = re.search(r"(?i)\b(?:chang\w*|grow\w*|grew|increas\w*|decreas\w*|rise|rose|risen|fall|fell|fallen|drop\w*|develop\w*)\b", question) is not None
    if len(result.rows) != 1 or not (changed or re.search(r"(?i)\b(?:more|less|fewer|compar\w+|differ\w*|versus|vs|better|higher|lower|bigger|larger|smaller|or)\b", question)):
        return ""
    figures = [(column, value) for column, value in zip(result.columns, result.rows[0], strict=True) if column.casefold() not in hidden and isinstance(value, (int, float))]
    if len(figures) != 2 or len({units.get(column, "") for column, _value in figures}) != 1:
        return ""
    if figures[0][1] == figures[1][1]:
        return "The two are equal."
    unit = units.get(figures[0][0], "")
    apart = f"{shown(abs(figures[0][1] - figures[1][1]), unit if unit != '%' else '')}{' percentage points' if unit == '%' else ''}"
    if changed:
        years = [re.search(r"(?:19|20)\d\d", column) for column, _value in figures]
        (old, before), (new, after) = sorted(figures, key=lambda one: re.search(r"(?:19|20)\d\d", one[0])[0]) if all(years) else figures
        percent = f", {shown(100 * abs(after - before) / before, '%')}" if before > 0 and unit != "%" else ""
        return f"From {_name(old).lower()} to {_name(new).lower()} that is {'a rise' if after > before else 'a fall'} of {apart}{percent}."
    (_low, small), (high, large) = sorted(figures, key=lambda one: one[1])
    return f"The difference is {apart}, with {_name(high).lower()} {f'{shown(100 * (large - small) / small, chr(37))} ' if small > 0 and unit != '%' else ''}higher."


def _chance(p: float) -> str:
    often = "fewer than 1 of 1,000" if p < .001 else f"about {p * 1000:.0f} of 1,000" if p < .01 else f"about {p * 100:.0f} of 100"
    return f"Chance alone would bring about a result like this in {often} cases, so it is " + ("probably real, if the rows don't depend on each other." if p < .05 else "too weak to tell from chance.")


def _statistics(sql: str, result: Result) -> tuple[list[str], set[str]]:
    """What corr() and p_...() mean in words, and their columns, which the table then leaves out."""
    lines, hidden = [], set()
    named = {match[2].casefold(): match[1].casefold() for match in _STATISTIC.finditer(sql)}
    for number, column in enumerate(result.columns):
        if (kind := named.get(column.casefold())) is None:
            continue
        hidden.add(column.casefold())
        value = result.rows[0][number] if result.rows else None
        if len(result.rows) != 1:
            hidden.discard(column.casefold()) if kind == "corr" else None
        elif not isinstance(value, (int, float)):
            lines.append("There are too few figures to say whether it is more than chance." if kind != "corr" else "There are too few figures to say whether they are linked.")
        elif kind == "corr":
            size = abs(value)
            how = "no" if size < .1 else "a weak" if size < .3 else "a moderate" if size < .6 else "a strong"
            lines.append(f"There is {how} link between the two (correlation {value:.2f})" + ("." if size < .1 else f": when one is higher, the other tends to be {'higher' if value > 0 else 'lower'}. That alone doesn't show that one causes the other."))
        else:
            lines.append(_chance(float(value)))
    return list(dict.fromkeys(lines)), hidden


def _rows(result: Result, units: dict[str, str], hidden: set[str], most: int = SHOWN) -> str:
    kept = [number for number, column in enumerate(result.columns) if column.casefold() not in hidden]
    cell = lambda value, number: shown(value, units.get(result.columns[number], ""), result.columns[number]).replace("|", "/")
    lines = ["| " + " | ".join(_name(result.columns[number]) for number in kept) + " |",
             "|" + "|".join("---:" if all(isinstance(row[number], (int, float, type(None))) for row in result.rows) else "---" for number in kept) + "|"]
    lines += ["| " + " | ".join(cell(row[number], number) for number in kept) + " |" for row in result.rows[:most]]
    left = len(result.rows) - most
    return "\n".join(lines) + (f"\n\n… and {left:,}{'+' if result.more else ''} more rows." if left > 0 else "")


# ------------------------------------------------------------------------------------------------ answering
def _near(sql: str, book: Workbook) -> str:
    """The spellings that come closest to the words a query without result compared with."""
    words = {word.replace("''", "'").strip("%") for word in re.findall(r"'((?:[^']|'')*)'", sql)}
    lines = []
    for column in (column for table in book.tables for column in table.columns if column.kind == "text" and re.search(rf"\b{re.escape(column.key)}\b", sql)):
        listed = {word.casefold(): word for word, _count in column.values}
        for word in words:
            if word and word.casefold() not in listed and (close := difflib.get_close_matches(word.casefold(), listed, 5, .5) or [one for one in listed if word.casefold() in one or one in word.casefold()][:5]):
                lines.append(f"- {column.key} has no “{word}”; closest: {', '.join(listed[one] for one in close)}")
    return "\n".join(lines[:8])


def _nothing(result: Result) -> bool:
    return not result.rows or (len(result.rows) == 1 and all(value is None for value in result.rows[0]))


def _planned(model: Any, query: Query, messages: list[Message]) -> tuple[dict[str, Any], Result | None, str]:
    """The brain's query and its result. A query that fails or finds nothing is written once more, with what was wrong."""
    plan, trouble = _asked(model, messages, _PLAN, 700), ""
    for again in (True, False):
        sql = str(plan.get("sql") or "").strip()
        if not sql:
            return plan, None, trouble
        try:
            result = query.run(sql)
        except Refused as error:
            trouble, fault = str(error), f"SQLite refused the query: {error}"
        else:
            if not _nothing(result):
                return plan, result, ""
            near = _near(sql, query.book)
            trouble, fault = "", "No row fits. " + (f"The words compared with are spelled differently in the table:\n{near}\nWrite the query with the spelling that is meant" if near else
                                                    "Look at the conditions once more: how the dates and the words are written, what each function gives. Write the query so that it finds what is asked") + ", or the same query when it was right."
        if again:
            better = _asked(model, [*messages, Message("assistant", json.dumps(plan, ensure_ascii=False)), Message("user", f"{fault}\nAnswer with the whole JSON again.")], _PLAN, 700)
            if (new := str(better.get("sql") or "").strip()) and new != sql:
                plan = better
                continue
        break
    if trouble:
        raise NoTable("I could not turn that into a calculation on your books. Say it in other words, for example “my income by month this year”." if query.book.own else
                      "I could not turn that into a calculation on this table. Name the columns you mean, for example “total of Price by Region”.")
    return plan, query.run(str(plan["sql"])), ""


def _where(book: Workbook, sql: str) -> str:
    all_of_them = book.together is not None and re.search(rf"\b{book.together.key}\b", sql) is not None
    used = [table for table in book.tables if re.search(rf"\b{re.escape(table.key)}\b", sql) or (all_of_them and table.key in book.parts)] or book.tables[:1]
    if book.own:
        return f"Worked out from {_joined([f'{len(table.rows):,} {table.one if len(table.rows) == 1 else table.title}' for table in used])} in {book.path.name}."
    rows = sum(len(table.rows) for table in used)
    sheets = f", {'sheet' if len(used) == 1 else 'sheets'} {' and '.join(f'“{table.title}”' for table in used)}" if len(book.tables) > 1 else ""
    return f"Worked out from {rows:,} {'row' if rows == 1 else 'rows'} of {book.path.name}{sheets}."


def _left_out(book: Workbook, sql: str) -> list[str]:
    return [f"{column.left_out:,} {'cell' if column.left_out == 1 else 'cells'} in “{column.name}” {'is' if column.left_out == 1 else 'are'} no {'figure' if column.kind == 'number' else 'date'} and left out." for table in book.tables for column in table.columns
            if column.left_out and re.search(rf"\b{re.escape(column.key)}\b", sql)]


def _drawn(result: Result, units: dict[str, str], hidden: set[str], question: str, source: str) -> str:
    """The result as a picture: its first column of words or times against its figures."""
    from app.charts import Charts, NotDrawn

    kept = [number for number, column in enumerate(result.columns) if column.casefold() not in hidden]
    figures = [number for number in kept if any(isinstance(row[number], (int, float)) for row in result.rows) and all(isinstance(row[number], (int, float, type(None))) for row in result.rows)]
    names = [number for number in kept if number not in figures]
    if not names and len(figures) >= 2:                                 # years against amounts
        names, figures = figures[:1], figures[1:]
    if not names or not figures or len(result.rows) < 2:
        return ""
    labels = [shown(row[names[0]], "", result.columns[names[0]]) for row in result.rows]
    unit = units.get(result.columns[figures[0]], "")
    kind = "pie" if re.search(r"(?i)\bpie\b", question) and len(figures) == 1 else "bar" if re.search(r"(?i)\bbars?\b", question) else "line" if in_time(labels) and len(labels) >= 3 or re.search(r"(?i)\bline\b", question) else "bar"
    title = f"{_name(result.columns[figures[0]])} by {_name(result.columns[names[0]]).lower()}" if len(figures) == 1 else f"{' and '.join(_name(result.columns[number]) for number in figures[:3])}"
    try:
        if kind == "line" and len(figures) > 1:
            series = [{"name": _name(result.columns[number]), "values": [float(row[number] or 0) for row in result.rows]} for number in figures[:4]]
            return str(Charts().draw(kind="line", title=title, labels=labels, series=series, unit=unit, source=source)["picture"])
        points = [(label, float(row[figures[0]])) for label, row in zip(labels, result.rows, strict=True) if row[figures[0]] is not None]
        return str(Charts().draw(kind=kind, title=title, labels=[label for label, _value in points], values=[value for _label, value in points], unit=unit, source=source)["picture"])
    except (NotDrawn, ValueError):
        log_swallowed(_log, "drawing the result of a table question")
        return ""


def _names_first(result: Result) -> Result:
    """The names and the times before the figures: "| £55,875.17 | Engineering |" reads the wrong way round."""
    def figures(number: int) -> bool:
        cells = [row[number] for row in result.rows if row[number] is not None]
        return bool(cells) and all(isinstance(cell, (int, float)) for cell in cells) and not re.search(r"(?i)(?:^|_)(?:rank|place|position|no|nr|id|number|year|quarter|month|week|day|hour)$", result.columns[number])

    order = sorted(range(len(result.columns)), key=figures)
    return Result([result.columns[number] for number in order], [tuple(row[number] for number in order) for row in result.rows], result.more)


def _today(today: date | None) -> str:
    """"Sales this month", "expenses in the last 30 days": the brain doesn't know the day."""
    day = today or date.today()
    return f"Today is {day:%A}, {day.isoformat()}."


def answer(book: Workbook, question: str, model: Any, *, chart: bool = False, before: dict[str, Any] | None = None, about: str = "", today: date | None = None) -> dict[str, Any]:
    """The reply to one question, with the query it was worked out with. ``about`` says what the tables are, when their headings don't."""
    query = Query(book)
    try:
        went = f"\nThe question before was: {before['question']}\nIt was answered with: {before['sql']}\nThe new question may go on from it.\n" if before and before.get("sql") else ""
        tables = f"{about}\n\n{described(book, question)}" if about else described(book, question)
        ask = f"{_RULES}\n\n{tables}\n{went}\n{_today(today)} Question (answer in {_language(question)}): {question}" + ("\nThe result is drawn as a chart: first the names or the times, then the figures." if chart else "")
        plan, result, _trouble = _planned(model, query, [HELPER, Message("user", ask)])
    finally:
        query.close()
    sql = str(plan.get("sql") or "").strip()
    value = {"table_answer": True, "path": str(book.path), "question": question, "sql": sql, "rows": book.rows, "words": _words(book)}
    if result is None:
        columns = ", ".join(column.name for column in book.tables[0].columns[:14])
        lacks = str(plan.get("say") or "").strip()
        nothing = "Your books don't hold what is needed for that." if book.own else f"{book.path.name} doesn't hold what is needed for that."
        text = lacks if lacks and not re.search(r"[\d{}]", lacks) else nothing
        text += f" They hold {_joined([table.title for table in book.tables])}." if book.own else f" Its columns are: {columns}."
        return {**value, "text": text, "said": text}
    if _nothing(result):
        text = f"{'Nothing in' if book.own else 'No row of'} {book.path.name} fits that.\n\n{_where(book, sql)}"
        return {**value, "text": text, "said": text, "result": {"columns": result.columns, "rows": []}}
    result = _names_first(result)
    units = _units(plan, book, result.columns)
    explained, hidden = _statistics(sql, result)
    said, told = sentence(str(plan.get("say") or ""), question, result, units, hidden)
    open_columns = [number for number, column in enumerate(result.columns) if column.casefold() not in hidden]
    parts, listed = [said] if said else [], ""
    if open_columns and any((row, number) not in told for row in range(len(result.rows)) for number in open_columns):
        if len(result.rows) == 1:
            parts.append(". ".join(f"{_name(result.columns[number])}: {shown(result.rows[0][number], units.get(result.columns[number], ''), result.columns[number])}" for number in open_columns if (0, number) not in told) + ".")
        else:
            parts.append(listed := _rows(result, units, hidden))
    parts += [line for line in (_compared(question, result, units, hidden), *explained) if line]
    source = f"{book.path.name}, {book.rows:,} {'records' if book.own else 'rows'}"
    picture = _drawn(result, units, hidden, question, source) if chart else ""
    if picture:
        parts.append(picture)
    parts.append(" ".join([_where(book, sql), *_left_out(book, sql), *book.notes]))
    kept = {"columns": result.columns, "rows": [list(row) for row in result.rows[:SHOWN]], "units": units, "hidden": sorted(hidden)}
    # "said" is the reply without its table and picture, for a window that shows those itself.
    return {**value, "text": "\n\n".join(part for part in parts if part), "said": "\n\n".join(part for part in parts if part and part not in (listed, picture)), "result": kept, **({"picture": picture} if picture else {})}


def _words(book: Workbook) -> list[str]:
    """The words a follow-up about this table would hold: its headings and what stands in its columns of words."""
    found: dict[str, None] = {}
    for table in book.tables:
        for column in table.columns:
            found.update(dict.fromkeys(word for word in re.findall(r"[^\W_]{3,}", column.name.casefold()) if word not in _SMALL))
    for table in book.tables:
        for column in table.columns:
            for value, _count in column.values[:60]:
                found.update(dict.fromkeys(word for word in re.findall(r"[^\W\d_]{4,}", value.casefold()) if word not in _SMALL))
    return list(found)[:400]


# ------------------------------------------------------------------------------------------------ "analyse sales.csv"
def _about(table: Table) -> str:
    lines = ["| Column | What is in it | Empty |", "|---|---|---:|"]
    for number, column in enumerate(table.columns):
        cells = [row[number] for row in table.rows if row[number] is not None]
        if column.kind == "number":
            what = f"{shown(column.low, column.unit, column.key)} to {shown(column.high, column.unit, column.key)}" + (f", average {shown(statistics.fmean(cells), column.unit)}" if cells and not _PLAIN_NUMBER.search(column.key) else "")
        elif column.kind in ("date", "month"):
            what = f"{shown(column.low)} to {shown(column.high)}"
        elif not column.values:
            what = "nothing"
        elif column.different == column.filled:
            what = f"{column.different:,} different"
        else:
            most, count = max(column.values, key=lambda pair: pair[1])
            what = f"{column.different:,} different, most often {_spoken(most)} ({count:,})"
        empty = len(table.rows) - column.filled
        lines.append(f"| {column.name.replace('|', '/')} | {what.replace('|', '/')} | {f'{empty:,}' if empty else ''} |")
    return "\n".join(lines)


def _examples(table: Table) -> list[str]:
    return examples([(column.name, column.kind, column.different) for column in table.columns], len(table.rows))


def examples(columns: Sequence[tuple[str, str, int]], rows: int) -> list[str]:
    """Up to three questions these columns, given as (name, kind, how many different values), can answer."""
    figures = [name for name, kind, _different in columns if kind == "number" and not _PLAIN_NUMBER.search(re.sub(r"\W+", "_", name))]
    groups = [name for name, kind, different in columns if kind == "text" and 1 < different <= max(12, rows // 3)]
    dates = [name for name, kind, _different in columns if kind in ("date", "month")]
    return [*([f"total {figures[0]} by {groups[0]}"] if figures and groups else []), *([f"chart {figures[0]} by month"] if figures and dates else []), *([f"which {groups[-1]} has the highest average {figures[-1]}?"] if figures and groups else [])][:3]


def overview(book: Workbook, model: Any) -> dict[str, Any]:
    """What the file holds, counted here, and up to four findings, each worked out by its own query."""
    parts, findings, used = [], [], []
    alone = [table for table in book.tables if table.key not in book.parts]
    listed = [*([book.together] if book.together is not None else []), *alone]
    for table in listed[:3]:
        dated = next((column for column in table.columns if column.kind in ("date", "month")), None)
        span = f", {shown(dated.low)} to {shown(dated.high)}" if dated else ""
        name = book.path.name if len(book.tables) == 1 else f"{book.path.name}, {f'{len(book.parts)} sheets with the same columns' if table is book.together else f'sheet “{table.title}”'}"
        parts.append(f"**{name}**: {len(table.rows):,} rows, {len(table.columns) - (table is book.together)} columns{span}.\n\n{_about(table)}")
    if len(listed) > 3:
        parts.append(f"The other sheets are {', '.join(f'“{table.title}”' for table in listed[3:])}.")
    query = Query(book)
    try:
        ask = (f"{_RULES}\n\n{described(book)}\n\nInstead of a question: give the {FINDINGS} findings that are most useful to the owner of this table, each with its own sql, say and units. Each is about something else: what leads, what "
               'changes over time, what is unusual, what goes with what. Write in English. Sort so that the first row is the one your sentence names. JSON: {"findings": [...]} on one line.')
        for plan in _asked(model, [HELPER, Message("user", ask)], _PLANS, 1400).get("findings") or []:
            try:
                result = query.run(str(plan.get("sql") or ""))
            except (Refused, AttributeError):
                continue
            if _nothing(result):
                continue
            units = _units(plan, book, result.columns)
            explained, hidden = _statistics(str(plan["sql"]), result)
            said, _told = sentence(str(plan.get("say") or ""), "", result, units, hidden, first=True)
            if said and said not in findings:
                findings.append(" ".join([said, *explained]))
                used.append(str(plan["sql"]))
    except Exception:
        log_swallowed(_log, "asking the brain for findings in a table")
    finally:
        query.close()
    if findings:
        parts.append("**What stands out**\n" + "\n".join(f"- {finding}" for finding in findings))
    if asks := _examples(listed[0]):
        parts.append("You can go on asking, for example " + ", ".join(f"“{ask}”" for ask in asks) + ".")
    parts.append(" ".join([f"Worked out from all {book.rows:,} rows.", *book.notes]))
    return {"table_answer": True, "path": str(book.path), "question": "an overview of the table", "sql": ";\n".join(used), "rows": book.rows, "words": _words(book), "text": "\n\n".join(parts), "findings": len(findings)}


# ------------------------------------------------------------------------------------------------ the tool
def day_first_here() -> bool:
    """Whether people write the day first where this computer is set to be; only the United States and a few others don't."""
    from app.research.quick_fact import computer_country
    return computer_country() not in ("the United States", "Philippines", "Micronesia", "Marshall Islands", "Palau", "Guam", "Belize")


#: The first words of a name with a space in it, where the question says "in pottery the table".
_BEFORE_THE_NAME = re.compile(r"(?i)\b(?:in|of|from|on|for|with|using|to)\s+(?:(?:my|our|the|this|that|file|table|called|named)\s+)*((?:(?!(?:in|of|from|on|for|with|and|or|the|is|are|my|our)\b)[\w'&().-]+\s+){1,3})the table\b")


class TableQuestions:
    """``table_question``: a file by its path or its name, and a question or an overview."""

    def __init__(self, model: Callable[[], Any], permissions: Any = None, find: Callable[..., dict[str, Any]] | None = None) -> None:
        self.model, self.permissions, self.find = model, permissions, find
        self._lock = threading.Lock()

    def _file(self, path: str, words: str, named: str = "") -> tuple[Path, str]:
        """The file itself, or the owner's newest file of that name, and a line on the others that would fit."""
        allowed = (lambda place: Path(self.permissions.validate_project_path(str(place), write=False))) if self.permissions is not None else Path
        if path and (re.search(r"[\\/]", path) or self.find is None or Path(path).is_file()):
            return allowed(Path(path).expanduser()), ""
        wanted = Path(path).stem if path else words
        if self.find is None:
            raise NoTable(f"Give me the path of the table, for example “C:\\Users\\you\\Documents\\{wanted}.xlsx”.")
        rows = [row for row in self.find(words=wanted, kind=Path(path).suffix.casefold() if path else "spreadsheet").get("files", []) if Path(row["name"]).suffix.casefold() in KINDS]
        exact = [row for row in rows if path and row["name"].casefold() == Path(path).name.casefold()]
        rows = exact or rows
        if not rows:
            raise NoTable(f"I find no table called “{named or path or words}” in your folders. Attach it, or give me its path.")
        others = [row["name"] if row["name"] != rows[0]["name"] else row["path"] for row in rows[1:4]]
        return allowed(Path(rows[0]["path"])), (f"I took the newest file that fits, {rows[0]['path']}. Others that fit: {', '.join(others)}." if others else "")

    def _whole_name(self, path: str, question: str) -> tuple[str, str]:
        """"Which town took most in pottery sales.csv?": a name with a space begins before the word that ends in .csv. The file and the question without
        the first words of its name ("sales.csv" was not found, or another file of that name was taken; live, 2026-12-24)."""
        said, table, rest = question.partition(" the table")
        near = said.split()[-3:]
        if not table or not near or self.find is None or re.search(r"[\\/]", path) or Path(path).is_file():
            return path, question
        rows = self.find(words=Path(path).stem, kind=Path(path).suffix.casefold()).get("files", [])
        for count in range(len(near), 0, -1):
            name = " ".join([*near[-count:], Path(path).name]).casefold()
            if whole := next((row["path"] for row in rows if row["name"].casefold() == name), None):
                return whole, f"{' '.join(said.split()[:-count])}{table}{rest}"
        return path, question

    def ask(self, path: str = "", question: str = "", words: str = "", overview: bool = False, chart: bool = False, before: dict[str, Any] | None = None) -> dict[str, Any]:
        if not (path or words):
            raise NoTable("Which table do you mean? Give me its name or its path.")
        if not (question.strip() or overview):
            raise NoTable("What do you want to know about the table?")
        model = self.model()
        if model is None:
            raise NoTable("My brain isn't running, and it writes the calculation for a question about a table. Start it and ask again.")
        if path:
            path, question = self._whole_name(path, question)
        before_it = _BEFORE_THE_NAME.search(question) if path else None         # "pottery sales.csv", also when there is none: not "no table called sales.csv"
        file, chosen = self._file(path, words, f"{' '.join(before_it[1].split())} {Path(path).name}" if before_it else "")
        with self._lock:
            book = read(file, day_first=day_first_here())
        made = globals()["overview"](book, model) if overview else answer(book, question.strip(), model, chart=chart, before=before)
        return {**made, "text": f"{made['text']} {chosen}".strip()}


    def _rows_of(self, path: str) -> tuple[list[str], list[dict[str, Any]]]:
        file, _chosen = self._file(path, "")
        with self._lock:
            book = read(file, day_first=day_first_here())
        held = book.together or book.tables[0]
        names = [column.name for column in held.columns]
        return names, [dict(zip(names, row, strict=False)) for row in held.rows]

    def rule(self, path: str = "", table: str = "", target: str = "", ask: list[dict[str, Any]] | None = None, also: list[str] | None = None,
             marked: list[Any] | None = None) -> dict[str, Any]:
        """``find_rule``: how one column follows from the others, in a file or in rows given as text (app/table_rules.py).

        ``also``: tables that say more about the rows, joined by the column they share. ``marked``: the rows in question when no column says which."""
        from app.table_rules import NoRule, search

        used = ""
        place = Path(path).expanduser() if path else None
        if place is not None and not place.suffix and self.permissions is not None:
            # "exam/parcels", as the request names it, lies in one of the owner's folders and not beside HAYAT. Looked for there it was no folder, so the search for
            # what the damaged parcels share failed every time, and the brain did it by hand (sealed exam, 28 December 2026).
            place = Path(self.permissions.validate_project_path(str(place), write=False))
        if place is not None and place.is_dir():
            path, found_also, found_marked, used = self._belonging_together(str(place))
            also, marked = also or found_also, marked or found_marked
        if path:
            names, rows = self._rows_of(path)
        elif table.strip():
            names, rows = _rows_in(table)
        else:
            raise NoTable("Which table? Give me its path, or the rows themselves.")
        for other in also or []:
            names, rows = _with_more(names, rows, *self._rows_of(str(other)), Path(str(other)).name)
        if marked:
            said = [str(one) for one in marked]
            if len(said) == 1 and re.search(r"\.\w{2,5}$", said[0]) and (listed := self._file(said[0], "")[0]).is_file():
                said = [listed.read_text(encoding="utf-8", errors="replace")[:400_000]]
            names, rows = _with_marks(names, rows, "\n".join(said))
            target = MARKED
        if len(names) < 2 or not rows:
            raise NoTable("A rule needs rows with at least two columns: what was set, and what came out.")
        chosen = next((name for name in names if name.casefold() == target.strip().casefold()), "") if target.strip() else names[-1]
        if not chosen:
            raise NoTable(f"The table has no column “{target.strip()}”. It has {_joined(names)}.")
        try:
            found = search(rows, chosen, [dict(one) for one in ask or [] if isinstance(one, dict)])
        except NoRule as exc:
            raise NoTable(str(exc)) from exc
        if marked:
            count = sum(row[MARKED] == "yes" for row in rows)
            shared = re.fullmatch(rf"{re.escape(MARKED)} = yes when (.+); no otherwise", str(found.get("rule") or ""))
            if shared and found.get("found") and found.get("fits") == len(rows):
                # "in question = yes when ...; no otherwise" was passed over by the brain, which then looked for a rule of its own and found a wrong one.
                found.update(marked=count, text=f"There are {count} rows in question. What all {count} have in common, and none of the other {len(rows) - count} rows has: {shared[1]}. "
                                                f"This was checked on every one of the {len(rows)} rows.{found['text'].partition('It gives every one of the ' + str(len(rows)) + ' rows.')[2]}")
            else:
                found.update(marked=count, text=f"{count} of the {len(rows)} rows are the ones in question. {found['text']}")
        if used:
            found.update(text=f"{used} {found['text']}")
        return found

    def _belonging_together(self, folder: str) -> tuple[str, list[str], list[str], str]:
        """Of a folder: the table to explain, the tables that say more about its rows, the list of the rows in question, and a line that says so."""
        place = Path(folder).expanduser()
        if self.permissions is not None:
            place = Path(self.permissions.validate_project_path(str(place), write=False))
        inside = sorted((item for item in place.iterdir() if item.is_file()), key=lambda item: item.name.casefold())
        tables = [item for item in inside if item.suffix.casefold() in KINDS and item.stat().st_size <= 5_000_000][:8]
        lists = [item for item in inside if item.suffix.casefold() in {".txt", ".md"} and item.stat().st_size <= 200_000][:6]
        if not tables:
            raise NoTable(f"There is no table in {place.name}. It holds {_joined([item.name for item in inside[:12]]) or 'no files'}.")
        read_in = {}
        for item in tables:
            try:
                read_in[item] = self._rows_of(str(item))
            except (NoTable, Refused, OSError):
                continue
        best, listed, hits = None, None, 1                                       # the table whose names stand in a list, at least two of them and not all
        for item, (names, rows) in read_in.items():
            for paper in lists:
                try:
                    marks = sum(row[MARKED] == "yes" for row in _with_marks(names, rows, paper.read_text(encoding="utf-8", errors="replace"))[1])
                except (NoTable, OSError):
                    continue
                if marks > hits:
                    best, listed, hits = item, paper, marks
        if best is None:
            best = max(read_in, key=lambda item: len(read_in[item][1]), default=None)
        if best is None:
            raise NoTable(f"I can't read the tables in {place.name}.")
        names, rows = read_in[best]
        also = []
        for item, (more_names, more) in read_in.items():
            if item is best:
                continue
            try:
                names, rows = _with_more(names, rows, more_names, more, item.name)
                also.append(str(item))
            except NoTable:
                continue
        used = f"Taken together: {best.name}" + (f" with {_joined([Path(item).name for item in also])}" if also else "") + (f"; the rows in question are those listed in {listed.name}" if listed else "") + "."
        return str(best), also, [str(listed)] if listed else [], used


#: The column that says which rows the question is about, when no column of the table does.
MARKED = "in question"


def _with_more(names: list[str], rows: list[dict[str, Any]], more_names: list[str], more: list[dict[str, Any]], called: str) -> tuple[list[str], list[dict[str, Any]]]:
    """The rows with what another table says about each of them, found by the column the two share."""
    for key in more_names:
        mine = next((name for name in names if name.casefold() == key.casefold()), "")
        by_key = {_plain_key(row.get(key)): row for row in more}
        if mine and len(by_key) == len(more) and sum(_plain_key(row.get(mine)) in by_key for row in rows) >= len(rows) * .9:
            new = {name: (name if name not in names else f"{name} ({called})") for name in more_names if name != key}
            return [*names, *new.values()], [{**row, **{shown: by_key.get(_plain_key(row.get(mine)), {}).get(name) for name, shown in new.items()}} for row in rows]
    raise NoTable(f"{called} shares no column with the first table that names each of its rows once, so I can't tell which row belongs to which.")


def _plain_key(value: Any) -> str:
    return f"{value:g}" if isinstance(value, float) else str(value).strip().casefold()


def _with_marks(names: list[str], rows: list[dict[str, Any]], said: str) -> tuple[list[str], list[dict[str, Any]]]:
    """Each row marked yes or no: whether its name or number stands in what was said."""
    words = set(re.findall(r"[^\s,;|\"“”]+", said.casefold())) | {line.strip().casefold() for line in said.splitlines()}
    words |= {word.strip(".:()[]'") for word in words}
    best, hits = "", 0
    for name in names:
        values = [_plain_key(row.get(name)) for row in rows]
        found = sum(value in words for value in values)
        if len(set(values)) == len(values) and found > hits:
            best, hits = name, found
    if not best or hits == len(rows):
        raise NoTable("I find none of those names in a column that names each row once, so I can't tell which rows you mean." if not best else "That is every row of the table, so there is nothing to compare them with.")
    return [*[name for name in names if name != best], MARKED], [{**{name: value for name, value in row.items() if name != best}, MARKED: "yes" if _plain_key(row.get(best)) in words else "no"} for row in rows]


def _rows_in(text: str) -> tuple[list[str], list[dict[str, Any]]]:
    """The columns and rows of a table written out as text: commas, semicolons, tabs or upright lines between the cells."""
    lines = [line.strip().strip("|") for line in text.strip().splitlines() if line.strip() and not re.fullmatch(r"[\s|:+-]+", line)]
    mark = max(",;\t|", key=lambda sign: lines[0].count(sign)) if lines else ","
    cells = [[cell.strip() for cell in next(csv.reader([line], delimiter=mark))] for line in lines]
    names = cells[0] if cells else []

    def value(cell: str) -> Any:
        try:
            return float(cell)
        except ValueError:
            return cell

    return names, [dict(zip(names, map(value, row), strict=False)) for row in cells[1:] if len(row) == len(names)]


def remember(session: Any, path: str | Path) -> str:
    """A table the owner attached: the next questions may be about it without naming it. Gives a line with what could be asked, "" for other files."""
    if Path(path).suffix.casefold() not in KINDS or not hasattr(session, "last_table"):
        return ""
    try:
        book = read(path, day_first=day_first_here())
    except (NoTable, OSError):
        return ""
    session.last_table = {"path": str(book.path), "question": "", "sql": "", "rows": book.rows, "words": _words(book), "asked": " ".join(str(getattr(session, "last_user_input", "") or "").split())}
    asks = _examples(book.together or book.tables[0])
    return "Ask me about its figures; I count them on all rows" + (f", for example {', '.join(f'“{ask}”' for ask in asks)}." if asks else ".")


def report_lines(value: dict[str, Any]) -> str:
    return str(value.get("text") or "")


def register_table_tools(registry: Any, model: Callable[[], Any], permissions: Any = None, find: Callable[..., dict[str, Any]] | None = None) -> TableQuestions:
    text = {"type": "string", "maxLength": 1200}
    asks = TableQuestions(model, permissions, find)
    registry.register("table_question", "Answer a question about the rows of the user's own spreadsheet, CSV, TSV or JSON table with exact figures: totals, averages, counts, rankings, shares, changes over time, comparisons, links between columns, a chart of the result, "
                      "or an overview of the whole table. The calculation runs on all rows on this computer; the file is only read. Give the path (or the words of its name) and the question as the user put it.",
                      {"type": "object", "properties": {"path": {"type": "string", "maxLength": 400}, "words": {"type": "string", "maxLength": 120}, "question": text, "overview": {"type": "boolean"}, "chart": {"type": "boolean"},
                                                        "before": {"type": "object", "properties": {"question": text, "sql": {"type": "string", "maxLength": 2000}}}}},
                      "low", "filesystem_write_project", asks.ask)
    registry.register("find_rule", "Find the exact rule behind a table: how one column (target) follows from the others, or what some rows (marked: their names, or a file that lists them) have in common. also: further tables, joined by a shared "
                      "column. ask: settings to work out, each as {column: value}. For a machine's readings, a price list, marks, orders that fail, goods that arrive damaged. path is a CSV, Excel or JSON file, or a folder with such tables and a list; or give the rows as "
                      "CSV text in `table`. Without a target the last column is explained. Tries thousands of rules (sums, products, powers, the larger of two, even and odd, limits and steps, a rule per group, two or three "
                      "conditions together), keeps only those that fit every row, and names a reading that would decide when two rules fit.",
                      {"type": "object", "properties": {"path": {"type": "string", "maxLength": 400}, "table": {"type": "string", "maxLength": 20000}, "target": {"type": "string", "maxLength": 120},
                                                        "also": {"type": "array", "items": {"type": "string", "maxLength": 400}, "maxItems": 5},
                                                        "marked": {"type": "array", "items": {"type": "string", "maxLength": 400}, "maxItems": 2000},
                                                        "ask": {"type": "array", "items": {"type": "object"}, "maxItems": 20}}},
                      "low", "filesystem_read", asks.rule)
    return asks
