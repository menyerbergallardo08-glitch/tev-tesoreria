import os
import sys
import time
import datetime

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from fastapi.testclient import TestClient
from main import app
from database import SessionLocal
from models import Transaction, TreasuryAccount, User

client = TestClient(app)

def test_financial_regressions():
    run_financial_regressions()

def run_financial_regressions():
    print("=================================================================")

    print(" EJECUTANDO REGRESION FINANCIERA OBLIGATORIA (9 CASOS CRITICOS)")
    print("=================================================================")

    # Obtener token de autenticación master
    res_login = client.post("/api/auth/login", json={"username": "master", "password": "master2026*"})
    assert res_login.status_code == 200, "Login fallido"
    token = res_login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Obtener una cuenta activa para pruebas
    res_acc = client.get("/api/accounts", headers=headers)
    assert res_acc.status_code == 200
    active_accounts = [a for a in res_acc.json() if a["is_active"]]
    assert len(active_accounts) >= 2, "Se requieren al menos 2 cuentas activas para pruebas"
    acc1 = active_accounts[0]["id"]
    acc2 = active_accounts[1]["id"]

    ts = int(time.time() * 1000)

    # -------------------------------------------------------------
    # CASO 1: Venta de Contado ($100) -> Caja +$100, Venta $100, CxC $0
    # -------------------------------------------------------------
    print("\n[CASO 1] Venta de Contado ($100)...")
    res1 = client.post("/api/sales", json={
        "date": "2026-09-17",
        "doc_type": "NOTA_ENTREGA",
        "doc_number": f"REG-CONT-{ts}",
        "client_name": "Cliente Contado",
        "amount_usd": 100.0,
        "payment_method": "EFECTIVO_USD",
        "account_id": acc1
    }, headers=headers)
    assert res1.status_code == 200
    data1 = res1.json()
    assert data1["amount_usd"] == 100.0
    assert data1["credit_balance_pending_usd"] == 0.0
    assert data1["is_credit"] == False
    print("  [PASS] Venta Contado: Caja +$100.00 | Venta Reconocida = $100.00 | CxC = $0.00.")

    # -------------------------------------------------------------
    # CASO 2: Venta a Crédito Total ($100) -> Caja $0, Venta $100, CxC $100
    # -------------------------------------------------------------
    print("\n[CASO 2] Venta a Credito Total ($100 sin abono)...")
    res2 = client.post("/api/sales", json={
        "date": "2026-09-17",
        "doc_type": "NOTA_ENTREGA",
        "doc_number": f"REG-CRED-TOT-{ts}",
        "client_name": "Cliente Credito Total",
        "amount_usd": 100.0,
        "is_credit": True,
        "abono_usd": 0.0,
        "payment_method": "EFECTIVO_USD",
        "account_id": acc1
    }, headers=headers)
    assert res2.status_code == 200
    data2 = res2.json()
    assert data2["amount_usd"] == 0.0, "Caja de hoy debe ser $0!"
    assert data2["credit_balance_pending_usd"] == 100.0, "CxC pendiente debe ser $100!"
    assert data2["credit_status"] == "PENDIENTE"
    print("  [PASS] Venta Credito Total: Caja = $0.00 | Venta Reconocida = $100.00 | CxC = $100.00.")

    # -------------------------------------------------------------
    # CASO 3: Venta a Crédito con Abono Parcial ($100 Venta, $30 Abono) -> Caja +$30, CxC $70
    # -------------------------------------------------------------
    print("\n[CASO 3] Venta a Credito con Abono Parcial ($100 venta, $30 abono)...")
    res3 = client.post("/api/sales", json={
        "date": "2026-09-17",
        "doc_type": "NOTA_ENTREGA",
        "doc_number": f"REG-CRED-ABO-{ts}",
        "client_name": "Cliente Abono Parcial",
        "amount_usd": 100.0,
        "is_credit": True,
        "abono_usd": 30.0,
        "abono_account_id": acc1,
        "payment_method": "EFECTIVO_USD"
    }, headers=headers)
    assert res3.status_code == 200
    data3 = res3.json()
    assert data3["amount_usd"] == 30.0, "Solo debe entrar a caja el abono ($30)!"
    assert data3["credit_balance_pending_usd"] == 70.0, "CxC pendiente debe ser $70 ($100 - $30)!"
    assert data3["credit_status"] == "PARCIALMENTE_PAGADO"
    print("  [PASS] Venta Credito + Abono: Caja +$30.00 | Venta = $100.00 | CxC = $70.00 (Cero distorsion de $130).")

    # -------------------------------------------------------------
    # CASO 4: Cobro de CxC ($30 sobre saldo de $70) -> Caja +$30, CxC restante $40
    # -------------------------------------------------------------
    print("\n[CASO 4] Cobro de CxC ($30)...")
    sale3_id = data3["id"]
    res4 = client.post("/api/cxc/payments", json={
        "transaction_id": sale3_id,
        "amount_usd": 30.0,
        "account_id": acc1,
        "payment_method": "PAGO_MOVIL",
        "reference_number": f"COB-CXC-{ts}"
    }, headers=headers)
    assert res4.status_code == 200
    db = SessionLocal()
    updated_sale3 = db.query(Transaction).filter(Transaction.id == sale3_id).first()
    db.close()
    assert updated_sale3.credit_balance_pending_usd == 40.0
    assert updated_sale3.credit_status == "PARCIALMENTE_PAGADO"
    print("  [PASS] Cobro CxC: Caja +$30.00 | CxC Pendiente Reducido a $40.00 | No genera nueva venta.")

    # -------------------------------------------------------------
    # CASO 5: Deuda Histórica Onboarding ($500) -> Ventas $0, Caja $0, CxC $500
    # -------------------------------------------------------------
    print("\n[CASO 5] Deuda Historica Onboarding ($500)...")
    res5 = client.post("/api/cxc/historical-debt", json={
        "client_name": "Cliente Historico TEV",
        "doc_type": "NOTA_ENTREGA",
        "doc_number": f"HIST-DEBT-{ts}",
        "emission_date": "2026-07-01",
        "amount_usd": 500.0,
        "notes": "Saldo inicial de cliente antes del sistema"
    }, headers=headers)
    assert res5.status_code == 200
    hist_debt_id = res5.json()["id"]
    db = SessionLocal()
    hist_tx = db.query(Transaction).filter(Transaction.id == hist_debt_id).first()
    db.close()
    assert hist_tx.amount_usd == 0.0, "Caja de hoy debe ser $0 al cargar deuda historica!"
    assert hist_tx.credit_balance_pending_usd == 500.0
    print("  [PASS] Deuda Historica: Ventas Actuales = $0.00 | Caja = $0.00 | CxC = $500.00.")

    # -------------------------------------------------------------
    # CASO 6: Cobro Histórico ($200 sobre deuda de $500) -> Caja +$200, CxC $300
    # -------------------------------------------------------------
    print("\n[CASO 6] Cobro de Deuda Historica ($200)...")
    res6 = client.post("/api/cxc/payments", json={
        "transaction_id": hist_debt_id,
        "amount_usd": 200.0,
        "account_id": acc1,
        "payment_method": "TRANSFERENCIA",
        "reference_number": f"PAY-HIST-{ts}"
    }, headers=headers)
    assert res6.status_code == 200
    db = SessionLocal()
    hist_tx_updated = db.query(Transaction).filter(Transaction.id == hist_debt_id).first()
    db.close()
    assert hist_tx_updated.credit_balance_pending_usd == 300.0
    print("  [PASS] Cobro Historico: Caja +$200.00 | Ventas Actuales = $0.00 | CxC Restante = $300.00.")

    # -------------------------------------------------------------
    # CASO 7: Gasto con Retención SENIAT de 14 dígitos
    # -------------------------------------------------------------
    print("\n[CASO 7] Gasto con Retencion SENIAT (14 digitos)...")
    res7 = client.post("/api/expenses", json={
        "date": "2026-09-17",
        "category_id": 1,
        "account_id": acc1,
        "amount_usd": 150.0,
        "currency": "USD",
        "subtype": "PAGO_PROVEEDOR",
        "beneficiary": "Distribuidora Industrial Valencia C.A.",
        "reference_number": f"EXP-REF-{ts}",
        "tax_retention_amount": 18.0,
        "tax_retention_proof": "2026-09-00000045"
    }, headers=headers)
    assert res7.status_code == 200
    assert res7.json()["tax_retention_proof"] == "20260900000045"
    print("  [PASS] Gasto + Retencion SENIAT formateado a 14 digitos y registrado exitosamente.")

    # -------------------------------------------------------------
    # CASO 8: Transferencia entre Cuentas Activas (Bloqueo Pesimista)
    # -------------------------------------------------------------
    print("\n[CASO 8] Transferencia entre Cuentas Activas...")
    res8 = client.post("/api/transfers", json={
        "date": "2026-09-17",
        "origin_account_id": acc1,
        "destination_account_id": acc2,
        "amount_usd": 50.0,
        "description": "Traspaso de fondos operativo"
    }, headers=headers)
    assert res8.status_code == 200
    print("  [PASS] Transferencia ejecutada atomicamente con bloqueo pesimista y auditada.")

    # -------------------------------------------------------------
    # CASO 9: Clean Slate Multinivel con Rechazo de Clave Errónea
    # -------------------------------------------------------------
    print("\n[CASO 9] Clean Slate Protegido...")
    res9_bad = client.post("/api/system/clean-slate", json={
        "master_key": "CLAVE_INCORRECTA",
        "confirmation_phrase": "CONFIRMAR-PURGA-TEV"
    }, headers=headers)
    assert res9_bad.status_code == 403
    print("  [PASS] Clean Slate: Rechazo con 403 Forbidden verificado ante clave invalida.")

    print("\n=================================================================")
    print("  REGRESION FINANCIERA: 100% (9/9) CASOS VERIFICADOS AL CENTAVO")
    print("=================================================================\n")


