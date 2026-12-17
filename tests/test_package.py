"""Tests for Table, ask, the guards, the number check, corrections, documentation and Dashboard.

They use recorded sample replies instead of a model, so they need no key and no network.
The data is a made-up sales table (simulated_sales.py), written to a CSV file for each test run. No real data.
"""
import json
import os
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import arrawi  # noqa: E402
from arrawi import guard  # noqa: E402
from arrawi.checks import language_of, unsourced_numbers  # noqa: E402
from arrawi.markup import inline  # noqa: E402
from recorded import Recorded  # noqa: E402
from simulated_sales import DOCUMENTATION as WORDS, sales  # noqa: E402
Q_TOP = "Which areas sold the most flats?"
Q_AR = "كم متوسط سعر الشقة على الخارطة مقارنة بالشقة الجاهزة؟"


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    folder = tmp_path_factory.mktemp("data")
    data, documentation = str(folder / "sales.csv"), str(folder / "sales_documentation.csv")
    sales().to_csv(data, index=False)
    pd.DataFrame({"column_name": list(WORDS), "description": list(WORDS.values()),
                  "dataType": ["numeric" if c in ("amount_aed", "property_size_sqm", "buyers") else "" for c in WORDS]}).to_csv(documentation, index=False)
    return data, documentation


@pytest.fixture(scope="module")
def table(files):
    return arrawi.Table(files[0], documentation=files[1])


@pytest.fixture(autouse=True)
def recorded():
    model = Recorded(os.path.join(HERE, "recorded_ask_replies.json"))
    arrawi.use(model=model)
    yield model
    arrawi.use(model="claude-haiku-5-5")


# ----------------------------------------------------------------------------------------------------------------------
# Table and documentation
# ----------------------------------------------------------------------------------------------------------------------
def test_table_loads_with_documentation(table):
    assert table.name == "sales" and table.rows == 2371 and len(table.columns) == 10
    assert table.documentation["amount_aed"]["dataType"] == "numeric"
    assert table.kind("amount_aed") == "number" and table.kind("area") == "text" and table.kind("transaction_date") == "date"


def test_describe_has_no_rows_but_has_summary(table):
    text = table.describe()
    assert "T-10005" not in text                            # a transaction number: rows are never sent
    assert "'Off-Plan' (1,408)" in text and "registered for the sale" in text
    bare = table.describe(documentation=False, stats=False)
    assert "registered for the sale" not in bare and "1,408" not in bare and "amount_aed (number)" in bare


def test_documentation_forms():
    columns = ["a", "b"]
    from_dict = arrawi.read_documentation({"a": "First", "b": {"description": "Second", "dataType": "number"}}, columns)
    assert from_dict["a"] == {"description": "First"} and from_dict["b"]["dataType"] == "number"
    frame = pd.DataFrame({"Column_Name": ["a"], "Description": ["First"], "data_type": ["text"], "notes": [""]})
    assert arrawi.read_documentation(frame) == {"a": {"description": "First", "dataType": "text"}}
    with pytest.raises(arrawi.ArrawiProblem, match="column_name"):
        arrawi.read_documentation(pd.DataFrame({"what": ["a"]}))


def test_table_from_dataframe_and_summary():
    frame = pd.DataFrame({"city": ["Dubai", "Sharjah", "Dubai"], "sales": [3, 4, 5]})
    small = arrawi.Table(frame, name="City Sales")
    assert small.name == "city_sales" and small.rows == 3
    summary = small.summary()
    assert list(summary["column"]) == ["city", "sales"] and summary.loc[1, "largest"] == 5


def test_draft_documentation_is_marked_as_draft(table, files, tmp_path, capsys):
    draft = arrawi.draft_documentation(table, file=str(tmp_path / "draft.csv"))
    assert list(draft["column_name"]) == ["(table)"] + table.columns
    assert draft.attrs["arrawi_draft"] and os.path.exists(tmp_path / "draft.csv")
    assert "please fill in" in draft.loc[draft["column_name"] == "area", "notes"].iloc[0]
    other = arrawi.Table(files[0], documentation=draft)
    assert other.documentation_status == "draft, not reviewed"
    assert "model's draft" in capsys.readouterr().out


# ----------------------------------------------------------------------------------------------------------------------
# Guards
# ----------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("sql, said", [
    ("SELECT * FROM read_csv('/etc/passwd')", "not the table"),
    ("SELECT 1; DROP TABLE sales", "one statement"),
    ("DROP TABLE sales", "must be a SELECT"),
    ("COPY sales TO 'out.csv'", "must be a SELECT"),
    ("SELECT count(*) FROM other_table", "only table"),
    ("SELECT getenv('HOME')", "does not allow"),
    ("SELECT * FROM duckdb_settings()", "not the table"),
    ("SELEC area FROM sales", "does not"),
])
def test_guard_stops(table, sql, said):
    with pytest.raises(guard.QueryProblem, match=said):
        guard.run(sql, table)


