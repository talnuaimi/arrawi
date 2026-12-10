"""From a Vega-Lite specification to an SVG picture: one pinned converter version, the bundled font, a tidy SVG."""
import os
import re

from .language import vega_number_locale, vega_time_locale

VEGA_LITE_VERSION = "5.21"                  # pinned, so pictures do not change when the converter updates
FONT_FOLDER = os.path.join(os.path.dirname(__file__), "fonts")
_ready = {"fonts": False}


def _converter():
    try:
        import vl_convert
    except ImportError as problem:          # pragma: no cover
        from .plan import ChartProblem
        raise ChartProblem("the chart converter (vl-convert-python) is not installed. Run: pip install vl-convert-python") from problem
    if not _ready["fonts"]:
        vl_convert.register_font_directory(FONT_FOLDER)   # text is measured with the same font the reader sees
        _ready["fonts"] = True
    return vl_convert


_LONG_NUMBER = re.compile(r"(\d+\.\d{2})\d+")


def tidy(svg):
    """A smaller SVG that keeps its shape and sits at the top of its space."""
    svg = re.sub(r"<[^>]*>", lambda tag: _LONG_NUMBER.sub(r"\1", tag.group()), svg)   # coordinates only, never the words
    svg = svg.replace("<svg ", "<svg preserveAspectRatio='xMidYMin meet' ", 1)
    return svg


def to_svg(specification, lang="en"):
    vl_convert = _converter()
    svg = vl_convert.vegalite_to_svg(specification, vl_version=VEGA_LITE_VERSION, format_locale=vega_number_locale(),
                                     time_format_locale=vega_time_locale(lang))
    return tidy(svg)


def to_png(specification, lang="en", scale=2, background="#FFFFFF"):
    """The chart as a PNG. On a page a chart sits on its card; saved alone it gets the card's colour behind it,
    because a see-through picture turns black in some viewers."""
    vl_convert = _converter()
    if background and not specification.get("background"):
        specification = {**specification, "background": background}
    return vl_convert.vegalite_to_png(specification, vl_version=VEGA_LITE_VERSION, scale=scale, format_locale=vega_number_locale(),
                                      time_format_locale=vega_time_locale(lang))


def svg_to_png(svg, scale=2):
    """Any SVG as a PNG, with the bundled font."""
    return _converter().svg_to_png(svg, scale=scale)