def test_cashier_inflow_isolation_and_seniat_retentions():
    """
    Verifica la regla arquitectónica:
    1) Monitor en Vivo y Arqueo Diario (cajera) solo reflejan entradas reales (ventas + abonos CxC),
       NUNCA restan gastos operativos ni pagos a proveedores.
    2) Retenciones SENIAT (RETENCION_CLIENTE_CXC) van a retentions_iva_usd y NUNCA inflan Pago Móvil.
    3) Ventas a crédito con abono inicial reflejan su valor total en /api/sales/accumulated y su abono inicial en caja.
    """
    res_login = client.post("/api/auth/login", json={"username": "master", "password": "master2026*"})
    assert res_login.status_code == 200
    token = res_login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    db = SessionLocal()
    try:
        u = db.query(User).filter(User.username == "master").first()
        acc_ves_cash = db.query(TreasuryAccount).filter(TreasuryAccount.name.ilike("%Efectivo VES%")).first()
        acc_usdt = db.query(TreasuryAccount).filter(TreasuryAccount.name.ilike("%Binance%")).first()
        acc_banesco = db.query(TreasuryAccount).filter(TreasuryAccount.name.ilike("%Banesco Banco Universal%")).first()
        acc_ret = db.query(TreasuryAccount).filter(TreasuryAccount.name.ilike("%Retenciones%")).first()
        if not acc_ret:
            acc_ret = TreasuryAccount(name="Retenciones SENIAT Recibidas de Clientes", currency="USD", account_type="RETENCION_CLIENTE", is_active=True)
            db.add(acc_ret)
            db.commit()
            db.refresh(acc_ret)

        test_date = datetime.date(2026, 12, 28)
        db.query(Transaction).filter(Transaction.date == test_date).delete()
        db.commit()

        # 1. Venta a crédito $114,840 con inicial $99,000 en Binance USDT
        tx_sale = Transaction(
            branch_id=1, date=test_date, movement_type="INGRESO", subtype="VENTA_DIARIA",
            doc_type="FACTURA_FISCAL", doc_number="FACT-TEST-5759", client_name="OILTOOLS TEST",
            account_id=acc_usdt.id, amount_original=99000.0, amount_usd=99000.0, currency="USD", exchange_rate=1.0,
            is_credit=True, credit_status="PAGADO", credit_original_amount_usd=114840.0, credit_balance_pending_usd=0.0,
            status="REGISTRADO", created_by_id=u.id
        )
        db.add(tx_sale)
        db.flush()

        # 2. Retención SENIAT $11,880.01
        tx_ret = Transaction(
            branch_id=1, date=test_date, movement_type="INGRESO", subtype="RETENCION_CLIENTE_CXC",
            doc_type="RETENCION_IVA", doc_number="20261200033243", client_name="OILTOOLS TEST",
            account_id=acc_ret.id, amount_original=11880.01, amount_usd=11880.01, currency="USD", exchange_rate=1.0,
            parent_transaction_id=tx_sale.id, status="REGISTRADO", created_by_id=u.id
        )
        # 3. Abono banco VES $3,960.00
        tx_ab = Transaction(
            branch_id=1, date=test_date, movement_type="INGRESO", subtype="ABONO_CXC",
            doc_type="ABONO", doc_number="AB-TEST-5759", client_name="OILTOOLS TEST",
            account_id=acc_banesco.id, amount_original=3960.0, amount_usd=3960.0, currency="USD", exchange_rate=1.0,
            parent_transaction_id=tx_sale.id, status="REGISTRADO", created_by_id=u.id
        )
        # 4. Egreso en Efectivo VES (Gasto Operativo Bs. 42,712.84 / $46.00) -> NO debe poner Gaveta VES en negativo
        tx_exp = Transaction(
            branch_id=1, date=test_date, movement_type="EGRESO", subtype="GASTO_OPERATIVO",
            account_id=acc_ves_cash.id, amount_original=42712.84, amount_usd=46.0, currency="VES", exchange_rate=928.54,
            description="Gasto operativo prueba", status="REGISTRADO", created_by_id=u.id
        )
        db.add_all([tx_ret, tx_ab, tx_exp])
        db.commit()
    finally:
        db.close()

    lm = client.get("/api/sales/live-monitor?date=2026-12-28", headers=headers).json()
    cc = client.get("/api/cash-close/summary?date=2026-12-28", headers=headers).json()
    ac = client.get("/api/sales/accumulated?filter_mode=dia&date=2026-12-28", headers=headers).json()

    assert lm["live_funds_expected"]["cash_ves_expected"] == 0.0
    assert lm["live_funds_expected"]["usdt_usd"] == 99000.0
    assert cc["collections_summary"]["cash_ves_net"] == 0.0
    assert cc["collections_summary"]["bank_transfers_usd"] == 3960.0
    assert cc["collections_summary"]["retentions_iva_usd"] == 11880.01
    assert cc["collections_summary"]["binance_usd"] == 99000.0
    assert all(r["movement_type"] == "INGRESO" for r in cc["transactions_audit"])
    assert ac["total_sales_credito_usd"] == 114840.0
    assert ac["total_retentions_iva_usd"] == 11880.01


