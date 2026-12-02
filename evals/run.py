from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_EVALS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _EVALS_DIR.parent
_BACKEND_DIR = _REPO_ROOT / "backend"

if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core.config import settings  # noqa: E402
from app.rag import retrieval as retrieval_mod  # noqa: E402
from app.rag.normalize import normalize_text  # noqa: E402
from app.rag.retrieval import retrieve_properties  # noqa: E402
from app.rag.vector_store import get_qdrant_client, get_vector_store  # noqa: E402

_ORIG_RETRIEVE_PROPERTIES = retrieve_properties
_ORIG_GET_VECTOR_STORE = get_vector_store


def resolve_dataset_path(dataset: str | Path | None = None) -> Path:
    """Resolve the eval dataset path cleanly whether invoked from repo root or backend/."""
    if dataset is None:
        candidates = (
            _EVALS_DIR / "dataset.jsonl",
            Path("../evals/dataset.jsonl"),
            Path("evals/dataset.jsonl"),
        )
    else:
        raw = Path(dataset)
        if raw.is_absolute():
            return raw
        candidates = (
            raw,
            _REPO_ROOT / raw,
            _EVALS_DIR / raw,
        )

    for candidate in candidates:
        if candidate.exists():
            return candidate.resolve()
    return candidates[0].resolve()


