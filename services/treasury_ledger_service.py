from typing import Tuple, Optional, Any


def resolve_tx_inflow_amounts(tx: Any, active_bcv: float) -> Tuple[float, float]:
    """
    Calcula el ingreso real a caja/banco de una transacción de INGRESO:
    - Retorna (cash_in_usd, cash_in_orig_or_ves)
    - En ventas a crédito, solo entra a caja el abono inicial real (tx.amount_usd) si la cuenta no es virtual (CXC).
    - En cuentas en VES, si un abono histórico se guardó con monto en USD y tasa <= 1.0, lo convierte con active_bcv.
    """
    acc = getattr(tx, "account", None)
    acc_name = (acc.name or "").upper() if acc else ""
    acc_type = (acc.account_type or "").upper() if acc else ""
    acc_curr = (acc.currency or "").upper() if acc else ""

    is_virtual = (
        acc_type in ("CXC", "RETENCION_CLIENTE", "OTRO")
        or "CXC" in acc_name
        or "RETENC" in acc_name
        or "SALDO A FAVOR" in acc_name
        or getattr(tx, "subtype", "") == "RETENCION_CLIENTE_CXC"
    )

    if getattr(tx, "is_credit", False):
        cash_in_usd = 0.0 if is_virtual else float(tx.amount_usd or 0.0)
    else:
        cash_in_usd = 0.0 if is_virtual else float(tx.amount_usd or 0.0)

    if cash_in_usd <= 0:
        return 0.0, 0.0

    tx_curr = (getattr(tx, "currency", "USD") or "USD").upper()
    tx_rate = float(getattr(tx, "exchange_rate", 1.0) or 1.0)
    tx_orig = float(getattr(tx, "amount_original", 0.0) or 0.0)

    needs_ves_conversion = (
        (acc_curr == "VES" or tx_curr == "VES")
        and (
            tx_curr != "VES"
            or (tx_rate <= 1.0 and abs(tx_orig - cash_in_usd) < 0.05)
        )
    )

    if acc_curr == "VES" or tx_curr == "VES":
        if needs_ves_conversion:
            cash_in_orig = round(cash_in_usd * active_bcv, 2)
        elif getattr(tx, "is_credit", False):
            cash_in_orig = round(cash_in_usd * (tx_rate if tx_rate > 1.0 else active_bcv), 2)
        else:
            cash_in_orig = round(tx_orig, 2)
    else:
        cash_in_orig = round(cash_in_usd, 2)

    return round(cash_in_usd, 2), round(cash_in_orig, 2)


def classify_inflow_channel(tx: Any) -> Tuple[str, str, Optional[str]]:
    """
    Clasifica de forma única y consistente el canal de cobro de un INGRESO.
    Retorna (channel_type, channel_label, pos_bank_key):
      channel_type in:
        - RETENCION_SENIAT
        - CXC
        - NOTA_CREDITO
        - EFECTIVO_USD
        - EFECTIVO_VES
        - CASHEA
        - ZELLE
        - BINANCE
        - POS
        - PAGO_MOVIL
    """
    acc = getattr(tx, "account", None)
    acc_name = (acc.name or "").upper() if acc else ""
    acc_type = (acc.account_type or "").upper() if acc else ""
    acc_curr = (acc.currency or "").upper() if acc else ""
    tx_curr = (getattr(tx, "currency", "USD") or "USD").upper()
    subtype = getattr(tx, "subtype", "") or ""
    pos_term = (getattr(tx, "pos_terminal", "") or "").upper()

    if subtype == "RETENCION_CLIENTE_CXC" or acc_type == "RETENCION_CLIENTE" or "RETENC" in acc_name:
        return "RETENCION_SENIAT", "Retención SENIAT", None

    if acc_type == "CXC" or "CXC" in acc_name or (getattr(tx, "is_credit", False) and float(tx.amount_usd or 0.0) <= 0.0):
        return "CXC", "Crédito CxC", None

    if acc_type == "OTRO" or "SALDO A FAVOR" in acc_name or "NOTA DE CRÉDITO" in acc_name or "NOTA DE CREDITO" in acc_name:
        return "NOTA_CREDITO", "Nota de Crédito / Saldo a Favor", None

    if "EFECTIVO USD" in acc_name or (acc_type == "EFECTIVO" and acc_curr == "USD"):
        return "EFECTIVO_USD", "Gaveta USD", None

    if "EFECTIVO VES" in acc_name or (acc_type == "EFECTIVO" and acc_curr == "VES"):
        return "EFECTIVO_VES", "Gaveta VES", None

    if "CASHEA" in acc_name:
        return "CASHEA", "Cashea BNC", None

    if "ZELLE" in acc_name or "PANAMÁ" in acc_name or "PANAMA" in acc_name:
        label = "Zelle ($ USD)" if "ZELLE" in acc_name else (acc.name if acc else "Banco USD")
        return "ZELLE", label, None

    if "BINANCE" in acc_name or "USDT" in acc_name or tx_curr == "USDT" or acc_curr == "USDT":
        return "BINANCE", "Binance USDT", None

    if pos_term or "POS" in acc_name or "PUNTO" in acc_name:
        p = pos_term or acc_name
        if "BANESCO" in p:
            return "POS", "POS Banesco", "Banesco"
        elif "BANCARIBE" in p:
            return "POS", "POS Bancaribe", "Bancaribe"
        elif "VENEZUELA" in p or "BDV" in p:
            return "POS", "POS BDV", "BDV"
        elif "BNC" in p:
            return "POS", "POS BNC", "BNC"
        else:
            return "POS", f"POS {getattr(tx, 'pos_terminal', None) or 'General'}", "Otros"

    return "PAGO_MOVIL", f"Pago Móvil / {acc.name if acc else 'Banco'}", None
