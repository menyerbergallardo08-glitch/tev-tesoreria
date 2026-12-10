"""Migrate monetary columns from Float to Numeric(18, 4)

Revision ID: 0002_monetary_numeric
Revises: 0001_baseline_schema
Create Date: 2026-12-10
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0002_monetary_numeric"
down_revision: Union[str, None] = "0001_baseline_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MONETARY_COLUMNS = {
    "transactions": [
        ("amount_original", False),
        ("exchange_rate", True),
        ("amount_usd", False),
        ("credit_original_amount_usd", True),
        ("credit_balance_pending_usd", True),
        ("tax_retention_amount", True),
    ],
    "treasury_accounts": [
        ("initial_balance", True),
    ],
    "account_monthly_balances": [
        ("initial_balance", True),
    ],
    "budget_categories": [
        ("monthly_budget_usd", True),
    ],
    "daily_cash_closes": [
        ("profit_sales_total_usd", True),
        ("sales_fiscal_iva_usd", True),
        ("sales_notes_credit_usd", True),
        ("sales_notes_collected_usd", True),
        ("returns_total_usd", True),
        ("net_sales_usd", True),
        ("cash_usd_physical", True),
        ("cash_ves_physical", True),
        ("pos_total_usd", True),
        ("bank_transfers_usd", True),
        ("zelle_usd", True),
        ("binance_usd", True),
        ("cashea_usd", True),
        ("retentions_iva_usd", True),
        ("retentions_islr_usd", True),
        ("expenses_caja_usd", True),
        ("total_collected_real_usd", True),
        ("total_expected_usd", True),
        ("difference_usd", True),
    ],
}


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    for table_name, cols in MONETARY_COLUMNS.items():
        if table_name not in existing_tables:
            continue
        existing_cols = {c["name"] for c in inspector.get_columns(table_name)}
        with op.batch_alter_table(table_name) as batch_op:
            for col_name, nullable in cols:
                if col_name not in existing_cols:
                    continue
                kwargs = dict(
                    existing_type=sa.Float(),
                    type_=sa.Numeric(18, 4),
                    existing_nullable=nullable,
                )
                if is_postgres:
                    kwargs["postgresql_using"] = f"ROUND({col_name}::numeric, 4)"
                batch_op.alter_column(col_name, **kwargs)


def downgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    for table_name, cols in MONETARY_COLUMNS.items():
        if table_name not in existing_tables:
            continue
        existing_cols = {c["name"] for c in inspector.get_columns(table_name)}
        with op.batch_alter_table(table_name) as batch_op:
            for col_name, nullable in cols:
                if col_name not in existing_cols:
                    continue
                kwargs = dict(
                    existing_type=sa.Numeric(18, 4),
                    type_=sa.Float(),
                    existing_nullable=nullable,
                )
                if is_postgres:
                    kwargs["postgresql_using"] = f"{col_name}::double precision"
                batch_op.alter_column(col_name, **kwargs)
