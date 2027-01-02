# What changed

The newest version is first. A version ending in `.dev0` is a working copy and is not released.

## 0.1.5 (not yet released)

Changed: you may need to do something
- **A page is saved only when you say so.** `arrawi.Dashboard(...)` and `arrawi.Narrative(...)` no longer write a file by
  themselves. Give `file="page.html"`, or call `.save("page.html")`. `narrative.reword()` no longer saves over the file of the
  narrative it started from.
- **A narrative is words only.** `charts=True` is refused with a sentence that says what to do: put the cards on a dashboard,
  with the story as `arrawi.TextCard(story.body)`. The chart settings of a narrative do nothing.
- `card.review(workings=...)` is gone: the setting no longer did anything. Use `card.review()`, or `card.review(say=True)` to print.
- With `stats=False`, a model is no longer sent the kinds Arrawi guessed ("a year", "an identifier"). They came with the
  documentation in 0.1.4, so prompts differ between the two versions.
- `requery` on a card saved by 0.1.4 or earlier that does not say whether you allowed the documentation leaves it out, and says so.
- `documentation=` and `stats=` on `ask` take only `True` or `False`. The text `"False"` counted as true.

Added
- `narrative.edit(...)`: change the words by hand before you save. The items (`cards=[...]`), the whole text (`body=`), the
  title or the subtitle. No model is called.
- A map finds about 7,300 cities by name, in English and Arabic. A result with a column of countries and a column of cities is
  now drawn as cities; `y="country"` shades the countries as before.
- A column your documentation says is "in thousands of AED" (or in millions or billions, in English or Arabic, or by its name:
  `revenue_millions`) is shown in full everywhere: 212,400 is 212.4 million AED in the words, charts, tables and maps. The check on
  the numbers reads it too. `card.result` still holds the table's own numbers. Before, a card could say "212,400 thousand AED",
  flag the right amount, and pass one that was 1,000 times too small. When the scale of a worked out number cannot be followed,
  a line says "Review the scale" (`scale_unread`). The same line comes when a description mentions thousands in a way Arrawi cannot
  read, and when a query compares such a column with a limit written in full.
- A count written as money ("AED 212,000" for 212,000 tickets) gets a review line, and a table writes the currency on amounts only.
- Cities and countries in an Arabic answer are written in Arabic when Arrawi's lists have them. A word written in two alphabets gets a review line.
- The bubbles on a map are larger, and each city shows its number where there is room.
- `lang="Arabic"` and `lang="English"` work on pages, as `"ar"` and `"en"` do.
- `help(table.ask)` lists every setting.
- The README starts with a lesson that runs as written, a table of what each step changes, and what is sent to the model.

Fixed
- Another chart type keeps the columns the chart was about. A chart of revenue could turn into a chart of sales while the words
  still spoke of revenue. When you choose another number yourself, a review line says so (`chart_measure`).
- The first chart of a result with several numbers shows the one the query puts in order, or the money when the words are about
  money. It could draw the number of flats and label it AED.
- `redraw(x="sales")` on a map says when the result has no such column. It gave the same map back.
- A title that is a name ("Arrawi") no longer stops a translation.
- `card.requery` uses the documentation the table has now. Documentation added after the first question was ignored.
- Earlier drafts, requests to the model and review notes are no longer in a narrative's page or a card saved as `.html`.
- With `documentation=False`, hidden documentation no longer changes whether a model is asked again or what it is told then.
- `redraw(chart_type="map", x="sales", y="city")` draws sales. It could draw another number. Two numbers that contradict each
  other are refused, and so is `y=` on a histogram.
- A card remembers which number its words are about, so the review line also comes after a table or a scatter in between.
- A map made from a bar chart stays at the level of the bars (cities or countries), and a heatmap made from grouped bars keeps both groups.
- A chart taken from a reworded narrative shows the new words. It could bring back the old ones.
- A translation must keep every number you typed, or it is refused. An opening may not put one card's amount in another card's currency.
- When a card leaves a narrative, or changes, sentences that relied on it get a review line.
- A card's currency is fixed when its result is made; new documentation counts from the next `requery`.
- Totals of a result of more than 10,000 rows were wrong when two columns had names that differ only in capitals.
- An apostrophe in a query (`'O'Brien'`) gets a second try, or a failed card with the reason, instead of an error.
- A map no longer takes "N/A" in a column of countries for Namibia. `NA` is Namibia only where the other cells are two-letter codes too.
- `other=True` goes by what the query does, not by the column's name: a total named `total_price` is added up, and a median named `size`
  is refused. A pie adds its small slices together by the same rule.
- A DataFrame straight from `groupby`, `to_period` or `pd.cut` loads: the names in the index become a column, a month its first day,
  a band its text. A column Arrawi cannot read is named in one sentence.
