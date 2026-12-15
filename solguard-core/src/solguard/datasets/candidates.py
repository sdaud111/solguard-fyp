"""Joins recorded findings with labels and assigns related contracts to the same data split."""

from __future__ import annotations

import json
import logging
import random
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from solguard.schemas import AnalysisResult, ContractMetadata
from solguard.schemas.mappings import ADERYN_DETECTOR_TO_SWC, SLITHER_DETECTOR_TO_SWC

log = logging.getLogger(__name__)


class CandidateRecord(BaseModel):
    candidate_id: str
    contract_id: str
    file_path: str
    dataset_source: str = ""
    analyzer: str
    swc_id: str = ""
    title: str = ""
    severity: str = ""
    confidence: str = "medium"
    line_start: int = 0
    line_end: int = 0
    function_name: str = ""
    description: str = ""
    label: int = Field(..., description="1 = True Vulnerability, 0 = False Positive")
    group_key: str = ""
    split: str = "train"


def contract_group_key(contract_id: str) -> str:
    parts = contract_id.split("/")
    if parts[0] == "solidifi" and len(parts) >= 3:
        return f"solidifi/{parts[-1]}"
    if parts[0] == "web3bugs" and len(parts) >= 2:
        return f"web3bugs/{parts[1]}"
    return contract_id


def normalize_finding_swc(analyzer: str, finding: dict[str, Any]) -> str:
    swc = str(finding.get("swc_id", "") or "").strip()
    if swc:
        return swc
    title = str(finding.get("title", "") or "").strip().lower()
    raw = finding.get("raw") or {}
    det = str(raw.get("check") or raw.get("detector_name") or title).strip().lower()
    if analyzer == "slither":
        return SLITHER_DETECTOR_TO_SWC.get(det) or SLITHER_DETECTOR_TO_SWC.get(title, "")
    if analyzer == "aderyn":
        return ADERYN_DETECTOR_TO_SWC.get(det, "")
    return ""


def assign_group_splits(
    records: list[CandidateRecord],
    *,
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
    seed: int = 42,
) -> dict[str, list[str]]:
    groups: dict[str, list[CandidateRecord]] = defaultdict(list)
    for rec in records:
        gk = rec.group_key or contract_group_key(rec.contract_id)
        groups[gk].append(rec)

    pos_groups = []
    neg_groups = []
    for gk in sorted(groups):
        has_pos = any(r.label == 1 for r in groups[gk])
        (pos_groups if has_pos else neg_groups).append(gk)

    rng = random.Random(seed)
    rng.shuffle(pos_groups)
    rng.shuffle(neg_groups)

    split_map: dict[str, str] = {}
    for bucket in (pos_groups, neg_groups):
        n = len(bucket)
        n_train = max(1, int(round(n * train_ratio))) if n >= 3 else max(1, n - 1)
        n_val = max(1, int(round(n * val_ratio))) if n >= 3 else 0
        if n_train + n_val >= n and n >= 3:
            n_train = min(n_train, n - 2)
            n_val = n - n_train - 1
        for i, gk in enumerate(bucket):
            if i < n_train:
                split_map[gk] = "train"
            elif i < n_train + n_val:
                split_map[gk] = "val"
            else:
                split_map[gk] = "test"

    contract_splits: dict[str, set[str]] = {"train": set(), "val": set(), "test": set()}
    for rec in records:
        gk = rec.group_key or contract_group_key(rec.contract_id)
        rec.split = split_map.get(gk, "train")
        contract_splits[rec.split].add(rec.contract_id)

    return {k: sorted(v) for k, v in contract_splits.items()}


def _result_rows(source: Path | Iterable[AnalysisResult]) -> Iterable[dict[str, Any]]:
    if isinstance(source, Path):
        with source.open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    yield json.loads(line)
    else:
        for result in source:
            yield result.model_dump(mode="json")


