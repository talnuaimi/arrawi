"""The chart plan: a small, readable record of what a chart shows. The picture is drawn from the plan and the style file.

card.redraw(...) changes the plan and draws again, with no model call. plan.code() writes the same chart as one line of code.
"""
import dataclasses
import difflib
import json

from ..problem import ArrawiProblem

# The chart names. One name per chart, singular. A second name is accepted for a few.
CHART_TYPES = ["bar", "column", "grouped_bar", "grouped_column", "stacked_bar", "stacked_column", "deviation", "dot",
               "line", "area", "scatter", "bubble", "pie", "interval", "histogram", "heatmap", "map", "number", "date_range", "table"]
OTHER_NAMES = {"multiline": "line", "multi_line": "line", "donut": "pie", "doughnut": "pie", "dot_plot": "dot", "big_number": "number",
               "card": "number", "range": "date_range", "intervals": "interval", "gantt": "interval", "bars": "bar", "columns": "column",
               "lines": "line", "scatterplot": "scatter", "scatter_plot": "scatter", "labeled_heatmap": "heatmap", "labelled_heatmap": "heatmap"}

# What each option means, for the readable plan and for refusals.
OPTIONS = {
    "chart_type": "the kind of chart",
    "x": "the column across the chart", "y": "the column up the chart (a list of number columns gives one line each)",
    "breakdown": "a column whose groups get a colour each", "panels": "a column that gives one small chart per value",
    "bubble_size": "a number column shown as bubble area", "point_labels": "a column whose names are written beside scatter points",
    "value": "the number shown as a shade (heatmap) or as the big number (number card)",
    "start": "where each interval begins", "finish": "where each interval ends",
    "sort": "a column to sort by, a list in your own order, or False for the order of the table", "ascending": "True for smallest first",
    "top": "keep only the largest N", "other": "True adds the rest up into one 'Other' bar or slice",
    "labels": "True writes the numbers on the marks; False takes them off", "highlight": "the one bar, line, point or slice to stand out",
    "percent": "True makes a stacked chart add up to 100%", "donut": "True leaves a hole in the middle of a pie",
    "trend": "True draws the straight line that fits the points best", "log": "True uses a log scale (never the default)",
    "from_zero": "False lets a line or dot axis start near the lowest value", "bins": "how many bars a histogram has",
    "bin_width": "how wide each histogram bar is", "unit": "how a number is written, with {} where it goes: '{}%', 'AED {}'",
    "gridlines": "False takes away all grid lines",
    "grey_others": "False leaves each small chart with its own points or line only (True shows the others behind, in grey)",
    "panel_notes": "True writes one grey line under each small chart's name: its key figure",
    "colour": "one colour for the bars, the line or the points: a name such as 'teal' or a code such as '#0072B2'",
    "highlight_colour": "the colour of what highlight= picks",
    "colours": "a colour for each name, such as {'Ready': 'teal', 'Off-plan': 'orange'}, or a list of colours used in order",
    "compact": "True writes numbers short from 1,000 up (19.6K, 1.2M); False writes every number in full (19,551)",
    "decimals": "how many decimal places", "x_title": "the name under the x axis", "y_title": "the name beside the y axis",
}

# Which options each chart accepts, besides chart_type, x and y.
_BARS = {"sort", "ascending", "top", "other", "labels", "highlight", "unit", "decimals", "x_title", "y_title", "panels"}
ACCEPTS = {
    "map": {"value", "breakdown", "unit", "decimals"},
    "bar": _BARS | {"breakdown"}, "column": _BARS | {"breakdown"},
    "grouped_bar": _BARS | {"breakdown"}, "grouped_column": _BARS | {"breakdown"},
    "stacked_bar": _BARS | {"breakdown", "percent"}, "stacked_column": _BARS | {"breakdown", "percent"},
    "deviation": {"sort", "ascending", "top", "labels", "highlight", "unit", "decimals", "x_title", "y_title"},
    "dot": {"sort", "ascending", "top", "labels", "highlight", "unit", "decimals", "x_title", "y_title", "from_zero", "breakdown"},
    "line": {"breakdown", "panels", "highlight", "labels", "from_zero", "log", "top", "unit", "decimals", "x_title", "y_title"},
    "area": {"breakdown", "highlight", "labels", "unit", "decimals", "x_title", "y_title", "percent"},
    "scatter": {"breakdown", "panels", "highlight", "point_labels", "trend", "log", "from_zero", "unit", "decimals", "x_title", "y_title"},
    "bubble": {"bubble_size", "breakdown", "panels", "highlight", "point_labels", "log", "from_zero", "unit", "decimals", "x_title", "y_title"},
    "pie": {"labels", "highlight", "donut", "top", "other", "sort", "ascending", "unit", "decimals"},
    "interval": {"start", "finish", "sort", "ascending", "highlight", "labels", "top", "x_title"},
    "histogram": {"bins", "bin_width", "highlight", "log", "unit", "decimals", "x_title", "y_title"},
    "heatmap": {"value", "labels", "log", "unit", "decimals", "x_title", "y_title"},
    "number": {"value", "unit", "decimals"},
    "date_range": {"start", "finish"},
    "table": {"top", "sort", "ascending", "unit", "decimals", "highlight"},
}


