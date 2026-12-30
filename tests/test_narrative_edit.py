"""Make, look, edit, save: a narrative changed by hand, with no model, and saved only when you say so."""
import json
import os
import pathlib

import pandas as pd
import pytest

import arrawi
from arrawi import files, markup
from arrawi.checks import code_of
from arrawi.model import ArrawiProblem

WORDS = {}


@pytest.fixture(autouse=True)
def model(monkeypatch, tmp_path):
    """The words each question gets back. calls: every message a model was sent."""
    calls = []

    def reply(system, message, form, step=None):
        calls.append((step, message))
        if step == "narrator":
            return json.loads(json.dumps(WORDS["narrator"]))
        return {"title": "A title", "subtitle": "What is measured", "text": WORDS.get("text", "It is 5."), "unit": "", "highlight": ""}
    WORDS.clear()
    arrawi.use(model=reply)
    monkeypatch.chdir(tmp_path)
    return calls


def card(text, values, question="How many?", documentation=None, source=None):
    WORDS["text"] = text
    frame = pd.DataFrame({"place": [f"p{i}" for i in range(len(values))], "n": values})
    return arrawi.Table(frame, name="t", documentation=documentation, source=source).ask(question, sql="SELECT place, n FROM t")


@pytest.fixture
def story(model):
    made = arrawi.Narrative(title="Sales", subtitle="Two cities", cards=["An **opening** with a [link](https://a.org).",
                                                                         card("The first sold 70.", [70, 12]), card("The second sold 30.", [30, 8])])
    model.clear()
    return made


def frame(**items):
    return {"title": "", "subtitle": "", "opening": "", "closing": "", "items": [], **items}


def item(text, title="A title"):
    return {"title": title, "subtitle": "What", "text": text}


# ---- saving ---------------------------------------------------------------------------------------------------------

def pages():
    one = card("It sold 70.", [70])
    return [("narrative", lambda **k: arrawi.Narrative(title="S", cards=[one], **k)),
            ("dashboard", lambda **k: arrawi.Dashboard(title="S", layout="A", cards={"A": one}, **k))]


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("given", [{}, {"file": None}])
def test_a_page_with_no_file_name_saves_nothing_and_says_so(which, given, capsys):
    for name in ("narrative.html", "dashboard.html", "story.html"):
        pathlib.Path(name).write_text("mine")
    what, make = pages()[which]
    capsys.readouterr()
    page = make(**given)
    assert capsys.readouterr().out == f'Not saved. Use .save("{"story" if what == "narrative" else "dashboard"}.html") to write the page.\n'
    assert page.file is None and all(p.read_text() == "mine" for p in pathlib.Path(".").iterdir()) and len(os.listdir()) == 3


@pytest.mark.parametrize("which", [0, 1])
def test_a_page_with_a_file_name_is_saved_once_and_said_once(which, capsys):
    what, make = pages()[which]
    capsys.readouterr()
    page = make(file=pathlib.Path("x.html"))
    assert capsys.readouterr().out == f"{what.capitalize()} written to x.html.\n" and str(page.file) == "x.html"
    assert page.save("y.html") == "y.html" and page.file == "y.html" and sorted(os.listdir()) == ["x.html", "y.html"]
    assert capsys.readouterr().out == f"{what.capitalize()} written to y.html.\n"


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("bad,why", [("", "not a file name"), (False, "not a file name"), (True, "not a file name"), ("a.pdf", "ends in .html"),
                                     ("nowhere/a.html", "no folder")])
def test_a_wrong_file_name_is_refused(which, bad, why):
    _, make = pages()[which]
    with pytest.raises(ArrawiProblem, match=why):
        make(file=bad)
    with pytest.raises(ArrawiProblem, match=why):
        make().save(bad)


@pytest.mark.parametrize("which", [0, 1])
def test_a_save_that_fails_leaves_the_old_file_and_the_name(which, monkeypatch):
    _, make = pages()[which]
    page = make(file="x.html")
    before = pathlib.Path("x.html").read_text(encoding="utf-8")

    def broken(*_):
        raise OSError("disk full")
    monkeypatch.setattr(files.os, "replace", broken)
    page.title = "Changed"
    with pytest.raises(ArrawiProblem, match="disk full"):
        page.save("y.html")
    with pytest.raises(ArrawiProblem, match="disk full"):
        page.save("x.html")
    assert page.file == "x.html" and os.listdir() == ["x.html"] and pathlib.Path("x.html").read_text(encoding="utf-8") == before


