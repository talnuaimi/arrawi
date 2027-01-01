"""Colours: one highlight on neutral; a small colour-blind-safe palette for groups that are equals."""

import difflib
import re

SHAPES = ["circle", "triangle-up", "square", "diamond", "cross", "triangle-down"]


def as_list(highlight):
    if highlight is None:
        return []
    if isinstance(highlight, (list, tuple, set)):
        return [str(h) for h in highlight]
    return [str(highlight)]


# Colour names a person can write in place of a code. "grey" and "gray" are the same.
NAMES = {
    "black": "#000000", "white": "#FFFFFF", "red": "#FF0000", "green": "#008000", "blue": "#0000FF", "yellow": "#FFFF00",
    "orange": "#FFA500", "purple": "#800080", "pink": "#FFC0CB", "brown": "#A52A2A", "grey": "#808080", "gray": "#808080",
    "cyan": "#00FFFF", "aqua": "#00FFFF", "magenta": "#FF00FF", "fuchsia": "#FF00FF", "lime": "#00FF00", "maroon": "#800000",
    "navy": "#000080", "olive": "#808000", "teal": "#008080", "silver": "#C0C0C0", "gold": "#FFD700", "beige": "#F5F5DC",
    "coral": "#FF7F50", "crimson": "#DC143C", "indigo": "#4B0082", "ivory": "#FFFFF0", "khaki": "#F0E68C", "lavender": "#E6E6FA",
    "orchid": "#DA70D6", "plum": "#DDA0DD", "salmon": "#FA8072", "sienna": "#A0522D", "tan": "#D2B48C", "tomato": "#FF6347",
    "turquoise": "#40E0D0", "violet": "#EE82EE", "chocolate": "#D2691E", "firebrick": "#B22222", "peru": "#CD853F",
    "darkblue": "#00008B", "darkgreen": "#006400", "darkred": "#8B0000", "darkorange": "#FF8C00", "darkgrey": "#A9A9A9",
    "darkgray": "#A9A9A9", "darkcyan": "#008B8B", "darkviolet": "#9400D3", "lightblue": "#ADD8E6", "lightgreen": "#90EE90",
    "lightgrey": "#D3D3D3", "lightgray": "#D3D3D3", "lightpink": "#FFB6C1", "lightyellow": "#FFFFE0", "skyblue": "#87CEEB",
    "steelblue": "#4682B4", "royalblue": "#4169E1", "midnightblue": "#191970", "slategrey": "#708090", "slategray": "#708090",
    "dimgrey": "#696969", "dimgray": "#696969", "seagreen": "#2E8B57", "forestgreen": "#228B22", "limegreen": "#32CD32",
    "olivedrab": "#6B8E23", "goldenrod": "#DAA520", "hotpink": "#FF69B4", "deeppink": "#FF1493", "orangered": "#FF4500",
    "mediumpurple": "#9370DB", "rebeccapurple": "#663399", "cadetblue": "#5F9EA0", "cornflowerblue": "#6495ED",
    "dodgerblue": "#1E90FF", "aquamarine": "#7FFFD4", "mint": "#98FF98", "sand": "#C2B280", "charcoal": "#36454F",
}
_CODE = re.compile(r"#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})")


def colour_value(value, option="colour"):
    """A colour as a code like #0072B2, from a code or a plain name such as "teal". Anything else is refused in one sentence."""
    from .plan import ChartProblem
    text = str(value).strip() if isinstance(value, str) else ""
    if _CODE.fullmatch(text):
        text = text.upper()
        return text if len(text) == 7 else "#" + "".join(letter * 2 for letter in text[1:])
    name = re.sub(r"[\s_-]+", "", text.lower())
    if name in NAMES:
        return NAMES[name]
    close = difflib.get_close_matches(name, list(NAMES), n=1) if name else []
    raise ChartProblem(f"{option}={value!r} is not a colour Arrawi knows." + (f" Did you mean \"{close[0]}\"?" if close else "")
                       + " Write a name such as \"teal\" or \"orange\", or a code such as \"#0072B2\".")


def colour_choice(value, option="colours"):
    """colours= as given by a person, checked: {name: colour} for groups, bars or slices by name, or a list of colours in order."""
    from .plan import ChartProblem
    if isinstance(value, dict):
        return {str(name): colour_value(colour, option) for name, colour in value.items()}
    if isinstance(value, (list, tuple)) and value:
        return [colour_value(colour, option) for colour in value]
    raise ChartProblem(f"{option}= takes names with their colours, such as {option}={{\"Ready\": \"teal\", \"Off-plan\": \"orange\"}}, "
                       f"or a list of colours used in order, such as {option}=[\"teal\", \"orange\"].")


