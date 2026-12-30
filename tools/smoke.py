"""A short run of an installed Arrawi, away from the source folder: load a table, answer with your own query and a
stand-in for the model, draw, and save a page, a picture and a card. It fails loudly if the installed package is
missing a file it needs (a style file, a font, the map outline, the list of cities, the word lists).

    python tools/smoke.py          run from any folder where the source is not on the path
"""
import os
import sys
import tempfile

import pandas as pd

import arrawi
from arrawi.charts import draw


def main():
    where = os.path.dirname(os.path.abspath(arrawi.__file__))
    print("Arrawi", arrawi.__version__, "from", where)
    table = arrawi.Table(pd.DataFrame({"country": ["Oman", "Qatar", "Kuwait"], "sales": [10, 20, 30]}), name="data")
    arrawi.use(model=lambda system, message, form, step=None: {"title": "Kuwait sold most", "subtitle": "Sales", "text": "Kuwait sold 30.", "unit": ""})
    card = table.ask("Who sold most?", sql="SELECT country, sales FROM data ORDER BY sales DESC")
    assert card.status == "answered" and card.checks == [], card.checks
    with tempfile.TemporaryDirectory() as folder:
        for name in ("card.html", "card.png", "card.json"):
            card.save(os.path.join(folder, name))
            assert os.path.getsize(os.path.join(folder, name)) > 0
        assert arrawi.Card.load(os.path.join(folder, "card.json")).text == card.text
        draw(pd.DataFrame({"country": ["Oman", "Qatar"], "sales": [1, 2]}), chart_type="map",
             value="sales").save(os.path.join(folder, "map.png"))
        draw(pd.DataFrame({"city": ["Muscat", "الدوحة"], "sales": [1, 2]}), chart_type="map").save(os.path.join(folder, "cities.png"))
        arrawi.Dashboard(title="Sales", layout="A", cards={"A": card}, file=os.path.join(folder, "page.html"))
        arrawi.Narrative(title="Sales", cards=[card]).edit(body="Kuwait sold 30.").save(os.path.join(folder, "story.html"))
    print("ok")


if __name__ == "__main__":
    sys.exit(main())