def test_letters_the_layout_does_not_use_are_named_without_a_file_too(capsys):
    one = card("It sold 70.", [70])
    arrawi.Dashboard(title="S", layout="A", cards={"A": one, "Z": one})
    assert "Not on the page, because the layout does not use them: Z." in capsys.readouterr().out


@pytest.mark.parametrize("given", [{}, {"file": None}])
def test_a_reworded_narrative_is_not_saved_by_itself(story, given):
    story.save("flats.html")
    pathlib.Path("flats-reworded.html").write_text("mine")
    WORDS["narrator"] = frame(items=[item(""), item("The first sold 70 (A title)."), item("The second sold 30.")])
    after = story.reword(**given)
    assert after.file is None and story.file == "flats.html" and pathlib.Path("flats-reworded.html").read_text() == "mine"
    assert story.reword(file="new.html").file == "new.html"


def test_reword_looks_at_the_file_name_before_it_calls_the_model(story, model):
    for bad in ("", "a.pdf", "nowhere/a.html"):
        with pytest.raises(ArrawiProblem):
            story.reword(file=bad)
    assert model == []


@pytest.mark.parametrize("lang,direction", [("Arabic", "rtl"), ("العربية", "rtl"), ("ar", "rtl"), ("English", "ltr"), ("EN", "ltr")])
def test_a_page_takes_the_name_of_a_language(lang, direction):
    for _, make in pages():
        assert f"dir='{direction}'" in make(lang=lang).html().split(">")[0]
    with pytest.raises(ArrawiProblem, match="lang='French'"):
        arrawi.Narrative(title="S", cards=["x"], lang="French")


# ---- a narrative has no charts --------------------------------------------------------------------------------------

def test_charts_are_refused_with_the_way_to_do_it(story, capsys):
    one = story.cards[1]
    for make in (lambda: arrawi.Narrative(title="S", cards=[one], charts=True), lambda: arrawi.Narrative(title="S", cards=[one, one.chart])):
        with pytest.raises(ArrawiProblem, match="words only.*Dashboard"):
            make()
    capsys.readouterr()
    assert arrawi.Narrative(title="S", cards=[one], charts=False)
    assert "changed nothing" not in capsys.readouterr().out
    arrawi.Narrative(title="S", cards=[one], chart_size=(2, 1), colour="teal")
    assert "chart_size=, colour= changed nothing" in capsys.readouterr().out
    with pytest.raises(ArrawiProblem, match="no colr="):
        arrawi.Narrative(title="S", cards=[one], colr="teal")


def test_the_way_to_do_it_works(story):
    page = arrawi.Dashboard(layout="A A B", cards={"A": arrawi.TextCard(story.body), "B": story.cards[1]}).html()
    assert "<strong>opening</strong>" in page and "The second sold 30." in page and "<svg" in page


# ---- edit: what it does ---------------------------------------------------------------------------------------------

def test_edit_never_calls_a_model_and_leaves_the_first_one_alone(story, model):
    before = (story.title, story.subtitle, story.body, list(story.cards), story.html(), list(story.changes))
    one = story.cards[1]
    edited = story.edit(cards=[story.cards[0], one.reword(text="First place: 70."), story.cards[2]], title="New", subtitle="")
    edited = edited.edit(body="All new. It sold 999.")
    edited._repr_html_(), edited.review(), edited.save("e.html")
    assert model == [] and before == (story.title, story.subtitle, story.body, list(story.cards), story.html(), list(story.changes))
    assert one.text == "The first sold 70."


@pytest.mark.parametrize("wrong", [{}, {"cards": ["x"], "body": "x"}, {"body": "  \n "}, {"body": 5}, {"title": 5}, {"cards": []}, {"cards": "x"},
                                   {"body": ["x"]}, {"title": "x", "file": ""}])
def test_edit_refuses_what_it_cannot_do(story, model, wrong):
    with pytest.raises(ArrawiProblem):
        story.edit(**wrong)
    with pytest.raises(TypeError):
        story.edit("shorter")
    assert model == [] and os.listdir() == []


def test_headings_alone_keep_everything_else(story):
    edited = story.edit(subtitle="")
    assert edited.cards == story.cards and edited.subtitle == "" and edited.title == "Sales" and "ar-story-subtitle'" not in edited.html()
    assert edited.changes[-1]["before"]["subtitle"] == "Two cities"


