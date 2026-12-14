import uuid
from fastapi.testclient import TestClient

from main import app
from database import SessionLocal
from models import TreasuryAccount, Transaction
from routers.auth import reset_login_rate_limiter

client = TestClient(app)


def _master_headers():
    reset_login_rate_limiter()
    res = client.post("/api/auth/login", json={"username": "master", "password": "master2026*"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_cxc_edit_amount_recalculates_balance_and_closes_as_paid():
    """Caso 1A: Nota CxC en $300 con abono de $246.65 -> al editar monto a $246.65 pasa a PAGADO ($0 pendiente)."""
    headers = _master_headers()
    db = SessionLocal()
    try:
        usd_acc = db.query(TreasuryAccount).filter(TreasuryAccount.is_active == True, TreasuryAccount.currency == "USD").first()
        assert usd_acc is not None
        acc_id = usd_acc.id
    finally:
        db.close()

    doc_num = f"NE-DISC-{uuid.uuid4().hex[:6].upper()}"
    res_sale = client.post(
        "/api/sales/live",
        json={
            "date": "2026-12-14",
            "doc_type": "NOTA_ENTREGA",
            "doc_number": doc_num,
            "client_name": "Cliente Divisas Test",
            "client_rif": "V-11111111-1",
            "amount_original": 300.0,
            "currency": "USD",
            "is_credit": True,
            "initial_downpayment_amount": 0.0,
        },
        headers=headers,
    )
    assert res_sale.status_code == 200, res_sale.text
    credit_id = res_sale.json()["id"]

    try:
        # 1. Cobrar $246.65 -> queda PARCIALMENTE_PAGADO con $53.35 pendiente
        res_ab = client.post(
            f"/api/receivables/{credit_id}/abono",
            json={"date": "2026-12-14", "amount_original": 246.65, "currency": "USD", "account_id": acc_id},
            headers=headers,
        )
        assert res_ab.status_code == 200, res_ab.text
        assert res_ab.json()["status"] == "PARCIALMENTE_PAGADO"
        assert abs(res_ab.json()["remaining_balance_usd"] - 53.35) < 0.02

        # 2. Editar monto de la CxC a $246.65 y RIF -> debe recalcular y pasar a PAGADO ($0 pendiente) sin meter caja extra
        res_edit = client.patch(
            f"/api/transactions/{credit_id}",
            json={
                "amount_original": 246.65,
                "client_rif": "J-22222222-2",
                "edit_reason": "Descuento por pago en divisas USDT (Precio 2)",
            },
            headers=headers,
        )
        assert res_edit.status_code == 200, res_edit.text
        tx = res_edit.json()["transaction"]
        assert tx["credit_original_amount_usd"] == 246.65
        assert tx["credit_balance_pending_usd"] == 0.0
        assert tx["credit_status"] == "PAGADO"
        assert tx["amount_usd"] == 0.0  # No inyecta caja fantasma en día 1
        assert tx["client_rif"] == "J-22222222-2"
    finally:
        client.delete(f"/api/transactions/{credit_id}", headers=headers)


def test_cxc_abono_with_currency_discount_closes_in_one_step():
    """Caso 1B: Cobrar CxC de $300 con pago $246.65 + descuento $53.35 -> cierra PAGADO en 1 paso."""
    headers = _master_headers()
    db = SessionLocal()
    try:
        usd_acc = db.query(TreasuryAccount).filter(TreasuryAccount.is_active == True, TreasuryAccount.currency == "USD").first()
        acc_id = usd_acc.id
    finally:
        db.close()

    doc_num = f"NE-1STEP-{uuid.uuid4().hex[:6].upper()}"
    res_sale = client.post(
        "/api/sales/live",
        json={
            "date": "2026-12-14",
            "doc_type": "NOTA_ENTREGA",
            "doc_number": doc_num,
            "client_name": "Cliente Descuento 1 Paso",
            "amount_original": 300.0,
            "currency": "USD",
            "is_credit": True,
            "initial_downpayment_amount": 0.0,
        },
        headers=headers,
    )
    assert res_sale.status_code == 200, res_sale.text
    credit_id = res_sale.json()["id"]

    try:
        res_ab = client.post(
            f"/api/receivables/{credit_id}/abono",
            json={
                "date": "2026-12-14",
                "amount_original": 246.65,
                "discount_usd": 53.35,
                "currency": "USD",
                "account_id": acc_id,
            },
            headers=headers,
        )
        assert res_ab.status_code == 200, res_ab.text
        assert res_ab.json()["status"] == "PAGADO"
        assert res_ab.json()["remaining_balance_usd"] == 0.0
    finally:
        client.delete(f"/api/transactions/{credit_id}", headers=headers)


def test_cashea_sale_with_downpayment_splits_initial_and_cxc_and_allows_multiple_cuotas():
    """Caso 3 y 4: Venta Cashea $100 con inicial $40 en BNC/USD -> hoy entra $40, quedan $60 en CxC Cashea, y se cobran 2 cuotas de $30 sin error de duplicado."""
    headers = _master_headers()
    db = SessionLocal()
    try:
        usd_acc = db.query(TreasuryAccount).filter(TreasuryAccount.is_active == True, TreasuryAccount.currency == "USD").first()
        cashea_acc = db.query(TreasuryAccount).filter(TreasuryAccount.name.ilike("%Cashea%")).first()
        usd_acc_id = usd_acc.id
        cashea_acc_id = cashea_acc.id if cashea_acc else usd_acc.id
    finally:
        db.close()

    doc_num = f"FAC-CSH-{uuid.uuid4().hex[:6].upper()}"
    res_sale = client.post(
        "/api/sales/live",
        json={
            "date": "2026-12-14",
            "doc_type": "FACTURA_FISCAL",
            "doc_number": doc_num,
            "client_name": "Cliente Cashea Test",
            "amount_original": 100.0,
            "currency": "USD",
            "payment_method": "CASHEA",
            "account_id": cashea_acc_id,
            "is_credit": False,
            "initial_downpayment_amount": 40.0,
            "initial_downpayment_account_id": usd_acc_id,
        },
        headers=headers,
    )
    assert res_sale.status_code == 200, res_sale.text
    sale_id = res_sale.json()["id"]

    try:
        db2 = SessionLocal()
        try:
            tx = db2.query(Transaction).filter(Transaction.id == sale_id).first()
            assert tx.is_credit is True
            assert tx.account_id == usd_acc_id
            assert float(tx.amount_usd) == 40.0  # Solo la inicial entró hoy
            assert float(tx.credit_original_amount_usd) == 100.0
            assert float(tx.credit_balance_pending_usd) == 60.0
            assert tx.credit_status == "PARCIALMENTE_PAGADO"
        finally:
            db2.close()

        # Cuota 1 ($30) y Cuota 2 ($30) sobre la misma factura en CxC -> ambas pasan sin conflicto de duplicado
        r_c1 = client.post(
            f"/api/receivables/{sale_id}/abono",
            json={"date": "2026-12-14", "amount_original": 30.0, "currency": "USD", "account_id": usd_acc_id, "description": "Cuota 1 Cashea"},
            headers=headers,
        )
        assert r_c1.status_code == 200, r_c1.text
        assert r_c1.json()["remaining_balance_usd"] == 30.0

        r_c2 = client.post(
            f"/api/receivables/{sale_id}/abono",
            json={"date": "2026-12-14", "amount_original": 30.0, "currency": "USD", "account_id": usd_acc_id, "description": "Cuota 2 Cashea"},
            headers=headers,
        )
        assert r_c2.status_code == 200, r_c2.text
        assert r_c2.json()["remaining_balance_usd"] == 0.0
        assert r_c2.json()["status"] == "PAGADO"
    finally:
        client.delete(f"/api/transactions/{sale_id}", headers=headers)
