"""documentation=False holds in a narrative too, also when the model is asked again."""
import pandas as pd
import pytest

import arrawi


@pytest.mark.parametrize("where", ["opening", "card", "closing"])
def test_currency_from_hidden_documentation_is_never_sent_on_retry(where):
    messages = []
    plain = "The price was 70."
    wrong = "The price was USD 70."

    def reply(system, message, schema, step=None):
        messages.append((step, message))
        item = {"title": "Price", "subtitle": "Cost", "text": plain}
        if step == "writer":
            return {**item, "unit": "", "highlight": ""}
        assert step == "narrator"
        if where == "card":
            item["text"] = wrong
        return {"title": "", "subtitle": "", "opening": wrong if where == "opening" else "",
                "closing": wrong if where == "closing" else "", "items": [item]}

    table = arrawi.Table(pd.DataFrame({"n": [70]}), name="t", documentation={"n": "Price in AED"})
    card = table.ask("Price?", sql="SELECT n FROM t", documentation=False, stats=False, model=reply)
    assert card.status == "answered" and card.context["documentation"] is False
    arrawi.Narrative(cards=[card]).reword(model=reply)
    assert [step for step, _ in messages] == ["writer", "narrator", "narrator"]
    for step, text in messages:
        assert "AED" not in text, (step, text)
