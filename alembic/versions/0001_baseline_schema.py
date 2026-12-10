"""Baseline schema (v2.6.24)

Revision ID: 0001_baseline_schema
Revises:
Create Date: 2026-12-10
"""
from typing import Sequence, Union
from alembic import op

revision: str = "0001_baseline_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Crea el esquema base de forma idempotente (checkfirst=True)."""
    from database import Base
    import models  # noqa: F401

    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, checkfirst=True)


def downgrade() -> None:
    """El baseline no elimina tablas para evitar pérdida accidental de datos."""
    pass
