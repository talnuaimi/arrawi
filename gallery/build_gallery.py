"""Build the gallery: every view, on several card sizes, in English and Arabic, from simulated tables.

    python gallery/build_gallery.py            writes gallery/gallery-en.html and gallery/gallery-ar.html
    python gallery/build_gallery.py --png      also takes pictures of each section with headless Chrome
"""
import html
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tests"))

from arrawi.charts import ChartProblem, draw  # noqa: E402
from arrawi.charts.page import page_html  # noqa: E402
from simulated import col, tables  # noqa: E402

AR_NAMES = {"bar": "أعمدة أفقية", "column": "أعمدة", "grouped_bar": "أعمدة أفقية مجمّعة", "grouped_column": "أعمدة مجمّعة", "stacked_bar": "أعمدة أفقية مكدّسة",
            "stacked_column": "أعمدة مكدّسة", "deviation": "أعمدة الفرق", "dot": "نقاط", "line": "خط", "area": "مساحة", "scatter": "انتشار",
            "bubble": "فقاعات", "pie": "دائرة", "interval": "فترات", "histogram": "مدرج تكراري", "heatmap": "خريطة حرارية", "number": "رقم",
            "date_range": "مدى التواريخ", "table": "جدول"}


def entries(lang):
    """(section, chart_type or None, table name, size, options) for every card in the gallery."""
    c = lambda name: col(name, lang)
    area = "Marsa Dubai" if lang == "en" else "مرسى دبي"
    ready = "Ready" if lang == "en" else "جاهز"
    return [
        ("Bars and columns", "bar", "rank", (2, 1), {}),
        ("Bars and columns", "bar", "rank", (1, 1), {"highlight": area}),
        ("Bars and columns", "bar", "many", (1, 2), {}),
        ("Bars and columns", "bar", "many", (2, 1), {"top": 5, "other": True}),
        ("Bars and columns", "column", "rank", (2, 1), {"sort": c("area")}),
        ("Bars and columns", "column", "ordinal", (1, 1), {}),
        ("Bars and columns", "column", "years", (1, 1), {}),
        ("Bars and columns", "bar", "long_labels", (1, 1), {}),
        ("Bars and columns", "bar", "short_labels", (1, 1), {}),
        ("Bars and columns", "bar", "mixed_direction", (1, 1), {}),
        ("Bars and columns", "bar", "missing", (1, 1), {}),
        ("Bars and columns", "bar", "ties", (1, 1), {"labels": False}),
        ("Bars and columns", "bar", "huge", (1, 1), {}),
        ("Bars and columns", "bar", "tiny", (1, 1), {}),
        ("Bars and columns", "bar", "ids_numbers", (1, 1), {}),
        ("Bars and columns", "bar", "ids_dates", (1, 1), {}),
        ("Bars and columns", "bar", "all_negative", (1, 1), {}),
        ("Bars and columns", "bar", "zeros", (1, 1), {}),
        ("Bars and columns", "deviation", "negative", (2, 1), {}),
        ("Bars and columns", "dot", "rank", (1, 1), {}),
        ("Bars and columns", "bar", "one_row", (1, 1), {}),
        ("Bars and columns", "column", "two_rows", (1, 1), {}),
        ("Groups (breakdown dimension)", "grouped_bar", "grouped", (2, 1), {}),
        ("Groups (breakdown dimension)", "grouped_column", "grouped", (3, 1), {"highlight": ready}),
        ("Groups (breakdown dimension)", "stacked_bar", "grouped", (2, 1), {}),
        ("Groups (breakdown dimension)", "stacked_column", "monthly_status", (2, 1), {"percent": True}),
        ("Groups (breakdown dimension)", "bar", "grouped", (3, 1), {"panels": c("status")}),
        ("Groups (breakdown dimension)", "area", "monthly_status", (2, 1), {"breakdown": c("status")}),
        ("Lines", "line", "monthly", (2, 1), {}),
        ("Lines", "line", "monthly_gaps", (2, 1), {}),
        ("Lines", "line", "monthly_lonely", (1, 1), {}),
        ("Lines", "line", "one_month", (1, 1), {}),
        ("Lines", "line", "five_months", (1, 1), {"from_zero": False}),
        ("Lines", "line", "hourly", (2, 1), {}),
        ("Lines", "line", "years", (1, 1), {}),
        ("Lines", "line", "monthly_groups", (2, 1), {"breakdown": c("area")}),
        ("Lines", "line", "monthly_groups", (1, 1), {"breakdown": c("area"), "highlight": area}),
        ("Lines", "line", "two_measures", (2, 1), {"y": [c("revenue"), c("cost")]}),
        ("Lines", "line", "monthly_12_groups", (3, 2), {"panels": c("area")}),
        ("Lines", "line", "monthly_12_groups", (2, 2), {"breakdown": c("area"), "highlight": area}),
        ("Scatters", "scatter", "scatter", (2, 1), {}),
        ("Scatters", "scatter", "scatter", (2, 2), {"breakdown": c("status")}),
        ("Scatters", "scatter", "scatter", (3, 2), {"panels": c("area")}),
        ("Scatters", "scatter", "scatter", (3, 2), {"breakdown": c("status"), "panels": c("area")}),
        ("Scatters", "scatter", "scatter", (1, 1), {"trend": True}),
        ("Scatters", "scatter", "scatter_big", (2, 1), {}),
        ("Scatters", "scatter", "scatter_flat", (1, 1), {}),
        ("Scatters", "scatter", "named_points", (2, 1), {"x": c("transactions"), "y": c("price_per_sqm"), "point_labels": c("area")}),
        ("Scatters", "bubble", "named_points", (2, 2), {"x": c("transactions"), "y": c("price_per_sqm"), "bubble_size": c("sales"), "point_labels": c("area")}),
        ("Parts of a whole", "pie", "shares", (1, 1), {}),
        ("Parts of a whole", "pie", "shares", (1, 1), {"donut": True, "highlight": ready}),
        ("Parts of a whole", "pie", "shares_many", (1, 1), {}),
        ("Parts of a whole", "stacked_bar", "grouped", (2, 1), {"percent": True}),
        ("Time spans, spreads and grids", "interval", "intervals", (2, 1), {}),
        ("Time spans, spreads and grids", "interval", "intervals", (1, 1), {}),
        ("Time spans, spreads and grids", "histogram", "histogram", (2, 1), {}),
        ("Time spans, spreads and grids", "histogram", "histogram_same", (1, 1), {}),
        ("Time spans, spreads and grids", "heatmap", "heatmap", (3, 1), {"x": c("month"), "y": c("area"), "value": c("transactions")}),
        ("Time spans, spreads and grids", "heatmap", "heatmap_small", (1, 1), {}),
        ("Cards", "number", "number", (1, 1), {}),
        ("Cards", "date_range", "date_range", (1, 1), {}),
        ("Cards", "table", "rank", (1, 1), {}),
        ("Picked by code (no chart_type given)", None, "rank", (1, 1), {}),
        ("Picked by code (no chart_type given)", None, "monthly_groups", (2, 1), {}),
        ("Picked by code (no chart_type given)", None, "scatter", (1, 1), {}),
        ("Picked by code (no chart_type given)", None, "monthly_12_groups", (2, 2), {}),
        ("Picked by code (no chart_type given)", None, "negative", (1, 1), {}),
        ("Picked by code (no chart_type given)", None, "intervals", (1, 1), {}),
    ]


