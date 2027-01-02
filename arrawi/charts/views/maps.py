"""Maps: dots where the data has a longitude and a latitude or the names of cities, or countries shaded by a number.

A plain outline of the world's countries is drawn behind (arrawi/charts/world.json, from Natural Earth, public
domain), so a page with a map works with no connection. It is an outline, not a street map: a dot is placed by its
own longitude and latitude, a city by its name (arrawi/charts/cities.json, about 7,300 larger cities, also from Natural
Earth), and a country by its name or code. Places inside a city are not found by name: they need their longitude and
latitude in the data.

Which columns are used is read from the one record of what each column holds (arrawi/kinds.py): the documentation's
dataType when there is one, otherwise the column's name and values together.
"""
import math

import pandas as pd

from .. import language
from ... import words
from ...kinds import of_values
from ..colours import at_value, group_colours, mixed
from ..language import NumberFormat
from ..places import cities, countries_of, country_name, find_city, share_found, world
from ..layout import most_point_labels
from ..plan import ChartProblem
from ..style import DEFAULTS
from .common import categories, need_column, need_kind, numbers

NAMES = ["map"]
PANELS = False
WHOLE_WORLD_FROM = (140, 90)   # a box wider or taller than this many degrees is most of the world: all of it is drawn
EDGE_STEPS = 12                 # the edge of the part of the world shown is followed in this many steps a side
CITY_SPAN = 4                 # degrees: a map of cities shows at least this much around them, so the coast and borders place them
LARGEST_SHARE = 73             # the largest bubble: the picture's shorter side, squared, over this
LEAST_AREA = 24               # the smallest bubble when the number goes below zero, so a zero is still seen
LEAST_TINT = 0.25             # how much of its colour the country nearest zero has, when the numbers go below zero
ROUGH_BELOW = 3               # degrees: closer in than this, the outline of countries is too rough to trust for detail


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
    """Fill in the columns the plan leaves out: longitude and latitude for dots, or the column of cities or countries. A
    column is taken for one of these only when its name or its documentation says so: a column of customers called Sydney
    and Austin is not a column of cities. Any column of names can be given with y=.
    Returns "dots", "cities" or "countries", and the column of countries: it says which city is meant."""
    held = {column: _held(canvas, table, column) for column in table.columns}
    if "C" in (kinds.get(plan.x), kinds.get(plan.y)) and plan.x is not None:       # the column of places given as x, or a number beside it
        plan.y, other = (plan.x, plan.y) if kinds.get(plan.x) == "C" and not (kinds.get(plan.y) == "C" and held.get(plan.y) and not held.get(plan.x)) \
            else (plan.y, plan.x)
        plan.x = None
        if kinds.get(other) == "N" and held.get(other) not in ("latitude", "longitude"):
            if plan.value not in (None, other):
                raise ChartProblem(f"a map shows one number, and this names two: {other!r} and value={plan.value!r}. Give one of them.")
            plan.value = other
    for role in ("x", "y"):                                  # a number alone: what the map shows, and never half of a place
        alone = getattr(plan, role)
        if (plan.x is None) != (plan.y is None) and kinds.get(alone) == "N" and held.get(alone) not in ("latitude", "longitude") and plan.value in (None, alone):
            plan.value = alone
            setattr(plan, role, None)
    city = next((c for c in table.columns if held[c] == "city" and kinds[c] == "C"), None) or next(
        (c for c in table.columns if held[c] is None and kinds[c] == "C" and words.column_says(c, "emirate")), None)
    country = next((c for c in table.columns if held[c] == "country" and kinds[c] == "C"), None)
    chosen = plan.y is not None
    if plan.x is None and plan.y is None:
        longitude = next((c for c in table.columns if held[c] == "longitude"), None)
        latitude = next((c for c in table.columns if held[c] == "latitude"), None)
        if longitude and latitude:
            plan.x, plan.y = longitude, latitude
        else:
            plan.y = city or country
    if plan.y is None:
        raise ChartProblem("a map needs a longitude and a latitude column (one dot for each row), a column of cities, or a column of countries "
                           "(each country shaded by a number). No column of this result says it is one of these. If one is, name it "
                           "(y=\"the column of cities\", or x= and y= for a longitude and a latitude), "
                           "or give it a dataType in the documentation: longitude, latitude, city or country.")
    used = {plan.x, plan.y, plan.breakdown, plan.point_labels}
    if plan.value is None:
        plan.value = next((c for c in table.columns if kinds[c] == "N" and c not in used and held[c] not in ("latitude", "longitude")), None)
    if plan.x is not None:
        return "dots", None
    need_column(table, plan.y, "y")
    in_cities, in_countries = share_found(table[plan.y])
    again = chosen and plan.y == country and "y" not in (plan.given or [])       # the same map, drawn again after another change
    if city and country and (again or not chosen and not in_cities):
        unknown = not share_found(table[city])[0]
        why = f": no city in {city!r} was found" if unknown else ""
        plan.notes.append(f"Countries, not cities{why}. Each country is shaded by the number of its city." if canvas.lang != "ar" else
                          "الخريطة بالدول لا بالمدن" + (": لم يُعثر على أي مدينة." if unknown else ".") + " لُوّنت كل دولة برقم مدينتها.")
        plan.y = country                                     # none of the cities is known: the countries can be
        return "countries", None
    said = held.get(plan.y)
    if said == "city" and (in_cities or not in_countries) or said != "country" and in_cities > in_countries:
        return "cities", country if country != plan.y else None
    return "countries", None