def test_guard_allows_with_and_warns_on_spelling(table):
    result, warnings, facts = guard.run("WITH f AS (SELECT * FROM sales WHERE property_sub_type = 'flat') SELECT COUNT(*) AS n FROM f", table)
    assert result["n"].iloc[0] == 0 and any("Did you mean 'Flat'" in w for w in warnings)
    result, warnings, facts = guard.run("SELECT area, COUNT(*) AS n FROM sales WHERE property_sub_type = 'Flat' GROUP BY area", table)
    assert facts == {"rows_in_table": 2371, "rows_in_result": 14, "result_cut": False, "rows_used": 2031} and not warnings


def test_guard_cannot_switch_file_access_back_on(table):
    with pytest.raises(Exception):
        table.connection.execute("SET enable_external_access = true")


def test_guard_row_limit(table):
    result, warnings, facts = guard.run("SELECT * FROM sales", table, most_rows=100)
    assert 50 < len(result) <= 100 and facts["result_cut"] and "picked at random" in warnings[0]


# ----------------------------------------------------------------------------------------------------------------------
# Language and numbers
# ----------------------------------------------------------------------------------------------------------------------
def test_language_of():
    assert language_of(Q_TOP) == "en" and language_of(Q_AR) == "ar"
    assert language_of("كم عدد المبيعات في area؟", ["area"]) == "ar"
    assert language_of("2026") is None


def test_number_check():
    result = pd.DataFrame({"area": ["A", "B", "C"], "sales": [2984, 2278, 1268]})
    assert unsourced_numbers("A sold 2,984, 706 more than B (31% more), 3 areas, about 3,000.", result) == []
    assert unsourced_numbers("A sold 3,100 flats.", result) == ["3,100"]
    assert unsourced_numbers("A sold ٢٬٩٨٤ شقة, 2.98 thousand, 46% of 6,530.", result) == []
    assert unsourced_numbers("A sold 2.98 million.", result) == ["2.98 million"]


def test_links_are_escaped_once():
    assert inline("[x](https://a.com/?a=1&b=2)") == "<a href='https://a.com/?a=1&amp;b=2'>x</a>"
    assert "<a" not in inline("[x](javascript:alert(1))")                   # only http and https links


def test_arabic_text_keeps_latin_and_signed_numbers_in_order():
    shown = inline("انخفض بنسبة -5% في Business Bay", "ar")
    assert "<bdi dir='ltr'>-5%</bdi>" in shown and "<bdi dir='ltr'>Business Bay</bdi>" in shown
    assert inline("<script>alert(1)</script> ==x==", "en") == "&lt;script&gt;alert(1)&lt;/script&gt; <mark class='ar-mark'>x</mark>"


# ----------------------------------------------------------------------------------------------------------------------
# ask
# ----------------------------------------------------------------------------------------------------------------------
def test_ask_gives_a_card_and_retries_a_wrong_number(table, recorded):
    card = table.ask(Q_TOP)
    assert card.status == "answered" and card.answer_in == "en"
    assert "420" in card.text and "450" not in card.text and not card.checks
    assert recorded.calls[f"writer|{Q_TOP}|en"] == 2                     # the first answer had a number not in the result
    assert card.chart.plan.chart_type == "bar" and card.chart.plan.highlight is None      # nothing highlighted unless asked
    assert card.facts["rows_used"] == 2031 and [r["step"] for r in card.log] == ["analyst", "writer", "writer"]
    assert "Rows used: 2,031" in card.facts_line() and "How this was worked out" in card._repr_html_()


def test_ask_in_arabic_answers_in_arabic(table):
    card = table.ask(Q_AR)
    assert card.asked_in == "ar" and card.answer_in == "ar" and card.chart.plan.lang == "ar"
    assert card.chart.plan.unit == "{} درهم" and not card.checks
    assert "صفوف البيانات" in card.facts_line()


def test_ask_retries_a_value_that_matches_nothing(table, recorded):
    card = table.ask("How many villas were sold?")
    assert "'Villa'" in card.sql and card.result.iloc[0, 0] == 250
    assert recorded.calls["analyst|How many villas were sold?|"] == 2 and card.chart.plan.chart_type == "number"


def test_ask_says_what_is_missing(table):
    card = table.ask("Show me sales by the nationality of the buyer")
    assert card.status == "cannot answer" and card.chart is None and card.result is None
    assert card.missing_columns == ["buyer_nationality"] and card.nearest_columns == ["buyers", "area"]
    assert "cannot answer" in card.html() and "buyer_nationality" in repr(card)


@pytest.mark.parametrize("question, chart", [
    ("How did the number of sales change from month to month?", "column"),
    ("Is a bigger flat more expensive, area by area?", "scatter"),
    ("Compare flat prices by number of rooms, off-plan against ready", "grouped_bar"),
])
def test_task_picks_the_chart(table, question, chart):
    card = table.ask(question)
    assert card.chart.plan.chart_type == chart and not card.checks