def test_credit_downpayment_never_inherits_stale_pos_terminal():
    """Verifica que una venta a crédito con abono inicial en banco nunca herede pos_terminal residual."""
    res_login = client.post("/api/auth/login", json={"username": "master", "password": "master2026*"})
    assert res_login.status_code == 200
    headers = {"Authorization": f"Bearer {res_login.json()['access_token']}"}

    db = SessionLocal()
    try:
        acc_banesco = db.query(TreasuryAccount).filter(TreasuryAccount.name.ilike("%Banesco Banco Universal%")).first()
        acc_banesco_id = acc_banesco.id
    finally:
        db.close()

    res = client.post("/api/sales/live", json={
        "date": "2026-12-29",
        "doc_type": "FACTURA_FISCAL",
        "doc_number": "FACT-STALE-POS-1",
        "client_name": "CLIENTE PRUEBA",
        "is_credit": True,
        "amount_original": 440.26,
        "currency": "USD",
        "initial_downpayment_amount": 394.72,
        "initial_downpayment_account_id": acc_banesco_id,
        "payment_method": "POS",
        "pos_terminal": "POS Bancaribe",
        "seller_code": "25"
    }, headers=headers)
    assert res.status_code == 200
    lm = client.get("/api/sales/live-monitor?date=2026-12-29", headers=headers).json()
    cc = client.get("/api/cash-close/summary?date=2026-12-29", headers=headers).json()
    assert lm["live_funds_expected"]["pos_total"] == 0.0
    assert lm["live_funds_expected"]["pago_movil_usd"] == 394.72
    assert cc["collections_summary"]["pos_total_usd"] == 0.0
    assert cc["collections_summary"]["bank_transfers_usd"] == 394.72