def load_dataset(dataset_path: Path, limit: int | None = None) -> list[dict[str, Any]]:
    """Load JSONL evaluation queries and expectations."""
    if not dataset_path.exists():
        raise FileNotFoundError(f"Eval dataset not found at {dataset_path}")

    rows: list[dict[str, Any]] = []
    with open(dataset_path, encoding="utf-8") as fh:
        for line_no, raw_line in enumerate(fh, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                item = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on line {line_no} of {dataset_path}: {exc}") from exc
            if not isinstance(item, dict) or not isinstance(item.get("query"), str):
                raise ValueError(f"Invalid eval entry on line {line_no}: missing string 'query'")
            rows.append(item)
            if limit is not None and len(rows) >= limit:
                break
    return rows


def _extract_meta(doc: Any) -> dict[str, Any]:
    if isinstance(doc, dict):
        return dict(doc.get("metadata") if isinstance(doc.get("metadata"), dict) else doc)
    if hasattr(doc, "metadata") and isinstance(doc.metadata, dict):
        return dict(doc.metadata)
    if hasattr(doc, "model_dump"):
        return dict(doc.model_dump())
    return {}


def matches_expect(doc: Any, expect: dict[str, Any]) -> bool:
    """Return True if a retrieved Document/Property satisfies all non-null constraints in expect."""
    if not expect:
        return True

    meta = _extract_meta(doc)

    max_price = expect.get("max_price")
    if max_price is not None:
        raw_price = meta.get("price")
        if raw_price is None:
            return False
        try:
            if float(raw_price) > float(max_price):
                return False
        except (TypeError, ValueError):
            return False

    min_bedrooms = expect.get("min_bedrooms")
    if min_bedrooms is not None:
        raw_beds = meta.get("bedrooms")
        if raw_beds is None:
            return False
        try:
            if int(raw_beds) < int(min_bedrooms):
                return False
        except (TypeError, ValueError):
            return False

    location_any = expect.get("location_any")
    if location_any:
        loc_norm = normalize_text(meta.get("location"))
        if not loc_norm:
            return False
        aliases = [normalize_text(loc) for loc in location_any]
        aliases = [alias for alias in aliases if alias]
        if aliases and not any(alias in loc_norm for alias in aliases):
            return False

    expected_type = expect.get("property_type")
    if expected_type:
        expected_pt = normalize_text(expected_type)
        actual_pt = normalize_text(meta.get("property_type"))
        if not actual_pt or (expected_pt not in actual_pt and actual_pt not in expected_pt):
            return False

    return True


def _detect_empty_index() -> tuple[bool, str | None]:
    """Check cleanly whether the configured Qdrant collection has 0 points or does not exist."""
    qdrant_url = (settings.QDRANT_URL or "").strip()
    if not qdrant_url:
        local_path = Path(settings.QDRANT_LOCAL_PATH)
        if not local_path.exists():
            return True, f"Local Qdrant storage '{local_path}' does not exist yet."

    try:
        client = get_qdrant_client()
        collection = settings.QDRANT_COLLECTION
        if hasattr(client, "collection_exists") and not client.collection_exists(collection):
            return True, f"Qdrant collection '{collection}' does not exist."
        res = client.count(collection_name=collection, exact=False)
        count = int(getattr(res, "count", 0) or 0)
        if count <= 0:
            return True, f"Qdrant collection '{collection}' contains 0 indexed points."
        return False, None
    except Exception as exc:
        return True, f"Qdrant unavailable: {exc}"


def evaluate_dataset(
    dataset_path: Path | None = None,
    *,
    k: int = 6,
    limit: int | None = None,
    dry_run: bool = False,
    output_dir: Path | None = None,
    retrieve_fn: Callable[..., list[Any]] | None = None,
) -> dict[str, Any]:
    """Run retrieval constraint evaluation over dataset.jsonl and save a timestamped JSON report."""
    if k <= 0:
        raise ValueError("k must be greater than 0")

    resolved_dataset = resolve_dataset_path(dataset_path)
    rows = load_dataset(resolved_dataset, limit=limit)
    if retrieve_fn is not None:
        active_retrieve = retrieve_fn
    elif retrieve_properties is not _ORIG_RETRIEVE_PROPERTIES:
        active_retrieve = retrieve_properties
    else:
        active_retrieve = retrieval_mod.retrieve_properties

    index_empty = False
    index_note: str | None = None
    using_unmocked_stack = (
        active_retrieve is _ORIG_RETRIEVE_PROPERTIES
        and retrieval_mod.get_vector_store is _ORIG_GET_VECTOR_STORE
    )
    if not dry_run and using_unmocked_stack:
        index_empty, index_note = _detect_empty_index()

    query_precisions: list[float] = []
    latencies_ms: list[float] = []
    empty_count = 0
    error_count = 0
    per_query: list[dict[str, Any]] = []

    for idx, row in enumerate(rows, start=1):
        query = row["query"]
        expect = row.get("expect") or {}
        started = time.perf_counter()
        docs: list[Any] = []
        error_msg: str | None = None

        if not dry_run and not index_empty:
            try:
                docs = list(active_retrieve(query, k=k) or [])[:k]
            except Exception as exc:
                error_msg = str(exc)
                error_count += 1
                docs = []

        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        latencies_ms.append(elapsed_ms)

        if not docs:
            empty_count += 1
            precision = 0.0
            matched = 0
        else:
            matched = sum(1 for doc in docs if matches_expect(doc, expect))
            precision = round(matched / len(docs), 4)

        query_precisions.append(precision)
        entry: dict[str, Any] = {
            "index": idx,
            "query": query,
            "returned": len(docs),
            "matched": matched,
            "precision": precision,
            "latency_ms": elapsed_ms,
        }
        if error_msg:
            entry["error"] = error_msg
        per_query.append(entry)

    total_queries = len(rows)
    constraint_precision_at_k = round(sum(query_precisions) / total_queries, 4) if total_queries else 0.0
    empty_rate = round(empty_count / total_queries, 4) if total_queries else 0.0
    avg_latency_ms = round(sum(latencies_ms) / total_queries, 2) if total_queries else 0.0

    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    results_dir = Path(output_dir) if output_dir is not None else (_EVALS_DIR / "results")
    results_dir.mkdir(parents=True, exist_ok=True)
    output_file = results_dir / f"{ts}.json"

    summary: dict[str, Any] = {
        "timestamp": ts,
        "dataset": str(resolved_dataset),
        "k": k,
        "queries": total_queries,
        "constraint_precision_at_k": constraint_precision_at_k,
        "empty_rate": empty_rate,
        "avg_latency_ms": avg_latency_ms,
        "dry_run": dry_run,
        "index_empty": index_empty,
        "errors": error_count,
        "results_file": str(output_file),
    }
    if index_note:
        summary["note"] = index_note

    payload = {
        **summary,
        "results": per_query,
    }
    with open(output_file, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    return summary


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate Aqar-AI bilingual RAG retrieval against evals/dataset.jsonl."
    )
    parser.add_argument(
        "--dataset",
        type=str,
        default=None,
        help="Path to JSONL dataset (defaults to evals/dataset.jsonl).",
    )
    parser.add_argument(
        "--k",
        type=int,
        default=6,
        help="Top-k retrieval cutoff (default: 6).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional max number of queries to evaluate.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate dataset and emit metrics report without querying Qdrant or loading embeddings.",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default=None,
        help="Directory for timestamped JSON results (default: evals/results).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    summary = evaluate_dataset(
        dataset_path=Path(args.dataset) if args.dataset else None,
        k=args.k,
        limit=args.limit,
        dry_run=args.dry_run,
        output_dir=Path(args.output_dir) if args.output_dir else None,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