def test_ask_needs_a_question(table):
    with pytest.raises(arrawi.ArrawiProblem):
        table.ask("  ")
    with pytest.raises(arrawi.ArrawiProblem, match="not a language"):
        table.ask(Q_TOP, answer_in="fr")


# ----------------------------------------------------------------------------------------------------------------------
# Corrections
# ----------------------------------------------------------------------------------------------------------------------
def test_requery_with_a_prompt(table):
    card = table.ask(Q_TOP)
    new = card.requery(prompt="only off-plan sales")
    assert "Off-Plan" in new.sql and new.facts["rows_used"] == 1279 and new.question == Q_TOP
    assert new.changes == [{"requery": {"prompt": "only off-plan sales"}}] and new.parent is card
    assert "Off-Plan" not in card.sql                                      # the first card is unchanged


def test_requery_with_your_own_sql_checks_numbers_again(table):
    card = table.ask(Q_TOP)
    new = card.requery(sql="SELECT area, COUNT(*) AS villas FROM sales WHERE property_sub_type = 'Villa' GROUP BY area")
    assert new.status == "answered" and len(new.result) > 1
    assert any(getattr(c, "code", None) == "numbers" for c in new.checks)      # the recorded words do not fit villas
    bad = card.requery(sql="DELETE FROM sales")
    assert bad.status == "failed" and "SELECT" in bad.reason
    with pytest.raises(arrawi.ArrawiProblem):
        card.requery()


def test_redraw_and_reword(table):
    card = table.ask(Q_TOP)
    column = card.redraw(chart_type="column", top=5)
    assert column.chart.plan.chart_type == "column" and column.text == card.text and column.changes[0]["code"].startswith("card.redraw(")
    small = card.redraw(size=(1, 1))
    assert small.chart.plan.size == (1, 1)
    arabic = card.reword(answer_in="ar")
    assert arabic.answer_in == "ar" and arabic.chart.plan.lang == "ar" and "420" in arabic.text and not arabic.checks
    own = card.reword(text="Al Waha sold 5,000 flats.")
    assert own.text.startswith("Al Waha") and own.checks == ["Review 5,000: this value could not be matched to the result."]
    with pytest.raises(arrawi.ArrawiProblem):
        card.reword(text="x", answer_in="ar")


def test_save_and_load(table, tmp_path):
    card = table.ask(Q_TOP).redraw(top=5)
    card.save(str(tmp_path / "card.json"))
    card.save(str(tmp_path / "card.html"))
    saved = json.load(open(tmp_path / "card.json", encoding="utf-8"))
    assert saved["sql"] == card.sql and saved["chart"]["top"] == 5 and "ANTHROPIC_API_KEY" == saved["settings"]["key"]
    loaded = arrawi.Card.load(str(tmp_path / "card.json"), table=table)
    assert loaded.title == card.title and loaded.chart.plan.top == 5 and len(loaded.result) == 14
    assert "How this was worked out" in open(tmp_path / "card.html", encoding="utf-8").read()


def test_key_must_be_a_name():
    with pytest.raises(arrawi.ArrawiProblem, match="NAME"):
        arrawi.use(key="sk-ant-123")
    with pytest.raises(arrawi.ArrawiProblem, match="provider"):
        arrawi.use(provider="somewhere")


# ----------------------------------------------------------------------------------------------------------------------
# Dashboard
# ----------------------------------------------------------------------------------------------------------------------
def test_dashboard(table, tmp_path):
    top, month = table.ask(Q_TOP), table.ask("How did the number of sales change from month to month?")
    page = arrawi.Dashboard(title="Flats", subtitle="Three months", source="Made-up sales", layout="A B B / K K C",
                            cards={"A": "**Read me** ==first==", "B": top, "K": month, "C": arrawi.TextCard("<b>no</b>"), "Z": top},
                            file=str(tmp_path / "page.html"))
    written = open(tmp_path / "page.html", encoding="utf-8").read()
    assert page.boxes == {"A": (0, 0, 1, 1), "B": (1, 0, 2, 1), "K": (0, 1, 2, 1), "C": (2, 1, 1, 1)} and page.unused == ["Z"]
    assert "grid-column:2 / span 2" in written and "&lt;b&gt;no&lt;/b&gt;" in written and "<mark class='ar-mark'>first</mark>" in written
    assert top.chart.plan.size == (2, 1)                                   # the card itself is not changed by the page


@pytest.mark.parametrize("layout, said", [("A B\nA", "same number"), ("A B A", "rectangle"), ("", "empty"), ("A B C D E F G", "Six")])
def test_dashboard_layout_problems(table, layout, said):
    with pytest.raises(arrawi.ArrawiProblem, match=said):
        arrawi.Dashboard(layout=layout, cards={"A": "x", "B": "y", "C": "z", "D": "d", "E": "e", "F": "f", "G": "g"}, file=None)


