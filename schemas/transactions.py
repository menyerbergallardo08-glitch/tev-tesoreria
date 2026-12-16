import datetime
from pydantic import BaseModel
from typing import Optional, List

class TransactionCreate(BaseModel):
    date: datetime.date
    movement_type: str  # 'INGRESO', 'EGRESO', 'TRANSFERENCIA'
    subtype: str
    account_id: int
    destination_account_id: Optional[int] = None
    category_id: Optional[int] = None
    amount_original: float
    currency: str
    exchange_rate: float = 1.0
    amount_usd: Optional[float] = None
    reference_number: Optional[str] = ""
    beneficiary: Optional[str] = ""
    description: Optional[str] = ""
    doc_type: Optional[str] = "FACTURA_FISCAL"
    doc_number: Optional[str] = ""
    invoice_date: Optional[datetime.date] = None
    is_credit: Optional[bool] = False
    credit_status: Optional[str] = "PAGADO"
    tax_retention_amount: Optional[float] = 0.0
    tax_retention_proof: Optional[str] = ""
    pos_terminal: Optional[str] = ""
    pos_lot_number: Optional[str] = ""

class TransferCreate(BaseModel):
    date: datetime.date
    origin_account_id: int
    destination_account_id: int
    amount_origin: float
    amount_destination: float
    exchange_rate: float = 1.0
    reference_number: Optional[str] = ""
    description: Optional[str] = "Traspaso / Cambio de divisas"

class TransactionUpdate(BaseModel):
    date: Optional[datetime.date] = None
    invoice_date: Optional[datetime.date] = None
    subtype: Optional[str] = None
    amount_original: Optional[float] = None
    currency: Optional[str] = None
    exchange_rate: Optional[float] = None
    amount_usd: Optional[float] = None
    credit_original_amount_usd: Optional[float] = None
    credit_balance_pending_usd: Optional[float] = None
    client_name: Optional[str] = None
    client_rif: Optional[str] = None
    beneficiary: Optional[str] = None
    reference_number: Optional[str] = None
    category_id: Optional[int] = None
    account_id: Optional[int] = None
    doc_type: Optional[str] = None
    doc_number: Optional[str] = None
    is_credit: Optional[bool] = None
    credit_status: Optional[str] = None
    tax_retention_amount: Optional[float] = None
    tax_retention_proof: Optional[str] = None
    pos_terminal: Optional[str] = None
    pos_lot_number: Optional[str] = None
    description: Optional[str] = None
    edit_reason: Optional[str] = None

class BatchExpenseLeg(BaseModel):
    account_id: int
    amount_original: float
    exchange_rate: float = 1.0
    amount_usd: Optional[float] = None
    reference_number: Optional[str] = ""

class BatchExpenseCreate(BaseModel):
    date: datetime.date
    subtype: str  # 'PAGO_PROVEEDOR' | 'GASTO_OPERATIVO'
    category_id: Optional[int] = None
    total_invoice_usd: float
    invoice_date: Optional[datetime.date] = None
    beneficiary: Optional[str] = ""
    description: Optional[str] = ""
    doc_type: Optional[str] = "FACTURA_FISCAL"
    doc_number: Optional[str] = ""
    tax_retention_amount: Optional[float] = 0.0
    tax_retention_proof: Optional[str] = ""
    payments: List[BatchExpenseLeg]