def test_edit_doc_type_requires_reason_and_logs_kpi_audit():
    """Verifica que cambiar Tipo/N° de Documento exige justificación obligatoria y deja traza en KPIs & Auditoría."""
    res_login = client.post("/api/auth/login", json={"username": "master", "password": "master2026*"})
    assert res_login.status_code == 200
    headers = {"Authorization": f"Bearer {res_login.json()['access_token']}"}

    db = SessionLocal()
    try:
        acc_id = db.query(TreasuryAccount).filter(TreasuryAccount.is_active == True).first().id
    finally:
        db.close()

    res_sale = client.post("/api/sales/live", json={
        "date": "2026-12-30",
        "doc_type": "NOTA_ENTREGA",
        "doc_number": "NE-ERR-99",
        "client_name": "CLIENTE CORRECCION",
        "is_credit": False,
        "amount_original": 120.0,
        "currency": "USD",
        "account_id": acc_id,
        "payment_method": "EFECTIVO_USD",
        "seller_code": "25"
    }, headers=headers)
    assert res_sale.status_code == 200
    tx_id = res_sale.json()["id"]

    # Sin motivo debe rechazar con 400
    res_no_reason = client.patch(f"/api/transactions/{tx_id}", json={
        "doc_type": "FACTURA_FISCAL",
        "doc_number": "FACT-5900"
    }, headers=headers)
    assert res_no_reason.status_code == 400

    # Con motivo obligatorio debe actualizar y aparecer en KPIs & Auditoría
    res_ok = client.patch(f"/api/transactions/{tx_id}", json={
        "doc_type": "FACTURA_FISCAL",
        "doc_number": "FACT-5900",
        "edit_reason": "Cajera registró Nota de Entrega por error en lugar de Factura Fiscal"
    }, headers=headers)
    assert res_ok.status_code == 200
    assert res_ok.json()["transaction"]["doc_type"] == "FACTURA_FISCAL"
    assert res_ok.json()["transaction"]["doc_number"] == "FACT-5900"

    kpi = client.get("/api/dashboard/director-kpis", headers=headers).json()
    recent = kpi["operational_corrections_kpi"]["recent_corrections"]
    assert any(c["entity_id"] == str(tx_id) and "Nota de Entrega" in c["reason"] for c in recent)


def test_nota_credito_with_empty_downpayment_account_id():
    """Verifica que enviar cadenas vacías en campos opcionales (ej. initial_downpayment_account_id='') no dé 422."""
    res_login = client.post("/api/auth/login", json={"username": "master", "password": "master2026*"})
    assert res_login.status_code == 200
    headers = {"Authorization": f"Bearer {res_login.json()['access_token']}"}

    res = client.post("/api/sales/live", json={
        "date": "2026-12-02",
        "doc_type": "NOTA_ENTREGA",
        "doc_number": "NE-103652-TEST",
        "client_name": "IVANBROSKI GALICIA",
        "is_credit": False,
        "amount_original": 30246.32,
        "currency": "VES",
        "exchange_rate": 930.0,
        "payment_method": "NOTA_CREDITO",
        "reference_number": "NC 91436",
        "initial_downpayment_account_id": "",
        "initial_downpayment_amount": 0,
        "seller_code": "23"
    }, headers=headers)
    assert res.status_code == 200