def test_dashboard_needs_every_letter(table):
    with pytest.raises(arrawi.ArrawiProblem, match="letter B"):
        arrawi.Dashboard(layout="A B", cards={"A": "x"}, file=None)


def test_arabic_dashboard_runs_right_to_left(table, tmp_path):
    card = table.ask(Q_AR)
    page = arrawi.Dashboard(title="الشقق", layout="A A B", cards={"A": card, "B": "نص عربي قصير"}, file=None)
    assert page.lang == "ar" and "dir='rtl'" in page.html()


# ----------------------------------------------------------------------------------------------------------------------
# Narrative
# ----------------------------------------------------------------------------------------------------------------------
def test_narrative_in_reading_order(table, tmp_path):
    top, villas = table.ask(Q_TOP), table.ask("How many villas were sold?")
    story = arrawi.Narrative(title="Flats <now>", subtitle="Three months", source="Made-up sales",
                             cards=["**Start** ==here==", top, arrawi.TextCard("<script>x</script>"), villas],
                             file=str(tmp_path / "story.html"), charts=True)
    written = open(tmp_path / "story.html", encoding="utf-8").read()
    assert story.lang == "en" and len(story.cards) == 4 and story.changes == []
    assert written.index("Start") < written.index(top.title) < written.index("&lt;script&gt;") < written.index(villas.title)
    assert "<script>x" not in written and "Flats &lt;now&gt;" in written and "<mark class='ar-mark'>first" not in written
    assert "<mark class='ar-mark'>here</mark>" in written and "ar-grid" not in story.html()        # no boxes, no grid
    assert "<div class='ar-beside'>" in written and written.count("<details class='ar-workings'") == 2           # the number sits beside its words
    assert top.chart.plan.size == (2, 1) and top.chart.title == top.title                          # the card itself is not changed
    assert "<details" not in arrawi.Narrative(cards=[top], workings=False, file=None).html()


def test_arabic_narrative_runs_right_to_left(table):
    story = arrawi.Narrative(title="الشقق", cards=["مقدمة قصيرة", table.ask(Q_AR)], file=None, charts=True)
    page = story.html()
    assert story.lang == "ar" and page.startswith("<article class='ar-page ar-story' dir='rtl' lang='ar'>")
    assert "كيف حُسبت الإجابة" in page


@pytest.mark.parametrize("cards, said", [(None, "list"), ([], "list"), ({"A": "x"}, "Dashboard"), (["x", 5], "item 2")])
def test_narrative_problems(cards, said):
    with pytest.raises(arrawi.ArrawiProblem, match=said):
        arrawi.Narrative(cards=cards, file=None)


def test_tests_do_not_depend_on_the_wording_of_the_instructions(table, monkeypatch):
    """A student may rewrite the analyst's and writer's instructions; the recorded replies are still found."""
    from arrawi import steps as card_module
    monkeypatch.setattr(card_module, "ANALYST", "Reworded analyst instructions. " + card_module.ANALYST)
    monkeypatch.setattr(card_module, "WRITER", "Reworded writer instructions. " + card_module.WRITER)
    card = table.ask(Q_TOP)
    assert card.status == "answered" and card.title


def test_redraw_with_a_prompt_goes_through_the_one_model_door(table):
    seen = []

    def model(system, message, schema, step=None):
        seen.append(step)
        reply = {name: None for name in schema["properties"]}
        reply.update({"possible": True, "missing_columns": [], "chart_type": "column", "top": 5})
        return reply

    card = table.ask(Q_TOP)
    arrawi.use(model=model)
    redrawn = card.redraw(prompt="columns, top 5")
    assert seen == ["redraw"] and redrawn.chart.plan.chart_type == "column"
    assert redrawn.log[-1]["step"] == "redraw" and len(redrawn.log) == len(card.log) + 1


def test_a_stand_in_without_step_still_works(table):
    calls = []

    def model(system, message, schema):
        calls.append(1)
        return {"possible": False, "reason": "No such column.", "missing_columns": ["colour"], "nearest_columns": [], "outline": []}

    arrawi.use(model=model)
    card = table.ask("What colour are the flats?")
    assert calls and card.status == "cannot answer"


def test_saved_card_keeps_chart_colours(table, tmp_path):
    card = table.ask(Q_TOP)
    card.chart = card.chart.copy()
    card.chart.colours = {"x": "#654321"}
    card.save(str(tmp_path / "card.json"))
    loaded = arrawi.Card.load(str(tmp_path / "card.json"), table=table)
    assert loaded.chart.colours == {"x": "#654321"}


