"""Build the sample narratives and dashboards in English and Arabic from the made-up sales table and recorded
sample replies. Every figure on these pages is invented: no real data goes into them.

    python examples/build_sample_narratives.py [folder]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, "..", "tests"))

import arrawi  # noqa: E402
from recorded import Recorded  # noqa: E402
from simulated_sales import DOCUMENTATION, sales  # noqa: E402

folder = sys.argv[1] if len(sys.argv) > 1 else HERE
arrawi.use(model=Recorded(os.path.join(HERE, "..", "tests", "recorded_ask_replies.json")))
table = arrawi.Table(sales(), name="sales", documentation=DOCUMENTATION)

top = table.ask("Which areas sold the most flats?")
month = table.ask("How did the number of sales change from month to month?")
villas = table.ask("How many villas were sold?")
size = table.ask("Is a bigger flat more expensive, area by area?")

arrawi.Narrative(
    title="Flats, August to October 2026",
    subtitle="Where flats sold, and what they cost",
    source="Made-up sales table, for trying Arrawi",
    cards=[arrawi.TextCard("Three months of **registered sales**. This page follows the flats: ==where== they sold, "
                           "how the months compare, and whether size explains the price."),
           top, month, villas,
           arrawi.TextCard("Size is the next question. A bigger flat should cost more, but does it in every area?"),
           size,
           arrawi.TextCard("### What to ask next\n- Do off-plan and ready flats differ by area?\n- Which months carry the most villas?")],
    file=os.path.join(folder, "sample-narrative-en.html"),
    charts=True,
)

arrawi.Narrative(
    title="الشقق في دبي، من أغسطس إلى أكتوبر 2026",
    subtitle="أين بيعت الشقق، وكم كلّفت",
    source="جدول مبيعات مصنوع لتجربة الراوي",
    cards=[arrawi.TextCard("ثلاثة أشهر من **المبيعات المسجلة**. نبدأ بالمناطق ==الأكثر مبيعًا==، ثم نقارن الأسعار."),
           top.reword(answer_in="ar"),
           arrawi.TextCard("لكن هل يختلف السعر بين الشقة على الخارطة والشقة الجاهزة؟"),
           table.ask("كم متوسط سعر الشقة على الخارطة مقارنة بالشقة الجاهزة؟"),
           arrawi.TextCard("### الخلاصة\n- المناطق الأولى تحمل معظم المبيعات.\n- الفرق في السعر يستحق نظرة أقرب حسب المنطقة.")],
    file=os.path.join(folder, "sample-narrative-ar.html"),
    charts=True,
)

price = table.ask("كم متوسط سعر الشقة على الخارطة مقارنة بالشقة الجاهزة؟")

arrawi.Dashboard(
    title="Flats, August to October 2026",
    subtitle="Where flats sold, and what they cost",
    source="Made-up sales table, for trying Arrawi",
    layout="""
        A B B
        C C C
        D D D
    """,
    cards={"A": villas, "B": top, "C": month, "D": size},
    file=os.path.join(folder, "sample-dashboard-en.html"),
)

arrawi.Dashboard(
    title="الشقق، من أغسطس إلى أكتوبر 2026",
    subtitle="أين بيعت الشقق، وكم كلّفت",
    source="جدول مبيعات مصنوع لتجربة الراوي",
    layout="""
        A A B
        C C C
    """,
    cards={"A": top.reword(answer_in="ar"), "B": arrawi.TextCard("ثلاثة أشهر من **المبيعات المسجلة**: المناطق ==الأكثر مبيعًا==، ثم الأسعار."),
           "C": price},
    file=os.path.join(folder, "sample-dashboard-ar.html"),
)
