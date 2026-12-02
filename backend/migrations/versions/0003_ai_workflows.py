"""accounts, AI runs, model calls, cache, budget, solutions, remediation actions and audit events

Revision ID: 0003
Revises: 0002
"""
from alembic import op

from app.database.session import Base
from app import models  # noqa: F401  (register tables)


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

TABLES = ("accounts", "ai_runs", "llm_calls", "llm_cache", "budgets", "solutions", "remediation_actions", "audit_events")


def upgrade() -> None:
    # additive only: no existing table is altered. checkfirst makes this safe where SQLite already created them at startup.
    Base.metadata.create_all(op.get_bind(), tables=[Base.metadata.tables[t] for t in TABLES], checkfirst=True)


def downgrade() -> None:
    for name in reversed(TABLES):
        op.drop_table(name)
