"""A card saved by 0.1.4 cannot say whether documentation was refused, so it stays off."""
from pathlib import Path

import pandas as pd
import pytest

import arrawi


DEFINITION = "SYNTHETIC_FEE_DEFINITION"
FIXTURE = Path(__file__).parent / "fixtures" / "card_saved_by_014.json"


def recorder(calls):
    def reply(system, message, form, step=None):
        calls.append((step, message))
        if step == "analyst":
            return dict(possible=True, sql="SELECT fee FROM t", chart="", task="",
                        outline=[], reason="", nearest_columns=[], missing_columns=[])
        assert step == "writer"
        return dict(title="Fees", subtitle="", text="It was 70.", unit="", highlight="")
    return reply


@pytest.mark.parametrize("change", [dict(sql="SELECT fee FROM t"), dict(prompt="How much now?")],
                         ids=["sql", "prompt"])
def test_legacy_unknown_preference_does_not_opt_in(change):
    """The same stored flags represented both opt-in and opt-out in 0.1.4."""
    calls = []
    with arrawi.Table(pd.DataFrame({"fee": [70]}), name="t", documentation={"fee": DEFINITION}) as t:
        t.use(model=recorder(calls))
        old = arrawi.Card.load(FIXTURE, table=t)
        assert old.settings["arrawi"] == "0.1.4"
        assert old.context["documentation"] is False and "documentation_asked" not in old.context
        assert old.data["documentation"] == "none"
        try:
            new = old.requery(**change)
        except arrawi.ArrawiProblem as exc:
            # Requiring an explicit choice before any call is also safe.
            assert not calls and "documentation" in str(exc).lower()
            return
        assert new.status == "answered"
        assert calls
        assert not [step for step, msg in calls if DEFINITION in msg]
        assert new.context["documentation"] is False


@pytest.mark.parametrize("allowed", [False, True])
def test_current_round_trip_retains_explicit_choice(allowed, tmp_path):
    calls = []
    with arrawi.Table(pd.DataFrame({"fee": [70]}), name="t") as t:
        t.use(model=recorder(calls))
        first = t.ask("How much?", sql="SELECT fee FROM t", documentation=allowed, stats=False)
        path = tmp_path / "current.json"
        first.save(path)
        t.document({"fee": DEFINITION})
        calls.clear()
        new = arrawi.Card.load(path, table=t).requery(prompt="How much now?")
        assert new.status == "answered"
        assert [k for k, _ in calls] == ["analyst", "writer"]
        assert all((DEFINITION in msg) == allowed for k, msg in calls)
        assert new.context["documentation"] is allowed
