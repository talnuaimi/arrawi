"""draw() and the Chart: a result table, its plan, and the picture drawn from them."""
import dataclasses
import html
import json
import math
import os

import pandas as pd

from .. import files
from . import language, render
from .carry import carried, turned, with_one_number
from .colours import NAMES, TOO_PALE, chosen_style, colour_choice, colour_value, contrast, same
from .columns import clean_dates, column_types, looks_like_years
from .direction import Direction
from .layout import card_size, chart_space
from .saved import documentation_of, table_from_saved, table_to_saved
from .plan import ACCEPTS, ROLES, ChartProblem, DoesNotAddUp, Plan, chart_name, check_fits, check_option_names, one_column_each
from .style import Style, read_style
from .views import VIEWS
from .views.common import Canvas, config


def _as_table(table):
    """A pandas DataFrame from a DataFrame, a DuckDB result, a Polars frame or a list of rows."""
    if isinstance(table, pd.DataFrame):
        return table.copy()
    for method in ("df", "to_pandas", "to_df", "fetchdf"):
        if hasattr(table, method):
            return getattr(table, method)()
    if isinstance(table, (list, dict)):
        return pd.DataFrame(table)
    raise ChartProblem("table= needs a table: a pandas DataFrame or the result of a query.")


def _no_gridlines(part, colour):
    """Every axis in the picture without its grid lines. An axis that shows numbers gets a plain axis line instead,
    so the chart still has an edge to read from."""
    if isinstance(part, dict):
        if "grid" in part:
            if part["grid"] and part.get("labels", True) is not False:
                part.update({"domain": True, "domainColor": colour})
            part["grid"] = False
        for value in part.values():
            _no_gridlines(value, colour)
    elif isinstance(part, list):
        for value in part:
            _no_gridlines(value, colour)


def saved_kinds(kinds, table):
    """How each column was read when the chart was saved (a year as a time, a code as a name), so a loaded chart is the
    same chart. A file from before this was saved, or one that does not fit the table, is read afresh."""
    columns = [str(c) for c in table.columns]                # in the table's own order: the order a file lists them in says nothing
    if isinstance(kinds, dict) and set(kinds) == set(columns) and len(set(columns)) == len(columns) \
            and all(k in ("N", "C", "T") for k in kinds.values()):
        return {column: kinds[column] for column in columns}
    return None


def _language(lang):
    text = str(lang or "en").strip().lower()
    if text in ("ar", "arabic", "عربي", "العربية"):
        return "ar"
    if text in ("en", "english"):
        return "en"
    raise ChartProblem(f"lang={lang!r} is not a language Arrawi writes. Use 'en' or 'ar'.")


def _colour_is_a_column(options, table):
    """colour="area" is someone asking for a colour per group: say which option does that."""
    value = options.get("colour")
    if isinstance(value, str) and value in [str(c) for c in table.columns]:
        raise ChartProblem(f"colour= takes a colour, such as colour=\"teal\". For a colour for each group of {value}, write breakdown={value!r}.")


NAME_CHARTS = ("bar", "column", "pie", "dot", "line", "area")


def codes_as_names(table, kinds, task=None, chart_type=None):
    """When the task names a category (such as c.frequency, a count for each name), or the person asked for a chart of
    names (a bar, column, pie, dot, line or area chart), and the result has no name column, a short run of different whole numbers
    in the first column (generation 1 to 6) is the names, in their own order: drawn as the count chart asked for,
    never as a scatter with a correlation."""
    named = chart_type is not None and chart_name(chart_type) in NAME_CHARTS
    by_task = chart_type is None and task and str(task).split(".")[0].startswith("c")
    if not (named or by_task) or len(table.columns) < 2:
        return kinds
    if any(kinds.get(c) in ("C", "T") for c in table.columns):
        return kinds
    first = table.columns[0]
    values = pd.to_numeric(table[first], errors="coerce")
    if values.isna().any() or not 2 <= len(values) <= 30 or not (values == values.round()).all() or values.duplicated().any():
        return kinds
    return {**kinds, first: "C"}


