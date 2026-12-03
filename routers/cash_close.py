from typing import Optional, List, Dict, Any
import datetime
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from sqlalchemy.orm import Session
from database import get_db
from models import DailyCashClose, User, Transaction
from core.security import get_current_user, require_roles
from schemas.cash_close import CashCloseCreate
from core.audit import record_audit

router = APIRouter(prefix="/api/cash-closes", tags=["Cierres de Caja"])
cash_close_legacy_router = APIRouter(prefix="/api/cash-close", tags=["Cierre de Caja Legacy"])

@router.get("")
def list_cash_closes(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    closes = db.query(DailyCashClose).order_by(DailyCashClose.date.desc()).all()
    return [{
        "id": c.id,
        "date": str(c.date),
        "cajero_name": c.cajero_name,
        "status": c.status,
        "total_collected_real_usd": c.total_collected_real_usd,
        "total_expected_usd": c.total_expected_usd,
        "difference_usd": c.difference_usd
    } for c in closes]

@router.post("")
def create_cash_close(
    data: CashCloseCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    close_date = datetime.datetime.strptime(data.date, "%Y-%m-%d").date()
    existing = db.query(DailyCashClose).filter(DailyCashClose.date == close_date).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Ya existe un cierre de caja registrado para la fecha {data.date}.")

    total_real = (data.cash_usd_physical + data.pos_total_usd + data.bank_transfers_usd +
                  data.zelle_usd + data.binance_usd +
                  data.cashea_usd + data.retentions_iva_usd + data.retentions_islr_usd)

    close_obj = DailyCashClose(
        branch_id=current_user.branch_id,
        date=close_date,
        cajero_name=current_user.full_name,
        status=data.status,
        profit_sales_total_usd=data.profit_sales_total_usd,
        sales_fiscal_iva_usd=data.sales_fiscal_iva_usd,
        sales_notes_credit_usd=data.sales_notes_credit_usd,
        sales_notes_collected_usd=data.sales_notes_collected_usd,
        returns_total_usd=data.returns_total_usd,
        cash_usd_physical=data.cash_usd_physical,
        cash_ves_physical=data.cash_ves_physical,
        pos_total_usd=data.pos_total_usd,
        bank_transfers_usd=data.bank_transfers_usd,
        zelle_usd=data.zelle_usd,
        binance_usd=data.binance_usd,
        cashea_usd=data.cashea_usd,
        retentions_iva_usd=data.retentions_iva_usd,
        retentions_islr_usd=data.retentions_islr_usd,
        expenses_caja_usd=data.expenses_caja_usd,
        total_collected_real_usd=total_real,
        total_expected_usd=data.total_expected_usd,
        difference_usd=data.difference_usd,
        arqueo_usd_json=data.arqueo_usd_json or '{}',
        arqueo_ves_json=data.arqueo_ves_json or '{}',
        pos_details_json=data.pos_details_json or '{}',
        notes=data.notes or ''
    )
    db.add(close_obj)
    db.flush()
    ip = request.client.host if request.client else ""
    record_audit(db, current_user, 'CREATE_CASH_CLOSE', 'DailyCashClose', str(close_obj.id), {
        'date': str(close_date),
        'difference_usd': data.difference_usd,
        'status': data.status
    }, ip)
    db.commit()
    db.refresh(close_obj)
    return {"id": close_obj.id, "date": str(close_obj.date), "status": close_obj.status}

@cash_close_legacy_router.get("/summary")
def get_cash_close_summary(
    date: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    target_date = datetime.datetime.strptime(date, "%Y-%m-%d").date() if date else datetime.date.today()
    txs = db.query(Transaction).filter(
        Transaction.date == target_date,
        Transaction.status != "ANULADO"
    ).all()

    existing_close = db.query(DailyCashClose).filter(DailyCashClose.date == target_date).first()

    from core.bcv import resolve_effective_bcv_rate
    bcv_dict = resolve_effective_bcv_rate(db)
    active_bcv = float(bcv_dict.get('rate') or 881.0664)

    # Concepto 1: Venta Real del Día (Comercial / Despacho)
    ventas_contado_usd = 0.0
    ventas_credito_usd = 0.0
    devoluciones_usd = 0.0

    # Concepto 2: Total Cobrado del Día (Flujo Real de Caja)
    ventas_cobradas_hoy_usd = 0.0  # Contado cobrado hoy + abonos iniciales de ventas a crédito
    cxc_recibidas_hoy_usd = 0.0    # Cobro de facturas/notas viejas en CxC
    expenses_caja_usd = 0.0

    # Medios de cobro físicos y bancarios
    cash_usd_in = 0.0
    cash_usd_out = 0.0
    cash_ves_in = 0.0
    cash_ves_out = 0.0

    pos_breakdown = {"Banesco": 0.0, "Bancaribe": 0.0, "BDV": 0.0, "BNC": 0.0, "Otros": 0.0}
    pos_breakdown_ves = {"Banesco": 0.0, "Bancaribe": 0.0, "BDV": 0.0, "BNC": 0.0, "Otros": 0.0}
    pos_total_usd = 0.0
    pos_total_ves = 0.0
    bank_transfers_usd_in = 0.0
    bank_transfers_usd_out = 0.0
    bank_transfers_ves_in = 0.0
    bank_transfers_ves_out = 0.0
    zelle_usd_in = 0.0
    zelle_usd_out = 0.0
    binance_usd_in = 0.0
    binance_usd_out = 0.0
    cashea_usd = 0.0
    retentions_iva_usd = 0.0
    retentions_islr_usd = 0.0

    from services.treasury_ledger_service import resolve_tx_inflow_amounts, classify_inflow_channel, format_ve_time

    for t in txs:
        acc = t.account
        acc_name = acc.name.upper() if acc else ""

        if t.movement_type == "INGRESO":
            channel_type, channel_label, pos_bank_key = classify_inflow_channel(t)
            cash_in_usd, cash_in_orig = resolve_tx_inflow_amounts(t, active_bcv)

            if t.subtype in ["COBRO_CXC", "ABONO_CXC"] and channel_type != "RETENCION_SENIAT":
                cxc_recibidas_hoy_usd += cash_in_usd
            elif t.subtype == "COBRO_MIXTO_VENTA":
                ventas_cobradas_hoy_usd += cash_in_usd
            elif t.subtype == "RETENCION_CLIENTE_CXC" or channel_type == "RETENCION_SENIAT":
                pass
            elif t.subtype == "VENTA_DIARIA" or t.doc_type in ["FACTURA_FISCAL", "NOTA_ENTREGA", "FACTURA"]:
                if t.is_credit:
                    # Venta a crédito: valor total vendido
                    sale_val = t.credit_original_amount_usd if (t.credit_original_amount_usd and t.credit_original_amount_usd > 0) else (t.amount_usd + (t.credit_balance_pending_usd or 0.0))
                    ventas_credito_usd += sale_val
                    # A cobranza solo entra el abono inicial real cobrado hoy
                    if cash_in_usd > 0:
                        ventas_cobradas_hoy_usd += cash_in_usd
                else:
                    # Venta de contado (si tuvo retención o cobro mixto, venta comercial = total factura y cobranza = neto recibido)
                    sale_val_cont = t.credit_original_amount_usd if (t.credit_original_amount_usd and t.credit_original_amount_usd > (t.amount_usd or 0)) else t.amount_usd
                    ventas_contado_usd += sale_val_cont
                    ventas_cobradas_hoy_usd += cash_in_usd

            if channel_type == "RETENCION_SENIAT":
                retentions_iva_usd += float(t.amount_usd or 0.0)
            elif t.tax_retention_amount and t.tax_retention_amount > 0:
                retentions_iva_usd += t.tax_retention_amount

            # Ingresos por cuenta/gaveta (SOLO ENTRADAS REALES, sin incluir CXC virtual ni Retenciones SENIAT)
            if cash_in_usd > 0:
                if channel_type == "EFECTIVO_USD":
                    cash_usd_in += cash_in_orig
                elif channel_type == "EFECTIVO_VES":
                    cash_ves_in += cash_in_orig
                elif channel_type == "CASHEA":
                    cashea_usd += cash_in_usd
                elif channel_type == "ZELLE":
                    zelle_usd_in += cash_in_usd
                elif channel_type == "BINANCE":
                    binance_usd_in += cash_in_usd
                elif channel_type == "POS":
                    amt_ves = cash_in_orig if (t.currency == "VES" or (acc and (acc.currency or "").upper() == "VES")) else round(cash_in_usd * active_bcv, 2)
                    b_key = pos_bank_key if pos_bank_key in pos_breakdown else "Otros"
                    pos_breakdown[b_key] += cash_in_usd
                    pos_breakdown_ves[b_key] += amt_ves
                    pos_total_usd += cash_in_usd
                    pos_total_ves += amt_ves
                elif channel_type == "PAGO_MOVIL":
                    amt_ves = cash_in_orig if (t.currency == "VES" or (acc and (acc.currency or "").upper() == "VES")) else round(cash_in_usd * active_bcv, 2)
                    bank_transfers_usd_in += cash_in_usd
                    bank_transfers_ves_in += amt_ves

        elif t.movement_type == "EGRESO":
            if t.subtype in ["DEVOLUCION_VENTA", "DEVOLUCION_CLIENTE"] or t.doc_type in ["DEVOLUCION", "NOTA_CREDITO"]:
                amt = t.amount_usd if (t.amount_usd and t.amount_usd > 0) else (t.credit_original_amount_usd or 0.0)
                devoluciones_usd += amt
            # Nota arquitectónica: Los gastos operativos y pagos a proveedores NO se restan del Arqueo/Cuadre de ventas de Cajera.
            # Se gestionan en su pestaña de Egresos y solo se cruzan con Ingresos en Flujo Integral.

    # Venta Real Comercial del Día (Contado + Crédito - Devoluciones)
    venta_real_del_dia_usd = round(ventas_contado_usd + ventas_credito_usd - devoluciones_usd, 2)

    # Total Cobrado del Día (Ventas Cobradas + CxC Recibidas de Turno - Cuadre Puro)
    total_cobrado_dia_usd = round(ventas_cobradas_hoy_usd + cxc_recibidas_hoy_usd, 2)
    total_cobrado_dia_ves = round(total_cobrado_dia_usd * active_bcv, 2)

    # Entradas puras del turno por gaveta/canal (sin restar egresos de gastos/proveedores)
    cash_usd_net = round(cash_usd_in, 2)
    cash_ves_net = round(cash_ves_in, 2)
    zelle_usd_net = round(zelle_usd_in, 2)
    binance_usd_net = round(binance_usd_in, 2)
    bank_transfers_usd_net = round(bank_transfers_usd_in, 2)
    bank_transfers_ves_net = round(bank_transfers_ves_in, 2)
    total_collected_real_usd = total_cobrado_dia_usd

    # Auditoría detallada de cobros del turno (EXCLUSIVO INGRESOS / COBROS)
    transactions_audit = []
    sorted_txs = sorted(txs, key=lambda x: x.id, reverse=True)
    for t in sorted_txs:
        if t.movement_type != "INGRESO":
            continue
        channel_type, channel_label, _ = classify_inflow_channel(t)
        cash_in_usd, cash_in_orig = resolve_tx_inflow_amounts(t, active_bcv)
        acc = t.account

        if channel_type in ("CXC", "RETENCION_SENIAT", "NOTA_CREDITO"):
            amt_usd = round(float(t.amount_usd or 0.0), 2)
            amt_ves = round(amt_usd * active_bcv, 2)
        else:
            amt_usd = cash_in_usd
            amt_ves = cash_in_orig if (t.currency == "VES" or (acc and (acc.currency or "").upper() == "VES")) else round(amt_usd * active_bcv, 2)

        transactions_audit.append({
            "id": t.id,
            "time": format_ve_time(t.created_at),
            "movement_type": t.movement_type,
            "subtype": t.subtype,
            "doc_type": t.doc_type or "RECIBO",
            "doc_number": t.doc_number or "-",
            "client_name": t.client_name or t.beneficiary or "Cliente General",
            "channel": channel_label,
            "channel_type": channel_type,
            "currency": t.currency,
            "reference_number": t.reference_number or "-",
            "pos_lot_number": t.pos_lot_number or "-",
            "pos_terminal": t.pos_terminal or "",
            "amount_usd": amt_usd,
            "amount_ves": amt_ves,
            "seller_name": t.seller_name or "",
            "is_credit": bool(t.is_credit)
        })

    return {
        "date": target_date.isoformat(),
        "is_closed": bool(existing_close),
        "bcv_rate": active_bcv,
        "existing_close": {
            "id": existing_close.id,
            "status": existing_close.status,
            "cajero_name": existing_close.cajero_name,
            "verified_by": existing_close.verified_by,
            "created_at": existing_close.created_at.strftime("%Y-%m-%d %H:%M:%S") if existing_close.created_at else "",
            "profit_sales_total_usd": existing_close.profit_sales_total_usd,
            "net_sales_usd": existing_close.net_sales_usd,
            "difference_usd": existing_close.difference_usd,
            "notes": existing_close.notes
        } if existing_close else None,
        "sales_summary": {
            "venta_real_del_dia_usd": venta_real_del_dia_usd,
            "ventas_contado_usd": round(ventas_contado_usd, 2),
            "ventas_credito_usd": round(ventas_credito_usd, 2),
            "devoluciones_usd": round(devoluciones_usd, 2),
            "net_sales_usd": venta_real_del_dia_usd,
            "fiscal_iva_usd": round(ventas_contado_usd, 2),
            "notes_credit_usd": round(ventas_credito_usd, 2),
            "notes_collected_usd": round(ventas_cobradas_hoy_usd, 2),
            "returns_total_usd": round(devoluciones_usd, 2)
        },
        "collections_summary": {
            "total_cobrado_dia_usd": total_cobrado_dia_usd,
            "total_cobrado_dia_ves": total_cobrado_dia_ves,
            "ventas_cobradas_hoy_usd": round(ventas_cobradas_hoy_usd, 2),
            "ventas_cobradas_hoy_ves": round(ventas_cobradas_hoy_usd * active_bcv, 2),
            "cxc_recibidas_hoy_usd": round(cxc_recibidas_hoy_usd, 2),
            "cxc_recibidas_hoy_ves": round(cxc_recibidas_hoy_usd * active_bcv, 2),
            "bcv_rate": active_bcv,
            "cash_usd": round(cash_usd_in, 2),
            "cash_usd_net": cash_usd_net,
            "cash_usd_in": round(cash_usd_in, 2),
            "cash_usd_out": round(cash_usd_out, 2),
            "cash_ves": round(cash_ves_in, 2),
            "cash_ves_net": cash_ves_net,
            "cash_ves_in": round(cash_ves_in, 2),
            "cash_ves_out": round(cash_ves_out, 2),
            "pos_total": round(pos_total_usd, 2),
            "pos_total_usd": round(pos_total_usd, 2),
            "pos_total_ves": round(pos_total_ves, 2),
            "pos_breakdown": {k: round(v, 2) for k, v in pos_breakdown.items()},
            "pos_breakdown_ves": {k: round(v, 2) for k, v in pos_breakdown_ves.items()},
            "pago_movil_usd": round(bank_transfers_usd_in, 2),
            "pago_movil_usd_in": round(bank_transfers_usd_in, 2),
            "pago_movil_usd_out": round(bank_transfers_usd_out, 2),
            "pago_movil_usd_net": bank_transfers_usd_net,
            "bank_transfers_usd": round(bank_transfers_usd_in, 2),
            "bank_transfers_usd_in": round(bank_transfers_usd_in, 2),
            "bank_transfers_usd_out": round(bank_transfers_usd_out, 2),
            "bank_transfers_usd_net": bank_transfers_usd_net,
            "bank_transfers_ves_in": round(bank_transfers_ves_in, 2),
            "bank_transfers_ves_out": round(bank_transfers_ves_out, 2),
            "bank_transfers_ves_net": bank_transfers_ves_net,
            "zelle_usd": round(zelle_usd_in, 2),
            "zelle_usd_in": round(zelle_usd_in, 2),
            "zelle_usd_out": round(zelle_usd_out, 2),
            "zelle_usd_net": zelle_usd_net,
            "binance_usd": round(binance_usd_in, 2),
            "binance_usd_in": round(binance_usd_in, 2),
            "binance_usd_out": round(binance_usd_out, 2),
            "binance_usd_net": binance_usd_net,
            "usdt_usd": round(binance_usd_in, 2),
            "cashea_usd": round(cashea_usd, 2),
            "retentions_iva_usd": round(retentions_iva_usd, 2),
            "retentions_islr_usd": round(retentions_islr_usd, 2),
            "expenses_caja_usd": round(expenses_caja_usd, 2),
            "total_collected_real_usd": total_collected_real_usd
        },
        "transactions_audit": transactions_audit,
        "transactions_count": len(transactions_audit)
    }

@cash_close_legacy_router.post("")
def save_daily_cash_close_legacy(
    data: Dict[str, Any],
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    date_val = data.get("date")
    close_date = datetime.datetime.strptime(date_val, "%Y-%m-%d").date() if date_val else datetime.date.today()
    existing = db.query(DailyCashClose).filter(DailyCashClose.date == close_date).first()
    
    if existing:
        for k, v in data.items():
            if hasattr(existing, k) and k not in ['id', 'created_at']:
                if k == 'date':
                    setattr(existing, k, close_date)
                else:
                    setattr(existing, k, v)
        existing.cajero_name = current_user.full_name
        db.commit()
        db.refresh(existing)
        return {"success": True, "message": f"Cuadre de caja del {close_date} actualizado.", "id": existing.id}
    else:
        new_close = DailyCashClose(
            branch_id=current_user.branch_id,
            date=close_date,
            cajero_name=current_user.full_name,
            verified_by=data.get("verified_by", "Administración"),
            status=data.get("status", "CUADRADO"),
            profit_sales_total_usd=float(data.get("profit_sales_total_usd", 0.0) or 0.0),
            sales_fiscal_iva_usd=float(data.get("sales_fiscal_iva_usd", 0.0) or 0.0),
            sales_notes_credit_usd=float(data.get("sales_notes_credit_usd", 0.0) or 0.0),
            sales_notes_collected_usd=float(data.get("sales_notes_collected_usd", 0.0) or 0.0),
            returns_total_usd=float(data.get("returns_total_usd", 0.0) or 0.0),
            net_sales_usd=float(data.get("net_sales_usd", 0.0) or 0.0),
            cash_usd_physical=float(data.get("cash_usd_physical", 0.0) or 0.0),
            cash_ves_physical=float(data.get("cash_ves_physical", 0.0) or 0.0),
            pos_total_usd=float(data.get("pos_total_usd", 0.0) or 0.0),
            bank_transfers_usd=float(data.get("bank_transfers_usd", 0.0) or 0.0),
            zelle_usd=float(data.get("zelle_usd", 0.0) or 0.0),
            binance_usd=float(data.get("binance_usd", 0.0) or 0.0),
            cashea_usd=float(data.get("cashea_usd", 0.0) or 0.0),
            retentions_iva_usd=float(data.get("retentions_iva_usd", 0.0) or 0.0),
            retentions_islr_usd=float(data.get("retentions_islr_usd", 0.0) or 0.0),
            expenses_caja_usd=float(data.get("expenses_caja_usd", 0.0) or 0.0),
            total_collected_real_usd=float(data.get("total_collected_real_usd", 0.0) or 0.0),
            total_expected_usd=float(data.get("total_expected_usd", 0.0) or 0.0),
            difference_usd=float(data.get("difference_usd", 0.0) or 0.0),
            notes=data.get("notes", "") or ""
        )
        db.add(new_close)
        db.commit()
        db.refresh(new_close)
        return {"success": True, "message": f"Cuadre de caja del {close_date} cerrado y registrado con éxito.", "id": new_close.id}

@cash_close_legacy_router.get("/history")
def list_cash_close_history(
    limit: int = 30,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    closes = db.query(DailyCashClose).order_by(DailyCashClose.date.desc()).limit(limit).all()
    res = []
    for c in closes:
        res.append({
            "id": c.id,
            "date": c.date.isoformat(),
            "cajero_name": c.cajero_name,
            "status": c.status,
            "profit_sales_total_usd": round(c.profit_sales_total_usd, 2),
            "net_sales_usd": round(c.net_sales_usd, 2),
            "total_collected_real_usd": round(c.total_collected_real_usd or 0.0, 2),
            "difference_usd": round(c.difference_usd, 2)
        })
    return res
