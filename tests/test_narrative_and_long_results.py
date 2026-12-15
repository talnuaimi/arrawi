"""Faults found by asking, narrating and rewording on 18 datasets: two years compared, years under another name,
a result too long to keep, right numbers the check refused, and reworded narratives that left a finding to a title
the page does not show or kept a title in the old language. The model step is a stand-in, so these need no key."""
import os
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402
from arrawi import kinds, number_sources, steps  # noqa: E402
from arrawi.charts import draw  # noqa: E402
from arrawi.checks import unsourced_numbers  # noqa: E402
from arrawi.model import ArrawiProblem  # noqa: E402


def fixed(analyst=None, writer=None, narrator=None):
    replies = {"analyst": analyst, "writer": writer, "narrator": narrator}
    seen = []

    def reply(system, message, form, step="?"):
        seen.append((step, system, message))
        answer = replies[step]
        return answer.pop(0) if isinstance(answer, list) else answer
    reply.seen = seen
    return reply


def plan(sql, task):
    return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": ["x"], "sql": sql, "task": task, "chart": ""}


@pytest.fixture(autouse=True)
def default_model():
    yield
    arrawi.use(model="claude-haiku-5-5")


def test_two_years_under_another_name_are_compared_not_counted():
    frame = pd.DataFrame({"country": list("abcdef"), "year": [1955] * 3 + [2005] * 3, "life": [50, 60, 66, 70, 74, 78]})
    table = arrawi.Table(frame, name="health")
    arrawi.use(model=fixed(plan("SELECT year AS time, AVG(life) AS avg_life FROM health WHERE year IN (1955, 2005) GROUP BY year ORDER BY year", "nt.change"),
                           {"title": "Life expectancy rose", "subtitle": "Average, 1955 and 2005", "text": "It rose from 58.7 in 1955 to 74 in 2005.", "unit": ""}))
    card = table.ask("How did average life expectancy change from 1955 to 2005?")
    assert card.chart.plan.chart_type == "line" and card.chart.plan.x == "time"
    assert not any("did not fit" in check for check in card.checks)
    assert card.chart.plan.notes == []                                   # no "gaps": no year between the two is missing


def test_values_every_five_years_are_one_unbroken_line():
    every_five = pd.DataFrame({"year": list(range(1950, 2010, 5)), "life": [50 + i for i in range(12)]})
    assert draw(every_five, task="nt.change").plan.notes == []
    one_missing = pd.DataFrame({"year": [2000, 2001, 2003], "life": [50, 60, 70]})
    assert any("Gaps" in note for note in draw(one_missing, task="nt.change").plan.notes)


def test_a_number_that_is_not_about_time_is_not_taken_for_years():
    frame = pd.DataFrame({"weight": [1950, 2010, 2075], "price": [3, 4, 5]})
    assert draw(frame, task="nn.relate").plan.chart_type == "scatter"


def test_a_year_under_another_name_gets_no_comma():
    """The table's record says year is a year; the query calls it time; the record follows it into the words,
    the result table and the chart. Nothing is read from the place of the column or from the wording."""
    frame = pd.DataFrame({"year": [1955, 1980, 2005] * 2, "country": ["A"] * 3 + ["B"] * 3, "fertility": [4.9, 3.1, 2.4, 5.5, 4.0, 3.3]})
    table = arrawi.Table(frame, name="world")
    assert table.kinds["year"] == ("year", "guess")
    sql = "SELECT fertility AS avg, year AS time FROM world WHERE country = 'A' AND year IN (1955, 2005) ORDER BY year"
    for words, lang in (("نسبة الانخفاض بين عام 1955 وعام 2005 واضحة.", "ar"), ("From 4.9 in 1955 to the 2005 figure of 2.4.", "en")):
        arrawi.use(model=fixed(plan(sql, "nt.change"), {"title": "T", "subtitle": "S", "text": words}))
        card = table.ask("How did fertility change?", answer_in=lang)
        assert kinds.of_result(card) == {"time": "year"}
        assert card.text == words
        cells = number_sources.result_table(card, "k")
        assert ">1955<" in cells and ">2005<" in cells and "1,955" not in cells
        assert card.chart.kinds["time"] == "T"
    counts = pd.DataFrame({"area": ["A", "B"], "sales": [1955, 2005]})
    assert steps._with_separators("A had 1955 sales", counts) == "A had 1,955 sales"