- A note says when a column of numbers is read as text because of a few cells, such as "N/A" or "(500)".
- `table.summary()` counts the different values of every column exactly. For numbers and dates it was an estimate.
- A result with one row for each month, written 1 to 12, is drawn as columns from January to December, not as a scatter.
- A saved card with a damaged part is refused with that part named, and a histogram of numbers too close together with a sentence.
- A rate is never added into an "Other" bar, also when the grouped query went through a filter first, or when it is one column over
  another (`orders / visits`), whatever the column is called.
- A currency in the words must belong to a column the query used, and a number must be in the currency of its own column. In a narrative,
  a number in the title is no leave to give it another currency, and "the price in GBP was 70" is read as GBP 70.
- The line "Review the chart" stays until the new words tell of the number the chart shows, and while they give a figure of the earlier one.
- A currency that only a filter names (`WHERE budget > 10`) does not pass for the currency of the amount shown, and a narrative's opening
  and closing are checked against each amount's own column.
- A number you typed is kept through every translation, not only the first, and through a style edit of the translated text.
- On a map of cities with numbers below zero, a dot's size shows how far the number is from zero, and its colour shows the side: one
  colour below zero, another above. Shaded countries use the same two colours, paler nearer zero. A map that shades countries because none of its cities is found says so.
- A pie of averages, rates or counts of different things is refused, with a bar chart suggested: they are not parts of a whole. What the
  query does decides, not the name. Percentages that do not come to 100% together are not a whole either.
- A long result whose kept rows are all empty in a number column still gets its totals from every row.
- A currency changed by hand in a card's words is checked again.
- A file that cannot be written (no permission, a full disk, a name that is too long) is said in one sentence.
- A page's title may be a number, such as `title=2026`.
- `narrative.text` no longer shows the `**` and `==` marks of a card reworded by hand.

## 0.1.4 (17 December 2026)

Added
- With `stats` on, a model is told every different value of a column of categories, each with its count, up to
  `Table(..., max_unique_values=200)` different values a column (before: the 10 most common). A column with more gets its 5
  most common; 0 lists none in full.
- What one row of a table stands for is yours to say: the documentation entry named `(table)`, such as
  "Each row is one sale (sale_id)". Arrawi checks the columns in brackets against the data and tells you when they are
  not different on every row (`table.each_row`). `draft_documentation` proposes the line. Arrawi no longer works out a
  meaning itself from columns that happen to be different on every row; without the line a model is sent only facts
  (empty rows, exact copies, how many different values a column has).
- `arrawi.Narrative(...)` is words only by default; `charts=True` shows the cards in full, `show_sources=True` the dotted
  lines under traced numbers, and `narrative.text` gives the plain text. `narrative.reword()` smooths the cards into one text.
- Numbers in a card's text are tied to the cells of the result they match (the dotted lines).
- One record of what each column holds (`table.kinds`): year, percentage, identifier, latitude, longitude, country, city.
- `chart_type="map"`: dots from a longitude and a latitude, or countries shaded by a number.
- `Table(terms=...)`: your own terms and their Arabic. All word lists are in `arrawi/words.yaml`.
- `table.use(model=...)` and `table.ask(..., model=...)`: a model for one table or one ask. `narrative.reword(model=...)`.
- `table.close()` and `with arrawi.Table(...) as table:`.
- A result of more than 10,000 rows: totals and averages come from every row, and the rows drawn are picked at random,
  the same way each time.
- Each line of `card.checks` carries a short code (`check.code`).
- `Dashboard(..., show_sources=False)` leaves out the dotted lines under traced numbers.
- A note "Review before sharing" is printed every time a card, a chart, a dashboard or a narrative is saved while a
  card on it has numbers to look at. `card.review()`, `dashboard.review()` and `narrative.review()` give the same note.
- A number card, an axis and a label of a percentage show the % sign, on the scale the file writes (0.4% is drawn as
  0.40%, whether the result holds 0.4 or 0.004).
- Each number of a result carries what it is (`card.kinds`): a count, an amount in a currency, a percentage, a change in
  percentage points, or a plain number. It is worked out once from what the query does, kept with the card, and read by
  the check on the words, the number card, the axes, the labels, the result table and the writer alike.
- A change in percentage points (one rate taken from another) is drawn as "0.3 pp", and a text that gives it as "0.3%"
  gets a review line (`percentage_points`).
- A chart changed to show another number (`redraw(y=...)`) takes that number's unit; none is carried over. A unit you
  set yourself with `redraw(unit=...)` stays.
- One count over another is a share only when the query shows it counts some of the same rows (a `FILTER`, or leaving
  out empty values). Orders per store stays a plain number, whatever its size.
