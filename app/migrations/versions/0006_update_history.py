"""Edits to balance entries keep the old version: replaces_id points back to it

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TABLES = ("pot_updates", "debt_updates")


def upgrade() -> None:
    for table in TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("replaces_id", sa.Integer(), nullable=True))
            batch.create_foreign_key(f"fk_{table}_replaces_id", table, ["replaces_id"], ["id"])
            batch.create_index(f"ix_{table}_replaces_id", ["replaces_id"])


def downgrade() -> None:
    for table in TABLES:
        with op.batch_alter_table(table) as batch:
            batch.drop_index(f"ix_{table}_replaces_id")
            batch.drop_constraint(f"fk_{table}_replaces_id", type_="foreignkey")
            batch.drop_column("replaces_id")
