"""carriers.allowed_vehicle_type_codes gets a database default

A fresh database could not be seeded: the reference-data loader inserts carriers with plain SQL, and the column was NOT NULL
with only a Python-side default. A server default makes every insert path safe.

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-28 18:30:00
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0013"
down_revision: Union[str, None] = "0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE carriers ALTER COLUMN allowed_vehicle_type_codes SET DEFAULT '[]'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE carriers ALTER COLUMN allowed_vehicle_type_codes DROP DEFAULT")