def test_what_each_column_holds_is_recorded_once_and_documentation_wins():
    frame = pd.DataFrame({"sale_year": [2019, 2020, 2021], "licence_no": [10234, 10235, 10236], "lat": [25.2, 25.3, 24.4],
                          "lng": [55.3, 55.4, 54.4], "Country": ["UAE", "UAE", "Oman"], "city": ["Dubai", "Sharjah", "Muscat"],
                          "growth_rate": [1.5, 2.5, 3.5], "weight": [1950, 2010, 2075], "longitude_score": [500.0, 900.0, 1200.0],
                          "model_year": [3, 4, 5]})
    table = arrawi.Table(frame, name="places")
    assert {c: k for c, (k, _) in table.kinds.items()} == {
        "sale_year": "year", "licence_no": "identifier", "lat": "latitude", "lng": "longitude", "Country": "country",
        "city": "city", "growth_rate": "percentage"}          # weight is no year; 900 is no longitude; 3 is no year
    assert all(source == "guess" for _, source in table.kinds.values())
    summary = table.summary().set_index("column")["read as"]
    assert summary["sale_year"] == "year (a guess from the name and values)" and pd.isna(summary["weight"])
    assert "- sale_year (number, a year)" in table.describe() and "- lat (number, a latitude)" in table.describe()
    table.document({"sale_year": {"dataType": "number"}, "weight": {"dataType": "year"}, "growth_rate": "Growth on the year before"})
    assert "sale_year" not in table.kinds and table.kinds["weight"] == ("year", "documentation")
    assert table.kinds["growth_rate"] == ("percentage", "guess")
    assert table.summary().set_index("column")["read as"]["weight"] == "year (from your documentation)"


def test_a_year_or_an_identifier_in_the_result_table_is_written_as_a_name():
    frame = pd.DataFrame({"year": [1955, 2005], "licence_no": [1023400, 1023500], "sales": [1955, 2005]})
    table = arrawi.Table(frame, name="t")
    arrawi.use(model=fixed(plan("SELECT year, licence_no, sales FROM t ORDER BY year", "nt.change"),
                           {"title": "T", "subtitle": "S", "text": "Sales rose from 1,955 to 2,005."}))
    cells = number_sources.result_table(table.ask("How did sales change?"), "k")
    assert ">1955<" in cells and ">1023400<" in cells and ">1,955<" in cells and ">2,005<" in cells


def test_a_long_result_keeps_rows_from_the_first_to_the_last():
    big = pd.DataFrame({"carat": [i / 10000 for i in range(30000)], "price": [i * i for i in range(30000)]})
    table = arrawi.Table(big, name="stones")
    model = fixed(plan("SELECT carat AS x, price AS y FROM stones ORDER BY carat", "nn.relate"),
                  {"title": "Price rises with weight", "subtitle": "Carat and price", "text": "Price rises with weight.", "unit": ""})
    arrawi.use(model=model)
    card = table.ask("How does price change as carat weight increases?")
    assert 9999 <= len(card.result) <= 10000
    assert card.result["x"].max() == 2.9999 and card.result["x"].min() == 0        # the first and the last row are always kept
    assert card.result["x"].is_monotonic_increasing
    assert card.facts["rows_before_cut"] == 30000 and card.facts["rows_kept"] == len(card.result)
    assert any("picked at random" in check for check in card.checks)
    sent = [message for step, _, message in model.seen if step == "writer"][0]
    assert "of them, picked at random" in sent and "Summary of all 30,000 rows of the whole result" in sent
    assert card.facts["whole_result"]["y"]["total"] == sum(i * i for i in range(30000))   # from every row, not the kept ones


