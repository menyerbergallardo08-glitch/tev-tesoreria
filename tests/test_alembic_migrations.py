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
