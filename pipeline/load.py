"""Step 4: load a relational star schema into SQLite.

Design
- fact_transactions holds validated ledger and bank rows. Primary key (source, source_id)
  makes reruns idempotent: INSERT OR IGNORE never creates duplicates.
- Bank rows are keyed by settlement too, so duplicate settlements are kept and reported,
  not silently dropped.
- Incremental: a watermark records the latest transaction date loaded per source. Each run
  re-reads a lookback window before the watermark so late-arriving rows are still picked up.
- fact_findings is rebuilt per period on each run (delete then insert), so reruns replace
  results instead of stacking them.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta

import pandas as pd

from pipeline import recon_engine as eng

SCHEMA = """
CREATE TABLE IF NOT EXISTS etl_runs (
    load_id      TEXT PRIMARY KEY,
    loaded_at    TEXT NOT NULL,
    status       TEXT NOT NULL,
    summary_json TEXT
);
CREATE TABLE IF NOT EXISTS dim_period (
    period     TEXT PRIMARY KEY,           -- 'YYYY-MM'
    period_end TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fact_transactions (
    source        TEXT NOT NULL CHECK (source IN ('ledger', 'bank')),
    source_id     TEXT NOT NULL,
    record_seq    TEXT NOT NULL,           -- '0' for ledger; settlement_id for bank
    txn_date      TEXT NOT NULL,
    txn_type      TEXT NOT NULL,
    amount_paise  INTEGER NOT NULL,
    status        TEXT,
    original_id   TEXT,
    source_file   TEXT,
    load_id       TEXT NOT NULL,
    PRIMARY KEY (source, source_id, record_seq)
);
CREATE INDEX IF NOT EXISTS ix_txn_date     ON fact_transactions (txn_date);
CREATE INDEX IF NOT EXISTS ix_txn_original ON fact_transactions (original_id);
CREATE TABLE IF NOT EXISTS fact_findings (
    period        TEXT NOT NULL,
    category      TEXT NOT NULL,
    dataset       TEXT,
    transaction_id TEXT,
    impact_paise  INTEGER NOT NULL,
    note          TEXT,
    load_id       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_findings_period_cat ON fact_findings (period, category);
CREATE TABLE IF NOT EXISTS rejected_rows (
    source        TEXT NOT NULL,
    source_id     TEXT NOT NULL,
    reject_reason TEXT NOT NULL,
    row_json      TEXT,
    load_id       TEXT NOT NULL,
    PRIMARY KEY (source, source_id, reject_reason)
);
CREATE TABLE IF NOT EXISTS etl_watermark (
    source            TEXT PRIMARY KEY,
    last_loaded_date  TEXT NOT NULL,
    load_id           TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mart_variance_by_category (
    period       TEXT NOT NULL,
    category     TEXT NOT NULL,
    label        TEXT NOT NULL,
    records      INTEGER NOT NULL,
    impact_paise INTEGER NOT NULL,
    PRIMARY KEY (period, category)
);
"""

LOOKBACK_DAYS = 3


def connect(db_path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def _ledger_rows(ledger_valid: pd.DataFrame, load_id: str):
    led = eng.prepare_ledger(ledger_valid)
    for r in led.itertuples(index=False):
        yield ("ledger", r.transaction_id, "0", r.ts.date().isoformat(), r.transaction_type,
               int(r.amount_paise), r.status, r.original_transaction_id or None,
               r.source_file, load_id)


def _bank_rows(bank_valid: pd.DataFrame, load_id: str):
    bk = eng.prepare_bank(bank_valid)
    for r in bk.itertuples(index=False):
        yield ("bank", r.transaction_reference, str(r.settlement_id), r.settlement_date.isoformat(), r.transaction_type,
               int(r.amount_paise), None, r.original_transaction_id or None,
               r.source_file, load_id)


def load_facts(conn, ledger_valid, bank_valid, load_id: str, lookback_days: int = LOOKBACK_DAYS) -> dict:
    """Insert validated rows. Returns counts of rows read and newly inserted per source."""
    stats = {}
    for source, df, rows_fn in (("ledger", ledger_valid, _ledger_rows),
                                ("bank", bank_valid, _bank_rows)):
        if df.empty:
            stats[source] = {"read": 0, "inserted": 0}
            continue
        # Materialise rows so we know the newest date before inserting
        all_rows = list(rows_fn(df, load_id))
        wm = conn.execute("SELECT last_loaded_date FROM etl_watermark WHERE source = ?",
                          (source,)).fetchone()
        if wm:
            cutoff = (date.fromisoformat(wm[0]) - timedelta(days=lookback_days)).isoformat()
            rows = [r for r in all_rows if r[3] >= cutoff]
        else:
            rows = all_rows

        before = conn.total_changes
        conn.executemany(
            "INSERT OR IGNORE INTO fact_transactions "
            "(source, source_id, record_seq, txn_date, txn_type, amount_paise, status, original_id, source_file, load_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        inserted = conn.total_changes - before

        newest = max(r[3] for r in all_rows)
        conn.execute(
            "INSERT INTO etl_watermark (source, last_loaded_date, load_id) VALUES (?, ?, ?) "
            "ON CONFLICT(source) DO UPDATE SET "
            "last_loaded_date = MAX(etl_watermark.last_loaded_date, excluded.last_loaded_date), "
            "load_id = excluded.load_id", (source, newest, load_id))
        stats[source] = {"read": len(rows), "inserted": inserted}
    conn.commit()
    return stats


def store_findings(conn, period: str, period_end: date, result: eng.ReconResult, load_id: str) -> int:
    """Replace all findings for the period, so reruns do not stack results."""
    conn.execute("INSERT OR REPLACE INTO dim_period (period, period_end) VALUES (?, ?)",
                 (period, period_end.isoformat()))
    conn.execute("DELETE FROM fact_findings WHERE period = ?", (period,))
    f = result.findings
    rows = [(period, r.category, r.dataset, r.transaction_id, int(r.impact_paise),
             r.note, load_id) for r in f.itertuples(index=False)]
    conn.executemany(
        "INSERT INTO fact_findings (period, category, dataset, transaction_id, impact_paise, note, load_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    conn.commit()
    return len(rows)


def store_rejects(conn, rejected: pd.DataFrame, source: str, id_col: str, load_id: str) -> int:
    if rejected.empty:
        return 0
    rows = []
    for _, row in rejected.iterrows():
        rows.append((source, str(row[id_col]), row["reject_reason"],
                     json.dumps(row.drop(labels=["reject_reason"]).to_dict(), default=str), load_id))
    conn.executemany(
        "INSERT OR IGNORE INTO rejected_rows (source, source_id, reject_reason, row_json, load_id) "
        "VALUES (?, ?, ?, ?, ?)", rows)
    conn.commit()
    return len(rows)


def record_run(conn, load_id: str, loaded_at: str, status: str, summary: dict) -> None:
    conn.execute("INSERT OR REPLACE INTO etl_runs (load_id, loaded_at, status, summary_json) "
                 "VALUES (?, ?, ?, ?)", (load_id, loaded_at, status, json.dumps(summary, default=str)))
    conn.commit()
