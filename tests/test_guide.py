"""What the README and the help say is what Arrawi does."""
import inspect
import os
import re

import arrawi
from arrawi.table import Table

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # the repository: the package under test may be an installed copy
README = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()


def test_table_ask_shows_every_setting():
    ours, theirs = inspect.signature(Table.ask), inspect.signature(arrawi.ask)
    assert list(ours.parameters.values())[1:] == list(theirs.parameters.values())[1:]
    assert all(name in Table.ask.__doc__ for name in ours.parameters if name not in ("self", "question"))


def test_the_first_lesson_runs_as_written():
    lesson = README.split("## Your first card")[1].split("## ")[0]
    code = re.findall(r"```python\n(.*?)```", lesson, re.S)
    assert len(code) == 2

    def model(system, message, form, step=None):
        if step == "analyst":
            return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": ["a"],
                    "sql": "SELECT area, AVG(price) AS average_price FROM flats GROUP BY 1 ORDER BY 2 DESC", "task": "cn.rank", "chart": ""}
        return {"title": "Old Town is dearest", "subtitle": "Average price", "text": "Old Town averages AED 1,500,000.", "unit": "", "highlight": ""}
    first = code[0].replace('arrawi.use(model="claude-haiku-5-5", key="ANTHROPIC_API_KEY")', "").replace('price?")', 'price?", model=model)')
    here = {"model": model}
    exec(first + "\n" + code[1], here)
    result = dict(here["card"].result.values.tolist())
    assert result == {"Old Town": 1_500_000, "Marina": 1_050_000, "Deira": 600_000} and here["card"].checks == []
    for number in ("1,500,000", "1,050,000", "600,000"):
        assert number in lesson


def test_the_version_is_one_number():
    with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as file:
        assert f'version = "{arrawi.__version__}"' in file.read()
    assert f"({arrawi.__version__})" in README
