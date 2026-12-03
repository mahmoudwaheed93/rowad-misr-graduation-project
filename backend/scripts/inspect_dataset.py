from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings  # noqa: E402
from app.rag.ingestion import resolve_data_path  # noqa: E402


def inspect_raw_csv(csv_path: str | None = None, sample_rows: int = 5) -> dict[str, Any]:
    """Print and return exploratory statistics for the raw CSV dataset."""
    resolved = resolve_data_path(csv_path or settings.RAW_CSV_PATH)
    if not resolved.exists():
        raise FileNotFoundError(f"Raw CSV dataset not found at {resolved}")

    df = pd.read_csv(resolved, low_memory=False)
    print(f"Raw CSV Path: {resolved}")
    print(f"Shape: {df.shape}")
    print("\nColumns:")
    print(df.columns.tolist())
    print("\nData Types:")
    print(df.dtypes)
    print("\nMissing Values:")
    print(df.isnull().sum())
    print(f"\nDuplicate rows: {int(df.duplicated().sum())}")
    print(f"\nFirst {sample_rows} rows:")
    print(df.head(sample_rows))

    return {
        "path": str(resolved),
        "rows": int(df.shape[0]),
        "columns": list(df.columns),
        "duplicate_rows": int(df.duplicated().sum()),
    }


def inspect_processed_json(json_path: str | None = None) -> dict[str, Any]:
    """Print and return summary counts for the normalized processed JSON file."""
    resolved = resolve_data_path(json_path or settings.PROCESSED_JSON_PATH)
    if not resolved.exists():
        raise FileNotFoundError(f"Processed JSON not found at {resolved}")

    with open(resolved, encoding="utf-8") as fh:
        records = json.load(fh)

    sources: dict[str, int] = {}
    for item in records:
        meta = item.get("metadata") or {}
        src = str(meta.get("source") or "Unknown")
        sources[src] = sources.get(src, 0) + 1

    print(f"\nProcessed JSON Path: {resolved}")
    print(f"Valid normalized listings: {len(records)}")
    print(f"Sources breakdown: {sources}")
    return {
        "path": str(resolved),
        "count": len(records),
        "sources": sources,
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Inspect raw CSV and/or processed JSON dataset.")
    parser.add_argument("--csv", type=str, default=None, help="Override raw CSV path.")
    parser.add_argument("--json", type=str, default=None, help="Override processed JSON path.")
    parser.add_argument("--rows", type=int, default=5, help="Number of sample rows to print.")
    parser.add_argument(
        "--include-processed",
        action="store_true",
        help="Also inspect settings.PROCESSED_JSON_PATH if it exists.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    inspect_raw_csv(csv_path=args.csv, sample_rows=args.rows)
    if args.include_processed or args.json:
        inspect_processed_json(json_path=args.json)
