"""Preserves the original detection imports while delegating graph preparation and evaluation."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from solguard.detection.features import (
    extract_candidate_features,
    load_source_bytes,
    prepare_graph_context,
)
from solguard.detection.models import (
    load_cpu_model,
)
from solguard.schemas import Finding
from solguard.unified import ABLATION_VARIANTS as ABLATION_VARIANTS
from solguard.unified.corpus import batch_build_unified_corpus as batch_build_unified_corpus
from solguard.unified.corpus import (
    extract_unified_graphs_for_contract as extract_unified_graphs_for_contract,
)

from .evaluation import train_and_evaluate_ablations as train_and_evaluate_ablations

log = logging.getLogger(__name__)

_REPO_ROOT = Path.cwd()
DEFAULT_CHECKPOINT_PATH = _REPO_ROOT / "artifacts" / "models" / "solguard_detector.json"


def _resolve_checkpoint(checkpoint_path: Path | None) -> Path | None:
    if checkpoint_path is not None and checkpoint_path.exists():
        return checkpoint_path
    if checkpoint_path is None or checkpoint_path in (
        DEFAULT_CHECKPOINT_PATH,
        Path("artifacts/models/solguard_detector.json"),
    ):
        if DEFAULT_CHECKPOINT_PATH.exists():
            return DEFAULT_CHECKPOINT_PATH
    return None


def load_detector(checkpoint_path: Path = DEFAULT_CHECKPOINT_PATH):
    resolved = _resolve_checkpoint(checkpoint_path)
    if resolved is None:
        return None
    return load_cpu_model(resolved)


def _load_gnn_checkpoint(gnn_path: Path):
    if not gnn_path.exists():
        return None
    try:
        import torch
        from transformers import AutoModel, AutoTokenizer

        from solguard.detection.models import build_pyg_models

        ckpt = torch.load(gnn_path, map_location="cpu", weights_only=False)
        arch = ckpt.get("architecture", "SolGuardHybridRGCN")
        cls = build_pyg_models()[arch]
        if arch == "SolGuardHybridRGCN":
            net = cls(semantic_dim=int(ckpt.get("semantic_dim", 768)))
        else:
            net = cls(in_dim=4)
        net.load_state_dict(ckpt["state_dict"])
        net.eval()
        return {
            "ckpt": ckpt,
            "model": net,
            "torch": torch,
            "AutoTokenizer": AutoTokenizer,
            "AutoModel": AutoModel,
        }
    except Exception:
        return None


def filter_findings(
    file_path: str | Path,
    findings: list[tuple[str, Finding]],
    unified_graph: dict[str, Any] | None,
    *,
    checkpoint_path: Path = DEFAULT_CHECKPOINT_PATH,
    gnn_checkpoint_path: Path = _REPO_ROOT / "artifacts" / "models" / "solguard_gnn.pt",
) -> list[dict[str, Any]]:
    gnn_bundle = (
        _load_gnn_checkpoint(gnn_checkpoint_path)
        if unified_graph and unified_graph.get("num_nodes", 0) > 0
        else None
    )
    if gnn_bundle is not None:
        from torch_geometric.data import Batch

        from solguard.detection.features import (
            _line_spans_for_source,
            delexicalize_text,
            find_anchor_nodes,
            graph_to_pyg_data,
        )

        torch = gnn_bundle["torch"]
        ckpt = gnn_bundle["ckpt"]
        net = gnn_bundle["model"]
        delex = bool(ckpt.get("delexicalize", True))
        thresh = float(ckpt.get("threshold", 0.5))
        src_bytes = load_source_bytes(file_path)
        line_starts = _line_spans_for_source(src_bytes)

        emb = None
        if ckpt.get("architecture") == "SolGuardHybridRGCN":
            tok = gnn_bundle["AutoTokenizer"].from_pretrained(ckpt["encoder_name"])
            enc_m = gnn_bundle["AutoModel"].from_pretrained(ckpt["encoder_name"])
            enc_m.eval()
            texts = [
                delexicalize_text(t) if delex else t for t in unified_graph.get("node_text", [])
            ]
            with torch.no_grad():
                enc = tok(texts, padding=True, truncation=True, max_length=64, return_tensors="pt")
                out = enc_m(**enc).last_hidden_state
                mask = enc["attention_mask"].unsqueeze(-1).float()
                emb = torch.nn.functional.normalize(
                    (out * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-6), p=2, dim=-1
                )

        scored: list[dict[str, Any]] = []
        for tool, f in findings:
            cand = {"line_start": f.line_start, "line_end": f.line_end or f.line_start, "label": 0}
            anchors, _ = find_anchor_nodes(
                unified_graph, cand["line_start"], cand["line_end"], line_starts
            )
            data = graph_to_pyg_data(cand, unified_graph, src_bytes, node_embeddings=emb)
            batch = Batch.from_data_list([data])
            with torch.no_grad():
                prob = float(torch.sigmoid(net(batch))[0].item())
            scored.append(
                {
                    "tool": tool,
                    "finding": f,
                    "probability": round(prob, 4),
                    "is_true_positive": bool(f.swc_id) and (prob >= thresh),
                    "anchor_nodes": anchors,
                }
            )
        return scored

    resolved = _resolve_checkpoint(checkpoint_path)
    model = load_cpu_model(resolved) if resolved is not None else None
    delex_cpu = False
    if resolved is not None:
        try:
            delex_cpu = bool(
                json.loads(resolved.read_text(encoding="utf-8")).get("delexicalize", False)
            )
        except Exception:
            pass

    if model is None:
        return [
            {
                "tool": tool,
                "finding": f,
                "probability": None,
                "is_true_positive": bool(f.swc_id),
                "anchor_nodes": [],
            }
            for tool, f in findings
        ]

    src_bytes = load_source_bytes(file_path)
    ctx = (
        prepare_graph_context(unified_graph, src_bytes)
        if unified_graph and unified_graph.get("num_nodes", 0) > 0
        else None
    )
    scored = []
    for tool, f in findings:
        cand = {
            "analyzer": tool.lower(),
            "swc_id": f.swc_id,
            "title": f.title,
            "severity": str(getattr(f.severity, "value", f.severity)),
            "confidence": str(getattr(f.confidence, "value", f.confidence)),
            "line_start": f.line_start,
            "line_end": f.line_end or f.line_start,
        }
        vec, anchors = extract_candidate_features(
            cand, unified_graph, src_bytes, ctx=ctx, delexicalize=delex_cpu
        )
        prob = float(model.predict_proba(vec.reshape(1, -1))[0])
        is_tp = bool(f.swc_id) and (prob >= model.threshold)
        scored.append(
            {
                "tool": tool,
                "finding": f,
                "probability": round(prob, 4),
                "is_true_positive": is_tp,
                "anchor_nodes": anchors,
            }
        )
    return scored
