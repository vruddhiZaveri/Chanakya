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

embedding_cache = Table(
    "embedding_cache",
    metadata,
    Column("key", String, primary_key=True),
    Column("model", String, nullable=False),
    Column("digest", String, nullable=False),
    Column("vector", JSON, nullable=False),
)
councils = Table(
    "council_runs",
    metadata,
    Column("id", String, primary_key=True),
    Column("session_id", String, nullable=False),
    Column("brief_revision", Integer, nullable=False),
    Column("idempotency_key", String, nullable=False),
    Column("request", JSON, nullable=False),
    Column("input", JSON, nullable=False),
    Column("status", String, nullable=False),
    Column("result", JSON),
    Column("error_code", String),
    Column("created_at", String, nullable=False),
    Column("completed_at", String),
    UniqueConstraint("session_id", "idempotency_key"),
    CheckConstraint("status IN ('running','completed','failed','interrupted')"),
    ForeignKeyConstraint(
        ["session_id", "brief_revision"],
        ["brief_versions.session_id", "brief_versions.revision"],
    ),
)
audit = Table(
    "council_audit",
    metadata,
    Column("run_id", String, ForeignKey("council_runs.id"), primary_key=True),
    Column("sequence", Integer, primary_key=True),
    Column("event", String, nullable=False),
    Column("payload", JSON, nullable=False),
    Column("created_at", String, nullable=False),
    Column("previous_hash", String, nullable=False),
    Column("hash", String, nullable=False),
)