def prepare(plan, table, kinds, canvas):
    kind, country = _find(plan, table, kinds, canvas)
    if plan.value is not None:
        need_kind(table, kinds, plan.value, "value", ("N",), "numbers")
    if kind == "countries":
        return _countries(plan, table, kinds, canvas)
    table = table.reset_index(drop=True)                     # tables put together can have two rows of one number
    return _dots(plan, table, kinds, canvas) if kind == "dots" else _cities(plan, table, kinds, canvas, country)


def _listed(names, most=4):
    return ", ".join(names[:most]) + (" ..." if len(names) > most else "")


def _cities(plan, table, kinds, canvas, country):
    """One dot for each city, found by its name."""
    arabic = canvas.lang == "ar"
    named = table[[isinstance(name, str) and bool(name.strip()) for name in table[plan.y]]]
    if len(named) < len(table):
        gone = len(table) - len(named)
        plan.notes.append(canvas.words["dropped"].format(count=gone, s="" if gone == 1 else "s"))
    if named.empty:
        raise ChartProblem(f"{plan.y!r} has no names in it, so there is nothing to put on the map.")
    rows, lost, several, seen = [], [], [], {}
    beside = dict(zip(named.index, countries_of(named[country]))) if country else {}
    for index, name in named[plan.y].items():
        place, same_name = find_city(str(name), beside.get(index))
        if place is None:
            lost.append(str(name))
            continue
        spot = (place.lon, place.lat)
        if spot in seen:
            again = f" ({seen[spot]} and {name} are one city)" if seen[spot] != str(name) else ""
            raise ChartProblem(f"{str(name)!r} has more than one row{again}, and a map draws one dot for each city. Ask for one row for each city.")
        seen[spot] = str(name)
        if same_name > 1:
            several.append(f"{name} ({country_name(place.country, canvas.lang)})")
        rows.append((index, place.lon, place.lat, language.shown(str(name))))
    lost = list(dict.fromkeys(lost))
    if not rows:
        raise ChartProblem(f"none of the names in {plan.y!r} is a city or a country Arrawi knows ({_listed(lost, 5)}), so there is nothing to put on the map. "
                           f"It finds about {round(len(cities()[0]), -2):,} larger cities by name; any other place needs a longitude and a latitude.")
    frame = pd.DataFrame(rows, columns=["row", "lon", "lat", "name"]).set_index("row")
    if plan.value is not None:
        frame["size"] = numbers(table, plan.value)
    if plan.breakdown:
        need_column(table, plan.breakdown, "breakdown")
        frame["group"] = categories(table, plan.breakdown, kinds, canvas.lang)[0]
    if lost:
        plan.notes.append(f"Not on the map ({len(lost)}): {_listed(lost)}." if not arabic else language.shown(f"ليست على الخريطة ({len(lost)}): {_listed(lost)}."))
    if several:
        plan.notes.append(f"More than one city has this name; the largest is drawn: {_listed(several)}." if not arabic
                          else language.shown(f"أكثر من مدينة بهذا الاسم، والمرسومة هي الأكبر: {_listed(several)}."))
    if "size" in frame and frame["size"].isna().all():
        raise ChartProblem(f"no city on the map has a number in {plan.value!r}, so there is nothing to draw.")
    frame = _drawn(plan, frame, canvas, at_least=CITY_SPAN)
    _say_unnamed(plan, frame, canvas)                        # tried now, so the picture leaves room for the line
    return frame


