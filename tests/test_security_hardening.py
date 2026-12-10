import os
import sys
import subprocess
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient

from main import app
from database import SessionLocal
from models import User, AuditLog
from core.config import APP_VERSION
from core.security import hash_password, verify_password
from routers.auth import reset_login_rate_limiter
import init_db


client = TestClient(app)


def _login(username: str, password: str) -> str:
    reset_login_rate_limiter()
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def test_security_headers_and_unified_version():
    res_root = client.get("/health")
    assert res_root.status_code == 200
    assert res_root.headers.get("x-content-type-options") == "nosniff"
    assert res_root.headers.get("x-frame-options") == "DENY"
    assert res_root.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "camera=()" in res_root.headers.get("permissions-policy", "")

    res_sys = client.get("/api/system/health")
    assert res_sys.status_code == 200
    assert res_root.json()["version"] == APP_VERSION
    assert res_sys.json()["version"] == APP_VERSION


def test_init_db_does_not_overwrite_existing_user_password_or_status():
    db = SessionLocal()
    try:
        u = db.query(User).filter(User.username == "cajera2").first()
        assert u is not None
        original_hash = u.password_hash
        original_active = u.is_active

        custom_hash = hash_password("MiClavePersonalizada2026!")
        u.password_hash = custom_hash
        u.is_active = False
        db.commit()
    finally:
        db.close()

    try:
        init_db.init_all()
        db2 = SessionLocal()
        try:
            u_after = db2.query(User).filter(User.username == "cajera2").first()
            assert verify_password("MiClavePersonalizada2026!", u_after.password_hash)
            assert u_after.is_active is False
        finally:
            db2.close()
    finally:
        db3 = SessionLocal()
        try:
            u_restore = db3.query(User).filter(User.username == "cajera2").first()
            u_restore.password_hash = original_hash
            u_restore.is_active = original_active
            db3.commit()
        finally:
            db3.close()


def test_manuals_download_enforces_auth_and_rbac():
    # Sin autenticación -> 401
    res_anon = client.get("/api/manuals/directivo/download")
    assert res_anon.status_code == 401

    # Cajera intentando descargar manual directivo o administradora -> 403
    cajera_token = _login("cajera1", "caja12026*")
    h_cajera = {"Authorization": f"Bearer {cajera_token}"}
    assert client.get("/api/manuals/directivo/download", headers=h_cajera).status_code == 403
    assert client.get("/api/manuals/administradora/download", headers=h_cajera).status_code == 403
    assert client.get("/api/manuals/cajera/download", headers=h_cajera).status_code == 200

    # Directivo puede descargar manual directivo -> 200
    master_token = _login("master", "master2026*")
    h_master = {"Authorization": f"Bearer {master_token}"}
    assert client.get("/api/manuals/directivo/download", headers=h_master).status_code == 200


def test_login_audit_persistence_and_rate_limit():
    reset_login_rate_limiter()
    # Login exitoso debe persistir LOGIN_SUCCESS en audit_logs
    res_ok = client.post("/api/auth/login", json={"username": "master", "password": "master2026*"})
    assert res_ok.status_code == 200

    db = SessionLocal()
    try:
        last_ok = (
            db.query(AuditLog)
            .filter(AuditLog.action == "LOGIN_SUCCESS", AuditLog.username == "master")
            .order_by(AuditLog.id.desc())
            .first()
        )
        assert last_ok is not None
    finally:
        db.close()

    # 10 intentos fallidos seguidos deben persistir LOGIN_FAILED y el #11 retornar 429
    probe_user = "usuario_rate_limit_test"
    for _ in range(10):
        res_fail = client.post("/api/auth/login", json={"username": probe_user, "password": "wrong"})
        assert res_fail.status_code == 401

    res_blocked = client.post("/api/auth/login", json={"username": probe_user, "password": "wrong"})
    assert res_blocked.status_code == 429

    db2 = SessionLocal()
    try:
        last_fail = (
            db2.query(AuditLog)
            .filter(AuditLog.action == "LOGIN_FAILED", AuditLog.entity_id == probe_user)
            .order_by(AuditLog.id.desc())
            .first()
        )
        assert last_fail is not None
    finally:
        db2.close()

    reset_login_rate_limiter()


def test_bcv_rate_sync_requires_auth():
    res_unauth = client.get("/api/system/bcv-rate?sync=true")
    assert res_unauth.status_code == 401


def test_backup_filename_validation_blocks_traversal_and_non_json():
    token = _login("master", "master2026*")
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/system/backups/notes.txt/download", headers=headers).status_code == 400
    assert client.get("/api/system/backups/..secret.json/content", headers=headers).status_code == 400


def test_dump_database_passes_password_via_env_not_cli():
    from services.backup_service import dump_database

    fake_res = MagicMock()
    fake_res.stdout = b"-- sql dump"
    with patch.dict(os.environ, {"DATABASE_URL": "postgresql://neondb_owner:SuperSecretPass@host.neon.tech:5432/neondb"}):
        with patch("services.backup_service.subprocess.run", return_value=fake_res) as mock_run:
            out = dump_database()
            assert out == "-- sql dump"
            called_cmd = mock_run.call_args[0][0]
            called_env = mock_run.call_args[1]["env"]
            assert "SuperSecretPass" not in " ".join(called_cmd)
            assert called_env.get("PGPASSWORD") == "SuperSecretPass"


def test_production_fail_fast_guards():
    def _run_py(env_overrides, code):
        env = os.environ.copy()
        for k in ["ENVIRONMENT", "JWT_SECRET_KEY", "MASTER_ADMIN_KEY", "DATABASE_URL"]:
            env.pop(k, None)
        env.update(env_overrides)
        return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)

    # Sin JWT_SECRET_KEY en prod -> falla
    assert _run_py({"ENVIRONMENT": "production", "MASTER_ADMIN_KEY": "prod-master-key"}, "import core.config").returncode != 0
    # Sin DATABASE_URL en prod -> falla
    assert _run_py({"ENVIRONMENT": "production"}, "import database").returncode != 0
    # Con SQLite en prod -> falla
    assert _run_py({"ENVIRONMENT": "production", "DATABASE_URL": "sqlite:///local.db"}, "import database").returncode != 0
    # Con secretos válidos en prod -> pasa y CORS no incluye localhost
    res_ok = _run_py(
        {
            "ENVIRONMENT": "production",
            "JWT_SECRET_KEY": "prod-jwt-secret-key-32-characters-ok",
            "MASTER_ADMIN_KEY": "prod-master-key-ok",
        },
        "import core.config; assert 'localhost' not in str(core.config.get_cors_origins())",
    )
    assert res_ok.returncode == 0, res_ok.stderr
