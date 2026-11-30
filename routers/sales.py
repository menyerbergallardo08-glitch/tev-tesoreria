import datetime
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from database import get_db
from models import Transaction, User
from core.security import get_current_user, require_roles
from schemas.sales import SaleCreate, SaleVoidRequest
from services.sales_service import create_sale_transaction
from core.audit import record_audit

router = APIRouter(prefix="/api/sales", tags=["Ventas y Caja"])

@router.post("")
def create_sale(
    data: SaleCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    ip = request.client.host if request.client else ""
    tx = create_sale_transaction(db, current_user, data, ip)
    return {
        "id": tx.id,
        "date": str(tx.date),
        "doc_type": tx.doc_type,
        "doc_number": tx.doc_number,
        "client_name": tx.client_name,
        "amount_usd": tx.amount_usd,
        "is_credit": tx.is_credit,
        "credit_status": tx.credit_status,
        "credit_balance_pending_usd": tx.credit_balance_pending_usd,
        "seller_code": tx.seller_code,
        "seller_name": tx.seller_name,
        "status": tx.status
    }

@router.post("/void")
def void_sale(
    data: SaleVoidRequest,
    request: Request,
    current_user: User = Depends(require_roles(["administradora", "directivo"])),
    db: Session = Depends(get_db)
):
    tx = db.query(Transaction).filter(Transaction.id == data.transaction_id).with_for_update().first()
    if not tx:
        raise HTTPException(status_code=404, detail="Venta no encontrada.")
    if tx.status == 'ANULADO':
        raise HTTPException(status_code=400, detail="Esta venta ya fue anulada previamente.")

    tx.status = 'ANULADO'
    tx.description = f"[ANULADO por {current_user.username}: {data.reason}] {tx.description or ''}".strip()
    
    ip = request.client.host if request.client else ""
    record_audit(db, current_user, 'VOID_SALE', 'Transaction', str(tx.id), {'reason': data.reason}, ip)
    db.commit()
    return {"message": f"Transacción #{tx.id} anulada exitosamente."}

@router.get("/summary-today")
def get_sales_summary_today(
    date: str = Query(default=str(datetime.date.today())),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    target_date = datetime.datetime.strptime(date, "%Y-%m-%d").date()
    sales = db.query(Transaction).filter(
        Transaction.date == target_date,
        Transaction.movement_type == 'INGRESO',
        Transaction.subtype.in_(['VENTA_DIARIA', 'ABONO_CXC']),
        Transaction.status != 'ANULADO'
    ).all()

    total_cash_usd = sum(s.amount_usd for s in sales if s.account and s.account.currency == 'USD' and s.account.account_type == 'EFECTIVO')
    total_cash_ves_usd = sum(s.amount_usd for s in sales if s.account and s.account.currency == 'VES' and s.account.account_type == 'EFECTIVO')
    total_pos_usd = sum(s.amount_usd for s in sales if s.pos_terminal or (s.account and s.account.account_type == 'BANCO' and 'Punto' in (s.description or '')))
    total_collected = sum(s.amount_usd for s in sales)
    
    return {
        "date": str(target_date),
        "total_sales_count": len(sales),
        "total_collected_usd": round(total_collected, 2),
        "cash_usd": round(total_cash_usd, 2),
        "cash_ves_usd": round(total_cash_ves_usd, 2),
        "pos_usd": round(total_pos_usd, 2)
    }

@router.post("/live")
def create_live_sale(
    data: SaleCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    ip = request.client.host if request.client else ""
    tx = create_sale_transaction(db, current_user, data, ip)
    return {
        "success": True,
        "message": f"Venta {tx.doc_type} #{tx.doc_number or tx.id} registrada exitosamente.",
        "id": tx.id,
        "date": str(tx.date),
        "doc_type": tx.doc_type,
        "doc_number": tx.doc_number,
        "client_name": tx.client_name,
        "amount_usd": tx.amount_usd,
        "is_credit": tx.is_credit,
        "credit_status": tx.credit_status,
        "credit_balance_pending_usd": tx.credit_balance_pending_usd,
        "seller_code": tx.seller_code,
        "seller_name": tx.seller_name,
        "status": tx.status
    }

@router.get("/live-monitor")
def get_live_monitor(
    date: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    from models.system import SystemSetting
    from models import TreasuryAccount
    target_date = datetime.datetime.strptime(date, "%Y-%m-%d").date() if date else datetime.date.today()
    txs = db.query(Transaction).filter(
        Transaction.date == target_date,
        Transaction.status != "ANULADO"
    ).order_by(Transaction.id.desc()).all()

    bcv_setting = db.query(SystemSetting).filter(SystemSetting.key.in_(['tasa_bcv', 'bcv_rate'])).order_by(SystemSetting.id.desc()).first()
    active_bcv = float(bcv_setting.value) if (bcv_setting and bcv_setting.value and float(bcv_setting.value) > 100) else 881.0664

    # Cargar todas las cuentas de fondos activas (Cajas, Bancos, Billeteras, POS)
    fund_accounts = db.query(TreasuryAccount).filter(
        TreasuryAccount.is_active == True,
        ~TreasuryAccount.account_type.in_(['CXC', 'RETENCION_CLIENTE', 'OTRO']),
        ~TreasuryAccount.name.ilike('%CxC%'),
        ~TreasuryAccount.name.ilike('%Retenciones%'),
        ~TreasuryAccount.name.ilike('%Saldo a Favor%'),
        ~TreasuryAccount.name.ilike('%Cuenta Test%')
    ).order_by(TreasuryAccount.id.asc()).all()
    account_funds = {a.id: {"usd": 0.0, "orig": 0.0} for a in fund_accounts}

    fac_contado_usd = 0.0
    fac_credito_usd = 0.0
    not_contado_usd = 0.0
    not_credito_usd = 0.0
    abonos_today_usd = 0.0
    returns_today_usd = 0.0
    expenses_today_usd = 0.0

    cash_usd_expected = 0.0
    cash_ves_expected = 0.0
    pos_banesco = 0.0
    pos_bancaribe = 0.0
    pos_bdv = 0.0
    pos_bnc = 0.0
    pago_movil_usd = 0.0
    cashea_usd = 0.0
    zelle_usd = 0.0
    usdt_usd = 0.0

    recent_stream = []

    for t in txs:
        acc = t.account
        acc_name = acc.name.upper() if acc else ""

        if t.movement_type == "INGRESO":
            sale_value = t.credit_original_amount_usd if (t.is_credit and t.credit_original_amount_usd and t.credit_original_amount_usd > 0) else t.amount_usd

            if t.doc_type == "NOTA_ENTREGA":
                if t.is_credit:
                    not_credito_usd += sale_value
                else:
                    not_contado_usd += sale_value
            elif t.doc_type == "FACTURA_FISCAL" or t.subtype == "VENTA_DIARIA":
                if t.is_credit:
                    fac_credito_usd += sale_value
                else:
                    fac_contado_usd += sale_value
            elif t.subtype in ["ABONO_CXC", "COBRO_CXC"]:
                abonos_today_usd += t.amount_usd

            # Fondos físicos / bancarios efectivamente ingresados en caja hoy
            if not t.is_credit:
                cash_in_usd = t.amount_usd
                if acc and (acc.currency or "").upper() == "VES" and (t.exchange_rate or 0) <= 1.0 and abs((t.amount_original or 0) - (t.amount_usd or 0)) < 0.05:
                    cash_in_orig = round(cash_in_usd * active_bcv, 2)
                else:
                    cash_in_orig = t.amount_original
            else:
                # En venta a crédito, a caja solo entra el abono inicial real registrado (t.amount_usd),
                # NUNCA (sale_value - credit_balance_pending_usd) porque los abonos posteriores modifican el pendiente
                # y ya se contabilizan en sus propios registros ABONO_CXC.
                is_cxc_virtual = (acc is not None and ((acc.account_type or "").upper() == "CXC" or "CXC" in acc_name))
                downpayment_usd = 0.0 if is_cxc_virtual else float(t.amount_usd or 0.0)
                cash_in_usd = downpayment_usd
                if acc and (acc.currency or "").upper() == "VES" and (t.exchange_rate or 0) <= 1.0 and abs((t.amount_original or 0) - downpayment_usd) < 0.05:
                    cash_in_orig = round(downpayment_usd * active_bcv, 2)
                else:
                    cash_in_orig = round(downpayment_usd * (t.exchange_rate or active_bcv), 2) if t.currency == "VES" else downpayment_usd

            if cash_in_usd > 0:
                if "EFECTIVO USD" in acc_name:
                    cash_usd_expected += cash_in_orig if t.currency == "USD" else cash_in_usd
                elif "EFECTIVO VES" in acc_name:
                    cash_ves_expected += cash_in_orig if t.currency == "VES" else round(cash_in_usd * active_bcv, 2)
                elif "CASHEA" in acc_name:
                    cashea_usd += cash_in_usd
                elif "ZELLE" in acc_name or "PANAMÁ" in acc_name or "PANAMA" in acc_name:
                    zelle_usd += cash_in_usd
                elif "USDT" in acc_name or "BINANCE" in acc_name or t.currency == "USDT":
                    usdt_usd += cash_in_usd
                elif t.pos_terminal:
                    p = t.pos_terminal.upper()
                    if "BANESCO" in p:
                        pos_banesco += cash_in_usd
                    elif "BANCARIBE" in p:
                        pos_bancaribe += cash_in_usd
                    elif "VENEZUELA" in p or "BDV" in p:
                        pos_bdv += cash_in_usd
                    elif "BNC" in p:
                        pos_bnc += cash_in_usd
                    else:
                        pos_banesco += cash_in_usd
                elif "BANCO" in acc_name:
                    pago_movil_usd += cash_in_usd

                # Vincular dinámicamente al desglose de cuentas activas
                target_a_id = None
                if t.account_id and t.account_id in account_funds:
                    target_a_id = t.account_id
                elif t.pos_terminal:
                    p = t.pos_terminal.upper()
                    for a in fund_accounts:
                        if "POS" in a.name.upper() and any(k in p and k in a.name.upper() for k in ["BANESCO", "BANCARIBE", "VENEZUELA", "BDV", "BNC"]):
                            target_a_id = a.id
                            break
                elif "BINANCE" in acc_name or t.currency == "USDT" or "USDT" in acc_name:
                    for a in fund_accounts:
                        if "BINANCE" in a.name.upper() or a.currency == "USDT":
                            target_a_id = a.id
                            break
                elif "ZELLE" in acc_name or "PANAMÁ" in acc_name or "PANAMA" in acc_name:
                    for a in fund_accounts:
                        if "ZELLE" in a.name.upper() or "PANAMÁ" in a.name.upper() or "PANAMA" in a.name.upper():
                            target_a_id = a.id
                            break
                elif "CASHEA" in acc_name:
                    for a in fund_accounts:
                        if "CASHEA" in a.name.upper():
                            target_a_id = a.id
                            break
                elif "EFECTIVO USD" in acc_name:
                    for a in fund_accounts:
                        if "EFECTIVO USD" in a.name.upper():
                            target_a_id = a.id
                            break
                elif "EFECTIVO VES" in acc_name:
                    for a in fund_accounts:
                        if "EFECTIVO VES" in a.name.upper():
                            target_a_id = a.id
                            break

                if target_a_id and target_a_id in account_funds:
                    account_funds[target_a_id]["usd"] += cash_in_usd
                    account_funds[target_a_id]["orig"] += cash_in_orig

            # EXCLUSIVO VENTAS: En el stream de ventas del turno SOLO entran ventas reales
            recent_stream.append({
                "id": t.id,
                "date": t.date.isoformat() if t.date else "",
                "created_at": t.created_at.strftime("%I:%M %p") if t.created_at else "",
                "doc_type": t.doc_type,
                "doc_number": t.doc_number,
                "client_name": t.client_name or t.beneficiary,
                "is_credit": t.is_credit,
                "movement_type": t.movement_type,
                "subtype": t.subtype,
                "account_name": t.account.name if t.account else "CxC",
                "amount_original": round(t.amount_original, 2),
                "currency": t.currency,
                "amount_usd": round(sale_value, 2)
            })

        elif t.movement_type == "EGRESO":
            if t.subtype in ["DEVOLUCION_VENTA", "DEVOLUCION_CLIENTE"] or t.doc_type in ["DEVOLUCION", "NOTA_CREDITO"]:
                returns_today_usd += t.amount_usd
            elif t.subtype == "GASTO_OPERATIVO":
                expenses_today_usd += t.amount_usd
                # Descontar del arqueo de gaveta si el gasto se pagó en efectivo
                if "EFECTIVO USD" in acc_name:
                    cash_usd_expected = max(0.0, cash_usd_expected - t.amount_usd)
                elif "EFECTIVO VES" in acc_name:
                    cash_ves_expected = max(0.0, cash_ves_expected - (t.amount_original if t.currency == "VES" else round(t.amount_usd * active_bcv, 2)))

    # Construcción dinámica de tarjetas para todas las cuentas activas
    accounts_cards = []
    for a in fund_accounts:
        name_u = a.name.upper()
        curr = a.currency.upper()
        acc_type = a.account_type.upper()

        if "EFECTIVO USD" in name_u or (acc_type == "EFECTIVO" and curr == "USD"):
            val_usd = cash_usd_expected
            val_orig = cash_usd_expected
            icon = "💵"
            sub = "Efectivo en gaveta"
            c_class = "bg-emerald-50 border-emerald-200"
            t_class = "text-emerald-800"
            a_class = "text-emerald-950"
            s_class = "text-emerald-700"
            fmt = f"${val_usd:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        elif "EFECTIVO VES" in name_u or (acc_type == "EFECTIVO" and curr == "VES"):
            val_usd = round(cash_ves_expected / active_bcv, 2) if active_bcv > 0 else 0.0
            val_orig = cash_ves_expected
            icon = "🇻🇪"
            sub = "Bolívares en gaveta"
            c_class = "bg-sky-50 border-sky-200"
            t_class = "text-sky-800"
            a_class = "text-sky-950"
            s_class = "text-sky-700"
            fmt = "Bs. " + f"{val_orig:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        elif "BINANCE" in name_u or curr == "USDT" or "USDT" in name_u:
            val_usd = account_funds[a.id]["usd"]
            val_orig = account_funds[a.id]["orig"]
            icon = "🪙"
            sub = "Billetera Binance USDT"
            c_class = "bg-amber-500/10 border-amber-500/30"
            t_class = "text-amber-800"
            a_class = "text-amber-950"
            s_class = "text-amber-700"
            fmt = f"${val_usd:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        elif "ZELLE" in name_u or "PANAMÁ" in name_u or "PANAMA" in name_u:
            val_usd = account_funds[a.id]["usd"]
            val_orig = account_funds[a.id]["orig"]
            icon = "🏦" if ("PANAMÁ" in name_u or "PANAMA" in name_u) else "💵"
            sub = "Banco Panamá / USD" if ("PANAMÁ" in name_u or "PANAMA" in name_u) else "Transferencia Zelle / USD"
            c_class = "bg-teal-50 border-teal-200"
            t_class = "text-teal-800"
            a_class = "text-teal-950"
            s_class = "text-teal-700"
            fmt = f"${val_usd:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        elif "CASHEA" in name_u:
            val_usd = account_funds[a.id]["usd"]
            val_orig = account_funds[a.id]["orig"]
            icon = "🟡"
            sub = "BNC Cashea"
            c_class = "bg-amber-50 border-amber-200"
            t_class = "text-amber-800"
            a_class = "text-amber-950"
            s_class = "text-amber-700"
            fmt = f"${val_usd:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        elif "POS" in name_u or "PUNTO" in name_u:
            if "BANESCO" in name_u:
                val_usd = max(pos_banesco, account_funds[a.id]["usd"])
            elif "BANCARIBE" in name_u:
                val_usd = max(pos_bancaribe, account_funds[a.id]["usd"])
            elif "VENEZUELA" in name_u or "BDV" in name_u:
                val_usd = max(pos_bdv, account_funds[a.id]["usd"])
            elif "BNC" in name_u:
                val_usd = max(pos_bnc, account_funds[a.id]["usd"])
            else:
                val_usd = account_funds[a.id]["usd"]
            val_orig = account_funds[a.id]["orig"]
            icon = "💳"
            sub = "Punto de Venta"
            c_class = "bg-blue-50 border-blue-200"
            t_class = "text-blue-800"
            a_class = "text-blue-950"
            s_class = "text-blue-700"
            fmt = f"${val_usd:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        elif "PAGO MÓVIL" in name_u or "PAGO MOVIL" in name_u:
            val_usd = max(pago_movil_usd, account_funds[a.id]["usd"])
            val_orig = account_funds[a.id]["orig"]
            icon = "📲"
            sub = "Bancos recibidos"
            c_class = "bg-purple-50 border-purple-200"
            t_class = "text-purple-800"
            a_class = "text-purple-950"
            s_class = "text-purple-700"
            fmt = f"${val_usd:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        else:
            val_usd = account_funds[a.id]["usd"]
            val_orig = account_funds[a.id]["orig"]
            icon = "🏦" if acc_type == "BANCO" else ("🪙" if acc_type == "BILLETERA" else "💵")
            sub = f"{a.account_type.title()} ({curr})"
            c_class = "bg-slate-50 border-slate-200"
            t_class = "text-slate-800"
            a_class = "text-slate-950"
            s_class = "text-slate-600"
            if curr == "VES":
                fmt = "Bs. " + f"{val_orig:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
            else:
                fmt = f"${val_usd:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

        accounts_cards.append({
            "id": a.id,
            "name": a.name,
            "currency": curr,
            "account_type": a.account_type,
            "amount_usd": round(val_usd, 2),
            "amount_original": round(val_orig, 2),
            "formatted_amount": fmt,
            "icon": icon,
            "subtitle": sub,
            "card_class": c_class,
            "title_class": t_class,
            "amount_class": a_class,
            "subtitle_class": s_class
        })

    total_sales_today = fac_contado_usd + fac_credito_usd + not_contado_usd + not_credito_usd - returns_today_usd

    return {
        "date": target_date.isoformat(),
        "time": datetime.datetime.now().strftime("%I:%M:%S %p"),
        "bcv_rate": active_bcv,
        "sales": {
            "fac_contado_usd": round(fac_contado_usd, 2),
            "fac_credito_usd": round(fac_credito_usd, 2),
            "not_contado_usd": round(not_contado_usd, 2),
            "not_credito_usd": round(not_credito_usd, 2),
            "abonos_today_usd": round(abonos_today_usd, 2),
            "returns_today_usd": round(returns_today_usd, 2),
            "expenses_today_usd": round(expenses_today_usd, 2),
            "total_sales_today": round(total_sales_today, 2),
            "total_contado_today": round(fac_contado_usd + not_contado_usd + abonos_today_usd - returns_today_usd - expenses_today_usd, 2),
            "total_credito_today": round(fac_credito_usd + not_credito_usd, 2)
        },
        "live_funds_expected": {
            "cash_usd_expected": round(cash_usd_expected, 2),
            "cash_ves_expected": round(cash_ves_expected, 2),
            "pos_banesco": round(pos_banesco, 2),
            "pos_bancaribe": round(pos_bancaribe, 2),
            "pos_bdv": round(pos_bdv, 2),
            "pos_bnc": round(pos_bnc, 2),
            "pos_total": round(pos_banesco + pos_bancaribe + pos_bdv + pos_bnc, 2),
            "pago_movil_usd": round(pago_movil_usd, 2),
            "cashea_usd": round(cashea_usd, 2),
            "zelle_usd": round(zelle_usd, 2),
            "usdt_usd": round(usdt_usd, 2),
            "binance_usd": round(usdt_usd, 2)
        },
        "accounts_cards": accounts_cards,
        "recent_stream": recent_stream[:30]
    }

@router.get("/accumulated")
def get_accumulated_sales(
    filter_mode: Optional[str] = Query(default="mes"),
    date: Optional[str] = Query(default=None),
    month: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if filter_mode == "dia" and date:
        try:
            target_d = datetime.date.fromisoformat(date)
            start_date = target_d
            end_date = target_d
            period_label = f"Día {target_d.strftime('%d/%m/%Y')}"
        except Exception:
            start_date = datetime.date.today()
            end_date = start_date
            period_label = f"Día {start_date.strftime('%d/%m/%Y')}"
    elif month:
        try:
            year, m = map(int, month.split("-"))
            start_date = datetime.date(year, m, 1)
            if m == 12:
                end_date = datetime.date(year + 1, 1, 1) - datetime.timedelta(days=1)
            else:
                end_date = datetime.date(year, m + 1, 1) - datetime.timedelta(days=1)
            period_label = f"Mes {month}"
        except Exception:
            start_date = datetime.date.today().replace(day=1)
            end_date = datetime.date.today()
            period_label = f"Mes {start_date.strftime('%Y-%m')}"
    else:
        start_date = datetime.date.today().replace(day=1)
        end_date = datetime.date.today()
        period_label = f"Mes {start_date.strftime('%Y-%m')}"

    txs = db.query(Transaction).filter(
        Transaction.date >= start_date,
        Transaction.date <= end_date,
        Transaction.status != "ANULADO"
    ).order_by(Transaction.id.desc()).all()

    fac_contado_usd = 0.0
    fac_credito_usd = 0.0
    not_contado_usd = 0.0
    not_credito_usd = 0.0
    total_abonos_cxc_usd = 0.0
    total_retentions_iva_usd = 0.0
    total_returns_usd = 0.0
    recent_records = []

    for t in txs:
        if t.movement_type == "INGRESO":
            if t.doc_type == "FACTURA_FISCAL" or t.subtype == "VENTA_DIARIA":
                if t.is_credit:
                    fac_credito_usd += t.amount_usd
                else:
                    fac_contado_usd += t.amount_usd
            elif t.doc_type == "NOTA_ENTREGA":
                if t.is_credit:
                    not_credito_usd += t.amount_usd
                else:
                    not_contado_usd += t.amount_usd
            elif t.subtype in ["COBRO_CXC", "ABONO_CXC"]:
                total_abonos_cxc_usd += t.amount_usd
            
            if t.tax_retention_amount and t.tax_retention_amount > 0:
                total_retentions_iva_usd += t.tax_retention_amount
        elif t.movement_type == "EGRESO":
            if t.subtype in ["DEVOLUCION_VENTA", "DEVOLUCION_CLIENTE"] or t.doc_type in ["DEVOLUCION", "NOTA_CREDITO"]:
                total_returns_usd += t.amount_usd

        if t.movement_type == "INGRESO" or t.subtype in ["DEVOLUCION_VENTA", "DEVOLUCION_CLIENTE"] or t.doc_type in ["DEVOLUCION", "NOTA_CREDITO"]:
            recent_records.append({
                "id": t.id,
                "date": t.date.isoformat() if t.date else "",
                "doc_type": t.doc_type or "-",
                "doc_number": t.doc_number or "-",
                "client_name": t.client_name or t.beneficiary or "Cliente Mostrador",
                "is_credit": t.is_credit,
                "condition_label": "A Crédito (CxC)" if t.is_credit else "De Contado",
                "amount_usd": round(t.amount_usd, 2),
                "amount_original": round(t.amount_original, 2),
                "currency": t.currency,
                "tax_retention_amount": round(t.tax_retention_amount or 0.0, 2)
            })

    total_fiscal_iva_usd = fac_contado_usd + fac_credito_usd
    total_notes_despacho_usd = not_contado_usd + not_credito_usd
    total_sales_contado_usd = fac_contado_usd + not_contado_usd
    total_sales_credito_usd = fac_credito_usd + not_credito_usd
    net_sales_usd = total_fiscal_iva_usd + total_notes_despacho_usd - total_returns_usd

    return {
        "filter_mode": filter_mode,
        "date": date or start_date.isoformat(),
        "month": month or start_date.strftime("%Y-%m"),
        "period_label": period_label,
        "period": f"{start_date.isoformat()} al {end_date.isoformat()}",
        "total_fiscal_iva_usd": round(total_fiscal_iva_usd, 2),
        "fac_contado_usd": round(fac_contado_usd, 2),
        "fac_credito_usd": round(fac_credito_usd, 2),
        "total_notes_despacho_usd": round(total_notes_despacho_usd, 2),
        "not_contado_usd": round(not_contado_usd, 2),
        "not_credito_usd": round(not_credito_usd, 2),
        "total_sales_contado_usd": round(total_sales_contado_usd, 2),
        "total_sales_credito_usd": round(total_sales_credito_usd, 2),
        "total_abonos_cxc_usd": round(total_abonos_cxc_usd, 2),
        "total_retentions_iva_usd": round(total_retentions_iva_usd, 2),
        "total_returns_usd": round(total_returns_usd, 2),
        "net_sales_usd": round(net_sales_usd, 2),
        "records": recent_records[:100]
    }