@pytest.mark.parametrize("question, lang", [
    ("Dubai Marina: كم عدد الشقق المباعة؟", "ar"), ("Business Bay كم شقة بيعت؟", "ar"), ("مبيعات Al Waha؟", "ar"),
    ("كم 3 B/R", "ar"), ("How many flats in دبي مارينا?", "en"), ("Which areas sold the most flats?", "en"),
    ("ما عدد الـ Flat في PALM GARDENS و Harbour Point؟", "ar")])
def test_language_of_the_sentence_not_of_the_names(question, lang):
    from arrawi.checks import language_of
    assert language_of(question, ["Al Waha", "Harbour Point", "PALM GARDENS"]) == lang


def test_rounded_and_row_numbers_pass_and_wrong_ones_do_not():
    from arrawi.checks import unsourced_numbers
    result = pd.DataFrame({"area": ["A", "B"], "sold": [37, 1408], "listed": [91, 2000], "value": [579.2e6, 493]})
    assert unsourced_numbers("about 1,400 flats, nearly 500, AED 580 million, A sold 41% of listed", result) == []
    assert unsourced_numbers("B sold 1,700 flats", result) == ["1,700"]


def test_result_columns_with_the_same_name_are_kept_apart(table):
    result, _, _ = arrawi.guard.run(f'SELECT area AS a_2, area AS a, area AS a FROM "{table.name}" LIMIT 2', table)
    assert list(result.columns) == ["a_2", "a", "a_3"]


def test_csv_files_in_other_encodings(tmp_path):
    cases = {"w1256.csv": ("المنطقة,القيمة\nالواحة,1\n".encode("cp1256"), "الواحة"),
             "w1252.csv": ("city,value\nMálaga,1\n".encode("cp1252"), "Málaga"),
             "u16.csv": ("المنطقة,القيمة\nالواحة,1\n".encode("utf-16"), "الواحة"),
             "pk.csv": (b"PK_id,area\n1,a\n", "a")}
    for name, (raw, expected) in cases.items():
        (tmp_path / name).write_bytes(raw)
        loaded = arrawi.Table(str(tmp_path / name))
        values = [v for row in loaded.connection.execute(f'SELECT * FROM "{loaded.name}"').fetchall() for v in row]
        assert expected in values, name


# ----------------------------------------------------------------------------------------------------------------------
# Security review (9 Dec 2026)
# ----------------------------------------------------------------------------------------------------------------------
def test_a_column_name_cannot_change_the_table():
    hostile = 'v", 1 FROM "t"; DELETE FROM "t"; SELECT "v'
    table = arrawi.Table(pd.DataFrame({hostile: ["a", "b", "c"], "v": ["x", "y", "z"]}), name="t")
    assert table.describe().count("different on every row") == 2
    assert table.values_of(hostile) == {"a", "b", "c"}
    assert table.connection.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 3


@pytest.mark.parametrize("sql", ["SELECT count(*) FROM (SELECT unnest(range(100000000)))",
                                 "SELECT length(repeat('x', 2000000000))",
                                 "SELECT unnest(generate_series(1, 100000000))"])
def test_queries_that_build_huge_values_are_refused(table, sql):
    with pytest.raises(guard.QueryProblem, match="does not allow"):
        table.query(sql)


def test_numbers_written_with_commas_load_as_numbers(tmp_path, capsys):
    path = tmp_path / "prices.csv"
    path.write_text('area,price,code\nA,"440,000",1-2\nB,"1,250,000.50",3\nC,,4\n', encoding="utf-8")
    table = arrawi.Table(str(path))
    assert table.types["price"] == "DOUBLE" and table.types["code"] == "VARCHAR"
    assert table.query("SELECT SUM(price) AS s FROM prices")["s"][0] == 1_690_000.5
    assert "price was written as text" in capsys.readouterr().out


def test_long_values_are_cut_before_the_model_sees_them_and_documentation_never_is():
    long = "word " * 500
    table = arrawi.Table(pd.DataFrame({"note": [long, long, "short"], "n": [1, 2, 3]}))
    assert len(table.describe()) < 1200
    table.document({"note": {"description": long}})                     # the author's own words go in full
    assert long.strip() in table.describe() and len(table.describe()) < len(long) + 1200


def test_a_style_font_cannot_break_the_page():
    from arrawi.charts.style import read_style
    style = read_style(font="x'}</style><script>alert(1)</script>")
    assert style["font"] == read_style()["font"] and style.messages
    assert read_style(font="Noto Naskh Arabic")["font"] == "Noto Naskh Arabic"


def test_very_old_dates_do_not_stop_the_summary(tmp_path):
    path = tmp_path / "hijri.csv"
    path.write_text("deal_date_hijri,deal_date,price\n1446/03/28,2024/10/01,5\n1446/06/30,2024/12/31,7\n", encoding="utf-8")
    table = arrawi.Table(str(path))
    assert "from 1446-03-28 to 1446-06-30" in table.describe()
    assert len(table.summary()) == 3


