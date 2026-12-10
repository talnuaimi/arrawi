"""Simulated result tables for tests and the gallery: made-up numbers in the shape of Dubai open data, in English and Arabic.

Every table is made from a fixed seed, so it is the same every run. None of these numbers are real.
"""
import numpy as np
import pandas as pd

AREAS = [("Business Bay", "الخليج التجاري"), ("Marsa Dubai", "مرسى دبي"), ("Al Barsha South Fourth", "البرشاء جنوب الرابعة"),
         ("Jumeirah Village Circle", "قرية جميرا الدائرية"), ("Downtown", "وسط المدينة"), ("Al Furjan", "الفرجان"),
         ("Dubai Hills", "دبي هيلز"), ("Palm Jumeirah", "نخلة جميرا"), ("Arjan", "أرجان"), ("Al Warsan First", "ورسان الأولى"),
         ("Me'aisem First", "معيصم الأولى"), ("Nad Al Sheba", "ند الشبا")]
STATUS = [("Ready", "جاهز"), ("Off-plan", "على الخارطة"), ("Under construction", "قيد الإنشاء")]
ROOMS = [("Studio", "استوديو"), ("1 bedroom", "غرفة واحدة"), ("2 bedrooms", "غرفتان"), ("3 bedrooms", "3 غرف"), ("4+ bedrooms", "4 غرف أو أكثر")]
PROJECTS = [("Creek tower", "برج الخور"), ("Hills villas", "فلل التلال"), ("Marina walk", "ممشى المرسى"), ("Metro link", "وصلة المترو"),
            ("Park phase 2", "الحديقة المرحلة 2"), ("Bay bridge", "جسر الخليج"), ("Sports city", "المدينة الرياضية")]
COLUMNS = {"area": "المنطقة", "sales": "المبيعات", "transactions": "عدد_الصفقات", "price_per_sqm": "سعر_المتر", "size_sqm": "المساحة",
           "status": "الحالة", "month": "الشهر", "gap": "الفرق", "revenue": "الإيرادات", "cost": "التكلفة", "rooms": "الغرف",
           "project": "المشروع", "start": "البداية", "finish": "النهاية", "value": "القيمة", "first_sale": "أول_صفقة", "last_sale": "آخر_صفقة",
           "share": "الحصة", "plot_number": "رقم_القطعة", "year": "السنة", "hour": "الساعة", "price": "السعر", "visits": "الزيارات",
           "plot_code": "رمز_القطعة", "count": "العدد", "average_price": "متوسط_السعر"}


def _name(pair, lang):
    return pair[1] if lang == "ar" else pair[0]


def _columns(frame, lang):
    return frame.rename(columns=COLUMNS) if lang == "ar" else frame


def col(name, lang):
    return COLUMNS.get(name, name) if lang == "ar" else name


def areas(lang, count=8, seed=1, negative=False, scale=1.0):
    rng = np.random.default_rng(seed)
    names = [_name(a, lang) for a in (AREAS * 10)[:count]]
    if count > len(AREAS):
        names = [f"{n} {i // len(AREAS) + 1}" if i >= len(AREAS) else n for i, n in enumerate(names)]
    values = rng.integers(40, 900, size=count).astype(float) * scale
    if negative:
        values = values - 450 * scale
    return _columns(pd.DataFrame({"area": names, "sales": values}), lang)


