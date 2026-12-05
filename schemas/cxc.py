from pydantic import BaseModel, Field
from typing import Optional

class HistoricalDebtCreate(BaseModel):
    client_name: str
    client_rif: Optional[str] = ''
    doc_type: str = 'NOTA_ENTREGA'
    doc_number: str
    emission_date: str
    amount_usd: float = Field(..., gt=0)
    seller_code: Optional[str] = None
    seller_name: Optional[str] = None
    notes: Optional[str] = ''
    # Cobro inmediato opcional (1 solo paso: crea la deuda histórica y registra el ABONO_CXC de hoy)
    collect_now: bool = False
    collect_date: Optional[str] = None
    collect_account_id: Optional[int] = None
    collect_amount_original: Optional[float] = None
    collect_currency: Optional[str] = 'USD'
    collect_exchange_rate: Optional[float] = None
    collect_reference: Optional[str] = ''


class ConvertNoteToInvoiceRequest(BaseModel):
    new_doc_number: str
    invoice_date: Optional[str] = None  # Fecha de emisión de la Factura Fiscal (default: hoy)
    new_total_usd: Optional[float] = None
    notes: Optional[str] = ''
    # Retención SENIAT opcional al facturar
    has_retention: bool = False
    retention_amount_original: Optional[float] = None
    retention_currency: Optional[str] = 'VES'
    retention_exchange_rate: Optional[float] = None
    retention_proof: Optional[str] = ''
    # Cobro inmediato opcional de la diferencia al facturar
    collect_now: bool = False
    collect_date: Optional[str] = None
    collect_account_id: Optional[int] = None
    collect_amount_original: Optional[float] = None
    collect_currency: Optional[str] = 'USD'
    collect_exchange_rate: Optional[float] = None
    collect_reference: Optional[str] = ''

class CxCPaymentCreate(BaseModel):
    transaction_id: int
    amount_usd: float = Field(..., gt=0)
    account_id: Optional[int] = None
    payment_method: str = 'ABONO_CXC'
    payment_type: Optional[str] = 'COBRO'  # 'COBRO', 'RETENCION', 'NOTA_CREDITO'
    seller_code: Optional[str] = None
    seller_name: Optional[str] = None
    exchange_rate: Optional[float] = 1.0
    reference_number: Optional[str] = None
    description: Optional[str] = ''
    retention_proof: Optional[str] = None
    retention_type: Optional[str] = None
    credit_note_ref: Optional[str] = None
    credit_note_date: Optional[str] = None
