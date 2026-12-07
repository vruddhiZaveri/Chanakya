import asyncio
import json
from uuid import uuid4
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from app.core.config import Settings
from app.core.errors import BackendError
from app.db.database import Database
from app.decisions.schemas import BriefUpdate
from app.planner.schemas import PlannerProposal, PlannerRequest
from app.planner.routing import build_plan
from conftest import envelope


def proposal(kind="factual"):
    details = {
        "factual": {},
        "causal": {
            "cause": "Pilot scope",
            "effect": "Deployment permission",
            "assumptions": ["The same policy applies."],
        },
        "comparative": {
            "alternatives": ["Limited pilot", "Full deployment"],
            "criteria": ["Explicit policy approval"],
        },
        "predictive": {
            "measurable_outcome": "Deployment approval granted",
            "time_horizon": "Within four weeks",
        },
        "diagnostic": {
            "latent_state": "Approval status",
            "observations": ["The brief describes a library pilot."],
        },
        "normative": {"values": ["Policy compliance"]},
    }[kind]
    return {
        "kind": kind,
        "claim": "Full deployment is explicitly approved by the applicable policy.",
        "scope": "The organisation and deployment described in the user brief.",
        "details": details,
        "queries": ["full deployment approval policy"],
        "questions": [],
    }


def chat(req):
    return httpx.Response(200, json=envelope(json.dumps(proposal())))


def seed(c):
    r = c.post(
        "/api/v1/sessions",
        json={
            "query": "Is full deployment approved?",
            "domain_key": "education",
            "objective": "Check the approved scope",
            "constraints": ["Only a library pilot is currently approved."],
            "success_criteria": ["Return a cited, scope-limited assessment."],
        },
    )
    assert r.status_code == 201, r.text
    return "/api/v1/sessions/" + r.json()["session_id"]


def payload():
    return {"expected_session_revision": 1, "idempotency_key": str(uuid4())}


def test_real_planner_contract_and_explicit_adoption(api_factory):
    app, calls = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        path = seed(c)
        req = payload()
        r = c.post(path + "/planner-runs", json=req)
        assert r.status_code == 200, r.text
        run = r.json()
        runpath = path + "/planner-runs/" + run["run_id"]
        assert run["status"] == "completed"
        assert run["plan"]["hypothesis"]["type"] == "factual"
        assert run["plan"]["probability"]["posterior"] is None
        assert [t["assigned_role"] for t in run["plan"]["tasks"]] == [
            "specialist",
            "refuter",
            "moderator",
            "jury",
        ]
        assert all(
            t["execution_status"] == "not_executed" for t in run["plan"]["tasks"]
        )
        assert run["model_metadata"]["model_digest"] == "a" * 64
        assert run["model_metadata"]["attempts"] == 1
        assert len(run["model_metadata"]["input_sha256"]) == 64
        assert c.get(path + "/hypotheses").json()["total"] == 0
        # Full objectives/constraints really enter the model prompt.
        body = json.loads(next(r.content for r in calls if r.url.path == "/api/chat"))
        sent = json.loads(body["messages"][1]["content"])
        assert sent["constraints"] == ["Only a library pilot is currently approved."]
        assert sent["objective"] == "Check the approved scope"
        assert c.post(path + "/planner-runs", json=req).json() == run
        assert len([r for r in calls if r.url.path == "/api/chat"]) == 1
        a = c.post(runpath + "/adopt", json={"expected_session_revision": 1})
        assert a.status_code == 200, a.text
        assert (
            c.post(runpath + "/adopt", json={"expected_session_revision": 1}).json()
            == a.json()
        )
        h = c.get(path + "/hypotheses/" + a.json()["hypothesis_id"]).json()
        assert h["current"]["author_kind"] == "planner"
        assert h["current"]["created_by_execution_id"] == run["run_id"]
        assert h["current"]["status"] == "proposed"
        assert c.get(path + "/hypotheses").json()["total"] == 1
        assert [e["event"] for e in c.get(runpath + "/events").json()] == [
            "started",
            "completed",
            "proposal_adopted",
        ]
        assert c.get(path + "/planner-runs").json()["total"] == 1
    app2, calls2 = api_factory(chat=chat)
    with TestClient(app2, base_url="http://localhost") as c:
        assert c.get(runpath).json() == run
        assert c.post(path + "/planner-runs", json=req).json() == run
        assert not calls2