def same(name):
    """A name as it is compared: no hidden direction marks, no capitals, no spaces at the ends."""
    return re.sub(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", str(name)).strip().lower()


def fixed_colour(fixed, name):
    """The colour a person gave this name, or None."""
    if not fixed:
        return None
    wanted = same(name)
    for given, colour in fixed.items():
        if same(given) == wanted:
            return colour
    return None


def chosen_style(style, plan, fixed=None):
    """The style with the plan's own colours in it, and the colours fixed by name.

    colour=            one colour for the bars, the line or the points (with a highlight: for everything not highlighted)
    highlight_colour=  the colour of what highlight= picks
    colours=           {name: colour}, or a list that takes the place of the palette (on a heatmap: light to dark; on map dots below and
                       above zero: the lowest, then zero when there are three, then the highest)
    """
    values = dict(style)
    names = dict(colour_choice(fixed)) if isinstance(fixed, dict) and fixed else {}
    if plan.highlight_colour:
        values["highlight_colour"] = colour_value(plan.highlight_colour, "highlight_colour")
        values["highlight_text_colour"] = mixed(values["highlight_colour"], "#000000", 0.15)
    if plan.colour:
        values["single_colour"] = values["neutral_colour"] = colour_value(plan.colour)
        values["heatmap_colours"] = [mixed("#FFFFFF", values["single_colour"], 0.12), values["single_colour"]]
    if plan.colours:
        chosen = colour_choice(plan.colours)
        if isinstance(chosen, dict):
            names.update(chosen)
        else:
            rest = [g for g in values["greys"] if g not in chosen]
            values["palette"], values["breakdown_colours"], values["own_palette"] = chosen, "palette", chosen + rest
            if len(chosen) >= 2:
                values["heatmap_colours"] = chosen
                values["diverging_colours"] = chosen
    values["highlight_text_colour"] = readable(values["highlight_text_colour"], values["card_background"])
    return type(style)(values, getattr(style, "messages", ())), names or None


def group_colours(groups, style, highlight=None, fixed=None):
    """One colour for each group, the same every time for the same groups in the same order.

    With a highlight: the highlighted groups in the highlight colour, the rest neutral.
    Without: the palette (breakdown_colours: palette) or greys (breakdown_colours: greys).
    fixed: {group: colour} from a dashboard, so a group keeps its colour on every card.
    """
    groups = [str(g) for g in groups]
    marked = as_list(highlight)
    if marked:
        colours = {g: style["highlight_colour"] if g in marked else style["neutral_colour"] for g in groups}
    else:
        use_greys = str(style["breakdown_colours"]).lower() == "greys" or len(groups) > len(style["palette"])
        shades = style["greys"] if use_greys else style["palette"]
        if style.get("own_palette"):                      # a person's own list: their colours first, greys for any groups beyond it
            shades = style["own_palette"]
        colours = {g: shades[i % len(shades)] for i, g in enumerate(groups)}
    for group in groups:                                  # a colour given by name wins, highlight or not
        given = fixed_colour(fixed, group)
        if given:
            colours[group] = given
    return colours


def group_shapes(groups):
    return {str(g): SHAPES[i % len(SHAPES)] for i, g in enumerate(groups)}


def mixed(light, dark, share):
    """A colour between two colours: share 0 is light, 1 is dark."""
    a = [int(light[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(dark[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * share):02X}" for x, y in zip(a, b))


# ---- contrast (WCAG 2): text that can be read on its colour ------------------------------------------------------------
READABLE_TEXT = 4.5      # WCAG AA for ordinary text
TOO_PALE = 1.5           # a chosen colour this close to the background is nearly invisible: said in a note


def luminance(colour):
    """Relative luminance of a colour code, 0 (black) to 1 (white), as WCAG defines it."""
    colour = colour if _CODE.fullmatch(str(colour)) and len(str(colour)) == 7 else colour_value(colour)
    parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    parts = [p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(first, second):
    """The WCAG contrast ratio of two colours: 1 (the same) to 21 (black on white)."""
    a, b = sorted((luminance(first), luminance(second)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def ink_on(colour, dark="#1A1A1A", light="#FFFFFF"):
    """The text colour for words on a filled shape (a heatmap cell, a pie slice): white or dark, whichever reads better."""
    return light if contrast(light, colour) > contrast(dark, colour) else dark


def readable(colour, background="#FFFFFF", ratio=READABLE_TEXT):
    """Text drawn in a colour of its own (a highlighted number, the name at a line's end): the same hue, darkened
    (or lightened on a dark background) just enough to be read on the background. The marks keep the colour as given."""
    if contrast(colour, background) >= ratio:
        return colour
    colour, background = colour_value(colour), colour_value(background)     # a short code (#fff) or a name, as a full code
    towards = "#000000" if luminance(background) > 0.18 else "#FFFFFF"
    for step in range(1, 21):
        shade = mixed(colour, towards, step / 20)
        if contrast(shade, background) >= ratio:
            return shade
    return towards


def at_value(stops, colours, value):
    """The colour a linear scale gives a value (domain stops to colour stops), mixed the way the chart mixes it."""
    if value <= stops[0]:
        return colours[0]
    for i in range(1, len(stops)):
        if value <= stops[i]:
            span = stops[i] - stops[i - 1]
            return mixed(colours[i - 1], colours[i], (value - stops[i - 1]) / span if span else 1)
    return colours[-1]