for _chart in ("bar", "column", "grouped_bar", "grouped_column", "stacked_bar", "stacked_column", "deviation", "dot", "line", "area",
               "scatter", "bubble", "interval", "histogram"):
    ACCEPTS[_chart] = ACCEPTS[_chart] | {"gridlines"}
for _chart in ("line", "scatter", "bubble"):                 # the charts whose small multiples show the others behind
    ACCEPTS[_chart] = ACCEPTS[_chart] | {"grey_others"}

for _chart in ("bar", "column", "line", "scatter", "bubble"):
    ACCEPTS[_chart] = ACCEPTS[_chart] | {"panel_notes"}
for _chart in list(ACCEPTS):                                  # every chart that writes numbers
    if _chart not in ("date_range", "interval"):
        ACCEPTS[_chart] = ACCEPTS[_chart] | {"compact"}

for _chart in ("bar", "column", "deviation", "dot", "line", "area", "scatter", "bubble", "interval", "histogram", "heatmap"):
    ACCEPTS[_chart] = ACCEPTS[_chart] | {"colour"}
for _chart in list(ACCEPTS):
    if "highlight" in ACCEPTS[_chart] or _chart == "deviation":
        ACCEPTS[_chart] = ACCEPTS[_chart] | {"highlight_colour"}
for _chart in ("bar", "column", "grouped_bar", "grouped_column", "stacked_bar", "stacked_column", "dot", "line", "area", "scatter",
               "bubble", "pie", "heatmap", "map"):
    ACCEPTS[_chart] = ACCEPTS[_chart] | {"colours"}

ROLES = ("x", "y", "value", "start", "finish", "breakdown", "panels", "bubble_size", "point_labels")


class ChartProblem(ArrawiProblem):
    """Something about a chart that you can fix, said in one plain sentence."""


class DoesNotAddUp(ChartProblem):
    """The chart adds numbers that do not add up: averages, rates, counts of different things."""


# What a value read from a saved plan may be, for each kind of part the plan has (see Plan.from_dict)
_HOLDS = {str: (str,), bool: (bool,), int: (int,), float: (int, float), list: (list,), tuple: (list, tuple), object: (object,)}


