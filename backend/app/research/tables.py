from sqlalchemy import Table, Column, String, Integer, JSON, ForeignKey, UniqueConstraint
from app.db.tables import metadata
reviews=Table('research_reviews',metadata,
    Column('run_id',String,ForeignKey('council_runs.id'),primary_key=True),
    Column('revision',Integer,primary_key=True),Column('idempotency_key',String,nullable=False),
    Column('request',JSON,nullable=False),Column('created_at',String,nullable=False),
    Column('previous_hash',String,nullable=False),Column('hash',String,nullable=False),
    UniqueConstraint('run_id','idempotency_key'))