def test_a_long_result_loses_no_group_and_gives_the_same_rows_every_time():
    from arrawi import guard
    frame = pd.DataFrame({"id": range(20000), "grp": ["A", "B"] * 10000, "m": [0, 100] * 10000})
    table = arrawi.Table(frame, name="data")
    kept, warnings, facts = guard.run("SELECT id, grp, m FROM data ORDER BY id", table)
    counts = kept["grp"].value_counts()
    assert 4700 < counts["A"] < 5300 and 4700 < counts["B"] < 5300        # rows that alternate: both groups, about half each
    assert facts["whole_result"]["m"]["average"] == 50 and facts["whole_result"]["m"]["count"] == 20000
    again, _, _ = guard.run("SELECT id, grp, m FROM data ORDER BY id", table)
    assert kept.equals(again)
    arrawi.use(model=fixed(writer={"title": "T", "subtitle": "S", "text": "The 20,000 rows add up to 1,000,000, 50 on average.", "unit": ""}))
    assert not [c for c in table.ask("q?", sql="SELECT id, grp, m FROM data ORDER BY id").checks if getattr(c, "code", None) == "numbers"]


def test_two_shares_added_and_rows_left_out_are_found():
    shares = pd.DataFrame({"size": ["1", "2", "3"], "share": [26.09359, 19.92546, 53.98095]})
    table = arrawi.Table(shares, name="homes")
    arrawi.use(model=fixed(writer={"title": "Size 3 is the largest group", "subtitle": "Share of households by size",
                                   "text": "Size 1 holds about 26.1% and size 2 about 19.9%, together about 46.0%.", "unit": "{}%"}))
    card = table.ask("How are households spread?", sql="SELECT size, share FROM homes ORDER BY share DESC")
    assert not any("not found" in check for check in card.checks)
    arrawi.use(model=fixed(writer={"title": "Size 3 is the largest group", "subtitle": "Share of households by size",
                                   "text": "Size 1 and size 2 together hold about 51.0%.", "unit": "{}%"}))
    wrong = table.ask("How are households spread?", sql="SELECT size, share FROM homes ORDER BY share DESC")
    assert any("51.0%" in check for check in wrong.checks)

    counted = pd.DataFrame({"year": [2017, 2018], "books": [996, 438]})
    assert unsourced_numbers("The 102 books with no plain year are not counted.", counted, totals=[10000, 9898]) == []
    assert unsourced_numbers("The 103 books with no plain year are not counted.", counted, totals=[10000, 9898]) == ["103"]


def _story():
    small = pd.DataFrame({"city": ["A", "B"], "sales": [10, 20]})
    table = arrawi.Table(small, name="shops")
    arrawi.use(model=fixed(plan("SELECT city, sales FROM shops ORDER BY sales DESC", "cn.rank"),
                           {"title": "B sold the most, 20", "subtitle": "Sales by city", "text": "B sold 20 and A sold 10.", "unit": ""}))
    card = table.ask("Which city sold the most?")
    return arrawi.Narrative(title="Sales by city in 2025", subtitle="Two cities compared", cards=[card], file=None)


ARABIC_ITEM = {"title": "المدينة B الأعلى مبيعا، 20", "subtitle": "المبيعات حسب المدينة", "text": "باعت المدينة B 20 وباعت المدينة A 10."}


def test_a_translated_narrative_must_translate_its_title_and_subtitle():
    story = _story()
    left = {"title": "Sales by city in 2025", "subtitle": "Two cities compared", "opening": "", "closing": "", "items": [ARABIC_ITEM]}
    done = {**left, "title": "المبيعات حسب المدينة في 2025", "subtitle": "مقارنة بين مدينتين"}
    model = fixed(narrator=[left, done])
    arrawi.use(model=model)
    arabic = story.reword(answer_in="ar", file=None)
    assert arabic.title == "المبيعات حسب المدينة في 2025" and arabic.subtitle == "مقارنة بين مدينتين"
    assert "must be given in Modern Standard Arabic" in model.seen[-1][2]
    arrawi.use(model=fixed(narrator=left))
    with pytest.raises(ArrawiProblem, match="Nothing was changed"):
        story.reword(answer_in="ar", file=None)


