"""Append-only human review overlays; original executions remain immutable."""
from alembic import op
import sqlalchemy as sa
revision='0006_research_reviews'
down_revision='0005_intelligence'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('research_reviews',sa.Column('run_id',sa.String(),sa.ForeignKey('council_runs.id'),primary_key=True),
        sa.Column('revision',sa.Integer(),primary_key=True),sa.Column('idempotency_key',sa.String(),nullable=False),
        sa.Column('request',sa.JSON(),nullable=False),sa.Column('created_at',sa.String(),nullable=False),
        sa.Column('previous_hash',sa.String(),nullable=False),sa.Column('hash',sa.String(),nullable=False),
        sa.UniqueConstraint('run_id','idempotency_key'))
def downgrade():
    op.drop_table('research_reviews')