def years_as_time(table, kinds, task=None, chart_type=None):
    """When the task is about time (such as nt.change) and the result has no time column, a column of different
    years (1955, 2005) is the time, whatever the query called it: two years are compared as two columns, never
    counted in a histogram."""
    from ..kinds import about_time
    if chart_type is not None or not about_time(task) or "T" in kinds.values():
        return kinds
    for column in table.columns:
        if kinds.get(column) == "N" and looks_like_years(table[column]):
            return {**kinds, column: "T"}
    return kinds


def draw(table, chart_type=None, *, task=None, size=(2, 1), lang="en", documentation=None, style=None, title="", subtitle="",
         colours=None, **options):
    """Draw one chart from a result table.

    chart_type   leave it out and Arrawi picks the chart from the result (and the task, when given), the same way every time
    task         a task id from the chart rules, such as "cn.rank"
    size         the card size on the three-unit grid: (1, 1), (2, 1), (3, 1), (1, 2), (2, 2), (3, 2)
    lang         "en" or "ar"
    options      x=, y=, breakdown=, panels=, sort=, top=, labels=, highlight= and the rest: see arrawi.charts.OPTIONS
    """
    table = _as_table(table)
    if table.empty:
        raise ChartProblem("the result has no rows, so there is nothing to draw.")
    table.columns = [str(c) for c in table.columns]
    if colours is not None:
        options["colours"] = colours
    _colour_is_a_column(options, table)
    check_option_names(options)
    lang = _language(lang)
    kinds = column_types(table, documentation)
    kinds = codes_as_names(table, kinds, task, chart_type if chart_type is not None else options.get("chart_type"))
    if chart_type is None and "chart_type" in options:
        chart_type = options.pop("chart_type")
    kinds = years_as_time(table, kinds, task, chart_type)
    if chart_type is None:
        from .choose import choose
        plan = choose(table, kinds, task=task, documentation=documentation, lang=lang, size=card_size(size))
    else:
        plan = Plan(chart_type=chart_name(chart_type))
    plan.lang, plan.size = lang, card_size(size)
    for name, value in options.items():
        setattr(plan, name, value)
        if name not in plan.given:
            plan.given.append(name)
    if plan.chart_type == "number":
        for name, value in with_one_number(plan, "number", options, table, kinds).items():
            setattr(plan, name, value)
    columns = one_column_each(plan.chart_type, {"x": plan.x, "y": plan.y})
    plan.x, plan.y = columns["x"], columns["y"]
    check_fits(plan.chart_type, {k: v for k, v in options.items()})
    chart = Chart(table, plan, kinds=kinds, documentation=documentation, style=style, title=title, subtitle=subtitle)
    chart.check_colours(options)
    return chart


class Reviewed:
    """The review lines a chart's file kept for the words it shows (see Chart._review_to_save): enough to say them
    again when the loaded chart is saved or put on a page."""

    def __init__(self, lines, name):
        from ..checks import Check
        self.checks = [Check(str(line.get("code")), str(line.get("text") or ""), line.get("items")) for line in lines
                       if isinstance(line, dict) and line.get("code")]
        self.name = name

    def review(self, say=False):
        from .. import card_page
        note = card_page.review_note([(self.name, self)])
        if say and note:
            print(note)
        return note


