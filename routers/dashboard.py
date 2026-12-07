import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from database import get_db
from models import TreasuryAccount, AccountMonthlyBalance, Transaction, BudgetCategory, User, DailyCashClose, AuditLog
from core.security import require_roles

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard / Flujo de Caja"])


# -------------------------------------------------------------
# DEDICATED CASH FLOW ENDPOINTS (Flujo de Caja Mensual y Anual)
# -------------------------------------------------------------
@router.get("/cash-flow")
def get_cash_flow(
    month: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["administradora", "directivo"]))
):
    try:
        year, m = map(int, month.split("-"))
        start_date = datetime.date(year, m, 1)
        if m == 12:
            end_date = datetime.date(year + 1, 1, 1) - datetime.timedelta(days=1)
        else:
            end_date = datetime.date(year, m + 1, 1) - datetime.timedelta(days=1)
    except Exception:
        raise HTTPException(status_code=400, detail="Formato de mes inválido. Use YYYY-MM.")

    accounts = db.query(TreasuryAccount).filter(TreasuryAccount.is_active == True).all()

    avg_rate_rec = db.query(func.avg(Transaction.exchange_rate)).filter(
        Transaction.currency == "VES",
        Transaction.date >= start_date,
        Transaction.date <= end_date,
        Transaction.status != "ANULADO"
    ).scalar()
    month_avg_rate = float(avg_rate_rec) if avg_rate_rec and avg_rate_rec > 0 else 756.71

    accounts_detail = []
    total_initial_usd = 0.0
    total_final_usd = 0.0

    total_usd_cash = 0.0
    total_ves_bank = 0.0
    total_usdt = 0.0

    for acc in accounts:
        m_rec = db.query(AccountMonthlyBalance).filter(
            AccountMonthlyBalance.account_id == acc.id,
            AccountMonthlyBalance.month == month
        ).first()
        init_bal = m_rec.initial_balance if m_rec else acc.initial_balance

        from services.treasury_ledger_service import resolve_tx_account_native_amount
        acc_txs = db.query(Transaction).filter(
            Transaction.account_id == acc.id,
            Transaction.status != "ANULADO",
            Transaction.date >= start_date,
            Transaction.date <= end_date
        ).all()

        ingresos_orig = sum(
            resolve_tx_account_native_amount(t, acc.currency, month_avg_rate)
            for t in acc_txs if t.movement_type == "INGRESO" and t.subtype != "TRASPASO_ENTRADA"
        )
        egresos_orig = sum(
            resolve_tx_account_native_amount(t, acc.currency, month_avg_rate)
            for t in acc_txs if t.movement_type == "EGRESO" and t.subtype != "TRASPASO_SALIDA"
        )
        traspasos_in = sum(
            resolve_tx_account_native_amount(t, acc.currency, month_avg_rate)
            for t in acc_txs if t.subtype == "TRASPASO_ENTRADA"
        )
        traspasos_out = sum(
            resolve_tx_account_native_amount(t, acc.currency, month_avg_rate)
            for t in acc_txs if t.subtype == "TRASPASO_SALIDA"
        )

        final_orig = init_bal + ingresos_orig - egresos_orig + traspasos_in - traspasos_out

        if acc.currency == "USD":
            init_usd = init_bal
            final_usd = final_orig
            total_usd_cash += final_orig
        elif acc.currency == "USDT":
            init_usd = init_bal
            final_usd = final_orig
            total_usdt += final_orig
        else:
            init_usd = init_bal / month_avg_rate
            final_usd = final_orig / month_avg_rate
            total_ves_bank += final_orig

        total_initial_usd += init_usd
        total_final_usd += final_usd

        accounts_detail.append({
            "account_id": acc.id,
            "name": acc.name,
            "currency": acc.currency,
            "account_type": acc.account_type,
            "initial_balance": round(init_bal, 2),
            "inflows_orig": round(ingresos_orig, 2),
            "outflows_orig": round(egresos_orig, 2),
            "transfers_net_orig": round(traspasos_in - traspasos_out, 2),
            "final_balance": round(final_orig, 2),
            "initial_balance_usd": round(init_usd, 2),
            "final_balance_usd": round(final_usd, 2)
        })

    # Ingresos Operativos en USD (solo efectivo real; excluye retenciones SENIAT y cruces virtuales)
    ventas_usd = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
        Transaction.movement_type == "INGRESO",
        Transaction.subtype.in_(["VENTA_DIARIA", "COBRO_MIXTO_VENTA"]),
        Transaction.status != "ANULADO",
        Transaction.date >= start_date,
        Transaction.date <= end_date
    ).scalar()

    cobros_cxc_usd = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
        Transaction.movement_type == "INGRESO",
        Transaction.subtype.in_(["COBRO_CXC", "ABONO_CXC"]),
        Transaction.status != "ANULADO",
        Transaction.date >= start_date,
        Transaction.date <= end_date
    ).scalar()

    otros_ingresos_usd = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
        Transaction.movement_type == "INGRESO",
        Transaction.subtype.notin_([
            "VENTA_DIARIA", "COBRO_MIXTO_VENTA",
            "COBRO_CXC", "ABONO_CXC",
            "TRASPASO_ENTRADA",
            "RETENCION_CLIENTE_CXC", "CRUCE_NOTA_CREDITO"
        ]),
        Transaction.status != "ANULADO",
        Transaction.date >= start_date,
        Transaction.date <= end_date
    ).scalar()

    total_inflows_usd = ventas_usd + cobros_cxc_usd + otros_ingresos_usd

    # Egresos Operativos en USD (Desglose por partidas presupuestarias y proveedores)
    categories = db.query(BudgetCategory).filter(BudgetCategory.is_active == True).order_by(BudgetCategory.code).all()
    categories_breakdown = []
    total_gastos_op_usd = 0.0
    for cat in categories:
        cat_spent = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
            Transaction.category_id == cat.id,
            Transaction.movement_type == "EGRESO",
            Transaction.subtype == "GASTO_OPERATIVO",
            Transaction.status != "ANULADO",
            Transaction.date >= start_date,
            Transaction.date <= end_date
        ).scalar()
        total_gastos_op_usd += cat_spent
        if cat_spent > 0 or cat.monthly_budget_usd > 0:
            categories_breakdown.append({
                "code": cat.code,
                "name": cat.name,
                "spent_usd": round(cat_spent, 2)
            })

    pagos_prov_usd = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
        Transaction.movement_type == "EGRESO",
        Transaction.subtype == "PAGO_PROVEEDOR",
        Transaction.status != "ANULADO",
        Transaction.date >= start_date,
        Transaction.date <= end_date
    ).scalar()

    retiros_acc_usd = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
        Transaction.movement_type == "EGRESO",
        Transaction.subtype == "RETIRO_ACCIONISTA",
        Transaction.status != "ANULADO",
        Transaction.date >= start_date,
        Transaction.date <= end_date
    ).scalar()

    otros_egresos_usd = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
        Transaction.movement_type == "EGRESO",
        Transaction.subtype.notin_(["GASTO_OPERATIVO", "PAGO_PROVEEDOR", "RETIRO_ACCIONISTA", "TRASPASO_SALIDA"]),
        Transaction.status != "ANULADO",
        Transaction.date >= start_date,
        Transaction.date <= end_date
    ).scalar()

    total_outflows_usd = total_gastos_op_usd + pagos_prov_usd + otros_egresos_usd

    # Diferencial Cambiario de Traspasos
    traspasos_out_usd = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
        Transaction.subtype == "TRASPASO_SALIDA",
        Transaction.status != "ANULADO",
        Transaction.date >= start_date,
        Transaction.date <= end_date
    ).scalar()

    traspasos_in_usd = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
        Transaction.subtype == "TRASPASO_ENTRADA",
        Transaction.status != "ANULADO",
        Transaction.date >= start_date,
        Transaction.date <= end_date
    ).scalar()

    fx_differential_usd = traspasos_in_usd - traspasos_out_usd

    net_operational_cash_flow = total_inflows_usd - total_outflows_usd
    net_flow_without_fx = net_operational_cash_flow
    net_total_cash_flow = net_operational_cash_flow + fx_differential_usd - retiros_acc_usd
    net_flow_with_fx = net_total_cash_flow

    # Retenciones Fiscales SENIAT en Custodia (IVA e ISLR retenidos en el periodo)
    tax_retentions_accumulated_usd = db.query(func.coalesce(func.sum(Transaction.tax_retention_amount), 0.0)).filter(
        Transaction.movement_type == "EGRESO",
        Transaction.status != "ANULADO",
        Transaction.date >= start_date,
        Transaction.date <= end_date
    ).scalar()
    fiscal_reserve_seniat_usd = float(tax_retentions_accumulated_usd)
    free_operational_cash_usd = round(total_final_usd - fiscal_reserve_seniat_usd, 2)

    return {
        "month": month,
        "period_label": f"{start_date.strftime('%d/%m/%Y')} al {end_date.strftime('%d/%m/%Y')}",
        "initial_balance_usd": round(total_initial_usd, 2),
        "total_inflows_usd": round(total_inflows_usd, 2),
        "inflows_breakdown": {
            "ventas_usd": round(ventas_usd, 2),
            "cobros_cxc_usd": round(cobros_cxc_usd, 2),
            "otros_ingresos_usd": round(otros_ingresos_usd, 2)
        },
        "total_outflows_usd": round(total_outflows_usd, 2),
        "outflows_breakdown": {
            "gastos_operativos_usd": round(total_gastos_op_usd, 2),
            "pagos_proveedores_usd": round(pagos_prov_usd, 2),
            "retiros_accionistas_usd": round(retiros_acc_usd, 2),
            "otros_egresos_usd": round(otros_egresos_usd, 2),
            "categories": categories_breakdown
        },
        "fx_differential_usd": round(fx_differential_usd, 2),
        "financing_outflows_usd": round(retiros_acc_usd, 2),
        "net_operational_flow_usd": round(net_operational_cash_flow, 2),
        "net_flow_without_fx": round(net_flow_without_fx, 2),
        "net_flow_with_fx": round(net_flow_with_fx, 2),
        "net_cash_flow_usd": round(net_total_cash_flow, 2),
        "tax_retentions_accumulated_usd": round(tax_retentions_accumulated_usd, 2),
        "fiscal_reserve_seniat_usd": round(fiscal_reserve_seniat_usd, 2),
        "free_operational_cash_usd": free_operational_cash_usd,
        "final_balance_usd": round(total_final_usd, 2),
        "currency_summary": {
            "usd_cash": round(total_usd_cash, 2),
            "ves_bank": round(total_ves_bank, 2),
            "usdt": round(total_usdt, 2),
            "rate_used": round(month_avg_rate, 2)
        },
        "accounts_detail": accounts_detail
    }


