# Arrawi (الراوي)

Data narratives in Arabic and English.

Arrawi is a Python library for inspectable data analysis and publication in Arabic and English. It turns an analytical question into a reusable card containing the answer, chart, and workings, with separate controls for revising the query, visual representation, and wording. The same findings can be assembled into dashboards or narratives.

**Early release (0.1.5).** The tests run on recorded sample replies, without a key. Runs against a live model are only
starting, so expect rough edges and please report them as issues.

## Install

```
pip install arrawi
```

Python 3.10 or newer. Asking questions needs a model key: put it in an environment variable (for example
`ANTHROPIC_API_KEY`) and pass the variable's name to `arrawi.use`. Charts, dashboards and `redraw` with options need no key.

**What is sent to the model.** Not your table, but parts of what is in it:

- the column names, your documentation, and a summary of each column. The summary holds real values: the lowest and
  highest, the most common ones, and every name in a column of categories;
- up to 60 rows of each query's result. When a query lists rows instead of adding them up, those are rows of your table.

`stats=False` leaves the summary out, and `documentation=False` the documentation (see [Ask settings](#ask-settings)). The
result is always sent. `max_unique_values=0` does not hide the names in a column: the summary still shows its most common
values, and in a short column those can be all of them. If a column must not leave your computer, take it out before you load
the table.

## Your first card

This runs as it is, with a key. The table is four made-up lines:

```python
import pandas
import arrawi

arrawi.use(model="claude-haiku-5-5", key="ANTHROPIC_API_KEY")     # key is the NAME of the environment variable

flats = pandas.DataFrame({"area": ["Marina", "Marina", "Old Town", "Deira"],
                          "price": [1_200_000, 900_000, 1_500_000, 600_000]})
table = arrawi.Table(flats, name="flats", documentation={"price": "The price of the flat in AED"})

card = table.ask("Which area has the highest average price?")
card                                                              # in a notebook the card shows itself; elsewhere: print(card)
```

The answer should be Old Town, at AED 1,500,000. Marina's average is 1,050,000 and Deira's is 600,000. Check it against the
table above: that is the habit to keep with every card. Then change one thing:

```python
card.redraw(chart_type="column")                                  # another chart, no model call
```

## In one screen

`sales.csv` stands for a file of your own.

```python
import arrawi

arrawi.use(model="claude-haiku-5-5", key="ANTHROPIC_API_KEY")
table = arrawi.Table("sales.csv", documentation="sales_documentation.csv")   # documentation is optional

card = table.ask("Which areas sold the most flats?")              # one ask, one card; Arabic question, Arabic answer
card = card.requery(prompt="only off-plan sales")                 # a new query (or requery(sql="SELECT ..."))
card = card.redraw(chart_type="column", top=5)                    # the chart only, no model call
card = card.reword(answer_in="ar")                                # new words from the same result

page = arrawi.Dashboard(title="Flats in Dubai", subtitle="...", source="Dubai Land Department",
                        layout="""A B B
                                  C C D""",
                        cards={"A": arrawi.TextCard("**Read me** ==first=="), "B": card, "C": ..., "D": ...})
page                                                              # look at it
page.save("flats.html")                                           # then save it
```

**What each step changes.** Every one gives you a new card or page and leaves the old one as it was.

| You write | It changes | Uses the model |
| --- | --- | --- |
| `table.ask("...")` | makes a card | yes |
| `card.requery(prompt="...")` or `requery(sql="...")` | the query, so the result, words and chart too | yes |
| `card.redraw(chart_type=..., top=...)` | the chart | no |
| `card.redraw(prompt="...")` | the chart | yes |
| `card.reword(text="...", title="...")` | the words, to yours | no |
| `card.reword(answer_in="ar")` or `reword(max_words=20)` | the words, from the same result | yes |
| `story.edit(...)` | the words of a narrative, to yours | no |
| `story.reword()` | the words of a narrative | yes |
| `.save("...")` | nothing: it writes a file | no |

## Look, edit, save

A narrative is the words of your cards as one piece of text, with no charts. Make it, look at it, change it, save it:

```python
intro = arrawi.TextCard("Your opening words")
story = arrawi.Narrative(title="Flats in Dubai", subtitle="...", source="...", cards=[intro, card, other_card])
story                                                             # look at it in the notebook
story = story.edit(cards=[intro, card.reword(text="Marina sold the most flats."), other_card])    # your words for one card
story.save("flats-story.html")                                    # the file is written now, not before
```

`story.edit` changes words by hand and never calls a model:

- `cards=[...]` is the list again, with your changes: reword a card, move it, add one or leave one out. Each card stays tied to
  its own result. After `story.reword()`, start from `story.cards`, which has the new opening and closing in it.
- `body="""..."""` replaces the whole text. `print(story.body)` gives you the text to copy, change and paste back. The new
  text is no longer linked to the cards one by one, so it has no dotted lines.
- `title=` and `subtitle=` change the headings.

Numbers and currencies are checked again after an edit, and you are told what to review. An edit is never refused for them.

A dashboard has no words of its own. Change a card (`card = card.reword(text="...")`), then make the dashboard again.

**Nothing is saved until you say so.** A page is written when you call `.save("name.html")`, or when you give `file="name.html"`
as you make it. Otherwise Arrawi says "Not saved". Two exceptions to know: `arrawi.draft_documentation` writes its draft file
straight away, and a notebook saves what it shows. A shared notebook shows your earlier drafts and review notes, so share the
saved page instead.

**A chart or a story.** To put words and charts together, use a dashboard and give it the story as a card:
`arrawi.TextCard(story.body)`. A card on a dashboard has a fixed height, so a long story scrolls inside it. `story.text` is also
the plain text for an email.

To make the cards read as one text, `story.reword()` asks the model for an opening, links between the cards and a
closing (`story.reword(prompt="shorter")`, `story.reword(answer_in="ar")`). Every
number is checked against its card, and a card whose new words fail the check keeps its own. In the opening and the
closing, a sentence may use the numbers of one card only. Put into another language, the title, the subtitle and your
own words must come back in that language with their numbers. A currency that is dropped in a translation, or
swapped for another one the data names, is not noticed, so read every translation. The page of words does not show card titles, so a
new text that leaves its number to its title is asked for again, and failing that the card keeps its own words.
A title or a translation that runs over its word limit is asked for again once and then kept, with a note: length
never blocks a translation. `show_sources=True` puts the faint dotted line under each traced number on the page of
words too. `story.changes` says what changed; the narrative you started from stays as it was.

These checks hold each number to the result it came from. They do not read the sentence: a right number can still
sit in a sentence that says the wrong thing about it, and a translation can choose a poor word. Read the new words
before you publish them.

**Documentation in any form.** A CSV file or DataFrame with one row per column (`column_name`, `description`, and if
you like `dataType`, `notes` or any other heading of your own), or a plain record of column and sentence:

```python
table = arrawi.Table("licences.csv", documentation={
    "licence_status": "Administrative state of the licence in the register.",
    "issue_date": "Day the authority issued the licence."})
```

Not every column needs an entry. Whatever you write reaches the model in full, however long; a field of your own
goes under its own name (`source: the register`).

No documentation yet? `arrawi.draft_documentation(table)` writes a draft CSV for you to correct.

**What one row is.** Arrawi does not guess what a row of your table stands for. You say it, in one line of the
documentation: an entry named `(table)` whose description ends with the columns that tell rows apart, in brackets.

| column_name | description |
| --- | --- |
| (table) | Each row is one sale (sale_id) |
| price | The price in dirhams |

In a dict: `{"(table)": "Each row is one hour for one type of incident (hour, incident_type)"}`. Arrawi checks those
columns against the data and tells you when they are not different on every row ("sale_id has 9,306 different values
in 9,311 rows"); `table.each_row` shows the line and the result. The draft proposes the line, with that check in its
notes. Without the line, the model is told only facts: rows empty in every column, exact copies, and how many
different values a column has.

## Where the data comes from

Arrawi works on its own copy of your data, so the source is never changed. Say where the data is from and every card and
page shows it, with the time it was loaded:

```python
table = arrawi.Table("sales.csv", source="Dubai Land Department, open data")
```

`Table()` takes a CSV or Parquet file, or a pandas DataFrame. Anything pandas can read, Arrawi can use. The
names that `groupby` leaves in the index become a column, months from `to_period` become dates, and bands from `pd.cut` become text:

```python
import pandas

# 1. From a web address or a database: fetch a copy first
frame = pandas.read_csv("https://example.org/open-data/sales.csv")
frame = pandas.read_sql("SELECT * FROM sales WHERE year = 2026", connection)      # ask for the rows you need, not everything
table = arrawi.Table(frame, name="sales", source="Sales database")

# 2. Several files of the same kind (one per month): stack them, and keep which file each row came from
months = ["sales_2026_08.csv", "sales_2026_09.csv", "sales_2026_10.csv"]
frame = pandas.concat([pandas.read_csv(m).assign(file=m) for m in months])
table = arrawi.Table(frame, name="sales")

# 3. Two tables that belong together (sales, and facts about each area): join them yourself, then check the rows
sales, areas = pandas.read_csv("sales.csv"), pandas.read_csv("areas.csv")
joined = sales.merge(areas, on="area", how="left", validate="many_to_one")       # stops if an area is listed twice
print(len(sales), len(joined))                                                   # the two numbers must be the same
print(joined[joined["population"].isna()]["area"].unique())                      # areas that found no match
table = arrawi.Table(joined, name="sales")
```

Arrawi answers from one table. When a join is needed, you make it once, where you can see it. A join that goes wrong
gives no error, only wrong totals, so check the row count before you ask anything.

## How an ask works

1. **Plan and query (model).** The model gets the column names and kinds, the documentation and a summary of each column
   (ranges, and every value of a column of categories, each with its count). Never the rows. It writes a short plan, one SQL query and the chart rule that fits.
   If the data does not have what the question needs, the card says what is missing and names the nearest columns.
2. **Guards (code).** One SELECT on this table only; no files, web or settings; 30 seconds; 10,000 rows (of a longer
   result 10,000 rows are kept and drawn, picked at random and the same every time, while its totals, counts and
   averages are worked out over every row; the card says so). A text value
   that matches nothing (`'flat'` for `'Flat'`) is sent back once.
3. **Words (model).** The model sees the question, the plan and the result (up to 60 rows) and writes a title, a subtitle and
   the answer. Code checks that every number can be found in the result or follows from it (differences, percentages,
   shares), and the word limits. A failure is sent back once; anything left is listed under the card's checks.
   A number below zero must keep its minus sign or be called a fall, a loss or a gap in its sentence. A % sign is
   only accepted for a share or a change, or for a column the data says is a percentage, never because a column's
   numbers happen to be small. A currency must be named by a column the query used: in its name, its cells or its documentation.
   If every amount is in one currency, say so on the `(table)` line of the documentation.
   If a column is kept in thousands, millions or billions, say so in its description ("in thousands of AED"): Arrawi then shows and
   checks its numbers in full (212,400 is 212.4 million AED). `card.result` keeps the numbers as they are in your table.
   When a query does something to them that Arrawi cannot follow, they stay as the query gave them and a line says "Review the scale".
   The check catches most amounts and counts that come from nowhere. It does not know which name a number belongs to, so
   read the words against the chart. It is weaker for percentages: it accepts any share, difference or ratio of the result's
   numbers, and a result of twenty rows has so many that most whole percentages match one. A percentage that passes may
   still be wrong. Point at it on a dashboard to see where it was found.
4. **Chart (code).** Picked from the chart rule, the same way every time. The model never draws.

**Your own SQL.** `table.ask("Average price by sale type", sql="SELECT sale_type, AVG(price_aed) AS price FROM sales GROUP BY 1")`
skips step 1: the model only writes the words for your result. `card.requery(sql="...")` does the same for a card you have.
`card.query_by` says who wrote the query, `"model"` or `"you"`.

**When a step fails after the query has run** (the words or the chart), `ask` still gives back the card, with the SQL and
its result on it and a note saying which step failed (`card.failed_step`). `card.requery(sql=card.sql)` tries again.

`card.outline`, `card.sql`, `card.result`, `card.chart.plan`, `card.checks` and `card.log` (every prompt and reply) are the
workings. In a notebook they are one click away under the card. `card.save("card.json")` keeps everything;
`arrawi.Card.load("card.json", table=table)` brings it back.
Without `table=` the card can still be reworded and redrawn, and its numbers are checked the same way: what the table
said about the result (what its columns mean, which are percentages or years, the currencies, the dates the table covers,
what one row is) is saved with the card. A file that is not a saved card is refused with the part named.
That saved meaning belongs to the saved result: a table given at loading is for the next `requery`, which brings its own.
Until then nothing about the old numbers is read from the new table, so a card loaded with another table, a closed table
or none is reworded with the same facts. Two things are not in the file and come from where you are now: your own terms
(`Table(terms=...)`) and the model. A loaded card is reworded by the model in force when you call it (`arrawi.use`, or
the `use` of the table you gave); the model of its first ask is written in `card.settings` as a record and is not picked again.
A dashboard shows a faint dotted line under each number that was traced to the result; `Dashboard(..., show_sources=False)`
leaves the lines out. A narrative is the other way round: plain by default, `show_sources=True` adds them. A number the
check did not find gets no line, and the page says nothing more about it to its readers. You are told instead: the card
shows a grey line in the notebook with the same sentence as `card.checks` ("Review 99%: this value could not be matched
to the result."), and every time you save a card, a chart, a dashboard or a narrative a note "Review before sharing" names
each such card as the page stands at that moment. `card.review()`, `dashboard.review()` and `narrative.review()` return
that note whenever you want it.
A percentage is drawn with its % sign on the scale your file writes: a column written as 0.4% shows 0.40% on a number
card, an axis and a label, whether the result holds 0.4 or 0.004.
`card.kinds` shows what Arrawi takes each column of the result to be: a count, an amount (in the currency your file or
its documentation names), a percentage, a change in percentage points, or a plain number. It is worked out once, from
what the query does to your columns, and kept with the card; the check on the words and the picture both go by it. So
a share the query works out (0.75) is drawn as 75%, a count never gets a % sign or a currency, one rate taken from
another is drawn in points ("0.3 pp") and a text that calls it "0.3%" gets a review line, and a table writes each
column with its own unit.
Each line of `card.checks` is a sentence, and it also carries a short code for its kind (`check.code`: `numbers`,
`currency`, `length`, `language` and so on), so the kind of a check never depends on how the sentence is worded.

## Ask settings

`sql="SELECT ..."` (your own query), `answer_in="ar"` (default: the question's language), `asked_in=`, `documentation=False`, `stats=False`, `chart_type=`,
`size=(2, 1)`, `max_words=40` (or `{"title": 12, "subtitle": 15, "text": 40}`), `model=` (a model for this one ask).

**Which model.** `arrawi.use(model=...)` sets the model for everything. `table.use(model=...)` sets it for one table, in the
same words, and `table.ask("...", model=...)` for one ask; that card's later `requery` and `reword` use the model of its ask for as long as
the card is in memory (a card loaded from a file uses the model in force when you call it).
`table.use()` with nothing in it goes back to `arrawi.use`. Each ask takes its settings once, at the start, and keeps them
for all its steps, so two tables can work with two models side by side.

**Closing a table.** A table keeps its rows in a small database of its own. `table.close()` frees it, and
`with arrawi.Table("sales.csv") as table:` closes it at the end of the block. Cards keep their results, words and charts,
and can still be reworded, redrawn and saved; only a new `ask` or `requery` needs an open table.

What the two switches mean, at every step and every retry:

- **Always sent:** column names and basic kinds (number, text, date), the number of rows, and (to the model that writes the
  words) the result of the query.
- **`documentation=False`:** the documentation is sent to no step, and it does not decide whether a model is asked again or what
  it is told then. Arrawi still uses it for the review lines, which only you see. A card saved by 0.1.4 or earlier may
  not say which you chose; then `requery` leaves the documentation out and says so. Ask the question again to use it.
- **`stats=False`:** no summary of the table's values is sent to any step: no ranges, no common values, no date range,
  no kind that Arrawi guessed ("a year", "an identifier"; what your documentation says is still sent), and no spelling hint when a text value matches nothing. The model that writes the words still gets the result of the query. So a misspelt value (`'flat'` for `'Flat'`) is less likely to
  be corrected, and the card may come back with no rows. That is the cost of asking without the summary.
  When a query fails and the model is asked again, the reason it is given has no value from the table in it either:
  a mistake in the query itself is told in full, and anything else only as its kind and the columns the query uses.
- A `%` or currency sign the file writes on a column of numbers (`45%`, `AED 1200`) counts as part of the column's kind, so it is always sent.
- The chart is drawn by code, so it still uses the documentation (for the order of ordered categories). `card.redraw(prompt=...)`
  is the one exception to `documentation=False`: it sends the model the chart as it is drawn, and a unit or a kind of column there
  can come from the documentation. To avoid that, write the settings yourself, such as `redraw(chart_type="line")`.
- `card.context["sent"]` lists what each step was sent, and the workings show it. `card.log` holds the full messages.

## What each column holds

Arrawi records once, when the table is first read, what each column holds beyond number, text or date: a **year**, a
**percentage**, an **identifier**, a **latitude**, a **longitude**, a **country** or a **city**. Every later step reads that
one record: a year is written 1955 (never 1,955) in the sentences, in the result table and on the chart; an identifier
is a name, not a measurement.

```python
table.summary()      # the "read as" column shows the record and where each line came from
table.kinds          # {"sale_year": ("year", "guess"), "lat": ("latitude", "guess"), ...}
```

The record comes from three places, in this order:

1. **Your documentation.** A `dataType` there (year, percentage, latitude, longitude, country, city, identifier, or plain
   number, text, date) always wins.
2. **The file itself.** A column written as `45%` is a percentage.
3. **A guess** from the column's name and its values together: a column named `year` that holds whole numbers from 1900
   to 2100 is a year; a column named `lat` with numbers from -90 to 90 is a latitude. `table.summary()` marks it as a guess.
   To correct one, give that column a `dataType` in the documentation.

A query may rename a column (`SELECT year AS time`); the record follows the column into the result.

## Word lists and your own terms

Every list of words Arrawi's code recognises is in one file, `arrawi/words.yaml`: the names that mark a year, a share or
a latitude, the words for a fall ("fell by 120" may be written for -120), currencies, months, "about". Open it, read it,
add to it. No list is spelled out anywhere else in the code, and nothing in it belongs to one dataset.
The numbers the chart chooser uses (a pie has 5 parts or fewer, and so on) are in `arrawi/charts/chart_rules.yaml`, under `limits`.

With `stats` on, the model is told every different value of a column of categories (a text column whose values
repeat), so a query can name any of them as it is written in the data. The limit is 200 different values a column, and
it is yours to set where you load the table; a column with more gets its 5 most common values, and 0 lists none in full:

```python
table = arrawi.Table("sales.csv", max_unique_values=500)
```

A column counts as categories when each of its values is on two rows or more, on average, or when it has 40 values
or fewer. Names, references and notes, with nearly a value a row, are never listed, nor is a column with a value longer
than 80 characters, and all the listed columns of one table together hold at most 5 times the limit, shortest lists first.

Words of your own field, and the Arabic you want for them, are yours to give, beside the data:

```python
table = arrawi.Table("sales.csv", terms="my_terms.csv")     # CSV or YAML; columns: english, arabic, wrong (optional), note (optional)
```

`examples/terms/property_terms.yaml` is an example (off-plan is على الخارطة). A term is given to the model only when its
English is in the question or the data. A wrong rendering of two words or more is put right by code; a single wrong
word is asked for again once, and said on the card if it is still there. Arrawi has no terms of its own.

## Charts

bar, column, grouped_bar, grouped_column, stacked_bar, stacked_column (percent=True), deviation, dot, line (also multiline), area,
scatter, bubble, pie (donut=True), interval, histogram, heatmap (labels=True prints the values), map, number, date_range, table.

**Maps.** `chart_type="map"` (or ask: "show the sales on a map") draws one of three maps, from what the columns hold:

- **Cities**, one dot for each, found by name in English or Arabic. Arrawi knows about 7,300 larger cities. When two cities have
  one name the larger is drawn and a note says which; a column of countries, or "London, Canada", settles it. A city's name is
  left off, with a note, when it has no room beside its dot. Its number is written there too, where there is room.
- **Countries** shaded by a number, from names in English or Arabic, or two-letter or three-letter codes. When some numbers are
  below zero, one colour is below zero and another above, paler nearer zero, and a country at zero has an outline.
- **Places** from a longitude and a latitude. Areas inside a city, such as Deira, need these: they are not found by name.

Arrawi takes a column for cities or countries when its name or its `dataType` in the documentation says so (`city`, `town`,
`emirate`, `country` and their Arabic). For any other column, name it: `y="branch"`. A result with both countries and cities shows
the cities; `y="country"` shades the countries instead. Look at the map before you share it: a small town that is not in the list
can share its name with a city elsewhere that is.

On all three, `value=` is the number to show. On the dots, size shows the number (twice the number, twice the area) and `breakdown=` gives the colour. When some
numbers are below zero, size shows how far the number is from zero, whatever its sign, and colour shows the side: one below zero, another above
(`colours=["teal", "white", "orange"]` or the style's `diverging_colours` changes them), and `breakdown=` cannot be used.
When none of the cities is found but the result has their countries, the countries are shaded instead, with a note. A name that is not found is said under
the map. The outline of countries and the list of cities come with Arrawi (`arrawi/charts/world.json` and `cities.json`, made with
Natural Earth, public domain), so a map needs no connection. It is an outline, not a street map.
A city Arrawi does not have, or another name for one, can be added in `arrawi/words.yaml`.
Dots follow the style's `most_points` (1,000), like a scatter, with a note when some are left out; places either side of
the 180 line are drawn together; and a country with no number is left unshaded and named under the map.

Small multiples: `panels="col"` on bar, column, grouped and stacked charts, line and scatter. Colours: `breakdown="col"`. Both together gives colours inside panels.

## Adding a chart type

1. Write `arrawi/charts/views/<family>.py` with `NAMES`, `PANELS`, `fill()`, `prepare()`, `domains()` and `spec()` (or `html()`).
   Copy the closest existing view file as a start.
2. Add the file's name to `_FILES` in `arrawi/charts/views/__init__.py`.
3. Add the chart's name to `CHART_TYPES`, and the options it takes to `ACCEPTS`, in `arrawi/charts/plan.py`.
4. Only if Arrawi should pick it by itself: name its view under the tasks it suits in `arrawi/charts/chart_rules.yaml`,
   and map that view name to the chart in `FROM_CHOOSER` in `arrawi/charts/choose.py`. Otherwise it is reached with redraw.
5. Run `pytest tests`. `test_every_chart_name_is_wired_up` fails if a step is missing.

## Options

x, y, breakdown, panels, value, bubble_size, point_labels, start, finish, sort (a column, a list in your own order, or False for the
table's order), ascending, top, other, labels, highlight, percent, donut, trend, log, from_zero, bins, bin_width, unit, decimals,
x_title, y_title, compact (True writes numbers short from 1,000 up: 19.6K, 1.2M, 1.2 مليون; False writes them in full: 19,551; with
`decimals=` you choose the places of the short number: `compact=True, decimals=2` gives 19.55K), colour, highlight_colour, colours (see Colours), gridlines (False takes away all grid lines), panel_notes (True writes one grey line under each small chart name: its key figure), grey_others (False leaves each small chart with its own points
or line only). An option that does not fit the chart is refused in one sentence.

## Colours

Nothing is highlighted unless you ask: not in the words, the chart or the table. `highlight=` picks the one that stands out.

Choose colours as you please, with a name such as `"teal"` or a code such as `"#0072B2"`:

```python
card = card.redraw(colour="teal")                                   # one colour for the bars, the line or the points
card = card.redraw(highlight="Old Town", highlight_colour="navy")   # the colour of the one that stands out
card = card.redraw(colours={"Ready": "teal", "Off-plan": "orange"}) # a colour for a group, a bar or a slice, by name
card = card.redraw(colours=["teal", "orange", "navy"])              # your own list, used in order
card = card.redraw(colours=None)                                    # back to the usual colours
```

The same three work for a whole dashboard: `arrawi.Dashboard(..., highlight_colour="navy", colours={"Ready": "teal"})`. A card's own colours win over the page's. In words too: `card.redraw(prompt="make the bars teal")`.
A colour Arrawi does not know, or a name that is not on the chart, is refused in one sentence.

## Style

`arrawi/charts/chart_style.yaml`, plain name: value lines. Copy it, change it, and pass `style="my_style.yaml"`, or pass a few of its lines: `style={"font": "Arial"}`.
`breakdown_colours: palette | greys` and `arabic_charts: mirrored | numbers_left_to_right` are one line each.

## Saving and problems

`card.save("card.png")` is a picture of the card: title, words, colour key and chart on a white card (`.svg` too).
`card.chart.save("chart.png")` is the chart alone. `.html` keeps the workings; `.json` keeps everything.

A dashboard and a narrative are saved with `.save("sales.html")`, or as they are made with `file="sales.html"`.
`page.html()` gives the page as text.

What goes in a file:

| File | Words | Numbers | Query | Drafts, requests and review notes |
| --- | --- | --- | --- | --- |
| Picture (`.png`, `.svg`) | the latest | what is drawn | no | no |
| Chart saved as `.html` | the latest | the rows it draws | no | no |
| Dashboard as `.html` | the latest | what the cards show | no | no |
| Card as `.html` | the latest | the result | yes | no |
| Narrative with `workings=True`, as `.html` | the latest | what the text says, and row counts | yes | no |
| Narrative with `workings=True` and `show_sources=True`, as `.html` | the latest | what the text says, and up to 50 rows of each result a number was traced to | yes | no |
| Narrative as `.html` | the latest | what the text says | no | no |
| Chart as `.json` | the latest | the result, and the documentation of its columns | no | no |
| Card as `.json` | all | the result | yes | yes: keep it to yourself |

Every file is written all or nothing: the new page is written beside the old one and swapped in when it is complete, so a
run that fails half way leaves the page that was there, whole.

When Arrawi cannot do something it raises an `ArrawiProblem`: one plain sentence. In a notebook only the sentence shows.
`arrawi.problem.SHORT = False` brings back the full report with the lines of code.

## Prompt

`card.redraw(prompt=...)` asks a model to fill a fixed form whose only allowed values are Arrawi's chart names and the card's own
columns. Code checks the reply as if it were typed, sends a bad reply back once, and otherwise says no in a plain sentence.
Set the model with `arrawi.use(model="claude-haiku-5-5", key="ANTHROPIC_API_KEY")` (key is the name of the environment variable).
Every model call, here and in `ask`, goes through `arrawi/model.py`. Adding a provider is one function there.
The tests use recorded sample replies, not live model output (`tests/recorded_replies.json`, `tests/recorded_ask_replies.json`).
Replies are found by the step and the question, not by the wording of the instructions, so prompts can be improved freely.
A request redraw cannot meet is answered in a sentence that names what to use instead (`reword` for the title and words,
`requery` for other rows, `size=` for the size, the style file for fonts and sizes). A request that leaves the chart as it was says
"nothing changed" instead of handing the same chart back.

## Tests and gallery

```
pip install -e ".[test]"
pytest tests                          # no key, no network, no browser; a few minutes
python examples/try_arrawi.py --recorded   # the whole walk-through on recorded sample replies
python gallery/build_gallery.py --png # every view in English and Arabic, on simulated numbers
```

To add a chart, a model provider, a word list or a check, see [CONTRIBUTING.md](CONTRIBUTING.md). What changed in each
version is in [CHANGELOG.md](CHANGELOG.md).

The font, IBM Plex Sans Arabic, is bundled under the SIL Open Font License (`arrawi/charts/fonts/OFL.txt`).
