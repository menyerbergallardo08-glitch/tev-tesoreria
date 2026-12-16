import uuid
from fastapi.testclient import TestClient

from main import app
from database import SessionLocal
from models import TreasuryAccount, AccountMonthlyBalance, Transaction
from routers.auth import reset_login_rate_limiter

client = TestClient(app)


def _master_headers():
    reset_login_rate_limiter()
    res = client.post("/api/auth/login", json={"username": "master", "password": "master2026*"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_accounts_full_lifecycle_and_monthly_balances():
    headers = _master_headers()
    unique_name = f"Cuenta Test Cov {uuid.uuid4().hex[:6]}"

    # 1. Crear cuenta nueva
    res_create = client.post(
        "/api/accounts",
        json={
            "name": unique_name,
            "currency": "USD",
            "account_type": "BANCO",
            "initial_balance": 100.0,
            "only_income": False,
        },
        headers=headers,
    )
    assert res_create.status_code == 200
    acc_id = res_create.json()["id"]

    # 2. Duplicado activo -> 400
    res_dup = client.post(
        "/api/accounts",
        json={"name": unique_name, "currency": "USD", "account_type": "BANCO", "initial_balance": 0.0},
        headers=headers,
    )
    assert res_dup.status_code == 400

    # 3. Toggle status (inhabilitar) y reactivar creando con mismo nombre
    res_off = client.post(f"/api/accounts/{acc_id}/toggle-status", headers=headers)
    assert res_off.status_code == 200
    assert res_off.json()["is_active"] is False

    res_reactivate = client.post(
        "/api/accounts",
        json={
            "name": unique_name,
            "currency": "USD",
            "account_type": "BANCO",
            "initial_balance": 250.0,
            "only_income": True,
        },
        headers=headers,
    )
    assert res_reactivate.status_code == 200
    assert res_reactivate.json()["id"] == acc_id
    assert res_reactivate.json()["is_active"] is True

    # 4. Update existente + 404 inexistente
    res_upd = client.put(
        f"/api/accounts/{acc_id}",
        json={"name": unique_name, "only_income": False, "initial_balance": 300.0},
        headers=headers,
    )
    assert res_upd.status_code == 200
    assert res_upd.json()["initial_balance"] == 300.0
    assert client.put("/api/accounts/999999", json={"name": "Nope"}, headers=headers).status_code == 404
    assert client.post("/api/accounts/999999/toggle-status", headers=headers).status_code == 404

    # 5. Monthly balances GET y POST (crear y actualizar)
    month = "2099-01"
    res_mb_get = client.get(f"/api/accounts/monthly-balances?month={month}", headers=headers)
    assert res_mb_get.status_code == 200
    assert res_mb_get.json()["month"] == month

    res_mb_set1 = client.post(
        "/api/accounts/monthly-balances",
        json={"month": month, "balances": [{"account_id": acc_id, "initial_balance": 500.0}]},
        headers=headers,
    )
    assert res_mb_set1.status_code == 200

    res_mb_set2 = client.post(
        "/api/accounts/monthly-balances",
        json={"month": month, "balances": [{"account_id": acc_id, "initial_balance": 650.0}]},
        headers=headers,
    )
    assert res_mb_set2.status_code == 200

    # Limpiar monthly balance de prueba antes de borrar cuenta
    db = SessionLocal()
    try:
        db.query(AccountMonthlyBalance).filter(
            AccountMonthlyBalance.account_id == acc_id,
            AccountMonthlyBalance.month == month,
        ).delete()
        db.commit()
    finally:
        db.close()

    # 6. Delete cuenta sin transacciones -> 200; inexistente -> 404
    assert client.delete("/api/accounts/999999", headers=headers).status_code == 404
    res_del = client.delete(f"/api/accounts/{acc_id}", headers=headers)
    assert res_del.status_code == 200

    # 7. Intentar borrar cuenta con transacciones -> 400
    db2 = SessionLocal()
    try:
        tx_with_acc = db2.query(Transaction).filter(Transaction.account_id.isnot(None)).first()
        busy_acc_id = tx_with_acc.account_id if tx_with_acc else None
    finally:
        db2.close()
    if busy_acc_id:
        res_busy = client.delete(f"/api/accounts/{busy_acc_id}", headers=headers)
        assert res_busy.status_code == 400


def test_transactions_advanced_filters():
    headers = _master_headers()
    res = client.get(
        "/api/transactions?date_from=2026-01-01&date_to=2026-12-31&category_ids=1,2&beneficiaries=SENIAT||TEST",
        headers=headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert "total" in body and isinstance(body["items"], list)

    res_out = client.get(
        "/api/transactions/outflows-summary?date_from=2026-01-01&date_to=2026-12-31",
        headers=headers,
    )
    assert res_out.status_code == 200


def test_reclassify_expense_between_operational_and_supplier():
    headers = _master_headers()
    db = SessionLocal()
    try:
        acc = db.query(TreasuryAccount).filter(TreasuryAccount.is_active == True, TreasuryAccount.currency == "USD").first()
        assert acc is not None
        acc_id = acc.id
    finally:
        db.close()

    # 1. Crear Gasto Operativo con categoría 1
    res_create = client.post(
        "/api/transactions",
        json={
            "date": "2026-12-10",
            "movement_type": "EGRESO",
            "subtype": "GASTO_OPERATIVO",
            "account_id": acc_id,
            "category_id": 1,
            "amount_original": 42.5,
            "currency": "USD",
            "exchange_rate": 1.0,
            "beneficiary": "Proveedor Reclasif Test",
            "description": "Compra mal clasificada como gasto operativo",
        },
        headers=headers,
    )
    assert res_create.status_code == 200, res_create.text
    tx_id = res_create.json()["id"]

    try:
        # 2. Reclasificar GASTO_OPERATIVO -> PAGO_PROVEEDOR (debe limpiar category_id a None)
        res_to_prov = client.patch(
            f"/api/transactions/{tx_id}",
            json={
                "subtype": "PAGO_PROVEEDOR",
                "edit_reason": "Era factura de mercancía de proveedor",
            },
            headers=headers,
        )
        assert res_to_prov.status_code == 200, res_to_prov.text
        tx_after = res_to_prov.json()["transaction"]
        assert tx_after["subtype"] == "PAGO_PROVEEDOR"
        assert tx_after["category_id"] is None

        # 3. Intentar volver a GASTO_OPERATIVO sin category_id -> 400
        res_bad_back = client.patch(
            f"/api/transactions/{tx_id}",
            json={
                "subtype": "GASTO_OPERATIVO",
                "edit_reason": "Reversión de prueba sin partida",
            },
            headers=headers,
        )
        assert res_bad_back.status_code == 400

        # 4. Volver a GASTO_OPERATIVO con category_id=1 y registrar retención SENIAT -> 200
        res_good_back = client.patch(
            f"/api/transactions/{tx_id}",
            json={
                "subtype": "GASTO_OPERATIVO",
                "category_id": 1,
                "tax_retention_amount": 5.25,
                "tax_retention_proof": "20261200000099",
                "edit_reason": "Reclasificado con partida presupuestaria y retención SENIAT",
            },
            headers=headers,
        )
        assert res_good_back.status_code == 200, res_good_back.text
        assert res_good_back.json()["transaction"]["subtype"] == "GASTO_OPERATIVO"
        assert res_good_back.json()["transaction"]["category_id"] == 1
        assert res_good_back.json()["transaction"]["tax_retention_amount"] == 5.25
        assert res_good_back.json()["transaction"]["tax_retention_proof"] == "20261200000099"

        # 5. Subtipo no permitido (ej. VENTA_DIARIA) -> 400
        res_invalid = client.patch(
            f"/api/transactions/{tx_id}",
            json={
                "subtype": "VENTA_DIARIA",
                "edit_reason": "Intento inválido",
            },
            headers=headers,
        )
        assert res_invalid.status_code == 400
    finally:
        # Limpiar movimiento de prueba
        client.delete(f"/api/transactions/{tx_id}", headers=headers)
