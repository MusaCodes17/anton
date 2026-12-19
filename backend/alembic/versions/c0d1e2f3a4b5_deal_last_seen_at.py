"""deals: last_seen_at

Revision ID: c0d1e2f3a4b5
Revises: b9c0d1e2f3a4
Create Date: 2026-12-19

D9a: record when a deal was last confirmed by a scrape or an external report,
so deals at external retailers (which no Anton scraper re-checks) can expire
when the scheduled task stops confirming them. Additive and nullable: existing
rows stay NULL and readers fall back to detected_at. Downgrade drops the column
(only the last-seen stamps are lost; no deal rows are touched).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c0d1e2f3a4b5"
down_revision: Union[str, None] = "b9c0d1e2f3a4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("deals") as batch:
        batch.add_column(sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("deals") as batch:
        batch.drop_column("last_seen_at")