@router.get("/cash-flow-annual")
def get_annual_cash_flow(
    year: int = Query(2026),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["administradora", "directivo"]))
):
    months_labels = ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"]
    matrix_data = []

    for idx, label in enumerate(months_labels, 1):
        m_str = f"{year}-{idx:02d}"
        start_d = datetime.date(year, idx, 1)
        if idx == 12:
            end_d = datetime.date(year + 1, 1, 1) - datetime.timedelta(days=1)
        else:
            end_d = datetime.date(year, idx + 1, 1) - datetime.timedelta(days=1)

        # Ingresos (solo efectivo real; excluye retenciones SENIAT y cruces virtuales)
        ventas = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
            Transaction.movement_type == "INGRESO",
            Transaction.subtype.in_(["VENTA_DIARIA", "COBRO_MIXTO_VENTA"]),
            Transaction.status != "ANULADO",
            Transaction.date >= start_d,
            Transaction.date <= end_d
        ).scalar()

        cxc = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
            Transaction.movement_type == "INGRESO",
            Transaction.subtype.in_(["COBRO_CXC", "ABONO_CXC"]),
            Transaction.status != "ANULADO",
            Transaction.date >= start_d,
            Transaction.date <= end_d
        ).scalar()

        otros_in = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
            Transaction.movement_type == "INGRESO",
            Transaction.subtype.notin_([
                "VENTA_DIARIA", "COBRO_MIXTO_VENTA",
                "COBRO_CXC", "ABONO_CXC",
                "TRASPASO_ENTRADA",
                "RETENCION_CLIENTE_CXC", "CRUCE_NOTA_CREDITO"
            ]),
            Transaction.status != "ANULADO",
            Transaction.date >= start_d,
            Transaction.date <= end_d
        ).scalar()

        # Egresos
        gastos = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
            Transaction.movement_type == "EGRESO",
            Transaction.subtype == "GASTO_OPERATIVO",
            Transaction.status != "ANULADO",
            Transaction.date >= start_d,
            Transaction.date <= end_d
        ).scalar()

        prov = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
            Transaction.movement_type == "EGRESO",
            Transaction.subtype == "PAGO_PROVEEDOR",
            Transaction.status != "ANULADO",
            Transaction.date >= start_d,
            Transaction.date <= end_d
        ).scalar()

        retiros_acc = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
            Transaction.movement_type == "EGRESO",
            Transaction.subtype == "RETIRO_ACCIONISTA",
            Transaction.status != "ANULADO",
            Transaction.date >= start_d,
            Transaction.date <= end_d
        ).scalar()

        traspasos_out = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
            Transaction.subtype == "TRASPASO_SALIDA",
            Transaction.status != "ANULADO",
            Transaction.date >= start_d,
            Transaction.date <= end_d
        ).scalar()

        traspasos_in = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
            Transaction.subtype == "TRASPASO_ENTRADA",
            Transaction.status != "ANULADO",
            Transaction.date >= start_d,
            Transaction.date <= end_d
        ).scalar()

        fx_diff = traspasos_in - traspasos_out

        otros_out = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
            Transaction.movement_type == "EGRESO",
            Transaction.subtype.notin_(["GASTO_OPERATIVO", "PAGO_PROVEEDOR", "RETIRO_ACCIONISTA", "TRASPASO_SALIDA"]),
            Transaction.status != "ANULADO",
            Transaction.date >= start_d,
            Transaction.date <= end_d
        ).scalar()

        tot_in = ventas + cxc + otros_in
        tot_out = gastos + prov + otros_out
        net_op = tot_in - tot_out
        net = net_op + fx_diff - retiros_acc

        matrix_data.append({
            "month_index": idx,
            "month_label": label,
            "ventas": round(ventas, 2),
            "cxc": round(cxc, 2),
            "otros_in": round(otros_in, 2),
            "total_in": round(tot_in, 2),
            "gastos": round(gastos, 2),
            "prov": round(prov, 2),
            "retiros_acc": round(retiros_acc, 2),
            "otros_out": round(otros_out, 2),
            "total_out": round(tot_out, 2),
            "fx_diff": round(fx_diff, 2),
            "net_operational": round(net_op, 2),
            "net": round(net, 2)
        })

    return {"year": year, "months": matrix_data}


