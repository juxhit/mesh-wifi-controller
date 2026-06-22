"""baseline

Revision ID: 001
Revises:
Create Date: 2026-06-22
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("device_states") and not any(
        c["name"] == "config_snapshot_json" for c in inspector.get_columns("device_states")
    ):
        op.add_column("device_states", sa.Column("config_snapshot_json", sa.Text(), nullable=True))
        op.add_column("device_states", sa.Column("config_cached_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("device_states", "config_cached_at")
    op.drop_column("device_states", "config_snapshot_json")