class Chart:
    """One chart: the table, the plan and the picture. Change it with redraw(); nothing is drawn by a model."""

    def __init__(self, table, plan, kinds=None, documentation=None, style=None, title="", subtitle="", colours=None, on_grid=False):
        self.on_grid = on_grid                                   # placed in a dashboard's fixed grid: a table shows the rows that fit
        table, outside = clean_dates(table)                      # dates as dates; a date before 1678 or after 2262 left empty
        self.table = table
        self.kinds = kinds or column_types(table, documentation)
        self.documentation = documentation
        self.base_style = style if isinstance(style, Style) else read_style(style)      # the style before this chart's own colours
        self.style = self.base_style
        self.style_path = style if isinstance(style, str) else None
        self.title, self.subtitle = title, subtitle
        self.colours = colour_choice(colours) if colours else None
        self.colour_names = []
        self.plan = plan
        self.key, self.specification, self.svg, self.body, self.content = [], None, None, None, None
        self._draw()
        if outside:
            self.plan.notes.append(f"{outside:,} date{'' if outside == 1 else 's'} outside the years 1678 to 2262 left out: probably mistyped."
                                   if self.plan.lang != "ar" else language.shown(f"تُرك {outside:,} تاريخ خارج السنوات 1678 إلى 2262: على الأرجح خطأ في الكتابة."))

    # ------------------------------------------------------------------------------------------------------------------
    def _canvas(self, note_lines=1, key_rows=0):
        width, height = chart_space(self.style, self.plan.size, self.title, self.subtitle, key_rows=key_rows, note_lines=note_lines)
        return Canvas(style=self.style, lang=self.plan.lang, direction=Direction(self.plan.lang, self.style.mirror_numbers),
                      width=width, height=height, size=self.plan.size, documentation=self.documentation, kinds=self.kinds,
                      colours=self._named, short=self._short(), on_grid=self.on_grid)

    def _short(self):
        """compact=True writes numbers short from 1,000 up, compact=False writes them in full; left out, the style file decides."""
        if self.plan.compact is None:
            return self.style.short_numbers
        return "always" if self.plan.compact else False

    def check_colours(self, options):
        """Refuse a colour that would change nothing, in one sentence. Called where a person typed the colour."""
        plan, names = self.plan, {same(n) for n in self.colour_names}
        given = options.get("colours")
        if isinstance(given, dict):
            unknown = [str(n) for n in given if same(n) not in names]
            if unknown and not names:
                raise ChartProblem("colours= gives colours by name, and this chart has no groups, bars or slices with names. "
                                   "Use colour= for one colour.")
            if unknown:
                raise ChartProblem(f"colours= names {', '.join(unknown)}, which {'is' if len(unknown) == 1 else 'are'} not on this chart. "
                                   f"The names here are {', '.join(str(n) for n in self.colour_names[:20])}.")
        if options.get("colour") is not None and self.groups_coloured and not plan.highlight:
            raise ChartProblem("colour= is one colour for everything, and this chart has a colour for each group. "
                               "Give each group its colour with colours={\"name\": \"colour\"}, or a list such as colours=[\"teal\", \"orange\"].")
        if options.get("highlight_colour") is not None and not plan.highlight and plan.chart_type != "deviation":
            raise ChartProblem("highlight_colour= is the colour of what highlight= picks, so it needs highlight= as well, "
                               "for example highlight=\"Old Town\", highlight_colour=\"teal\". For one colour for everything use colour=.")

    def _pale_colours(self):
        """A colour the person chose that is nearly invisible on the card is said in a note (not refused)."""
        plan, background = self.plan, self.style["card_background"]
        chosen = [plan.colour, plan.highlight_colour]
        for given in (plan.colours, self.colours):
            listed = list(given) if isinstance(given, (list, tuple)) else []
            if plan.chart_type == "map" and len(listed) > 2 and len(listed) % 2:
                del listed[len(listed) // 2]                # the colour of zero is meant to be pale, and the dot has an edge
            chosen += list(given.values()) if isinstance(given, dict) else listed
        said = set()
        for colour in chosen:
            if colour is None or str(colour) in said:
                continue
            said.add(str(colour))
            try:
                code = colour_value(colour)
            except ChartProblem:
                continue
            if contrast(code, background) < TOO_PALE:
                colour = colour if not str(colour).startswith("#") else next((n for n, c in NAMES.items() if c == code), colour)
                plan.notes.append(f"{colour} is very pale on this background, so it may be hard to see. A darker colour reads better."
                                  if plan.lang != "ar" else language.shown(f"اللون {colour} باهت جدًا على هذه الخلفية وقد يصعب رؤيته. لون أغمق أوضح."))

    def _note_names(self, frame):
        """The names on this chart that can take a colour of their own."""
        self.groups_coloured = "group" in frame and frame["group"].nunique() > 1 and self.plan.chart_type not in ("bar", "column")
        column = "group" if self.groups_coloured or "cat" not in frame else "cat"
        named = column in frame and (column == "cat" or self.plan.breakdown or isinstance(self.plan.y, list))
        self.colour_names = [language.plain(str(n)) for n in dict.fromkeys(frame[column].dropna())] if named else []

    def _draw(self):
        plan = self.plan
        plan.notes = []
        self.style, self._named = chosen_style(self.base_style, plan, self.colours)
        self.groups_coloured = False
        view = VIEWS[plan.chart_type]
        if plan.chart_type in ("table", "number"):              # they have no axes: a plan from a file may still name some
            plan.x = plan.y = None
        view.fill(plan, self.table, self.kinds)
        check_fits(plan.chart_type, {k: getattr(plan, k) for k in plan.given if k in ACCEPTS.get(plan.chart_type, ()) or k not in ROLES}
                   | {k: getattr(plan, k) for k in ("breakdown", "panels", "bubble_size", "point_labels", "start", "finish", "value") if getattr(plan, k) is not None})
        canvas = self._canvas()
        table = self.table
        if plan.panel_notes and plan.panels is None:
            raise ChartProblem('panel_notes= writes a line under the name of each small chart, so it needs panels= as well, for example panels="area".')
        if plan.panels is not None:
            if not getattr(view, "PANELS", False):
                raise ChartProblem(f"panels= does not work on a {plan.chart_type.replace('_', ' ')} chart.")
            from .panels import compose, panel_values
            measure = plan.y if plan.chart_type not in ("bar", "grouped_bar", "stacked_bar", "deviation", "dot") else plan.x
            order, names, grid = panel_values(plan, table, self.kinds, canvas, measure=measure if isinstance(measure, str) else None)
            table = table[names.isin(order)]
            panel_canvas = canvas.copy(width=round(grid[2]), height=round(grid[3]))
            frame = view.prepare(plan, table, self.kinds, panel_canvas)
            self._note_names(frame)
            canvas = self._fit(canvas, frame)
            canvas.fmt = panel_canvas.fmt
            order, _, grid = panel_values(plan.changed(notes=[]), table, self.kinds, canvas, measure=measure if isinstance(measure, str) else None)
            body = compose(view, plan, frame, canvas, order, grid)
        else:
            frame = view.prepare(plan, table, self.kinds, canvas)
            self._note_names(frame)
            canvas = self._fit(canvas, frame)
            if hasattr(view, "html"):
                self.content = view.content(plan, frame, canvas)          # the words and numbers, for the page and the picture
                self.body = view.html(self.content)
                self.key = canvas.key
                return
            body = view.spec(plan, frame, canvas)
        self.key = canvas.key
        self._pale_colours()
        if plan.gridlines is False:
            _no_gridlines(body, self.style["baseline_colour"])
        specification = {"$schema": "https://vega.github.io/schema/vega-lite/v5.json", **body, "config": config(self.style, plan.lang)}
        if "vconcat" not in body:
            specification["autosize"] = {"type": "fit", "contains": "padding"}
        specification.setdefault("padding", {"left": 4, "right": 4, "top": 6, "bottom": 2})
        self.specification = specification
        self.svg = render.to_svg(specification, plan.lang)
        self.body = f"<div class='ar-picture'>{self.svg}</div>"

    def _fit(self, canvas, frame):
        """Take the room for the colour key and the notes off the picture."""
        names = frame.attrs.get("key_names") or frame.attrs.get("groups") or []
        key_rows = 0
        if names:
            per_name = [len(language.plain(n)) * self.style.px("axis_label_size") * 0.6 + 30 for n in names]
            key_rows = max(1, math.ceil(sum(per_name) / max(canvas.width, 1)))
        note_lines = max(1, sum(1 for _ in self.plan.notes))
        width, height = chart_space(self.style, self.plan.size, self.title, self.subtitle, key_rows=key_rows, note_lines=note_lines)
        return canvas.copy(width=width, height=height) if not canvas.in_panel else canvas

    # ------------------------------------------------------------------------------------------------------------------
    def redraw(self, prompt=None, model=None, **options):
        """The same table drawn again with a changed plan. No model call, unless you write a prompt.

        card.redraw(chart_type="column"), card.redraw(sort="sales", ascending=True), card.redraw(top=5, other=True),
        card.redraw(breakdown="status", panels="area_name"), card.redraw(prompt="small multiple scatter of price against size")
        """
        if prompt is not None:
            from .prompt import options_from_prompt
            asked = options_from_prompt(prompt, self, model=model, typed=options)
            asked.update(options)
            options = asked
        _colour_is_a_column(options, self.table)
        check_option_names(options)
        values = self.plan.to_dict()
        values["notes"] = []
        given = list(values.get("given", []))
        becomes = chart_name(options["chart_type"]) if "chart_type" in options else self.plan.chart_type
        options = one_column_each(becomes, options)
        if becomes in ("map", "number"):
            options = with_one_number(self.plan, becomes, options, self.table, self.kinds, self.documentation)
        if "chart_type" in options:
            new_type = becomes
            if new_type != self.plan.chart_type:
                taken_over = carried(self.plan, new_type, self.table, self.kinds, options, self.documentation)
                for role in ("x", "y", "value", "start", "finish", "bubble_size", "point_labels"):
                    if role not in options:
                        values[role] = taken_over.get(role)
                if turned(self.plan, new_type):                         # each axis keeps the name written beside it
                    values["x_title"], values["y_title"] = values.get("y_title"), values.get("x_title")
                    given = [{"x_title": "y_title", "y_title": "x_title"}.get(name, name) for name in given]
                kept = []
                for name in given:                                      # options that do not fit the new chart are dropped
                    if name in ACCEPTS[new_type] or name in ("x", "y"):
                        kept.append(name)
                    elif name not in ROLES:
                        values[name] = Plan.__dataclass_fields__[name].default
                given = [g for g in kept if g not in ("x", "y")]
                if new_type == "pie" and "top" not in options and (values.get("top") or 0) >= len(self.table):
                    values["top"] = None                                # "every row" (top 10 of 10) is not 10 slices: the pie keeps its own
                    given = [g for g in given if g != "top"]
                for name in ("breakdown", "panels"):
                    if name not in ACCEPTS[new_type]:
                        values[name] = None
                if "breakdown" in taken_over:
                    values["breakdown"] = taken_over["breakdown"]
            options = {**options, "chart_type": new_type}
        for name, value in options.items():
            values[name] = value
            if name not in given and name != "chart_type":
                given.append(name)
        values["given"] = given
        plan = Plan.from_dict(values)
        check_fits(plan.chart_type, {k: v for k, v in options.items() if k != "chart_type"})
        try:
            chart = Chart(self.table, plan, kinds=self.kinds, documentation=self.documentation, style=self.style_path or self.base_style,
                          title=self.title, subtitle=self.subtitle, colours=self.colours)
        except ChartProblem:
            # An option kept from the chart before (such as a highlight Arrawi chose) never stops the chart you asked for:
            # if the chart works without the options you did not set in this call, they are left out and the note says so.
            kept_on = [n for n in given if n not in options and n not in ROLES and n not in ("x", "y", "size", "lang")]
            if not kept_on:
                raise
            chart = None
            for dropped in [[n] for n in kept_on] + [kept_on]:          # leave out as little as possible
                trial = {**values, **{n: Plan.__dataclass_fields__[n].default for n in dropped}, "given": [g for g in given if g not in dropped]}
                try:
                    chart = Chart(self.table, Plan.from_dict(trial), kinds=self.kinds, documentation=self.documentation,
                                  style=self.style_path or self.base_style, title=self.title, subtitle=self.subtitle, colours=self.colours)
                    break
                except ChartProblem:
                    continue
            if chart is None:
                raise
            left = ", ".join(f"{n}={getattr(self.plan, n)!r}" for n in dropped)
            chart.plan.notes.append(f"Left out from the chart before, because it does not fit a {chart.plan.chart_type.replace('_', ' ')} chart: {left}."
                                    if chart.plan.lang != "ar" else language.shown(f"تُرك من الرسم السابق لأنه لا يناسب هذا الرسم: {left}."))
        chart.check_colours(options)
        if prompt is not None and chart.code == self.code:              # asked for what the chart already is: a note, not an error
            from .prompt import ALREADY
            chart.plan.notes.insert(0, ALREADY["ar" if chart.plan.lang == "ar" else "en"])
        return self._kept(chart)

    def copy(self, title=None, subtitle=None, on_grid=None, **plan_changes):
        """The same chart drawn again with a few plan values changed (size=, lang=), keeping its style, colours and words.
        No checks of options here: use redraw() for anything a person asks for."""
        return self._kept(Chart(self.table, self.plan.changed(notes=[], **plan_changes), kinds=self.kinds, documentation=self.documentation,
                                style=self.style_path or self.base_style, title=self.title if title is None else title,
                                subtitle=self.subtitle if subtitle is None else subtitle, colours=self.colours,
                                on_grid=self.on_grid if on_grid is None else on_grid))

    def coloured(self, colour=None, highlight_colour=None, colours=None):
        """The same chart in a page's colours. The chart's own colours win; a colour that does not fit this chart is left out."""
        accepts, changes = ACCEPTS.get(self.plan.chart_type, ()), {}
        if colour and "colour" in accepts and self.plan.colour is None and (not self.groups_coloured or self.plan.highlight):
            changes["colour"] = colour
        if highlight_colour and "highlight_colour" in accepts and self.plan.highlight_colour is None:
            changes["highlight_colour"] = highlight_colour
        if colours and "colours" in accepts:
            own = self.plan.colours
            if isinstance(colours, dict) and (own is None or isinstance(own, dict)):
                changes["colours"] = {**colours, **(own or {})}
            elif own is None:
                changes["colours"] = colours
        return self.copy(**changes) if changes else self

    def compacted(self, compact):
        """The same chart with a page's choice of short or full numbers. The chart's own compact= wins."""
        if compact is None or self.plan.compact is not None or "compact" not in ACCEPTS.get(self.plan.chart_type, ()):
            return self
        return self.copy(compact=bool(compact))

    def style_changes(self):
        """The style values that differ from the packaged style file, to save with the chart."""
        from .style import DEFAULTS
        return {name: value for name, value in self.base_style.items() if DEFAULTS.get(name) != value}

    @property
    def code(self):
        """This chart as one line of code, to rerun without a model."""
        return self.plan.code("card")

    @property
    def notes(self):
        return list(self.plan.notes)

    # ------------------------------------------------------------------------------------------------------------------
    def key_html(self):
        if not self.key:
            return ""
        items = []
        for name, colour, shape in self.key:
            radius = "50%" if shape == "circle" else "2px"
            items.append(f"<span class='ar-key-item'><span class='ar-swatch' style='background:{colour};border-radius:{radius}'></span>"
                         f"<span>{html.escape(language.plain(name))}</span></span>")
        return f"<div class='ar-key'>{''.join(items)}</div>"

    def html(self, page=False):
        """The chart as a card: title, subtitle, colour key, picture and notes."""
        d = "rtl" if self.plan.lang == "ar" else "ltr"
        title = f"<h2 class='ar-title'>{html.escape(self.title)}</h2>" if self.title else ""
        subtitle = f"<p class='ar-subtitle'>{html.escape(self.subtitle)}</p>" if self.subtitle else ""
        notes = "".join(f"<p class='ar-note'>{html.escape(language.plain(n))}</p>" for n in self.plan.notes)
        card = (f"<section class='ar-card' dir='{d}' lang='{self.plan.lang}' style='--across:{self.plan.size[0]};--down:{self.plan.size[1]}'>"
                f"{title}{subtitle}{self.key_html()}{self.body}{notes}</section>")
        if not page:
            return card
        from .page import page_html
        return page_html([self], title=self.title or "Chart", lang=self.plan.lang)

    def _repr_html_(self):
        from .page import css, for_notebook
        return for_notebook(f"<style>{css(self.style)}</style><div class='ar-grid'>{self.html()}</div>", self.style["font"])

    def __repr__(self):
        return f"<Chart: {self.plan.chart_type}, {self.plan.size[0]} x {self.plan.size[1]}, {'Arabic' if self.plan.lang == 'ar' else 'English'}>\n{self.plan}"

    def __getstate__(self):                                 # the link to the card it was made for is not part of the chart
        return {name: value for name, value in self.__dict__.items() if name != "words_of"}

    def _kept(self, chart):
        """A new chart made from this one keeps the link to the card whose words it shows."""
        if getattr(self, "words_of", None) is not None and chart is not self:
            chart.words_of = self.words_of
        return chart

    def save(self, path):
        """Save the picture (.svg, .png), the card (.html) or the plan and table (.json)."""
        extension = os.path.splitext(str(path))[1].lower()
        if extension not in (".svg", ".png", ".html", ".htm", ".json"):
            raise ChartProblem(f"a chart is saved as .png, .svg, .html or .json, not {extension or 'a file with no ending'}.")
        if extension in (".svg", ".png") and not self.specification:
            raise ChartProblem(f"a {self.plan.chart_type.replace('_', ' ')} is made of words, not a picture. Save it as .html, "
                               "or save the whole card with card.save(\"card.png\").")
        if extension == ".svg":
            content = self.svg
        elif extension == ".png":
            written = files.write(path, render.to_png(self.specification, self.plan.lang, background=self.style["card_background"]))
            self._say_review()
            return written
        elif extension == ".json":
            content = json.dumps({"arrawi_chart": 3, "plan": self.plan.to_dict(), "table": table_to_saved(self.table), "kinds": self.kinds,
                                  "documentation": documentation_of(self.documentation, self.table.columns),
                                  "title": self.title, "subtitle": self.subtitle, "style": self.style_changes(), "colours": self.colours,
                                  **self._review_to_save()},
                                 ensure_ascii=False, indent=1, default=str)
        else:
            content = self.html(page=True)
        written = files.write(path, content)
        if extension != ".json":
            self._say_review()
        return written

    def _review_to_save(self):
        """The review lines of the card whose words this chart shows, to keep with those words in the chart's file:
        only the lines, never the card. Nothing for a chart that shows no card's words."""
        card = getattr(self, "words_of", None)
        if not hasattr(card, "checks") or not (self.title or self.subtitle):
            return {}
        from ..checks import code_of
        from ..number_sources import REVIEW_CODES
        lines = [check for check in card.checks or [] if code_of(check) in REVIEW_CODES]
        return {"review": [{"code": code_of(line), "text": str(line), "items": getattr(line, "items", None)} for line in lines]} if lines else {}

    def _say_review(self):
        """A chart made for a card shows that card's title and words. Saved on its own, it is reviewed with them: the
        card's note about numbers to look at is printed, as it is when the card itself is saved."""
        card = getattr(self, "words_of", None)
        if hasattr(card, "review") and (self.title or self.subtitle):
            card.review(say=True)

    @classmethod
    def load(cls, path, style=None):
        try:
            with open(path, encoding="utf-8") as file:
                saved = json.load(file)
        except (ValueError, UnicodeDecodeError) as problem:
            raise ChartProblem(f"{path} is not a saved chart. Charts are loaded from the .json file chart.save() writes.") from problem
        if not isinstance(saved, dict) or "plan" not in saved or "table" not in saved:
            raise ChartProblem(f"{path} is not a saved chart. Charts are loaded from the .json file chart.save() writes.")
        form = saved.get("arrawi_chart", 1)
        if not isinstance(form, int) or isinstance(form, bool) or form < 1:
            raise ChartProblem(f"{path} is not a saved chart. Charts are loaded from the .json file chart.save() writes.")
        if form > 3:
            raise ChartProblem(f"{path} was saved by a newer Arrawi than this one. Update Arrawi to open it: pip install --upgrade arrawi")
        try:
            table = table_from_saved(saved["table"])
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as problem:
            raise ChartProblem(f"{path} is not a saved chart: its table does not read ({problem}).") from problem
        if style is None:
            given = saved.get("style") or {}
            if not isinstance(given, dict):
                raise ChartProblem(f"{path} is not a saved chart: its style should be a record of names and values.")
            style = read_style(**given)
        for name in ("title", "subtitle"):
            if saved.get(name) is not None and not isinstance(saved[name], str):
                raise ChartProblem(f"{path} is not a saved chart: its {name} should be text.")
        chart = cls.from_saved(table, Plan.from_dict(saved["plan"]), kinds=saved_kinds(saved.get("kinds"), table),
                               documentation=saved.get("documentation") or None, style=style,
                               title=saved.get("title") or "", subtitle=saved.get("subtitle") or "", colours=saved.get("colours"))
        if isinstance(saved.get("review"), list) and saved["review"]:      # the words it shows came with review lines
            chart.words_of = Reviewed(saved["review"], f'"{chart.title}"' if chart.title else "this chart")
        return chart

    @classmethod
    def from_saved(cls, table, plan, **given):
        """The chart of a saved plan. An earlier Arrawi drew averages and rates as a pie, or added them into "Other". That is
        refused now, but the file still opens: the same numbers as bars, each on its own, with a note."""
        try:
            return cls(table, plan, **given)
        except DoesNotAddUp:
            if plan.chart_type == "pie":
                said, said_ar = "as a pie, now bars", "كرسم دائري، وهو الآن أعمدة"
                plan = dataclasses.replace(plan, chart_type="bar", x=plan.y, y=plan.x, other=False, donut=False, top=None, labels=None,
                                           given=[name for name in plan.given if name in ("sort", "ascending", "highlight", "unit", "decimals")])
            else:
                said, said_ar = 'with an "Other" bar, now without it', "مع عمود «أخرى»، وهو الآن من دونه"
                plan = dataclasses.replace(plan, other=False, given=[name for name in plan.given if name != "other"])
            try:
                chart = cls(table, plan, **given)
            except ChartProblem:                            # an option of the pie that bars cannot take (a highlighted date)
                chart = cls(table, dataclasses.replace(plan, highlight=None, sort=None, ascending=None, given=[name for name in plan.given if name in ("unit", "decimals")]), **given)
            chart.plan.notes.insert(0, f"Saved by an earlier Arrawi {said}: these numbers do not add up to a whole." if plan.lang != "ar"
                                    else language.shown(f"حُفظ سابقًا {said_ar}: هذه الأرقام لا تُجمع في كل واحد."))
            return chart

    def debug_dump(self, folder):
        """Save the table, plan, specification and picture in one folder, to send when a chart looks wrong."""
        os.makedirs(folder, exist_ok=True)
        files.write(os.path.join(folder, "table.csv"), self.table.to_csv(index=False))
        self.save(os.path.join(folder, "chart.json"))
        self.save(os.path.join(folder, "chart.html"))
        if self.specification:
            files.write(os.path.join(folder, "vega-lite.json"), json.dumps(self.specification, ensure_ascii=False, indent=1, default=str))
        files.write(os.path.join(folder, "plan.txt"), str(self.plan) + "\n\n" + self.code + "\n")
        return folder