@router.get("/cash-flow-daily")
def get_daily_cash_flow(
    month: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["administradora", "directivo"]))
):
    year, m = map(int, month.split("-"))
    start_date = datetime.date(year, m, 1)
    if m == 12:
        end_date = datetime.date(year + 1, 1, 1) - datetime.timedelta(days=1)
    else:
        end_date = datetime.date(year, m + 1, 1) - datetime.timedelta(days=1)

    txs = db.query(Transaction).filter(
        Transaction.date >= start_date,
        Transaction.date <= end_date,
        Transaction.status != "ANULADO"
    ).order_by(Transaction.date.asc()).all()

    days_map = {}
    cur_date = start_date
    while cur_date <= end_date:
        d_key = cur_date.isoformat()
        days_map[d_key] = {
            "date": d_key,
            "day_num": cur_date.day,
            "ventas": 0.0,
            "cxc": 0.0,
            "otros_in": 0.0,
            "total_in": 0.0,
            "gastos": 0.0,
            "prov": 0.0,
            "retiros_acc": 0.0,
            "otros_out": 0.0,
            "total_out": 0.0,
            "traspasos_in": 0.0,
            "traspasos_out": 0.0,
            "fx_diff": 0.0,
            "net_operational": 0.0,
            "net": 0.0,
            "count": 0
        }
        cur_date += datetime.timedelta(days=1)

    tot_ventas = 0.0
    tot_cxc = 0.0
    tot_otros_in = 0.0
    tot_gastos = 0.0
    tot_prov = 0.0
    tot_retiros_acc = 0.0
    tot_otros_out = 0.0
    tot_traspasos_in = 0.0
    tot_traspasos_out = 0.0

    for t in txs:
        d_str = t.date.isoformat()
        if d_str in days_map:
            days_map[d_str]["count"] += 1
            if t.movement_type == "INGRESO":
                if t.subtype in ("RETENCION_CLIENTE_CXC", "CRUCE_NOTA_CREDITO"):
                    continue
                if t.subtype in ("VENTA_DIARIA", "COBRO_MIXTO_VENTA"):
                    days_map[d_str]["ventas"] += t.amount_usd
                    tot_ventas += t.amount_usd
                elif t.subtype in ("COBRO_CXC", "ABONO_CXC"):
                    days_map[d_str]["cxc"] += t.amount_usd
                    tot_cxc += t.amount_usd
                elif t.subtype == "TRASPASO_ENTRADA":
                    days_map[d_str]["traspasos_in"] += t.amount_usd
                    tot_traspasos_in += t.amount_usd
                else:
                    days_map[d_str]["otros_in"] += t.amount_usd
                    tot_otros_in += t.amount_usd
            elif t.movement_type == "EGRESO":
                if t.subtype == "GASTO_OPERATIVO":
                    days_map[d_str]["gastos"] += t.amount_usd
                    tot_gastos += t.amount_usd
                elif t.subtype == "PAGO_PROVEEDOR":
                    days_map[d_str]["prov"] += t.amount_usd
                    tot_prov += t.amount_usd
                elif t.subtype == "RETIRO_ACCIONISTA":
                    days_map[d_str]["retiros_acc"] += t.amount_usd
                    tot_retiros_acc += t.amount_usd
                elif t.subtype == "TRASPASO_SALIDA":
                    days_map[d_str]["traspasos_out"] += t.amount_usd
                    tot_traspasos_out += t.amount_usd
                else:
                    days_map[d_str]["otros_out"] += t.amount_usd
                    tot_otros_out += t.amount_usd

    result = []
    for d_str, val in sorted(days_map.items()):
        val["ventas"] = round(val["ventas"], 2)
        val["cxc"] = round(val["cxc"], 2)
        val["otros_in"] = round(val["otros_in"], 2)
        val["total_in"] = round(val["ventas"] + val["cxc"] + val["otros_in"], 2)

        val["gastos"] = round(val["gastos"], 2)
        val["prov"] = round(val["prov"], 2)
        val["retiros_acc"] = round(val["retiros_acc"], 2)
        val["otros_out"] = round(val["otros_out"], 2)
        val["total_out"] = round(val["gastos"] + val["prov"] + val["otros_out"], 2)
        
        val["fx_diff"] = round(val["traspasos_in"] - val["traspasos_out"], 2)
        val["net_operational"] = round(val["total_in"] - val["total_out"], 2)
        val["net"] = round(val["net_operational"] + val["fx_diff"] - val["retiros_acc"], 2)
        result.append(val)

    tot_fx = tot_traspasos_in - tot_traspasos_out
    tot_in_final = tot_ventas + tot_cxc + tot_otros_in
    tot_out_final = tot_gastos + tot_prov + tot_otros_out
    totals = {
        "ventas": round(tot_ventas, 2),
        "cxc": round(tot_cxc, 2),
        "otros_in": round(tot_otros_in, 2),
        "total_in": round(tot_in_final, 2),
        "gastos": round(tot_gastos, 2),
        "prov": round(tot_prov, 2),
        "retiros_acc": round(tot_retiros_acc, 2),
        "otros_out": round(tot_otros_out, 2),
        "total_out": round(tot_out_final, 2),
        "fx_diff": round(tot_fx, 2),
        "net_operational": round(tot_in_final - tot_out_final, 2),
        "net": round((tot_in_final - tot_out_final) + tot_fx - tot_retiros_acc, 2)
    }

    return {"month": month, "days": result, "totals": totals}


