"""Debts lose their "0% until" date: the end date does the same job. A 0% date moves into the end
date where that's empty

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-08
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE debts SET ends_on = interest_free_until "
        "WHERE ends_on IS NULL AND interest_free_until IS NOT NULL"
    )
    with op.batch_alter_table("debts") as batch:
        batch.drop_column("interest_free_until")


def downgrade() -> None:
    with op.batch_alter_table("debts") as batch:
        batch.add_column(sa.Column("interest_free_until", sa.Date(), nullable=True))
