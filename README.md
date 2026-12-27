# Ledger vs Bank Reconciliation Pipeline

A repeatable pipeline that ingests a payments ledger and a bank settlement statement, validates each row, reconciles the two, loads the results into SQLite, produces a reporting mart and quality checks on every run, and exports the tables to CSV for a Power BI dashboard.

The data is **synthetic**. `generate_ledger_data.py` creates a month of ledger and bank records with known gaps planted on purpose, so results can be checked against an answer key.

## Pipeline stages

| Stage | Module | What it does |
|---|---|---|
| 1. Ingest | `pipeline/ingest.py` | Reads raw CSVs, records row counts and SHA-256 fingerprints, assigns a load ID |
| 2. Validate | `pipeline/validate.py` | Checks required columns, IDs, amounts, dates, types, signs and status values. Invalid rows are kept with a reason |
| 3. Reconcile | `pipeline/reconcile_step.py`, `pipeline/recon_engine.py` | Classifies gaps as duplicate, orphaned refund, timing lag, rounding, or unexplained. The impacts sum exactly to the variance |
| 4. Load | `pipeline/load.py` | Loads the warehouse tables into SQLite. Idempotent, incremental with a lookback window, keeps a watermark and a run log |
| 5. Mart | `pipeline/mart.py` | Builds a variance-by-category table per period for reporting |
| 6. Quality | `pipeline/quality.py` | Named pass/fail checks: residual is zero, no lost rows, duplicates reported, mart matches findings |
| 7. Export | `pipeline/export.py` | Writes the reporting tables to `outputs/powerbi/*.csv`, with amounts in rupees (`amount_inr`) alongside paise |

`run.py` runs all stages in order and exits with status 1 if any quality check fails, so a scheduler can flag the run. The export runs after every run, so the CSVs always match the database.

## Data model

```
fact_transactions           one row per ledger or bank record
                            key: (source, source_id, record_seq)
fact_findings               reconciliation results per period and category
mart_variance_by_category   reporting table: period x category
dim_period                  period end dates
etl_watermark               latest date loaded per source
etl_runs                    one row per run, with checks and counts
rejected_rows               invalid rows and the reason they were rejected
```

Bank rows are keyed by settlement as well as reference, so duplicate settlements are kept in the warehouse and reported as findings, not dropped.

Money is stored as integer paise. The CSV exports add `amount_inr` (or `impact_inr`) columns, which are the same values divided by 100, for use in Power BI.

## Power BI dashboard

 is a Power BI template with the model and visuals built on the exported CSVs.
 <img width="575" height="324" alt="image" src="https://github.com/user-attachments/assets/f688de2d-3121-4ca8-9cd4-a3bd11387a41" />
 
The template's Power Query steps point at a fixed Windows path (` `). If your project lives somewhere else, update the path in **Transform data → Edit parameters** or in each table's source step.

## Run

```bash
pip install -r requirements.txt
python3 generate_ledger_data.py      # creates raw/ CSVs (synthetic, run once)
python3 run.py                       # runs the pipeline, writes outputs/recon.db and outputs/powerbi/*.csv
python3 run.py                       # run again: nothing new is inserted, CSVs are refreshed
pytest -q                            # 6 tests
python3 tools/explain_queries.py     # query plans, written to docs/query_plans.md
```

On Windows, use `python` in place of `python3`.

## Results on the generated data

| Category | Records | Impact (INR) |
|---|---|---|
| Timing / settlement lag | 6 | -22,804.72 |
| Rounding differences | 10 | -0.19 |
| Duplicate settlements | 3 | 9,361.66 |
| Orphaned refunds | 2 | -1,749.00 |
| Unexplained | 0 | 0.00 |

Total variance: -15,192.25 INR. The variance bridge reconciles to zero. A second run of the pipeline inserts no new rows, and the findings are replaced rather than duplicated.

## Design choices

- **Integer paise for money.** No floating-point drift in totals. Rupee columns are added only at export, for reporting.
- **Validation keeps rejects.** Invalid rows are stored with a reason, so they can be investigated rather than silently removed.
- **Idempotent loads.** The primary key plus `INSERT OR IGNORE` means reruns cannot duplicate facts.
- **Incremental with a lookback window.** Each run reads only rows since the watermark minus 3 days, so late-arriving records are still caught.
- **Findings are replaced per period.** Reruns do not stack results.
- **Quality checks are named and logged.** Every run writes a JSON summary to `outputs/runs/`.
- **Exports are full copies.** Each run rewrites every CSV, so Power BI refreshes always show the whole database.

## Limitations

- SQLite, not a server database. The same schema works in PostgreSQL with small type changes, but this has not been run against one.
- No migrations. If the schema changes, delete `outputs/recon.db` and rerun.
- Matching is by transaction ID only. A production system would also match on amount and date windows.
- One currency (INR), one month, synthetic data. The dashboard trend views need more months of data to be meaningful.
- The Unexplained category is empty in the generated data, so it shows zero.
- Not scheduled yet. The same `run.py` entry point can be wrapped by a scheduler; orchestration is a separate step.
- Power BI Desktop reads local CSVs. Scheduled refresh in the Power BI Service would need a gateway or a cloud data source.
- Query plans: the date-window query does not use the `txn_date` index, because the planner filters on `source` first. See `docs/query_plans.md`.

## Project structure

```
pipeline/            pipeline stages, reconciliation engine and CSV export
tests/               validation rules, idempotency, end-to-end checks
tools/               query plan comparison
dashboard/           Power BI template (.pbit)
docs/query_plans.md  generated query plans
outputs/             created by run.py (database, run logs, Power BI CSVs); not committed
generate_ledger_data.py   synthetic data generator
run.py               pipeline entry point
conftest.py          lets pytest import run.py
```
