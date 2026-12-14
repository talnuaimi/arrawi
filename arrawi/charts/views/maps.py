"""Maps: dots where the data has a longitude and a latitude, or countries shaded by a number.

A plain outline of the world's countries is drawn behind (arrawi/charts/world.json, from Natural Earth, public
domain), so a page with a map works with no connection. It is an outline, not a street map: a dot is placed by its
own longitude and latitude, and a country is found by its name or code. A city name alone is not a place Arrawi can
find, so cities need their longitude and latitude in the data.

Which columns are used is read from the one record of what each column holds (arrawi/kinds.py): the documentation's
dataType when there is one, otherwise the column's name and values together.
"""
import functools
import json
import os
import re
import unicodedata

import pandas as pd

from .. import language
from ... import words
from ...kinds import of_values
from ..colours import at_value, group_colours
from ..language import NumberFormat
from ..plan import ChartProblem
from .common import categories, need_column, need_kind, numbers

NAMES = ["map"]
PANELS = False
WORLD_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "world.json")
WHOLE_WORLD_FROM = (140, 90)   # a box wider or taller than this many degrees is most of the world: all of it is drawn
EDGE_STEPS = 12                 # the edge of the part of the world shown is followed in this many steps a side
ROUGH_BELOW = 3               # degrees: closer in than this, the outline of countries is too rough to trust for detail


@functools.lru_cache(maxsize=1)
def world():
    """The countries' outlines, and every name and code each one is known by."""
    with open(WORLD_FILE, encoding="utf-8") as file:
        features = json.load(file)["features"]
    names = {}
    for codes in (True, False):                              # every country's codes first: BH is Bahrain, not a short way to write another
        for feature in features:
            for name in feature["properties"]["names"]:
                if bool(re.fullmatch(r"[A-Z]{2,3}", name)) == codes:
                    names.setdefault(_plain(name), feature["id"])
    for code, others in (words.WORDS.get("country_other_names") or {}).items():       # the names people use that the source does not list
        for name in others:
            names[_plain(name)] = code
    for feature in features:                                 # a country's own code and main names win over another's other name
        for name in (feature["id"], feature["properties"]["name"], feature["properties"]["name_ar"]):
            names[_plain(name)] = feature["id"]
    return features, names


def _plain(name):
    """A country's name as it is compared: no capitals, accents, dots or "the"; the Arabic alef written one way."""
    text = unicodedata.normalize("NFKD", str(name)).lower()
    text = "".join(letter for letter in text if not unicodedata.combining(letter))
    for letter in "أإآ":
        text = text.replace(letter, "ا")
    text = re.sub(r"[^\w\s]", "", text.replace("&", " and ").replace("-", " "))
    return re.sub(r"\s+", " ", re.sub(r"^(the|ال)\s+", "", text.strip())).strip()


def _box(geometry):
    points = [point for polygon in geometry["coordinates"] for point in polygon[0]]
    return min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)


def _held(canvas, table, column):
    """What a column holds: the documentation's dataType first, then its name and values."""
    entry = (canvas.documentation or {}).get(column)
    said = words.data_type(entry.get("dataType")) if isinstance(entry, dict) else None
    return said or of_values(column, table[column])


def fill(plan, table, kinds):
    return plan                                             # the columns are found in prepare, where the documentation is at hand


def _find(plan, table, kinds, canvas):
    """Fill in the columns the plan leaves out: longitude and latitude for dots, or the column of countries."""
    held = {column: _held(canvas, table, column) for column in table.columns}
    if plan.x is None and plan.y is None:
        longitude = next((c for c in table.columns if held[c] == "longitude"), None)
        latitude = next((c for c in table.columns if held[c] == "latitude"), None)
        if longitude and latitude:
            plan.x, plan.y = longitude, latitude
        else:
            plan.y = next((c for c in table.columns if held[c] == "country"), None)
    if plan.y is None or (plan.x is not None and plan.y is None):
        raise ChartProblem("a map needs a longitude and a latitude column (one dot for each row), or a column of countries "
                           "(each country shaded by a number). This result has neither. Name them with x= and y=, "
                           "or give the columns a dataType in the documentation: longitude, latitude or country.")
    used = {plan.x, plan.y, plan.breakdown, plan.point_labels}
    if plan.value is None:
        plan.value = next((c for c in table.columns if kinds[c] == "N" and c not in used and held[c] not in ("latitude", "longitude")), None)
    return held