def tables(lang="en"):
    """Every simulated table, by name: (table, what it tests)."""
    rng = np.random.default_rng(7)
    t = {}
    t["rank"] = (areas(lang, 8), "8 areas and one number")
    t["many"] = (areas(lang, 40, seed=2), "40 categories, more than any card holds")
    t["one_row"] = (areas(lang, 1), "one row")
    t["two_rows"] = (areas(lang, 2), "two rows")
    t["negative"] = (areas(lang, 8, seed=3, negative=True), "values above and below zero")
    neg = areas(lang, 6, seed=4)
    neg[col("sales", lang)] = -neg[col("sales", lang)]
    t["all_negative"] = (neg, "every value below zero")
    zeros = areas(lang, 6, seed=5)
    zeros[col("sales", lang)] = [0, 0, 120, 0, 40, 0]
    t["zeros"] = (zeros, "zeros")
    missing = areas(lang, 7, seed=6)
    missing.loc[2, col("sales", lang)] = np.nan
    missing.loc[4, col("area", lang)] = None
    t["missing"] = (missing, "an empty value and an empty name")
    ties = areas(lang, 6, seed=8)
    ties[col("sales", lang)] = [300, 300, 200, 200, 200, 100]
    t["ties"] = (ties, "ties")
    t["huge"] = (areas(lang, 6, seed=9, scale=4_500_000.0), "billions")
    t["tiny"] = (areas(lang, 6, seed=10, scale=0.000013), "very small numbers")
    long = areas(lang, 6, seed=11)
    long[col("area", lang)] = [n + (" — residential and commercial district, phase 2" if lang == "en" else " — منطقة سكنية وتجارية، المرحلة 2") for n in long[col("area", lang)]]
    t["long_labels"] = (long, "very long names")
    short = areas(lang, 6, seed=12)
    short[col("area", lang)] = ["A", "B", "C", "D", "E", "F"] if lang == "en" else ["أ", "ب", "ج", "د", "هـ", "و"]
    t["short_labels"] = (short, "one-letter names")
    mixed = areas(lang, 6, seed=13)
    mixed[col("area", lang)] = (["Dubai Marina مرسى دبي", "JLT أبراج", "Tower 2 برج", "Zone 15", "منطقة 7B", "Al Quoz 3"])
    t["mixed_direction"] = (mixed, "names that mix Arabic, English and numbers")
    plots = pd.DataFrame({"plot_number": [3451013, 3451027, 6120044, 6120051, 2210008], "sales": [12, 30, 22, 9, 17]})
    t["ids_numbers"] = (_columns(plots, lang), "identifiers that look like numbers")
    codes = pd.DataFrame({"plot_code": ["3451-13", "1001-01", "2210-08", "6120-44"], "sales": [12, 30, 22, 9]})
    t["ids_dates"] = (_columns(codes, lang), "codes that look like dates")
    rooms = pd.DataFrame({"rooms": [_name(r, lang) for r in ROOMS[::-1]], "transactions": [820, 1430, 2210, 3020, 1260]})
    t["ordinal"] = (_columns(rooms, lang), "ordered categories (studio to 4+ bedrooms), given out of order")

    shares = pd.DataFrame({"status": [_name(s, lang) for s in STATUS], "share": [52.0, 33.5, 14.5]})
    t["shares"] = (_columns(shares, lang), "three parts of one whole")
    shares9 = areas(lang, 9, seed=14)
    t["shares_many"] = (shares9, "nine parts of one whole")

    months = pd.date_range("2023-01-01", periods=36, freq="MS")
    sales = 400 + np.cumsum(rng.normal(8, 30, size=36))
    series = pd.DataFrame({"month": months, "sales": sales.round(0)})
    t["monthly"] = (_columns(series, lang), "36 months")
    gaps = series.drop(index=[9, 10, 20]).reset_index(drop=True)
    gaps.loc[25, "sales"] = np.nan
    t["monthly_gaps"] = (_columns(gaps, lang), "months missing from the table, and one empty value")
    lonely = series.copy()
    lonely.loc[[10, 12], "sales"] = np.nan
    t["monthly_lonely"] = (_columns(lonely, lang), "one month with empty months on both sides")
    short_series = pd.DataFrame({"month": pd.date_range("2025-01-01", periods=5, freq="MS"), "sales": [120.0, 135, 128, 150, 162]})
    t["five_months"] = (_columns(short_series, lang), "five months")
    one_point = pd.DataFrame({"month": [pd.Timestamp("2025-03-01")], "sales": [210.0]})
    t["one_month"] = (_columns(one_point, lang), "one month only")
    years = pd.DataFrame({"year": [2019, 2020, 2021, 2022, 2023, 2024], "transactions": [41000, 35000, 61000, 86000, 116000, 169000]})
    t["years"] = (_columns(years, lang), "whole years as numbers")
    hours = pd.DataFrame({"hour": pd.date_range("2025-06-01 00:00", periods=48, freq="h"), "visits": rng.integers(20, 200, size=48)})
    t["hourly"] = (_columns(hours, lang), "48 hours")

    rows = []
    for a in AREAS[:4]:
        level = rng.uniform(200, 600)
        for m in months:
            level += rng.normal(5, 25)
            rows.append({"month": m, "area": _name(a, lang), "sales": round(level)})
    t["monthly_groups"] = (_columns(pd.DataFrame(rows), lang), "36 months for 4 areas (breakdown dimension)")
    rows = []
    for a in AREAS[:12]:
        level = rng.uniform(200, 600)
        for m in months[:24]:
            level += rng.normal(5, 25)
            rows.append({"month": m, "area": _name(a, lang), "sales": round(level)})
    t["monthly_12_groups"] = (_columns(pd.DataFrame(rows), lang), "24 months for 12 areas (too many lines: panels)")
    two = pd.DataFrame({"month": months[:24], "revenue": (900 + np.cumsum(rng.normal(10, 40, 24))).round(), "cost": (700 + np.cumsum(rng.normal(6, 30, 24))).round()})
    t["two_measures"] = (_columns(two, lang), "two number columns over time")
    stacked_time = pd.DataFrame([{"month": m, "status": _name(s, lang), "sales": int(rng.integers(50, 300))} for m in months[:12] for s in STATUS])
    t["monthly_status"] = (_columns(stacked_time, lang), "12 months by 3 statuses")

    n = 300
    status = rng.choice([_name(s, lang) for s in STATUS], size=n, p=[0.5, 0.3, 0.2])
    area = rng.choice([_name(a, lang) for a in AREAS[:6]], size=n)
    size = rng.uniform(40, 400, size=n)
    price = size * rng.uniform(9000, 16000, size=n) / 1000 + rng.normal(0, 300, size=n)
    t["scatter"] = (_columns(pd.DataFrame({"size_sqm": size.round(1), "price": price.round(0), "status": status, "area": area}), lang),
                    "300 sales: size, price, status, area")
    big = 5000
    t["scatter_big"] = (_columns(pd.DataFrame({"size_sqm": rng.uniform(30, 600, big).round(1),
                                               "price": (rng.uniform(30, 600, big) * 12 + rng.normal(0, 900, big)).round(),
                                               "status": rng.choice([_name(s, lang) for s in STATUS], size=big)}), lang), "5,000 points, more than the 1,000 drawn")
    named = pd.DataFrame({"area": [_name(a, lang) for a in AREAS], "transactions": rng.integers(200, 4000, size=12),
                          "price_per_sqm": rng.integers(9000, 32000, size=12), "sales": rng.integers(50, 900, size=12) * 1e6})
    t["named_points"] = (_columns(named, lang), "12 named areas with three numbers (bubble)")
    flat = pd.DataFrame({"size_sqm": [100.0] * 5, "price": [1.0, 2, 3, 4, 5]})
    t["scatter_flat"] = (_columns(flat, lang), "one column never changes")

    start = pd.Timestamp("2025-01-15")
    projects = []
    for i, p in enumerate(PROJECTS):
        s = start + pd.Timedelta(days=int(rng.integers(0, 200)))
        projects.append({"project": _name(p, lang), "start": s, "finish": s + pd.Timedelta(days=int(rng.integers(20, 300)))})
    t["intervals"] = (_columns(pd.DataFrame(projects), lang), "7 projects with a start and a finish")

    prices = np.concatenate([rng.lognormal(7.2, 0.35, 1800), rng.lognormal(8.3, 0.2, 200)]).round()
    t["histogram"] = (_columns(pd.DataFrame({"price": prices}), lang), "2,000 prices")
    t["histogram_same"] = (_columns(pd.DataFrame({"price": [500.0] * 20}), lang), "every value the same")

    heat = pd.DataFrame([{"area": _name(a, lang), "month": m, "transactions": int(rng.integers(5, 400))} for a in AREAS[:8] for m in months[:12]])
    t["heatmap"] = (_columns(heat, lang), "8 areas by 12 months")
    heat_small = pd.DataFrame([{"rooms": _name(r, lang), "status": _name(s, lang), "transactions": int(rng.integers(5, 400))} for r in ROOMS for s in STATUS])
    t["heatmap_small"] = (_columns(heat_small, lang), "5 room types by 3 statuses")
    grouped = pd.DataFrame([{"area": _name(a, lang), "status": _name(s, lang), "sales": int(rng.integers(20, 500))} for a in AREAS[:6] for s in STATUS])
    t["grouped"] = (_columns(grouped, lang), "6 areas by 3 statuses")

    t["number"] = (_columns(pd.DataFrame({"sales": [1_284_500_000.0], "transactions": [16_842]}), lang), "one number and its count")
    t["date_range"] = (_columns(pd.DataFrame({"first_sale": [pd.Timestamp("2025-08-03")], "last_sale": [pd.Timestamp("2026-09-11")]}), lang), "first and last dates")
    return t
