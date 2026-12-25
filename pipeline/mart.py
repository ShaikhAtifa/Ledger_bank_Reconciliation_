"""Step 5: reporting mart. One row per period and category, ready for a dashboard or ML feature table."""
from __future__ import annotations

from pipeline import recon_engine as eng


def build_mart(conn, period: str) -> int:
    conn.execute("DELETE FROM mart_variance_by_category WHERE period = ?", (period,))
    rows = []
    for cat in eng.CATEGORIES:
        cur = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(impact_paise), 0) FROM fact_findings "
            "WHERE period = ? AND category = ?", (period, cat)).fetchone()
        rows.append((period, cat, eng.CATEGORY_LABELS[cat], int(cur[0]), int(cur[1])))
    conn.executemany(
        "INSERT INTO mart_variance_by_category (period, category, label, records, impact_paise) "
        "VALUES (?, ?, ?, ?, ?)", rows)
    conn.commit()
    return len(rows)
