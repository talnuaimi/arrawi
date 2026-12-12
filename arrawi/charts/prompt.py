"""card.redraw(prompt="...") : words in, the same redraw arguments out, and the line of code that makes them.

How the model is kept to the charts Arrawi has:
1. The model fills a fixed form. chart_type can only be one of Arrawi's chart names, and every column argument can only
   be one of the card's own columns (the form lists them as the only allowed values). Highlights and sort lists can only
   use names found in the card's result.
2. The model sees only the column names, their kinds (names, numbers, dates), a few example names, and the current plan.
   It never sees the rows of numbers.
3. The form has a way to say no: possible=false with a reason and the missing columns. The model is told to use it
   instead of picking the nearest chart.
4. Code checks the reply exactly as if you had typed it: every name against the lists, every option against the chart,
   then the chart is drawn. A reply that fails is sent back once with the error; a second failure is a plain message.
5. You get the code line back (card.chart.code), so the chart can be redrawn later with no model at all.
"""
import json

from .language import has_arabic
from .plan import CHART_TYPES, ChartProblem, check_option_names

_COLUMN_OPTIONS = ("x", "breakdown", "panels", "bubble_size", "point_labels", "start", "finish", "value", "sort")
_SWITCHES = ("ascending", "other", "labels", "percent", "donut", "trend", "log", "from_zero", "gridlines", "grey_others", "panel_notes", "compact")

INSTRUCTIONS = """You turn a person's request for a chart into settings for Arrawi, a chart library. You fill in a form; code draws the chart.

Rules:
- Use only the chart names and the column names the form allows. Never invent a chart or a column.
- If the request needs a chart Arrawi does not have (for example a radar, sankey, treemap or 3D chart), set possible to false,
  say in one plain sentence which charts Arrawi has that come closest, and leave chart_type empty. Do not pick a chart yourself.
- If the request needs a column that is not in the result, set possible to false, name it in missing_columns, and say the
  question has to be asked again so the result includes it.
- Leave a setting empty unless the request asks for it. Empty means "keep it as it is": "" for text and columns,
  [] for lists, 0 for top and bins, -1 for decimals, and "keep" for the yes/no settings.
- A colour per group is breakdown. One small chart per group is panels. Both together means colours inside panels.
- Small multiples, facets, one chart per X, a grid of charts: panels. Coloured by X, split by X, one line per X: breakdown.
- No grid lines, a clean background: gridlines no. In small multiples, each chart with only its own points or line
  (no grey points behind, no other groups): grey_others no. Grey the others, show the rest behind: grey_others yes.
- A short note, a key figure or the average written under each small chart's name: panel_notes yes.
- Short or compact numbers (19.6K, 1.2M, 1.2 مليون): compact yes. Numbers in full, no K or M (19,551): compact no.
- highlight and sort_list may only use names from the examples given for the columns.
- Colours: one colour for everything ("make the bars blue") is colour. The colour of the highlighted one is highlight_colour.
  A colour for a named group, bar or slice ("Ready in green, Off-plan in orange") goes in group_colours, with the name
  spelled as in the examples. Write a colour as a plain English name (teal, orange, navy) or a # code, whatever language
  the request is in.
- This form changes the chart only. It has no setting for the font or the look, for the title or the words, for the
  size of the card, or for which rows are in the result. For any of these set possible to false and name what to use
  instead: card.reword(title="...") for the title and words; card.redraw(size=(3, 1)) for the size; card.requery(prompt="...")
  for a filter, an average, a total, a running total, a forecast or anything else that needs other rows or a new
  calculation; the style file for fonts and sizes.
- percent only makes a stacked chart add up to 100%. Turning counts into percentages or shares needs card.requery.
- The form cannot switch a setting off. If the request is to take away the panels, the highlight or the point labels,
  set possible to false and give the line to type, such as card.redraw(panels=None). Taking away the breakdown means
  the rows have to be added up again: set possible to false and point to card.requery.
- If the request is too vague to tell which setting to change ("make it nicer"), set possible to false and say what can
  be changed: the chart type, the order, how many are shown, the labels, the highlight, the breakdown, the panels.
- Never hand back the form with nothing changed. If nothing in the form fits the request, set possible to false and say why.
- Write reason in the language of the request.
- Answer in the form only."""


def use(model=None, provider=None, key=None, effort=None):
    """The same as arrawi.use(): the model settings live in one place, arrawi/model.py."""
    from ..model import use as _use
    return _use(model=model, provider=provider, key=key, effort=effort)


KEEP = ""                 # in the form, "keep it as it is" is an empty text, an empty list, 0, -1 for decimals or "keep"


