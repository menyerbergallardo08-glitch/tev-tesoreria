import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session
from sqlalchemy import text, func, or_
from database import get_db
from models import Transaction, TreasuryAccount, SystemSetting, User
from core.security import get_current_user, require_roles
from schemas.transactions import TransactionCreate, TransferCreate, TransactionUpdate, BatchExpenseCreate
from core.audit import record_audit

router = APIRouter(prefix="/api/transactions", tags=["Transacciones de Tesorería"])

def _apply_date_filters(q, date: Optional[datetime.date], month: Optional[str], date_from: Optional[datetime.date], date_to: Optional[datetime.date]):
    if date_from or date_to:
        if date_from:
            q = q.filter(Transaction.date >= date_from)
        if date_to:
            q = q.filter(Transaction.date <= date_to)
    elif date:
        q = q.filter(Transaction.date == date)
    elif month:
        try:
            year, m = map(int, month.split("-"))
            start_date = datetime.date(year, m, 1)
            if m == 12:
                end_date = datetime.date(year + 1, 1, 1) - datetime.timedelta(days=1)
            else:
                end_date = datetime.date(year, m + 1, 1) - datetime.timedelta(days=1)
            q = q.filter(Transaction.date >= start_date, Transaction.date <= end_date)
        except Exception:
            pass
    return q