@dataclasses.dataclass
class Plan:
    chart_type: str
    x: object = None
    y: object = None
    breakdown: str = None
    panels: str = None
    value: str = None
    bubble_size: str = None
    point_labels: str = None
    start: str = None
    finish: str = None
    sort: object = None
    ascending: bool = None
    top: int = None
    other: bool = False
    labels: bool = None
    highlight: object = None
    percent: bool = False
    donut: bool = False
    trend: bool = False
    log: bool = False
    from_zero: bool = None
    gridlines: bool = None
    grey_others: bool = None
    panel_notes: bool = None
    colour: str = None
    highlight_colour: str = None
    colours: object = None
    bins: int = None
    bin_width: float = None
    unit: str = None
    compact: bool = None
    decimals: int = None
    x_title: str = None
    y_title: str = None
    lang: str = "en"
    size: tuple = (2, 1)
    notes: list = dataclasses.field(default_factory=list)
    given: list = dataclasses.field(default_factory=list)          # the options you set yourself, in the order you set them

    # ------------------------------------------------------------------------------------------------------------------
    def __post_init__(self):
        if self.lang not in ("en", "ar"):                    # a plan read from a file too: the language is written into the page
            raise ChartProblem(f"lang={self.lang!r} is not a language Arrawi writes. Use 'en' or 'ar'.")

    def to_dict(self):
        return {k: (list(v) if isinstance(v, tuple) else v) for k, v in dataclasses.asdict(self).items()}

    @classmethod
    def from_dict(cls, values):
        """A plan read from a saved file. Each part is checked to be the kind of thing the plan holds there (a text, a
        number, a list ...), so a file changed by hand is refused with the part named and never half drawn."""
        if not isinstance(values, dict):
            raise ChartProblem("the saved chart plan is not a record of names and values.")
        values = {name: value for name, value in values.items() if value is not None}   # an empty part takes its usual value
        fields = {f.name: f for f in dataclasses.fields(cls)}
        if "chart_type" not in values:
            raise ChartProblem("the saved chart plan does not say which chart it is (chart_type).")
        size = values.get("size")
        if "size" in values:
            if not isinstance(size, (list, tuple)) or len(size) != 2 or not all(isinstance(n, int) and not isinstance(n, bool) for n in size):
                raise ChartProblem("the saved chart plan's size should be two whole numbers.")
            values["size"] = tuple(size)
        for name, value in values.items():
            if name not in fields or value is None or name == "size":
                continue
            holds = _HOLDS.get(fields[name].type, (object,))
            wrong = not isinstance(value, holds) or (isinstance(value, bool) and bool not in holds and holds != (object,))
            if wrong:
                raise ChartProblem(f"the saved chart plan's {name} is not what a plan holds there: {value!r}.")
        for name in ("x", "y"):                             # a column, or several
            value = values.get(name)
            if value is not None and not (isinstance(value, str) or (isinstance(value, list) and all(isinstance(v, str) for v in value))):
                raise ChartProblem(f"the saved chart plan's {name} is not the name of a column: {value!r}.")
        if values.get("chart_type") is not None and values["chart_type"] not in CHART_TYPES:
            raise ChartProblem(f"the saved chart plan's chart_type is not a chart Arrawi draws: {values['chart_type']!r}.")
        return cls(**{k: v for k, v in values.items() if k in fields})

    def to_json(self):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=1, default=str)

    def changed(self, **values):
        return dataclasses.replace(self, **values)

    def code(self, name="card"):
        """The same chart as one line of code, to rerun without a model."""
        parts = [f"chart_type={self.chart_type!r}"]
        for field in ROLES:
            if getattr(self, field) is not None:
                parts.append(f"{field}={getattr(self, field)!r}")
        for field in self.given:
            if field in ROLES or field == "chart_type":
                continue
            parts.append(f"{field}={getattr(self, field)!r}")
        return f"{name}.redraw(" + ", ".join(parts) + ")"

    def __str__(self):
        """The plan as a few plain lines."""
        lines = [f"chart_type: {self.chart_type}"]
        for field in ("x", "y", "value", "start", "finish", "breakdown", "panels", "bubble_size", "point_labels"):
            value = getattr(self, field)
            if value is not None:
                lines.append(f"{field}: {value}")
        if self.sort is False:
            lines.append("sort: the order of the table")
        elif isinstance(self.sort, list):
            lines.append(f"sort: your order ({', '.join(map(str, self.sort[:6]))}{', ...' if len(self.sort) > 6 else ''})")
        elif self.sort is not None:
            lines.append(f"sort: {self.sort}, {'smallest' if self.ascending else 'largest'} first")
        for field in ("top", "highlight"):
            if getattr(self, field) is not None:
                lines.append(f"{field}: {getattr(self, field)}")
        for field in ("other", "percent", "donut", "trend", "log"):
            if getattr(self, field):
                lines.append(f"{field}: True")
        if self.labels is not None:
            lines.append(f"labels: {'on' if self.labels else 'off'}")
        if self.from_zero is False:
            lines.append("from_zero: False")
        if self.gridlines is False:
            lines.append("gridlines: off")
        if self.grey_others is False:
            lines.append("grey_others: off")
        if self.panel_notes:
            lines.append("panel_notes: on")
        if self.compact is not None:
            lines.append(f"compact: {'on (19.6K, 1.2M)' if self.compact else 'off (numbers in full)'}")
        for field in ("bins", "bin_width", "unit", "decimals", "x_title", "y_title", "colour", "highlight_colour"):
            if getattr(self, field) is not None:
                lines.append(f"{field}: {getattr(self, field)}")
        if isinstance(self.colours, dict):
            lines.append("colours: " + ", ".join(f"{name} {colour}" for name, colour in self.colours.items()))
        elif self.colours:
            lines.append("colours: " + ", ".join(self.colours))
        lines.append(f"language: {'Arabic, right to left' if self.lang == 'ar' else 'English'}; card size {self.size[0]} x {self.size[1]}")
        for note in self.notes:
            lines.append(f"note: {note}")
        return "\n".join(lines)

    def __repr__(self):
        return f"<chart plan: {self.chart_type}, x={self.x!r}, y={self.y!r}>"


