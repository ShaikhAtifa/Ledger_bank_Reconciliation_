"""Paths and settings. Override the database path with the --db flag in run.py."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "raw"
OUT_DIR = ROOT / "outputs"
RUNS_DIR = OUT_DIR / "runs"
DEFAULT_DB = OUT_DIR / "recon.db"

LEDGER_FILE = RAW_DIR / "internal_ledger.csv"
BANK_FILE = RAW_DIR / "bank_statement.csv"

ROUNDING_TOLERANCE_PAISE = 5
ALLOWED_LEDGER_STATUS = {"SUCCESS", "FAILED"}
ALLOWED_TXN_TYPES = {"PAYMENT", "REFUND"}
