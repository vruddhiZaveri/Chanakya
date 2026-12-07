import asyncio
import json
from uuid import uuid4
import pytest
import httpx
from fastapi.testclient import TestClient
from sqlalchemy import text
from app.core.errors import BackendError
from app.intelligence.schemas import BeliefModel
from app.intelligence.inference import posterior, evaluate
from app.intelligence.service import validate_graph
from app.intelligence.retrieval import normalize, HybridRetrieval
from app.intelligence.schemas import HybridRequest
from app.main import create_app
from app.core.config import Settings
from app.llm.ollama import OllamaProvider
from conftest import envelope, registry


def setup(client):
    decision = client.post(
        "/api/v1/sessions",
        json={"query": "Is full deployment approved?", "domain_key": "education"},
    )
    assert decision.status_code == 201, decision.text
    path = "/api/v1/sessions/" + decision.json()["session_id"]
    h = client.post(
        path + "/hypotheses",
        json={
            "expected_session_revision": 1,
            "content": {
                "type": "factual",
                "claim": "Full deployment is approved.",
                "scope": "The organisation policy.",
            },
        },
    )
    assert h.status_code == 201, h.text
    upload = client.post(
        path + "/documents?filename=policy.txt&expected_session_revision=1",
        content=b"Only a library pilot is approved. Full deployment is not approved.",
        headers={"Content-Type": "text/plain"},
    )
    assert upload.status_code == 201, upload.text
    found = client.post(
        path + "/evidence/search",
        json={
            "query": "deployment approved",
            "expected_session_revision": 1,
            "limit": 1,
        },
    )
    assert found.status_code == 201, found.text
    payload = {
        "expected_session_revision": 1,
        "snapshot_id": found.json()["snapshot_id"],
        "hypothesis_id": h.json()["hypothesis_id"],
        "idempotency_key": str(uuid4()),
    }
    return path, payload, found.json()


def out(position="contradicts", query=""):
    return {
        "position": position,
        "argument": "Only the library pilot is approved; full deployment is not approved.",
        "citations": ["E1"],
        "quotes": [{"alias": "E1", "text": "Full deployment is not approved."}],
        "limitations": ["Only the supplied policy was assessed."],
        "next_query": query,
    }


def model_call(req):
    return httpx.Response(200, json=envelope(json.dumps(out())))


def test_complete_council_real_calls_graph_audit_export_and_replay(api_factory):
    app, calls = api_factory(chat=model_call)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, evidence = setup(c)
        response = c.post(path + "/council-runs", json=payload)
        assert response.status_code == 200, response.text
        run = response.json()
        result = run["result"]
        rid = run["id"]
        assert run["status"] == "completed"
        assert len([x for x in calls if x.url.path == "/api/chat"]) == 6
        assert len(result["turns"]) == 6 and result["consensus"]["status"] == "agreed"
        assert result["inference"]["posterior"] is None
        assert (
            result["semantic_support_verified"] is False
            and result["independent_experts"] is False
        )
        assert c.post(path + "/council-runs", json=payload).json() == run
        assert len([x for x in calls if x.url.path == "/api/chat"]) == 6
        assert c.get(path + "/council-runs/" + rid).json() == run
        g = c.get(path + "/council-runs/" + rid + "/graph").json()
        assert len(g["nodes"]) == 8 and g["acyclic"]
        audit = c.get(path + "/council-runs/" + rid + "/events").json()
        assert len([x for x in audit if x["event"] == "model_response"]) == 6
        verified = c.get(path + "/council-runs/" + rid + "/verify").json()
        assert verified["valid"]
        assert c.get(
            path
            + "/council-runs/"
            + rid
            + "/verify?expected_head="
            + verified["head_hash"]
        ).json()["valid"]
        assert not c.get(
            path + "/council-runs/" + rid + "/verify?expected_head=" + "a" * 64
        ).json()["valid"]
        report = c.get(path + "/council-runs/" + rid + "/report")
        assert "text/markdown" in report.headers["content-type"]
        assert evidence["passages"][0]["source_id"] in report.text
        assert c.get(path + "/council-runs").json()["total"] == 1


