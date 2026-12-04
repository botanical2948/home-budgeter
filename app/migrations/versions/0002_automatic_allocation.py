"""Pot shares are now worked out automatically: drop goal_pots.allocation_pct

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _goal_pots(name: str, *extra: sa.Column) -> None:
    op.create_table(
        name,
        sa.Column("goal_id", sa.Integer(), nullable=False),
        sa.Column("pot_id", sa.Integer(), nullable=False),
        *extra,
        sa.ForeignKeyConstraint(["goal_id"], ["goals.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["pot_id"], ["pots.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("goal_id", "pot_id"),
    )


def upgrade() -> None:
    # Rebuilt by hand: SQLite can't drop a column that a CHECK constraint refers to.
    _goal_pots("goal_pots_new")
    op.execute("INSERT INTO goal_pots_new (goal_id, pot_id) SELECT goal_id, pot_id FROM goal_pots")
    op.drop_table("goal_pots")
    op.rename_table("goal_pots_new", "goal_pots")


def downgrade() -> None:
    _goal_pots(
        "goal_pots_old",
        sa.Column("allocation_pct", sa.Float(), nullable=False, server_default="100"),
    )
    op.execute("INSERT INTO goal_pots_old (goal_id, pot_id) SELECT goal_id, pot_id FROM goal_pots")
    op.drop_table("goal_pots")
    op.rename_table("goal_pots_old", "goal_pots")
