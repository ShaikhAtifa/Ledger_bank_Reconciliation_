"""Step 1: read raw CSVs as text and record file fingerprints and load metadata."""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from pipeline import config


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def ingest(ledger_path: Path = config.LEDGER_FILE, bank_path: Path = config.BANK_FILE) -> dict:
    """Return raw frames (all text) plus metadata used by the load step."""
    load_id = uuid.uuid4().hex[:12]
    loaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    ledger = pd.read_csv(ledger_path, dtype=str, keep_default_na=False)
    bank = pd.read_csv(bank_path, dtype=str, keep_default_na=False)
    ledger["source_file"] = ledger_path.name
    bank["source_file"] = bank_path.name

    return {
        "load_id": load_id,
        "loaded_at": loaded_at,
        "ledger": ledger,
        "bank": bank,
        "files": {
            ledger_path.name: {"rows": len(ledger), "sha256": file_sha256(ledger_path)},
            bank_path.name: {"rows": len(bank), "sha256": file_sha256(bank_path)},
        },
    }
