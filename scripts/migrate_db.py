import os
import sys
from sqlalchemy import inspect

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)


def run_alembic_auto_upgrade(target_engine=None) -> str:
    """
    Ejecuta migraciones Alembic de forma automática e idempotente al arrancar:
    - Si la BD ya existe (ej. Neon Producción) pero aún no tiene `alembic_version`,
      la sella en `0001_baseline_schema` y aplica `upgrade head` (`0002_monetary_numeric`).
    - Si la BD está vacía, aplica `upgrade head` desde cero.
    - Si ya está en `head`, no hace nada (<50ms).
    """
    if os.environ.get("TEV_SKIP_AUTO_ALEMBIC") == "1":
        return "skipped"

    from alembic import command
    from alembic.config import Config
    from database import engine as default_engine

    eng = target_engine or default_engine
    alembic_ini = os.path.join(BASE_DIR, "alembic.ini")
    if not os.path.exists(alembic_ini):
        return "no_alembic_ini"

    cfg = Config(alembic_ini)
    cfg.set_main_option("script_location", os.path.join(BASE_DIR, "alembic"))

    os.environ["TEV_SKIP_AUTO_ALEMBIC"] = "1"
    try:
        with eng.connect() as conn:
            inspector = inspect(conn)
            tables = set(inspector.get_table_names())
            has_alembic = "alembic_version" in tables
            has_existing_schema = "transactions" in tables

            cfg.attributes["connection"] = conn

            if not has_alembic and has_existing_schema:
                command.stamp(cfg, "0001_baseline_schema")
                conn.commit()

            command.upgrade(cfg, "head")
            conn.commit()
            return "upgraded"
    finally:
        os.environ.pop("TEV_SKIP_AUTO_ALEMBIC", None)


if __name__ == "__main__":
    status = run_alembic_auto_upgrade()
    print(f"[ALEMBIC] Auto-upgrade status: {status}")