# -------------------------------------------------------------
# KPIS DE AUDITORÍA Y CONTROL INTERNO (EXCLUSIVO DIRECTIVO)
# -------------------------------------------------------------
@router.get("/director-kpis")
def get_director_kpis(
    month: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["directivo"]))
):
    today = datetime.date.today()
    target_month = month or today.strftime("%Y-%m")
    try:
        year, m = map(int, target_month.split("-"))
        start_date = datetime.date(year, m, 1)
        if m == 12:
            end_date = datetime.date(year + 1, 1, 1) - datetime.timedelta(days=1)
        else:
            end_date = datetime.date(year, m + 1, 1) - datetime.timedelta(days=1)
    except Exception:
        raise HTTPException(status_code=400, detail="Formato de mes inválido. Use YYYY-MM.")

    # 1. Extemporaneidad de Carga de Egresos (Lag Time)
    expenses = db.query(Transaction).filter(
        Transaction.movement_type == "EGRESO",
        Transaction.status != "ANULADO",
        Transaction.date >= start_date,
        Transaction.date <= end_date
    ).all()

    total_expenses = len(expenses)
    on_time_count = 0
    minor_lag_count = 0
    critical_lag_count = 0
    total_lag_days = 0
    extemporaneous_samples = []

    for t in expenses:
        if t.created_at:
            created_d = t.created_at.date() if isinstance(t.created_at, datetime.datetime) else t.created_at
            lag = (created_d - t.date).days
        else:
            lag = 0
        
        if lag < 0:
            lag = 0
            
        total_lag_days += lag
        if lag == 0:
            on_time_count += 1
        elif 1 <= lag <= 3:
            minor_lag_count += 1
        else:
            critical_lag_count += 1

        if lag > 0:
            extemporaneous_samples.append({
                "id": t.id,
                "date": str(t.date),
                "created_at": t.created_at.strftime("%Y-%m-%d %H:%M") if t.created_at else "",
                "lag_days": lag,
                "beneficiary": t.beneficiary or t.client_name or "Sin Beneficiario",
                "subtype": (t.subtype or "").replace("_", " "),
                "amount_usd": round(t.amount_usd, 2)
            })

    extemporaneous_samples.sort(key=lambda x: x["lag_days"], reverse=True)
    avg_lag_days = round(total_lag_days / total_expenses, 1) if total_expenses > 0 else 0.0
    on_time_rate = round((on_time_count / total_expenses) * 100, 1) if total_expenses > 0 else 100.0

    # 2. Control y Exactitud de Cuadres de Caja (por Turno y Cajera)
    closes = db.query(DailyCashClose).filter(
        DailyCashClose.date >= start_date,
        DailyCashClose.date <= end_date
    ).order_by(DailyCashClose.date.desc()).all()

    total_closes = len(closes)
    clean_closes = 0
    shortage_closes = 0
    surplus_closes = 0
    total_shortage_usd = 0.0
    total_surplus_usd = 0.0
    cashier_map = {}

    for c in closes:
        diff = round(float(c.difference_usd or 0.0), 2)
        c_name = (c.cajero_name or "Cajero No Identificado").strip()
        
        if c_name not in cashier_map:
            cashier_map[c_name] = {
                "cashier_name": c_name,
                "total_closes": 0,
                "clean_closes": 0,
                "discrepancy_closes": 0,
                "net_shortage_usd": 0.0,
                "net_surplus_usd": 0.0
            }
        
        cashier_map[c_name]["total_closes"] += 1

        if abs(diff) < 0.01:
            clean_closes += 1
            cashier_map[c_name]["clean_closes"] += 1
        elif diff < 0:
            shortage_closes += 1
            abs_diff = abs(diff)
            total_shortage_usd += abs_diff
            cashier_map[c_name]["discrepancy_closes"] += 1
            cashier_map[c_name]["net_shortage_usd"] += abs_diff
        else:
            surplus_closes += 1
            total_surplus_usd += diff
            cashier_map[c_name]["discrepancy_closes"] += 1
            cashier_map[c_name]["net_surplus_usd"] += diff

    cashier_performance = list(cashier_map.values())
    for cp in cashier_performance:
        cp["net_shortage_usd"] = round(cp["net_shortage_usd"], 2)
        cp["net_surplus_usd"] = round(cp["net_surplus_usd"], 2)
        cp["clean_rate"] = round((cp["clean_closes"] / cp["total_closes"]) * 100, 1) if cp["total_closes"] > 0 else 100.0

    cashier_performance.sort(key=lambda x: x["discrepancy_closes"], reverse=True)
    accuracy_rate = round((clean_closes / total_closes) * 100, 1) if total_closes > 0 else 100.0

    # 3. Diferencial Cambiario y Retiros de Socios
    traspasos_out_usd = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
        Transaction.subtype == "TRASPASO_SALIDA",
        Transaction.status != "ANULADO",
        Transaction.date >= start_date,
        Transaction.date <= end_date
    ).scalar()

    traspasos_in_usd = db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
        Transaction.subtype == "TRASPASO_ENTRADA",
        Transaction.status != "ANULADO",
        Transaction.date >= start_date,
        Transaction.date <= end_date
    ).scalar()
    fx_diff_usd = round(traspasos_in_usd - traspasos_out_usd, 2)

    retiros_acc = db.query(Transaction).filter(
        Transaction.movement_type == "EGRESO",
        Transaction.subtype == "RETIRO_ACCIONISTA",
        Transaction.status != "ANULADO",
        Transaction.date >= start_date,
        Transaction.date <= end_date
    ).all()
    total_retiros_usd = round(sum(t.amount_usd for t in retiros_acc), 2)
    retiros_count = len(retiros_acc)

    # 4. KPI de Cobranzas CxC y Mix de Moneda (Cobranza Cartera Antigua vs Mes & Días DSO)
    cxc_payments = db.query(Transaction).filter(
        Transaction.movement_type == "INGRESO",
        Transaction.subtype.in_(["COBRO_CXC", "ABONO_CXC"]),
        Transaction.status != "ANULADO",
        Transaction.date >= start_date,
        Transaction.date <= end_date
    ).all()

    total_cxc_usd = 0.0
    prior_months_cxc_usd = 0.0
    current_month_cxc_usd = 0.0
    total_cxc_days_weighted = 0.0
    total_cxc_days_count = 0

    cxc_ves_orig = 0.0
    cxc_ves_usd = 0.0
    cxc_usd_direct = 0.0

    for p in cxc_payments:
        amt = float(p.amount_usd or 0.0)
        total_cxc_usd += amt
        
        # Mix de moneda de cobro
        if p.currency == "VES":
            cxc_ves_orig += float(p.amount_original or 0.0)
            cxc_ves_usd += amt
        else:
            cxc_usd_direct += amt

        # Análisis de Cartera Antigua vs Mes Corriente
        if p.parent_transaction_id:
            parent = db.query(Transaction).filter(Transaction.id == p.parent_transaction_id).first()
            if parent and parent.date:
                if parent.date < start_date:
                    prior_months_cxc_usd += amt
                else:
                    current_month_cxc_usd += amt

                diff_days = max(0, (p.date - parent.date).days)
                total_cxc_days_weighted += (diff_days * amt)
                total_cxc_days_count += 1
            else:
                current_month_cxc_usd += amt
        else:
            current_month_cxc_usd += amt

    avg_dso_days = round(total_cxc_days_weighted / total_cxc_usd, 1) if total_cxc_usd > 0 else 0.0
    prior_months_pct = round((prior_months_cxc_usd / total_cxc_usd) * 100, 1) if total_cxc_usd > 0 else 0.0
    cxc_ves_pct = round((cxc_ves_usd / total_cxc_usd) * 100, 1) if total_cxc_usd > 0 else 0.0
    cxc_usd_pct = round((cxc_usd_direct / total_cxc_usd) * 100, 1) if total_cxc_usd > 0 else 0.0

    # 5. KPI de Pagos a Proveedores y Tiempo de Pago (DPO)
    supplier_payments = db.query(Transaction).filter(
        Transaction.movement_type == "EGRESO",
        Transaction.subtype == "PAGO_PROVEEDOR",
        Transaction.status != "ANULADO",
        Transaction.date >= start_date,
        Transaction.date <= end_date
    ).all()

    total_supp_paid_usd = 0.0
    total_dpo_days_weighted = 0.0
    supp_invoiced_count = 0

    for sp in supplier_payments:
        amt = float(sp.amount_usd or 0.0)
        total_supp_paid_usd += amt
        if sp.invoice_date:
            days_credit = max(0, (sp.date - sp.invoice_date).days)
            total_dpo_days_weighted += (days_credit * amt)
            supp_invoiced_count += 1

    avg_dpo_days = round(total_dpo_days_weighted / total_supp_paid_usd, 1) if (total_supp_paid_usd > 0 and supp_invoiced_count > 0) else 0.0

    # 6. KPI de Correcciones y Errores Operativos (Egresos y Pagos Editados)
    audit_start_dt = datetime.datetime.combine(start_date, datetime.time.min)
    audit_end_dt = datetime.datetime.combine(end_date, datetime.time.max) + datetime.timedelta(hours=5)
    
    correction_logs = db.query(AuditLog).filter(
        AuditLog.action.in_(["CORRECCION_EMERGENCIA_EGRESO", "UPDATE_TRANSACTION"]),
        AuditLog.timestamp >= audit_start_dt,
        AuditLog.timestamp <= audit_end_dt
    ).order_by(AuditLog.timestamp.desc()).all()

    corrections_by_user = {}
    corrections_list = []
    for log in correction_logs:
        u = log.username or "Desconocido"
        corrections_by_user[u] = corrections_by_user.get(u, 0) + 1
        
        raw_det = log.details_json
        det = {}
        if isinstance(raw_det, str):
            try:
                import json
                det = json.loads(raw_det)
            except Exception:
                det = {}
        elif isinstance(raw_det, dict):
            det = raw_det
        
        reason = det.get("reason", "Corrección operativa")
        prev = det.get("previous", {})
        changes = det.get("changes", {})
        
        prev_amt = prev.get("amount_original", None)
        new_amt = changes.get("amount_original", prev_amt)
        curr = changes.get("currency", prev.get("currency", "USD"))
        
        corrections_list.append({
            "id": log.id,
            "timestamp": log.timestamp.strftime("%Y-%m-%d %H:%M:%S") if log.timestamp else "",
            "username": u,
            "entity_id": log.entity_id,
            "action": log.action,
            "reason": reason,
            "prev_amount": prev_amt,
            "new_amount": new_amt,
            "currency": curr,
            "beneficiary": changes.get("beneficiary", prev.get("beneficiary", "")),
            "reference": changes.get("reference_number", prev.get("reference_number", ""))
        })

    operational_corrections_kpi = {
        "total_count": len(correction_logs),
        "by_user": [{"username": k, "count": v} for k, v in corrections_by_user.items()],
        "recent_corrections": corrections_list[:20]
    }

    return {
        "month": target_month,
        "period_label": f"{start_date.strftime('%d/%m/%Y')} al {end_date.strftime('%d/%m/%Y')}",
        "lag_kpi": {
            "total_expenses": total_expenses,
            "on_time_count": on_time_count,
            "minor_lag_count": minor_lag_count,
            "critical_lag_count": critical_lag_count,
            "on_time_rate": on_time_rate,
            "avg_lag_days": avg_lag_days,
            "extemporaneous_samples": extemporaneous_samples[:8]
        },
        "cash_close_kpi": {
            "total_closes": total_closes,
            "clean_closes": clean_closes,
            "shortage_closes": shortage_closes,
            "surplus_closes": surplus_closes,
            "total_shortage_usd": round(total_shortage_usd, 2),
            "total_surplus_usd": round(total_surplus_usd, 2),
            "accuracy_rate": accuracy_rate,
            "cashier_performance": cashier_performance
        },
        "financial_kpi": {
            "fx_differential_usd": fx_diff_usd,
            "total_shareholder_withdrawals_usd": total_retiros_usd,
            "shareholder_withdrawals_count": retiros_count
        },
        "cxc_kpi": {
            "total_collected_usd": round(total_cxc_usd, 2),
            "prior_months_usd": round(prior_months_cxc_usd, 2),
            "current_month_usd": round(current_month_cxc_usd, 2),
            "prior_months_pct": prior_months_pct,
            "avg_dso_days": avg_dso_days,
            "currency_mix": {
                "ves_orig": round(cxc_ves_orig, 2),
                "ves_usd": round(cxc_ves_usd, 2),
                "ves_pct": cxc_ves_pct,
                "usd_direct": round(cxc_usd_direct, 2),
                "usd_pct": cxc_usd_pct
            }
        },
        "supplier_dpo_kpi": {
            "total_paid_usd": round(total_supp_paid_usd, 2),
            "payments_count": len(supplier_payments),
            "avg_dpo_days": avg_dpo_days,
            "invoiced_count": supp_invoiced_count
        },
        "operational_corrections_kpi": operational_corrections_kpi
    }