@pytest.mark.parametrize(
    "kind",
    ["factual", "causal", "comparative", "predictive", "diagnostic", "normative"],
)
def test_all_six_types_route_to_distinct_evidence_policies(kind):
    plan = build_plan(PlannerProposal.model_validate(proposal(kind)))
    assert plan.hypothesis.type == kind
    assert plan.tasks[0].objective == plan.evidence_policy
    assert plan.tasks[-1].objective == plan.evaluation_policy
    assert plan.tasks[0].depends_on == []
    assert plan.tasks[-1].depends_on == ["T3"]
    assert plan.probability.prior is None and plan.probability.posterior is None
    if kind == "normative":
        assert "preferences" in plan.evaluation_policy
    if kind == "causal":
        assert "correlation" in plan.evaluation_policy


def test_clarification_not_a_fabricated_hypothesis(api_factory):
    content = {
        "kind": "clarify",
        "claim": "",
        "scope": "",
        "details": {},
        "queries": [],
        "questions": ["Which values and trade-offs should guide this decision?"],
    }
    app, _ = api_factory(
        chat=lambda r: httpx.Response(200, json=envelope(json.dumps(content)))
    )
    with TestClient(app, base_url="http://localhost") as c:
        p = seed(c)
        r = c.post(p + "/planner-runs", json=payload())
        assert r.status_code == 200, r.text
        run = r.json()
        assert run["plan"]["hypothesis"] is None and not run["plan"]["tasks"]
        assert (
            c.post(
                p + "/planner-runs/" + run["run_id"] + "/adopt",
                json={"expected_session_revision": 1},
            ).status_code
            == 409
        )
        assert c.get(p + "/hypotheses").json()["total"] == 0


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "causal", "details": {}},
        {"confidence": 0.99},
        {"details": {"type": "normative"}},
        {"queries": []},
        {"queries": ["policy", "POLICY"]},
        {"kind": "not_a_type"},
    ],
)
def test_invalid_outputs_are_recorded_as_failed_not_saved_as_plans(api_factory, bad):
    invalid = proposal() | bad
    app, calls = api_factory(
        chat=lambda r: httpx.Response(200, json=envelope(json.dumps(invalid)))
    )
    with TestClient(app, base_url="http://localhost") as c:
        p = seed(c)
        req = payload()
        r = c.post(p + "/planner-runs", json=req)
        assert r.status_code == 502, r.text
        runs = c.get(p + "/planner-runs").json()
        assert runs["total"] == 1
        failed = runs["items"][0]
        assert failed["status"] == "failed" and failed["plan"] is None
        assert failed["error_code"] == "invalid_planner_output"
        assert len([r for r in calls if r.url.path == "/api/chat"]) == 2
        # A failed key replays its recorded failure. A fresh attempt needs a new key.
        replay = c.post(p + "/planner-runs", json=req)
        assert replay.status_code == 200 and replay.json() == failed
        assert len([r for r in calls if r.url.path == "/api/chat"]) == 2
        assert c.get(p + "/hypotheses").json()["total"] == 0


def test_repair_attempt_is_bounded_and_counted(api_factory):
    attempts = []

    def repairing(req):
        attempts.append(req)
        return httpx.Response(
            200,
            json=envelope("not JSON" if len(attempts) == 1 else json.dumps(proposal())),
        )

    app, _ = api_factory(chat=repairing)
    with TestClient(app, base_url="http://localhost") as c:
        p = seed(c)
        r = c.post(p + "/planner-runs", json=payload())
        assert r.status_code == 200, r.text
        assert r.json()["model_metadata"]["attempts"] == 2
        assert r.json()["model_metadata"]["input_tokens"] == 200


def test_stale_brief_and_cross_session_isolation(api_factory):
    app, calls = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        p = seed(c)
        p2 = seed(c)
        req = payload()
        run = c.post(p + "/planner-runs", json=req).json()
        url = p + "/planner-runs/" + run["run_id"]
        assert c.get(p2 + "/planner-runs/" + run["run_id"]).status_code == 404
        assert (
            c.post(
                p2 + "/planner-runs/" + run["run_id"] + "/adopt",
                json={"expected_session_revision": 1},
            ).status_code
            == 404
        )
        brief = c.get(p).json()["brief"]
        brief["query"] = "Should the approved pilot be extended?"
        assert (
            c.patch(
                p,
                json={
                    "expected_revision": 1,
                    "brief": brief,
                    "revision_reason": "Change scope",
                },
            ).status_code
            == 200
        )
        assert (
            c.post(url + "/adopt", json={"expected_session_revision": 1}).status_code
            == 409
        )
        assert c.post(p + "/planner-runs", json=payload()).status_code == 409
        assert c.post(p + "/planner-runs", json=req).json() == run
        assert (
            c.post(
                p + "/planner-runs", json=req | {"expected_session_revision": 2}
            ).json()["error"]["code"]
            == "idempotency_conflict"
        )
        assert len([r for r in calls if r.url.path == "/api/chat"]) == 1


