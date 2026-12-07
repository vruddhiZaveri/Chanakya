from sqlalchemy import (
    Table,
    Column,
    String,
    Integer,
    JSON,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    CheckConstraint,
)
from app.db.tables import metadata

runs = Table(
    "planner_runs",
    metadata,
    Column("id", String, primary_key=True),
    Column("session_id", String, nullable=False),
    Column("brief_revision", Integer, nullable=False),
    Column("idempotency_key", String, nullable=False),
    Column("status", String, nullable=False),
    Column("brief", JSON, nullable=False),
    Column("plan", JSON, nullable=True),
    Column("model_metadata", JSON, nullable=True),
    Column("error_code", String, nullable=True),
    Column("created_at", String, nullable=False),
    Column("completed_at", String, nullable=True),
    UniqueConstraint("session_id", "idempotency_key"),
    UniqueConstraint("id", "session_id", "brief_revision"),
    CheckConstraint("status IN ('running','completed','failed','interrupted')"),
    ForeignKeyConstraint(
        ["session_id", "brief_revision"],
        ["brief_versions.session_id", "brief_versions.revision"],
    ),
)
events = Table(
    "planner_events",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String, ForeignKey("planner_runs.id"), nullable=False),
    Column("event", String, nullable=False),
    Column("created_at", String, nullable=False),
)
adoptions = Table(
    "planner_adoptions",
    metadata,
    Column("planner_run_id", String, primary_key=True),
    Column("session_id", String, nullable=False),
    Column("brief_revision", Integer, nullable=False),
    Column("hypothesis_id", String, nullable=False),
    Column("hypothesis_version_id", String, nullable=False, unique=True),
    Column("adopted_at", String, nullable=False),
    ForeignKeyConstraint(
        ["planner_run_id", "session_id", "brief_revision"],
        ["planner_runs.id", "planner_runs.session_id", "planner_runs.brief_revision"],
    ),
    ForeignKeyConstraint(
        ["hypothesis_id", "session_id"], ["hypotheses.id", "hypotheses.session_id"]
    ),
    ForeignKeyConstraint(
        ["hypothesis_version_id", "hypothesis_id", "session_id"],
        [
            "hypothesis_versions.id",
            "hypothesis_versions.hypothesis_id",
            "hypothesis_versions.session_id",
        ],
    ),
)
