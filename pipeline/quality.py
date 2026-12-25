"""Step 6: quality checks on the loaded results. Returns named pass/fail checks."""
from __future__ import annotations

from pipeline import recon_engine as eng


def run_checks(conn, period: str, result: eng.ReconResult, valid_ledger_ids: int,
               valid_bank_ids: int, load_stats: dict) -> list[dict]:
    checks = []

    def add(name, passed, detail):
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    residual = result.stats["residual"]
    add("variance bridge reconciles to zero", residual == 0, f"residual paise = {residual}")

    dup_refs = conn.execute(
        "SELECT COUNT(*) FROM (SELECT source_id FROM fact_transactions WHERE source = 'bank' "
        "GROUP BY source_id HAVING COUNT(*) > 1)").fetchone()[0]
    dup_findings = conn.execute(
        "SELECT COUNT(*) FROM fact_findings WHERE period = ? AND category = 'DUPLICATE'",
        (period,)).fetchone()[0]
    add("duplicate bank references are all reported as findings", dup_refs == dup_findings,
        f"duplicate references in warehouse = {dup_refs}, DUPLICATE findings = {dup_findings}")

    loaded_ledger = conn.execute(
        "SELECT COUNT(*) FROM fact_transactions WHERE source = 'ledger'").fetchone()[0]
    add("every valid ledger row is in the warehouse", loaded_ledger >= valid_ledger_ids,
        f"valid = {valid_ledger_ids}, in warehouse = {loaded_ledger}")

    loaded_bank = conn.execute(
        "SELECT COUNT(*) FROM fact_transactions WHERE source = 'bank'").fetchone()[0]
    add("every valid bank row is in the warehouse", loaded_bank >= valid_bank_ids,
        f"valid = {valid_bank_ids}, in warehouse = {loaded_bank}")

    findings_sum = conn.execute(
        "SELECT COALESCE(SUM(impact_paise), 0) FROM fact_findings WHERE period = ?",
        (period,)).fetchone()[0]
    expected = result.stats["bank_total"] - result.stats["ledger_total"]
    add("stored findings sum to the variance", findings_sum == expected,
        f"stored = {findings_sum}, expected = {expected}")

    mart_total = conn.execute(
        "SELECT COALESCE(SUM(impact_paise), 0) FROM mart_variance_by_category WHERE period = ?",
        (period,)).fetchone()[0]
    add("mart total matches findings total", mart_total == findings_sum,
        f"mart = {mart_total}, findings = {findings_sum}")

    return checks