def _dots(plan, table, kinds, canvas):
    need_column(table, plan.x, "x")
    need_column(table, plan.y, "y")
    frame = pd.DataFrame({"lon": numbers(table, plan.x), "lat": numbers(table, plan.y)}, index=table.index)
    if plan.value is not None:
        frame["size"] = numbers(table, plan.value)
    if plan.breakdown:
        need_column(table, plan.breakdown, "breakdown")
        frame["group"] = categories(table, plan.breakdown, kinds, canvas.lang)[0]
    return _drawn(plan, frame, canvas)


def _drawn(plan, frame, canvas, at_least=0.02):
    """The dots to draw, from their longitudes and latitudes, and the part of the world to draw behind them: at least
    at_least degrees of it."""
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
    signed = "size" in frame and bool((frame["size"] < 0).any())                # the size then ignores the sign, and the colour shows it
    if signed and "group" in frame:
        raise ChartProblem(f"{plan.value!r} has numbers below zero, so the colour of each dot shows its side of zero, and breakdown={plan.breakdown!r} needs "
                           "the colour too. Leave breakdown= out, or use a bar chart.")
    groups = list(dict.fromkeys(frame["group"])) if "group" in frame else []
    most = int(canvas.style["most_points"])                  # the same limit as a scatter, from the style file
    if len(frame) > most:
        ends = frame.loc[sorted({frame["size"].idxmin(), frame["size"].idxmax()})] if signed else frame.iloc[:0]        # the lowest and the highest are always drawn
        shown = pd.concat([frame.drop(index=ends.index).sample(most - len(ends), random_state=1), ends]).sort_index()
        plan.notes.append(canvas.words["sample"].format(shown=len(shown), total=len(frame)))
        frame = shown
    if "size" in frame:
        canvas.fmt = NumberFormat(frame["size"], canvas.lang, plan.unit, plan.decimals, canvas.short, canvas.style.thousands_letter)
        low, high = canvas.fmt.text(float(frame["size"].min())), canvas.fmt.text(float(frame["size"].max()))
        if not signed:
            said, said_ar = f"Dot size: {plan.value}, from {language.plain(low)} to {language.plain(high)}.", f"حجم النقطة: {plan.value}، من {language.plain(low)} إلى {language.plain(high)}."
        else:
            said = f"Dot size: {plan.value}, how far it is from zero. Dot colour: below zero or above. From {language.plain(low)} to {language.plain(high)}."
            said_ar = f"حجم النقطة: {plan.value}، أي بُعد الرقم عن الصفر. لون النقطة: دون الصفر أو فوقه. من {language.plain(low)} إلى {language.plain(high)}."
            frame = frame.assign(signed=frame["size"], size=frame["size"].abs())
        plan.notes.append(said if canvas.lang != "ar" else language.shown(said_ar))
    left, right = _arc(frame["lon"])
    reach = max((right - left) % 360, float(frame["lat"].max() - frame["lat"].min()))
    span = max(reach, at_least)
    pad = max(span * 0.08, (at_least - reach) / 2 if "name" in frame else 0)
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
    features, _ = world()
    frame = pd.DataFrame({"name": table[plan.y], "value": numbers(table, plan.value)}).dropna(subset=["name"])
    frame["id"] = countries_of(frame["name"])
    lost = [str(name) for name in dict.fromkeys(frame.loc[frame["id"].isna(), "name"])]
    empty = [str(name) for name in dict.fromkeys(frame.loc[frame["id"].notna() & frame["value"].isna(), "name"])]
    frame = frame.dropna(subset=["id", "value"])
    if frame.empty:
        raise ChartProblem(f"none of the names in {plan.y!r} is a country Arrawi knows ({', '.join(lost[:5])}), so there is nothing to shade. "
                           "A map of countries needs country names or codes; a place that is not a city or a country needs a longitude and a latitude.")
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
    if (frame["value"] < 0).any():
        plan.notes.append(f"Shaded by {plan.value}: one colour below zero, another above, paler nearer zero." if canvas.lang != "ar"
                          else language.shown(f"اللون حسب {plan.value}: لون لما دون الصفر ولون لما فوقه، والأفتح أقرب إلى الصفر."))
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


