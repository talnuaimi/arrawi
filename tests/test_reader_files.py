"""What a reader's file holds: the answer and how it was worked out, never the author's drafts, requests or review notes."""
import pandas as pd
import pytest

import arrawi

DRAFT, REQUEST, NOTICE = "DRAFTMARKER", "REQUESTMARKER", "Review 987"


@pytest.fixture
def card():
    def model(system, message, form, step=None):
        if step == "analyst":
            return {"possible": True, "chart": "", "sql": "SELECT place, n FROM t", "outline": ["PLANMARKER"], "task": "", "reason": "",
                    "missing_columns": [], "nearest_columns": []}
        if step == "narrator":
            return {"title": "", "subtitle": "", "opening": "", "closing": "", "items": [{"title": "T 5", "subtitle": "s", "text": "It is 5."}]}
        return {"title": "A title", "subtitle": "What", "text": "It is 5.", "unit": "", "highlight": ""}
    arrawi.use(model=model)
    table = arrawi.Table(pd.DataFrame({"place": ["a", "b"], "n": [5, 3]}), name="t")
    first = table.ask("QUESTIONMARKER?").requery(prompt=REQUEST)
    return first.reword(text=f"{DRAFT} 5.").reword(text="It is 5, or 987.")


def clean(page, workings):
    assert DRAFT not in page and REQUEST not in page and NOTICE not in page
    assert all((marker in page) is workings for marker in ("QUESTIONMARKER", "PLANMARKER", "SELECT place, n FROM t"))


@pytest.mark.parametrize("workings", [True, False])
def test_a_narrative_seen_or_saved(card, tmp_path, workings):
    story = arrawi.Narrative(title="S", cards=[card], workings=workings, show_sources=True)
    clean(story._repr_html_(), workings)
    clean(open(story.save(str(tmp_path / "s.html")), encoding="utf-8").read(), workings)


def test_what_was_asked_of_a_reword_stays_out(card):
    card.changes = []
    story = arrawi.Narrative(title="S", cards=[card], workings=True).reword(prompt=REQUEST)
    clean(story.html(), True)


def test_a_card_and_a_dashboard(card, tmp_path):
    clean(open(card.save(str(tmp_path / "c.html")), encoding="utf-8").read(), True)
    clean(card.workings_html(), True)
    clean(arrawi.Dashboard(title="S", layout="A", cards={"A": card}).html(), False)


def test_the_author_still_sees_everything(card, tmp_path):
    for shown in (card._repr_html_(), open(card.save(str(tmp_path / "c.json")), encoding="utf-8").read()):
        assert DRAFT in shown and REQUEST in shown and NOTICE in shown
