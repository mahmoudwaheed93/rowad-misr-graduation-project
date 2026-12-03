from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.rag.indexing import index_properties  # noqa: E402
from app.rag.ingestion import ingest_all_sources, resolve_data_path  # noqa: E402
from app.rag.retrieval import get_market_stats  # noqa: E402
from scripts.download_data import download_dataset  # noqa: E402

logger = logging.getLogger("aqar_ai.scripts.bootstrap")


def bootstrap(
    csv_path: str | None = None,
    dataset: str | None = None,
    url: str | None = None,
    source_csv: str | None = None,
    limit: int | None = None,
    rebuild: bool = False,
    recreate: bool = False,
    batch_size: int = 256,
    skip_download: bool = False,
) -> dict[str, Any]:
    """Run the full data download -> ingestion -> Qdrant hybrid indexing pipeline."""
    raw_csv = resolve_data_path(csv_path or settings.RAW_CSV_PATH)
    processed_json = resolve_data_path(settings.PROCESSED_JSON_PATH)

    if not raw_csv.exists() and not skip_download:
        has_download_source = bool(dataset or url or source_csv or os.getenv("KAGGLE_DATASET", "").strip())
        if has_download_source:
            raw_csv = download_dataset(
                dataset=dataset,
                url=url,
                source_csv=source_csv,
                output_path=str(raw_csv),
            )

    if (rebuild or not processed_json.exists()) and raw_csv.exists():
        ingest_all_sources(
            csv_path=str(raw_csv),
            output_path=str(processed_json),
            limit=limit,
        )
    elif not processed_json.exists() and not raw_csv.exists():
        raise FileNotFoundError(
            f"Neither raw CSV ({raw_csv}) nor processed JSON ({processed_json}) exists. "
            "Run scripts/download_data.py first or pass --source-csv / --dataset."
        )

    indexed_chunks = index_properties(
        rebuild_json=False,
        batch_size=batch_size,
        limit=limit,
        recreate=recreate,
    )
    stats = get_market_stats()

    summary = {
        "raw_csv": str(raw_csv),
        "processed_json": str(processed_json),
        "indexed_chunks": indexed_chunks,
        "total_properties": stats.total_properties,
        "avg_price": stats.avg_price,
        "median_price": stats.median_price,
        "sources": stats.sources,
    }
    logger.info("Bootstrap complete: %s", summary)
    return summary


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Bootstrap Aqar-AI dataset ingestion and hybrid Qdrant vector index."
    )
    parser.add_argument("--csv", type=str, default=None, help="Override raw CSV path.")
    parser.add_argument("--dataset", type=str, default=None, help="Kaggle dataset slug.")
    parser.add_argument("--url", type=str, default=None, help="Direct CSV download URL.")
    parser.add_argument("--source-csv", type=str, default=None, help="Local CSV path to stage.")
    parser.add_argument("--limit", type=int, default=None, help="Max listings/chunks to process.")
    parser.add_argument("--rebuild", action="store_true", help="Rebuild processed JSON from CSV.")
    parser.add_argument("--recreate", action="store_true", help="Recreate Qdrant collection.")
    parser.add_argument("--batch-size", type=int, default=256, help="Qdrant upsert batch size.")
    parser.add_argument("--skip-download", action="store_true", help="Do not attempt data download.")
    return parser.parse_args()


if __name__ == "__main__":
    setup_logging()
    args = _parse_args()
    result = bootstrap(
        csv_path=args.csv,
        dataset=args.dataset,
        url=args.url,
        source_csv=args.source_csv,
        limit=args.limit,
        rebuild=args.rebuild,
        recreate=args.recreate,
        batch_size=args.batch_size,
        skip_download=args.skip_download,
    )
    print(result)
