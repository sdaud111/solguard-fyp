"""Runs the graph architecture and view comparisons, including cross-dataset evaluation."""

from __future__ import annotations

import gc
import json
import logging
import os
import time
from pathlib import Path
from typing import Any

import numpy as np

from solguard.datasets.candidates import load_candidates
from solguard.detection.features import (
    _line_spans_for_source,
    delexicalize_text,
    find_anchor_nodes,
    load_source_bytes,
)
from solguard.detection.models import _binary_metrics, build_pyg_models, calibrate_threshold
from solguard.unified import ABLATION_VARIANTS as ABLATION_VARIANTS

log = logging.getLogger(__name__)

_REPO_ROOT = Path.cwd()
DEFAULT_GNN_CHECKPOINT = _REPO_ROOT / "artifacts" / "models" / "solguard_gnn.pt"


def resolve_portable_source_path(file_path: str, repo_root: Path = _REPO_ROOT) -> Path | None:
    direct = Path(file_path)
    if direct.exists():
        return direct
    norm = file_path.replace("\\", "/")
    for marker in ("data/", "tests/", "src/"):
        idx = norm.find(marker)
        if idx >= 0:
            candidate = repo_root / norm[idx:]
            if candidate.exists():
                return candidate
    return None


def load_line_offsets_map(unified_dir: Path) -> dict[str, list[int]]:
    sidecar = unified_dir / "line_offsets.json"
    if sidecar.exists():
        try:
            return json.loads(sidecar.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def precompute_node_embeddings(
    unique_texts: list[str],
    *,
    model_name: str = "microsoft/graphcodebert-base",
    cache_path: Path | None = None,
    batch_size: int = 128,
    max_length: int = 64,
    device: str | None = None,
) -> tuple[dict[str, int], Any]:
    import torch
    from transformers import AutoModel, AutoTokenizer

    if cache_path is not None and cache_path.exists():
        log.info("Loading cached node embeddings from %s", cache_path)
        payload = torch.load(cache_path, map_location="cpu", weights_only=False)
        return payload["text_to_id"], payload["emb_table"]

    dev = device or ("cuda" if torch.cuda.is_available() else "cpu")
    ordered = sorted(set(unique_texts))
    text_to_id = {txt: i + 1 for i, txt in enumerate(ordered)}

    t0_enc = time.perf_counter()
    print(f"[GraphCodeBERT] Encoding {len(ordered)} unique node texts on {dev}...", flush=True)
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    encoder = AutoModel.from_pretrained(model_name).to(dev)
    encoder.eval()
    sem_dim = int(encoder.config.hidden_size)

    rows = [torch.zeros((1, sem_dim), dtype=torch.float16)]
    with torch.no_grad():
        for i in range(0, len(ordered), batch_size):
            chunk = ordered[i : i + batch_size]
            enc = tokenizer(
                chunk,
                padding=True,
                truncation=True,
                max_length=max_length,
                return_tensors="pt",
            ).to(dev)
            out = encoder(**enc).last_hidden_state
            mask = enc["attention_mask"].unsqueeze(-1).float()
            pooled = (out * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-6)
            pooled = torch.nn.functional.normalize(pooled, p=2, dim=-1).half().cpu()
            rows.append(pooled)
            if (i // batch_size) % 50 == 49:
                print(
                    f"  encoded {min(i + batch_size, len(ordered))}/{len(ordered)} texts ({time.perf_counter() - t0_enc:.1f}s)",
                    flush=True,
                )

    emb_table = torch.cat(rows, dim=0)
    print(
        f"[GraphCodeBERT] Finished {len(ordered)} embeddings in {time.perf_counter() - t0_enc:.1f}s.",
        flush=True,
    )
    if cache_path is not None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        torch.save({"text_to_id": text_to_id, "emb_table": emb_table}, cache_path)
        log.info("Saved %d node embeddings -> %s", len(ordered), cache_path)
    return text_to_id, emb_table


def _collect_unique_node_texts(
    cids: list[str], unified_dir: Path, *, delexicalize: bool
) -> list[str]:
    texts: set[str] = set()
    for variant in ABLATION_VARIANTS:
        vdir = unified_dir / variant
        for cid in cids:
            gp = vdir / f"{cid}.json"
            if not gp.exists():
                continue
            try:
                g = json.loads(gp.read_text(encoding="utf-8"))
            except Exception:
                continue
            for raw_t in g.get("node_text", []):
                texts.add(delexicalize_text(raw_t) if delexicalize else raw_t)
    return sorted(texts)


def _build_pyg_dataset(
    candidates,
    unified_dir: Path,
    variant: str,
    text_to_id: dict[str, int] | None,
    line_offsets_map: dict[str, list[int]],
    *,
    delexicalize: bool = True,
):
    import torch
    from torch_geometric.data import Data

    src_cache: dict[str, bytes] = {}
    graph_cache: dict[
        str,
        tuple[
            dict[str, Any], list[int], torch.Tensor, torch.Tensor | None, torch.Tensor, torch.Tensor
        ],
    ] = {}
    items: list[tuple[Any, str, str]] = []

    for c in candidates:
        g_path = unified_dir / variant / f"{c.contract_id}.json"
        if not g_path.exists():
            continue
        if c.contract_id not in graph_cache:
            try:
                g = json.loads(g_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            n_nodes = int(g.get("num_nodes", 0))
            if n_nodes == 0:
                continue
            lstarts = line_offsets_map.get(c.contract_id)
            if lstarts is None:
                resolved = resolve_portable_source_path(c.file_path)
                sb = load_source_bytes(resolved, src_cache) if resolved else None
                lstarts = _line_spans_for_source(sb)

            view_flags = torch.tensor(g["node_features"], dtype=torch.float32).reshape(n_nodes, 3)
            nt_ids = None
            if text_to_id is not None:
                nt_ids = torch.tensor(
                    [
                        text_to_id.get(delexicalize_text(t) if delexicalize else t, 0)
                        for t in g.get("node_text", [])
                    ],
                    dtype=torch.long,
                )
            edge_index = torch.tensor(g["edge_index"], dtype=torch.long).reshape(2, -1)
            edge_type = torch.tensor(g["edge_type"], dtype=torch.long)
            graph_cache[c.contract_id] = (g, lstarts, view_flags, nt_ids, edge_index, edge_type)

        g, lstarts, view_flags, nt_ids, edge_index, edge_type = graph_cache[c.contract_id]
        n_nodes = int(g["num_nodes"])
        anchors, _ = find_anchor_nodes(g, c.line_start, c.line_end or c.line_start, lstarts)

        anchor_mask = torch.zeros((n_nodes, 1), dtype=torch.float32)
        for idx in anchors:
            if 0 <= idx < n_nodes:
                anchor_mask[idx, 0] = 1.0

        x = torch.cat([view_flags, anchor_mask], dim=-1)
        y = torch.tensor([int(c.label)], dtype=torch.float32)

        kwargs: dict[str, Any] = {
            "x": x,
            "edge_index": edge_index,
            "edge_type": edge_type,
            "anchor_mask": anchor_mask.squeeze(-1) > 0.5,
            "y": y,
        }
        if nt_ids is not None:
            kwargs["node_text_id"] = nt_ids
        items.append((Data(**kwargs), c.split, c.dataset_source))

    return items


class _FlatTextBaseline:
    @staticmethod
    def build(sem_dim: int = 768, hidden_dim: int = 128, dropout: float = 0.25):
        import torch
        import torch.nn as nn
        from torch_geometric.nn import global_mean_pool

        class FlatTextGNNBaseline(nn.Module):
            def __init__(self):
                super().__init__()
                self.net = nn.Sequential(
                    nn.Linear(sem_dim * 2, hidden_dim),
                    nn.GELU(),
                    nn.Dropout(dropout),
                    nn.Linear(hidden_dim, 1),
                )

            def forward(self, data, emb_table=None):
                if emb_table is not None and hasattr(data, "node_text_id"):
                    sem = emb_table[data.node_text_id].float()
                else:
                    sem = data.x[:, 4:]
                g_mean = global_mean_pool(sem, data.batch)
                mask = data.anchor_mask.unsqueeze(-1).float()
                denom = global_mean_pool(mask, data.batch).clamp(min=1e-6)
                a_mean = global_mean_pool(sem * mask, data.batch) / denom
                has_a = (global_mean_pool(mask, data.batch) > 0).float()
                a_mean = torch.where(has_a > 0, a_mean, g_mean)
                return self.net(torch.cat([a_mean, g_mean], dim=-1)).squeeze(-1)

        return FlatTextGNNBaseline()


def _train_eval_one_gnn(
    model_builder,
    train_data: list,
    val_data: list,
    test_data: list,
    *,
    emb_table=None,
    epochs: int = 20,
    batch_size: int = 128,
    lr: float = 2e-3,
    weight_decay: float = 1e-4,
    seed: int = 42,
    device: str | None = None,
    workers: int = 2,
    val_every: int = 5,
    label: str = "",
) -> tuple[dict[str, Any], dict[str, Any], float]:
    import torch
    import torch.nn as nn
    from torch_geometric.loader import DataLoader

    torch.manual_seed(seed)
    np.random.seed(seed)
    dev = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
    dev_emb = emb_table.to(dev) if emb_table is not None else None
    use_amp = dev.type == "cuda"
    nw = 0 if os.name == "nt" else max(0, int(workers))
    loader_kw: dict[str, Any] = {
        "batch_size": batch_size,
        "num_workers": nw,
        "pin_memory": (dev.type == "cuda"),
    }
    if nw > 0:
        loader_kw["persistent_workers"] = True

    tr_loader = DataLoader(train_data, shuffle=True, **loader_kw)
    va_loader = DataLoader(val_data, shuffle=False, **loader_kw)
    te_loader = DataLoader(test_data, shuffle=False, **loader_kw)

    model = model_builder().to(dev)
    y_tr = np.asarray([int(d.y.item()) for d in train_data], dtype=np.int64)
    pos_weight_val = float(np.sum(y_tr == 0)) / max(1.0, float(np.sum(y_tr == 1)))
    criterion = nn.BCEWithLogitsLoss(pos_weight=torch.tensor([pos_weight_val], device=dev))
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp) if hasattr(torch, "amp") else None

    best_val_score = -1.0
    best_state = None
    best_thresh = 0.5

    def _eval_loader(loader):
        model.eval()
        probs, ys = [], []
        t0 = time.perf_counter()
        with torch.no_grad():
            for batch in loader:
                batch = batch.to(dev, non_blocking=True)
                with torch.amp.autocast("cuda", enabled=use_amp):
                    p = torch.sigmoid(model(batch, dev_emb))
                probs.append(p.float().cpu().numpy())
                ys.append(batch.y.cpu().numpy())
        ms = ((time.perf_counter() - t0) * 1000.0) / max(1, sum(len(x) for x in ys))
        return np.concatenate(ys).astype(np.int64), np.concatenate(probs), ms

    t_start = time.perf_counter()
    for ep in range(1, epochs + 1):
        model.train()
        ep_loss = 0.0
        n_batches = 0
        for batch in tr_loader:
            batch = batch.to(dev, non_blocking=True)
            opt.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", enabled=use_amp):
                logits = model(batch, dev_emb)
                loss = criterion(logits, batch.y.view(-1))
            if scaler is not None and use_amp:
                scaler.scale(loss).backward()
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
                scaler.step(opt)
                scaler.update()
            else:
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
                opt.step()
            ep_loss += float(loss.detach().item())
            n_batches += 1
        sched.step()

        if ep % max(1, val_every) == 0 or ep == epochs:
            yv, pv, _ = _eval_loader(va_loader)
            t_val = calibrate_threshold(yv, pv, min_recall=0.88)
            m_val = _binary_metrics(yv, pv, t_val)
            score = m_val["f1"] + 0.1 * m_val["recall"]
            if score > best_val_score:
                best_val_score = score
                best_thresh = t_val
                best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}
            if label:
                print(
                    f"  {label} | ep {ep}/{epochs} | loss={ep_loss / max(1, n_batches):.4f} "
                    f"| val_F1={m_val['f1']:.4f} | {time.perf_counter() - t_start:.1f}s",
                    flush=True,
                )

    train_secs = time.perf_counter() - t_start
    if best_state is not None:
        model.load_state_dict(best_state)

    yt, pt, infer_ms = _eval_loader(te_loader)
    test_metrics = _binary_metrics(yt, pt, best_thresh)
    try:
        from sklearn.metrics import roc_auc_score

        test_metrics["auroc"] = round(float(roc_auc_score(yt, pt)), 4)
    except Exception:
        test_metrics["auroc"] = 0.0
    test_metrics["threshold"] = best_thresh
    test_metrics["train_seconds"] = round(train_secs, 2)
    test_metrics["infer_ms_per_finding"] = round(infer_ms, 4)
    return test_metrics, best_state or {}, best_thresh


def run_gnn_ablation_suite(
    candidates_path: Path,
    unified_dir: Path,
    output_dir: Path,
    checkpoint_path: Path = DEFAULT_GNN_CHECKPOINT,
    *,
    encoder_name: str = "microsoft/graphcodebert-base",
    delexicalize: bool = True,
    epochs: int = 20,
    batch_size: int = 128,
    workers: int = 2,
    val_every: int = 5,
) -> dict[str, Any]:
    import torch

    output_dir.mkdir(parents=True, exist_ok=True)
    candidates = load_candidates(candidates_path)
    pyg_classes = build_pyg_models()
    line_offsets_map = load_line_offsets_map(unified_dir)

    cids = sorted({c.contract_id for c in candidates})
    cache_file = checkpoint_path.parent / f"node_emb_{'delex' if delexicalize else 'raw'}.pt"
    if cache_file.exists():
        text_to_id, emb_table = precompute_node_embeddings(
            [], model_name=encoder_name, cache_path=cache_file
        )
    else:
        unique_texts = _collect_unique_node_texts(cids, unified_dir, delexicalize=delexicalize)
        text_to_id, emb_table = precompute_node_embeddings(
            unique_texts,
            model_name=encoder_name,
            cache_path=cache_file,
        )
    sem_dim = int(emb_table.size(1)) if emb_table is not None else 768

    results: list[dict[str, Any]] = []
    cross_results: list[dict[str, Any]] = []
    best_overall_f1 = -1.0
    best_artifact = None

    full_items = _build_pyg_dataset(
        candidates,
        unified_dir,
        "ast_cfg_dfg",
        text_to_id,
        line_offsets_map,
        delexicalize=delexicalize,
    )
    tr_full = [d for d, sp, _ in full_items if sp == "train"]
    va_full = [d for d, sp, _ in full_items if sp == "val"]
    te_full = [d for d, sp, _ in full_items if sp == "test"]

    arch_runs = [
        (
            "FlatText-GraphCodeBERT (No Graph)",
            "FlatText",
            "none",
            lambda: _FlatTextBaseline.build(sem_dim=sem_dim),
            emb_table,
        ),
        (
            "HomogeneousGATv2 (TSE-2025 Baseline)",
            "HomogeneousGATv2",
            "ast_cfg_dfg",
            lambda: pyg_classes["HomogeneousGATv2"](in_dim=4),
            None,
        ),
        (
            "RelationalRGCN (MVD-HG Baseline)",
            "RelationalRGCN",
            "ast_cfg_dfg",
            lambda: pyg_classes["RelationalRGCN"](in_dim=4),
            None,
        ),
        (
            "SolGuardHybridRGCN (GraphCodeBERT+RGCN)",
            "SolGuardHybridRGCN",
            "ast_cfg_dfg",
            lambda: pyg_classes["SolGuardHybridRGCN"](semantic_dim=sem_dim),
            emb_table,
        ),
    ]

    run_idx = 0
    total_runs = (
        4
        + (
            4
            if len([d for d, _, src in full_items if src == "SolidiFI"]) >= 20
            and len([d for d, _, src in full_items if src == "SmartBugs-Curated"]) >= 20
            else 0
        )
        + (len(ABLATION_VARIANTS) - 1)
    )

    for exp_name, arch, var_name, builder, cur_emb in arch_runs:
        run_idx += 1
        print(f"\n[{run_idx}/{total_runs}] Training {exp_name} ({var_name})...", flush=True)
        m, state, thresh = _train_eval_one_gnn(
            builder,
            tr_full,
            va_full,
            te_full,
            emb_table=cur_emb,
            epochs=epochs,
            batch_size=batch_size,
            workers=workers,
            val_every=val_every,
            label=f"[{run_idx}/{total_runs}] {arch}",
        )
        row = {"experiment": exp_name, "architecture": arch, "variant": var_name, **m}
        results.append(row)
        print(
            f"  -> Done {exp_name}: F1={m['f1']:.4f}, P={m['precision']:.4f}, "
            f"R={m['recall']:.4f}, FP_Pruned={100.0 * m['fp_pruned_rate']:.1f}% ({m['train_seconds']}s)",
            flush=True,
        )
        if m["f1"] > best_overall_f1 and arch == "SolGuardHybridRGCN":
            best_overall_f1 = m["f1"]
            best_artifact = {
                "architecture": arch,
                "graph_variant": var_name,
                "encoder_name": encoder_name,
                "delexicalize": delexicalize,
                "semantic_dim": sem_dim,
                "threshold": thresh,
                "metrics": row,
                "state_dict": state,
            }
            checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
            torch.save(best_artifact, checkpoint_path)
            print(f"  -> Saved checkpoint -> {checkpoint_path}", flush=True)

    cross_tr_full = [d for d, _, src in full_items if src == "SolidiFI"]
    cross_te_full = [d for d, _, src in full_items if src == "SmartBugs-Curated"]
    if len(cross_tr_full) >= 20 and len(cross_te_full) >= 20:
        cross_va = cross_tr_full[::6]
        cross_tr = [d for idx, d in enumerate(cross_tr_full) if idx % 6 != 0]
        for exp_name, arch, _, builder, cur_emb in arch_runs:
            run_idx += 1
            print(
                f"\n[{run_idx}/{total_runs}] Cross-Dataset (SolidiFI->SmartBugs): {exp_name}...",
                flush=True,
            )
            cm, _, _ = _train_eval_one_gnn(
                builder,
                cross_tr,
                cross_va,
                cross_te_full,
                emb_table=cur_emb,
                epochs=epochs,
                batch_size=batch_size,
                workers=workers,
                val_every=val_every,
                label=f"[{run_idx}/{total_runs}] Cross-{arch}",
            )
            cross_results.append({"experiment": exp_name, **cm})
            print(
                f"  -> Done Cross-{exp_name}: F1={cm['f1']:.4f}, FP_Pruned={100.0 * cm['fp_pruned_rate']:.1f}% ({cm['train_seconds']}s)",
                flush=True,
            )

    del full_items, tr_full, va_full, te_full
    gc.collect()

    for variant in ABLATION_VARIANTS:
        if variant == "ast_cfg_dfg":
            continue
        run_idx += 1
        print(
            f"\n[{run_idx}/{total_runs}] 7-View Ablation: SolGuardHybridRGCN ({variant})...",
            flush=True,
        )
        v_items = _build_pyg_dataset(
            candidates,
            unified_dir,
            variant,
            text_to_id,
            line_offsets_map,
            delexicalize=delexicalize,
        )
        tr_v = [d for d, sp, _ in v_items if sp == "train"]
        va_v = [d for d, sp, _ in v_items if sp == "val"]
        te_v = [d for d, sp, _ in v_items if sp == "test"]
        m, _, _ = _train_eval_one_gnn(
            lambda: pyg_classes["SolGuardHybridRGCN"](semantic_dim=sem_dim),
            tr_v,
            va_v,
            te_v,
            emb_table=emb_table,
            epochs=epochs,
            batch_size=batch_size,
            workers=workers,
            val_every=val_every,
            label=f"[{run_idx}/{total_runs}] {variant}",
        )
        results.append(
            {
                "experiment": f"SolGuardHybridRGCN ({variant})",
                "architecture": "SolGuardHybridRGCN",
                "variant": variant,
                **m,
            }
        )
        print(
            f"  -> Done {variant}: F1={m['f1']:.4f}, FP_Pruned={100.0 * m['fp_pruned_rate']:.1f}% ({m['train_seconds']}s)",
            flush=True,
        )
        del v_items, tr_v, va_v, te_v
        gc.collect()

    if best_artifact is not None:
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        torch.save(best_artifact, checkpoint_path)

    report = {
        "encoder_name": encoder_name,
        "delexicalize": delexicalize,
        "checkpoint_path": str(checkpoint_path),
        "experiments": results,
        "cross_dataset_generalization": cross_results,
    }
    (output_dir / "ablation_gnn_metrics.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )

    md = [
        "# SolGuard Phase 2: Deep GNN + GraphCodeBERT Benchmark & 7-View Ablations",
        "",
        f"- **Semantic Encoder**: `{encoder_name}` (`delexicalize={delexicalize}`)",
        f"- **Unique Node Embeddings**: {len(text_to_id)} (`dim={sem_dim}`)",
        "",
        "## 1. Architecture Comparison & 7-View CPG Ablations",
        "",
        "| Experiment | View | Precision | Recall | F1 | AUROC | FPR | FP Pruned | Infer (ms) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        md.append(
            f"| {r['experiment']} | `{r['variant']}` | {r['precision']:.4f} | {r['recall']:.4f} | "
            f"**{r['f1']:.4f}** | {r.get('auroc', 0.0):.4f} | {r['fpr']:.4f} | {100.0 * r['fp_pruned_rate']:.1f}% | {r['infer_ms_per_finding']:.3f} |"
        )
    if cross_results:
        md += [
            "",
            "## 2. Cross-Dataset Unseen Generalization (`SolidiFI -> SmartBugs-Curated`)",
            "",
            "| Model | Precision | Recall | F1 | AUROC | FPR | FP Pruned |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for r in cross_results:
            md.append(
                f"| {r['experiment']} | {r['precision']:.4f} | {r['recall']:.4f} | "
                f"**{r['f1']:.4f}** | {r.get('auroc', 0.0):.4f} | {r['fpr']:.4f} | {100.0 * r['fp_pruned_rate']:.1f}% |"
            )
    (output_dir / "ablation_gnn_metrics.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    tex = [
        "% Auto-generated by solguard.detection.train_gnn",
        "\\begin{table}[htbp]",
        "\\centering",
        "\\caption{Phase 2 Deep Graph Filtering: SOTA Architecture Comparison and 7-View CPG Ablations}",
        "\\begin{tabular}{lccccccc}",
        "\\toprule",
        "Model / Graph Variant & View & Precision & Recall & F1 & AUROC & FPR & FP Pruned \\\\",
        "\\midrule",
    ]
    for r in results:
        exp_tex = r["experiment"].replace("_", "\\_")
        var_tex = r["variant"].replace("_", "+")
        tex.append(
            f"{exp_tex} & {var_tex} & {r['precision']:.3f} & {r['recall']:.3f} & "
            f"\\textbf{{{r['f1']:.3f}}} & {r.get('auroc', 0.0):.3f} & {r['fpr']:.3f} & {100.0 * r['fp_pruned_rate']:.1f}\\% \\\\"
        )
    tex += ["\\bottomrule", "\\end{tabular}", "\\end{table}", ""]
    (output_dir / "ablation_gnn_metrics.tex").write_text("\n".join(tex), encoding="utf-8")

    return report
