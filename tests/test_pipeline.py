"""Tests for validation rules, idempotent loading, and the end-to-end checks."""
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

import run as pipeline_run
from pipeline import config, load, validate


def ledger_frame(rows):
    cols = ["transaction_id", "timestamp", "amount", "status", "transaction_type",
            "original_transaction_id", "source_file"]
    df = pd.DataFrame(rows, columns=cols)
    return df


def test_valid_payment_and_refund_pass():
    df = ledger_frame([
        ["T1", "2026-10-01T10:00:00Z", "100.00", "SUCCESS", "PAYMENT", "", "x.csv"],
        ["R1", "2026-10-02T10:00:00Z", "-40.00", "SUCCESS", "REFUND", "T1", "x.csv"],
    ])
    valid, rejected = validate.validate_ledger(df)
    assert len(valid) == 2 and rejected.empty


def test_refund_with_positive_amount_is_rejected():
    df = ledger_frame([["R1", "2026-10-02T10:00:00Z", "40.00", "SUCCESS", "REFUND", "T1", "x.csv"]])
    valid, rejected = validate.validate_ledger(df)
    assert valid.empty
    assert "refund amount must be negative" in rejected["reject_reason"].iloc[0]


def test_bad_amount_and_blank_id_are_rejected_with_reasons():
    df = ledger_frame([
        ["T2", "2026-10-03T10:00:00Z", "12,00", "SUCCESS", "PAYMENT", "", "x.csv"],
        ["", "2026-10-03T10:00:00Z", "10.00", "SUCCESS", "PAYMENT", "", "x.csv"],
        ["T3", "2026-10-03T10:00:00Z", "10.00", "PENDING", "PAYMENT", "", "x.csv"],
    ])
    valid, rejected = validate.validate_ledger(df)
    assert valid.empty
    reasons = " | ".join(rejected["reject_reason"])
    assert "amount not numeric" in reasons
    assert "blank id" in reasons
    assert "unknown status" in reasons


def test_missing_required_column_fails_loudly():
    df = pd.DataFrame({"transaction_id": ["T1"]})
    with pytest.raises(ValueError, match="missing columns"):
        validate.validate_ledger(df)


def test_pipeline_is_idempotent_and_incremental(tmp_path):
    db = tmp_path / "test.db"
    first = pipeline_run.run(db, None, config.ROUNDING_TOLERANCE_PAISE)
    assert first["status"] == "SUCCESS"
    assert all(c["passed"] for c in first["checks"])

    conn = sqlite3.connect(db)
    before = conn.execute("SELECT COUNT(*) FROM fact_transactions").fetchone()[0]
    findings_before = conn.execute("SELECT COUNT(*) FROM fact_findings").fetchone()[0]
    conn.close()

    second = pipeline_run.run(db, None, config.ROUNDING_TOLERANCE_PAISE)
    assert second["status"] == "SUCCESS"
    assert second["loaded"]["ledger"]["inserted"] == 0
    assert second["loaded"]["bank"]["inserted"] == 0

    conn = sqlite3.connect(db)
    after = conn.execute("SELECT COUNT(*) FROM fact_transactions").fetchone()[0]
    findings_after = conn.execute("SELECT COUNT(*) FROM fact_findings").fetchone()[0]
    runs = conn.execute("SELECT COUNT(*) FROM etl_runs").fetchone()[0]
    conn.close()

    assert before == after, "rerun must not duplicate facts"
    assert findings_before == findings_after, "findings are replaced per period, not stacked"
    assert runs == 2, "each run is recorded in the run log"


def test_generated_data_matches_known_categories(tmp_path):
    db = tmp_path / "known.db"
    summary = pipeline_run.run(db, None, config.ROUNDING_TOLERANCE_PAISE)
    conn = sqlite3.connect(db)
    counts = dict(conn.execute(
        "SELECT category, COUNT(*) FROM fact_findings GROUP BY category").fetchall())
    conn.close()
    assert counts.get("DUPLICATE") == 3
    assert counts.get("ORPHANED_REFUND") == 2
    assert counts.get("TIMING_LAG") == 6
    assert counts.get("ROUNDING") == 10
    assert counts.get("UNEXPLAINED", 0) == 0
    assert summary["checks"]