def prepare(plan, table, kinds, canvas):
    _find(plan, table, kinds, canvas)
    if plan.value is not None:
        need_kind(table, kinds, plan.value, "value", ("N",), "numbers")
    return _dots(plan, table, kinds, canvas) if plan.x is not None else _countries(plan, table, kinds, canvas)


def _dots(plan, table, kinds, canvas):
    need_column(table, plan.x, "x")
    need_column(table, plan.y, "y")
    frame = pd.DataFrame({"lon": numbers(table, plan.x), "lat": numbers(table, plan.y)}, index=table.index)
    if plan.value is not None:
        frame["size"] = numbers(table, plan.value)
        if (frame["size"].dropna() < 0).any():
            raise ChartProblem(f"value={plan.value!r} has numbers below zero, and the size of a dot cannot be negative.")
    if plan.breakdown:
        need_column(table, plan.breakdown, "breakdown")
        frame["group"] = categories(table, plan.breakdown, kinds, canvas.lang)[0]
    total = len(frame)
    frame = frame.dropna(subset=["lon", "lat"] + (["size"] if "size" in frame else []))
    outside = ~(frame["lon"].between(-180, 180) & frame["lat"].between(-90, 90))
    if outside.all() and len(frame):
        raise ChartProblem(f"{plan.x!r} and {plan.y!r} do not hold longitudes (-180 to 180) and latitudes (-90 to 90), so the rows cannot be put on a map.")
    frame = frame[~outside]
    if len(frame) < total:
        gone = total - len(frame)
        plan.notes.append(canvas.words["dropped"].format(count=gone, s="" if gone == 1 else "s"))
    if frame.empty:
        raise ChartProblem("no row has both a longitude and a latitude, so there is nothing to put on the map.")
    groups = list(dict.fromkeys(frame["group"])) if "group" in frame else []
    most = int(canvas.style["most_points"])                  # the same limit as a scatter, from the style file
    if len(frame) > most:
        shown = frame.sample(most, random_state=1).sort_index()
        plan.notes.append(canvas.words["sample"].format(shown=len(shown), total=len(frame)))
        frame = shown
    if "size" in frame:
        canvas.fmt = NumberFormat(frame["size"], canvas.lang, plan.unit, plan.decimals, canvas.short, canvas.style.thousands_letter)
        low, high = canvas.fmt.text(float(frame["size"].min())), canvas.fmt.text(float(frame["size"].max()))
        plan.notes.append((f"Dot size: {plan.value}, from {language.plain(low)} to {language.plain(high)}." if canvas.lang != "ar"
                           else language.shown(f"حجم النقطة: {plan.value}، من {language.plain(low)} إلى {language.plain(high)}.")))
    left, right = _arc(frame["lon"])
    span = max((right - left) % 360, float(frame["lat"].max() - frame["lat"].min()), 0.02)
    pad = span * 0.08
    if span < ROUGH_BELOW:
        plan.notes.append("The outline behind is rough at this scale: it is a map of countries, not of streets." if canvas.lang != "ar"
                          else language.shown("الحدود في الخلفية تقريبية عند هذا المقياس: إنها خريطة دول لا خريطة شوارع."))
    wide = (right - left) % 360 + 2 * pad > WHOLE_WORLD_FROM[0] or float(frame["lat"].max() - frame["lat"].min()) + 2 * pad > WHOLE_WORLD_FROM[1]
    frame.attrs.update(mode="dots", groups=groups, box=None if wide else (
        _turn(left - pad), max(-90.0, float(frame["lat"].min()) - pad), _turn(right + pad), min(90.0, float(frame["lat"].max()) + pad)))
    if groups:
        frame.attrs["key_names"] = groups
    return frame