def test_mixed_arabic_and_english_column_names():
    frame = pd.DataFrame({"المنطقة": ["Marina", "Marina", "JVC"], "amount_aed": [10, 20, 30], "نوع التسجيل": ["جاهز", "على الخارطة", "جاهز"]})
    table = arrawi.Table(frame, name="mixed")
    names = list(table.columns) + table.known_names()
    assert language_of("ما متوسط amount_aed حسب المنطقة؟", names) == "ar"
    assert language_of("Show amount_aed by نوع التسجيل", names) == "en"
    result = table.query('SELECT "المنطقة", SUM(amount_aed) AS total FROM mixed GROUP BY 1 ORDER BY 2 DESC')
    assert list(result.columns) == ["المنطقة", "total"] and result["total"][0] == 30
    problems, warnings = guard.check("""SELECT COUNT(*) FROM mixed WHERE "نوع التسجيل" = 'Ready'""", table)
    assert not problems and "Its values are: 'جاهز', 'على الخارطة'" in warnings[0]


def test_arabic_values_in_another_spelling_get_a_hint():
    table = arrawi.Table(pd.DataFrame({"acci_name": [f"نوع {i}" for i in range(30)] + ["مركبه عطلانه في الشارع - بسيط"]}), name="traffic")
    problems, warnings = guard.check("SELECT COUNT(*) FROM traffic WHERE acci_name = 'مركبة عطلانة في الشارع-بسيط'", table)
    assert "Did you mean 'مركبه عطلانه في الشارع - بسيط'?" in warnings[0]


def test_hour_of_the_day_is_drawn_in_its_own_order():
    from arrawi.charts.columns import column_type
    frame = pd.DataFrame({"hour": range(24), "الساعة": range(24), "incidents": range(24), "price": [1.5] * 24})
    assert [column_type(frame, c) for c in frame.columns] == ["C", "C", "N", "N"]


# ----------------------------------------------------------------------------------------------------------------------
# Loading: names, kinds, time zones, numbers written as text, files that are not data
# ----------------------------------------------------------------------------------------------------------------------
def test_table_named_with_an_sql_word_can_still_be_queried(capsys):
    table = arrawi.Table(sales().head(40), name="order")
    assert table.name == "order_data" and "order_data" in capsys.readouterr().out
    assert int(table.query("SELECT COUNT(*) AS n FROM order_data").iloc[0, 0]) == 40


def test_lists_and_time_spans_are_not_numbers():
    frame = pd.DataFrame({"gap": pd.to_timedelta([1, 2], unit="D"), "tags": [[1, 2], [3]], "n": [1, 2]})
    table = arrawi.Table(frame)
    assert table.kind("gap") == "text" and table.kind("tags") == "text" and table.kind("n") == "number"
    assert "gap (text)" in table.describe()


def test_times_with_a_time_zone_keep_the_day_that_was_written(tmp_path, capsys):
    path = tmp_path / "events.csv"
    path.write_text("happened,n\n2024-01-01T00:30:00+04:00,1\n2024-01-01T23:30:00+04:00,2\n2024-01-02T01:00:00+04:00,3\n", encoding="utf-8")
    table = arrawi.Table(str(path))
    assert table.types["happened"] == "TIMESTAMP" and "as written" in capsys.readouterr().out
    days = table.query("SELECT CAST(happened AS DATE) AS day, SUM(n) AS n FROM events GROUP BY 1 ORDER BY 1")
    assert [int(v) for v in days["n"]] == [3, 3]
    frame = pd.DataFrame({"happened": pd.to_datetime(["2024-01-01 00:30", "2024-01-02 01:00"]).tz_localize("Asia/Dubai"), "n": [1, 2]})
    table = arrawi.Table(frame, name="events")
    assert table.types["happened"].startswith("TIMESTAMP") and "ZONE" not in table.types["happened"]       # TIMESTAMP or TIMESTAMP_NS, by pandas version
    assert table.kind("happened") == "date and time" and table.date_spans()["happened"] == ("2024-01-01", "2024-01-02")
    assert frame["happened"].dt.tz is not None                      # the person's own DataFrame is not changed


def test_arabic_digits_are_read_as_numbers_and_codes_are_left_alone(tmp_path):
    path = tmp_path / "counts.csv"
    path.write_text("area,count,phone\nدبي,١٢٣,٠٥٠١٢٣\nالشارقة,٤٥٦,٠٥٥٩٨٧\n", encoding="utf-8")
    table = arrawi.Table(str(path))
    assert table.kind("count") == "number" and table.kind("phone") == "text"
    assert float(table.query("SELECT SUM(count) AS total FROM counts").iloc[0, 0]) == 579


def test_what_is_not_a_data_file_is_refused_in_plain_words(tmp_path):
    empty = tmp_path / "empty.csv"
    empty.write_text("a,b,c\n", encoding="utf-8")
    for source, words in ((str(empty), "no rows"), (str(tmp_path), "is a folder"), ("https://example.com/sales.csv", "web address"),
                          (pd.DataFrame({"a": []}), "no rows")):
        with pytest.raises(arrawi.ArrawiProblem, match=words):
            arrawi.Table(source)