def test_two_cards_with_the_same_words_keep_their_own_results(model):
    a, b = card("Sales rose to 5.", [5], "In Dubai?"), card("Sales rose to 5.", [5, 1], "In Sharjah?")
    story = arrawi.Narrative(title="S", cards=[a, b])
    assert story.edit(cards=[a]).cards[0].question == "In Dubai?" and story.edit(cards=[b]).cards[0].question == "In Sharjah?"


def test_the_page_options_are_kept(story):
    made = arrawi.Narrative(title="S", cards=list(story.cards), workings=True, show_sources=True, lang="ar", source="Mine", style={"font": "Arial"})
    edited = made.edit(cards=made.cards[1:])
    assert (edited.workings, edited.show_sources, edited.lang, edited.source, edited.style["font"]) == (True, True, "ar", "Mine", "Arial")
    assert edited.html().count("<details class='ar-workings'") == 2


def test_an_automatic_source_line_follows_the_cards():
    one, two = card("It sold 7.", [7], source="Land Department"), card("It sold 9.", [9])
    made = arrawi.Narrative(title="S", cards=[one, two])
    assert "Land Department" in made.source and made.edit(cards=[two]).source == ""


# ---- edit: the whole text -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("paste", [lambda b: b, lambda b: "\n" + b + "\n\n", lambda b: b.replace("\n", "\r\n"),
                                   lambda b: "\n" + "\n".join("    " + line if line else "" for line in b.split("\n")) + "\n    ",
                                   lambda b: "\n\n".join(p if i == 0 else "    " + p for i, p in enumerate(b.split("\n\n")))])
def test_the_same_text_pasted_back_changes_nothing(story, paste, capsys):
    capsys.readouterr()
    edited = story.edit(body=paste(story.body))
    assert edited.cards == story.cards and "no longer tied" not in capsys.readouterr().out


def test_the_same_text_keeps_what_the_page_does_not_show(story):
    made = arrawi.Narrative(title="S", cards=[story.cards[1], story.cards[2].reword(text="")], workings=True)
    assert made.edit(body=made.body).cards == made.cards


def test_a_new_text_replaces_every_word_and_says_so(story, capsys):
    capsys.readouterr()
    edited = story.edit(body="""
        A new start with ==70== sold.

        - one
        - two

        The end with a [link](https://b.org).
    """)
    said = capsys.readouterr().out
    assert "no longer tied to the results" in said and "Review" not in said and "Not saved." in said
    assert all(isinstance(c, arrawi.TextCard) for c in edited.cards) and len(edited.cards) == 3
    page = edited.html()
    assert "The first sold" not in page and "<li>one</li>" in page and "https://b.org" in page and "<mark class='ar-mark'>70</mark>" in page


def test_a_change_of_a_link_or_a_mark_alone_counts(story):
    assert "https://b.org" in story.edit(body=story.body.replace("https://a.org", "https://b.org")).html()
    assert "<strong>70</strong>" in story.edit(body=story.body.replace("70", "**70**")).html()


@pytest.mark.parametrize("options,named", [({"workings": True}, "workings"), ({"show_sources": True}, "show_sources"), ({"hidden": True}, "item 2")])
def test_a_new_text_never_loses_something_unseen(story, options, named):
    cards = [story.cards[1]]
    if options.pop("hidden", False):
        cards.append(story.cards[2].reword(text=""))
    made = arrawi.Narrative(title="S", cards=cards, **options)
    with pytest.raises(ArrawiProblem, match=f"{named}.*cards="):
        made.edit(body="Something else.")


def test_html_in_a_new_text_is_shown_and_never_run(story):
    assert "&lt;script&gt;" in story.edit(body="<script>alert(1)</script>").html()


def test_an_arabic_paragraph_runs_right_to_left(story):
    edited = story.edit(body="English first, 70.\n\nباعت الأولى ٧٠.")
    assert edited.checks == [] and "٧٠" in edited.text and edited.html().count("dir='rtl'") == 1


# ---- edit: what is checked ------------------------------------------------------------------------------------------

LINE = "Review 999: this number was not found in this narrative's results."