def test_brief_edit_during_model_run_records_failure(api_factory):
    holder = {}

    def changing(req):
        sid = holder["path"].split("/")[-1]
        brief = app.state.decisions.get_session(sid).brief.model_dump()
        brief["query"] = "Should the library pilot continue?"
        app.state.decisions.update_session(
            sid,
            BriefUpdate.model_validate(
                {
                    "expected_revision": 1,
                    "brief": brief,
                    "revision_reason": "Changed while planning",
                }
            ),
        )
        return chat(req)

    app, _ = api_factory(chat=changing)
    with TestClient(app, base_url="http://localhost") as c:
        p = seed(c)
        holder["path"] = p
        assert c.post(p + "/planner-runs", json=payload()).status_code == 409
        run = c.get(p + "/planner-runs").json()["items"][0]
        assert (
            run["status"] == "failed"
            and run["error_code"] == "revision_conflict"
            and run["plan"] is None
        )


def test_prompt_budget_failure_does_not_create_model_run(api_factory):
    app, calls = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        p = seed(c)
        brief = c.get(p).json()["brief"]
        brief["constraints"] = ["界" * 400 for _ in range(10)]
        assert (
            c.patch(
                p,
                json={
                    "expected_revision": 1,
                    "brief": brief,
                    "revision_reason": "Large context",
                },
            ).status_code
            == 200
        )
        r = c.post(
            p + "/planner-runs", json=payload() | {"expected_session_revision": 2}
        )
        assert (
            r.status_code == 422
            and r.json()["error"]["code"] == "prompt_budget_exceeded"
        )
        assert c.get(p + "/planner-runs").json()["total"] == 0
        assert not calls


def test_no_automatic_adoption_and_three_hypothesis_limit(api_factory):
    app, _ = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        p = seed(c)
        for i in range(4):
            run = c.post(p + "/planner-runs", json=payload()).json()
            before = c.get(p + "/hypotheses").json()["total"]
            assert before == min(i, 3)
            result = c.post(
                p + "/planner-runs/" + run["run_id"] + "/adopt",
                json={"expected_session_revision": 1},
            )
            assert result.status_code == (200 if i < 3 else 409)
        assert c.get(p + "/hypotheses").json()["total"] == 3


def test_manual_hypothesis_revision_keeps_both_authorships(api_factory):
    app, _ = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        p = seed(c)
        run = c.post(p + "/planner-runs", json=payload()).json()
        adopted = c.post(
            p + "/planner-runs/" + run["run_id"] + "/adopt",
            json={"expected_session_revision": 1},
        ).json()
        hpath = p + "/hypotheses/" + adopted["hypothesis_id"]
        old = c.get(hpath).json()["current"]["content"]
        old["claim"] = "Only the library pilot is approved by the supplied policy."
        revised = c.post(
            hpath + "/revisions",
            json={
                "expected_revision": 1,
                "expected_session_revision": 1,
                "content": old,
                "revision_reason": "Human narrows claim",
            },
        )
        assert revised.status_code == 201, revised.text
        assert revised.json()["current"]["author_kind"] == "human"
        assert revised.json()["current"]["created_by_execution_id"] is None
        history = c.get(hpath + "/versions").json()["items"]
        assert [v["author_kind"] for v in history] == ["planner", "human"]
        assert history[0]["created_by_execution_id"] == run["run_id"]


def test_interrupted_runs_survive_restart_without_automatic_retry(api_factory):
    app, _ = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        p = seed(c)
        sid = p.split("/")[-1]
        req = PlannerRequest.model_validate(payload())
        brief = app.state.planner.prepare(sid, req)
        run = app.state.planner.start(sid, req, brief, {"request_id": "test-crash"})
        assert run.status == "running"
    app2, calls = api_factory(chat=chat)
    with TestClient(app2, base_url="http://localhost") as c:
        recovered = c.get(p + "/planner-runs/" + run.run_id).json()
        assert (
            recovered["status"] == "interrupted"
            and recovered["error_code"] == "process_interrupted"
        )
        assert [
            e["event"]
            for e in c.get(p + "/planner-runs/" + run.run_id + "/events").json()
        ] == ["started", "interrupted"]
        assert not calls


def test_terminal_runs_and_events_cannot_be_rewritten(api_factory, isolated_database):
    app, _ = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        p = seed(c)
        assert c.post(p + "/planner-runs", json=payload()).status_code == 200
    db = Database(isolated_database)
    for sql in [
        "UPDATE planner_runs SET status='running'",
        "DELETE FROM planner_runs",
        "DELETE FROM planner_events",
        "UPDATE planner_events SET event='forged'",
    ]:
        with pytest.raises(IntegrityError):
            with db.engine.begin() as conn:
                conn.execute(text(sql))
    db.close()


