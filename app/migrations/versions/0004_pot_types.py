"""Pot types become Monzo pot / Savings account / Investment account

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-02
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE pots SET kind = 'investment' WHERE kind = 'pension'")
    op.execute("UPDATE pots SET kind = 'savings' WHERE kind = 'cash'")
    op.execute(
        "UPDATE pots SET kind = 'monzo_pot' "
        "WHERE kind = 'savings' AND lower(trim(provider)) = 'monzo'"
    )


def downgrade() -> None:
    op.execute("UPDATE pots SET kind = 'savings' WHERE kind = 'monzo_pot'")