def _countries(plan, table, kinds, canvas):
    need_column(table, plan.y, "y")
    if plan.value is None:
        raise ChartProblem("a map of countries shades each country by a number, and this result has no column of numbers. Name one with value=.")
    features, known = world()
    frame = pd.DataFrame({"name": table[plan.y], "value": numbers(table, plan.value)}).dropna(subset=["name"])
    frame["id"] = [known.get(_plain(name)) for name in frame["name"]]
    lost = [str(name) for name in dict.fromkeys(frame.loc[frame["id"].isna(), "name"])]
    empty = [str(name) for name in dict.fromkeys(frame.loc[frame["id"].notna() & frame["value"].isna(), "name"])]
    frame = frame.dropna(subset=["id", "value"])
    if frame.empty:
        raise ChartProblem(f"none of the names in {plan.y!r} is a country Arrawi knows ({', '.join(lost[:5])}), so there is nothing to shade. "
                           "A map of countries needs country names or codes; places inside a country need a longitude and a latitude.")
    twice = frame["id"][frame["id"].duplicated()].unique()
    if len(twice):
        name = frame.loc[frame["id"] == twice[0], "name"].iloc[0]
        raise ChartProblem(f"{name!r} has more than one row, and a map shades each country by one number. Ask for one row for each country.")
    if lost:
        shown = ", ".join(lost[:4]) + (" ..." if len(lost) > 4 else "")
        plan.notes.append(f"Not on the map ({len(lost)}): {shown}." if canvas.lang != "ar" else language.shown(f"ليست على الخريطة ({len(lost)}): {shown}."))
    if empty:                                               # a country with no number is left unshaded, and said
        shown = ", ".join(empty[:4]) + (" ..." if len(empty) > 4 else "")
        plan.notes.append(f"No number, so not shaded ({len(empty)}): {shown}." if canvas.lang != "ar"
                          else language.shown(f"بلا رقم، فلم تُلوَّن ({len(empty)}): {shown}."))
    canvas.fmt = NumberFormat(frame["value"], canvas.lang, plan.unit, plan.decimals, canvas.short, canvas.style.thousands_letter)
    boxes = [_box(f["geometry"]) for f in features if f["id"] in set(frame["id"])]
    box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    wide = box[2] - box[0] > WHOLE_WORLD_FROM[0] or box[3] - box[1] > WHOLE_WORLD_FROM[1]      # most of the world: draw the whole of it
    pad = max(box[2] - box[0], box[3] - box[1]) * 0.1
    frame.attrs.update(mode="countries", groups=[], box=None if wide else (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad))
    return frame


def domains(plan, frame, canvas):
    return {}


def _backdrop(box, style, values=None):
    """The countries to draw behind: those that reach into the part of the world shown, each with its number when it has one."""
    features, _ = world()
    shown = []
    for feature in features:
        if box is None and feature["id"] == "ATA" and not (values and "ATA" in values):
            continue                                         # the whole world without Antarctica, unless the data is about it
        if box is not None:
            left, low, right, high = _box(feature["geometry"])
            beside = (right < box[0] or left > box[2]) if box[0] <= box[2] else (right < box[0] and left > box[2])   # a box may cross 180
            if beside or high < box[1] or low > box[3]:
                continue
        shown.append({"type": "Feature", "geometry": feature["geometry"],
                      "properties": {"id": feature["id"], "value": (values or {}).get(feature["id"])}})
    return shown


def _turn(longitude):
    """A longitude brought back between -180 and 180 (190 is -170)."""
    return (float(longitude) + 180) % 360 - 180


def _arc(longitudes):
    """The shortest stretch of the globe that holds every longitude, as (west end, east end). Places either side of
    the 180 line (179 and -179, two degrees apart) are neighbours: the stretch then runs from 179 east to -179."""
    points = sorted(set(float(v) for v in longitudes))
    if len(points) == 1:
        return points[0], points[0]
    gaps = [(points[(i + 1) % len(points)] - points[i]) % 360 for i in range(len(points))]
    widest = max(range(len(points)), key=lambda i: gaps[i])              # the widest empty stretch is what the map leaves out
    return points[(widest + 1) % len(points)], points[widest]


