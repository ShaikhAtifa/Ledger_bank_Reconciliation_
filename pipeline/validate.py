"""Step 2: row-level validation. Valid rows go on; invalid rows are kept with a reason."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

import pandas as pd

from pipeline import config

LEDGER_REQUIRED = ["transaction_id", "timestamp", "amount", "status", "transaction_type"]
BANK_REQUIRED = ["transaction_reference", "settlement_date", "amount", "transaction_type"]


def _is_money(text: str) -> bool:
    try:
        Decimal(text.strip())
        return True
    except (InvalidOperation, AttributeError):
        return False


def _check(df: pd.DataFrame, name: str, required: list[str], id_col: str, date_col: str,
           status_rules: bool) -> tuple[pd.DataFrame, pd.DataFrame]:
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"{name} file missing columns: {missing}")

    reasons = pd.Series("", index=df.index)

    def flag(mask, msg):
        nonlocal reasons
        reasons = reasons.where(~mask, reasons + "; " + msg)

    flag(df[id_col].str.strip() == "", "blank id")
    flag(~df["amount"].map(_is_money), "amount not numeric")
    flag(~pd.to_datetime(df[date_col], errors="coerce", utc=True).notna(), f"{date_col} not a date")
    flag(~df["transaction_type"].isin(config.ALLOWED_TXN_TYPES), "unknown transaction_type")

    amounts = pd.to_numeric(df["amount"], errors="coerce")
    flag((df["transaction_type"] == "PAYMENT") & (amounts <= 0), "payment amount must be positive")
    flag((df["transaction_type"] == "REFUND") & (amounts >= 0), "refund amount must be negative")

    if status_rules:
        flag(~df["status"].isin(config.ALLOWED_LEDGER_STATUS), "unknown status")

    bad = reasons != ""
    reasons = reasons.str.lstrip("; ")
    rejected = df[bad].assign(reject_reason=reasons[bad])
    valid = df[~bad]
    return valid, rejected


def validate_ledger(ledger: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    return _check(ledger, "ledger", LEDGER_REQUIRED, "transaction_id", "timestamp", status_rules=True)


def validate_bank(bank: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    return _check(bank, "bank statement", BANK_REQUIRED, "transaction_reference", "settlement_date",
                  status_rules=False)
