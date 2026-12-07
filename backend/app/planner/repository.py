from uuid import uuid4
from sqlalchemy import select, insert, update, and_, func
from app.core.errors import BackendError
from app.db.tables import briefs, hypotheses, versions, sessions
from app.decisions.repository import now, conflict
from app.planner.tables import runs, events, adoptions
from app.planner.schemas import PlannerRun, PlannerPage, TypedPlan, Adoption


class PlannerRepository:
    def __init__(self, database, decisions):
        self.database, self.decisions = database, decisions

    def _run(self, c, sid, identity):
        row = (
            c.execute(
                select(runs).where(
                    and_(runs.c.id == identity, runs.c.session_id == sid)
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise BackendError(
                "planner_run_not_found",
                "This planner run does not belong to the session.",
                404,
            )
        return row

    def _record(self, row):
        return PlannerRun(
            run_id=row["id"],
            session_id=row["session_id"],
            brief_revision=row["brief_revision"],
            status=row["status"],
            brief=row["brief"],
            plan=row["plan"],
            model_metadata=row["model_metadata"],
            error_code=row["error_code"],
            created_at=row["created_at"],
            completed_at=row["completed_at"],
        )

    def prepare(self, sid, payload):
        with self.database.transaction() as c:
            session = self.decisions._session(c, sid)
            prior = (
                c.execute(
                    select(runs).where(
                        and_(
                            runs.c.session_id == sid,
                            runs.c.idempotency_key == str(payload.idempotency_key),
                        )
                    )
                )
                .mappings()
                .first()
            )
            if prior:
                if prior["brief_revision"] != payload.expected_session_revision:
                    raise BackendError(
                        "idempotency_conflict",
                        "This key identifies a different brief revision.",
                        409,
                    )
                return self._record(prior)
            if session["revision"] != payload.expected_session_revision:
                raise conflict()
            return self.decisions._brief(c, sid, session["revision"])["brief"]

    def start(self, sid, payload, brief, metadata):
        with self.database.transaction(write=True) as c:
            session = self.decisions._session(c, sid)
            if session["revision"] != payload.expected_session_revision:
                raise conflict()
            identity, timestamp = str(uuid4()), now()
            c.execute(
                insert(runs).values(
                    id=identity,
                    session_id=sid,
                    brief_revision=payload.expected_session_revision,
                    idempotency_key=str(payload.idempotency_key),
                    status="running",
                    brief=brief,
                    plan=None,
                    model_metadata=metadata,
                    error_code=None,
                    created_at=timestamp,
                    completed_at=None,
                )
            )
            c.execute(
                insert(events).values(
                    run_id=identity, event="started", created_at=timestamp
                )
            )
            return self._record(self._run(c, sid, identity))

    def finish(self, sid, identity, status, metadata, plan=None, error_code=None):
        with self.database.transaction(write=True) as c:
            row = self._run(c, sid, identity)
            if row["status"] != "running":
                return self._record(row)
            if (
                status == "completed"
                and self.decisions._session(c, sid)["revision"] != row["brief_revision"]
            ):
                # Keep the stale run's failure history; never publish its plan as current.
                status, plan, error_code = "failed", None, "revision_conflict"
            timestamp = now()
            c.execute(
                update(runs)
                .where(and_(runs.c.id == identity, runs.c.status == "running"))
                .values(
                    status=status,
                    plan=plan.model_dump(mode="json") if plan else None,
                    model_metadata=metadata,
                    error_code=error_code,
                    completed_at=timestamp,
                )
            )
            c.execute(
                insert(events).values(
                    run_id=identity, event=status, created_at=timestamp
                )
            )
            return self._record(self._run(c, sid, identity))

    def recover_interrupted(self):
        if not self.database.ready():
            return
        with self.database.transaction(write=True) as c:
            active = (
                c.execute(select(runs.c.id).where(runs.c.status == "running"))
                .scalars()
                .all()
            )
            timestamp = now()
            for identity in active:
                c.execute(
                    update(runs)
                    .where(runs.c.id == identity)
                    .values(
                        status="interrupted",
                        error_code="process_interrupted",
                        completed_at=timestamp,
                    )
                )
                c.execute(
                    insert(events).values(
                        run_id=identity, event="interrupted", created_at=timestamp
                    )
                )

    def get(self, sid, identity):
        with self.database.transaction() as c:
            self.decisions._session(c, sid)
            return self._record(self._run(c, sid, identity))

    def listing(self, sid, limit, offset):
        with self.database.transaction() as c:
            self.decisions._session(c, sid)
            where = runs.c.session_id == sid
            total = c.scalar(select(func.count()).select_from(runs).where(where))
            rows = c.execute(
                select(runs)
                .where(where)
                .order_by(runs.c.created_at.desc(), runs.c.id)
                .limit(limit)
                .offset(offset)
            ).mappings()
            return PlannerPage(
                items=[self._record(row) for row in rows],
                total=total,
                limit=limit,
                offset=offset,
            )

    def history(self, sid, identity):
        with self.database.transaction() as c:
            self.decisions._session(c, sid)
            self._run(c, sid, identity)
            return [
                dict(row)
                for row in c.execute(
                    select(events.c.id, events.c.event, events.c.created_at)
                    .where(events.c.run_id == identity)
                    .order_by(events.c.id)
                ).mappings()
            ]

    def adopt(self, sid, identity, revision):
        with self.database.transaction(write=True) as c:
            session = self.decisions._session(c, sid)
            row = self._run(c, sid, identity)
            if session["revision"] != revision or row["brief_revision"] != revision:
                raise conflict()
            prior = (
                c.execute(
                    select(adoptions).where(adoptions.c.planner_run_id == identity)
                )
                .mappings()
                .first()
            )
            if prior:
                return Adoption(
                    planner_run_id=identity,
                    hypothesis_id=prior["hypothesis_id"],
                    hypothesis_version_id=prior["hypothesis_version_id"],
                    adopted_at=prior["adopted_at"],
                )
            if row["status"] != "completed" or row["plan"] is None:
                raise BackendError(
                    "planner_not_complete",
                    "Only a completed planner proposal can be adopted.",
                    409,
                )
            plan = TypedPlan.model_validate(row["plan"])
            if plan.hypothesis is None:
                raise BackendError(
                    "clarification_required",
                    "Answer the clarification questions and revise the brief before planning again.",
                    409,
                )
            count = c.scalar(
                select(func.count())
                .select_from(hypotheses)
                .where(hypotheses.c.session_id == sid)
            )
            if count >= 3:
                raise BackendError(
                    "hypothesis_limit",
                    "A decision supports at most three hypothesis identities.",
                    409,
                )
            hid, vid, timestamp = str(uuid4()), str(uuid4()), now()
            content = plan.hypothesis.model_dump()
            c.execute(
                insert(hypotheses).values(
                    id=hid, session_id=sid, revision=1, created_at=timestamp
                )
            )
            c.execute(
                insert(versions).values(
                    id=vid,
                    hypothesis_id=hid,
                    session_id=sid,
                    revision=1,
                    previous_revision=None,
                    previous_version_id=None,
                    brief_revision=revision,
                    type=content["type"],
                    status="proposed",
                    content=content,
                    reason="Human requested adoption of a model-proposed planning hypothesis; not evidence verified.",
                    created_at=timestamp,
                )
            )
            c.execute(
                insert(adoptions).values(
                    planner_run_id=identity,
                    session_id=sid,
                    brief_revision=revision,
                    hypothesis_id=hid,
                    hypothesis_version_id=vid,
                    adopted_at=timestamp,
                )
            )
            c.execute(
                update(sessions)
                .where(sessions.c.id == sid)
                .values(updated_at=timestamp)
            )
            c.execute(
                insert(events).values(
                    run_id=identity, event="proposal_adopted", created_at=timestamp
                )
            )
            return Adoption(
                planner_run_id=identity,
                hypothesis_id=hid,
                hypothesis_version_id=vid,
                adopted_at=timestamp,
            )