def _side_colours(style):
    """The colours of a number below zero, of zero and of a number above it."""
    usual = DEFAULTS["diverging_colours"]
    colours = style["diverging_colours"] if len(set(style["diverging_colours"])) > 1 else usual
    return colours[0], colours[len(colours) // 2] if len(colours) % 2 else usual[1], colours[-1]        # an even list has no middle of its own


def _two_sided(values, style):
    """A function from a number to its shade: one colour below zero, another above, and the same step from zero is as
    strong on either side. A number just off zero already has some of its colour, so its side can be seen."""
    below, zero, above = _side_colours(style)
    reach = max(abs(value) for value in values)

    def shade(value):
        return zero if not value else mixed(zero, below if value < 0 else above, LEAST_TINT + (1 - LEAST_TINT) * abs(value) / reach)
    return shade


def _side_key(frame, canvas, colours):
    """The colour key of numbers on both sides of zero: each side there is, with how far it goes."""
    low, high = float(frame["signed"].min()), float(frame["signed"].max())
    nought = language.plain(canvas.fmt.text(0.0))
    arabic, key = canvas.lang == "ar", []
    for there, name, until, end, colour in ((low < 0, "دون الصفر" if arabic else "Below zero", "حتى" if arabic else "down to", low, colours[0]),
                                            (bool((frame["signed"] == 0).any()), "صفر" if arabic else "Zero", "", 0.0, colours[1]),
                                            (high > 0, "فوق الصفر" if arabic else "Above zero", "حتى" if arabic else "up to", high, colours[2])):
        if there:
            written = language.plain(canvas.fmt.text(end))
            far = end and written.lstrip("-\u2212") != nought          # an end that rounds to 0 is not written as 0
            key.append((f"{name}{'،' if arabic else ','} {until} {written}" if far else name, colour, "circle"))
    return key


def spec(plan, frame, canvas):
    style, box = canvas.style, frame.attrs["box"]
    land = {"type": "geoshape", "fill": style["faint_colour"], "stroke": style["card_background"], "strokeWidth": 0.6, "clip": True}
    if frame.attrs["mode"] == "countries":
        values = dict(zip(frame["id"], frame["value"].astype(float)))
        low, high = min(values.values()), max(values.values())
        colours = list(style["heatmap_colours"])
        steps = len(colours) - 1
        if low < 0:
            shade = _two_sided(values.values(), style)
        elif high > low and steps:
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
            feature["properties"]["line"] = style["muted_colour"] if low < 0 and value == 0 else style["card_background"]      # zero is as pale as land with no data
        backdrop.sort(key=lambda feature: feature["properties"]["line"] == style["muted_colour"])      # no neighbour is drawn over the edge
        ends = [low] if high == low else [low, high]        # the key is made with the same rule as the shading, so they agree
        if low < 0:
            nought, near = language.plain(canvas.fmt.text(0.0)), ("أقل من 0", "أكثر من 0") if canvas.lang == "ar" else ("below 0", "above 0")
            named = [(value, language.plain(canvas.fmt.text(value))) for value in sorted({low, 0.0, high})]
            canvas.key = [(near[value > 0] if value and text.lstrip("-\u2212") == nought else text, shade(value), "square") for value, text in named]
        elif high > low and not steps:
            canvas.key = [(f"{language.plain(canvas.fmt.text(low))} {canvas.words['to']} {language.plain(canvas.fmt.text(high))}", shade(low), "square")]
        else:
            canvas.key = [(language.plain(canvas.fmt.text(value)), shade(value), "square") for value in ends]
        layers = [{"data": {"values": backdrop}, "mark": {**land, "fill": None},
                   "encoding": {"fill": {"field": "properties.fill", "type": "nominal", "scale": None},
                                "stroke": {"field": "properties.line", "type": "nominal", "scale": None}}}]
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
    elif "signed" in frame:
        below, zero, above = _side_colours(style)
        frame = frame.assign(fill=[below if value < 0 else above if value > 0 else zero for value in frame["signed"]])
        encoding["color"] = {"field": "fill", "type": "nominal", "scale": None, "legend": None}
        canvas.key = _side_key(frame, canvas, (below, zero, above))
    else:
        dot["color"] = style.get("single_colour") or style["highlight_colour"]
    if "size" in frame:
        biggest = _largest(canvas)
        encoding["size"] = {"field": "size", "type": "quantitative", "legend": None,
                            "scale": {"domain": [0, float(frame["size"].max()) or 1], "range": [0, biggest], "zero": True}}
        dot["opacity"] = 0.55
        if "signed" in frame:
            frame = frame.assign(area=[max(LEAST_AREA, biggest * value / float(frame["size"].max())) for value in frame["size"]])
            encoding["size"] = {"field": "area", "type": "quantitative", "legend": None, "scale": None}
            dot.update(opacity=0.75, stroke=style["muted_colour"])                   # an edge, so the pale dot of a zero is still seen
        frame = frame.sort_values("size", ascending=False, kind="stable")            # small dots on top of large ones
    rows = frame[[c for c in ("lon", "lat", "size", "group", "signed", "area", "fill") if c in frame]].to_dict("records")
    layers = [{"data": {"values": _backdrop(box, style)}, "mark": land}, {"data": {"values": rows}, "mark": dot, "encoding": encoding}]
    widest = biggest if "size" in encoding else dot["size"]      # a dot's size is its area
    margin = round(widest ** 0.5 / 2 + dot["strokeWidth"] + 1, 1)
    if "name" in frame:
        margin = max(margin, 2 * style.px("axis_label_size"))
        _say_unnamed(plan, frame, canvas)
        layers += _name_layers(frame, canvas)
    return {"width": canvas.width, "height": canvas.height, "projection": _projection(box, margin), "layer": layers}


def _flat(kind, longitude, latitude):
    """A place on the flat map, before it is fitted to the picture: the two projections a map is drawn with."""
    across, up = math.radians(longitude), math.radians(max(-89.0, min(89.0, latitude)))
    if kind == "mercator":
        return across, -math.log(math.tan(math.pi / 4 + up / 2))
    a1, a2, a3, a4 = 1.340264, -0.081106, 0.000893, 0.003796                     # Equal Earth (Savric, Patterson and Jenny, 2018)
    turn = math.asin(math.sqrt(3) / 2 * math.sin(up))
    t2 = turn * turn
    t6 = t2 ** 3
    return (2 * across * math.cos(turn) / (math.sqrt(3) * (a1 + 3 * a2 * t2 + t6 * (7 * a3 + 9 * a4 * t2))),
            -turn * (a1 + a2 * t2 + t6 * (a3 + a4 * t2)))


def _on_picture(box, canvas, margin):
    """A function from (longitude, latitude) to where that place falls on the picture, in pixels."""
    projection = _projection(box, margin)
    kind, turned = projection["type"], projection.get("rotate", [0])[0]
    if box is None:                                          # the whole world is fitted to the land drawn
        edge = [point for f in _backdrop(None, canvas.style) for polygon in f["geometry"]["coordinates"] for point in polygon[0]]
    else:
        edge = projection["fit"]["geometry"]["coordinates"]
    points = [_flat(kind, _turn(x + turned), y) for x, y in edge]
    if box is not None:                                      # the two sides of the box, not turned round when it is 360 wide
        half = math.radians(((box[2] - box[0]) % 360) / 2)
        points += [_flat(kind, sign * math.degrees(half), y) for sign in (-1, 1) for y in (box[1], box[3])]
    left, right = min(p[0] for p in points), max(p[0] for p in points)
    top, bottom = min(p[1] for p in points), max(p[1] for p in points)
    scale = min((canvas.width - 2 * margin) / max(right - left, 1e-9), (canvas.height - 2 * margin) / max(bottom - top, 1e-9))

    def place(longitude, latitude):
        x, y = _flat(kind, _turn(longitude + turned), latitude)
        return canvas.width / 2 + (x - (left + right) / 2) * scale, canvas.height / 2 + (y - (top + bottom) / 2) * scale
    return place


def _largest(canvas):
    """The area of the largest bubble. Areas start at zero, so twice the number is twice the bubble: close numbers look
    close, and the number beside each name tells them apart."""
    return max(90, min(canvas.width, canvas.height) ** 2 / LARGEST_SHARE)


def _numbers_beside(frame, canvas):
    """{row: the name with its number}, for a map whose dots show one."""
    if "size" not in frame:
        return {}
    values = frame["signed"] if "signed" in frame else frame["size"]
    return {row: f"{name} {canvas.fmt.text(float(value))}" for row, name, value in zip(frame.index, frame["name"], values)}


def _placed(frame, canvas):
    """({row: (dx, dy, align, text)} for the names that fit, [the names that do not]). The largest dot is named first, with its
    number where there is room for both. A name
    goes above, below, beside or at a corner of its own dot, where it touches no other name and no other dot: a name over the
    wrong dot is worse than no name."""
    size, widest = canvas.style.px("axis_label_size"), _largest(canvas) if "size" in frame else 46
    where = _on_picture(frame.attrs["box"], canvas, max(widest ** 0.5 / 2 + 1.5, 2 * size))
    highest = (float(frame["size"].max()) or 1) if "size" in frame else 1
    dots = {}
    for row, lon, lat, value in zip(frame.index, frame["lon"], frame["lat"], frame["size"] if "size" in frame else [1] * len(frame)):
        dots[row] = (*where(lon, lat), max(LEAST_AREA if "signed" in frame else 0, widest * float(value) / highest) ** 0.5 / 2)
    ordered = frame.sort_values("size", ascending=False, kind="stable") if "size" in frame else frame
    taken, named, left_out, full = [], {}, [], _numbers_beside(frame, canvas)
    for row, name in zip(ordered.index, ordered["name"]):
        x, y, radius = dots[row]
        high = size * 1.1
        tries = [(0, -(radius + size * 0.75), "center"), (0, radius + size * 0.75, "center"), (radius + 3, 0, "left"), (-(radius + 3), 0, "right")]
        slant = radius * 0.7 + 2
        tries += [(slant, -slant - size * 0.4, "left"), (-slant, -slant - size * 0.4, "right"), (slant, slant + size * 0.4, "left"), (-slant, slant + size * 0.4, "right")]
        for text, dx, dy, align in [(text, *spot) for text in dict.fromkeys((full.get(row, name), name)) for spot in tries]:
            wide = len(language.plain(text)) * size * 0.56 + 4
            start = x + dx - (wide / 2 if align == "center" else wide if align == "right" else 0)
            box = (start, y + dy - high / 2, start + wide, y + dy + high / 2)
            if box[0] < 0 or box[1] < 0 or box[2] > canvas.width or box[3] > canvas.height or len(named) >= most_point_labels(canvas.size) * 2:
                continue
            if any(box[0] < t[2] and t[0] < box[2] and box[1] < t[3] and t[1] < box[3] for t in taken):
                continue
            if any(math.hypot(ox - max(box[0], min(ox, box[2])), oy - max(box[1], min(oy, box[3]))) < r + 1
                   for other, (ox, oy, r) in dots.items() if other != row):
                continue
            taken.append(box)
            named[row] = (round(dx, 1), round(dy, 1), align, text)
            break
        else:
            left_out.append(language.plain(full.get(row, name)))
    return named, left_out


def _say_unnamed(plan, frame, canvas):
    """One line for the cities whose names have no room; taken back when the final picture has room for all of them."""
    start = "أسماء لا مكان لها على الخريطة" if canvas.lang == "ar" else "No room for the name of"
    plan.notes[:] = [note for note in plan.notes if start not in note]
    left_out = _placed(frame, canvas)[1]
    if left_out:
        line = f"{start} ({len(left_out)}): {_listed(left_out)}."
        plan.notes.append(language.shown(line) if canvas.lang == "ar" else line)


def _name_layers(frame, canvas):
    named, _ = _placed(frame, canvas)
    layers = []
    for row, (dx, dy, align, text) in named.items():
        layers.append({"data": {"values": [{"lon": frame.at[row, "lon"], "lat": frame.at[row, "lat"], "name": text}]},
                       "mark": {"type": "text", "dx": dx, "dy": dy, "align": align, "baseline": "middle",
                                "fontSize": canvas.style.px("axis_label_size"), "color": canvas.style["text_colour"]},
                       "encoding": {"longitude": {"field": "lon", "type": "quantitative"}, "latitude": {"field": "lat", "type": "quantitative"},
                                    "text": {"field": "name", "type": "nominal"}}})
    return layers