def chart_name(asked):
    """The chart's one name, from any accepted spelling, or a ChartProblem with the nearest names."""
    name = str(asked).strip().lower().replace(" ", "_").replace("-", "_")
    name = OTHER_NAMES.get(name, name)
    if name in CHART_TYPES:
        return name
    close = difflib.get_close_matches(name, CHART_TYPES + list(OTHER_NAMES), n=2)
    raise ChartProblem(f"chart_type={asked!r} is not a chart Arrawi draws." + (f" Did you mean {' or '.join(repr(c) for c in close)}?" if close else "")
                       + f" The charts are {', '.join(CHART_TYPES)}.")


def check_option_names(options):
    for name in options:
        if name not in OPTIONS:
            close = difflib.get_close_matches(name, list(OPTIONS), n=1)
            raise ChartProblem(f"{name}= is not a chart option." + (f" Did you mean {close[0]}=?" if close else "")
                               + f" The options are {', '.join(OPTIONS)}.")
    from .colours import colour_choice, colour_value
    for name in ("colour", "highlight_colour"):
        if options.get(name) is not None:
            options[name] = colour_value(options[name], name)
    if options.get("colours") is not None:
        options["colours"] = colour_choice(options["colours"])
    for name, lowest in (("top", 1), ("bins", 1), ("decimals", 0)):
        value = options.get(name)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or float(value) != int(value) or value < lowest or value > 1000:
            raise ChartProblem(f"{name}= takes a whole number from {lowest}, such as {name}={max(lowest, 5 if name != 'decimals' else 1)}.")
        options[name] = int(value)


# An axis a chart does not have: refused with what to write, so a column you name is never left out without a word.
NOT_SHOWN = {"histogram": {"y": "Its height counts the rows: name the number column with x=."},
             "date_range": dict.fromkeys(("x", "y"), "Name the columns of dates with start= and finish=."),
             "interval": {"x": "Name where each line begins and ends with start= and finish=."}}


def one_column_each(chart_type, options):
    """The options with y=["sales"] read as y="sales". Only a line and an area chart take a list of several columns."""
    for role in ("x", "y"):
        columns = options.get(role)
        if not isinstance(columns, (list, tuple)) or role == "y" and chart_type in ("line", "area", "number") or chart_type == "table":
            continue
        if len(columns) != 1:
            raise ChartProblem(f"{role}= takes one column on a {chart_type.replace('_', ' ')} chart, not a list. Several number columns together go on a "
                               "line chart: chart_type=\"line\", y=[...].")
        options = {**options, role: columns[0]}
    return options


def check_fits(chart_type, options):
    """Refuse an option that does not fit the chart, in one sentence, instead of ignoring it."""
    for name, value in options.items():
        if value is not None and name in NOT_SHOWN.get(chart_type, ()):
            raise ChartProblem(f"{name}= does not work on {'an' if chart_type[:1] in 'aeiou' else 'a'} {chart_type} chart. {NOT_SHOWN[chart_type][name]}")
        if name in ("chart_type", "x", "y") or value is None:
            continue
        if name not in ACCEPTS[chart_type]:
            takers = [c for c in CHART_TYPES if name in ACCEPTS[c]]
            article = "an" if chart_type[:1] in "aeiou" else "a"
            raise ChartProblem(f"{name}= does not work on {article} {chart_type.replace('_', ' ')} chart. It works on "
                               + (", ".join(takers) if takers else "no chart") + ".")
