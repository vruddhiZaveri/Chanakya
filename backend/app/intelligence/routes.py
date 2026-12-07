from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Request, Query
from starlette.responses import PlainTextResponse
from app.core.errors import BackendError
from app.intelligence.schemas import HybridRequest, CouncilRequest

router = APIRouter(prefix="/api/v1/sessions/{session_id}", tags=["Local reasoning"])


@router.post("/evidence/retrieve")
async def retrieve(session_id: UUID, payload: HybridRequest, request: Request):
    return await request.app.state.hybrid.search(str(session_id), payload)


@router.post("/council-runs")
async def execute(session_id: UUID, payload: CouncilRequest, request: Request):
    return await request.app.state.council_service.run(str(session_id), payload)


@router.get("/council-runs")
def listing(
    session_id: UUID,
    request: Request,
    limit: Annotated[int, Query(ge=1, le=10)] = 5,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
):
    return request.app.state.councils.listing(str(session_id), limit, offset)


@router.get("/council-runs/{run_id}")
def get(session_id: UUID, run_id: UUID, request: Request):
    return request.app.state.councils.get(str(session_id), str(run_id))


@router.get("/council-runs/{run_id}/events")
def events(session_id: UUID, run_id: UUID, request: Request):
    return request.app.state.councils.history(str(session_id), str(run_id))


@router.get("/council-runs/{run_id}/verify")
def verify(
    session_id: UUID,
    run_id: UUID,
    request: Request,
    expected_head: Annotated[str | None, Query(pattern="^[0-9a-f]{64}$")] = None,
):
    return request.app.state.councils.verify(
        str(session_id), str(run_id), expected_head
    )


@router.get("/council-runs/{run_id}/graph")
def graph(session_id: UUID, run_id: UUID, request: Request):
    row = request.app.state.councils.get(str(session_id), str(run_id))
    if not row["result"]:
        raise BackendError(
            "result_not_available",
            "This run has no completed graph; inspect its execution events.",
            409,
        )
    return row["result"]["graph"]


@router.get("/council-runs/{run_id}/disputes")
def disputes(session_id: UUID, run_id: UUID, request: Request):
    row = request.app.state.councils.get(str(session_id), str(run_id))
    if not row["result"]:
        raise BackendError("result_not_available", "No completed dispute assessment is available.", 409)
    consensus = row["result"]["consensus"]
    return {
        "run_id": str(run_id),
        "assessed": "disputes" in consensus,
        "policy_version": consensus.get("policy_version"),
        "items": consensus.get("disputes", []),
        "notice": "Historical runs without dispute records are not reinterpreted. These are model-position signals, not verified factual contradictions.",
    }


@router.get("/council-runs/{run_id}/report")
def report(session_id: UUID, run_id: UUID, request: Request):
    repo = request.app.state.councils
    row = repo.get(str(session_id), str(run_id))
    if not row["result"]:
        raise BackendError(
            "result_not_available", "No completed council report is available.", 409
        )
    result = row["result"]
    verification = repo.verify(str(session_id), str(run_id))
    brief = result["final_brief"]
    lines = [
        "# Chanakya — Advisory decision brief",
        "",
        result["question"],
        "",
        "## Recommendation",
        brief["recommendation"],
        "",
        "Status: human review required",
        "Consensus: " + result["consensus"]["status"],
        "",
        "## Limitations",
        *["- " + s for s in brief["limitations"]],
        "",
        "## Agent record",
    ]
    for t in result["turns"]:
        lines += [
            "",
            "### " + t["role"],
            t["output"]["position"] + ": " + t["output"]["argument"],
            "Citations: " + ", ".join(t["output"]["citations"]),
        ]
        validation = t.get("evidence_validation")
        if validation:
            lines += ["Quote check: " + validation["status"]]
            for q in validation["checked_quotes"]:
                lines += [
                    "> " + q["quote"].replace("\n", "\n> "),
                    f'{q["alias"]}: page {q["page"]}, Unicode offsets {q["page_start_char"]}–{q["page_end_char"]} (end exclusive).',
                ]
    if "evidence_validation" in result:
        lines += ["", "## Evidence validation", result["evidence_validation"]["notice"]]
    disputes = result["consensus"].get("disputes", [])
    if disputes:
        lines += ["", "## Unresolved disputes"]
        for dispute in disputes:
            lines += ["", dispute["id"] + ": " + dispute["kind"], dispute["reason"],
                      "Model-position signal; factual conflict has not been independently verified."]
            lines += [p["role"] + ": " + p["position"] for p in dispute["participants"]]
    lines += ["", "## Cited evidence"]
    for alias, p in result["evidence"].items():
        lines += [
            "",
            alias + " — " + p["filename"] + ", page " + str(p["page"]),
            "> " + p["excerpt"].replace("\n", "\n> "),
            "Source ID: " + p["source_id"],
            "Original SHA-256: " + p["document_sha256"],
            "Offsets: " + str(p["start_char"]) + "–" + str(p["end_char"]),
        ]
    if result.get("support_assessments") is not None:
        lines += ["", "## Claim-level support assessments", "Machine assessments, not independently verified entailment."]
        for assessment in result["support_assessments"]:
            lines += ["", assessment["alias"] + ": " + assessment["relation"], assessment["rationale"],
                      "> " + assessment["quote"].replace("\n", "\n> "), "Scope: " + assessment["scope_limitation"]]
        lines += ["", "## Investigation stopping", result["stop_reason"],
                  "Calls: " + str(result["budget"]["calls"]),
                  "Accounted tokens: " + str(result["budget"]["accounted_tokens"]),
                  "Actual elapsed seconds: " + str(result["budget"]["elapsed_seconds"]),
                  "Abstained: " + str(result["uncertainty"]["abstained"])]
        for label, key in [("Alternatives", "alternatives"), ("Criteria and values", "criteria"),
                           ("Assumptions", "assumptions"), ("Supporting evidence", "supporting_evidence"),
                           ("Opposing evidence", "opposing_evidence"), ("Next steps", "next_steps")]:
            lines += ["", "## " + label, *["- " + x for x in brief.get(key, [])]]
        lines += ["", "## Conditions for revision", brief.get("conditions_for_revision", "Not recorded.")]
        lines += ["", "## Argument revision lineage"]
        for revision in result.get("argument_revisions", []):
            lines += [revision["previous_argument_id"] + " -> " + revision["new_argument_id"], revision["reason"]]
    review = request.app.state.reviews.view(str(session_id), str(run_id))
    if review["items"]:
        lines += ["", "## Human review overlays", review["authority"], review["notice"],
                  "Review head: " + review["integrity"]["head_hash"]]
        for item in review["items"]:
            value = item["request"]
            lines += ["", "Revision " + str(item["revision"]) + ": " + value["kind"] + " / " + value["target"], value["rationale"]]
            if value.get("relation"): lines += ["Human-submitted relationship: " + value["relation"]]
    lines += [
        "",
        "## Model and uncertainty",
        result["model"],
        "Registry digest: " + result["registry_digest_before_call"],
        "Inference status: " + result["inference"]["status"],
        "",
        "## Audit head",
        verification["head_hash"],
        "",
        "Keep this head outside the database if you want to detect a later full-chain rewrite.",
        "These are correlated roles using one local model. Citation membership is checked; factual support and source authenticity are not verified. Human authority is retained.",
    ]
    return PlainTextResponse(
        "\n".join(lines),
        media_type="text/markdown",
        headers={
            "Content-Disposition": f'attachment; filename="chanakya-council-{run_id}.md"'
        },
    )