# ----------------------------------------------------------------------------------------------------------------------
# Words and numbers
# ----------------------------------------------------------------------------------------------------------------------
def test_numbers_beside_a_currency_or_an_arabic_letter_are_checked():
    result = pd.DataFrame({"area": ["A", "B"], "sales": [1296000, 45]})
    assert unsourced_numbers("AED1,296,000 in all", result) == []
    assert unsourced_numbers("AED1,300,999 in all", result) == ["1,300,999"]
    assert unsourced_numbers("ارتفع بـ77% هذا العام", result) == ["77%"]


def test_text_columns_are_found_whichever_way_pandas_stores_them(table):
    from arrawi import steps
    result = table.query("SELECT area, COUNT(*) AS sales FROM sales GROUP BY 1 ORDER BY 2 DESC")
    assert "Al Waha" in steps._names_in(result)
    assert steps._is_text(result["area"]) and not steps._is_text(result["sales"])


def test_own_words_reach_the_chart_and_a_failed_requery_drops_the_old_words(table):
    card = table.ask(Q_TOP)
    longer = card.reword(title="A much longer title of my own that will need a second line on a small card")
    assert longer.chart.title == longer.title and card.chart.title == card.title
    failed = card.requery(sql="SELECT no_such_column FROM sales")
    assert failed.status == "failed" and failed.title == "" and failed.text == "" and card.title != ""


# ----------------------------------------------------------------------------------------------------------------------
# Where the data came from, and when
# ----------------------------------------------------------------------------------------------------------------------
def test_cards_and_pages_say_where_the_data_came_from_and_when(files, tmp_path):
    table = arrawi.Table(files[0], source="Made-up Land Department, open data")
    assert table.named_source == "Made-up Land Department, open data" and len(table.loaded) == 16
    card = table.ask(Q_TOP)
    assert card.data["named_source"] == table.named_source and card.data["as_of"] == table.loaded
    assert f"Made-up Land Department, open data (sales.csv), as of {table.loaded}" in card.workings_html()
    assert "Data: Made-up Land Department" in repr(card)
    page = arrawi.Dashboard(title="Flats", layout="A", cards={"A": card}, file=None)
    assert page.source == f"Made-up Land Department, open data, as of {table.loaded[:10]}"
    assert arrawi.Narrative(title="Flats", cards=[card], source="My own line", file=None).source == "My own line"
    path = str(tmp_path / "card.json")
    card.save(path)
    assert arrawi.Card.load(path).data["as_of"] == table.loaded


def test_a_table_without_a_named_source_still_has_the_time_it_was_loaded(table):
    card = table.ask(Q_TOP)
    assert card.data["named_source"] is None and f"sales.csv, as of {table.loaded}" in card.workings_html()
    assert arrawi.Dashboard(title="Flats", layout="A", cards={"A": card}, file=None).source == ""


def test_numbers_written_with_a_unit_are_read_as_numbers(tmp_path, capsys):
    path = tmp_path / "shares.csv"
    path.write_text('area,share,price,rent,code,mixed\nA,45%,"AED 1,200",900 درهم,T-1001,45%\nB,55.5%,AED 900,١٢٠٠ درهم,T-1002,50\nC,,AED 15,10 درهم,T-1003,5%\n',
                    encoding="utf-8")
    table = arrawi.Table(str(path))
    assert [table.kind(c) for c in ("share", "price", "rent", "code", "mixed")] == ["number", "number", "number", "text", "text"]
    assert table.units == {"share": "{}%", "price": "AED {}", "rent": "{} درهم"}
    totals = table.query("SELECT SUM(share) AS share, SUM(price) AS price, SUM(rent) AS rent FROM shares").iloc[0]
    assert (float(totals["share"]), float(totals["price"]), float(totals["rent"])) == (100.5, 2115.0, 2110.0)
    assert "share (number, written in the data as N%)" in table.describe() and "read as numbers" in capsys.readouterr().out


# ---- the card as a picture, and how a problem shows in a notebook ---------------------------------------------------
def test_card_picture_has_the_words_the_key_and_the_chart(table, tmp_path):
    from arrawi import picture
    card = table.ask("Compare flat prices by number of rooms, off-plan against ready")
    svg = picture.card_svg(card)
    assert "fill='#FFFFFF'" in svg and card.title.split()[0] in svg
    assert "Off-Plan" in svg and "Ready" in svg                       # the colour key
    assert svg.count("<svg") == 2                                     # the card, and the chart inside it
    path = card.save(str(tmp_path / "card.png"))
    assert open(path, "rb").read(8) == b"\x89PNG\r\n\x1a\n"
    chart_only = card.chart.save(str(tmp_path / "chart.png"))
    assert os.path.getsize(path) > os.path.getsize(chart_only)


