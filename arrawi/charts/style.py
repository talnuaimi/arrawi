"""The style file: how charts look. Read once per drawing; nothing is kept between charts."""
import difflib
import os
import re

import yaml

HERE = os.path.dirname(__file__)
DEFAULT_FILE = os.path.join(HERE, "chart_style.yaml")

with open(DEFAULT_FILE, encoding="utf-8") as _file:
    DEFAULTS = yaml.safe_load(_file)

_COLOUR = re.compile(r"#[0-9A-Fa-f]{6}")
_FONT = re.compile(r"[^\W_][\w .\-]{0,59}")       # a font name: letters, digits, spaces, dots and dashes, nothing that could break a page


class Style(dict):
    """The style as a dictionary, plus the sentences about lines that could not be used."""

    def __init__(self, values, messages=()):
        super().__init__(values)
        self.messages = list(messages)

    def px(self, name):
        """A text size, multiplied by text_scale."""
        return round(float(self[name]) * float(self["text_scale"]), 1)

    @property
    def short_numbers(self):
        return str(self["short_numbers"]).strip().lower() in ("yes", "true", "1")

    @property
    def thousands_letter(self):
        return "k" if str(self.get("thousands_letter", "K")).strip() == "k" else "K"

    @property
    def mirror_numbers(self):
        return str(self["arabic_charts"]).strip().lower() != "numbers_left_to_right"


def _check(name, value, default):
    """The value if it can be used, else None and a sentence."""
    if isinstance(default, bool) or name in ("short_numbers", "thousands_letter"):
        return value, None
    if name == "font":
        if isinstance(value, str) and _FONT.fullmatch(value.strip()):
            return value.strip(), None
        return None, f"font needs a font name made of letters, digits and spaces, but it says '{value}'. The usual {default} was used."
    if isinstance(default, (int, float)):
        try:
            number = float(value)
            if number <= 0:
                raise ValueError
            return number, None
        except (TypeError, ValueError):
            return None, f"{name} needs a number above 0, but it says '{value}'. The usual {default} was used."
    if name.endswith("_colour") or name == "card_background":
        if isinstance(value, str) and _COLOUR.fullmatch(value.strip()):
            return value.strip(), None
        return None, f"{name} needs a colour in quotes, like \"#D1493F\", but it says '{value}'. The usual {default} was used."
    if isinstance(default, list):
        if isinstance(value, list) and value and all(isinstance(v, str) and _COLOUR.fullmatch(v.strip()) for v in value):
            return [v.strip() for v in value], None
        return None, f"{name} needs a list of colours in quotes, like [\"#0072B2\", \"#E69F00\"]. The usual list was used."
    if name == "breakdown_colours" and str(value).lower() not in ("palette", "greys"):
        return None, f"breakdown_colours can be palette or greys, but it says '{value}'. palette was used."
    if name == "arabic_charts" and str(value).lower() not in ("mirrored", "numbers_left_to_right"):
        return None, f"arabic_charts can be mirrored or numbers_left_to_right, but it says '{value}'. mirrored was used."
    return value, None


def read_style(path=None, **changes):
    """The style from the packaged file, then your own file (path=), then any changes given here. Never raises."""
    values, messages = dict(DEFAULTS), []
    given = {}
    if isinstance(path, dict):                  # style values given directly: style={"highlight_colour": "#0072B2"}
        given, path = dict(path), None
    if path:
        try:
            with open(path, encoding="utf-8") as file:
                given = yaml.safe_load(file) or {}
            if not isinstance(given, dict):
                messages.append(f"{path} is not a list of name: value lines, so the usual style was used.")
                given = {}
        except Exception as problem:            # an unreadable style file must not stop the chart
            messages.append(f"{path} could not be read ({str(problem).splitlines()[0]}). The usual style was used.")
            given = {}
    given.update(changes)
    for name, value in given.items():
        if name not in DEFAULTS:
            close = difflib.get_close_matches(str(name), DEFAULTS, n=1)
            messages.append(f"'{name}' is not a style name." + (f" Did you mean '{close[0]}'?" if close else "") + " It was skipped.")
            continue
        if value is None:                       # an unquoted colour: YAML reads everything after # as a note
            messages.append(f"{name} is empty. If it is a colour, put it in quotes, like \"#D1493F\". The usual value was used.")
            continue
        checked, message = _check(name, value, DEFAULTS[name])
        if message:
            messages.append(message)
        else:
            values[name] = checked
    return Style(values, messages)