def test_timeout_recorded_and_capacity_released(api_factory):
    app, _ = api_factory(
        settings=Settings(_env_file=None, request_timeout_seconds=0.02)
    )
    with TestClient(app, base_url="http://localhost") as c:
        p = seed(c)

        async def slow(*args):
            await asyncio.sleep(1)

        app.state.provider.generate = slow
        r = c.post(p + "/planner-runs", json=payload())
        assert r.status_code == 504, r.text
        run = c.get(p + "/planner-runs").json()["items"][0]
        assert run["status"] == "failed" and run["error_code"] == "model_timeout"
        assert not app.state.baseline._lock.locked()


def test_shared_model_capacity_blocks_baseline_and_other_planner(api_factory):
    from app.schemas import BaselineRequest

    app, _ = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        p = seed(c)
        sid = p.split("/")[-1]
        req = PlannerRequest.model_validate(payload())

        async def scenario():
            entered, release = asyncio.Event(), asyncio.Event()

            async def blocked(*args):
                entered.set()
                await release.wait()
                return envelope(json.dumps(proposal()))

            app.state.provider.generate = blocked
            task = asyncio.create_task(
                app.state.planner_service.run(sid, req, "test-request")
            )
            await asyncio.wait_for(entered.wait(), 2)
            try:
                with pytest.raises(BackendError) as e:
                    await app.state.planner_service.run(
                        sid, PlannerRequest.model_validate(payload()), "second"
                    )
                assert e.value.status == 429
                with pytest.raises(BackendError) as e:
                    await app.state.baseline.run(
                        BaselineRequest(question="Is full deployment approved?"),
                        "baseline",
                    )
                assert e.value.status == 429
            finally:
                release.set()
            assert (await task).status == "completed"

        c.portal.call(scenario)


@pytest.mark.parametrize(
    "extra",
    [
        {"idempotency_key": "invalid"},
        {"expected_session_revision": 0},
        {"extra": "unsupported"},
    ],
)
def test_request_contract_and_pagination(client, extra):
    p = seed(client)
    assert client.post(p + "/planner-runs", json=payload() | extra).status_code == 422
    assert client.get(p + "/planner-runs?limit=21").status_code == 422
    assert client.get(p + "/planner-runs?offset=-1").status_code == 422


def test_concurrent_adoption_creates_one_identity(api_factory):
    from concurrent.futures import ThreadPoolExecutor

    app, _ = api_factory(chat=chat)
    with TestClient(app, base_url="http://localhost") as c:
        p = seed(c)
        sid = p.split("/")[-1]
        run = c.post(p + "/planner-runs", json=payload()).json()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(
                pool.map(
                    lambda _: app.state.planner.adopt(sid, run["run_id"], 1), range(2)
                )
            )
        assert results[0].hypothesis_id == results[1].hypothesis_id
        assert c.get(p + "/hypotheses").json()["total"] == 1


def test_upgrade_keeps_existing_brief_and_manual_hypothesis(tmp_path):
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from app.db.database import make_engine
    from app.db.migrate import upgrade_database
    from app.db.tables import sessions, briefs, hypotheses, versions
    from app.decisions.repository import DecisionRepository
    from app.decisions.schemas import DecisionBrief
    from sqlalchemy import insert

    root = Path(__file__).resolve().parents[1]
    path = tmp_path / "legacy.sqlite3"
    engine = make_engine(path)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    with engine.connect() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, "0003_answers")
    sid, hid, vid = str(uuid4()), str(uuid4()), str(uuid4())
    content = {
        "type": "factual",
        "claim": "Only the limited library pilot is approved.",
        "scope": "Synthetic original policy.",
    }
    with engine.begin() as conn:
        conn.execute(
            insert(sessions).values(
                id=sid, revision=1, created_at="old", updated_at="old"
            )
        )
        conn.execute(
            insert(briefs).values(
                session_id=sid,
                revision=1,
                brief=DecisionBrief(query="Is full deployment approved?").model_dump(),
                reason="Original",
                created_at="old",
            )
        )
        conn.execute(
            insert(hypotheses).values(
                id=hid, session_id=sid, revision=1, created_at="old"
            )
        )
        conn.execute(
            insert(versions).values(
                id=vid,
                hypothesis_id=hid,
                session_id=sid,
                revision=1,
                previous_revision=None,
                previous_version_id=None,
                brief_revision=1,
                type="factual",
                status="proposed",
                content=content,
                reason="Original human input",
                created_at="old",
            )
        )
    engine.dispose()
    upgrade_database(path)
    upgrade_database(path)
    db = Database(path)
    repo = DecisionRepository(db)
    h = repo.get_hypothesis(sid, hid)
    assert h.current.content.claim == content["claim"]
    assert (
        h.current.author_kind == "human" and h.current.created_by_execution_id is None
    )
    assert repo.get_session(sid).brief.query == "Is full deployment approved?"
    db.close()
