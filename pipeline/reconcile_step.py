"""Step 3: run the reconciliation engine on validated rows."""
from __future__ import annotations

from datetime import date

import pandas as pd

from pipeline import recon_engine as eng
from pipeline import config


def run_reconciliation(ledger_valid: pd.DataFrame, bank_valid: pd.DataFrame,
                       period_end: date | None = None,
                       tolerance: int = config.ROUNDING_TOLERANCE_PAISE) -> eng.ReconResult:
    return eng.reconcile(ledger_valid, bank_valid, period_end=period_end,
                         rounding_tolerance_paise=tolerance)
