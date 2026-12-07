"""Test containment and dispute preservation, not substantive model correctness."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.intelligence.schemas import Argument
from app.intelligence.evidence_gate import validate_quotes, EvidenceGateError, evidence_summary
from app.intelligence.disputes import assess_disputes
from conftest import envelope
from test_intelligence import setup, out, model_call


def source(text="Only a pilot is approved. Full deployment is not approved."):
    return {"source_id": "source-1", "document_id": "doc-1", "document_version_id": "version-1",
            "document_sha256": "a" * 64, "page": 2, "start_char": 30, "end_char": 30 + len(text), "excerpt": text}


def test_exact_quote_records_unicode_page_offsets_and_version():
    passage = source("नीति: Only a pilot is approved. Full deployment is not approved.")
    checked = validate_quotes(Argument(**out()), {"E1": passage})
    quote = checked["checked_quotes"][0]
    start = passage["excerpt"].index(quote["quote"])
    assert quote["page_start_char"] == 30 + start
    assert quote["page_end_char"] - quote["page_start_char"] == len(quote["quote"])
    assert quote["document_version_id"] == "version-1" and quote["page"] == 2
    assert not checked["semantic_support_verified"] and not checked["source_authenticity_verified"]


@pytest.mark.parametrize("change,reason", [
    ({"quotes": []}, "quote_citation_mismatch"),
    ({"quotes": [{"alias": "E2", "text": "Full deployment is not approved."}]}, "quote_citation_mismatch"),
    ({"quotes": [{"alias": "E1", "text": "Full deployment is approved."}]}, "quote_not_in_passage"),
    ({"quotes": [{"alias": "E1", "text": "full deployment is not approved."}]}, "quote_not_in_passage"),
    ({"quotes": [{"alias": "E1", "text": "Full deployment  is not approved."}]}, "quote_not_in_passage"),
    ({"quotes": [{"alias": "E1", "text": "Full deployment is not approved!"}]}, "quote_not_in_passage"),
    ({"quotes": [{"alias": "E1", "text": "        "}]}, "quote_too_short"),
    ({"citations": ["E1", "E1"]}, "invalid_evidence_alias"),
    ({"citations": ["invented"]}, "invalid_evidence_alias"),
    ({"citations": [], "quotes": []}, "missing_evidence_reference"),
    ({"quotes": [{"alias": "E1", "text": "Full deployment is not approved."}] * 2}, "quote_citation_mismatch"),
])
def test_fabricated_or_misattributed_quotes_are_rejected(change, reason):
    with pytest.raises(EvidenceGateError) as error:
        validate_quotes(Argument(**(out() | change)), {"E1": source()})
    assert error.value.code == reason


def test_uncertain_output_can_abstain_without_evidence():
    value = out("uncertain") | {"citations": [], "quotes": []}
    checked = validate_quotes(Argument(**value), {})
    assert checked["status"] == "no_citations" and checked["checked_quotes"] == []


def test_matching_quote_does_not_certify_unsupported_conclusion():
    # Deliberately inconsistent model inference: membership must not call it verified.
    value = out("supports") | {"argument": "Full deployment is approved."}
    checked = validate_quotes(Argument(**value), {"E1": source()})
    assert checked["status"] == "quotes_matched"
    assert checked["semantic_support_verified"] is False


def test_same_bytes_grouped_without_inventing_independence():
    summary = evidence_summary([], {"E1": source(), "E2": source(), "E3": source() | {"document_sha256": "b" * 64}})
    assert summary["same_file_evidence_groups"] == [["E1", "E2"]]
    assert summary["independent_source_count"] is None


def test_repeated_quote_uses_documented_first_match():
    quote = "Full deployment is not approved."
    checked = validate_quotes(Argument(**out()), {"E1": source(quote + " " + quote)})
    assert checked["checked_quotes"][0]["excerpt_start_char"] == 0
    assert checked["checked_quotes"][0]["match_selection"] == "first_exact_occurrence"


@pytest.mark.parametrize("role_index", range(6))
@pytest.mark.parametrize("position,expected", [("supports", "contested"), ("uncertain", "unresolved")])
def test_no_role_can_silently_erase_disagreement(role_index, position, expected):
    roles = ["evidence_specialist", "domain_specialist", "refuter", "moderator", "jury", "synthesizer"]
    turns = [{"role": role, "output": out(position if i == role_index else "contradicts")} for i, role in enumerate(roles)]
    context = {"hypothesis": {"version_id": "h1", "content": {"claim": "Full deployment is approved."}}}
    assessment = assess_disputes(context, turns)
    assert assessment["status"] == expected
    dispute = assessment["disputes"][0]
    assert dispute["status"] == "unresolved" and dispute["resolution"] is None
    assert not dispute["semantic_conflict_verified"]
    assert len(dispute["participants"]) == 6


def test_quote_validation_is_saved_exported_and_replayed(api_factory):
    app, calls = api_factory(chat=model_call)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        response = c.post(path + "/council-runs", json=payload)
        assert response.status_code == 200, response.text
        run = response.json()
        result = run["result"]
        assert result["evidence_validation"]["checked_quotes"] == 6
        assert result["consensus"]["disputes"] == []
        quote = result["turns"][0]["evidence_validation"]["checked_quotes"][0]
        page = c.get(path + "/documents/" + quote["document_id"] + "/pages/1").json()
        assert page["text"][quote["page_start_char"]:quote["page_end_char"]] == quote["quote"]
        root = path + "/council-runs/" + run["id"]
        assert c.get(root + "/disputes").json()["assessed"]
        assert "Quote check: quotes_matched" in c.get(root + "/report").text
        assert c.post(path + "/council-runs", json=payload).json() == run
        assert len([r for r in calls if r.url.path == "/api/chat"]) == 6
    with TestClient(app, base_url="http://localhost") as c:
        assert c.get(root).json() == run
        assert c.get(root + "/verify").json()["valid"]


def test_wrong_quote_quarantined_then_repaired_before_use(api_factory):
    n = 0
    def chat(req):
        nonlocal n
        n += 1
        value = out()
        if n == 1:
            value["quotes"][0]["text"] = "Full deployment is approved."
        return httpx.Response(200, json=envelope(json.dumps(value)))
    app, _ = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        response = c.post(path + "/council-runs", json=payload)
        assert response.status_code == 200, response.text
        root = path + "/council-runs/" + response.json()["id"]
        events = c.get(root + "/events").json()
        rejected = [e for e in events if e["event"] == "validation_rejected"]
        assert len(rejected) == 1
        assert rejected[0]["payload"]["reason"] == "quote_not_in_passage"
        assert rejected[0]["payload"]["quarantined"]
        accepted = [e for e in events if e["event"] == "argument_accepted"]
        assert len(accepted) == 6 and all(e["payload"]["evidence_validation"]["status"] == "quotes_matched" for e in accepted)
        assert c.get(root + "/verify").json()["valid"]


def test_unrepairable_quote_never_produces_completed_report(api_factory):
    value = out()
    value["quotes"][0]["text"] = "Invented authorisation statement."
    app, _ = api_factory(chat=lambda req: httpx.Response(200, json=envelope(json.dumps(value))))
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        response = c.post(path + "/council-runs", json=payload)
        assert response.status_code == 502
        run = c.get(path + "/council-runs").json()["items"][0]
        assert run["status"] == "failed" and run["result"] is None
        root = path + "/council-runs/" + run["id"]
        assert c.get(root + "/report").status_code == 409
        assert c.get(root + "/disputes").status_code == 409
        assert c.get(root + "/verify").json()["valid"]
        assert not app.state.baseline._lock.locked()


def test_conflict_survives_jury_and_is_exported_as_unresolved(api_factory):
    n = 0
    def chat(req):
        nonlocal n
        n += 1
        return httpx.Response(200, json=envelope(json.dumps(out("supports" if n == 1 else "contradicts"))))
    app, _ = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        response = c.post(path + "/council-runs", json=payload)
        assert response.status_code == 200, response.text
        run = response.json()
        root = path + "/council-runs/" + run["id"]
        disputes = c.get(root + "/disputes").json()["items"]
        assert disputes[0]["status"] == "unresolved"
        graph = c.get(root + "/graph").json()
        assert graph["acyclic"] and any(n["kind"] == "dispute" for n in graph["nodes"])
        assert "## Unresolved disputes" in c.get(root + "/report").text
        assert c.get(root + "/verify").json()["valid"]


def test_dispute_route_enforces_session_ownership(api_factory):
    app, _ = api_factory(chat=model_call)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        run = c.post(path + "/council-runs", json=payload).json()
        other = c.post("/api/v1/sessions", json={"query": "Unrelated decision for ownership check"}).json()["session_id"]
        assert c.get("/api/v1/sessions/" + other + "/council-runs/" + run["id"] + "/disputes").status_code == 404


def test_historical_result_keeps_legacy_status_without_fabricating_checks(api_factory):
    app, _ = api_factory(chat=model_call)
    with TestClient(app, base_url="http://localhost") as c:
        path, payload, _ = setup(c)
        # Build a historical record through the repository rather than mutate an audited run.
        from app.intelligence.schemas import CouncilRequest
        request = CouncilRequest.model_validate(payload)
        sid = path.split("/")[-1]
        context = app.state.councils.context(sid, request)
        old = app.state.councils.start(sid, request, context)
        legacy = {"question": "Historical question", "consensus": {"status": "agreed"},
                  "final_brief": {"recommendation": "Historical advisory", "limitations": []},
                  "turns": [{"role": "jury", "output": {k:v for k,v in out().items() if k != "quotes"}}],
                  "evidence": {}, "model": "qwen2.5:3b", "registry_digest_before_call": "a"*64,
                  "inference": {"status": "not_assessed"}}
        app.state.councils.finish(sid, old["id"], "completed", legacy)
        root = path + "/council-runs/" + old["id"]
        assessment = c.get(root + "/disputes").json()
        assert not assessment["assessed"] and assessment["items"] == []
        assert "Historical advisory" in c.get(root + "/report").text
        replay = c.post(path + "/council-runs", json=payload).json()
        assert replay["result"] == legacy and "evidence_validation" not in replay["result"]
