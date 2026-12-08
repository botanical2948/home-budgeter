"""Savings accounts, ISAs and debts get an optional interest rate

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-08
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Adding a column doesn't rebuild the table, so rows pointing at it are untouched.
    op.add_column("pots", sa.Column("interest_bp", sa.Integer(), nullable=True))
    op.add_column("debts", sa.Column("interest_bp", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("debts") as batch:
        batch.drop_column("interest_bp")
    with op.batch_alter_table("pots") as batch:
        batch.drop_column("interest_bp")
