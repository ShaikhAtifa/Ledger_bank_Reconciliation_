#!/usr/bin/env python3
"""Compare query plans with and without the secondary indexes on fact_transactions.

Usage: python3 tools/explain_queries.py [path/to/recon.db]
Works on a temporary copy and writes docs/query_plans.md.
"""
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "outputs" / "recon.db"
COPY = ROOT / "outputs" / "recon_plan_copy.db"

QUERIES = {
    "Orphaned refunds (join on the primary key)": """
        SELECT r.source_id FROM fact_transactions r
        LEFT JOIN fact_transactions p
          ON p.source = 'ledger' AND p.source_id = r.original_id AND p.txn_type = 'PAYMENT'
        WHERE r.source = 'ledger' AND r.txn_type = 'REFUND' AND p.source_id IS NULL""",
    "Every refund of one payment (needs an index on original_id)": """
        SELECT source_id, amount_paise FROM fact_transactions WHERE original_id = 'T000001'""",
    "Settlements in a date window (needs an index on txn_date)": """
        SELECT source_id FROM fact_transactions
        WHERE source = 'bank' AND txn_date BETWEEN '2026-10-01' AND '2026-10-31'""",
}
DROP = ["DROP INDEX IF EXISTS ix_txn_original", "DROP INDEX IF EXISTS ix_txn_date"]


def plan(conn, sql):
    return [row[3] for row in conn.execute("EXPLAIN QUERY PLAN " + sql)]


def main():
    shutil.copy(SRC, COPY)
    conn = sqlite3.connect(COPY)
    for stmt in DROP:
        conn.execute(stmt)
    conn.commit()
    before = {n: plan(conn, q) for n, q in QUERIES.items()}
    conn.execute("CREATE INDEX ix_txn_original ON fact_transactions (original_id)")
    conn.execute("CREATE INDEX ix_txn_date ON fact_transactions (txn_date)")
    conn.commit()
    after = {n: plan(conn, q) for n, q in QUERIES.items()}
    conn.close()
    COPY.unlink()

    lines = ["# Query plans for fact_transactions", "",
             "Plans from SQLite EXPLAIN QUERY PLAN, with and without the two secondary indexes.", ""]
    for name in QUERIES:
        lines += [f"## {name}", "", "Without secondary indexes:"]
        lines += [f"- {x}" for x in before[name]]
        lines += ["", "With secondary indexes:"]
        lines += [f"- {x}" for x in after[name]]
        lines += [""]
    out = ROOT / "docs" / "query_plans.md"
    out.parent.mkdir(exist_ok=True)
    lines += ["## What this shows", "",
              "- The original_id lookup changes from a full table scan to an index search, so the index earns its place.",
              "- The date-window query keeps using the primary key, because the planner filters on source first. "
              "The txn_date index only helps queries that do not filter on source.",
              "- The orphaned-refund join already uses the primary key, so it needs no extra index.", ""]
    out.write_text("\n".join(lines), encoding="utf-8")
    print(out.read_text())


if __name__ == "__main__":
    main()
