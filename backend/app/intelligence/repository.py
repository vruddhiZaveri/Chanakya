import hashlib
import json
from uuid import uuid4
from sqlalchemy import select, insert, update, func, and_
from app.core.errors import BackendError
from app.decisions.repository import now, conflict
from app.intelligence.tables import councils, audit


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class CouncilRepository:
    def __init__(self, database, decisions, evidence):
        self.database, self.decisions, self.evidence = database, decisions, evidence

    def _row(self, c, sid, rid):
        row = (
            c.execute(
                select(councils).where(
                    and_(councils.c.id == rid, councils.c.session_id == sid)
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise BackendError(
                "council_not_found",
                "This council run does not belong to the session.",
                404,
            )
        return dict(row)

    def existing(self, sid, payload):
        with self.database.transaction() as c:
            self.decisions._session(c, sid)
            row = (
                c.execute(
                    select(councils).where(
                        and_(
                            councils.c.session_id == sid,
                            councils.c.idempotency_key == str(payload.idempotency_key),
                        )
                    )
                )
                .mappings()
                .first()
            )
            if row:
                if row["request"] != payload.model_dump(mode="json"):
                    raise BackendError(
                        "idempotency_conflict",
                        "The key belongs to a different council request.",
                        409,
                    )
                return dict(row)
        return None

    def context(self, sid, payload):
        self.evidence.preflight(sid, payload.expected_session_revision)
        session = self.decisions.get_session(sid)
        hypothesis = self.decisions.get_hypothesis(sid, str(payload.hypothesis_id))
        snapshot = self.evidence.snapshot(sid, str(payload.snapshot_id))
        if (
            hypothesis.current.brief_revision != session.revision
            or snapshot.brief_revision != session.revision
        ):
            raise conflict()
        if not 1 <= len(snapshot.passages) <= 2:
            raise BackendError(
                "council_passage_limit",
                "Retrieve one or two passages before running this bounded council.",
                422,
            )
        return {
            "brief": session.brief.model_dump(mode="json"),
            "hypothesis": hypothesis.current.model_dump(mode="json"),
            "snapshots": [snapshot.model_dump(mode="json")],
            "model_assumptions": (
                payload.belief_model.model_dump(mode="json")
                if payload.belief_model
                else None
            ),
        }

    def _event(self, c, rid, event, payload):
        last = (
            c.execute(
                select(audit)
                .where(audit.c.run_id == rid)
                .order_by(audit.c.sequence.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
        values = {
            "run_id": rid,
            "sequence": last["sequence"] + 1 if last else 1,
            "event": event,
            "payload": payload,
            "created_at": now(),
            "previous_hash": last["hash"] if last else "0" * 64,
        }
        c.execute(insert(audit).values(**values, hash=digest(values)))

    def start(self, sid, payload, context):
        with self.database.transaction(write=True) as c:
            self.evidence._session(c, sid, payload.expected_session_revision)
            row = {
                "id": str(uuid4()),
                "session_id": sid,
                "brief_revision": payload.expected_session_revision,
                "idempotency_key": str(payload.idempotency_key),
                "request": payload.model_dump(mode="json"),
                "input": context,
                "status": "running",
                "result": None,
                "error_code": None,
                "created_at": now(),
                "completed_at": None,
            }
            c.execute(insert(councils).values(**row))
            self._event(
                c,
                row["id"],
                "started",
                {
                    "session_id": sid,
                    "brief_revision": row["brief_revision"],
                    "request": row["request"],
                    "input": context,
                },
            )
            return row

    def event(self, sid, rid, event, data):
        with self.database.transaction(write=True) as c:
            row = self._row(c, sid, rid)
            if row["status"] != "running":
                raise BackendError(
                    "council_terminal",
                    "A terminal council cannot accept more execution events.",
                    409,
                )
            self._event(c, rid, event, data)

    def finish(self, sid, rid, status, result=None, error=None):
        with self.database.transaction(write=True) as c:
            row = self._row(c, sid, rid)
            if row["status"] != "running":
                return row
            if (
                status == "completed"
                and self.decisions._session(c, sid)["revision"] != row["brief_revision"]
            ):
                status, result, error = "failed", None, "revision_conflict"
            values = {
                "status": status,
                "result": result,
                "error_code": error,
                "completed_at": now(),
            }
            c.execute(update(councils).where(councils.c.id == rid).values(**values))
            self._event(c, rid, status, values)
            return self._row(c, sid, rid)

    def recover(self):
        if not self.database.ready():
            return
        with self.database.transaction(write=True) as c:
            rows = (
                c.execute(select(councils).where(councils.c.status == "running"))
                .mappings()
                .all()
            )
            for row in rows:
                values = {
                    "status": "interrupted",
                    "result": None,
                    "error_code": "process_interrupted",
                    "completed_at": now(),
                }
                c.execute(
                    update(councils).where(councils.c.id == row["id"]).values(**values)
                )
                self._event(c, row["id"], "interrupted", values)

    def get(self, sid, rid):
        with self.database.transaction() as c:
            self.decisions._session(c, sid)
            return self._row(c, sid, rid)

    def listing(self, sid, limit, offset):
        with self.database.transaction() as c:
            self.decisions._session(c, sid)
            where = councils.c.session_id == sid
            rows = c.execute(
                select(councils)
                .where(where)
                .order_by(councils.c.created_at.desc(), councils.c.id)
                .limit(limit)
                .offset(offset)
            ).mappings()
            return {
                "items": [dict(r) for r in rows],
                "total": c.scalar(
                    select(func.count()).select_from(councils).where(where)
                ),
                "limit": limit,
                "offset": offset,
            }

    def history(self, sid, rid):
        with self.database.transaction() as c:
            self.decisions._session(c, sid)
            self._row(c, sid, rid)
            return [
                dict(r)
                for r in c.execute(
                    select(audit)
                    .where(audit.c.run_id == rid)
                    .order_by(audit.c.sequence)
                ).mappings()
            ]

    def verify(self, sid, rid, expected_head=None):
        row = self.get(sid, rid)
        events = self.history(sid, rid)
        previous = "0" * 64
        errors = []
        for i, e in enumerate(events, 1):
            if (
                e["sequence"] != i
                or e["previous_hash"] != previous
                or digest({k: v for k, v in e.items() if k != "hash"}) != e["hash"]
            ):
                errors.append(i)
            previous = e["hash"]
        if not events:
            errors.append("missing_genesis")
        elif events[0]["payload"] != {
            "session_id": sid,
            "brief_revision": row["brief_revision"],
            "request": row["request"],
            "input": row["input"],
        }:
            errors.append("input_mismatch")
        if row["status"] != "running" and (
            not events
            or events[-1]["payload"]
            != {k: row[k] for k in ["status", "result", "error_code", "completed_at"]}
        ):
            errors.append("terminal_mismatch")
        if expected_head is not None and expected_head != previous:
            errors.append("anchor_mismatch")
        return {
            "valid": not errors,
            "events": len(events),
            "head_hash": previous,
            "errors": errors,
            "externally_anchored": expected_head is not None,
            "notice": "A local hash chain detects inconsistent edits. A database owner can rewrite the entire chain; retain an exported head externally for stronger detection.",
        }
