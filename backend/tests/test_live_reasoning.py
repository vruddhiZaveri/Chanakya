"""Opt-in laptop checks; no fixture output is substituted for local model inference."""

import os
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.core.config import Settings

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.getenv("CHANAKYA_RUN_LIVE_TESTS") != "1",
        reason="Opt in on the machine running local Ollama.",
    ),
]


def prepare(c):
    decision = c.post(
        "/api/v1/sessions",
        json={"query": "Is full deployment approved?", "domain_key": "education"},
    )
    assert decision.status_code == 201, decision.text
    path = "/api/v1/sessions/" + decision.json()["session_id"]
    h = c.post(
        path + "/hypotheses",
        json={
            "expected_session_revision": 1,
            "content": {
                "type": "factual",
                "claim": "Full deployment is approved.",
                "scope": "This synthetic policy scenario.",
            },
        },
    )
    assert h.status_code == 201, h.text
    uploaded = c.post(
        path + "/documents?filename=synthetic-policy.txt&expected_session_revision=1",
        content=b"Only a library pilot is approved. Full deployment is not approved.",
        headers={"Content-Type": "text/plain"},
    )
    assert uploaded.status_code == 201, uploaded.text
    return path, h.json()["hypothesis_id"]


def test_live_bounded_council_and_persistent_audit():
    with TestClient(create_app(Settings()), base_url="http://localhost") as c:
        path, hid = prepare(c)
        snap = c.post(
            path + "/evidence/retrieve",
            json={
                "query": "deployment approval",
                "expected_session_revision": 1,
                "mode": "lexical",
                "limit": 1,
            },
        )
        assert snap.status_code == 200, snap.text
        payload = {
            "expected_session_revision": 1,
            "hypothesis_id": hid,
            "snapshot_id": snap.json()["snapshot_id"],
            "idempotency_key": str(uuid4()),
            "allow_one_additional_retrieval": False,
        }
        response = c.post(path + "/council-runs", json=payload)
        assert response.status_code == 200, response.text
        run = response.json()
        assert run["status"] == "completed"
        assert len(run["result"]["turns"]) == 6
        assert run["result"]["evidence_validation"]["policy_version"] == "exact-quote-v1"
        assert not run["result"]["evidence_validation"]["semantic_support_verified"]
        for turn in run["result"]["turns"]:
            validation = turn["evidence_validation"]
            assert len(validation["checked_quotes"]) == len(turn["output"]["citations"])
            for quote in validation["checked_quotes"]:
                passage = run["result"]["evidence"][quote["alias"]]
                assert passage["excerpt"][quote["excerpt_start_char"]:quote["excerpt_end_char"]] == quote["quote"]
        assert c.post(path + "/council-runs", json=payload).json() == run
        verify = c.get(path + "/council-runs/" + run["id"] + "/verify").json()
        assert verify["valid"]
        print(
            "\nLIVE COUNCIL (inspect evidence support manually):",
            run["result"]["turns"],
        )
        print("LIVE CONSENSUS:", run["result"]["consensus"])
        print("LIVE AUDIT HEAD:", verify["head_hash"])


@pytest.mark.skipif(
    os.getenv("CHANAKYA_RUN_EMBED_TESTS") != "1",
    reason="Install nomic-embed-text:latest and opt in to live embedding verification.",
)
def test_live_hybrid_retrieval():
    with TestClient(create_app(Settings()), base_url="http://localhost") as c:
        path, _ = prepare(c)
        r = c.post(
            path + "/evidence/retrieve",
            json={
                "query": "permission to roll out organisation wide",
                "expected_session_revision": 1,
                "mode": "hybrid",
                "limit": 1,
            },
        )
        assert r.status_code == 200, r.text
        snapshot = r.json()
        assert (
            snapshot["passages"]
            and snapshot["retrieval_details"]["installed_digest_before_call"]
        )
        assert snapshot["retrieval_method"] == "hybrid-bm25-cosine-rrf-v1"
        print("\nLIVE HYBRID PASSAGE:", snapshot["passages"][0]["excerpt"])