def build_candidates_from_results(
    contracts: list[ContractMetadata],
    results_ndjson: Path | Iterable[AnalysisResult],
    *,
    analyzers: tuple[str, ...] = ("slither", "aderyn"),
    require_swc: bool = True,
    line_tolerance: int = 2,
    seed: int = 42,
) -> tuple[list[CandidateRecord], dict[str, Any]]:
    gt_map = {c.contract_id: c for c in contracts}
    candidates: list[CandidateRecord] = []
    seen_ids: set[str] = set()

    for res in _result_rows(results_ndjson):
        analyzer = res.get("analyzer", "")
        if analyzer not in analyzers:
            continue
        cid = res.get("contract_id", "")
        meta = gt_map.get(cid)
        if meta is None or meta.label not in (0, 1) or not res.get("success", True):
            continue

        gt_lines = set(meta.vuln_lines)
        gt_swcs = set(meta.vuln_classes)

        for fd in res.get("findings", []):
            swc_id = normalize_finding_swc(analyzer, fd)
            if require_swc and not swc_id:
                continue

            line_start = int(fd.get("line_start") or 0)
            line_end = int(fd.get("line_end") or line_start)
            if line_start <= 0:
                continue

            cand_id = f"{cid}::{analyzer}::{swc_id or fd.get('title', '')}::{line_start}"
            if cand_id in seen_ids:
                continue
            seen_ids.add(cand_id)

            if meta.label == 0:
                is_tp = 0
            elif gt_lines:
                cand_range = set(
                    range(max(1, line_start - line_tolerance), line_end + line_tolerance + 1)
                )
                line_hit = bool(gt_lines & cand_range)
                swc_hit = (not gt_swcs) or (not swc_id) or (swc_id in gt_swcs)
                is_tp = 1 if (line_hit and swc_hit) else 0
            else:
                is_tp = 1 if (gt_swcs and swc_id in gt_swcs) else 0

            candidates.append(
                CandidateRecord(
                    candidate_id=cand_id,
                    contract_id=cid,
                    file_path=meta.file_path,
                    dataset_source=meta.dataset_source,
                    analyzer=analyzer,
                    swc_id=swc_id,
                    title=str(fd.get("title", "")),
                    severity=str(fd.get("severity", "")),
                    confidence=str(fd.get("confidence", "medium")),
                    line_start=line_start,
                    line_end=line_end,
                    function_name=str(fd.get("function_name", "")),
                    description=str(fd.get("description", ""))[:500],
                    label=is_tp,
                    group_key=contract_group_key(cid),
                )
            )

    contract_splits = assign_group_splits(candidates, seed=seed)
    stats = summarize_candidates(candidates, contract_splits)
    return candidates, stats


def summarize_candidates(
    candidates: list[CandidateRecord],
    contract_splits: dict[str, list[str]],
) -> dict[str, Any]:
    by_split: dict[str, dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "total": 0})
    by_tool: dict[str, dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "total": 0})
    by_swc: dict[str, dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0})

    for c in candidates:
        key = "tp" if c.label == 1 else "fp"
        by_split[c.split][key] += 1
        by_split[c.split]["total"] += 1
        by_tool[c.analyzer][key] += 1
        by_tool[c.analyzer]["total"] += 1
        by_swc[c.swc_id or "none"][key] += 1

    return {
        "total_candidates": len(candidates),
        "total_tp": sum(1 for c in candidates if c.label == 1),
        "total_fp": sum(1 for c in candidates if c.label == 0),
        "unique_contracts": len({c.contract_id for c in candidates}),
        "contract_splits": {k: len(v) for k, v in contract_splits.items()},
        "by_split": dict(by_split),
        "by_tool": dict(by_tool),
        "by_swc": dict(sorted(by_swc.items())),
    }


def save_candidates(
    candidates: list[CandidateRecord],
    stats: dict[str, Any],
    candidates_path: Path,
    splits_path: Path,
) -> None:
    candidates_path.parent.mkdir(parents=True, exist_ok=True)
    splits_path.parent.mkdir(parents=True, exist_ok=True)

    with candidates_path.open("w", encoding="utf-8") as fh:
        for rec in candidates:
            fh.write(rec.model_dump_json() + "\n")

    split_groups: dict[str, list[str]] = {"train": [], "val": [], "test": []}
    seen: dict[str, set[str]] = {"train": set(), "val": set(), "test": set()}
    for rec in candidates:
        if rec.contract_id not in seen[rec.split]:
            seen[rec.split].add(rec.contract_id)
            split_groups[rec.split].append(rec.contract_id)

    payload = {
        "stats": stats,
        "contracts": {k: sorted(v) for k, v in split_groups.items()},
    }
    splits_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    log.info(
        "Saved %d candidates -> %s; splits -> %s", len(candidates), candidates_path, splits_path
    )


def load_candidates(candidates_path: Path) -> list[CandidateRecord]:
    records: list[CandidateRecord] = []
    with candidates_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                records.append(CandidateRecord.model_validate_json(line))
    return records
