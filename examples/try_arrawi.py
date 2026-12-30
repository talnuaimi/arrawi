"""Try Arrawi: load, ask, correct, and make a dashboard.

    export ANTHROPIC_API_KEY=...
    python examples/try_arrawi.py sales.csv [sales_documentation.csv]
    python examples/try_arrawi.py --recorded       no key, no data: a made-up table and recorded sample replies

In a notebook, run the same lines one at a time; a card shows itself with its workings one click away.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arrawi  # noqa: E402

# 1. Load the data and its documentation
if "--recorded" in sys.argv:
    sys.path.insert(0, os.path.join(HERE, "..", "tests"))
    from recorded import Recorded
    from simulated_sales import DOCUMENTATION, sales
    arrawi.use(model=Recorded(os.path.join(HERE, "..", "tests", "recorded_ask_replies.json")))
    table = arrawi.Table(sales(), name="sales", documentation=DOCUMENTATION)
else:
    files = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not files:
        sys.exit("Give a CSV file: python examples/try_arrawi.py sales.csv [sales_documentation.csv]")
    arrawi.use(model="claude-haiku-5-5", key="ANTHROPIC_API_KEY")      # or model="claude-opus-5-5", stronger and dearer
    table = arrawi.Table(files[0], documentation=files[1] if len(files) > 1 else None)
print(table)

# 2. Ask. One ask gives one card.
top = table.ask("Which areas sold the most flats?")
print(top, "\n")

# 3. Correct it: the query, the chart or the words. Each gives a new card.
off_plan = top.requery(prompt="only off-plan sales")
five = top.redraw(chart_type="column", top=5)
arabic = top.reword(answer_in="ar")

# 4. Ask in Arabic, and the answer is in Arabic
price = table.ask("كم متوسط سعر الشقة على الخارطة مقارنة بالشقة الجاهزة؟")
missing = table.ask("Show me sales by the nationality of the buyer")
print(missing, "\n")

# 5. Keep the cards you like on a dashboard. Nothing is written until you save it.
page = arrawi.Dashboard(
    title="Flats, August to October 2026",
    subtitle="Where flats sold, and what they cost",
    source="Your source here",
    layout="""
        A B B
        C C D
    """,
    cards={"A": arrawi.TextCard("### Read me first\nThree months of **registered sales**. Prices are ==medians==."),
           "B": top, "C": off_plan, "D": price},
)
page.save("flats.html")

# 6. Or as a story: words only. Look at it, change it by hand, then save it.
intro = arrawi.TextCard("Three months of registered sales.")
story = arrawi.Narrative(title="Flats, August to October 2026", cards=[intro, top, off_plan])
print(story.text, "\n")
story = story.edit(cards=[intro, top.reword(text="Al Waha led with 420 flats."), off_plan])
story.save("flats-story.html")