def test_card_picture_in_arabic_runs_right_to_left(table):
    from arrawi import picture
    svg = picture.card_svg(table.ask(Q_AR))
    assert "text-anchor='end'" in svg and "\u202b" in svg


def test_card_picture_of_a_card_with_no_chart(table, tmp_path):
    card = table.ask("Show me sales by the nationality of the buyer")
    path = card.save(str(tmp_path / "missing.png"))
    assert os.path.getsize(path) > 1000


def test_picture_words_keep_marks_and_commas():
    from arrawi.picture import _words
    assert _words("**Al Waha** led with ==420 flats==, ahead") == [
        ("Al", "bold", False), ("Waha", "bold", False), ("led", "", False), ("with", "", False),
        ("420", "mark", False), ("flats", "mark", False), (",", "", True), ("ahead", "", False)]


def test_problem_shows_as_one_sentence_in_a_notebook():
    problem = arrawi.ArrawiProblem("there is no file at sales.csv.")
    shown = problem._render_traceback_()                              # what a notebook asks an error for
    assert len(shown) == 1 and shown[0].endswith("There is no file at sales.csv.")
    arrawi.problem.SHORT = False
    try:
        assert not hasattr(problem, "_render_traceback_")             # the notebook then shows its full report
    finally:
        arrawi.problem.SHORT = True


def test_colours_on_a_card_a_dashboard_and_a_narrative(table, tmp_path):
    card = arrawi.ask(table, Q_TOP).redraw(highlight="Al Waha")         # nothing is highlighted unless asked
    teal = card.redraw(highlight_colour="teal")
    assert "#008080" in teal.html() and "#E8553A" not in teal.html() and "highlight_colour='#008080'" in teal.chart.code
    loaded = arrawi.Card.load(teal.save(str(tmp_path / "teal.json")))
    assert loaded.chart.plan.highlight_colour == "#008080" and "#008080" in loaded.chart.svg
    months = arrawi.ask(table, "How did the number of sales change from month to month?")
    page = arrawi.Dashboard(title="T", layout="A A B", cards={"A": card, "B": months}, file=str(tmp_path / "d.html"),
                            highlight_colour="navy", colour="seagreen")
    written = open(page.file, encoding="utf-8").read()
    assert "#000080" in written and "#2E8B57" in written and "#E8553A" not in written
    assert card.chart.plan.highlight_colour is None                                # the cards themselves are left as they were
    own = arrawi.Dashboard(title="T", layout="A A A", cards={"A": teal}, file=str(tmp_path / "own.html"), highlight_colour="navy")
    assert "#008080" in own.html()                                                 # a card's own colour wins over the page's
    story = arrawi.Narrative(title="T", cards=[card, months], file=str(tmp_path / "n.html"), highlight_colour="#0072B2", charts=True)
    assert "#0072B2" in open(story.file, encoding="utf-8").read()
    with pytest.raises(arrawi.ArrawiProblem, match='Did you mean "navy"'):
        arrawi.Dashboard(title="T", layout="A A A", cards={"A": card}, file=None, highlight_colour="nvy")


def test_a_page_is_saved_as_a_web_page_only(table, tmp_path):
    card = arrawi.ask(table, Q_TOP)
    for ending in ("page.png", "page.pdf", "page"):
        with pytest.raises(arrawi.ArrawiProblem, match="saved as a web page"):
            arrawi.Dashboard(title="T", layout="A A A", cards={"A": card}, file=str(tmp_path / ending))
        with pytest.raises(arrawi.ArrawiProblem, match="saved as a web page"):
            arrawi.Narrative(title="T", cards=[card], file=str(tmp_path / ending))
    assert not list(tmp_path.iterdir())


def test_a_redraw_prompt_can_choose_colours(table):
    card = arrawi.ask(table, Q_TOP).redraw(highlight="Al Waha")         # nothing is highlighted unless asked
    replies = {"make the bars light grey and the highlight navy": {"possible": True, "colour": "light grey", "highlight_colour": "navy"},
               "Al Waha in teal": {"possible": True, "group_colours": [{"name": "Al Waha", "colour": "teal"}]},
               "make it banana": {"possible": True, "colour": "banana"}}

    def model(system, message, schema, step=None):
        assert {"colour", "highlight_colour", "group_colours"} <= set(schema["properties"])
        return replies[message.split("Request: ", 1)[-1].split("\n", 1)[0].strip()]
    arrawi.use(model=model)
    grey = card.redraw(prompt="make the bars light grey and the highlight navy")
    assert grey.chart.plan.colour == "#D3D3D3" and grey.chart.plan.highlight_colour == "#000080"
    assert card.redraw(prompt="Al Waha in teal").chart.plan.colours == {"Al Waha": "#008080"}
    with pytest.raises(arrawi.ArrawiProblem, match="is not a colour Arrawi knows"):
        card.redraw(prompt="make it banana")
