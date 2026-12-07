"""Durable local planner runs, events and explicitly adopted proposals."""

from alembic import op
import sqlalchemy as sa

revision = "0004_planning"
down_revision = "0003_answers"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "planner_runs",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("session_id", sa.String, nullable=False),
        sa.Column("brief_revision", sa.Integer, nullable=False),
        sa.Column("idempotency_key", sa.String, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("brief", sa.JSON, nullable=False),
        sa.Column("plan", sa.JSON),
        sa.Column("model_metadata", sa.JSON),
        sa.Column("error_code", sa.String),
        sa.Column("created_at", sa.String, nullable=False),
        sa.Column("completed_at", sa.String),
        sa.UniqueConstraint("session_id", "idempotency_key"),
        sa.UniqueConstraint("id", "session_id", "brief_revision"),
        sa.CheckConstraint("status IN ('running','completed','failed','interrupted')"),
        sa.ForeignKeyConstraint(
            ["session_id", "brief_revision"],
            ["brief_versions.session_id", "brief_versions.revision"],
        ),
    )
    op.create_index("ix_planner_session", "planner_runs", ["session_id"])
    op.create_table(
        "planner_events",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "run_id", sa.String, sa.ForeignKey("planner_runs.id"), nullable=False
        ),
        sa.Column("event", sa.String, nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
    )
    op.create_index("ix_planner_event_run", "planner_events", ["run_id"])
    op.create_index(
        "uq_hypothesis_version_origin",
        "hypothesis_versions",
        ["id", "hypothesis_id", "session_id"],
        unique=True,
    )
    op.create_table(
        "planner_adoptions",
        sa.Column("planner_run_id", sa.String, primary_key=True),
        sa.Column("session_id", sa.String, nullable=False),
        sa.Column("brief_revision", sa.Integer, nullable=False),
        sa.Column("hypothesis_id", sa.String, nullable=False),
        sa.Column("hypothesis_version_id", sa.String, nullable=False, unique=True),
        sa.Column("adopted_at", sa.String, nullable=False),
        sa.ForeignKeyConstraint(
            ["planner_run_id", "session_id", "brief_revision"],
            [
                "planner_runs.id",
                "planner_runs.session_id",
                "planner_runs.brief_revision",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["hypothesis_id", "session_id"], ["hypotheses.id", "hypotheses.session_id"]
        ),
        sa.ForeignKeyConstraint(
            ["hypothesis_version_id", "hypothesis_id", "session_id"],
            [
                "hypothesis_versions.id",
                "hypothesis_versions.hypothesis_id",
                "hypothesis_versions.session_id",
            ],
        ),
    )
    for table in ["planner_events", "planner_adoptions"]:
        for action in ["UPDATE", "DELETE"]:
            op.execute(
                f"CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT, 'Immutable planner history'); END"
            )
    op.execute(
        "CREATE TRIGGER planner_runs_no_delete BEFORE DELETE ON planner_runs BEGIN SELECT RAISE(ABORT, 'Preserve planner history'); END"
    )
    op.execute(
        "CREATE TRIGGER planner_runs_terminal BEFORE UPDATE ON planner_runs WHEN OLD.status != 'running' BEGIN SELECT RAISE(ABORT, 'Terminal planner run is immutable'); END"
    )


def downgrade():
    raise RuntimeError(
        "Destructive planning downgrade is unavailable; preserve your database."
    )
