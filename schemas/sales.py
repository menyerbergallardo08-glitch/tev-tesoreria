import datetime
from pydantic import BaseModel, Field, field_validator
from typing import Optional, Any, List


class SalePaymentLeg(BaseModel):
    account_id: int
    amount_original: float
    exchange_rate: Optional[float] = 1.0
    reference_number: Optional[str] = ''
    pos_terminal: Optional[str] = None
    pos_lot_number: Optional[str] = None

class SaleCreate(BaseModel):
    date: Optional[str] = Field(default_factory=lambda: datetime.date.today().isoformat())
    doc_type: str = 'NOTA_ENTREGA' # 'FACTURA_FISCAL', 'NOTA_ENTREGA'
    doc_number: str
    client_name: Optional[str] = ''
    client_rif: Optional[str] = ''
    amount_usd: Optional[float] = 0.0
    payment_method: str = 'EFECTIVO_USD'
    account_id: Optional[int] = None
    exchange_rate: Optional[float] = 1.0
    amount_ves: Optional[float] = 0.0
    is_credit: bool = False
    abono_usd: Optional[float] = 0.0
    abono_account_id: Optional[int] = None
    abono_payment_method: Optional[str] = None
    pos_terminal: Optional[str] = None
    pos_lot_number: Optional[str] = None
    reference_number: Optional[str] = None
    description: Optional[str] = ''
    amount_original: Optional[float] = None
    currency: Optional[str] = 'USD'
    tax_retention_amount: Optional[float] = 0.0
    tax_retention_proof: Optional[str] = ''
    initial_downpayment_amount: Optional[float] = 0.0
    initial_downpayment_account_id: Optional[int] = None
    original_sale_date: Optional[str] = None
    invoice_date: Optional[str] = None
    seller_code: Optional[str] = None
    seller_name: Optional[str] = None
    is_mixed: bool = False
    payments: Optional[List[SalePaymentLeg]] = None

    @field_validator("account_id", "abono_account_id", "initial_downpayment_account_id", mode="before")
    @classmethod
    def _empty_int_to_none(cls, v: Any) -> Optional[int]:
        if v in ("", None):
            return None
        return int(v)

    @field_validator("exchange_rate", "amount_usd", "amount_original", "amount_ves", "abono_usd", "tax_retention_amount", "initial_downpayment_amount", mode="before")
    @classmethod
    def _empty_float_to_none(cls, v: Any) -> Optional[float]:
        if v in ("", None):
            return None
        return float(v)

class SaleVoidRequest(BaseModel):
    transaction_id: int
    reason: str