def test_conflicting_agents_are_not_forced_to_agree(api_factory):
    n = 0

    def chat(req):
        nonlocal n
        n += 1
        return httpx.Response(
            200, json=envelope(json.dumps(out("supports" if n == 1 else "contradicts")))
        )

    app, _ = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        r = c.post(path + "/council-runs", json=payload)
        assert r.status_code == 200, r.text
        assert r.json()["result"]["consensus"]["status"] == "contested"


def test_moderator_requests_one_scoped_real_retrieval(api_factory):
    def chat(req):
        system = json.loads(req.content)["messages"][0]["content"]
        return httpx.Response(
            200,
            json=envelope(
                json.dumps(
                    out(
                        query="library approval" if "Role: moderator." in system else ""
                    )
                )
            ),
        )

    app, _ = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        r = c.post(path + "/council-runs", json=payload)
        assert r.status_code == 200, r.text
        data = r.json()["result"]
        assert len(data["snapshots"]) == 2
        assert data["additional_retrieval"]["method"] == "lexical-bm25-v1"
        assert data["additional_retrieval"]["added_aliases"] == []
        assert (
            len(
                [
                    x
                    for x in c.get(
                        path + "/council-runs/" + r.json()["id"] + "/events"
                    ).json()
                    if x["event"] == "additional_retrieval"
                ]
            )
            == 1
        )


@pytest.mark.parametrize(
    "bad",
    [
        {"citations": ["invented"]},
        {"position": "supports", "citations": []},
        {"confidence": 0.9},
        {"next_query": "not allowed from specialist"},
    ],
)
def test_invalid_agents_fail_with_auditable_history(api_factory, bad):
    app, calls = api_factory(
        chat=lambda req: httpx.Response(200, json=envelope(json.dumps(out() | bad)))
    )
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        r = c.post(path + "/council-runs", json=payload)
        assert r.status_code == 502, r.text
        saved = c.get(path + "/council-runs").json()["items"][0]
        assert saved["status"] == "failed"
        assert saved["result"] is None
        assert c.get(path + "/council-runs/" + saved["id"] + "/verify").json()["valid"]
        assert len([x for x in calls if x.url.path == "/api/chat"]) == 2
        assert c.post(path + "/council-runs", json=payload).json() == saved


def test_stale_brief_and_cross_session_rejected(client):
    path, payload, _ = setup(client)
    payload["expected_session_revision"] = 2
    assert client.post(path + "/council-runs", json=payload).status_code == 409
    other = client.post(
        "/api/v1/sessions", json={"query": "Another unrelated decision question"}
    ).json()["session_id"]
    payload["expected_session_revision"] = 1
    assert (
        client.post(
            "/api/v1/sessions/" + other + "/council-runs", json=payload
        ).status_code
        == 404
    )
    assert client.get(path + "/council-runs").json()["total"] == 0


def test_idempotency_conflict_and_session_isolation(api_factory):
    app, _ = api_factory(chat=model_call)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        run = c.post(path + "/council-runs", json=payload).json()
        assert (
            c.post(
                path + "/council-runs",
                json=payload | {"allow_one_additional_retrieval": False},
            ).status_code
            == 409
        )
        other = c.post(
            "/api/v1/sessions", json={"query": "Another unrelated decision question"}
        ).json()["session_id"]
        assert (
            c.get(
                "/api/v1/sessions/" + other + "/council-runs/" + run["id"]
            ).status_code
            == 404
        )


def test_no_unjustified_inference(client):
    path, payload, e = setup(client)
    payload["belief_model"] = {
        "prior": 0.5,
        "observed_source_id": "unknown",
        "likelihood_if_true": 0.9,
        "likelihood_if_false": 0.1,
        "rationale": "A deliberately supplied test model, not a calibrated estimate.",
    }
    assert client.post(path + "/council-runs", json=payload).status_code == 422
    assert client.get(path + "/council-runs").json()["total"] == 0


def test_binary_math_and_positive_voi():
    assert posterior(0.5, 0.8, 0.2) == pytest.approx(0.8)
    model = BeliefModel(
        prior=0.5,
        rationale="Synthetic symmetric utility and informative measurement.",
        signal_if_true=0.9,
        signal_if_false=0.1,
        acquisition_cost=0.1,
    )
    r = evaluate(model, "predictive", set())
    assert r["voi"]["expected_value_of_sample_information"] == pytest.approx(0.8)
    assert (
        r["voi"]["net_value"] == pytest.approx(0.7) and r["voi"]["collect_information"]
    )
    assert sum(x["probability"] for x in r["voi"]["branches"]) == pytest.approx(1)
    assert not r["calibrated"]


