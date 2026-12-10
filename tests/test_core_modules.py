import datetime
from unittest.mock import patch, MagicMock
import pytest
from fastapi import HTTPException

from database import SessionLocal
from core.seniat import validate_and_format_retention_proof
from core.bcv import resolve_effective_bcv_rate, fetch_bcv_official_rate
from core.security import verify_password, hash_password, get_optional_current_user, decode_access_token
from core.logging_config import setup_logging, get_logger
from main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def test_csp_header_present_and_self_hosted():
    res = client.get("/health")
    assert res.status_code == 200
    csp = res.headers.get("content-security-policy", "")
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp


def test_logging_setup_and_logger():
    setup_logging()
    log = get_logger("tev.test")
    log.info("structured log smoke check")
    assert log.name == "tev.test"


def test_seniat_validation_all_branches():
    # Vacío con monto 0 -> ""
    assert validate_and_format_retention_proof(None, 0.0) == ""
    assert validate_and_format_retention_proof("   ", 0.0) == ""

    # Vacío con monto > 0 -> 400
    with pytest.raises(HTTPException):
        validate_and_format_retention_proof(None, 25.0)
    with pytest.raises(HTTPException):
        validate_and_format_retention_proof("   ", 25.0)

    # Comprobante con monto <= 0 -> 400
    with pytest.raises(HTTPException):
        validate_and_format_retention_proof("20260900000045", 0.0)

    # 14 dígitos válidos + año/mes inválidos
    assert validate_and_format_retention_proof("20260900000045", 10.0) == "20260900000045"
    with pytest.raises(HTTPException):
        validate_and_format_retention_proof("19990900000045", 10.0)
    with pytest.raises(HTTPException):
        validate_and_format_retention_proof("20261300000045", 10.0)

    # Con separadores (ej. 2026-09-45) -> normalizado a 14 dígitos
    assert validate_and_format_retention_proof("2026-09-45", 10.0) == "20260900000045"

    # Corto 7..13 dígitos -> normalizado a 14 dígitos
    assert validate_and_format_retention_proof("20260945", 10.0) == "20260900000045"

    # ISLR corto con prefijo o retention_type='ISLR'
    assert validate_and_format_retention_proof("3324", 15.0, retention_type="ISLR") == "3324"
    assert validate_and_format_retention_proof("ISLR-3324", 15.0) == "ISLR-3324"
    assert validate_and_format_retention_proof("PAG-901", 15.0) == "PAG-901"

    # Inválido para IVA -> 400
    with pytest.raises(HTTPException):
        validate_and_format_retention_proof("ABC", 15.0)


def test_bcv_policies_weekday_friday_weekend_and_fallback():
    db = SessionLocal()
    tz_ve = datetime.timezone(datetime.timedelta(hours=-4))
    try:
        # 1. Mañana de día hábil (Lunes 10:00 AM)
        mon_am = datetime.datetime(2026, 12, 7, 10, 0, tzinfo=tz_ve)
        res_mon = resolve_effective_bcv_rate(db, now_dt=mon_am, mock_fresh_rate=855.25)
        assert res_mon["rate"] == 855.25

        # 2. Tarde Lunes-Jueves (>= 16:00) congela tasa del día
        tue_pm = datetime.datetime(2026, 12, 8, 16, 30, tzinfo=tz_ve)
        res_tue = resolve_effective_bcv_rate(db, now_dt=tue_pm, mock_fresh_rate=860.10)
        assert res_tue["next_rate_tomorrow"] == 860.10

        # 3. Viernes tarde (>= 16:30) congela cierre del viernes
        fri_pm = datetime.datetime(2026, 12, 11, 17, 0, tzinfo=tz_ve)
        res_fri = resolve_effective_bcv_rate(db, now_dt=fri_pm, mock_fresh_rate=870.00)
        assert res_fri["next_rate_monday"] == 870.00

        # 4. Sábado usa cierre del viernes
        sat = datetime.datetime(2026, 12, 12, 11, 0, tzinfo=tz_ve)
        res_sat = resolve_effective_bcv_rate(db, now_dt=sat, mock_fresh_rate=870.00)
        assert res_sat["synced"] is True
        assert "Fin de semana" in res_sat["policy_applied"]

        # 5. force_sync=True actualiza inmediatamente
        res_force = resolve_effective_bcv_rate(db, now_dt=sat, mock_fresh_rate=872.50, force_sync=True)
        assert res_force["rate"] == 872.50
    finally:
        db.close()


def test_bcv_fetch_dolarapi_fallback_and_failure():
    fake_resp = MagicMock()
    fake_resp.status = 200
    fake_resp.read.return_value = b'{"promedio": 865.4321}'
    fake_resp.__enter__.return_value = fake_resp

    # Primaria falla, secundaria DolarAPI responde
    with patch("core.bcv.urllib.request.urlopen", side_effect=[OSError("bcv down"), fake_resp]):
        assert fetch_bcv_official_rate() == 865.4321

    # Ambas fallan -> None
    with patch("core.bcv.urllib.request.urlopen", side_effect=OSError("offline")):
        assert fetch_bcv_official_rate() is None


def test_security_helpers_edge_cases():
    h = hash_password("Secret123!")
    assert verify_password("Secret123!", h) is True
    assert verify_password("wrong", h) is False
    assert verify_password("x", "malformed_hash_without_colon") is False
    assert decode_access_token("not.a.valid.jwt") is None

    db = SessionLocal()
    try:
        assert get_optional_current_user(token=None, db=db) is None
        assert get_optional_current_user(token="invalid.token", db=db) is None
    finally:
        db.close()
