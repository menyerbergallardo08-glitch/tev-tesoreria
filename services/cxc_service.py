import datetime
from sqlalchemy.orm import Session
from sqlalchemy import func
from fastapi import HTTPException
from database import engine
from models import Transaction, TreasuryAccount, User
from models.system import SystemSetting
from core.audit import record_audit


def _get_active_bcv_rate(db: Session) -> float:
    bcv_setting = db.query(SystemSetting).filter(
        SystemSetting.key.in_(['tasa_bcv', 'bcv_rate'])
    ).order_by(SystemSetting.id.desc()).first()
    if bcv_setting and bcv_setting.value:
        try:
            val = float(bcv_setting.value)
            if val > 100:
                return val
        except ValueError:
            pass
    return 881.0664


def _create_immediate_cxc_abono(
    db: Session,
    user: User,
    parent_tx: Transaction,
    pending_before: float,
    collect_account_id: int,
    collect_amount_original: float,
    collect_currency: str,
    collect_exchange_rate: float,
    collect_date_str: str,
    collect_reference: str,
    desc_prefix: str
) -> Transaction:
    if not collect_account_id:
        raise HTTPException(status_code=400, detail="Debe seleccionar la cuenta o banco donde ingresa el cobro.")

    acc_q = db.query(TreasuryAccount).filter(TreasuryAccount.id == collect_account_id)
    target_acc = acc_q.with_for_update().first() if engine.dialect.name != 'sqlite' else acc_q.first()
    if not target_acc or not target_acc.is_active or target_acc.account_type in ('CXC', 'RETENCION_CLIENTE'):
        raise HTTPException(status_code=400, detail="La cuenta receptora seleccionada no es válida o está inactiva.")

    active_bcv = _get_active_bcv_rate(db)
    custom_rate = float(collect_exchange_rate or 0.0)
    eff_rate = custom_rate if custom_rate > 1.0 else active_bcv

    req_curr = (collect_currency or target_acc.currency or 'USD').upper()
    acc_curr = (target_acc.currency or 'USD').upper()
    raw_amt = float(collect_amount_original or 0.0)
    if raw_amt <= 0:
        raise HTTPException(status_code=400, detail="El monto del cobro inmediato debe ser mayor a cero.")

    if req_curr == 'VES':
        amt_usd = round(raw_amt / eff_rate, 2)
        if acc_curr == 'VES':
            store_orig, store_curr, store_rate = round(raw_amt, 2), 'VES', eff_rate
        else:
            store_orig, store_curr, store_rate = amt_usd, 'USD', 1.0
    else:
        amt_usd = round(raw_amt, 2)
        if acc_curr == 'VES':
            store_orig, store_curr, store_rate = round(amt_usd * eff_rate, 2), 'VES', eff_rate
        else:
            store_orig, store_curr, store_rate = amt_usd, 'USD', 1.0

    if amt_usd <= 0 or amt_usd > pending_before + 0.05:
        raise HTTPException(
            status_code=400,
            detail=f"El cobro (${amt_usd:.2f}) no puede superar el saldo pendiente (${pending_before:.2f})."
        )

    collect_date = (
        datetime.datetime.strptime(collect_date_str, "%Y-%m-%d").date()
        if collect_date_str else datetime.date.today()
    )
    new_balance = round(max(0.0, pending_before - amt_usd), 2)
    parent_tx.credit_balance_pending_usd = new_balance
    parent_tx.credit_status = 'PAGADO' if new_balance <= 0.01 else 'PARCIALMENTE_PAGADO'

    ref_clean = (collect_reference or '').strip() or None
    abono_tx = Transaction(
        branch_id=user.branch_id,
        date=collect_date,
        movement_type='INGRESO',
        subtype='ABONO_CXC',
        account_id=target_acc.id,
        amount_original=store_orig,
        currency=store_curr,
        exchange_rate=store_rate,
        amount_usd=amt_usd,
        doc_type='ABONO_CXC',
        doc_number=f"ABONO-{parent_tx.doc_number or parent_tx.id}",
        client_name=parent_tx.client_name,
        client_rif=parent_tx.client_rif,
        beneficiary=parent_tx.client_name,
        parent_transaction_id=parent_tx.id,
        seller_code=parent_tx.seller_code,
        seller_name=parent_tx.seller_name,
        reference_number=ref_clean,
        description=f"{desc_prefix} ({parent_tx.doc_type} #{parent_tx.doc_number}). Saldo restante: ${new_balance:.2f}.",
        status='REGISTRADO',
        created_by_id=user.id
    )
    db.add(abono_tx)
    db.flush()
    return abono_tx