@pytest.mark.parametrize("where", ["body", "cards", "title", "subtitle"])
def test_a_new_number_from_nowhere_is_said_until_it_is_corrected(story, where, capsys):
    change = {"body": story.body + "\n\nIt sold 999.", "cards": story.cards + ["It sold 999."], "title": "It sold 999.", "subtitle": "It sold 999."}[where]
    capsys.readouterr()
    edited = story.edit(**{where: change})
    assert LINE in capsys.readouterr().out and edited.checks == [LINE] and LINE in repr(edited)
    again = edited.edit(cards=list(reversed(edited.cards)))                      # moved: still said
    assert again.checks == [LINE]
    capsys.readouterr()
    again.save("s.html")
    assert "(999)" in capsys.readouterr().out and "Review" not in pathlib.Path("s.html").read_text(encoding="utf-8")
    fixed = again.edit(cards=[c for c in again.cards if "999" not in c.text] + ["It sold 70."], title="Sales", subtitle="")
    assert fixed.checks == [] and "999" not in fixed.review()


def test_words_that_were_there_are_not_questioned_and_a_number_is_not_excused_elsewhere(model):
    made = arrawi.Narrative(title="S", cards=["Our plan for 2031 holds 555 homes.", card("It sold 7.", [7])])
    assert made.edit(title="T").checks == []
    assert made.edit(cards=made.cards[:1] + ["Also 555 schools."] + made.cards[1:]).checks == [LINE.replace("999", "555")]


def test_a_notice_on_a_card_goes_with_its_sentence_into_a_new_text(model):
    wrong = card("It sold 7.", [7]).reword(text="It sold 7. It lost 888.")
    made = arrawi.Narrative(title="S", cards=[wrong])
    edited = made.edit(body="It sold 7. It lost 888. A last word.")
    assert [c.items for c in edited.checks] == [["888"]]
    assert edited.edit(body="It sold 7. A last word.").checks == []


def test_a_second_new_text_is_still_checked_against_the_first_results(story):
    twice = story.edit(body="It sold 70.").edit(body="It sold 70. Then 999.")
    assert twice.checks == [LINE] and twice.edit(body="It sold 30.").checks == []
    assert "p0" not in twice.html()


def test_no_results_is_said_once(capsys):
    made = arrawi.Narrative(title="S", cards=["Only words."])
    capsys.readouterr()
    made.edit(body="It sold 999. And 888.\n\nAnd 777.")
    assert capsys.readouterr().out.count("Not checked: this narrative has no results.") == 1
    made.edit(body="Other words.")
    assert "Not checked" not in capsys.readouterr().out


def money():
    return (card("It cost AED 70.", [70], documentation={"n": "price in AED"}), card("It cost GBP 30.", [30], documentation={"n": "price in GBP"}))


def test_a_number_and_its_currency_come_from_one_result():
    made = arrawi.Narrative(title="S", cards=list(money()))
    assert made.edit(cards=made.cards + ["AED 70 and GBP 30.", "70 dirhams."]).checks == []
    swapped = made.edit(cards=made.cards + ["It was GBP 70."])
    assert [code_of(c) for c in swapped.checks] == ["currency"] and "GBP 70" in swapped.checks[0]
    other = made.edit(cards=made.cards + ["It was USD 70."])
    assert "USD" in other.checks[0] and "not named" in other.checks[0]


# ---- E-06: a card's own words and the currency ----------------------------------------------------------------------

def codes(one):
    return [code_of(c) for c in one.checks]


def test_a_currency_typed_by_hand_is_checked_and_cleared(capsys):
    one = money()[0]
    wrong = one.reword(text="It cost GBP 70.")
    assert codes(one) == [] and codes(wrong) == ["currency"] and codes(wrong.redraw(sort=False)) == ["currency"]
    capsys.readouterr()
    wrong.save("card.html")
    assert "(GBP)" in capsys.readouterr().out
    assert codes(wrong.reword(text="It cost AED 70.")) == [] and codes(one.reword(title="GBP 70 at most")) == ["currency"]
    assert "GBP" in wrong._repr_html_() and "Currency not in the data" in wrong._repr_html_()


def test_the_currency_line_is_in_arabic_on_an_arabic_card():
    from arrawi.number_sources import review_lines
    one = money()[0]
    one.answer_in = "ar"
    assert any("راجع العملة" in line for line in review_lines(one.reword(text="بلغ السعر 70 دولار.")))


# ---- the model after an edit ----------------------------------------------------------------------------------------

