#!/usr/bin/env python3
"""Run the full pipeline: ingest -> validate -> reconcile -> load -> mart -> quality.

Usage:
    python3 generate_ledger_data.py          # only needed once, creates raw/ CSVs
    python3 run.py                           # uses outputs/recon.db
    python3 run.py --db other.db --period-end 2026-10-31

Exits with status 1 if any quality check fails, so a scheduler can flag the run.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone

from pipeline import config, export, ingest, load, mart, quality, reconcile_step, validate

def run(db_path, period_end: date | None, tolerance: int) -> dict:
    config.OUT_DIR.mkdir(exist_ok=True)
    config.RUNS_DIR.mkdir(parents=True, exist_ok=True)

    raw = ingest.ingest()
    load_id, loaded_at = raw["load_id"], raw["loaded_at"]
    conn = load.connect(db_path)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")

    try:
        ledger_valid, ledger_rej = validate.validate_ledger(raw["ledger"])
        bank_valid, bank_rej = validate.validate_bank(raw["bank"])
        n_rej_l = load.store_rejects(conn, ledger_rej, "ledger", "transaction_id", load_id)
        n_rej_b = load.store_rejects(conn, bank_rej, "bank", "transaction_reference", load_id)

        result = reconcile_step.run_reconciliation(ledger_valid, bank_valid, period_end, tolerance)
        period = result.period_end.strftime("%Y-%m")

        load_stats = load.load_facts(conn, ledger_valid, bank_valid, load_id)
        n_findings = load.store_findings(conn, period, result.period_end, result, load_id)
        n_mart = mart.build_mart(conn, period)

        checks = quality.run_checks(conn, period, result,
                                    valid_ledger_ids=len(ledger_valid),
                                    valid_bank_ids=len(bank_valid),
                                    load_stats=load_stats)
        status = "SUCCESS" if all(c["passed"] for c in checks) else "QUALITY_FAILED"
        summary = {
            "load_id": load_id,
            "period": period,
            "files": raw["files"],
            "rejected": {"ledger": n_rej_l, "bank": n_rej_b},
            "loaded": load_stats,
            "findings_stored": n_findings,
            "mart_rows": n_mart,
            "variance_paise": result.stats["bank_total"] - result.stats["ledger_total"],
            "checks": checks,
            "status": status,
            "started_at": started,
        }
    except Exception as exc:  # record the failure in the run log, then re-raise
        load.record_run(conn, load_id, loaded_at, "FAILED", {"error": str(exc)})
        conn.close()
        raise

    load.record_run(conn, load_id, loaded_at, status, summary)
    conn.close()
    (config.RUNS_DIR / f"{load_id}.json").write_text(json.dumps(summary, indent=2, default=str))

    (config.RUNS_DIR / f"{load_id}.json").write_text(json.dumps(summary, indent=2, default=str))
    export.export_csv(db_path)
    return summary
    return summary


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", default=str(config.DEFAULT_DB))
    p.add_argument("--period-end", type=date.fromisoformat, default=None)
    p.add_argument("--tolerance", type=int, default=config.ROUNDING_TOLERANCE_PAISE)
    args = p.parse_args(argv)

    summary = run(args.db, args.period_end, args.tolerance)
    print(f"Run {summary['load_id']}  period {summary['period']}  status {summary['status']}")
    print(f"  rejected rows: ledger {summary['rejected']['ledger']}, bank {summary['rejected']['bank']}")
    print(f"  loaded (read / inserted): {summary['loaded']}")
    for c in summary["checks"]:
        mark = "PASS" if c["passed"] else "FAIL"
        print(f"  [{mark}] {c['check']}: {c['detail']}")
    return 0 if summary["status"] == "SUCCESS" else 1


if __name__ == "__main__":
    sys.exit(main())
