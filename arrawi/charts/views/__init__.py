"""The registry of views: one file per family of charts. A view file has fill(), prepare(), domains() and spec() (or html())."""
import importlib

from ..plan import CHART_TYPES

_FILES = ["bars", "lines", "scatter", "pie", "interval", "histogram", "heatmap", "maps", "cards"]
VIEWS = {}
for _name in _FILES:
    try:
        _module = importlib.import_module(f".{_name}", __name__)
    except ModuleNotFoundError as _problem:
        if _problem.name != f"{__name__}.{_name}":
            raise
        continue
    for _chart in _module.NAMES:
        VIEWS[_chart] = _module

MISSING = [c for c in CHART_TYPES if c not in VIEWS]