def test_two_rewords_give_one_opening_and_one_closing(model):
    made = arrawi.Narrative(title="S", cards=[card("It sold 70.", [70, 12])])
    WORDS["narrator"] = frame(opening="First opening.", closing="First closing.", items=[item("It sold 70.")])
    once = made.reword()
    WORDS["narrator"] = frame(opening="Second opening.", closing="", items=[item("It sold 70.")])
    model.clear()
    twice = once.reword()
    assert [c.text for c in twice.cards] == ["Second opening.", "It sold 70.", "First closing."]
    assert "First opening" not in model[0][1] and "Item 2" not in model[0][1]


def test_words_you_typed_come_back_as_you_typed_them(story, model):
    mine = story.cards[1].reword(text="MY words, 70!")
    titled = story.cards[2].reword(title="MY title")
    made = story.edit(cards=[story.cards[0], mine, titled])
    WORDS["narrator"] = frame(items=[item("changed"), item("The model's 70."), item("Then 30 sold.", "Its title")])
    after = made.reword()
    assert after.cards[0].text == story.cards[0].text and after.cards[1] is mine
    assert (after.cards[2].title, after.cards[2].text) == ("MY title", "Then 30 sold.")
    assert "wrote the text by hand" in model[0][1] and "wrote the title by hand" in model[0][1]
    WORDS["narrator"] = frame(items=[item("x"), item("x 70"), item("And 30.", "Its title")])
    assert after.reword().cards[2].title == "MY title"                            # still yours the second time
    loaded = arrawi.Card.load(mine.save("m.json"))
    from arrawi.narrative_words import typed_words
    assert typed_words(loaded) == {"text"} and typed_words(mine.requery(sql="SELECT place, n FROM t")) == set()


def test_a_notice_on_typed_words_survives_a_reword(story):
    made = story.edit(cards=[story.cards[1].reword(title="It was 999"), story.cards[2]])
    WORDS["narrator"] = frame(items=[item("The first sold 70."), item("Then 30 sold.")])
    assert codes(made.reword().cards[0]) == ["numbers"]


def test_all_your_own_words_are_not_sent(story, model):
    made = story.edit(cards=[story.cards[1].reword(text="Mine, 70.")])
    with pytest.raises(ArrawiProblem, match="your own words"):
        made.reword()
    with pytest.raises(ArrawiProblem, match="no answered cards"):
        story.edit(body="All mine.").reword()
    assert model == []


def test_what_is_not_on_the_page_is_not_sent(story, model):
    hidden = story.cards[2].reword(text="SECRET draft").reword(text="")
    made = story.edit(cards=[story.cards[1], hidden])
    WORDS["narrator"] = frame(items=[item("The first sold 70 (A title).")])
    after = made.reword(prompt="shorter")
    assert "SECRET" not in model[0][1] and "Item 2" not in model[0][1] and after.cards[1] is hidden


def test_a_translation_keeps_the_notice_and_adds_no_second_opening(story, model):
    made = story.edit(cards=["It sold 999.", story.cards[1]], subtitle="")
    WORDS["narrator"] = frame(title="المبيعات", opening="افتتاحية أخرى.", items=[item("باعت 999."), item("باعت الأولى 70.", "العنوان")])
    after = made.reword(answer_in="ar")
    assert after.checks == [LINE] and after.cards[1].answer_in == "ar"


# ---- plain text -----------------------------------------------------------------------------------------------------

def test_the_text_for_an_email_has_no_marks_and_no_missing_stars(story):
    made = arrawi.Narrative(title="**S**", cards=["# Head\n\n**Bold** and *thin*: 2 * 3 = 6, x == y, a_b, [here](https://a.org).",
                                                  story.cards[1].reword(text="==70== sold, **well** ahead.")])
    assert made.text == "S\n\nHead\n\nBold and thin: 2 * 3 = 6, x == y, a_b, here.\n\n70 sold, well ahead."
    assert "==70==" in made.body and not made.body.startswith("**S**")


@pytest.mark.parametrize("text", ["2 * 3 = 6", "x == y", "a * b * c", "**a** b*c", "*it* is ==x== == y", "5*", "**", "[a](b) [c](https://d.e)"])
def test_the_text_shows_what_the_page_shows(text):
    import html
    import re
    assert markup.shown(text) == html.unescape(re.sub(r"</?(?:strong|em|mark|a)\b[^>]*>", "", markup.inline(text)))