- A query Arrawi cannot follow reads the same under any name: a name such as `rate` confirms no percentage, and a hint
  in the query (times 100, a small division) leaves the column "unread", confirmed on neither scale.
- A change in percentage points is checked on the scale the picture draws, and stays a change through its average and
  its weighted mean.
- The averaging note counts the rows the calculation takes (its `WHERE`, its `FILTER`), not the whole table.
- A chart saved to its own `.json` keeps the review lines of the words it shows.
- A card saved by an earlier copy gets its % sign when loaded; a 0.1.3 file gets it when loaded with the data it was made from.
- Documentation that says a percentage is "stored as a fraction" is believed.
- A table writes each column with its own unit: a rate with its %, an amount with the currency its file writes, a
  count with neither.

Changed
- A count added to itself is neither a count nor a share, however it is written.
- The writer is asked at most three times. A card is never given out in the wrong language or with no text, whichever
  came first, and `card.reword(text=...)` completes a card whose model words failed.
- `narrative.reword()` checks a change in percentage points as the card does, and writes its unit in the narrative's language.
- A % the model proposes never goes on a change in percentage points. One rate over itself (one group's over another's)
  is read on one scale whatever the column's own scale.
- Every line of `card.checks` carries a code, the notes about a chart (`chart`) and about changed data (`data`) included.
- The middle value in `table.summary()` and in what the model is told about the table is the exact median, the same as
  `MEDIAN(column)` in a query and the same on every load. It was an estimate that could differ from one load to the next.
  A large number keeps its fraction there (48,250.5, not 48,250), and a column with no values has no lowest, middle
  or highest instead of the word "none".
- A share is read as a share however the query counts its part: `SUM(CASE WHEN ... THEN 1 ELSE 0 END)`, `SUM(IF(...))`,
  `COUNT(CASE WHEN ... THEN 1 END)` and `AVG(CASE WHEN ... THEN 1 ELSE 0 END)` over the rows, as `COUNT(*) FILTER` already was.
  A right "75.2%" is no longer asked to be reviewed, and the number card shows its % sign.
- A card always answers in its text: a reply with a title and no text is asked for again, and after three tries the
  card says why it has no answer instead of being given out empty.
- The model is told more plainly that a country column alone is enough for a map, to keep the columns that name or
  group the places, and never to name a place from its longitude and latitude.
- The number check accepts more of what is right (the first rows together, the rest, a share of the rows) and less of what
  is wrong: a percentage is read from what the query does to it, a currency the data does not name is refused, long whole
  numbers are compared digit for digit.
- A saved card keeps what its result means (percentages, currencies, and what the table said about the result) and is
  reworded and checked the same with its table, another table, a closed table or none.
- An average spelled out as a total over its own count (`SUM(rate) / COUNT(rate)`) is read like `AVG(rate)`. A total of
  percentages over every row (`SUM(rate) / COUNT(*)`) stays a percentage; when the column has empty values the card says
  how the average was taken (`averaging_rule`). When Arrawi cannot tell how a result column holds a percentage, the card
  asks you to review its format (`percent_unread`), whatever the column is called.
- The lines about numbers start with "Review" and say what to look at: a number that could not be matched, or what
  the text says beside the calculated value. The grey line under a card in the notebook says the same sentences.
- A share the query works out (a count over a count, a total over a total of the same column) is drawn as the
  percentage the words give: 0.75 as 75%. A speed (km over hours) or a temperature over 100 is not a percentage, in the
  words or in the picture, whatever the column is called. A count never gets a % sign or a currency.
- With `stats=False`, a query that fails is described to the model without any value from the table.
- Word limits are a target for the writer; a long title never blocks an answer or a translation.
- Every file is written all or nothing.
- A map draws at most `most_points` dots (1,000), like a scatter.
- A broken saved file is refused in one plain sentence that names the part.
- A column of identifiers or codes that the query takes from the table as it is, is never given as where a number
  in the words comes from. A number nothing in the result accounts for, and that is the count of rows of the table or
  of a long result before it was cut for drawing, is said to be that count.
- The years of a column of years count as years the data covers, when the query did not use that column and the number
  is written as a year (2018, not 2,018).
- A title that says "fell 6.7%" over a text that says "a change of -6.7%" is the same number said twice.
- The writer keeps the name of a place, a person, a branch or a company in the letters the result writes it in.
- A year in the words is let through only when it is a year of the rows the query takes (one plain query from the
  table) and is said as a date ("in 2018", "in March 2018", "2017 to 2019"), exactly: "in 2020" is never 2019 said loosely. "2018 units" and "AED 2018" are checked as quantities, and
  a narrative may not use a card's year as another number.