def form(chart):
    """The form the model fills in: a JSON schema whose only allowed values are Arrawi's chart names and the card's columns.

    No field can be null: the model's service allows only a few fields that can take two types, so "keep it as it is"
    is written as an empty value of the field's own type instead."""
    from ..prompts import choices
    columns = choices(chart.table.columns)
    column = {"type": "string", "enum": choices(columns + [KEEP])}
    text = {"type": "string"}
    properties = {
        "possible": {"type": "boolean", "description": "false when the request needs a chart or a column that is not available"},
        "reason": {"type": "string", "description": "when possible is false: one plain sentence saying why, and what comes closest"},
        "missing_columns": {"type": "array", "items": {"type": "string"}, "description": "columns the request needs that the result does not have"},
        "chart_type": {"type": "string", "enum": choices(CHART_TYPES + [KEEP])},
        "y": column,
        "y_list": {"type": "array", "items": {"type": "string", "enum": columns}, "description": "several number columns, one line each"},
        "top": {"type": "integer", "description": "keep only the largest N; 0 keeps it as it is"},
        "highlight": text,
        "sort_list": {"type": "array", "items": {"type": "string"}, "description": "names in the order the person wants"},
        "unit": {"type": "string", "description": "how numbers are written, with {} where the number goes, such as '{}%' or 'AED {}'"},
        "decimals": {"type": "integer", "description": "how many decimal places; -1 keeps it as it is"},
        "x_title": text,
        "y_title": text,
        "bins": {"type": "integer", "description": "how many bars a histogram has; 0 keeps it as it is"},
        "colour": {"type": "string", "description": "one colour for all the bars, the line or the points, as an English colour name or a # code"},
        "highlight_colour": {"type": "string", "description": "the colour of the highlighted bar, line, point or slice"},
        "group_colours": {"type": "array", "description": "a colour for a named group, bar or slice",
                          "items": {"type": "object", "properties": {"name": {"type": "string"}, "colour": {"type": "string"}},
                                    "required": ["name", "colour"], "additionalProperties": False}},
    }
    for name in _COLUMN_OPTIONS:
        properties[name] = column
    for name in _SWITCHES:
        properties[name] = {"type": "string", "enum": ["keep", "yes", "no"]}
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def _is_keep(name, value):
    if value is None or value == KEEP or value == []:
        return True
    if name in _SWITCHES and str(value).lower() == "keep":
        return True
    if name in ("top", "bins") and value == 0:
        return True
    return name == "decimals" and value == -1


def _matching(value, choices):
    """The choice spelled as Arrawi spells it, when the reply differs only in capital letters."""
    if value in choices:
        return value
    found = [c for c in choices if str(c).lower() == str(value).lower()]
    return found[0] if len(found) == 1 else value


LONGEST_NAME = 80


def describe(chart):
    """What the model is told about the card: columns, kinds, a few example names, and the current plan. No rows of numbers."""
    kinds = {"C": "names", "N": "numbers", "T": "dates"}
    lines = ["The card's result has these columns:"]
    for column in chart.table.columns:
        kind = chart.kinds[column]
        line = f"- {column}: {kinds[kind]}"
        if kind == "C":
            examples = [str(v) if len(str(v)) <= LONGEST_NAME else str(v)[:LONGEST_NAME].rstrip() + " ..."
                        for v in chart.table[column].dropna().unique()[:30]]      # one long cell cannot make the call cost more
            line += " (for example: " + ", ".join(examples) + ")"
        lines.append(line)
    lines.append("")
    lines.append(f"Arrawi's charts: {', '.join(CHART_TYPES)}. line is also called multiline.")
    lines.append("")
    lines.append("The chart now:")
    lines.append(str(chart.plan))
    return "\n".join(lines)


class RecordedModel:
    """Recorded sample replies, not live model output. For tests and for trying the prompt step with no key."""

    def __init__(self, path):
        with open(path, encoding="utf-8") as file:
            self.replies = json.load(file)["replies"]
        self.calls = {}

    def __call__(self, system, message, schema):
        request = message.split("Request: ", 1)[-1].split("\n", 1)[0].strip()
        self.calls[request] = self.calls.get(request, 0) + 1
        found = self.replies.get(request)
        if found is None:
            raise ChartProblem(f"no recorded reply for {request!r}.")
        if isinstance(found, list):                                   # a list: one reply per attempt
            return found[min(self.calls[request], len(found)) - 1]
        return found


