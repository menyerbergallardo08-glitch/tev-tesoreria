import os
import sys
import subprocess
import sqlite3
import tempfile


def test_alembic_upgrade_downgrade_cycle_on_isolated_db():
    """Valida upgrade -> downgrade -> upgrade de Alembic sin tocar tev_tesoreria.db."""
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_db = os.path.join(tmpdir, "alembic_test.db")
        env = os.environ.copy()
        env["ENVIRONMENT"] = "development"
        env["DATABASE_URL"] = f"sqlite:///{tmp_db}"

        res_up1 = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=repo_root,
            env=env,
            capture_output=True,
            text=True,
        )
        assert res_up1.returncode == 0, res_up1.stderr

        # Verificar que transactions.amount_usd quedó con tipo NUMERIC(18, 4)
        conn = sqlite3.connect(tmp_db)
        try:
            cols = {row[1]: row[2] for row in conn.execute("PRAGMA table_info(transactions)").fetchall()}
            assert "NUMERIC" in cols["amount_usd"].upper(), f"Expected NUMERIC, got {cols['amount_usd']}"
            rev = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            assert rev == "0002_monetary_numeric"
        finally:
            conn.close()

        # Probar downgrade reversible a 0001_baseline_schema y re-upgrade a head
        res_down = subprocess.run(
            [sys.executable, "-m", "alembic", "downgrade", "0001_baseline_schema"],
            cwd=repo_root,
            env=env,
            capture_output=True,
            text=True,
        )
        assert res_down.returncode == 0, res_down.stderr

        res_up2 = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=repo_root,
            env=env,
            capture_output=True,
            text=True,
        )
        assert res_up2.returncode == 0, res_up2.stderr


def test_auto_upgrade_stamps_existing_pre_alembic_db_and_preserves_data():
    """Simula producción (Neon): BD existente con datos y sin alembic_version -> sella 0001 y migra a 0002 preservando montos."""
    from sqlalchemy import create_engine, text
    from database import Base
    import models  # noqa: F401
    from scripts.migrate_db import run_alembic_auto_upgrade

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_db = os.path.join(tmpdir, "legacy_prod.db")
        eng = create_engine(f"sqlite:///{tmp_db}", connect_args={"check_same_thread": False})
        try:
            # 1. Crear esquema existente sin alembic_version e insertar un registro con monto decimal
            Base.metadata.create_all(bind=eng)
            with eng.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO treasury_accounts (name, currency, account_type, initial_balance, only_income, is_active) "
                        "VALUES ('Caja Test', 'USD', 'EFECTIVO', 1234.5678, 0, 1)"
                    )
                )

            # 2. Ejecutar auto-upgrade (debe sellar 0001 y migrar a 0002 sin perder datos)
            status = run_alembic_auto_upgrade(eng)
            assert status == "upgraded"

            # 3. Verificar que se selló en 0002 y se preservó el valor exacto
            with eng.connect() as conn:
                rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                bal = conn.execute(text("SELECT initial_balance FROM treasury_accounts WHERE name='Caja Test'")).scalar()
                assert rev == "0002_monetary_numeric"
                assert abs(float(bal) - 1234.5678) < 1e-4

            # 4. Segunda ejecución debe ser idempotente (no-op)
            assert run_alembic_auto_upgrade(eng) == "upgraded"
        finally:
            eng.dispose()