def build(lang, png=False):
    data = tables(lang)
    sections, order, failures = {}, [], []
    for section, chart_type, name, size, options in entries(lang):
        table, what = data[name]
        label = chart_type or "auto"
        title = (f"{AR_NAMES.get(chart_type, 'تلقائي')} · {label}" if lang == "ar" else label.replace("_", " ").capitalize())
        try:
            chart = draw(table, chart_type, size=size, lang=lang, title=title, subtitle=f"{what} · {size[0]}x{size[1]}", **options)
            card = chart.html()
            code = html.escape(chart.code)
            card = card.replace("</section>", f"<p class='ar-note' dir='ltr' style='font-family:monospace;font-size:10px'>{code}</p></section>")
        except Exception as problem:
            if not isinstance(problem, ChartProblem):
                problem = f"BUG {type(problem).__name__}: {str(problem)[:300]}"
            failures.append((name, label, str(problem)[:300]))
            card = (f"<section class='ar-card' style='--across:{size[0]};--down:{size[1]}'><h2 class='ar-title'>{html.escape(title)}</h2>"
                    f"<p class='ar-subtitle'>{html.escape(what)}</p><p class='ar-problem'>{html.escape(str(problem))}</p></section>")
        if section not in sections:
            sections[section] = []
            order.append(section)
        sections[section].append(card)
    title = "Arrawi charts: gallery" if lang == "en" else "رسوم الراوي: معرض"
    intro = ("<p style='color:#66706C'>Every view on simulated numbers (not real data). The line under each card is the code that redraws it.</p>"
             if lang == "en" else "<p style='color:#66706C'>كل الرسوم على أرقام مصطنعة (ليست بيانات حقيقية). السطر تحت كل بطاقة هو الكود الذي يعيد رسمها.</p>")
    page = page_html([], title=title, lang=lang, sections=[(s, sections[s]) for s in order], intro=intro,
                     style=__import__("arrawi.charts.style", fromlist=["read_style"]).read_style())
    path = os.path.join(HERE, f"gallery-{lang}.html")
    with open(path, "w", encoding="utf-8") as file:
        file.write(page)
    if png:
        for number, section in enumerate(order, start=1):
            part = page_html([], title=f"{title}: {section}", lang=lang, sections=[(section, sections[section])],
                             style=__import__("arrawi.charts.style", fromlist=["read_style"]).read_style())
            part_path = os.path.join(HERE, "pictures", f"{lang}-{number}.html")
            os.makedirs(os.path.dirname(part_path), exist_ok=True)
            with open(part_path, "w", encoding="utf-8") as file:
                file.write(part)
            picture(part_path, os.path.join(HERE, "pictures", f"{lang}-{number}-{section.split(' ')[0].lower()}.png"))
            os.remove(part_path)
    return path, failures


def picture(page, output):
    """A picture of a page in headless Chrome, trimmed to its content."""
    subprocess.run(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--window-size=1200,4200",
                    f"--screenshot={output}", f"file://{page}"], capture_output=True, timeout=120)
    try:
        from PIL import Image, ImageChops
        image = Image.open(output).convert("RGB")
        background = Image.new("RGB", image.size, image.getpixel((5, image.height - 5)))
        box = ImageChops.difference(image, background).getbbox()
        if box:
            image.crop((0, 0, image.width, min(image.height, box[3] + 24))).save(output)
    except ImportError:
        pass


if __name__ == "__main__":
    png = "--png" in sys.argv
    for language in ("en", "ar"):
        path, failures = build(language, png)
        print(path)
        for failure in failures:
            print("  refused:", failure)
