"""The one kind of error Arrawi raises on purpose: something it cannot do, said in one plain sentence.

    try:
        card = card.redraw(chart_type="pie")
    except arrawi.ArrawiProblem as problem:
        print(problem)

In a notebook an ArrawiProblem shows as its one sentence. To see the full report with the lines of code:
arrawi.problem.SHORT = False
"""


SHORT = True                 # in a notebook, show the sentence alone. arrawi.problem.SHORT = False shows the lines of code too


class ArrawiProblem(Exception):
    """Something Arrawi cannot do, said in one plain sentence."""

    def __getattr__(self, name):
        # A notebook asks an error whether it has _render_traceback_, and shows what that gives in place of the lines
        # of code that led to the error. Plain Python never asks, and prints the error as usual.
        if name == "_render_traceback_" and SHORT:
            return self._sentence
        raise AttributeError(name)

    def _sentence(self):
        sentence = str(self).strip()
        return ["\x1b[1;31mArrawi:\x1b[0m " + sentence[:1].upper() + sentence[1:]]
