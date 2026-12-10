"""Arrawi's charts: from a result table to a drawn chart.

    from arrawi.charts import draw
    chart = draw(table, size=(2, 1), lang="ar")             # Arrawi picks the chart from the result
    chart = chart.redraw(chart_type="column", top=5)          # change the plan; no model call
    print(chart.plan)                                         # the plan, in a few plain lines
    print(chart.code)                                         # the same chart as one line of code
    chart = chart.redraw(prompt="small multiples by area")    # words in: the model fills the same options, code checks them
"""
from .chart import Chart, draw
from .plan import CHART_TYPES, OPTIONS, ChartProblem, Plan
from .prompt import use
from .style import read_style

__all__ = ["draw", "Chart", "Plan", "ChartProblem", "CHART_TYPES", "OPTIONS", "read_style", "use"]