def test_a_reworded_text_may_not_leave_its_number_to_a_title_nobody_sees():
    story = _story()
    leaning = {"title": "", "subtitle": "", "opening": "", "closing": "",
               "items": [{"title": "B sold the most, 20", "subtitle": "Sales by city", "text": "That is more than A, which sold 10."}]}
    standing = {**leaning, "items": [{"title": "B sold the most, 20", "subtitle": "Sales by city", "text": "B sold the most, 20, and A sold 10."}]}
    model = fixed(narrator=[leaning, standing])
    arrawi.use(model=model)
    smooth = story.reword(file=None)
    assert "B sold the most, 20, and A sold 10." in smooth.text and smooth.changes[-1]["checks"] == []
    assert "the page does not show titles" in model.seen[-1][2]

    arrawi.use(model=fixed(narrator=leaning))                             # twice the same: the card keeps its own words
    kept = story.reword(file=None)
    assert "B sold 20 and A sold 10." in kept.text
    assert any("kept its own words" in check for check in kept.changes[-1]["checks"])

    with_charts = arrawi.Narrative(title="Sales by city", cards=list(story.cards), file=None, charts=True)
    arrawi.use(model=fixed(narrator=leaning))                             # titles are shown there, so the text may lean on them
    assert with_charts.reword(file=None).changes[-1]["checks"] == []


def test_the_opening_may_repeat_the_year_in_the_narratives_title():
    story = _story()
    reply = {"title": "", "subtitle": "", "opening": "In 2025, B sold the most.", "closing": "",
             "items": [{"title": "B sold the most, 20", "subtitle": "Sales by city", "text": "B sold 20 and A sold 10."}]}
    arrawi.use(model=fixed(narrator=reply))
    smooth = story.reword(file=None)
    assert smooth.text.count("In 2025, B sold the most.") == 1 and smooth.changes[-1]["checks"] == []


def test_show_sources_marks_the_numbers_on_the_page_of_words():
    story = _story()
    assert "class='ar-n " not in story.html()                             # the default page is plain words
    marked = arrawi.Narrative(title="Sales by city", cards=list(story.cards), file=None, show_sources=True)
    page = marked.html()
    assert page.count("class='ar-n ") == 2 and "<h2>" not in page and "ar-figure" not in page
    assert marked.text == arrawi.Narrative(title="Sales by city", cards=list(story.cards), file=None).text
    full = arrawi.Narrative(title="Sales by city", cards=list(story.cards), file=None, charts=True, show_sources=False)
    assert "class='ar-n " not in full.html()
    with pytest.raises(ArrawiProblem, match="show_sources"):
        arrawi.Narrative(title="Sales by city", cards=list(story.cards), file=None, show_sources="yes")


def test_a_title_over_its_word_limit_never_blocks_a_translation():
    story = _story()
    long_title = "المدينة B هي الأعلى مبيعا بين المدينتين في هذه الفترة كلها بعدد 20"            # 13 words, most 12
    item = {**ARABIC_ITEM, "title": long_title}
    reply = {"title": "المبيعات حسب المدينة في 2025", "subtitle": "مقارنة بين مدينتين", "opening": "", "closing": "", "items": [item]}
    model = fixed(narrator=reply)
    arrawi.use(model=model)
    arabic = story.reword(answer_in="ar", file=None)
    assert arabic.lang == "ar" and arabic.cards[0].title == long_title
    assert len([step for step, _, _ in model.seen if step == "narrator"]) == 2      # a shorter title was asked for once
    assert any("Too many words: title has 13 words" in check and "Kept as written" in check for check in arabic.changes[-1]["checks"])

    wrong = {**reply, "items": [{**ARABIC_ITEM, "text": "باعت المدينة B 25 وباعت المدينة A 10."}]}
    arrawi.use(model=fixed(narrator=wrong))
    with pytest.raises(ArrawiProblem, match="Review 25: this value could not be matched") as problem:
        story.reword(answer_in="ar", file=None)
    assert "every number found" not in str(problem.value) and "nothing was changed" in str(problem.value)


# ---------------------------------------------------------------------------------------------------------------------
# Right text the checks refused in the live run of 14 December