def create_historical_debt(db: Session, user: User, data, ip_address: str = "") -> Transaction:
    emission_date = datetime.datetime.strptime(data.emission_date, "%Y-%m-%d").date()
    
    # 1. Verificar que no exista ya la misma nota histórica
    existing = db.query(Transaction).filter(
        Transaction.doc_type == data.doc_type,
        Transaction.doc_number == data.doc_number.strip(),
        Transaction.status != 'ANULADO'
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Ya existe un registro con {data.doc_type} #{data.doc_number}.")

    # Cuenta Cartera CxC (o cuenta activa por defecto) para no alterar el balance de caja ni las ventas de hoy
    default_acc = db.query(TreasuryAccount).filter(
        TreasuryAccount.is_active == True,
        TreasuryAccount.account_type == 'CXC'
    ).first() or db.query(TreasuryAccount).filter(TreasuryAccount.is_active == True).first()
    if not default_acc:
        raise HTTPException(status_code=400, detail="No hay cuentas de tesorería activas.")

    from services.sales_service import SELLERS_MAP

    amount_val = float(data.amount_usd)
    seller_code = getattr(data, 'seller_code', None)
    seller_name = getattr(data, 'seller_name', None)
    if seller_code:
        seller_code = str(seller_code).strip()
        seller_name = SELLERS_MAP.get(seller_code, seller_name or f"Vendedor {seller_code}")

    tx = Transaction(
        branch_id=user.branch_id,
        date=emission_date,
        movement_type='INGRESO',
        subtype='COBRO_CXC',
        account_id=default_acc.id,
        amount_original=0.0, # Cero en caja física!
        currency='USD',
        exchange_rate=1.0,
        amount_usd=0.0, # Cero en flujo de caja de hoy!
        doc_type=data.doc_type,
        doc_number=data.doc_number.strip(),
        client_name=data.client_name.strip(),
        client_rif=data.client_rif.strip() if data.client_rif else None,
        seller_code=seller_code,
        seller_name=seller_name,
        is_credit=True,
        credit_status='PENDIENTE',
        credit_original_amount_usd=amount_val,
        credit_balance_pending_usd=amount_val,
        description=f"Saldo Inicial / Deuda Histórica anterior al sistema. {data.notes or ''}".strip(),
        status='REGISTRADO',
        created_by_id=user.id
    )
    db.add(tx)
    db.flush()

    collected_now_usd = 0.0
    if getattr(data, 'collect_now', False):
        collect_amt = data.collect_amount_original if (data.collect_amount_original is not None and float(data.collect_amount_original) > 0) else amount_val
        abono_tx = _create_immediate_cxc_abono(
            db=db,
            user=user,
            parent_tx=tx,
            pending_before=amount_val,
            collect_account_id=data.collect_account_id,
            collect_amount_original=collect_amt,
            collect_currency=getattr(data, 'collect_currency', 'USD') or 'USD',
            collect_exchange_rate=getattr(data, 'collect_exchange_rate', None) or 0.0,
            collect_date_str=getattr(data, 'collect_date', None) or '',
            collect_reference=getattr(data, 'collect_reference', '') or '',
            desc_prefix="Cobro directo CxC anterior"
        )
        collected_now_usd = float(abono_tx.amount_usd or 0.0)

    record_audit(db, user, 'CREATE_HISTORICAL_DEBT', 'Transaction', str(tx.id), {
        'amount_usd': amount_val,
        'doc_number': data.doc_number,
        'collected_now_usd': collected_now_usd,
        'remaining_usd': tx.credit_balance_pending_usd
    }, ip_address)
    db.commit()
    db.refresh(tx)
    tx._collected_now_usd = collected_now_usd
    return tx


def convert_note_to_invoice(db: Session, user: User, credit_id: int, data, ip_address: str = "") -> dict:
    q = db.query(Transaction).filter(
        Transaction.id == credit_id,
        Transaction.is_credit == True,
        Transaction.status != 'ANULADO'
    )
    parent = q.with_for_update().first() if engine.dialect.name != 'sqlite' else q.first()
    if not parent:
        raise HTTPException(status_code=404, detail="Nota de Entrega en CxC no encontrada.")

    if (parent.doc_type or '').upper() != 'NOTA_ENTREGA':
        raise HTTPException(status_code=400, detail="Este registro ya es una Factura Fiscal o no es una Nota de Entrega.")

    new_doc_num = (data.new_doc_number or '').strip()
    if not new_doc_num:
        raise HTTPException(status_code=400, detail="Debe ingresar el número de la Factura Fiscal.")

    existing = db.query(Transaction).filter(
        Transaction.doc_type == 'FACTURA_FISCAL',
        Transaction.doc_number == new_doc_num,
        Transaction.status != 'ANULADO',
        Transaction.id != parent.id
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Ya existe una Factura Fiscal activa con el número #{new_doc_num}.")

    abonos = db.query(Transaction).filter(
        Transaction.parent_transaction_id == parent.id,
        Transaction.status != 'ANULADO'
    ).all()
    total_abonos_usd = sum(float(a.amount_usd or 0.0) for a in abonos)

    orig_total = float(parent.credit_original_amount_usd) if (parent.credit_original_amount_usd and parent.credit_original_amount_usd > 0) else float(parent.amount_usd or 0.0)
    init_dp = float(parent.amount_usd or 0.0) if (parent.credit_original_amount_usd and parent.credit_original_amount_usd > 0 and float(parent.amount_usd or 0.0) < float(parent.credit_original_amount_usd)) else 0.0
    already_paid_usd = round(init_dp + total_abonos_usd, 2)

    final_total_usd = round(float(data.new_total_usd), 2) if (data.new_total_usd is not None and float(data.new_total_usd) > 0) else round(orig_total, 2)
    if final_total_usd < already_paid_usd - 0.01:
        raise HTTPException(
            status_code=400,
            detail=f"El monto total de la factura (${final_total_usd:.2f}) no puede ser menor a lo ya abonado (${already_paid_usd:.2f})."
        )

    old_doc_num = parent.doc_number or str(parent.id)
    old_date = parent.date
    new_invoice_date = (
        datetime.datetime.strptime(data.invoice_date, "%Y-%m-%d").date()
        if getattr(data, 'invoice_date', None) else datetime.date.today()
    )
    new_pending = round(max(0.0, final_total_usd - already_paid_usd), 2)

    # Si la Nota de Entrega tenía un abono inicial guardado dentro del mismo registro padre,
    # lo extraemos a un ABONO_CXC hijo con la FECHA ORIGINAL (ayer) para que la caja de ayer
    # quede 100% intacta al mover la Factura Fiscal a la fecha de hoy.
    if init_dp > 0.009:
        preserved_abono = Transaction(
            branch_id=parent.branch_id,
            date=old_date,
            movement_type='INGRESO',
            subtype='ABONO_CXC',
            account_id=parent.account_id,
            amount_original=float(parent.amount_original or init_dp),
            currency=parent.currency or 'USD',
            exchange_rate=float(parent.exchange_rate or 1.0),
            amount_usd=round(init_dp, 2),
            doc_type='ABONO_CXC',
            doc_number=f"ABONO-{new_doc_num}",
            client_name=parent.client_name,
            client_rif=parent.client_rif,
            beneficiary=parent.client_name or parent.beneficiary,
            parent_transaction_id=parent.id,
            seller_code=parent.seller_code,
            seller_name=parent.seller_name,
            reference_number=parent.reference_number,
            description=f"Abono inicial preservado de NE #{old_doc_num} ({old_date.isoformat()}) al facturar FAC #{new_doc_num}.",
            status='REGISTRADO',
            created_by_id=parent.created_by_id or user.id
        )
        db.add(preserved_abono)
        parent.amount_original = 0.0
        parent.amount_usd = 0.0
        parent.reference_number = None

    parent.date = new_invoice_date
    parent.doc_type = 'FACTURA_FISCAL'
    parent.doc_number = new_doc_num
    parent.credit_original_amount_usd = final_total_usd
    parent.credit_balance_pending_usd = new_pending
    parent.credit_status = 'PAGADO' if new_pending <= 0.01 else ('PARCIALMENTE_PAGADO' if already_paid_usd > 0.01 else 'PENDIENTE')

    note_extra = f" {(data.notes or '').strip()}" if (data.notes or '').strip() else ""
    tag = f"[Facturada desde NE #{old_doc_num} ({old_date.isoformat()}) el {new_invoice_date.isoformat()}]{note_extra}"
    parent.description = f"{parent.description or ''} {tag}".strip()

    for ab in abonos:
        if ab.doc_number == f"ABONO-{old_doc_num}":
            ab.doc_number = f"ABONO-{new_doc_num}"

    db.flush()

    retention_usd = 0.0
    if getattr(data, 'has_retention', False) and new_pending > 0.01:
        from core.seniat import validate_and_format_retention_proof
        raw_ret = float(getattr(data, 'retention_amount_original', 0.0) or 0.0)
        if raw_ret <= 0:
            raise HTTPException(status_code=400, detail="El monto de la retención SENIAT debe ser mayor a cero.")
        ret_curr = (getattr(data, 'retention_currency', 'VES') or 'VES').upper()
        active_bcv = _get_active_bcv_rate(db)
        ret_custom_rate = float(getattr(data, 'retention_exchange_rate', 0.0) or 0.0)
        ret_rate = ret_custom_rate if ret_custom_rate > 1.0 else active_bcv
        if ret_curr == 'VES':
            retention_usd = round(raw_ret / ret_rate, 2)
        else:
            retention_usd = round(raw_ret, 2)
            ret_rate = 1.0

        if retention_usd <= 0 or retention_usd > new_pending + 0.05:
            raise HTTPException(
                status_code=400,
                detail=f"La retención (${retention_usd:.2f}) no puede superar el saldo pendiente (${new_pending:.2f})."
            )
        formatted_proof = validate_and_format_retention_proof(getattr(data, 'retention_proof', ''), retention_usd)

        ret_acc = db.query(TreasuryAccount).filter(TreasuryAccount.account_type == 'RETENCION_CLIENTE').first()
        if not ret_acc:
            ret_acc = TreasuryAccount(
                name='Retenciones SENIAT Recibidas de Clientes',
                currency='USD',
                account_type='RETENCION_CLIENTE',
                initial_balance=0.0,
                is_active=True
            )
            db.add(ret_acc)
            db.flush()

        ret_date = (
            datetime.datetime.strptime(data.collect_date, "%Y-%m-%d").date()
            if getattr(data, 'collect_date', None) else datetime.date.today()
        )
        new_pending = round(max(0.0, new_pending - retention_usd), 2)
        parent.credit_balance_pending_usd = new_pending
        parent.credit_status = 'PAGADO' if new_pending <= 0.01 else 'PARCIALMENTE_PAGADO'

        ret_tx = Transaction(
            branch_id=user.branch_id,
            date=ret_date,
            movement_type='INGRESO',
            subtype='RETENCION_CLIENTE_CXC',
            account_id=ret_acc.id,
            amount_original=round(raw_ret, 2),
            currency=ret_curr,
            exchange_rate=ret_rate,
            amount_usd=retention_usd,
            doc_type='RETENCION_CXC',
            doc_number=f"RET-{formatted_proof}",
            client_name=parent.client_name,
            client_rif=parent.client_rif,
            beneficiary=parent.client_name,
            parent_transaction_id=parent.id,
            seller_code=parent.seller_code,
            seller_name=parent.seller_name,
            reference_number=formatted_proof,
            tax_retention_amount=retention_usd,
            tax_retention_proof=formatted_proof,
            description=f"Retención SENIAT (Comp. #{formatted_proof}) al facturar NE #{old_doc_num} -> FAC #{new_doc_num}.",
            status='REGISTRADO',
            created_by_id=user.id
        )
        db.add(ret_tx)
        db.flush()

    collected_now_usd = 0.0
    if getattr(data, 'collect_now', False) and new_pending > 0.01:
        collect_amt = data.collect_amount_original if (data.collect_amount_original is not None and float(data.collect_amount_original) > 0) else new_pending
        abono_tx = _create_immediate_cxc_abono(
            db=db,
            user=user,
            parent_tx=parent,
            pending_before=new_pending,
            collect_account_id=data.collect_account_id,
            collect_amount_original=collect_amt,
            collect_currency=getattr(data, 'collect_currency', 'USD') or 'USD',
            collect_exchange_rate=getattr(data, 'collect_exchange_rate', None) or 0.0,
            collect_date_str=getattr(data, 'collect_date', None) or '',
            collect_reference=getattr(data, 'collect_reference', '') or '',
            desc_prefix=f"Cobro al facturar NE #{old_doc_num}"
        )
        collected_now_usd = float(abono_tx.amount_usd or 0.0)

    record_audit(db, user, 'CONVERT_NOTE_TO_INVOICE', 'Transaction', str(parent.id), {
        'old_doc_number': old_doc_num,
        'new_doc_number': new_doc_num,
        'old_total_usd': round(orig_total, 2),
        'new_total_usd': final_total_usd,
        'already_paid_usd': already_paid_usd,
        'retention_usd': retention_usd,
        'collected_now_usd': collected_now_usd,
        'remaining_usd': parent.credit_balance_pending_usd
    }, ip_address)
    db.commit()
    db.refresh(parent)

    return {
        "success": True,
        "id": parent.id,
        "old_doc_number": old_doc_num,
        "doc_type": parent.doc_type,
        "doc_number": parent.doc_number,
        "original_amount_usd": parent.credit_original_amount_usd,
        "already_paid_usd": already_paid_usd,
        "retention_usd": retention_usd,
        "collected_now_usd": collected_now_usd,
        "remaining_balance_usd": parent.credit_balance_pending_usd,
        "credit_status": parent.credit_status,
        "message": (
            f"NE #{old_doc_num} convertida a Factura Fiscal #{new_doc_num}."
            + (f" Retención SENIAT: ${retention_usd:.2f}." if retention_usd > 0 else "")
            + (f" Cobro inmediato: ${collected_now_usd:.2f} en caja/banco." if collected_now_usd > 0 else "")
        )
    }

def process_cxc_payment(db: Session, user: User, data, ip_address: str = "") -> Transaction:
    from core.seniat import validate_and_format_retention_proof

    parent_tx = db.query(Transaction).filter(Transaction.id == data.transaction_id).with_for_update().first()
    if not parent_tx or parent_tx.status == 'ANULADO':
        raise HTTPException(status_code=404, detail="Deuda o nota de entrega no encontrada.")

    if not parent_tx.is_credit or parent_tx.credit_balance_pending_usd <= 0:
        raise HTTPException(status_code=400, detail="Esta cuenta no tiene saldo pendiente por cobrar.")

    payment_amount = float(data.amount_usd)
    if payment_amount <= 0 or payment_amount > parent_tx.credit_balance_pending_usd + 0.01:
        raise HTTPException(status_code=400, detail=f"El monto del abono (${payment_amount:.2f}) no puede exceder el saldo pendiente (${parent_tx.credit_balance_pending_usd:.2f}).")

    pay_type = getattr(data, 'payment_type', 'COBRO') or 'COBRO'
    today_date = datetime.date.today()
    new_balance = round(max(0.0, parent_tx.credit_balance_pending_usd - payment_amount), 2)
    parent_tx.credit_balance_pending_usd = new_balance
    parent_tx.credit_status = 'PAGADO' if new_balance == 0 else 'PARCIALMENTE_PAGADO'

    # Cuenta por defecto para asociar movimientos sin impacto en caja física
    default_acc = db.query(TreasuryAccount).filter(TreasuryAccount.is_active == True).first()
    if not default_acc:
        raise HTTPException(status_code=400, detail="No hay cuentas de tesorería activas.")

    from services.sales_service import SELLERS_MAP
    effective_seller_code = getattr(data, 'seller_code', None) or parent_tx.seller_code
    effective_seller_name = getattr(data, 'seller_name', None) or parent_tx.seller_name
    if effective_seller_code:
        effective_seller_code = str(effective_seller_code).strip()
        effective_seller_name = SELLERS_MAP.get(effective_seller_code, effective_seller_name or f"Vendedor {effective_seller_code}")

    if pay_type == 'RETENCION':
        # Validación comprobante SENIAT (IVA: 14 dígitos | ISLR: acepta N° Pago Profit)
        formatted_proof = validate_and_format_retention_proof(
            data.retention_proof,
            payment_amount,
            retention_type=getattr(data, 'retention_type', None)
        )
        ret_type_label = data.retention_type or "IVA/ISLR"
        
        abono_tx = Transaction(
            branch_id=user.branch_id,
            date=today_date,
            movement_type='INGRESO',
            subtype='RETENCION_CLIENTE_CXC',
            account_id=default_acc.id,
            amount_original=0.0,  # CERO en caja física / banco
            currency='USD',
            exchange_rate=data.exchange_rate or 1.0,
            amount_usd=0.0,       # CERO en flujo de efectivo físico
            doc_type='RETENCION_CXC',
            doc_number=f"RET-{formatted_proof}",
            client_name=parent_tx.client_name,
            client_rif=parent_tx.client_rif,
            seller_code=effective_seller_code,
            seller_name=effective_seller_name,
            parent_transaction_id=parent_tx.id,
            reference_number=formatted_proof,
            tax_retention_amount=payment_amount,
            tax_retention_proof=formatted_proof,
            description=f"Retención SENIAT {ret_type_label} (Comprobante #{formatted_proof}) aplicada a {parent_tx.doc_type} #{parent_tx.doc_number}. Saldo restante: ${new_balance:.2f}. {data.description or ''}".strip(),
            status='REGISTRADO',
            created_by_id=user.id
        )
    elif pay_type == 'NOTA_CREDITO':
        nc_ref = (data.credit_note_ref or data.reference_number or "S/N").strip()
        abono_tx = Transaction(
            branch_id=user.branch_id,
            date=today_date,
            movement_type='INGRESO',
            subtype='CRUCE_NOTA_CREDITO',
            account_id=default_acc.id,
            amount_original=0.0,  # CERO en caja física / banco
            currency='USD',
            exchange_rate=data.exchange_rate or 1.0,
            amount_usd=0.0,       # CERO en flujo de efectivo físico
            doc_type='CRUCE_NC',
            doc_number=f"CRUCE-NC-{nc_ref}",
            client_name=parent_tx.client_name,
            client_rif=parent_tx.client_rif,
            seller_code=effective_seller_code,
            seller_name=effective_seller_name,
            parent_transaction_id=parent_tx.id,
            reference_number=nc_ref,
            description=f"Cruce con Nota de Crédito #{nc_ref} aplicado a {parent_tx.doc_type} #{parent_tx.doc_number}. Saldo restante: ${new_balance:.2f}. {data.description or ''}".strip(),
            status='REGISTRADO',
            created_by_id=user.id
        )
    else:
        # COBRO ORDINARIO EN CAJA / BANCO
        if not data.account_id:
            raise HTTPException(status_code=400, detail="Debe seleccionar la cuenta receptora de los fondos.")
        target_acc = db.query(TreasuryAccount).filter(TreasuryAccount.id == data.account_id).with_for_update().first()
        if not target_acc or not target_acc.is_active:
            raise HTTPException(status_code=400, detail="La cuenta receptora no existe o está inactiva.")

        abono_tx = Transaction(
            branch_id=user.branch_id,
            date=today_date,
            movement_type='INGRESO',
            subtype='ABONO_CXC',
            account_id=target_acc.id,
            amount_original=payment_amount,
            currency=target_acc.currency,
            exchange_rate=data.exchange_rate or 1.0,
            amount_usd=payment_amount,
            doc_type='ABONO_CXC',
            doc_number=f"ABONO-{parent_tx.doc_number or parent_tx.id}",
            client_name=parent_tx.client_name,
            client_rif=parent_tx.client_rif,
            seller_code=effective_seller_code,
            seller_name=effective_seller_name,
            parent_transaction_id=parent_tx.id,
            reference_number=data.reference_number,
            description=f"Cobro / Abono a {parent_tx.doc_type} #{parent_tx.doc_number}. Saldo restante: ${new_balance:.2f}. {data.description or ''}".strip(),
            status='REGISTRADO',
            created_by_id=user.id
        )

    db.add(abono_tx)
    db.flush()
    record_audit(db, user, f'PROCESS_CXC_{pay_type}', 'Transaction', str(abono_tx.id), {
        'parent_id': parent_tx.id,
        'abono_usd': payment_amount,
        'payment_type': pay_type,
        'saldo_restante': new_balance
    }, ip_address)
    db.commit()
    db.refresh(abono_tx)
    return abono_tx
