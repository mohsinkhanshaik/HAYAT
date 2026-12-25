# Ask your spreadsheets

"Which region sold most in sales.xlsx?", "What did I spend per month on average?", "Is the difference between the two groups
real?": HAYAT answers questions about your own tables with figures counted on every row, in about four seconds.

Added 23 December 2026. Code: [app/table_questions.py](../app/table_questions.py) (the questions and the replies),
[app/tables.py](../app/tables.py) (reading the file and working it out).

## Why

An attached workbook used to be read as text, and only its first part. The brain then added up in its head. That gives a
figure that looks right and isn't.

## How to ask

- **Name the file**: "total sales by month in sales.xlsx", "how many orders did Acme place in D:/shop/orders.csv?"
- **Say what it is called**: "which product sold most in my sales spreadsheet?" HAYAT takes the newest file of that name in
  your folders, says which one it took and names the others.
- **Attach it** in the chat, then just ask. HAYAT offers questions the table can answer.
- **Go on**: "and by month?", "only for the North", "top 5 customers", "as a chart".
- **"Analyse expenses.csv"** gives an overview: every column with its range and its most frequent value, and up to four
  findings, each worked out on the rows.
- **"Show the calculation"** gives the query behind the last answer.
- **Studios → Scientific Workbench → Ask** has a question box beside the measurements of a table, with the rows of the answer
  and the calculation.

Excel (.xlsx, .xlsm), CSV, TSV and JSON tables are read, up to 40 MB and 300,000 rows.

## How it works

1. The file is read and never changed. A title above the headings, a "Total" row, "1.234,50 €", "(1,200)", "7:30" hours and dates
   in either order are understood. What was left out or could be read in two ways is said under the answer. Sheets with the
   same columns, one per year or month, can also be asked as one table.
2. The brain sees the names of the columns, their kinds, ranges and most frequent words, not the rows. It writes one SELECT and
   a sentence with places for the figures.
3. SQLite works the SELECT out on a copy in memory. Only a single SELECT can run: nothing can be written, deleted or opened,
   and it is stopped after ten seconds.
4. Code puts the figures into the sentence. A figure or an outcome the brain wrote itself ("sales rose") throws the sentence
   away, and the bare result is shown. So does a sentence that names one row when all of them are the answer.
5. A query that fails is written once more with SQLite's message; one that finds nothing, with the closest spellings in the
   table.

Which of two figures is higher, by how much, and what a change is in percent is worked out by code as well.

## Differences and links

"Is the difference real?" uses Welch's test, "is there a link between dose and response?" the correlation with its
p-value. Both are told in words: "Chance alone would bring about a result like this in about 4 of 1,000 cases, so it is
probably real, if the rows don't depend on each other." A link is never told as a cause.

## What to know

- The figures are exact for the query that ran. Whether the query is what you meant can be seen in the sentence and with
  "show the calculation". "Which day do we sell most?" can mean orders, pieces or money; say which.
- Everything stays on this computer.
- Formulas are read as the values Excel saved last. A workbook written by a program and never opened in Excel may have none.
- Several tables on one sheet, side by side or below each other, are read as one. Put each on its own sheet.
- Changing a table ("add a row", "clean it", "convert it") is other work and goes to other tools.

## Measured

45 questions about five made-up files (sales, staff, marks, expenses, a trial), written anew for every run, answered by the
local brain on 23 December 2026:

- Two sets nobody had seen: 43 of 45 right each time, half of the answers within 3.2 and 3.7 seconds.
- All four misses were the same two questions, about a workbook with one sheet per year ("in both years together"). Sheets with
  the same columns are now also joined into one table. Two further new sets: 45 of 45 each, half of the answers within 3.3
  seconds, the longest 10 seconds.

"Right" means that every expected figure or name is in the reply. The questions are plain ones; a question that can be read
in two ways may still get the other reading.

Tests: [tests/test_tables.py](../tests/test_tables.py), [tests/test_table_questions.py](../tests/test_table_questions.py).
The benchmark: [app/evaluation/table_cases.py](../app/evaluation/table_cases.py).