def test_the_first_rows_together_and_the_rest_are_numbers_from_the_result():
    sizes = pd.DataFrame({"size": ["1", "2", "3", "4"], "households": [2133066, 1628841, 895289, 779047]})
    said = "The first two together hold 3,761,907 of 5,436,243 households, about 69%; the others hold 1,674,336, about 31%."
    assert unsourced_numbers(said, sizes) == []
    assert unsourced_numbers("Together they hold 3,761,908, about 72%.", sizes) == ["3,761,908", "72%"]     # one off is still wrong
    assert unsourced_numbers("Sizes 2 and 4 together hold 2,407,888.", sizes) == ["2,407,888"]             # not any two rows: the first rows

    shares = pd.DataFrame({"category": ["Other", "A", "B", "C"], "share": [0.7245, 0.0812, 0.0788, 0.1155]})
    assert unsourced_numbers("The three named areas hold about 27.5%, close to 28%.", shares) == []      # 100% less the first row
    assert unsourced_numbers("The three named areas hold about 30%.", shares) == ["30%"]

    groups = pd.DataFrame({"group": ["high", "low"], "share": [12.9, 87.1]})
    assert unsourced_numbers("That is 21 countries, 12.9%.", groups, totals=[163]) == []                 # a share of the rows, as a count
    assert unsourced_numbers("That is 25 countries.", groups, totals=[163]) == ["25"]
    assert unsourced_numbers("That is 21 countries.", groups) == ["21"]                                  # only of rows the writer was told of


def test_a_title_that_rounds_the_texts_number_does_not_lean_on_it():
    from arrawi.narrative_words import _leaning
    assert _leaning("Sales reached 13.24 billion", "Sales came to 13,243,845,628 across 9,311 sales.") == []
    assert _leaning("About 49% of households are non-Saudi", "About 49.2% of households are non-Saudi.") == []
    assert _leaning("Fifteen clubs, 15 on average", "The average was 15.4 arrivals.") == []
    assert _leaning("B sold the most, 20", "That is more than A, which sold 10.") == ["20"]
    assert _leaning("Sales in 2025", "B sold the most.") == []                                           # a year is not a finding


def test_a_true_year_added_to_a_translated_title_does_not_stop_the_translation():
    story = _story()
    reply = {"title": "المبيعات حسب المدينة في 2025", "subtitle": "مقارنة بين مدينتين عام 2025", "opening": "", "closing": "", "items": [ARABIC_ITEM]}
    arrawi.use(model=fixed(narrator=reply))
    arabic = story.reword(answer_in="ar", file=None)                     # 2025 is the narrative's own year, added to the subtitle
    assert arabic.subtitle == "مقارنة بين مدينتين عام 2025"
    arrawi.use(model=fixed(narrator={**reply, "subtitle": "مقارنة بين 7 مدن"}))    # 7 comes from nowhere
    with pytest.raises(ArrawiProblem, match="Nothing was changed"):
        story.reword(answer_in="ar", file=None)
    arrawi.use(model=fixed(narrator={**reply, "title": "المبيعات حسب المدينة"}))      # the title lost its year
    with pytest.raises(ArrawiProblem, match="Nothing was changed"):
        story.reword(answer_in="ar", file=None)


def test_a_number_not_checked_before_does_not_stop_a_translation_and_stays_marked():
    small = pd.DataFrame({"city": ["A", "B"], "sales": [10, 20]})
    table = arrawi.Table(small, name="shops")
    words = {"title": "B sold the most, 20", "subtitle": "Sales by city", "text": "B sold 20 and A sold 10, out of 77 shops.", "unit": ""}
    arrawi.use(model=fixed(plan("SELECT city, sales FROM shops ORDER BY sales DESC", "cn.rank"), [dict(words), dict(words)]))
    card = table.ask("Which city sold the most?")
    assert any("Review 77: this value could not be matched" in check for check in card.checks)
    story = arrawi.Narrative(title="Sales by city", cards=[card], file=None)
    item = {**ARABIC_ITEM, "text": "باعت المدينة B 20 وباعت المدينة A 10، من أصل 77 متجرا."}
    arrawi.use(model=fixed(narrator={"title": "المبيعات حسب المدينة", "subtitle": "", "opening": "", "closing": "", "items": [item]}))
    arabic = story.reword(answer_in="ar", file=None)
    assert arabic.lang == "ar" and "77" in arabic.cards[0].text
    assert any("Review 77: this value could not be matched" in check for check in arabic.cards[0].checks)       # still shown as not checked
    arrawi.use(model=fixed(narrator={"title": "", "subtitle": "", "opening": "", "closing": "",
                                     "items": [{**words, "text": "B sold 20, A sold 10, of 77 shops in all."}]}))
    smooth = story.reword(file=None)                                      # new words in the same language may not repeat it
    assert any("kept its own words" in check for check in smooth.changes[-1]["checks"])


