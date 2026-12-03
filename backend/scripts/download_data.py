from __future__ import annotations

import argparse
import logging
import os
import shutil
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.rag.ingestion import resolve_data_path  # noqa: E402

logger = logging.getLogger("aqar_ai.scripts.download")


def _pick_primary_csv(download_dir: Path) -> Path:
    csv_files = sorted(download_dir.rglob("*.csv"))
    if not csv_files:
        raise FileNotFoundError(f"No CSV files found inside downloaded directory: {download_dir}")

    for candidate in csv_files:
        if "propertyfinder" in candidate.name.lower():
            return candidate
    return max(csv_files, key=lambda path: path.stat().st_size)


def download_dataset(
    dataset: str | None = None,
    url: str | None = None,
    source_csv: str | None = None,
    output_path: str | None = None,
    force: bool = False,
) -> Path:
    """Download or copy the raw property CSV dataset to settings.RAW_CSV_PATH."""
    dest = resolve_data_path(output_path or settings.RAW_CSV_PATH)
    if dest.exists() and not force:
        logger.info("Raw dataset already exists at %s (pass --force to overwrite).", dest)
        return dest

    dest.parent.mkdir(parents=True, exist_ok=True)

    if source_csv:
        src = Path(source_csv)
        if not src.exists():
            raise FileNotFoundError(f"Source CSV not found: {src}")
        shutil.copy2(src, dest)
        logger.info("Copied local CSV %s -> %s", src, dest)
        return dest

    if url:
        import httpx

        tmp_dest = dest.with_suffix(".csv.part")
        with httpx.Client(follow_redirects=True, timeout=60.0) as client:
            with client.stream("GET", url) as resp:
                resp.raise_for_status()
                with open(tmp_dest, "wb") as fh:
                    for chunk in resp.iter_bytes():
                        fh.write(chunk)
        tmp_dest.replace(dest)
        logger.info("Downloaded CSV from %s -> %s", url, dest)
        return dest

    dataset_slug = (dataset or os.getenv("KAGGLE_DATASET", "")).strip()
    if not dataset_slug:
        raise ValueError(
            "No dataset source configured. Pass --dataset <owner/slug>, --url <csv_url>, "
            "--source-csv <path>, or set KAGGLE_DATASET in environment."
        )

    import kagglehub

    downloaded_path = Path(kagglehub.dataset_download(dataset_slug))
    primary_csv = _pick_primary_csv(downloaded_path)
    shutil.copy2(primary_csv, dest)
    logger.info("Copied Kaggle dataset CSV (%s) -> %s", primary_csv.name, dest)
    return dest


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download or stage raw Egyptian real-estate CSV into settings.RAW_CSV_PATH."
    )
    parser.add_argument("--dataset", type=str, default=None, help="Kaggle dataset slug (owner/name).")
    parser.add_argument("--url", type=str, default=None, help="Direct CSV download URL.")
    parser.add_argument("--source-csv", type=str, default=None, help="Local CSV file path to copy.")
    parser.add_argument("--output", type=str, default=None, help="Override destination CSV path.")
    parser.add_argument("--force", action="store_true", help="Overwrite existing raw CSV.")
    return parser.parse_args()


if __name__ == "__main__":
    setup_logging()
    args = _parse_args()
    download_dataset(
        dataset=args.dataset,
        url=args.url,
        source_csv=args.source_csv,
        output_path=args.output,
        force=args.force,
    )
