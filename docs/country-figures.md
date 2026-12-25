# Figures about countries and the world, and charts of things that have to be looked up

Added 22 December 2026, maps on 24 December. Code: [app/country_figures.py](../app/country_figures.py),
[app/figure_map.py](../app/figure_map.py), [app/world_data.py](../app/world_data.py),
[app/looked_up_chart.py](../app/looked_up_chart.py), [app/function_plot.py](../app/function_plot.py); tools `country_figures`,
`world_statistics`, `chart_from_web` and `plot_function`.

A language model remembers figures from the time it was trained, and it can't tell which of them are old or wrong. HAYAT therefore reads
figures about countries from the World Bank's open data, and statistics about everything else that is counted from Our World in Data. It
says the year and the source with every answer. No key and no account is needed.

## Asking for it

```text
What is India's GDP?                    How many people live in the UK?
How has Germany's population changed since 1990?
Compare the GDP of India and China      Is Brazil bigger than Australia?
Which countries have the most people?   What is the smallest country in Africa?
Who has the largest army?               Which country drinks the most alcohol?
How many doctors are there in India?    How much of France's electricity comes from nuclear power?
Is the air in China getting better?     Draw a chart of the population of Europe
```

"And China?", "what about in 1990?", "compare it with Japan" and "chart that" go on from the last answer.

### People of a town

