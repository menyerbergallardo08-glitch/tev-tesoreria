import datetime
from sqlalchemy.orm import Session
from sqlalchemy import text
from fastapi import HTTPException
from models import Transaction, TreasuryAccount, BudgetCategory, User
from core.seniat import validate_and_format_retention_proof
from core.audit import record_audit

def create_expense_transaction(db: Session, user: User, data, ip_address: str = "") -> Transaction:
    expense_date = datetime.datetime.strptime(data.date, "%Y-%m-%d").date()

    # Validación de Retención SENIAT (IVA: 14 dígitos | ISLR: acepta N° Pago Profit ej. 3324)
    formatted_proof = None
    if data.tax_retention_proof or (data.tax_retention_amount and data.tax_retention_amount > 0):
        desc_upper = (getattr(data, 'description', '') or '').upper()
        ret_type_hint = "ISLR" if ("ISLR" in desc_upper and "RET. IVA: 0" in desc_upper) else None
        formatted_proof = validate_and_format_retention_proof(
            data.tax_retention_proof,
            data.tax_retention_amount,
            retention_type=ret_type_hint
        )

    # Bloqueo Pesimista en Cuenta de Egreso
    account = db.query(TreasuryAccount).filter(TreasuryAccount.id == data.account_id).with_for_update().first()
    if not account or not account.is_active:
        raise HTTPException(status_code=400, detail="La cuenta de egreso seleccionada no existe o está inactiva.")

    # Idempotencia por referencia / factura de proveedor
    clean_ref = (data.reference_number or "").strip()

    # Bloqueo atómico contra carreras concurrentes en la misma cuenta y fecha
    if db.bind.dialect.name == 'postgresql':
        lock_str = f"exp_{user.branch_id}_{data.account_id}_{expense_date}_{clean_ref.upper() if clean_ref else data.amount_usd}"
        import zlib
        lock_id = zlib.crc32(lock_str.encode('utf-8')) & 0x7FFFFFFF
        db.execute(text("SELECT pg_advisory_xact_lock(:lid)"), {"lid": lock_id})

    generic_refs = {"0", "00", "000", "0000", "S/R", "N/A", "NA", "SIN REF", "SIN REFERENCIA", "EFECTIVO", "PAGO", "MANUAL"}
    if clean_ref and len(clean_ref) > 3 and clean_ref.upper() not in generic_refs:
        existing = db.query(Transaction).filter(
            Transaction.account_id == data.account_id,
            Transaction.movement_type == 'EGRESO',
            Transaction.reference_number == clean_ref,
            Transaction.date == expense_date,
            Transaction.status != 'ANULADO'
        ).first()
        if existing:
            raise HTTPException(
                status_code=409,
                detail=f"Conflicto: Ya existe un egreso registrado con la referencia #{clean_ref} en fecha {data.date} (ID #{existing.id})."
            )

    tx = Transaction(
        branch_id=user.branch_id,
        date=expense_date,
        movement_type='EGRESO',
        subtype=data.subtype,
        account_id=data.account_id,
        category_id=data.category_id,
        amount_original=data.amount_original or data.amount_usd,
        currency=data.currency.upper(),
        exchange_rate=data.exchange_rate or 1.0,
        amount_usd=data.amount_usd,
        beneficiary=data.beneficiary.strip(),
        reference_number=data.reference_number.strip() if data.reference_number else None,
        doc_number=data.doc_number.strip() if data.doc_number else None,
        invoice_date=datetime.datetime.strptime(data.invoice_date, "%Y-%m-%d").date() if getattr(data, 'invoice_date', None) else None,
        description=data.description or f"Egreso: {data.beneficiary}",
        tax_retention_amount=data.tax_retention_amount or 0.0,
        tax_retention_proof=formatted_proof,
        status='REGISTRADO',
        created_by_id=user.id
    )
    db.add(tx)
    db.flush()
    record_audit(db, user, 'CREATE_EXPENSE', 'Transaction', str(tx.id), {'amount_usd': data.amount_usd, 'beneficiary': data.beneficiary}, ip_address)
    db.commit()
    db.refresh(tx)
    return tx

def add_post_payment_retention(db: Session, user: User, transaction_id: int, data, ip_address: str = "") -> Transaction:
    tx = db.query(Transaction).filter(Transaction.id == transaction_id).with_for_update().first()
    if not tx or tx.status == 'ANULADO':
        raise HTTPException(status_code=404, detail="Transacción no encontrada o anulada.")
    
    formatted_proof = validate_and_format_retention_proof(data.tax_retention_proof, data.tax_retention_amount)
    tx.tax_retention_amount = data.tax_retention_amount
    tx.tax_retention_proof = formatted_proof
    
    record_audit(db, user, 'ADD_POST_RETENTION', 'Transaction', str(tx.id), {
        'tax_retention_amount': data.tax_retention_amount,
        'tax_retention_proof': formatted_proof
    }, ip_address)
    
    db.commit()
    db.refresh(tx)
    return tx
