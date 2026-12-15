"""Builds selected graph combinations from structural results and manages the batch manifest."""

from __future__ import annotations

import json
import logging
from itertools import combinations
from pathlib import Path
from typing import Any

from solguard.schemas import ContractMetadata, StructuralResult
from solguard.structural import extract_structure, to_networkx_json

from .build import VIEWS, _load_source_bytes, combine
from .build import write as write_json

ABLATION_VARIANTS = tuple("_".join(v) for size in (1, 2, 3) for v in combinations(VIEWS, size))
log = logging.getLogger(__name__)


def extract_unified_graphs_for_contract(
    contract_id: str,
    file_path: str,
    *,
    pragma: str | None = None,
    views_subset: tuple[str, ...] = ABLATION_VARIANTS,
    unified_out_dir: Path | None = None,
) -> dict[str, dict[str, Any]]:
    try:
        result = extract_structure(contract_id, file_path, pragma=pragma)
    except ValueError:
        return {}
    return build_views(result, views_subset, unified_out_dir)


def build_views(
    result: StructuralResult,
    views_subset: tuple[str, ...] = ABLATION_VARIANTS,
    unified_out_dir: Path | None = None,
) -> dict[str, dict[str, Any]]:
    contract_id = result.contract_id
    file_path = result.ast.metadata.get("file_path")
    graphs_nx = {}
    for name in VIEWS:
        graph = getattr(result, name)
        if graph.contract_id != contract_id:
            raise ValueError("Mixed contract graphs")
        graphs_nx[name] = to_networkx_json(graph)
    if not set(views_subset) <= set(ABLATION_VARIANTS):
        raise ValueError("Unsupported graph view")
    source_bytes = _load_source_bytes(graphs_nx, source_path=file_path)

    variants: dict[str, dict[str, Any]] = {}
    for variant in views_subset:
        v_tuple = tuple(variant.split("_"))
        unified = combine(contract_id, v_tuple, graphs_nx, source_bytes=source_bytes)
        variants[variant] = unified
        if unified_out_dir is not None:
            out_path = unified_out_dir / variant / f"{contract_id}.json"
            write_json(out_path, unified)
    return variants


def batch_build_unified_corpus(
    contracts: list[ContractMetadata],
    unified_out_dir: Path,
    *,
    resume: bool = True,
    max_workers: int = 6,
) -> dict[str, int]:
    import concurrent.futures

    unified_out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = unified_out_dir / "manifest.json"
    manifest: dict[str, dict[str, str]] = {}
    if resume and manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}

    succeeded = 0
    skipped = 0
    failed = 0
    todo: list[ContractMetadata] = []

    for rec in contracts:
        cid = rec.contract_id

        if (
            resume
            and cid in manifest
            and all((unified_out_dir / v / f"{cid}.json").is_file() for v in ABLATION_VARIANTS)
        ):
            skipped += 1
        else:
            todo.append(rec)

    def _work(rec: ContractMetadata) -> tuple[str, dict[str, str] | None]:
        try:
            variants = extract_unified_graphs_for_contract(
                rec.contract_id,
                rec.file_path,
                pragma=rec.compiler_version or None,
                views_subset=ABLATION_VARIANTS,
                unified_out_dir=unified_out_dir,
            )
            if variants:
                return rec.contract_id, {v: f"{v}/{rec.contract_id}.json" for v in variants}
        except Exception as exc:
            log.debug("Unified extraction failed for %s: %s", rec.contract_id, exc)
        return rec.contract_id, None

    if max_workers <= 1:
        for rec in todo:
            cid, entry = _work(rec)
            if entry:
                manifest[cid] = entry
                succeeded += 1
            else:
                failed += 1
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
            for cid, entry in pool.map(_work, todo):
                if entry:
                    manifest[cid] = entry
                    succeeded += 1
                else:
                    failed += 1

    write_json(manifest_path, manifest)
    summary = {
        "succeeded": succeeded,
        "skipped_cached": skipped,
        "failed": failed,
        "total_in_manifest": len(manifest),
    }
    log.info("Unified CPG batch complete: %s", summary)
    return summary