def test_uninformative_signal_has_zero_voi_and_cost_blocks_acquisition():
    model = BeliefModel(
        prior=0.5,
        rationale="Synthetic noninformative signal model for a unit test.",
        signal_if_true=0.5,
        signal_if_false=0.5,
        acquisition_cost=0.1,
    )
    value = evaluate(model, "factual", set())["voi"]
    assert value["expected_value_of_sample_information"] == 0
    assert not value["collect_information"]


@pytest.mark.parametrize("kind", ["normative", "comparative", "causal"])
def test_binary_inference_rejects_incompatible_types(kind):
    with pytest.raises(BackendError):
        evaluate(
            BeliefModel(
                prior=0.5,
                rationale="Explicit synthetic model without identification assumptions.",
            ),
            kind,
            set(),
        )


def test_impossible_evidence_and_partial_models_rejected():
    with pytest.raises(BackendError):
        posterior(0.5, 0, 0)
    with pytest.raises(ValueError):
        BeliefModel(
            prior=0.5,
            rationale="Partial synthetic model is invalid.",
            likelihood_if_true=0.5,
        )
    with pytest.raises(ValueError):
        BeliefModel(prior=float("nan"), rationale="Invalid finite probability model.")


def test_graph_rejects_cycles_and_missing_nodes():
    with pytest.raises(ValueError):
        validate_graph(
            [{"id": "a"}, {"id": "b"}],
            [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}],
        )
    with pytest.raises(ValueError):
        validate_graph([{"id": "a"}], [{"from": "a", "to": "b"}])


@pytest.mark.parametrize(
    "value", [[], [0, 0], [float("nan"), 1], [float("inf"), 1], ["x", 1]]
)
def test_invalid_vectors_rejected(value):
    with pytest.raises(BackendError):
        normalize(value)


def test_council_starts_are_recovered_not_reexecuted(api_factory):
    app, _ = api_factory(chat=model_call)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        from app.intelligence.schemas import CouncilRequest

        req = CouncilRequest.model_validate(payload)
        context = app.state.councils.context(path.split("/")[-1], req)
        run = app.state.councils.start(path.split("/")[-1], req, context)
        app.state.councils.recover()
        saved = c.get(path + "/council-runs/" + run["id"]).json()
        assert saved["status"] == "interrupted"
        assert c.get(path + "/council-runs/" + run["id"] + "/verify").json()["valid"]
        assert c.post(path + "/council-runs", json=payload).json() == saved


def test_hybrid_embeddings_cache_digest_and_source_offsets(isolated_database):
    calls = []

    def handle(req):
        calls.append(req)
        if req.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [{"name": "nomic-embed-text:latest", "digest": "b" * 64}]
                },
            )
        if req.url.path == "/api/embed":
            p = json.loads(req.content)
            assert p["truncate"] is False and p["options"]["num_gpu"] == 0
            return httpx.Response(
                200,
                json={"model": "nomic-embed-text:latest", "embeddings": [[1.0, 0.5]]},
            )
        raise AssertionError(req.url.path)

    transport = httpx.MockTransport(handle)
    provider_client = httpx.AsyncClient(
        base_url="http://127.0.0.1:11434", transport=transport
    )
    app = create_app(
        Settings(_env_file=None),
        lambda client, settings: OllamaProvider(provider_client, settings),
    )
    with TestClient(app, base_url="http://localhost") as c:
        path, _, _ = setup(c)
        payload = {
            "query": "authorisation scope",
            "expected_session_revision": 1,
            "limit": 2,
            "mode": "hybrid",
        }
        r = c.post(path + "/evidence/retrieve", json=payload)
        assert r.status_code == 200, r.text
        snapshot = r.json()
        assert snapshot["retrieval_method"] == "hybrid-bm25-cosine-rrf-v1"
        assert snapshot["retrieval_details"]["installed_digest_before_call"] == "b" * 64
        assert len([x for x in calls if x.url.path == "/api/embed"]) == 2
        assert c.post(path + "/evidence/retrieve", json=payload).status_code == 200
        assert len([x for x in calls if x.url.path == "/api/embed"]) == 2
        p = snapshot["passages"][0]
        page = c.get(path + "/documents/" + p["document_id"] + "/pages/1").json()[
            "text"
        ]
        assert page[p["start_char"] : p["end_char"]] == p["excerpt"]
    asyncio.run(provider_client.aclose())