@router.get("/daily-closing")
def get_daily_closing_report(
    date: Optional[str] = Query(None, description="Fecha YYYY-MM-DD"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["cajera", "administradora", "directivo"]))
):
    """Reporte Ejecutivo Diario (One-Page Diario) de Tesorería y Caja."""
    if date:
        try:
            target_date = datetime.date.fromisoformat(date)
        except ValueError:
            raise HTTPException(status_code=400, detail="Formato de fecha inválido. Use YYYY-MM-DD.")
    else:
        target_date = datetime.date.today()

    from core.bcv import resolve_effective_bcv_rate
    bcv_info = resolve_effective_bcv_rate(db)
    bcv_rate = float(bcv_info.get("rate") or 881.8769)

    txs = db.query(Transaction).filter(
        Transaction.date == target_date,
        Transaction.status != "ANULADO"
    ).all()

    accounts = db.query(TreasuryAccount).all()
    acc_map = {a.id: a for a in accounts}

    ventas_usd = 0.0
    cobros_cxc_usd = 0.0
    otros_inflows_usd = 0.0
    pago_proveedores_usd = 0.0
    gastos_operativos_usd = 0.0
    otros_outflows_usd = 0.0
    accounts_summary = {}
    count_transactions = 0

    for t in txs:
        acc = acc_map.get(t.account_id)
        acc_type = (acc.account_type or "").upper() if acc else ""
        is_virtual = (
            t.subtype in ("RETENCION_CLIENTE_CXC", "CRUCE_NOTA_CREDITO")
            or acc_type in ("CXC", "RETENCION_CLIENTE", "OTRO")
        )
        if is_virtual:
            continue

        count_transactions += 1
        amt_usd = float(t.amount_usd or 0.0)
        amt_orig = float(t.amount_original or 0.0)

        if t.movement_type == "INGRESO":
            if t.subtype in ("VENTA_DIARIA", "COBRO_MIXTO_VENTA"):
                ventas_usd += amt_usd
            elif t.subtype in ("COBRO_CXC", "ABONO_CXC"):
                cobros_cxc_usd += amt_usd
            elif t.subtype != "TRASPASO_ENTRADA":
                otros_inflows_usd += amt_usd
        elif t.movement_type == "EGRESO":
            if t.subtype == "PAGO_PROVEEDOR":
                pago_proveedores_usd += amt_usd
            elif t.subtype == "GASTO_OPERATIVO":
                gastos_operativos_usd += amt_usd
            elif t.subtype != "TRASPASO_SALIDA":
                otros_outflows_usd += amt_usd

        if acc:
            if acc.name not in accounts_summary:
                accounts_summary[acc.name] = {
                    "currency": acc.currency,
                    "ingresos": 0.0,
                    "egresos": 0.0,
                    "neto": 0.0
                }
            if t.movement_type == "INGRESO":
                accounts_summary[acc.name]["ingresos"] += amt_orig
            elif t.movement_type == "EGRESO":
                accounts_summary[acc.name]["egresos"] += amt_orig

    for summary in accounts_summary.values():
        summary["ingresos"] = round(summary["ingresos"], 2)
        summary["egresos"] = round(summary["egresos"], 2)
        summary["neto"] = round(summary["ingresos"] - summary["egresos"], 2)

    total_inflows_usd = round(ventas_usd + cobros_cxc_usd + otros_inflows_usd, 2)
    total_outflows_usd = round(pago_proveedores_usd + gastos_operativos_usd + otros_outflows_usd, 2)

    return {
        "date": target_date.isoformat(),
        "bcv_rate": bcv_rate,
        "count_transactions": count_transactions,
        "total_inflows_usd": total_inflows_usd,
        "total_outflows_usd": total_outflows_usd,
        "net_day_usd": round(total_inflows_usd - total_outflows_usd, 2),
        "inflows_breakdown": {
            "ventas_usd": round(ventas_usd, 2),
            "cobros_cxc_usd": round(cobros_cxc_usd, 2),
            "otros_inflows_usd": round(otros_inflows_usd, 2),
        },
        "outflows_breakdown": {
            "pago_proveedores_usd": round(pago_proveedores_usd, 2),
            "gastos_operativos_usd": round(gastos_operativos_usd, 2),
            "otros_outflows_usd": round(otros_outflows_usd, 2),
        },
        "accounts_summary": accounts_summary
    }