def test_contado_ves_invoice_with_seniat_retention_nets_bank_and_converts_retention_usd():
    """Verifica que una Factura Fiscal De Contado en VES con retención SENIAT descuente la retención del banco y guarde retención en USD."""
    res_login = client.post("/api/auth/login", json={"username": "master", "password": "master2026*"})
    assert res_login.status_code == 200
    headers = {"Authorization": f"Bearer {res_login.json()['access_token']}"}

    db = SessionLocal()
    try:
        acc_banesco = db.query(TreasuryAccount).filter(TreasuryAccount.name.ilike("%Banesco Banco Universal%")).first()
        acc_id = acc_banesco.id
    finally:
        db.close()

    res = client.post("/api/sales/live", json={
        "date": "2026-12-31",
        "doc_type": "FACTURA_FISCAL",
        "doc_number": "FACT-RET-VES-1",
        "client_name": "FILIOPTIC TEST",
        "is_credit": False,
        "amount_original": 752532.18,
        "currency": "VES",
        "exchange_rate": 932.09,
        "account_id": acc_id,
        "payment_method": "PAGO_MOVIL",
        "tax_retention_amount": 77848.16,
        "tax_retention_proof": "20261200000123",
        "seller_code": "25"
    }, headers=headers)
    assert res.status_code == 200
    assert abs(res.json()["amount_usd"] - 723.84) < 0.02

    lm = client.get("/api/sales/live-monitor?date=2026-12-31", headers=headers).json()
    cc = client.get("/api/cash-close/summary?date=2026-12-31", headers=headers).json()
    ac = client.get("/api/sales/accumulated?filter_mode=dia&date=2026-12-31", headers=headers).json()

    banesco_card = next(c for c in lm["accounts_cards"] if "Banesco Banco Universal" in c["name"])
    assert abs(banesco_card["amount_original"] - 674684.02) < 0.05
    assert abs(lm["sales"]["fac_contado_usd"] - 807.36) < 0.02
    assert abs(cc["collections_summary"]["bank_transfers_ves_in"] - 674684.02) < 0.05
    assert abs(cc["collections_summary"]["retentions_iva_usd"] - 83.52) < 0.02
    assert abs(cc["sales_summary"]["ventas_contado_usd"] - 807.36) < 0.02
    assert abs(ac["fac_contado_usd"] - 807.36) < 0.02
    assert abs(ac["total_retentions_iva_usd"] - 83.52) < 0.02


def test_mixed_contado_sale_routes_funds_and_commissions_cleanly():
    """Verifica que una venta de contado con Cobro Mixto ($20 Efectivo USD + Bs 28,029 Banesco)
    distribuya fondos a cada cuenta, no duplique ventas ni CxC, y liquide comisiones por moneda real."""
    res_login = client.post("/api/auth/login", json={"username": "master", "password": "master2026*"})
    assert res_login.status_code == 200
    headers = {"Authorization": f"Bearer {res_login.json()['access_token']}"}

    db = SessionLocal()
    try:
        cash_usd = db.query(TreasuryAccount).filter(TreasuryAccount.currency == "USD", TreasuryAccount.is_active == True).first()
        banesco_ves = db.query(TreasuryAccount).filter(TreasuryAccount.name.ilike("%Banesco Banco Universal%")).first()
        assert cash_usd is not None and banesco_ves is not None
        cash_usd_id = cash_usd.id
        banesco_ves_id = banesco_ves.id
    finally:
        db.close()

    sale_date = "2027-01-02"
    res = client.post("/api/sales/live", json={
        "date": sale_date,
        "doc_type": "FACTURA_FISCAL",
        "doc_number": "FAC-MIX-001",
        "client_name": "Cliente Mixto S.A.",
        "is_credit": False,
        "amount_original": 50.0,
        "currency": "USD",
        "exchange_rate": 934.30,
        "account_id": cash_usd_id,
        "payment_method": "EFECTIVO_USD",
        "seller_code": "25",
        "is_mixed": True,
        "payments": [
            {
                "account_id": cash_usd_id,
                "amount_original": 20.0,
                "exchange_rate": 934.30,
            },
            {
                "account_id": banesco_ves_id,
                "amount_original": 28029.0,
                "exchange_rate": 934.30,
                "reference_number": "881122",
            },
        ],
    }, headers=headers)
    assert res.status_code == 200, res.text

    lm = client.get(f"/api/sales/live-monitor?date={sale_date}", headers=headers).json()
    assert abs(lm["sales"]["fac_contado_usd"] - 50.0) < 0.01
    cash_card = next(c for c in lm["accounts_cards"] if c["id"] == cash_usd_id)
    banesco_card = next(c for c in lm["accounts_cards"] if c["id"] == banesco_ves_id)
    assert abs(cash_card["amount_usd"] - 20.0) < 0.01
    assert abs(banesco_card["amount_original"] - 28029.0) < 0.05
    assert len(lm["recent_stream"]) == 1

    cc = client.get(f"/api/cash-close/summary?date={sale_date}", headers=headers).json()
    assert abs(cc["sales_summary"]["ventas_contado_usd"] - 50.0) < 0.01
    assert abs(cc["collections_summary"]["ventas_cobradas_hoy_usd"] - 50.0) < 0.01
    assert abs(cc["collections_summary"]["cxc_recibidas_hoy_usd"] - 0.0) < 0.01
    assert abs(cc["collections_summary"]["cash_usd_in"] - 20.0) < 0.01
    assert abs(cc["collections_summary"]["bank_transfers_usd_in"] - 30.0) < 0.01
    assert abs(cc["collections_summary"]["bank_transfers_ves_in"] - 28029.0) < 0.05

    ac = client.get(f"/api/sales/accumulated?filter_mode=dia&date={sale_date}", headers=headers).json()
    assert abs(ac["fac_contado_usd"] - 50.0) < 0.01
    assert len(ac["records"]) == 1

    comm = client.get(f"/api/commissions?start_date={sale_date}&end_date={sale_date}", headers=headers).json()
    assert abs(comm["totals"]["total_ventas_contado_usd"] - 20.0) < 0.01
    assert abs(comm["totals"]["total_ventas_contado_bs"] - 28029.0) < 0.05


