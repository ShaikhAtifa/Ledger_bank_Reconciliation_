"""Step 7: export warehouse tables to CSV for Power BI."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from pipeline import config

EXPORT_DIR = config.OUT_DIR / "powerbi"
TABLES = [
    "fact_transactions",
    "fact_findings",
    "mart_variance_by_category",
    "dim_period",
    "etl_runs",
    "rejected_rows",
]


def export_csv(db_path) -> list[Path]:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    written = []
    with sqlite3.connect(db_path) as conn:
        for table in TABLES:
            df = pd.read_sql_query(f"SELECT * FROM {table}", conn)
            # Power BI is easier to use with rupees than paise
            if "amount_paise" in df.columns:
                df["amount_inr"] = df["amount_paise"] / 100
            if "impact_paise" in df.columns:
                df["impact_inr"] = df["impact_paise"] / 100
            path = EXPORT_DIR / f"{table}.csv"
            df.to_csv(path, index=False)
            written.append(path)
    conn.close()
    return written