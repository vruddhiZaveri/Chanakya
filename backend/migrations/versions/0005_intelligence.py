"""Local embeddings, bounded council execution and per-run hash-linked audit."""

from alembic import op
import sqlalchemy as sa

revision = "0005_intelligence"
down_revision = "0004_planning"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "embedding_cache",
        sa.Column("key", sa.String, primary_key=True),
        sa.Column("model", sa.String, nullable=False),
        sa.Column("digest", sa.String, nullable=False),
        sa.Column("vector", sa.JSON, nullable=False),
    )
    op.create_table(
        "council_runs",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("session_id", sa.String, nullable=False),
        sa.Column("brief_revision", sa.Integer, nullable=False),
        sa.Column("idempotency_key", sa.String, nullable=False),
        sa.Column("request", sa.JSON, nullable=False),
        sa.Column("input", sa.JSON, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("result", sa.JSON),
        sa.Column("error_code", sa.String),
        sa.Column("created_at", sa.String, nullable=False),
        sa.Column("completed_at", sa.String),
        sa.UniqueConstraint("session_id", "idempotency_key"),
        sa.CheckConstraint("status IN ('running','completed','failed','interrupted')"),
        sa.ForeignKeyConstraint(
            ["session_id", "brief_revision"],
            ["brief_versions.session_id", "brief_versions.revision"],
        ),
    )
    op.create_index("ix_council_session", "council_runs", ["session_id"])
    op.create_table(
        "council_audit",
        sa.Column(
            "run_id", sa.String, sa.ForeignKey("council_runs.id"), primary_key=True
        ),
        sa.Column("sequence", sa.Integer, primary_key=True),
        sa.Column("event", sa.String, nullable=False),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
        sa.Column("previous_hash", sa.String, nullable=False),
        sa.Column("hash", sa.String, nullable=False),
    )
    for table in ["embedding_cache", "council_audit"]:
        for action in ["UPDATE", "DELETE"]:
            op.execute(
                f"CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT, 'Immutable intelligence record'); END"
            )
    op.execute(
        "CREATE TRIGGER council_no_delete BEFORE DELETE ON council_runs BEGIN SELECT RAISE(ABORT, 'Preserve council history'); END"
    )
    op.execute(
        "CREATE TRIGGER council_terminal BEFORE UPDATE ON council_runs WHEN OLD.status != 'running' BEGIN SELECT RAISE(ABORT, 'Terminal council is immutable'); END"
    )


def downgrade():
    raise RuntimeError(
        "Restore an explicit backup rather than destroying intelligence history."
    )