"How many people live in Nairobi?", "population of Leeds", "and Mombasa?" [GeoNames](https://www.geonames.org/) says which town is meant
(through Open-Meteo's place search), and [Wikidata](https://www.wikidata.org/) has its figure with the year and how it was counted. Only
the town's name leaves the computer.

- Cities are counted within different borders. When the two sources are more than 8% apart, the reply says both: for Nairobi 5,545,000
  (2016) and 4,397,073.
- Of several towns with one name the biggest is meant, and the others are named. "Hyderabad, Pakistan" or "Birmingham in Alabama" picks one.
- A town that neither source has is looked up on the web.

Code: [app/town_people.py](../app/town_people.py).

## What it knows

| Area | Figures |
|---|---|
| People | Population, growth, density, people in towns, people over 65, children under 15, births, deaths, children per woman, life expectancy of women and men, immigrants |
| Economy | GDP, GDP per person (also at local prices), income, growth, inflation, unemployment (also of the young), exports, imports, foreign investment, current account, reserves, factories, farming, money sent home |
| Health and safety | Doctors, hospital beds, health spending, infant, child and maternal mortality, smoking, alcohol, overweight, HIV, murders, road deaths, drinking water, fine dust in the air |
| Energy, land and nature | CO₂ in total and per person, electricity, renewable energy, nuclear power, forest, area |
| State and society | Military spending, armed forces, education spending, literacy, internet, poverty, inequality, women in parliament and at work, research spending, patents |

It knows 217 countries and territories, 20 groups such as the EU, the G7, the Nordic countries and the Gulf states, and years back to
1960 where the series has them.

## How it is counted

- **Rankings** list states. Territories such as Greenland or Guam are left out, and the reply names them.
- **Groups** are added up when that makes sense (people, money, land). There is no life expectancy of the G7, so the reply says so and
  lists the seven countries.
- **"The most"** can mean the amount or the share. For immigrants HAYAT takes the number of people; for nuclear power and the like it
  writes "by share".
- **Shares become numbers** when you ask "how many": 19.8% of the people in Germany is "about 16.5 million".
- **Areas** come from the United Nations' Demographic Yearbook. The World Bank's own list counts sea waters for some countries: Canada
  would have 15.6 instead of 9.98 million km².
- **Yearly figures** are yearly. For the newest monthly rate of inflation or unemployment HAYAT searches the web.
- **What is missing** is said, and then the web is searched: the World Bank has no figure on North Korea's GDP. It publishes nothing at
  all for Taiwan, whose figures come from Our World in Data.
- **One question a day.** HAYAT reads a figure once for all countries and years and keeps it for a day, so every follow-up, ranking and
  map comes at once, and the World Bank doesn't learn which country you asked about.
- **Without internet**, or when the World Bank doesn't answer, a figure that was read before comes from the copy on this computer
  (`data/cache/country_figures`), and the reply says so. For any other figure the reply gives what the brain knows, marked as not looked up.

## On a map

```text
Show me a world map of life expectancy     Draw a map of children per woman in Africa
Map of inflation in South America in 2020  Colour the globe by CO2 per person
Show inflation around the world            Which countries have the most people? Show me on a map
How does life expectancy vary between countries?
```

After a ranking, "show that on a map" draws every country of it. After a map, "and in Africa?" and "and in 1990?" draw the next one.

- **The groups.** The countries are divided into five groups of about the same size, with rounded borders. The colour gets lighter from
  the lowest group to the highest. Where some countries shrink and others grow, zero is a border, and what lies below it is red.
- **The projection** keeps areas true: Greenland is as small beside Africa as it really is. Thirteen parts of the world, from Africa to the Nordic countries, have a map of their own.
- **Small states** such as Singapore, Malta or Bahrain are dots, because their outline would be too small to see.
- **Countries without a figure** are grey, and the picture says so.
- **Borders** are Natural Earth's de facto lines: they show who controls a place, not who has a right to it.

The same figures colour the 3D globe: **Global intelligence → Map options → Globe → Countries by a World Bank figure** offers 45 of them in
five groups. A clicked country shows its own figure, the year and its place among the countries. The figures are read when you choose one,
which took 0.2 to 0.5 seconds, and are kept for a day.

## World statistics

```text
How many people die of malaria each year?       What do people die of in Japan?
Where does the world's electricity come from?   Which country eats the most meat?
How many people live in extreme poverty?        How much warmer is the earth than in 1900?
What share of new cars in Norway is electric?   Which countries have the most nuclear weapons?
```

"And in India?", "since 1950", "compare it with Nigeria", "which country has the most?" and "as a pie chart" go on from the last answer.

Our World in Data, a non-profit with researchers of the University of Oxford, draws thousands of charts from the figures of the World
Health Organization, the United Nations, Ember and others, and offers them to programs as plain tables.

1. HAYAT searches the charts that have the place in question.
2. The brain says which chart measures what was asked, or that none does. It writes no figure itself.
3. A program reads that chart's table: the newest figure and how it changed, the countries with the most, or the parts of a whole.

The reply names who measured it and links the chart. A few charts may not be passed on, such as those of the Institute for Health Metrics
and Evaluation; HAYAT leaves them out. When no chart fits, it searches the web. An answer takes three to seven seconds, a follow-up less
than one.

## Charts of things that have to be looked up

"Draw a chart of the tallest buildings in the world", "a bar chart of the richest people", "chart the medals of the 2024 Olympics".

1. A statistic comes straight from Our World in Data, as above.
2. For everything else HAYAT reads the tables on the first pages a search finds. A page without a table, but with a list of figures in its
   text, is read as text.
3. The brain says which table and which columns belong to the question, and how the chart should be called. It writes no figure.
4. A program takes the figures out of the table, brings them to one unit ("828 m / 2,717 ft", "$4.53 T" beside "$980 B") and drops rows
   it can't read.
5. A second page is compared with the first. Where both have the same names, the reply says how many figures agree, or names the one that
   doesn't.

The reply names the page and links it. When no table fits, no chart is drawn, and the reply lists the pages that were read.

After any chart you can say "make it a pie chart", "only the top 5", "a line chart of the ten tallest" or "just the last 10 years".
"Draw a chart" alone is asked back: HAYAT doesn't draw figures it doesn't have.

## Graphs of functions

"Plot y = x^2 - 3x from -2 to 5", "draw sin x and cos x from 0 to 2pi". The function is worked out at some 480 places by HAYAT's own
calculator, which knows a fixed set of functions and runs no other code. The reply names the zeros and the high and low points. Up to
four functions share one graph. A histogram counts how often each value occurs: "make a histogram of 3, 4, 4, 5, 5, 5, 6".

## Sources

- [World Bank Open Data](https://data.worldbank.org/), CC BY 4.0, kept on this computer for a day
- [Our World in Data](https://ourworldindata.org/), CC BY 4.0, with the original source of each chart; its
  [search](https://docs.owid.io/projects/etl/api/search-api/) and [chart](https://docs.owid.io/projects/etl/api/chart-api/) services are
  made for programs
- [United Nations, Statistical Yearbook, table "Population, surface area and density"](https://data.un.org/), free to use when UNdata is
  named; states below 10,000 km² from the World Bank
- Vatican City: 882 residents on 31 December 2024 by
  [its own count](https://vaticanstate.va/en/state-and-government/general-informations/population.html)

## What was wrong before

Until version 1.5.2 these questions were answered from the model's memory, and "draw a chart of the population of Europe", "draw a chart
of smartphone sales" or "draw a graph of y = x^2" went to the image generator, which painted a chart with figures of its own.