# ---------------------------------------------------------------------------------------------------------------------
# Fixes that had no test of their own

def test_two_shares_added_are_marked_as_worked_out():
    shares = pd.DataFrame({"size": ["1", "2", "3"], "share": [26.1, 19.9, 54.0]})
    table = arrawi.Table(shares, name="homes")
    arrawi.use(model=fixed(writer={"title": "Size 3 is the largest group", "subtitle": "Share of households by size",
                                   "text": "Size 1 holds 26.1% and size 2 holds 19.9%, together 46.0%.", "unit": "{}%"}))
    card = table.ask("How are households spread?", sql="SELECT size, share FROM homes ORDER BY share")
    said = [source["say"] for source in number_sources.sources(card) if source["written"] == "46.0%"]
    assert said and "Worked out" in said[0] and "+" in said[0]


def test_a_query_never_reads_more_than_the_most_rows(monkeypatch):
    from arrawi import guard
    monkeypatch.setattr(guard, "MOST_READ", 2000)
    monkeypatch.setattr(guard, "MOST_ROWS", 100)
    table = arrawi.Table(pd.DataFrame({"n": range(5000)}), name="numbers")
    kept, _, facts = guard.run("SELECT n FROM numbers ORDER BY n", table, most_rows=100)
    assert len(kept) <= 100 and int(kept["n"].max()) < 2200 and facts["rows_read"] <= 2100
    assert facts["rows_before_cut"] == 5000                    # the figures still come from every row


def test_sources_and_workings_can_be_shown_together_on_the_page_of_words():
    story = _story()
    page = arrawi.Narrative(title="Sales by city", cards=list(story.cards), file=None, show_sources=True, workings=True).html()
    assert page.count("class='ar-n ") == 2 and page.count("<details") >= 2


def test_the_choosers_numbers_come_from_the_chart_rules_file(monkeypatch):
    from arrawi.charts import choose
    assert choose.limit("pie_parts") == 5 and choose.limit("line_periods") == 8
    six = pd.DataFrame({"part": list("abcdef"), "n": [1, 2, 3, 4, 5, 6]})
    assert draw(six, task="c.shares").plan.chart_type == "bar" and draw(six.head(5), task="c.shares").plan.chart_type == "pie"
    monkeypatch.setitem(choose.rules()["limits"], "pie_parts", 6)        # the number in the file is the one that decides
    assert draw(six, task="c.shares").plan.chart_type == "pie"


def test_a_map_is_asked_for_like_any_chart_and_follows_the_record_of_columns():
    places = pd.DataFrame({"community": ["a", "b", "c", "d"], "latitude": [25.1, 25.2, 24.4, 24.9], "longitude": [55.2, 55.3, 54.4, 55.0],
                           "spaces": [120, 40, 300, 75]})
    table = arrawi.Table(places, name="parking")
    assert table.kinds["latitude"] == ("latitude", "guess") and table.kinds["longitude"] == ("longitude", "guess")
    asked = {**plan("SELECT community, latitude AS north, longitude AS east, spaces FROM parking", "cn.rank"), "chart": "map"}
    model = fixed(asked, {"title": "Community c has the most spaces, 300", "subtitle": "Parking spaces by community", "text": "Community c has 300 spaces."})
    arrawi.use(model=model)
    card = table.ask("Show the parking spaces on a map")
    assert "asks for a map" in model.seen[0][1]                                    # the analyst is told what a map needs
    assert card.chart.plan.chart_type == "map" and (card.chart.plan.x, card.chart.plan.y) == ("east", "north")   # renamed, still found
    arrawi.use(model=fixed(plan("SELECT community, spaces FROM parking ORDER BY spaces DESC", "cn.rank"),
                           {"title": "Community c has the most spaces, 300", "subtitle": "Parking spaces by community", "text": "Community c has 300 spaces."}))
    bars = table.ask("Which community has the most spaces?")
    with pytest.raises(ArrawiProblem, match="longitude and a latitude"):
        bars.redraw(chart_type="map")