def _projection(box, margin=0):
    """How the part of the world in the box is laid on the picture. margin: room kept free at each side, in pixels, so
    a dot at the very edge of the box is still drawn whole (half the width of the largest dot)."""
    inside = {"extent": {"expr": f"[[{margin}, {margin}], [width - {margin}, height - {margin}]]"}} if margin else {}
    if box is None:
        return {"type": "equalEarth", **inside}
    width = (box[2] - box[0]) % 360
    middle = _turn(box[0] + width / 2)                       # the map is turned to face the middle of the box, so a box that
    steps = [i / EDGE_STEPS for i in range(EDGE_STEPS + 1)]  # crosses 180 is one piece
    across = [_turn(box[0] + width * step) for step in steps]
    up = [box[1] + (box[3] - box[1]) * step for step in steps]
    # The picture is fitted to the whole edge of the box, not to two of its corners: on a curved map the widest part
    # of a box is not always at a corner (near a pole the bottom edge is wider than the top), and a dot must not fall outside.
    edge = [[x, box[1]] for x in across] + [[x, box[3]] for x in across] + [[box[0], y] for y in up] + [[box[2], y] for y in up]
    fitted = {"type": "Feature", "geometry": {"type": "MultiPoint", "coordinates": edge}}
    return {"type": "mercator" if max(abs(box[1]), abs(box[3])) < 75 else "equalEarth", "rotate": [-middle, 0, 0], "fit": fitted, **inside}


def spec(plan, frame, canvas):
    style, box = canvas.style, frame.attrs["box"]
    land = {"type": "geoshape", "fill": style["faint_colour"], "stroke": style["card_background"], "strokeWidth": 0.6, "clip": True}
    if frame.attrs["mode"] == "countries":
        values = dict(zip(frame["id"], frame["value"].astype(float)))
        low, high = min(values.values()), max(values.values())
        colours = list(style["heatmap_colours"])
        steps = len(colours) - 1
        if high > low and steps:
            stops = [low + (high - low) * i / steps for i in range(steps + 1)]

            def shade(value):
                return at_value(stops, colours, value)
        else:                                               # every country the same number, or a palette of one colour:

            def shade(value):                               # one shade for all, the middle of the palette
                return colours[steps // 2]
        backdrop = _backdrop(box, style, values)
        for feature in backdrop:
            value = feature["properties"]["value"]
            feature["properties"]["fill"] = shade(value) if value is not None else style["faint_colour"]
        ends = [low] if high == low else [low, high]        # the key is made with the same rule as the shading, so they agree
        if high > low and not steps:
            canvas.key = [(f"{language.plain(canvas.fmt.text(low))} {canvas.words['to']} {language.plain(canvas.fmt.text(high))}", shade(low), "square")]
        else:
            canvas.key = [(language.plain(canvas.fmt.text(value)), shade(value), "square") for value in ends]
        layers = [{"data": {"values": backdrop}, "mark": {**land, "fill": None},
                   "encoding": {"fill": {"field": "properties.fill", "type": "nominal", "scale": None}}}]
        return {"width": canvas.width, "height": canvas.height, "projection": _projection(box), "layer": layers}
    count = len(frame)
    dot = {"type": "circle", "opacity": 0.75 if count <= 300 else 0.5, "size": 46 if count <= 300 else 22 if count <= 1200 else 12,
           "stroke": style["card_background"], "strokeWidth": 0.5, "clip": True}
    encoding = {"longitude": {"field": "lon", "type": "quantitative"}, "latitude": {"field": "lat", "type": "quantitative"}}
    groups = frame.attrs["groups"]
    if groups:
        colours = group_colours(groups, style, None, fixed=canvas.colours)
        encoding["color"] = {"field": "group", "type": "nominal", "scale": {"domain": list(colours), "range": list(colours.values())}, "legend": None}
        canvas.key = [(g, colours[g], "circle") for g in groups]
    else:
        dot["color"] = style.get("single_colour") or style["highlight_colour"]
    if "size" in frame:
        biggest = max(90, min(canvas.width, canvas.height) ** 2 / 220)
        encoding["size"] = {"field": "size", "type": "quantitative", "legend": None,
                            "scale": {"domain": [0, float(frame["size"].max()) or 1], "range": [0, biggest], "zero": True}}
        dot["opacity"] = 0.55
        frame = frame.sort_values("size", ascending=False, kind="stable")            # small dots on top of large ones
    rows = frame[[c for c in ("lon", "lat", "size", "group") if c in frame]].to_dict("records")
    layers = [{"data": {"values": _backdrop(box, style)}, "mark": land}, {"data": {"values": rows}, "mark": dot, "encoding": encoding}]
    widest = encoding["size"]["scale"]["range"][1] if "size" in encoding else dot["size"]      # a dot's size is its area
    margin = round(widest ** 0.5 / 2 + dot["strokeWidth"] + 1, 1)
    return {"width": canvas.width, "height": canvas.height, "projection": _projection(box, margin), "layer": layers}
