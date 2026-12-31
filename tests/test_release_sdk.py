"""The first lesson of the guide through the installed provider package, with no key and no network."""
import json

import pandas as pd
import pytest

import arrawi
from arrawi import model


def test_sdk_serializes_first_lesson_and_reads_structured_replies(monkeypatch):
    anthropic = pytest.importorskip("anthropic")
    http = pytest.importorskip("httpx2")
    actual_client = anthropic.Anthropic
    sent = []

    def handle(request):
        assert request.url.host == "arrawi.invalid"
        body = json.loads(request.content)
        sent.append(body)
        output = body["output_config"]
        assert output["format"]["type"] == "json_schema"
        assert output["effort"] == "low"
        if len(sent) == 1:
            reply = dict(possible=True, reason="", missing_columns=[], nearest_columns=[],
                         outline=["Rank by average price."], task="cn.rank", chart="",
                         sql="SELECT area, AVG(price) AS average_price FROM flats GROUP BY 1 ORDER BY 2 DESC")
        else:
            reply = dict(title="Old Town leads", subtitle="Average price",
                         text="Old Town averages AED 1,500,000.", unit="", highlight="")
        assert set(output["format"]["schema"]["required"]) <= set(reply)
        return http.Response(200, json={
            "id": "synthetic", "type": "message", "role": "assistant", "model": body["model"],
            "stop_reason": "end_turn", "stop_sequence": None,
            "content": [{"type": "text", "text": json.dumps(reply)}],
            "usage": {"input_tokens": 10, "output_tokens": 20},
        })

    def offline_client(**kwargs):
        return actual_client(**kwargs, base_url="https://arrawi.invalid", max_retries=0,
                             http_client=http.Client(transport=http.MockTransport(handle)))

    monkeypatch.setattr(anthropic, "Anthropic", offline_client)
    monkeypatch.setenv("ARRAWI_OFFLINE_TEST_KEY", "synthetic")
    monkeypatch.setattr(model, "SETTINGS", dict(model.SETTINGS))
    arrawi.use(model="claude-haiku-5-5", key="ARRAWI_OFFLINE_TEST_KEY", effort="low")
    frame = pd.DataFrame({"area": ["Marina", "Marina", "Old Town", "Deira"],
                          "price": [1_200_000, 900_000, 1_500_000, 600_000]})
    with arrawi.Table(frame, name="flats", documentation={"price": "The price of the flat in AED"}) as table:
        card = table.ask("Which area has the highest average price?")
    assert card.status == "answered" and not card.checks
    assert len(sent) == 2 and [r["step"] for r in card.log] == ["analyst", "writer"]
    assert card.log[-1]["tokens"] == {"input_tokens": 10, "output_tokens": 20}
    assert dict(card.result.values.tolist()) == {"Old Town": 1_500_000, "Marina": 1_050_000, "Deira": 600_000}