- An identifier is never measured from: no total, difference or growth of its values accounts for a number, also for a
  column the documentation calls an identifier and for a column the query gives another name. A column that is an
  identifier by its name alone is kept out of the check only when it is different on every row.
- The note under a number says "the number of rows" only for a count of rows: of the whole result (also a long result
  of text only), and of the table only when nothing else accounts for the number. For a result of more than 10,000
  rows, a sum of the rows kept is not accepted as a total.
- Documentation that is not sent to the model (`documentation=False`) no longer changes what the model is told.
- `requery` that fails keeps no row counts and no query of the earlier card (`card.log` still holds the whole history).
- A narrative keeps the digits of an identifier or a year that the query gave another name, takes a minus sign for a
  fall, and holds its opening and closing to the percentage-points rule.
- A long whole number beside a decimal keeps every digit in a table; `top=` keeps the highest values; the summary
  counts a repeated value once; a name in the last rows of a result may be said in its own letters.
- A number written as a year is written (2020) is never a rounded value of a column of years or dates, in any wording
  and whatever the query (a LIMIT, `SELECT *`, `WITH`): "in 2020" and "by 2020" are not 2019 said loosely. A total of
  the other columns may still be 2000, except where the years of the rows are known and it is said as a date. "In late 2018", "in the first quarter of 2018", "حتى 2019" and "الربع الأول من
  2018" are read as dates.
- An identifier is a key when the query's own `GROUP BY` names it, also beside another column (customer by region),
  or when it is different on every row of a result whose rows come from a grouped query (also a `WITH`, a query in
  `FROM`, a side of a `JOIN`). A `GROUP BY` inside a filter says nothing about the result's rows. Two columns given
  one name are told apart whatever else the query counts.
- Of an identifier in a result of more than 10,000 rows the writer is given only how many there are, the lowest and the
  highest, and the words may say those two.
- The rows kept of a result of more than 10,000 rows are not a count of the data: the writer is not given that number,
  and the words may say it only where the card also says how many rows there are ("10,000 of the 25,000 rows"). A
  result too long to count says "25,000 rows or more" and gives no count.
- The digits of a code kept as text (a text column named as an identifier: id, code, ref) and an identifier of 2^53 or
  more are said digit for digit, never rounded. Any other number kept as text ("1,204 units", a label the query
  builds) is a number like any other.
- An ask made with `documentation=False`: the model is asked to write again only for what it was sent, and the check
  lines you read and the notes under the numbers use everything the table knows.
- Two queries that give the same rows are read the same way. A column keeps what it is (an identifier, a year, the
  column a query groups by) through a WITH or a query in FROM, under another name, and through a CAST; a grouped
  query that only filters the rows makes no identifier of a measure; the year of a date (`YEAR(day)`,
  `EXTRACT(YEAR FROM day)`) and the latest year (`MAX(year)`) are years, so "In 2020" is not matched to 2019.
  The same holds through a `UNION`, for `SELECT DISTINCT` of one column (it is `GROUP BY` that column), and beside
  a join that repeats no row. A query is read once for all its columns, so a wide result is quicker.
- Documentation is never cut short: a column's documentation and the line about what one row is reach the model in
  full, however long (they were cut at 400 characters).
- The step that writes the words gets a column's notes and any other field of its documentation, as the step that
  writes the query does; a field of your own is sent under its own name (`source: the register`).
- The step that writes the words is told what a column means by the column of the table it comes from, never by
  the name the query gives it: `status AS region` gets what the documentation says of `status`, shown as "region
  (the column status of the table)"; `COUNT(*) AS status` is a count and gets nothing. A total or an average of
  one column (`SUM(fee) AS total`) gets that column's documentation, marked "worked out from the column fee".
- `SELECT *` on the sides of a `UNION` is read like the same columns written out.
- A year in the table's summary is written as a year (2018, not 2,018).

For developers
- Tests run on every push: Python 3.10 to 3.13, the lowest library versions, and the built package installed alone.
- `CONTRIBUTING.md`, this file, and a rule for saved files.

## 0.1.3 (11 December 2026)

- A chart named in the question is drawn. Short whole-number codes are drawn as columns. "Top 10" shows all 10.
- The number check accepts a share of the table's rows. Over-long text is trimmed by whole sentences.
- No highlight unless asked for.

## 0.1.2 (10 December 2026)

- First version run against a live model. Fixes the form the model is asked to fill, which 0.1.1 sent in a shape the
  service refused.
- A failed ask still gives back a card. `table.ask("question", sql=...)` takes your own query.
- Dates on two levels (days, with the month once under them); a period with no row keeps an empty slot.

## 0.1.1 (10 December 2026)

- First public version. Its first model call is refused by the service; use 0.1.2 or later.