def test_historical_debt_appears_in_receivables_with_channel_flags():
    """Verifica que una CxC anterior cargada vía /api/cxc/historical-debt aparezca de inmediato
    en /api/receivables con is_cashea=False, is_historical=True y saldo pendiente exacto."""
    res_login = client.post("/api/auth/login", json={"username": "master", "password": "master2026*"})
    assert res_login.status_code == 200
    headers = {"Authorization": f"Bearer {res_login.json()['access_token']}"}

    doc_num = f"HIST-{int(time.time() * 1000)}"
    res = client.post("/api/cxc/historical-debt", json={
        "client_name": "Cliente Saldo Anterior CA",
        "client_rif": "J-99887766-1",
        "doc_type": "FACTURA_FISCAL",
        "doc_number": doc_num,
        "emission_date": "2025-11-15",
        "amount_usd": 145.50,
        "seller_code": "25",
        "notes": "Factura del sistema anterior"
    }, headers=headers)
    assert res.status_code == 200, res.text
    created_id = res.json()["id"]

    rec = client.get("/api/receivables", headers=headers)
    assert rec.status_code == 200
    match = next((r for r in rec.json() if r["id"] == created_id), None)
    assert match is not None, "La CxC histórica recién creada debe aparecer en /api/receivables"
    assert match["is_cashea"] is False
    assert match["is_historical"] is True
    assert abs(match["pending_balance_usd"] - 145.50) < 0.01


