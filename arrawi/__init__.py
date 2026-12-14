"""Arrawi: data narratives in Arabic and English.

    import arrawi
    arrawi.use(model="claude-haiku-5-5", key="ANTHROPIC_API_KEY")      # key is the NAME of the environment variable
    table = arrawi.Table("sales.csv", documentation="sales_documentation.csv")
    card = table.ask("Which areas sold the most flats?")
    card = card.redraw(chart_type="column", top=5)
    arrawi.Dashboard(title="...", layout="A B B", cards={"A": arrawi.TextCard("..."), "B": card}, file="page.html")
    arrawi.Narrative(title="...", cards=[arrawi.TextCard("..."), card], file="story.html")
"""
__version__ = "0.1.4.dev0"

from . import charts  # noqa: E402
from .card import Card, ask  # noqa: E402
from .dashboard import Dashboard, TextCard  # noqa: E402
from .documentation import draft_documentation  # noqa: E402
from .model import ArrawiProblem, use  # noqa: E402
from .narrative import Narrative  # noqa: E402
from .table import Table, read_documentation  # noqa: E402

__all__ = ["Table", "Card", "Dashboard", "Narrative", "TextCard", "ask", "use", "draft_documentation", "read_documentation",
           "ArrawiProblem", "charts", "__version__"]