def _options(reply, chart):
    """The reply as redraw options, checked like typed options. Raises ChartProblem with the reason."""
    if not isinstance(reply, dict):
        raise ChartProblem("the reply was not a filled-in form.")
    if reply.get("possible") is False:
        reason = str(reply.get("reason") or "Arrawi cannot draw that from this result.").strip()
        missing = [m for m in reply.get("missing_columns") or [] if m]
        if missing:
            if has_arabic(reason):
                reason += f" لا يوجد في هذه النتيجة: {'، '.join(missing)}. اطرح السؤال من جديد (requery) لتشمله النتيجة."
            else:
                reason += f" This result has no {', '.join(missing)}. Ask the question again (requery) so the result includes it."
        raise ChartProblem(reason)
    columns = [str(c) for c in chart.table.columns]
    options, sort_list = {}, None
    for name, value in reply.items():
        if name in ("possible", "reason", "missing_columns") or _is_keep(name, value):
            continue
        if name in _SWITCHES and isinstance(value, str):
            value = value.lower() == "yes"
        if name == "chart_type":
            value = _matching(value, CHART_TYPES)
        if name in _COLUMN_OPTIONS + ("y",):
            value = _matching(value, columns)
        if name == "y_list":
            value = [_matching(v, columns) for v in value]
            if len(value) > 1:                                        # one name is the same as y, which the form has already
                options["y"] = list(value)
            continue
        if name == "sort_list":
            sort_list = [str(v) for v in value]
            continue
        if name == "group_colours":
            options["colours"] = {str(v["name"]): v["colour"] for v in value if isinstance(v, dict) and v.get("name") and v.get("colour")}
            continue
        options[name] = value
    check_option_names(options)
    if "chart_type" in options and options["chart_type"] not in CHART_TYPES:
        raise ChartProblem(f"chart_type={options['chart_type']!r} is not one of Arrawi's charts.")
    for name in _COLUMN_OPTIONS + ("y",):
        values = options.get(name)
        for value in (values if isinstance(values, list) else [values] if values is not None else []):
            if value not in columns:
                raise ChartProblem(f"{name}={value!r} is not a column of this result. The columns are {', '.join(columns)}.")
    if sort_list:                                                     # names in the person's order, not columns
        options["sort"] = sort_list
    if "highlight" in options:
        names = {str(v) for c in chart.table.columns if chart.kinds[c] in ("C", "T") for v in chart.table[c].dropna().unique()}
        if str(options["highlight"]) not in names:
            raise ChartProblem(f"highlight={options['highlight']!r} is not a name in this result.")
    return options


ALREADY = {"en": "The chart already is that way: nothing in the request changes it.",
           "ar": "الرسم على هذا النحو أصلًا، فلا شيء في الطلب يغيّره."}

NOTHING_CHANGED = ("nothing changed. Either the chart already is that way, or redraw has no setting for what you asked. "
                   "redraw changes the chart: its type, columns, order, top, labels, highlight, colours, breakdown and panels. "
                   "For the title or the words use card.reword(title=\"...\"). For other rows (a filter, an average) use "
                   "card.requery(prompt=\"...\"). For the size use card.redraw(size=(3, 1)).")


class NothingChanged(ChartProblem):
    """The request in words named nothing redraw can change. (When it names settings the chart already has, the chart
    comes back as it is, with ALREADY as a note.)"""


def options_from_prompt(prompt, chart, model=None, log=None, typed=None):
    """The redraw options for a request in words. model: None for the model set with arrawi.use(), or any function
    (system, message, schema) -> dict, such as RecordedModel. log: a list that gets one record per model call.
    typed: options the person typed beside the prompt; they win over the model's."""
    from ..model import ArrawiProblem, call
    if typed:                                                         # a mistake in the typed options is the person's, not the model's
        check_option_names(dict(typed))
    schema, system = form(chart), INSTRUCTIONS
    message = describe(chart) + f"\n\nRequest: {prompt}\n"
    problem = None
    for attempt in range(2):
        try:
            reply, record = call("redraw", system, message, schema, function=model)
        except ArrawiProblem as found:
            if isinstance(found, ChartProblem):
                raise
            raise ChartProblem(f"{found} You can also redraw with the options themselves, which needs no model.") from found
        if log is not None:
            log.append(record)
        try:
            options = {**_options(reply, chart), **(typed or {})}
            drawn = chart.redraw(**options)                           # drawn once as a check: the same checks as typed options
            if not typed and drawn.code == chart.code and not options:   # the form fits nothing asked: say what redraw can do
                raise NothingChanged(NOTHING_CHANGED)
            return options
        except NothingChanged:
            raise
        except ChartProblem as found:
            problem = found
            if isinstance(reply, dict) and reply.get("possible") is False:
                raise
            message += f"\nYour last answer could not be used: {found}\nFill in the form again, or set possible to false.\n"
    raise ChartProblem(f"the request could not be turned into a chart: {problem}")
