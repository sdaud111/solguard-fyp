"""Runs CPU comparisons on stored candidates and reports validation selection and test scores."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

import numpy as np

from solguard.datasets.candidates import CandidateRecord, load_candidates
from solguard.detection.features import (
    GraphContext,
    extract_candidate_features,
    feature_slices,
    load_source_bytes,
    prepare_graph_context,
)
from solguard.detection.models import (
    CPGResidualMLPDetector,
    LinearBaselineDetector,
    _binary_metrics,
)
from solguard.unified import ABLATION_VARIANTS as ABLATION_VARIANTS

log = logging.getLogger(__name__)

_REPO_ROOT = Path.cwd()
DEFAULT_CHECKPOINT_PATH = _REPO_ROOT / "artifacts" / "models" / "solguard_detector.json"


def _build_feature_matrix(
    candidates: list[CandidateRecord],
    unified_dir: Path,
    variant: str,
    ctx_cache: dict[str, GraphContext | None],
    src_cache: dict[str, bytes],
    *,
    delexicalize: bool = False,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[str]]:
    X_rows: list[np.ndarray] = []
    y_rows: list[int] = []
    splits: list[str] = []
    matched_mask: list[bool] = []

    for c in candidates:
        src_bytes = load_source_bytes(c.file_path, src_cache)
        cache_key = f"{variant}::{c.contract_id}"
        if cache_key not in ctx_cache:
            g_path = unified_dir / variant / f"{c.contract_id}.json"
            if g_path.exists():
                try:
                    g = json.loads(g_path.read_text(encoding="utf-8"))
                    ctx_cache[cache_key] = (
                        prepare_graph_context(g, src_bytes) if g.get("num_nodes", 0) > 0 else None
                    )
                except Exception:
                    ctx_cache[cache_key] = None
            else:
                ctx_cache[cache_key] = None

        ctx = ctx_cache[cache_key]
        vec, anchors = extract_candidate_features(
            c.model_dump(), None, src_bytes, ctx=ctx, delexicalize=delexicalize
        )
        X_rows.append(vec)
        y_rows.append(c.label)
        splits.append(c.split)
        matched_mask.append(bool(anchors))

    return (
        np.vstack(X_rows),
        np.asarray(y_rows, dtype=np.int64),
        np.asarray(matched_mask, dtype=bool),
        splits,
    )


def train_and_evaluate_ablations(
    candidates_path: Path,
    unified_dir: Path,
    output_dir: Path,
    checkpoint_path: Path = DEFAULT_CHECKPOINT_PATH,
    *,
    require_graphs: bool = True,
    delexicalize: bool = False,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    candidates = load_candidates(candidates_path)

    if require_graphs:
        candidates = [
            c
            for c in candidates
            if (unified_dir / "ast_cfg_dfg" / f"{c.contract_id}.json").exists()
        ]
    if not candidates:
        raise ValueError("No candidates with extracted unified graphs available for training.")

    graph_cache: dict[str, dict[str, Any]] = {}
    src_cache: dict[str, bytes] = {}

    results: list[dict[str, Any]] = []
    best_model = None
    best_model_name = ""
    best_variant = "ast_cfg_dfg"
    best_f1 = -1.0

    X_full, y_full, matched_full, splits_full = _build_feature_matrix(
        candidates, unified_dir, "ast_cfg_dfg", graph_cache, src_cache, delexicalize=delexicalize
    )
    split_arr = np.asarray(splits_full)
    tr = split_arr == "train"
    va = split_arr == "val"
    te = split_arr == "test"
    if not all(mask.any() for mask in (tr, va, te)):
        raise ValueError("Training requires nonempty train, val and test splits")
    slices = feature_slices(X_full.shape[1])

    src_arr = np.asarray([c.dataset_source for c in candidates])

    from collections import Counter

    tr_counts = Counter(src_arr[tr].tolist())
    max_cnt = max(tr_counts.values()) if tr_counts else 1
    tr_weights = np.asarray(
        [
            min(5.0, float(np.sqrt(max_cnt / max(1, tr_counts.get(s, max_cnt)))))
            for s in src_arr[tr]
        ],
        dtype=np.float32,
    )

    def _run_experiment(
        name: str, variant: str, X_mat: np.ndarray, model_cls, slice_mode: str = "all"
    ) -> dict[str, Any]:
        nonlocal best_model, best_model_name, best_variant, best_f1
        t0 = time.perf_counter()
        model = model_cls(X_mat.shape[1])
        model.fit(X_mat[tr], y_full[tr], X_mat[va], y_full[va], sample_weight=tr_weights)
        train_sec = time.perf_counter() - t0

        validation_f1 = _binary_metrics(
            y_full[va], model.predict_proba(X_mat[va]), model.threshold
        )["f1"]
        t1 = time.perf_counter()
        test_prob = model.predict_proba(X_mat[te])
        infer_ms = ((time.perf_counter() - t1) * 1000.0) / max(1, int(np.sum(te)))

        m = _binary_metrics(y_full[te], test_prob, model.threshold)
        row = {
            "experiment": name,
            "variant": variant,
            "slice_mode": slice_mode,
            "validation_f1": validation_f1,
            "model_type": model.model_type,
            "feature_dim": int(X_mat.shape[1]),
            "threshold": float(model.threshold),
            "train_count": int(np.sum(tr)),
            "val_count": int(np.sum(va)),
            "test_count": int(np.sum(te)),
            "train_seconds": round(train_sec, 3),
            "infer_ms_per_finding": round(infer_ms, 4),
            **m,
        }
        results.append(row)

        if slice_mode == "all" and validation_f1 > best_f1:
            best_f1 = validation_f1
            best_model = model
            best_model_name = name
            best_variant = variant
        return row

    y_test = y_full[te]
    raw_static = _binary_metrics(y_test, np.ones_like(y_test, dtype=np.float32), 0.5)
    results.append(
        {
            "experiment": "Static Union Baseline (No Filter)",
            "variant": "none",
            "slice_mode": "raw",
            "model_type": "all_positive",
            "feature_dim": 0,
            "threshold": 0.0,
            "train_count": int(np.sum(tr)),
            "val_count": int(np.sum(va)),
            "test_count": int(np.sum(te)),
            "train_seconds": 0.0,
            "infer_ms_per_finding": 0.0,
            **raw_static,
        }
    )

    _run_experiment(
        "Baseline: Metadata Only (MLP)",
        "none",
        X_full[:, slices["metadata"]],
        CPGResidualMLPDetector,
        slice_mode="metadata",
    )

    _run_experiment(
        "Baseline: Text Tokens Only (MLP)",
        "none",
        X_full[:, slices["semantic"]],
        CPGResidualMLPDetector,
        slice_mode="semantic",
    )

    X_no_topo = np.hstack([X_full[:, slices["metadata"]], X_full[:, slices["semantic"]]])
    _run_experiment(
        "Baseline: Metadata + Text (No CPG)",
        "none",
        X_no_topo,
        CPGResidualMLPDetector,
        slice_mode="meta_sem",
    )

    for variant in ABLATION_VARIANTS:
        if variant == "ast_cfg_dfg":
            Xv = X_full
        else:
            Xv, _, _, _ = _build_feature_matrix(
                candidates, unified_dir, variant, graph_cache, src_cache, delexicalize=delexicalize
            )
        _run_experiment(
            f"CPG-MLP ({variant})", variant, Xv, CPGResidualMLPDetector, slice_mode="all"
        )

    _run_experiment(
        "CPG-Linear (ast_cfg_dfg)", "ast_cfg_dfg", X_full, LinearBaselineDetector, slice_mode="all"
    )

    cross_tr = (src_arr == "SolidiFI") & tr
    cross_va = (src_arr == "SolidiFI") & va
    cross_te = src_arr == "SmartBugs-Curated"
    cross_results: list[dict[str, Any]] = []
    if cross_va.any() and int(np.sum(cross_tr)) >= 20 and int(np.sum(cross_te)) >= 20:
        cross_configs = [
            ("Metadata Only (No Structure)", X_full[:, slices["metadata"]]),
            ("Text Tokens Only (Lexical Bias Check)", X_full[:, slices["semantic"]]),
            (
                "Metadata + CPG Topology (No Lexical Identifiers)",
                np.hstack([X_full[:, slices["metadata"]], X_full[:, slices["topology"]]]),
            ),
            ("Full Unified CPG (Meta+Topo+Text)", X_full),
        ]
        for cname, Xc in cross_configs:
            cm = CPGResidualMLPDetector(Xc.shape[1])
            cm.fit(Xc[cross_tr], y_full[cross_tr], Xc[cross_va], y_full[cross_va])
            cmet = _binary_metrics(y_full[cross_te], cm.predict_proba(Xc[cross_te]), cm.threshold)
            cross_results.append({"experiment": cname, **cmet})

    if best_model is not None:
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        ckpt = {
            "best_experiment": best_model_name,
            "graph_variant": best_variant,
            "delexicalize": delexicalize,
            "anchor_coverage_rate": round(float(np.mean(matched_full)), 4),
            "metrics_test": next(r for r in results if r["experiment"] == best_model_name),
            "model": best_model.to_dict(),
        }
        checkpoint_path.write_text(json.dumps(ckpt, indent=2), encoding="utf-8")

    report = {
        "anchor_coverage_rate": round(float(np.mean(matched_full)), 4),
        "best_experiment": best_model_name,
        "best_f1": next(r["f1"] for r in results if r["experiment"] == best_model_name),
        "selection_validation_f1": best_f1,
        "checkpoint_path": str(checkpoint_path),
        "experiments": results,
        "cross_dataset_generalization": cross_results,
    }
    (output_dir / "ablation_metrics.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )

    md_lines = [
        "# SolGuard Phase 2: Candidate Detection & Structural Ablation Report",
        "",
        f"- **Candidates Evaluated (with unified CPGs)**: {len(candidates)} "
        f"(Train: {int(np.sum(tr))}, Val: {int(np.sum(va))}, Test: {int(np.sum(te))})",
        f"- **Anchor Line-to-Node Mapping Coverage**: {100.0 * float(np.mean(matched_full)):.1f}%",
        f"- **Production Checkpoint Model**: `{best_model_name}` (`Validation F1 = {best_f1:.4f}`)",
        f"- **Saved Checkpoint**: `{checkpoint_path}`",
        "",
        "## 1. In-Domain Stratified Group-Split Ablations (Leakage-Free Base Contract Grouping)",
        "",
        "| Experiment / Model | Graph View | Precision | Recall | F1 | FPR | FP Pruned | Infer (ms) |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        md_lines.append(
            f"| {r['experiment']} | `{r['variant']}` | {r['precision']:.4f} | {r['recall']:.4f} | "
            f"**{r['f1']:.4f}** | {r['fpr']:.4f} | {100.0 * r['fp_pruned_rate']:.1f}% | {r['infer_ms_per_finding']:.3f} |"
        )

    if cross_results:
        md_lines += [
            "",
            "## 2. Cross-Dataset Unseen Generalization (`SolidiFI -> SmartBugs-Curated`)",
            "",
            f"Evaluates out-of-distribution generalization when trained strictly on SolidiFI ({int(np.sum(cross_tr))} candidates) "
            f"and evaluated strictly on unseen SmartBugs-Curated contracts ({int(np.sum(cross_te))} candidates). "
            "Demonstrates why lexical token memorization (`_re_ent`, `bug_`) drops sharply across datasets and motivates "
            "GraphCodeBERT + RGCN structural training over multi-source corpora (`Web3Bugs` + `SmartBugs` + `SolidiFI`).",
            "",
            "| Feature Family | Precision | Recall | F1 | FPR | FP Pruned |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for cr in cross_results:
            md_lines.append(
                f"| {cr['experiment']} | {cr['precision']:.4f} | {cr['recall']:.4f} | "
                f"**{cr['f1']:.4f}** | {cr['fpr']:.4f} | {100.0 * cr['fp_pruned_rate']:.1f}% |"
            )

    (output_dir / "ablation_metrics.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return report
