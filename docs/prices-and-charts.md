# Prices, exchange rates, opening hours and charts in the chat

Added 22 December 2026. Code: [app/money_rates.py](../app/money_rates.py), [app/market_hours.py](../app/market_hours.py),
[app/market_questions.py](../app/market_questions.py), [app/charts.py](../app/charts.py); tools `currency_convert`, `commodity_price`,
`stock_index`, `market_hours`, `draw_chart`, `market_quote`, `market_chart` and `market_alerts`.

No key and no account is needed. Nothing here buys or sells, and nothing here is advice.

## Asking for it

```text
Convert 100 dollars to rupees           What was the euro worth on 3 March 2020?
Is the dollar up against the rupee this year?
Gold price per gram in rupees           22 carat gold in Dubai          Oil price
How is the stock market doing?          How did the Nasdaq do this month?
Is Apple up today?                      How did bitcoin do this week?
Is the stock market open?               When does the London Stock Exchange close?
Tell me when gold goes above 4000       Tell me if the dollar falls below 90 rupees

Show me the gold chart for the year     Show me the bitcoin chart
Make a pie chart: rent 800, food 300, fun 150
Chart sales.csv                         Chart revenue by month from sales.csv
Chart that                              Make it a pie chart
```

The last two go on from the answer above: a table or a list with figures becomes a chart, and a chart becomes another kind of chart.

A rate or a price can be gone on from as well, in the very next message:

```text
Show me the euro rate    and in rupees?    chart it for the last month    and the pound?    is it up this week?
100 dollars in euros     and in pounds?    and 250?                       what about yesterday?
Silver price             per gram in rupees                               and gold?          22 carat?
```

All of these prices also stand in one table, each with its chart: **Studios → World prices**, described in
[markets.md](markets.md#world-prices).

## Where the figures come from

| What | Source | How fresh |
|---|---|---|
| Currencies, today and back to 1948 | [Frankfurter](https://frankfurter.dev/), which collects the reference rates of 133 central banks | One rate a day |
| Currencies when that source is down | [Rates By Exchange Rate API](https://www.exchangerate-api.com/) | One rate a day |
| Gold, silver, platinum, palladium, copper | [gold-api.com](https://gold-api.com/), spot price | Renewed every 30 seconds |
| Brent and WTI oil | The [daily list](https://www.eia.gov/todayinenergy/prices.php) of the U.S. Energy Information Administration | The last closing price |
| Natural gas, wheat, corn, rice, coffee, cocoa, sugar, cotton and others | [FRED](https://fred.stlouisfed.org/), the public series of the St. Louis Fed | Daily or monthly; the reply says which |
| S&P 500, Dow Jones, Nasdaq, Nasdaq 100, Nikkei 225, VIX | FRED | The last close |
| Shares and coins | Kraken; see [markets.md](markets.md) | Live |

Every reply names its source and the day of the figure. A bank, a card or an exchange office adds its own margin, and the reply says so.

FTSE, DAX, Nifty and Sensex have no open source that allows programs, so HAYAT looks them up on the web.

## Opening hours

The hours and the closed days are worked out on this computer, without the internet. The reply gives the times on your clock and on the
clock there.

| Exchange | Hours there | Closed days |
|---|---|---|
| New York (NYSE, Nasdaq) | 9:30 to 16:00; 13:00 on three short days | Checked |
| London | 8:00 to 16:30; 12:30 on Christmas Eve and New Year's Eve | Checked |
| Frankfurt (Xetra) | 9:00 to 17:30 | Checked |
| Tokyo | 9:00 to 11:30, 12:30 to 15:30 | Weekends only |
| Hong Kong | 9:30 to 12:00, 13:00 to 16:00 | Weekends only |
| Mumbai (NSE, BSE) | 9:15 to 15:30 | Weekends only |
| Dubai (DFM) | 10:00 to 15:00, the last 15 minutes as an auction | Weekends only |

"Checked" means that the closed days follow the rules the exchange publishes; they were compared with its own list for 2026 and 2027. For
the others the reply says that public holidays are not checked. Sources, read on 22 December 2026:
[New York](https://www.nyse.com/trade/hours-calendars), [London](https://www.londonstockexchange.com/equities-trading/business-days),
[Frankfurt](https://www.cashmarket.deutsche-boerse.com/cash-en/Trading-calendar-and-trading-hours-22048),
[Tokyo](https://www.jpx.co.jp/english/equities/trading/domestic/01.html),
[Hong Kong](https://www.hkex.com.hk/Services/Trading-hours-and-Severe-Weather-Arrangements/Trading-Hours/Securities-Market?sc_lang=en),
[Mumbai](https://www.nseindia.com/market-data/market-timings) and
[Dubai](https://www.mediaoffice.ae/en/news/2021/December/08-12/DFM-announces-new-Trading-Hours-from-Monday-to-Friday).

## Charts

A chart is a picture in the chat, drawn in the colours of your window. Click it to see it large; the file is in `data/artifacts/charts`,
where the newest 80 are kept.

- **Line** for something over time, **bars** to compare, **pie** for the parts of a whole. Without a word from you HAYAT takes the one
  that fits the figures.
- Up to four lines in one chart, 16 bars, seven parts. What is left becomes "Other", and the chart says how many were left out.
- A **CSV, TSV or Excel file** can be named by its name alone. If two files have that name, HAYAT asks which one. Rows with the same
  name are added together.
- Only figures from you, from a file or from a source are drawn. For "draw a chart of the population of Europe" HAYAT reads the official
  figures, and for "draw a chart of the tallest buildings" it reads the tables on the pages it finds. Figures are never made up for a chart. More on
  this, and on graphs of functions, is in [country figures and charts](country-figures.md).
- The **weather** for a day, a weekend or a week comes with its picture: a sign for the sky, the temperatures and the rain, from the
  same forecast as the words. A question with one answer ("do I need an umbrella?") gets no picture.
- A **histogram** counts how often each value occurs: "make a histogram of 3, 4, 4, 5, 5, 5, 6".
- The words and the picture use the same figures, so "up 17.9%" in the text is 17.9% in the chart.

The colours and their order were checked for colour-blind readers in all eight appearances of the window. Every line and part has its
name beside it, because colour alone is not enough.

## Alerts

"Tell me when gold goes above 4000" works for coins, shares, metals, oil and currencies. HAYAT checks every two minutes while it runs. An
alert is only a notice.

## What was wrong before

Until version 1.5.2 a currency conversion was answered from the model's memory, so the rate could be years old. Any word before "price"
was read as the name of a coin. "Is bitcoin up today?" was not understood, "is the stock market open?" started a web search, and a chart
could not be drawn in the chat at all.
