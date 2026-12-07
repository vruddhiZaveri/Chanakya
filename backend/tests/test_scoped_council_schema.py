import json
import httpx
import pytest
from fastapi.testclient import TestClient
from app.intelligence.service import argument_schema
from conftest import envelope
from test_intelligence import setup, out


@pytest.mark.parametrize("role", ["evidence_specialist", "domain_specialist", "refuter", "jury", "synthesizer"])
def test_nonmoderator_schema_locks_retrieval_and_uses_actual_aliases(role):
    schema = argument_schema(role, {"E1": {}, "E2": {}})
    assert schema["properties"]["citations"]["items"]["enum"] == ["E1", "E2"]
    assert schema["properties"]["next_query"]["enum"] == [""]
    assert schema["$defs"]["EvidenceQuote"]["properties"]["alias"]["enum"] == ["E1", "E2"]
    assert schema["properties"]["citations"]["uniqueItems"]


def test_schema_regenerates_after_retrieval_without_mutating_other_calls():
    before = argument_schema("moderator", {"E1": {}})
    after = argument_schema("jury", {"E1": {}, "E2": {}, "E3": {}})
    assert before["properties"]["citations"]["items"]["enum"] == ["E1"]
    assert after["properties"]["citations"]["items"]["enum"] == ["E1", "E2", "E3"]
    assert "enum" not in before["properties"]["next_query"]


def test_observed_malformed_citation_is_rejected_and_retry_gets_specific_feedback(api_factory):
    requests = []
    def chat(req):
        payload = json.loads(req.content)
        requests.append(payload)
        value = out()
        if len(requests) == 1:
            value.update(citations=["{E1, 'No"], next_query="Can you provide exceptions?")
        return httpx.Response(200, json=envelope(json.dumps(value)))
    app, _ = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        response = c.post(path + "/council-runs", json=payload)
        assert response.status_code == 200, response.text
        assert len(requests) == 7
        assert "invalid_evidence_alias" in requests[1]["messages"][0]["content"]
        assert "never a citation sentence" in requests[1]["messages"][0]["content"]
        assert requests[0]["format"]["properties"]["next_query"]["enum"] == [""]
        events = c.get(path + "/council-runs/" + response.json()["id"] + "/events").json()
        assert len([e for e in events if e["event"] == "validation_rejected"]) == 1
        assert len([e for e in events if e["event"] == "argument_accepted"]) == 6


def test_backend_still_rejects_role_violation_if_provider_ignores_schema(api_factory):
    app, _ = api_factory(chat=lambda req: httpx.Response(200, json=envelope(json.dumps(out(query="Find exceptions")))))
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        response = c.post(path + "/council-runs", json=payload)
        assert response.status_code == 502
        run = c.get(path + "/council-runs").json()["items"][0]
        events = c.get(path + "/council-runs/" + run["id"] + "/events").json()
        assert [e["payload"]["reason"] for e in events if e["event"] == "validation_rejected"] == ["retrieval_not_allowed"] * 2
        assert run["result"] is None