def test_lexical_mode_does_not_require_embedding_model(client):
    path, _, _ = setup(client)
    r = client.post(
        path + "/evidence/retrieve",
        json={
            "query": "deployment approved",
            "expected_session_revision": 1,
            "mode": "lexical",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["retrieval_method"] == "lexical-bm25-v1"


def test_model_failure_is_durable_and_shared_lock_released(api_factory):
    app, _ = api_factory(
        chat=lambda req: httpx.Response(503, json={"error": "runner unavailable"})
    )
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        assert c.post(path + "/council-runs", json=payload).status_code == 503
        run = c.get(path + "/council-runs").json()["items"][0]
        assert run["status"] == "failed" and not app.state.baseline._lock.locked()
        assert c.get(path + "/council-runs/" + run["id"] + "/verify").json()["valid"]


def test_council_rejects_model_capacity_contention(api_factory):
    app, _ = api_factory(chat=model_call)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        asyncio.run(app.state.baseline._lock.acquire())
        try:
            assert c.post(path + "/council-runs", json=payload).status_code == 429
        finally:
            app.state.baseline._lock.release()
        assert c.get(path + "/council-runs").json()["total"] == 0


def test_actual_belief_model_recorded_with_completed_council(api_factory):
    app, _ = api_factory(chat=model_call)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, e = setup(c)
        payload["belief_model"] = {
            "prior": 0.5,
            "observed_source_id": e["passages"][0]["source_id"],
            "likelihood_if_true": 0.1,
            "likelihood_if_false": 0.9,
            "rationale": "Synthetic hypothetical likelihoods, deliberately not empirical calibration.",
        }
        r = c.post(path + "/council-runs", json=payload)
        assert r.status_code == 200, r.text
        belief = r.json()["result"]["inference"]
        assert belief["posterior"] == pytest.approx(0.1)
        assert (
            belief["status"] == "conditional_on_human_model" and belief["voi"] is None
        )


def test_audit_triggers_and_detection_of_inconsistent_edits(api_factory):
    app, _ = api_factory(chat=model_call)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        r = c.post(path + "/council-runs", json=payload)
        assert r.status_code == 200, r.text
        rid = r.json()["id"]
        sid = path.split("/")[-1]
        from sqlalchemy.exc import IntegrityError

        with pytest.raises(BackendError):
            with app.state.database.transaction(write=True) as db:
                db.execute(
                    text("UPDATE council_audit SET event='edited' WHERE run_id=:id"),
                    {"id": rid},
                )
        # An owner can remove triggers. The verifier must still detect an inconsistent edit.
        with app.state.database.transaction(write=True) as db:
            db.execute(text("DROP TRIGGER council_audit_no_update"))
            db.execute(
                text(
                    "UPDATE council_audit SET event='edited' WHERE run_id=:id AND sequence=2"
                ),
                {"id": rid},
            )
        assert not app.state.councils.verify(sid, rid)["valid"]


def test_revision_changed_mid_council_fails_without_publishing(api_factory):
    app = None
    sid = None
    done = False

    def chat(req):
        nonlocal done
        if not done:
            done = True
            from app.decisions.schemas import BriefUpdate

            app.state.decisions.update_session(
                sid,
                BriefUpdate(
                    expected_revision=1,
                    brief={"query": "Is a different deployment approved?"},
                    revision_reason="Change scope during execution.",
                ),
            )
        return model_call(req)

    app, _ = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        sid = path.split("/")[-1]
        r = c.post(path + "/council-runs", json=payload)
        assert r.status_code == 409, r.text
        saved = c.get(path + "/council-runs").json()["items"][0]
        assert saved["status"] == "failed" and saved["result"] is None


def test_missing_embedding_model_is_explicit_and_no_lexical_fallback(api_factory):
    app, _ = api_factory()
    with TestClient(app, base_url="http://localhost") as c:
        path, _, _ = setup(c)
        r = c.post(
            path + "/evidence/retrieve",
            json={
                "query": "deployment permission",
                "expected_session_revision": 1,
                "mode": "hybrid",
            },
        )
        assert (
            r.status_code == 503 and r.json()["error"]["code"] == "model_not_installed"
        )


def test_repair_succeeds_and_is_counted_in_real_events(api_factory):
    n = 0

    def chat(req):
        nonlocal n
        n += 1
        return httpx.Response(
            200,
            json=envelope(
                json.dumps(out() | ({"citations": ["invalid"]} if n == 1 else {}))
            ),
        )

    app, calls = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        r = c.post(path + "/council-runs", json=payload)
        assert r.status_code == 200, r.text
        assert len([x for x in calls if x.url.path == "/api/chat"]) == 7
        events = c.get(path + "/council-runs/" + r.json()["id"] + "/events").json()
        assert sum(x["event"] == "validation_rejected" for x in events) == 1


def test_nonpositive_explicit_voi_stops_optional_retrieval(api_factory):
    def chat(req):
        system = json.loads(req.content)["messages"][0]["content"]
        return httpx.Response(
            200,
            json=envelope(
                json.dumps(
                    out(
                        query="library approval" if "Role: moderator." in system else ""
                    )
                )
            ),
        )

    app, _ = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        payload["belief_model"] = {
            "prior": 0.5,
            "rationale": "Synthetic no-information measurement with strictly positive cost.",
            "signal_if_true": 0.5,
            "signal_if_false": 0.5,
            "acquisition_cost": 0.1,
        }
        response = c.post(path + "/council-runs", json=payload)
        assert response.status_code == 200, response.text
        run = response.json()
        assert len(run["result"]["snapshots"]) == 1
        assert not run["result"]["inference"]["voi"]["collect_information"]
        events = c.get(path + "/council-runs/" + run["id"] + "/events").json()
        assert any(x["event"] == "information_check" for x in events)
        assert not any(x["event"] == "additional_retrieval" for x in events)


def test_observed_and_future_signals_require_explicit_independence():
    value = {
        "prior": 0.5,
        "observed_source_id": "S1",
        "likelihood_if_true": 0.8,
        "likelihood_if_false": 0.2,
        "signal_if_true": 0.9,
        "signal_if_false": 0.1,
        "rationale": "Synthetic independent tests under an explicitly stated hypothesis.",
    }
    with pytest.raises(ValueError):
        BeliefModel(**value)
    model = BeliefModel(**value, assume_signal_independent_given_hypothesis=True)
    assert evaluate(model, "factual", {"S1"})["posterior"] == pytest.approx(0.8)


@pytest.mark.parametrize(
    "kind,details,keyword",
    [
        ("factual", {}, "primary evidence"),
        (
            "causal",
            {
                "cause": "Training",
                "effect": "Performance",
                "assumptions": ["No concurrent intervention."],
            },
            "confounders",
        ),
        (
            "comparative",
            {
                "alternatives": ["Pilot", "Deployment"],
                "criteria": ["Policy compliance"],
            },
            "comparable evidence",
        ),
        (
            "predictive",
            {"measurable_outcome": "Approval granted", "time_horizon": "Next month"},
            "time horizons",
        ),
        (
            "diagnostic",
            {
                "latent_state": "Approval status",
                "observations": ["A limited pilot is described."],
            },
            "base-rate evidence",
        ),
        ("normative", {"values": ["Safety", "Accessibility"]}, "affected parties"),
    ],
)
def test_typed_policies_are_used_in_executed_calls(api_factory, kind, details, keyword):
    app, calls = api_factory(chat=model_call)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        h = c.post(
            path + "/hypotheses",
            json={
                "expected_session_revision": 1,
                "content": {
                    "type": kind,
                    "claim": "The proposed deployment warrants further investigation.",
                    "scope": "Synthetic policy scenario.",
                    **details,
                },
            },
        )
        assert h.status_code == 201, h.text
        payload["hypothesis_id"] = h.json()["hypothesis_id"]
        result = c.post(path + "/council-runs", json=payload)
        assert result.status_code == 200, result.text
        actual = [json.loads(x.content) for x in calls if x.url.path == "/api/chat"]
        assert keyword in actual[0]["messages"][0]["content"]
        assert "Typed policy:" in actual[4]["messages"][0]["content"]
        # The second specialist has no anchoring argument from the first specialist.
        assert json.loads(actual[1]["messages"][1]["content"])["prior_arguments"] == []