@router.get("")
def list_transactions(
    date: Optional[datetime.date] = None,
    month: Optional[str] = None,
    date_from: Optional[datetime.date] = None,
    date_to: Optional[datetime.date] = None,
    movement_type: Optional[str] = None,
    subtype: Optional[str] = None,
    account_id: Optional[int] = None,
    category_id: Optional[int] = None,
    category_ids: Optional[str] = None,
    beneficiaries: Optional[str] = None,
    status_filter: Optional[str] = None,
    limit: int = 200,
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    q = db.query(Transaction)
    q = _apply_date_filters(q, date, month, date_from, date_to)

    if current_user.role == "cajera":
        q = q.filter(Transaction.subtype != "RETIRO_ACCIONISTA")

    if movement_type:
        q = q.filter(Transaction.movement_type == movement_type)
    if subtype:
        q = q.filter(Transaction.subtype == subtype)
    if account_id:
        q = q.filter(Transaction.account_id == account_id)
    if category_id:
        q = q.filter(Transaction.category_id == category_id)
    if category_ids:
        cat_id_list = [int(x.strip()) for x in category_ids.split(",") if x.strip().isdigit()]
        if cat_id_list:
            q = q.filter(Transaction.category_id.in_(cat_id_list), Transaction.subtype == "GASTO_OPERATIVO")
    if beneficiaries:
        ben_list = [b.strip() for b in beneficiaries.split("||") if b.strip()]
        if ben_list:
            q = q.filter(or_(*[Transaction.beneficiary.ilike(f"%{b}%") for b in ben_list]))
    if status_filter:
        q = q.filter(Transaction.status == status_filter)

    total = q.count()
    txs = q.order_by(Transaction.date.desc(), Transaction.id.desc()).offset(offset).limit(limit).all()

    items = []
    for t in txs:
        items.append({
            "id": t.id,
            "date": t.date.isoformat(),
            "created_at": t.created_at.strftime("%Y-%m-%d %H:%M:%S") if t.created_at else "",
            "movement_type": t.movement_type,
            "subtype": t.subtype,
            "account_id": t.account_id,
            "account_name": t.account.name if t.account else "",
            "destination_account_id": t.destination_account_id,
            "destination_account_name": t.destination_account.name if t.destination_account else None,
            "category_id": t.category_id,
            "category_name": t.category.name if t.category else None,
            "category_code": t.category.code if t.category else None,
            "amount_original": round(t.amount_original, 2),
            "currency": t.currency,
            "exchange_rate": round(t.exchange_rate, 2),
            "amount_usd": round(t.amount_usd, 2),
            "reference_number": t.reference_number,
            "doc_type": t.doc_type,
            "doc_number": t.doc_number,
            "invoice_date": t.invoice_date.isoformat() if t.invoice_date else None,
            "client_rif": t.client_rif,
            "tax_retention_amount": round(float(t.tax_retention_amount or 0.0), 2),
            "tax_retention_proof": t.tax_retention_proof or "",
            "beneficiary": t.beneficiary,
            "description": t.description,
            "status": t.status,
            "created_by": t.creator.full_name if t.creator else "Sistema",
            "verified_by": t.verifier.full_name if t.verifier else None
        })

    return {"total": total, "items": items}


@router.get("/outflows-summary")
def get_outflows_summary(
    date: Optional[datetime.date] = None,
    month: Optional[str] = None,
    date_from: Optional[datetime.date] = None,
    date_to: Optional[datetime.date] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Resumen de Gastos Operativos y Pagos a Proveedores por día, mes completo o rango de fechas (accesible a cajera, administradora y directivo)."""
    if not date and not month and not date_from and not date_to:
        month = datetime.date.today().strftime("%Y-%m")

    period_label = ""
    if date_from or date_to:
        f_lbl = date_from.strftime("%d/%m/%Y") if date_from else "Inicio"
        t_lbl = date_to.strftime("%d/%m/%Y") if date_to else "Hoy"
        period_label = f"Del {f_lbl} al {t_lbl}"
    elif date:
        period_label = f"Día {date.strftime('%d/%m/%Y')}"
    elif month:
        try:
            year, m = map(int, month.split("-"))
            start_d = datetime.date(year, m, 1)
            end_d = (datetime.date(year + 1, 1, 1) if m == 12 else datetime.date(year, m + 1, 1)) - datetime.timedelta(days=1)
            period_label = f"Mes {month} ({start_d.strftime('%d/%m/%Y')} al {end_d.strftime('%d/%m/%Y')})"
        except Exception:
            period_label = f"Mes {month}"

    base_q = db.query(Transaction).filter(
        Transaction.movement_type == "EGRESO",
        Transaction.status != "ANULADO",
        Transaction.subtype != "TRASPASO_SALIDA"
    )
    if current_user.role == "cajera":
        base_q = base_q.filter(Transaction.subtype != "RETIRO_ACCIONISTA")

    base_q = _apply_date_filters(base_q, date, month, date_from, date_to)

    gastos_row = base_q.filter(Transaction.subtype == "GASTO_OPERATIVO").with_entities(
        func.coalesce(func.sum(Transaction.amount_usd), 0.0),
        func.count(Transaction.id)
    ).first()
    gastos_usd = float(gastos_row[0] or 0.0)
    gastos_count = int(gastos_row[1] or 0)

    prov_row = base_q.filter(Transaction.subtype == "PAGO_PROVEEDOR").with_entities(
        func.coalesce(func.sum(Transaction.amount_usd), 0.0),
        func.count(Transaction.id)
    ).first()
    prov_usd = float(prov_row[0] or 0.0)
    prov_count = int(prov_row[1] or 0)

    otros_row = base_q.filter(Transaction.subtype.notin_(["GASTO_OPERATIVO", "PAGO_PROVEEDOR"])).with_entities(
        func.coalesce(func.sum(Transaction.amount_usd), 0.0),
        func.count(Transaction.id)
    ).first()
    otros_usd = float(otros_row[0] or 0.0)
    otros_count = int(otros_row[1] or 0)

    return {
        "period_label": period_label,
        "gastos_operativos_usd": round(gastos_usd, 2),
        "gastos_operativos_count": gastos_count,
        "pagos_proveedores_usd": round(prov_usd, 2),
        "pagos_proveedores_count": prov_count,
        "otros_egresos_usd": round(otros_usd, 2),
        "otros_egresos_count": otros_count,
        "total_egresos_usd": round(gastos_usd + prov_usd + otros_usd, 2),
        "total_egresos_count": gastos_count + prov_count + otros_count
    }

@router.post("")
def create_transaction(
    tx_in: TransactionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if tx_in.amount_original <= 0:
        raise HTTPException(status_code=400, detail="El monto debe ser mayor a cero.")

    # 1. Restricción para cajeras: No pueden hacer cambios de divisas ni traspasos
    if current_user.role == "cajera" and (tx_in.subtype == "CAMBIO_DIVISAS" or tx_in.movement_type in ["TRASPASO", "TRANSFERENCIA"]):
        raise HTTPException(status_code=403, detail="Los usuarios de caja no tienen permiso para registrar cambios de divisas ni traspasos.")

    account = db.query(TreasuryAccount).filter(TreasuryAccount.id == tx_in.account_id).first()
    if not account:
        raise HTTPException(status_code=400, detail="La cuenta de tesorería seleccionada no existe.")

    # 2. Restricción Cashea: Solo para ingresos
    if (getattr(account, 'only_income', False) or 'CASHEA' in account.name.upper()) and tx_in.movement_type == "EGRESO":
        raise HTTPException(status_code=400, detail=f"La cuenta '{account.name}' está configurada exclusivamente para registrar INGRESOS.")

    # Bloqueo atómico contra carreras concurrentes en la misma cuenta y fecha
    clean_ref = (tx_in.reference_number or "").strip()
    if db.bind.dialect.name == 'postgresql':
        lock_str = f"tx_{current_user.branch_id}_{account.id}_{tx_in.date}_{clean_ref.upper() if clean_ref else tx_in.amount_original}"
        import zlib
        lock_id = zlib.crc32(lock_str.encode('utf-8')) & 0x7FFFFFFF
        db.execute(text("SELECT pg_advisory_xact_lock(:lid)"), {"lid": lock_id})

    # Control inteligente de duplicados por referencia bancaria (mismo origen y tipo de movimiento)
    generic_refs = {"0", "00", "000", "0000", "S/R", "N/A", "NA", "SIN REF", "SIN REFERENCIA", "EFECTIVO", "PAGO", "MANUAL"}
    if clean_ref and len(clean_ref) > 3 and tx_in.subtype != "VENTA_DIARIA" and clean_ref.upper() not in generic_refs:
        dup = db.query(Transaction).filter(
            Transaction.account_id == account.id,
            Transaction.movement_type == tx_in.movement_type,
            Transaction.reference_number.ilike(clean_ref),
            Transaction.status != "ANULADO"
        ).first()
        if dup:
            acc_name = dup.account.name if dup.account else "Desconocida"
            raise HTTPException(
                status_code=400,
                detail=f"¡ALERTA DE PAGO DUPLICADO! La referencia bancaria '{clean_ref}' ya fue registrada en '{acc_name}' el {dup.date} por ${dup.amount_usd:.2f} (Beneficiario: {dup.beneficiary}). Verifique para evitar pagos duplicados."
            )

    # 3. Tasa BCV Oficial Obligatoria (salvo cambio de divisas que es negociado)
    bcv_setting = db.query(SystemSetting).filter(SystemSetting.key.in_(['tasa_bcv', 'bcv_rate'])).order_by(SystemSetting.id.desc()).first()
    active_bcv = float(bcv_setting.value) if (bcv_setting and bcv_setting.value and float(bcv_setting.value) > 100) else 881.0664

    if tx_in.currency == "VES":
        if tx_in.exchange_rate and tx_in.exchange_rate > 1.0:
            rate = tx_in.exchange_rate
        else:
            rate = active_bcv
            
        if tx_in.amount_usd and tx_in.amount_usd > 0:
            calc_usd = round(tx_in.amount_usd, 2)
        else:
            calc_usd = round(tx_in.amount_original / rate, 2)
    elif tx_in.currency in ["USD", "USDT"]:
        calc_usd = round(tx_in.amount_original, 2)
        rate = round(float(tx_in.exchange_rate), 4) if (tx_in.exchange_rate and tx_in.exchange_rate > 1.0) else 1.0
    else:
        calc_usd = tx_in.amount_usd or tx_in.amount_original
        rate = tx_in.exchange_rate or 1.0

    if tx_in.subtype == "GASTO_OPERATIVO" and not tx_in.category_id:
        raise HTTPException(status_code=400, detail="Para un gasto operativo debe seleccionar la Partida Presupuestaria correspondiente.")

    # Adaptación para Venta Diaria
    benef = tx_in.beneficiary.strip() if tx_in.beneficiary else ""
    desc = tx_in.description.strip() if tx_in.description else ""
    if tx_in.subtype == "VENTA_DIARIA":
        if not benef:
            benef = "Ventas Mostrador - Tienda Valencia"
        if not desc:
            desc = f"Cierre de ventas del día ({account.name})"

    # Normalizar movement_type si el frontend envió TRANSFERENCIA
    mov_type = "TRASPASO" if tx_in.movement_type == "TRANSFERENCIA" else tx_in.movement_type

    # Control anti-doble clic / ráfaga (< 4 segundos para mismo usuario, cuenta y monto)
    recent_cutoff = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) - datetime.timedelta(seconds=4)
    burst_dup = db.query(Transaction).filter(
        Transaction.account_id == account.id,
        Transaction.movement_type == mov_type,
        Transaction.amount_original == tx_in.amount_original,
        Transaction.created_by_id == current_user.id,
        Transaction.created_at >= recent_cutoff,
        Transaction.status != "ANULADO"
    ).first()
    if burst_dup:
        raise HTTPException(
            status_code=409,
            detail=f"Reintento rápido bloqueado: Ya se registró este movimiento por {tx_in.currency} {tx_in.amount_original} hace menos de 4 segundos (ID #{burst_dup.id})."
        )

    tx = Transaction(
        branch_id=current_user.branch_id,
        date=tx_in.date,
        movement_type=mov_type,
        subtype=tx_in.subtype,
        account_id=account.id,
        destination_account_id=tx_in.destination_account_id,
        category_id=tx_in.category_id if tx_in.subtype == "GASTO_OPERATIVO" else None,
        amount_original=tx_in.amount_original,
        currency=tx_in.currency,
        exchange_rate=rate,
        amount_usd=calc_usd,
        reference_number=tx_in.reference_number.strip() if tx_in.reference_number else "",
        beneficiary=benef,
        description=desc,
        doc_type=tx_in.doc_type or "FACTURA_FISCAL",
        doc_number=tx_in.doc_number.strip() if tx_in.doc_number else "",
        invoice_date=tx_in.invoice_date,
        is_credit=tx_in.is_credit or False,
        credit_status="PENDIENTE" if tx_in.is_credit else "PAGADO",
        tax_retention_amount=tx_in.tax_retention_amount or 0.0,
        tax_retention_proof=tx_in.tax_retention_proof.strip() if tx_in.tax_retention_proof else "",
        pos_terminal=tx_in.pos_terminal.strip() if tx_in.pos_terminal else "",
        pos_lot_number=tx_in.pos_lot_number.strip() if tx_in.pos_lot_number else "",
        status="REGISTRADO",
        created_by_id=current_user.id
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)

    return {
        "success": True,
        "message": "Movimiento registrado con éxito",
        "id": tx.id,
        "amount_usd": tx.amount_usd,
        "exchange_rate": tx.exchange_rate
    }

@router.post("/batch-expense")
def create_batch_expense(
    batch_in: BatchExpenseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if not batch_in.payments:
        raise HTTPException(status_code=400, detail="Debe incluir al menos un tramo de pago.")
    if batch_in.total_invoice_usd <= 0:
        raise HTTPException(status_code=400, detail="El monto global a pagar debe ser mayor a cero.")
    if batch_in.subtype == "GASTO_OPERATIVO" and not batch_in.category_id:
        raise HTTPException(status_code=400, detail="Para un gasto operativo debe seleccionar la Partida Presupuestaria correspondiente.")

    bcv_setting = db.query(SystemSetting).filter(SystemSetting.key.in_(['tasa_bcv', 'bcv_rate'])).order_by(SystemSetting.id.desc()).first()
    active_bcv = float(bcv_setting.value) if (bcv_setting and bcv_setting.value and float(bcv_setting.value) > 100) else 881.0664

    generic_refs = {"0", "00", "000", "0000", "S/R", "N/A", "NA", "SIN REF", "SIN REFERENCIA", "EFECTIVO", "PAGO", "MANUAL"}
    total_paid_usd = 0.0
    tx_objects = []
    n_legs = len(batch_in.payments)
    base_desc = (batch_in.description or "").strip()
    benef = (batch_in.beneficiary or "").strip()

    for idx, leg in enumerate(batch_in.payments, start=1):
        if leg.amount_original <= 0:
            raise HTTPException(status_code=400, detail=f"El monto del tramo #{idx} debe ser mayor a cero.")

        account = db.query(TreasuryAccount).filter(TreasuryAccount.id == leg.account_id).first()
        if not account:
            raise HTTPException(status_code=400, detail=f"La cuenta del tramo #{idx} no existe.")
        if getattr(account, 'only_income', False) or 'CASHEA' in account.name.upper():
            raise HTTPException(status_code=400, detail=f"La cuenta '{account.name}' es exclusiva para INGRESOS.")

        clean_ref = (leg.reference_number or "").strip()
        if clean_ref and len(clean_ref) > 3 and clean_ref.upper() not in generic_refs:
            dup = db.query(Transaction).filter(
                Transaction.account_id == account.id,
                Transaction.movement_type == "EGRESO",
                Transaction.reference_number.ilike(clean_ref),
                Transaction.status != "ANULADO"
            ).first()
            if dup:
                raise HTTPException(
                    status_code=400,
                    detail=f"¡ALERTA DE PAGO DUPLICADO! La referencia '{clean_ref}' ya fue registrada en '{account.name}' el {dup.date} por ${dup.amount_usd:.2f}."
                )

        if account.currency == "VES":
            rate = leg.exchange_rate if (leg.exchange_rate and leg.exchange_rate > 1.0) else active_bcv
            calc_usd = round(leg.amount_usd, 2) if (leg.amount_usd and leg.amount_usd > 0) else round(leg.amount_original / rate, 2)
        else:
            rate = 1.0
            calc_usd = round(leg.amount_original, 2)

        total_paid_usd += calc_usd
        leg_tag = f"[Pago Múltiple {idx}/{n_legs}]" if n_legs > 1 else ""
        leg_desc = f"{base_desc} {leg_tag}".strip()

        tx_objects.append(Transaction(
            branch_id=current_user.branch_id,
            date=batch_in.date,
            movement_type="EGRESO",
            subtype=batch_in.subtype,
            account_id=account.id,
            category_id=batch_in.category_id if batch_in.subtype == "GASTO_OPERATIVO" else None,
            amount_original=leg.amount_original,
            currency=account.currency,
            exchange_rate=rate,
            amount_usd=calc_usd,
            reference_number=clean_ref,
            beneficiary=benef,
            description=leg_desc,
            doc_type=batch_in.doc_type or "FACTURA_FISCAL",
            doc_number=batch_in.doc_number.strip() if batch_in.doc_number else "",
            invoice_date=batch_in.invoice_date,
            is_credit=False,
            credit_status="PAGADO",
            tax_retention_amount=(batch_in.tax_retention_amount or 0.0) if idx == 1 else 0.0,
            tax_retention_proof=(batch_in.tax_retention_proof.strip() if batch_in.tax_retention_proof else "") if idx == 1 else "",
            status="REGISTRADO",
            created_by_id=current_user.id
        ))

    if abs(total_paid_usd - batch_in.total_invoice_usd) > 0.05:
        raise HTTPException(
            status_code=400,
            detail=f"La suma de los pagos (${total_paid_usd:.2f}) no coincide con el monto global a pagar (${batch_in.total_invoice_usd:.2f})."
        )

    for tx in tx_objects:
        db.add(tx)
    db.commit()
    for tx in tx_objects:
        db.refresh(tx)

    return {
        "success": True,
        "message": f"{len(tx_objects)} pagos registrados con éxito",
        "count": len(tx_objects),
        "ids": [tx.id for tx in tx_objects],
        "total_usd": round(total_paid_usd, 2)
    }

@router.post("/transfer")
def create_transfer(
    trans_in: TransferCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if trans_in.origin_account_id == trans_in.destination_account_id:
        raise HTTPException(status_code=400, detail="La cuenta de origen y destino no pueden ser la misma.")
    if trans_in.amount_origin <= 0 or trans_in.amount_destination <= 0:
        raise HTTPException(status_code=400, detail="Los montos deben ser mayores a cero.")

    acc_orig = db.query(TreasuryAccount).filter(TreasuryAccount.id == trans_in.origin_account_id).first()
    acc_dest = db.query(TreasuryAccount).filter(TreasuryAccount.id == trans_in.destination_account_id).first()
    if not acc_orig or not acc_dest:
        raise HTTPException(status_code=400, detail="Una de las cuentas seleccionadas no existe.")

    rate = trans_in.exchange_rate if trans_in.exchange_rate > 0 else 1.0

    if acc_orig.currency in ["USD", "USDT"]:
        orig_usd = trans_in.amount_origin
    else:
        orig_usd = round(trans_in.amount_origin / rate, 2)

    if acc_dest.currency in ["USD", "USDT"]:
        dest_usd = trans_in.amount_destination
    else:
        dest_usd = round(trans_in.amount_destination / rate, 2)

    # 1. Asiento 1: Egreso de Cuenta Origen
    tx_out = Transaction(
        branch_id=current_user.branch_id,
        date=trans_in.date,
        movement_type="EGRESO",
        subtype="TRASPASO_SALIDA",
        account_id=acc_orig.id,
        destination_account_id=acc_dest.id,
        amount_original=trans_in.amount_origin,
        currency=acc_orig.currency,
        exchange_rate=rate,
        amount_usd=orig_usd,
        reference_number=trans_in.reference_number or "",
        beneficiary=f"Hacia: {acc_dest.name}",
        description=f"Salida por Traspaso/Cambio hacia {acc_dest.name}. {trans_in.description or ''}".strip(),
        status="REGISTRADO",
        created_by_id=current_user.id
    )
    db.add(tx_out)

    # 2. Asiento 2: Ingreso a Cuenta Destino (Partida Doble)
    tx_in = Transaction(
        branch_id=current_user.branch_id,
        date=trans_in.date,
        movement_type="INGRESO",
        subtype="TRASPASO_ENTRADA",
        account_id=acc_dest.id,
        destination_account_id=acc_orig.id,
        amount_original=trans_in.amount_destination,
        currency=acc_dest.currency,
        exchange_rate=rate,
        amount_usd=dest_usd,
        reference_number=trans_in.reference_number or "",
        beneficiary=f"Desde: {acc_orig.name}",
        description=f"Entrada por Traspaso/Cambio desde {acc_orig.name}. {trans_in.description or ''}".strip(),
        status="REGISTRADO",
        created_by_id=current_user.id
    )
    db.add(tx_in)
    db.commit()

    return {
        "success": True,
        "message": f"Traspaso de fondos registrado con éxito: {trans_in.amount_origin} {acc_orig.currency} -> {trans_in.amount_destination} {acc_dest.currency}",
        "out_id": tx_out.id,
        "in_id": tx_in.id
    }

@router.patch("/{id}/verify")
def verify_transaction(
    id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["administradora", "directivo"]))
):
    tx = db.query(Transaction).filter(Transaction.id == id).first()
    if not tx:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado")
    tx.status = "VERIFICADO"
    tx.verified_by_id = current_user.id
    db.commit()
    return {"success": True, "message": f"Movimiento #{id} marcado como VERIFICADO"}

@router.post("/purge-voided")
def purge_voided_transactions(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["administradora", "directivo"]))
):
    voided = db.query(Transaction).filter(Transaction.status == "ANULADO").all()
    count = len(voided)
    for tx in voided:
        db.query(Transaction).filter(Transaction.parent_transaction_id == tx.id).update({"parent_transaction_id": None})
        db.delete(tx)
    db.commit()
    return {"success": True, "message": f"Se eliminaron definitivamente {count} transacciones anuladas.", "count": count}

@router.delete("/{id}")
def cancel_transaction(
    id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["administradora", "directivo"]))
):
    tx = db.query(Transaction).filter(Transaction.id == id).first()
    if not tx:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado")
    tx.status = "ANULADO"
    ip = request.client.host if request.client else ""
    record_audit(db, current_user, 'CANCEL_TRANSACTION', 'Transaction', str(tx.id), {'amount_usd': tx.amount_usd, 'status': 'ANULADO'}, ip)
    db.commit()
    return {"success": True, "message": f"Movimiento #{id} ha sido ANULADO"}

@router.patch("/{id}")
def update_transaction(
    id: int,
    data: TransactionUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["administradora", "directivo", "cajera", "cajero"]))
):
    tx = db.query(Transaction).filter(Transaction.id == id).first()
    if not tx:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado")
    
    update_data = data.model_dump(exclude_unset=True)
    edit_reason = (update_data.pop('edit_reason', None) or "").strip()

    # Si es cajera o si se tocan campos financieros/fechas/documentos fiscales/clasificación/retenciones, se exige motivo obligatorio
    financial_fields = {'date', 'invoice_date', 'subtype', 'amount_original', 'amount_usd', 'exchange_rate', 'currency', 'account_id', 'category_id', 'doc_type', 'doc_number', 'tax_retention_amount', 'tax_retention_proof'}
    touches_financial = any(f in update_data for f in financial_fields)

    if touches_financial and not edit_reason:
        raise HTTPException(
            status_code=400,
            detail="Debe indicar obligatoriamente el motivo de la corrección de emergencia para la bitácora de auditoría."
        )

    # Validar reclasificación de subtipo (Gasto Operativo <-> Pago a Proveedor)
    if 'subtype' in update_data and update_data['subtype'] is not None:
        new_subtype = str(update_data['subtype']).strip().upper()
        if new_subtype != tx.subtype:
            reclassifiable = {"GASTO_OPERATIVO", "PAGO_PROVEEDOR"}
            if tx.movement_type != "EGRESO" or tx.subtype not in reclassifiable or new_subtype not in reclassifiable:
                raise HTTPException(
                    status_code=400,
                    detail="Solo se permite reclasificar egresos entre Gasto Operativo y Pago a Proveedor."
                )
            update_data['subtype'] = new_subtype
            if new_subtype == "PAGO_PROVEEDOR":
                # Un pago a proveedor no consume partida presupuestaria operativa
                update_data['category_id'] = None
            elif new_subtype == "GASTO_OPERATIVO":
                eff_cat = update_data.get('category_id', tx.category_id)
                if not eff_cat:
                    raise HTTPException(
                        status_code=400,
                        detail="Para reclasificar como Gasto Operativo debe seleccionar la Partida Presupuestaria correspondiente."
                    )
        else:
            update_data.pop('subtype', None)

    # Validar nueva cuenta si se envía
    if 'account_id' in update_data and update_data['account_id'] is not None:
        acc = db.query(TreasuryAccount).filter(TreasuryAccount.id == update_data['account_id']).first()
        if not acc or not acc.is_active:
            raise HTTPException(status_code=400, detail="La cuenta de tesorería seleccionada no existe o está inactiva.")

    old_data = {
        'date': tx.date.isoformat() if tx.date else None,
        'invoice_date': tx.invoice_date.isoformat() if tx.invoice_date else None,
        'subtype': tx.subtype,
        'amount_original': tx.amount_original,
        'currency': tx.currency,
        'exchange_rate': tx.exchange_rate,
        'amount_usd': tx.amount_usd,
        'credit_original_amount_usd': tx.credit_original_amount_usd,
        'credit_balance_pending_usd': tx.credit_balance_pending_usd,
        'credit_status': tx.credit_status,
        'account_id': tx.account_id,
        'category_id': tx.category_id,
        'beneficiary': tx.beneficiary,
        'client_name': tx.client_name,
        'client_rif': tx.client_rif,
        'reference_number': tx.reference_number,
        'doc_type': tx.doc_type,
        'doc_number': tx.doc_number,
        'tax_retention_amount': tx.tax_retention_amount,
        'tax_retention_proof': tx.tax_retention_proof,
        'description': tx.description
    }

    # Recalcular montos si se modifica amount_original, currency o exchange_rate
    new_amount = update_data.get('amount_original', tx.amount_original)
    new_currency = update_data.get('currency', tx.currency)
    new_rate = update_data.get('exchange_rate', tx.exchange_rate or 1.0)

    amount_edited = ('amount_original' in update_data or 'currency' in update_data or 'exchange_rate' in update_data)
    if amount_edited:
        if new_currency == "VES":
            calc_rate = new_rate if new_rate > 0 else 1.0
            calc_usd = round(new_amount / calc_rate, 2)
        elif new_currency in ["USD", "USDT"]:
            calc_usd = round(new_amount, 2)
        else:
            calc_usd = round(new_amount / (new_rate if new_rate > 0 else 1.0), 2)

        if tx.is_credit:
            # En CxC / Crédito: ajustar deuda original y recalcular saldo pendiente sin alterar el abono inicial de caja
            old_orig_credit = float(tx.credit_original_amount_usd or 0.0)
            old_cash_day1 = float(tx.amount_usd or 0.0)
            init_dp = old_cash_day1 if (old_orig_credit > 0 and old_cash_day1 < old_orig_credit) else 0.0
            new_credit_orig = float(update_data.get('credit_original_amount_usd') or calc_usd)

            total_abonos = float(db.query(func.coalesce(func.sum(Transaction.amount_usd), 0.0)).filter(
                Transaction.parent_transaction_id == tx.id,
                Transaction.status != 'ANULADO'
            ).scalar() or 0.0)

            new_pending = round(max(0.0, new_credit_orig - (init_dp + total_abonos)), 2)
            new_c_status = 'PAGADO' if new_pending <= 0.01 else ('PARCIALMENTE_PAGADO' if (init_dp + total_abonos) > 0.01 else 'PENDIENTE')

            update_data['credit_original_amount_usd'] = round(new_credit_orig, 2)
            update_data['credit_balance_pending_usd'] = new_pending
            update_data['credit_status'] = new_c_status
            # Preservar el impacto de caja del día 1 (0 si era crédito puro, o la inicial si hubo inicial)
            update_data['amount_usd'] = round(init_dp, 2)
            if init_dp == 0.0:
                update_data['amount_original'] = 0.0
            else:
                update_data['amount_original'] = tx.amount_original
        else:
            tx.amount_usd = calc_usd
            update_data['amount_usd'] = calc_usd

    for field, val in update_data.items():
        setattr(tx, field, val)

    if "beneficiary" in update_data and update_data["beneficiary"]:
        tx.client_name = update_data["beneficiary"]
    elif "client_name" in update_data and update_data["client_name"]:
        tx.beneficiary = update_data["client_name"]

    changes_for_audit = {
        k: (v.isoformat() if isinstance(v, (datetime.date, datetime.datetime)) else v)
        for k, v in update_data.items()
    }
    changed_fields = {
        k: {"from": old_data.get(k), "to": v}
        for k, v in changes_for_audit.items()
        if old_data.get(k) != v
    }

    action_label = 'CORRECCION_EMERGENCIA_EGRESO' if (touches_financial or edit_reason) else 'UPDATE_TRANSACTION'
    ip = request.client.host if request.client else ""
    record_audit(db, current_user, action_label, 'Transaction', str(tx.id), {
        'movement_type': tx.movement_type,
        'subtype': tx.subtype,
        'previous': old_data,
        'changes': changes_for_audit,
        'diff': changed_fields,
        'reason': edit_reason or "Corrección de datos",
        'updated_by': current_user.username,
        'role': current_user.role
    }, ip)
    db.commit()
    db.refresh(tx)
    return {
        "success": True,
        "message": f"Movimiento #{id} corregido exitosamente",
        "transaction": {
            "id": tx.id,
            "date": tx.date.isoformat() if tx.date else None,
            "invoice_date": tx.invoice_date.isoformat() if tx.invoice_date else None,
            "subtype": tx.subtype,
            "category_id": tx.category_id,
            "amount_original": tx.amount_original,
            "amount_usd": tx.amount_usd,
            "credit_original_amount_usd": tx.credit_original_amount_usd,
            "credit_balance_pending_usd": tx.credit_balance_pending_usd,
            "credit_status": tx.credit_status,
            "client_rif": tx.client_rif,
            "currency": tx.currency,
            "account_id": tx.account_id,
            "doc_type": tx.doc_type,
            "doc_number": tx.doc_number,
            "tax_retention_amount": tx.tax_retention_amount,
            "tax_retention_proof": tx.tax_retention_proof
        }
    }