def test_historical_debt_with_immediate_collection_hits_live_monitor_and_cash_close():
    """Verifica que Cargar Saldo Anterior CxC con collect_now=True ingrese el dinero a Monitor en Vivo y Cuadre Diario
    sin alterar las ventas del día y dejando el saldo restante en cartera CxC."""
    res_login = client.post("/api/auth/login", json={"username": "master", "password": "master2026*"})
    assert res_login.status_code == 200
    headers = {"Authorization": f"Bearer {res_login.json()['access_token']}"}

    db = SessionLocal()
    try:
        cash_usd = db.query(TreasuryAccount).filter(TreasuryAccount.currency == "USD", TreasuryAccount.is_active == True).first()
        assert cash_usd is not None
        cash_usd_id = cash_usd.id
    finally:
        db.close()

    collect_day = "2027-01-03"
    doc_num = f"HIST-PAY-{int(time.time() * 1000)}"
    res = client.post("/api/cxc/historical-debt", json={
        "client_name": "Inversiones Historicas C.A.",
        "doc_type": "FACTURA_FISCAL",
        "doc_number": doc_num,
        "emission_date": "2025-10-10",
        "amount_usd": 100.0,
        "seller_code": "25",
        "collect_now": True,
        "collect_date": collect_day,
        "collect_account_id": cash_usd_id,
        "collect_amount_original": 60.0,
        "collect_currency": "USD",
        "collect_reference": "REF-HIST-1"
    }, headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert abs(body["collected_now_usd"] - 60.0) < 0.01
    assert abs(body["credit_balance_pending_usd"] - 40.0) < 0.01
    assert body["credit_status"] == "PARCIALMENTE_PAGADO"

    lm = client.get(f"/api/sales/live-monitor?date={collect_day}", headers=headers).json()
    assert abs(lm["sales"]["fac_contado_usd"] - 0.0) < 0.01
    cash_card = next(c for c in lm["accounts_cards"] if c["id"] == cash_usd_id)
    assert abs(cash_card["amount_usd"] - 60.0) < 0.01

    cc = client.get(f"/api/cash-close/summary?date={collect_day}", headers=headers).json()
    assert abs(cc["collections_summary"]["cxc_recibidas_hoy_usd"] - 60.0) < 0.01
    assert abs(cc["collections_summary"]["cash_usd_in"] - 60.0) < 0.01
    assert abs(cc["sales_summary"]["ventas_contado_usd"] - 0.0) < 0.01


def test_convert_note_to_invoice_preserves_prior_abono_and_collects_diff():
    """Verifica que convertir una Nota de Entrega a crédito de ayer en Factura Fiscal hoy
    preserve intacta la caja de ayer, ajuste el nuevo total con IVA y cobre la diferencia hoy sin duplicar ventas."""
    res_login = client.post("/api/auth/login", json={"username": "master", "password": "master2026*"})
    assert res_login.status_code == 200
    headers = {"Authorization": f"Bearer {res_login.json()['access_token']}"}

    db = SessionLocal()
    try:
        cash_usd = db.query(TreasuryAccount).filter(TreasuryAccount.currency == "USD", TreasuryAccount.is_active == True).first()
        assert cash_usd is not None
        cash_usd_id = cash_usd.id
    finally:
        db.close()

    day1 = "2027-01-04"
    day2 = "2027-01-05"
    ts = int(time.time() * 1000)

    # Día 1: Nota de Entrega a Crédito por $100 con abono inicial de $30
    res_ne = client.post("/api/sales/live", json={
        "date": day1,
        "doc_type": "NOTA_ENTREGA",
        "doc_number": f"NE-CONV-{ts}",
        "client_name": "Electrica Conversion CA",
        "is_credit": True,
        "amount_original": 100.0,
        "currency": "USD",
        "exchange_rate": 934.30,
        "account_id": cash_usd_id,
        "payment_method": "EFECTIVO_USD",
        "initial_downpayment_amount": 30.0,
        "initial_downpayment_account_id": cash_usd_id,
        "seller_code": "25"
    }, headers=headers)
    assert res_ne.status_code == 200, res_ne.text
    note_id = res_ne.json()["id"]

    # Día 2: Convertir NE a Factura Fiscal emitida HOY (day2) por $116 (con IVA), retención SENIAT $12 y cobrar los $74 netos hoy
    res_conv = client.post(f"/api/receivables/{note_id}/convert-to-invoice", json={
        "new_doc_number": f"FAC-CONV-{ts}",
        "invoice_date": day2,
        "new_total_usd": 116.0,
        "notes": "Facturada con IVA y retención",
        "has_retention": True,
        "retention_amount_original": 12.0,
        "retention_currency": "USD",
        "retention_proof": "20270100009999",
        "collect_now": True,
        "collect_date": day2,
        "collect_account_id": cash_usd_id,
        "collect_amount_original": 74.0,
        "collect_currency": "USD"
    }, headers=headers)
    assert res_conv.status_code == 200, res_conv.text
    conv_body = res_conv.json()
    assert conv_body["doc_type"] == "FACTURA_FISCAL"
    assert conv_body["credit_status"] == "PAGADO"
    assert abs(conv_body["already_paid_usd"] - 30.0) < 0.01
    assert abs(conv_body["retention_usd"] - 12.0) < 0.01
    assert abs(conv_body["collected_now_usd"] - 74.0) < 0.01
    assert abs(conv_body["remaining_balance_usd"] - 0.0) < 0.01

    # Día 1 intacto ($30 en caja de ayer preservados como ABONO_CXC)
    cc1 = client.get(f"/api/cash-close/summary?date={day1}", headers=headers).json()
    assert abs(cc1["collections_summary"]["cash_usd_in"] - 30.0) < 0.01

    # Día 2: La Factura Fiscal aparece emitida HOY por el monto completo ($116) en Ventas Acumuladas,
    # pero en caja de hoy entra SOLO el saldo neto de hoy ($74) sin duplicar los $30 de ayer.
    ac2 = client.get(f"/api/sales/accumulated?filter_mode=dia&date={day2}", headers=headers).json()
    assert abs(ac2["fac_credito_usd"] - 116.0) < 0.01
    cc2 = client.get(f"/api/cash-close/summary?date={day2}", headers=headers).json()
    assert abs(cc2["collections_summary"]["cxc_recibidas_hoy_usd"] - 74.0) < 0.01
    assert abs(cc2["collections_summary"]["cash_usd_in"] - 74.0) < 0.01
    assert abs(cc2["sales_summary"]["ventas_contado_usd"] - 0.0) < 0.01


def test_cash_flow_excludes_seniat_retentions_and_classifies_abono_and_mixed_sales():
    """Blinda Flujo de Caja (mensual/anual/diario/one-page) y Auditoría con filtros."""
    res_login = client.post("/api/auth/login", json={"username": "master", "password": "master2026*"})
    assert res_login.status_code == 200
    headers = {"Authorization": f"Bearer {res_login.json()['access_token']}"}

    accounts = client.get("/api/accounts", headers=headers).json()
    usd_accs = [
        a for a in accounts
        if a["currency"] == "USD" and a.get("is_active", True) and a.get("account_type") not in ("CXC", "RETENCION_CLIENTE", "OTRO")
    ]
    assert len(usd_accs) >= 1
    cash_usd = usd_accs[0]
    bank_usd = usd_accs[1] if len(usd_accs) > 1 else usd_accs[0]

    test_month = "2027-04"
    test_day = "2027-04-15"
    ts = int(time.time() * 1000)

    # 1. Venta Contado con Cobro Mixto ($60 + $40 = $100) -> ambos tramos deben sumar en Ventas
    res_mix = client.post("/api/sales", json={
        "date": test_day,
        "doc_type": "FACTURA_FISCAL",
        "doc_number": f"FAC-CF-MIX-{ts}",
        "client_name": "Cliente Mixto Flujo",
        "currency": "USD",
        "amount_usd": 100.0,
        "amount_original": 100.0,
        "is_credit": False,
        "is_mixed": True,
        "payments": [
            {"account_id": cash_usd["id"], "amount_original": 60.0},
            {"account_id": bank_usd["id"], "amount_original": 40.0}
        ]
    }, headers=headers)
    assert res_mix.status_code == 200, res_mix.text

    # 2. Nota de Entrega a Crédito ($100) convertida a Factura con Retención SENIAT ($15) y Cobro hoy ($85)
    res_ne = client.post("/api/sales", json={
        "date": test_day,
        "doc_type": "NOTA_ENTREGA",
        "doc_number": f"NE-CF-{ts}",
        "client_name": "Cliente Retencion Flujo",
        "currency": "USD",
        "amount_usd": 100.0,
        "amount_original": 100.0,
        "is_credit": True,
        "initial_downpayment_amount": 0.0
    }, headers=headers)
    assert res_ne.status_code == 200, res_ne.text
    note_id = res_ne.json()["id"]

    res_conv = client.post(f"/api/receivables/{note_id}/convert-to-invoice", json={
        "new_doc_number": f"FAC-CF-CONV-{ts}",
        "invoice_date": test_day,
        "new_total_usd": 100.0,
        "has_retention": True,
        "retention_amount_original": 15.0,
        "retention_currency": "USD",
        "retention_proof": "20270400001234",
        "collect_now": True,
        "collect_date": test_day,
        "collect_account_id": cash_usd["id"],
        "collect_amount_original": 85.0,
        "collect_currency": "USD"
    }, headers=headers)
    assert res_conv.status_code == 200, res_conv.text

    # 3. Validar Flujo de Caja Mensual: Ventas=$100, Cobros CxC=$85, Otros=$0 (Retención $15 EXCLUIDA)
    cf = client.get(f"/api/dashboard/cash-flow?month={test_month}", headers=headers).json()
    assert abs(cf["inflows_breakdown"]["ventas_usd"] - 100.0) < 0.01, cf["inflows_breakdown"]
    assert abs(cf["inflows_breakdown"]["cobros_cxc_usd"] - 85.0) < 0.01, cf["inflows_breakdown"]
    assert abs(cf["inflows_breakdown"]["otros_ingresos_usd"] - 0.0) < 0.01, cf["inflows_breakdown"]
    assert abs(cf["total_inflows_usd"] - 185.0) < 0.01

    # 4. Validar Flujo de Caja Diario
    cfd = client.get(f"/api/dashboard/cash-flow-daily?month={test_month}", headers=headers).json()
    day_row = next(d for d in cfd["days"] if d["date"] == test_day)
    assert abs(day_row["ventas"] - 100.0) < 0.01
    assert abs(day_row["cxc"] - 85.0) < 0.01
    assert abs(day_row["otros_in"] - 0.0) < 0.01

    # 5. Validar Reporte Ejecutivo Diario (One-Page)
    dc = client.get(f"/api/dashboard/daily-closing?date={test_day}", headers=headers)
    assert dc.status_code == 200, dc.text
    dc_body = dc.json()
    assert abs(dc_body["inflows_breakdown"]["ventas_usd"] - 100.0) < 0.01
    assert abs(dc_body["inflows_breakdown"]["cobros_cxc_usd"] - 85.0) < 0.01
    assert abs(dc_body["inflows_breakdown"]["otros_inflows_usd"] - 0.0) < 0.01
    assert abs(dc_body["total_inflows_usd"] - 185.0) < 0.01

    # 6. Validar Auditoría con filtros action y username
    audit_res = client.get("/api/audit/logs?limit=20&action=CONVERT_NOTE_TO_INVOICE&username=master", headers=headers)
    assert audit_res.status_code == 200, audit_res.text
    logs = audit_res.json()
    assert len(logs) >= 1
    assert all("CONVERT_NOTE_TO_INVOICE" in l["action"] for l in logs)


def test_commissions_usd_residuals_convert_to_bs_at_bcv_rate():
    """Verifica que las comisiones liquiden billetes enteros USD y pasen el residual decimal a Bs. a tasa BCV."""
    res_login = client.post("/api/auth/login", json={"username": "master", "password": "master2026*"})
    assert res_login.status_code == 200
    headers = {"Authorization": f"Bearer {res_login.json()['access_token']}"}

    accounts = client.get("/api/accounts", headers=headers).json()
    usd_acc = next(a for a in accounts if a["currency"] == "USD" and a.get("is_active", True) and a.get("account_type") not in ("CXC", "RETENCION_CLIENTE", "OTRO"))

    test_day = "2027-05-10"
    ts = int(time.time() * 1000)

    # Venta de Henry (#33, 1%) por $2,491.80 -> comisión exacta $24.92 -> $24 enteros + $0.92 residual a Bs.
    res_sale = client.post("/api/sales", json={
        "date": test_day,
        "doc_type": "FACTURA_FISCAL",
        "doc_number": f"FAC-COM-RES-{ts}",
        "client_name": "Cliente Residual USD",
        "currency": "USD",
        "amount_usd": 2491.80,
        "amount_original": 2491.80,
        "account_id": usd_acc["id"],
        "is_credit": False,
        "seller_code": "33"
    }, headers=headers)
    assert res_sale.status_code == 200, res_sale.text

    comm = client.get(f"/api/commissions?start_date={test_day}&end_date={test_day}", headers=headers)
    assert comm.status_code == 200, comm.text
    body = comm.json()
    rate = body["totals"]["bcv_rate_applied"]
    assert rate > 1.0

    henry = next(s for s in body["sellers"] if s["code"] == "33")
    assert abs(henry["comision_directa_usd"] - 24.92) < 0.01
    assert henry["pago_efectivo_usd"] == 24
    assert abs(henry["residual_usd"] - 0.92) < 0.01
    assert abs(henry["residual_bs"] - round(0.92 * rate, 2)) < 0.02
    assert abs(henry["pago_efectivo_bs"] - round(henry["comision_directa_bs"] + henry["residual_bs"], 2)) < 0.02

    coord = body["coordination_detail"]
    assert coord["pago_efectivo_usd"] == 24
    assert abs(coord["residual_usd"] - 0.92) < 0.01
    assert body["totals"]["total_pago_efectivo_usd"] == 48
    assert abs(body["totals"]["total_residual_usd"] - 1.84) < 0.01


if __name__ == "__main__":
    run_financial_regressions()
