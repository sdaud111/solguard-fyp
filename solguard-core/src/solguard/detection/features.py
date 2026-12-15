"""Encodes candidate metadata, local graph structure and token features for the model inputs."""

from __future__ import annotations

import hashlib
import re
from bisect import bisect_right
from collections import defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from solguard.unified.build import RELATIONS

ANALYZERS = ("slither", "aderyn", "solc")
SEVERITIES = ("high", "medium", "low", "informational", "optimization")
CONFIDENCES = ("high", "medium", "low", "informational")
SWC_LIST = (
    "SWC-107",
    "SWC-104",
    "SWC-105",
    "SWC-106",
    "SWC-101",
    "SWC-128",
    "SWC-113",
    "SWC-120",
    "SWC-112",
    "SWC-115",
    "SWC-116",
    "SWC-114",
    "SWC-119",
    "SWC-132",
)
_HASH_DIM = 128
_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|==|!=|>=|<=|\+=|-=|&&|\|\|")
_DELEX_RE = re.compile(
    r"_(?:re_ent|txorigin|intou|unchk_send|tod|tmstmp|overflow|underflow)\d*"
    r"|\b(?:bug|buggy|reentrancy|txorigin|unchk)_[A-Za-z0-9_]*",
    re.IGNORECASE,
)


@lru_cache(maxsize=65536)
def delexicalize_text(text: str) -> str:
    return _DELEX_RE.sub(" _VAR_ ", text)


def _line_spans_for_source(source_bytes: bytes | None) -> list[int]:
    if not source_bytes:
        return []
    starts: list[int] = []
    pos = 0
    for line in source_bytes.splitlines(keepends=True):
        starts.append(pos)
        pos += len(line)
    return starts


def _byte_span_to_lines(span: str, line_starts: list[int]) -> tuple[int, int]:
    if not line_starts or not isinstance(span, str):
        return 0, 0
    parts = span.split(":")
    if len(parts) != 3:
        return 0, 0
    try:
        offset, length, file_idx = int(parts[0]), int(parts[1]), int(parts[2])
    except ValueError:
        return 0, 0
    if file_idx != 0 or offset < 0 or length <= 0:
        return 0, 0

    end_byte = offset + length - 1
    s_line = max(1, bisect_right(line_starts, offset))
    e_line = max(s_line, bisect_right(line_starts, end_byte))
    return s_line, e_line


def find_anchor_nodes(
    graph: dict[str, Any],
    line_start: int,
    line_end: int,
    line_starts: list[int],
) -> tuple[list[int], list[tuple[int, int]]]:
    n_nodes = int(graph.get("num_nodes", 0))
    node_ranges: list[tuple[int, int]] = [(0, 0)] * n_nodes
    if n_nodes == 0 or line_start <= 0 or not line_starts:
        return [], node_ranges

    target_end = max(line_start, line_end or line_start)
    exact_tight: list[tuple[int, int]] = []
    near_tight: list[tuple[int, int]] = []
    broad_matches: list[tuple[int, int]] = []

    for idx, rec in enumerate(graph.get("nodes", [])):
        best_span = ""
        for view in ("cfg", "dfg", "ast"):
            vnode = rec.get(view)
            if vnode and vnode.get("src"):
                best_span = vnode["src"]
                break
        if not best_span:
            continue
        ns, ne = _byte_span_to_lines(best_span, line_starts)
        node_ranges[idx] = (ns, ne)
        if ns <= 0:
            continue
        span_len = ne - ns + 1
        max_tight = max(5, target_end - line_start + 3)
        if ns <= target_end and ne >= line_start:
            if span_len <= max_tight:
                exact_tight.append((span_len, idx))
            else:
                broad_matches.append((span_len, idx))
        elif ns <= target_end + 1 and ne >= max(1, line_start - 1):
            if span_len <= max_tight:
                near_tight.append((span_len, idx))
            else:
                broad_matches.append((span_len, idx))

    if exact_tight:
        exact_tight.sort()
        return [idx for _, idx in exact_tight], node_ranges
    if near_tight:
        near_tight.sort()
        return [idx for _, idx in near_tight], node_ranges
    if broad_matches:
        broad_matches.sort()
        return [broad_matches[0][1]], node_ranges
    return [], node_ranges


def _k_hop_undirected(
    anchors: list[int],
    undir_adj: dict[int, list[int]],
    k: int = 2,
    max_nodes: int = 80,
) -> set[int]:
    visited = set(anchors)
    q = deque((a, 0) for a in anchors)
    while q and len(visited) < max_nodes:
        cur, depth = q.popleft()
        if depth >= k:
            continue
        for nxt in undir_adj.get(cur, ()):
            if nxt not in visited:
                visited.add(nxt)
                q.append((nxt, depth + 1))
                if len(visited) >= max_nodes:
                    break
    return visited


def _reachable_forward(
    starts: list[int],
    dir_adj: dict[int, list[tuple[int, str]]],
    allowed_prefixes: tuple[str, ...],
    max_hops: int = 12,
) -> set[int]:
    visited = set(starts)
    q = deque((s, 0) for s in starts)
    while q:
        cur, d = q.popleft()
        if d >= max_hops:
            continue
        for nxt, rel in dir_adj.get(cur, ()):
            if any(rel.startswith(p) for p in allowed_prefixes) and nxt not in visited:
                visited.add(nxt)
                q.append((nxt, d + 1))
    return visited


@lru_cache(maxsize=131072)
def _cached_token_hashes(text_low: str) -> tuple[tuple[int, float], ...]:
    tokens = _TOKEN_RE.findall(text_low)
    pairs: list[tuple[int, float]] = []
    for i, tok in enumerate(tokens):
        h = int.from_bytes(hashlib.blake2b(tok.encode("utf-8"), digest_size=4).digest(), "little")
        pairs.append((h % _HASH_DIM, 1.0 if ((h >> 8) & 1) == 0 else -1.0))
        if i + 1 < len(tokens):
            bg = f"{tok}_{tokens[i + 1]}"
            hb = int.from_bytes(
                hashlib.blake2b(bg.encode("utf-8"), digest_size=4).digest(), "little"
            )
            pairs.append((hb % _HASH_DIM, 0.7 if ((hb >> 8) & 1) == 0 else -0.7))
    return tuple(pairs)


def _hash_tokens(text: str, vec: np.ndarray, weight: float = 1.0) -> None:
    for bucket, sign_w in _cached_token_hashes(text.lower()):
        vec[bucket] += sign_w * weight


@dataclass
class GraphContext:
    views: set[str]
    num_nodes: int
    num_edges: int
    is_pre_08: float
    node_ranges: list[tuple[int, int]]
    undir_adj: dict[int, list[int]]
    dir_adj: dict[int, list[tuple[int, str]]]
    node_in_rel: np.ndarray
    node_out_rel: np.ndarray
    out_edges: dict[int, list[tuple[int, int]]]
    texts_low: list[str]
    feats_list: list[list[int]]
    nodes_meta: list[dict[str, Any]]


def prepare_graph_context(graph: dict[str, Any], source_bytes: bytes | None) -> GraphContext:
    n_nodes = int(graph.get("num_nodes", 0))
    n_rels = len(RELATIONS)
    line_starts = _line_spans_for_source(source_bytes)
    src_head = (
        source_bytes[:512].decode("utf-8", errors="replace") if source_bytes else ""
    ).lower()
    is_pre_08 = (
        1.0
        if any(
            v in src_head for v in ("0.4.", "^0.4", "0.5.", "^0.5", "0.6.", "^0.6", "0.7.", "^0.7")
        )
        else 0.0
    )

    nodes_meta = graph.get("nodes", [])
    node_ranges: list[tuple[int, int]] = [(0, 0)] * n_nodes
    if line_starts:
        for idx, rec in enumerate(nodes_meta):
            best_span = ""
            for view in ("cfg", "dfg", "ast"):
                vnode = rec.get(view)
                if vnode and vnode.get("src"):
                    best_span = vnode["src"]
                    break
            if best_span:
                node_ranges[idx] = _byte_span_to_lines(best_span, line_starts)

    edge_src, edge_tgt = graph.get("edge_index", [[], []])
    edge_types = graph.get("edge_type", [])
    rel_names = graph.get("relation_names", RELATIONS)

    undir_adj: dict[int, list[int]] = defaultdict(list)
    dir_adj: dict[int, list[tuple[int, str]]] = defaultdict(list)
    out_edges: dict[int, list[tuple[int, int]]] = defaultdict(list)
    node_in_rel = np.zeros((n_nodes, n_rels), dtype=np.float32)
    node_out_rel = np.zeros((n_nodes, n_rels), dtype=np.float32)

    for s, t, et in zip(edge_src, edge_tgt, edge_types):
        undir_adj[s].append(t)
        undir_adj[t].append(s)
        rname = rel_names[et] if et < len(rel_names) else ""
        dir_adj[s].append((t, rname))
        if et < n_rels:
            if 0 <= s < n_nodes:
                node_out_rel[s, et] += 1.0
                out_edges[s].append((t, et))
            if 0 <= t < n_nodes:
                node_in_rel[t, et] += 1.0

    texts_low = [str(t).lower() for t in graph.get("node_text", [])]
    return GraphContext(
        views=set(graph.get("views", [])),
        num_nodes=n_nodes,
        num_edges=len(edge_src),
        is_pre_08=is_pre_08,
        node_ranges=node_ranges,
        undir_adj=undir_adj,
        dir_adj=dir_adj,
        node_in_rel=node_in_rel,
        node_out_rel=node_out_rel,
        out_edges=out_edges,
        texts_low=texts_low,
        feats_list=graph.get("node_features", []),
        nodes_meta=nodes_meta,
    )


def _match_anchors_from_ranges(
    node_ranges: list[tuple[int, int]],
    line_start: int,
    line_end: int,
) -> list[int]:
    if not node_ranges or line_start <= 0:
        return []
    target_end = max(line_start, line_end or line_start)
    max_tight = max(5, target_end - line_start + 3)
    exact_tight: list[tuple[int, int]] = []
    near_tight: list[tuple[int, int]] = []
    broad_matches: list[tuple[int, int]] = []

    for idx, (ns, ne) in enumerate(node_ranges):
        if ns <= 0:
            continue
        span_len = ne - ns + 1
        if ns <= target_end and ne >= line_start:
            if span_len <= max_tight:
                exact_tight.append((span_len, idx))
            else:
                broad_matches.append((span_len, idx))
        elif ns <= target_end + 1 and ne >= max(1, line_start - 1):
            if span_len <= max_tight:
                near_tight.append((span_len, idx))
            else:
                broad_matches.append((span_len, idx))

    if exact_tight:
        exact_tight.sort()
        return [idx for _, idx in exact_tight]
    if near_tight:
        near_tight.sort()
        return [idx for _, idx in near_tight]
    if broad_matches:
        broad_matches.sort()
        return [broad_matches[0][1]]
    return []


def load_source_bytes(file_path: str | Path, cache: dict[str, bytes] | None = None) -> bytes | None:
    key = str(file_path)
    if cache is not None and key in cache:
        return cache[key]
    try:
        data = Path(file_path).read_bytes()
    except OSError:
        return None
    if cache is not None:
        cache[key] = data
    return data


METADATA_DIM = 3 + len(ANALYZERS) + len(SEVERITIES) + len(CONFIDENCES) + len(SWC_LIST) + 1
TOPOLOGY_DIM = 3 + 2 + 2 + 2 * len(RELATIONS) + len(RELATIONS) + 4 + 12
SEMANTIC_DIM = _HASH_DIM


def extract_candidate_features(
    candidate: dict[str, Any],
    graph: dict[str, Any] | None,
    source_bytes: bytes | None,
    *,
    ctx: GraphContext | None = None,
    delexicalize: bool = False,
) -> tuple[np.ndarray, list[int]]:
    meta_feats: list[float] = []

    if ctx is not None:
        is_pre_08 = ctx.is_pre_08
    else:
        src_text_head = (
            source_bytes[:512].decode("utf-8", errors="replace") if source_bytes else ""
        ).lower()
        is_pre_08 = (
            1.0
            if any(
                v in src_text_head
                for v in ("0.4.", "^0.4", "0.5.", "^0.5", "0.6.", "^0.6", "0.7.", "^0.7")
            )
            else 0.0
        )

    analyzer = str(candidate.get("analyzer", "")).lower()
    severity = str(candidate.get("severity", "")).lower()
    confidence = str(candidate.get("confidence", "")).lower()
    swc = str(candidate.get("swc_id", "")).upper()
    line_start = int(candidate.get("line_start") or 0)
    line_end = int(candidate.get("line_end") or line_start)

    meta_feats.extend(1.0 if analyzer == a else 0.0 for a in ANALYZERS)
    meta_feats.extend(1.0 if severity == s else 0.0 for s in SEVERITIES)
    meta_feats.extend(1.0 if confidence == c else 0.0 for c in CONFIDENCES)
    swc_matched = False
    for s in SWC_LIST:
        hit = 1.0 if swc == s else 0.0
        swc_matched = swc_matched or (hit > 0.0)
        meta_feats.append(hit)
    meta_feats.append(0.0 if swc_matched else 1.0)

    meta_feats.append(is_pre_08 if swc == "SWC-101" else 0.0)
    meta_feats.append(1.0 if line_start > 0 else 0.0)
    meta_feats.append(float(np.log1p(max(0, line_end - line_start + 1))))

    n_rels = len(RELATIONS)
    struct_dim = 3 + 4 + 2 * n_rels + n_rels + 4 + 12
    struct_vec = np.zeros(struct_dim, dtype=np.float32)
    sem_vec = np.zeros(_HASH_DIM, dtype=np.float32)

    title = str(candidate.get("title", ""))
    _hash_tokens(title, sem_vec, weight=1.0)

    if ctx is None and (not graph or graph.get("num_nodes", 0) == 0):
        feat = np.concatenate([np.asarray(meta_feats, dtype=np.float32), struct_vec, sem_vec])
        return feat, []

    if ctx is None:
        ctx = prepare_graph_context(graph, source_bytes)

    if ctx.num_nodes == 0:
        feat = np.concatenate([np.asarray(meta_feats, dtype=np.float32), struct_vec, sem_vec])
        return feat, []

    views = ctx.views
    n_nodes = ctx.num_nodes
    n_edges = ctx.num_edges
    anchors = _match_anchors_from_ranges(ctx.node_ranges, line_start, line_end)
    anchor_set = set(anchors)
    khop = (
        _k_hop_undirected(anchors, ctx.undir_adj, k=2, max_nodes=80)
        if anchors
        else set(range(min(n_nodes, 80)))
    )

    anchor_in = np.zeros(n_rels, dtype=np.float32)
    anchor_out = np.zeros(n_rels, dtype=np.float32)
    if anchors:
        valid_anchors = [a for a in anchors if 0 <= a < n_nodes]
        if valid_anchors:
            anchor_in = ctx.node_in_rel[valid_anchors].sum(axis=0)
            anchor_out = ctx.node_out_rel[valid_anchors].sum(axis=0)

    sub_rel_counts = np.zeros(n_rels, dtype=np.float32)
    for s in khop:
        for t, et in ctx.out_edges.get(s, ()):
            if t in khop:
                sub_rel_counts[et] += 1.0

    offset = 0
    for v in ("ast", "cfg", "dfg"):
        struct_vec[offset] = 1.0 if v in views else 0.0
        offset += 1
    struct_vec[offset : offset + 4] = [
        float(min(4.0, n_edges / max(1, n_nodes))),
        float(min(1.0, len(khop) / 80.0)),
        float(min(10.0, len(anchors))),
        float(len(khop) / max(1, n_nodes)),
    ]
    offset += 4
    struct_vec[offset : offset + n_rels] = np.log1p(anchor_in)
    offset += n_rels
    struct_vec[offset : offset + n_rels] = np.log1p(anchor_out)
    offset += n_rels
    struct_vec[offset : offset + n_rels] = np.log1p(sub_rel_counts)
    offset += n_rels

    feats_list = ctx.feats_list
    texts_low = ctx.texts_low
    nodes_meta = ctx.nodes_meta

    ast_cnt = cfg_cnt = dfg_cnt = aligned_cnt = 0.0
    ext_call_nodes: list[int] = []
    assign_nodes: list[int] = []
    guard_hits = loop_hits = state_var_hits = mapping_hits = delegate_hits = selfdestruct_hits = (
        prng_hits
    ) = tx_origin_hits = 0.0

    for nid in khop:
        nf = feats_list[nid] if nid < len(feats_list) else [0, 0, 0]
        ast_cnt += nf[0]
        cfg_cnt += nf[1]
        dfg_cnt += nf[2]
        if sum(nf) >= 2:
            aligned_cnt += 1.0

        txt = texts_low[nid] if nid < len(texts_low) else ""
        w = 2.0 if nid in anchor_set else 1.0
        if txt:
            _hash_tokens(delexicalize_text(txt) if delexicalize else txt, sem_vec, weight=w)

        rec = nodes_meta[nid] if nid < len(nodes_meta) else {}
        dfg_rec = rec.get("dfg") or {}
        if dfg_rec.get("state_var"):
            state_var_hits += 1.0
        if "assignment" in txt or "assign:" in txt:
            assign_nodes.append(nid)
        if any(k in txt for k in (".call", ".send(", ".transfer(", "delegatecall")):
            ext_call_nodes.append(nid)
        if "delegatecall" in txt:
            delegate_hits += 1.0
        if "selfdestruct" in txt or "suicide(" in txt:
            selfdestruct_hits += 1.0
        if any(
            k in txt
            for k in (
                "require(",
                "assert(",
                "nonreentrant",
                "onlyowner",
                "ifstatement",
                "modifierinvocation",
            )
        ):
            guard_hits += 1.0
        if any(k in txt for k in ("forstatement", "whilestatement", "dowhilestatement")):
            loop_hits += 1.0
        if "[" in txt and "]" in txt:
            mapping_hits += 1.0
        if any(k in txt for k in ("blockhash", "block.timestamp", "block.number", "now")):
            prng_hits += 1.0
        if "tx.origin" in txt:
            tx_origin_hits += 1.0

    denom = max(1.0, float(len(khop)))
    struct_vec[offset : offset + 4] = [
        ast_cnt / denom,
        cfg_cnt / denom,
        dfg_cnt / denom,
        aligned_cnt / denom,
    ]
    offset += 4

    cei_violation = 0.0
    cei_safe = 0.0
    call_in_loop = 0.0
    if ext_call_nodes and "cfg" in views:
        after_call = _reachable_forward(ext_call_nodes, ctx.dir_adj, ("cfg.",), max_hops=12)
        if any(an in after_call and an not in ext_call_nodes for an in assign_nodes):
            cei_violation = 1.0
        if loop_hits > 0:
            for cn in ext_call_nodes:
                if cn in _reachable_forward(
                    [cn], ctx.dir_adj, ("cfg.loop_back", "cfg.seq"), max_hops=8
                ):
                    call_in_loop = 1.0
                    break
    if assign_nodes and "cfg" in views:
        after_assign = _reachable_forward(assign_nodes, ctx.dir_adj, ("cfg.",), max_hops=12)
        if any(cn in after_assign and cn not in assign_nodes for cn in ext_call_nodes):
            cei_safe = 1.0

    dfg_reach_from_anchor = (
        len(_reachable_forward(anchors, ctx.dir_adj, ("dfg.",), max_hops=6))
        if (anchors and "dfg" in views)
        else 0
    )

    struct_vec[offset : offset + 12] = [
        cei_violation,
        cei_safe,
        call_in_loop,
        float(np.log1p(len(ext_call_nodes))),
        float(np.log1p(len(assign_nodes))),
        float(np.log1p(guard_hits)),
        float(np.log1p(loop_hits)),
        float(np.log1p(state_var_hits)),
        float(np.log1p(mapping_hits)),
        float(np.log1p(dfg_reach_from_anchor)),
        1.0 if (delegate_hits > 0 or selfdestruct_hits > 0) else 0.0,
        1.0 if (prng_hits > 0 or tx_origin_hits > 0) else 0.0,
    ]

    norm = float(np.linalg.norm(sem_vec))
    if norm > 0.0:
        sem_vec /= norm

    feat = np.concatenate([np.asarray(meta_feats, dtype=np.float32), struct_vec, sem_vec])
    return feat, anchors


def feature_slices(total_dim: int) -> dict[str, slice]:
    meta_dim = len(ANALYZERS) + len(SEVERITIES) + len(CONFIDENCES) + len(SWC_LIST) + 1 + 3
    sem_start = total_dim - _HASH_DIM
    return {
        "metadata": slice(0, meta_dim),
        "topology": slice(meta_dim, sem_start),
        "semantic": slice(sem_start, total_dim),
    }


def graph_to_pyg_data(
    candidate: dict[str, Any],
    graph: dict[str, Any],
    source_bytes: bytes | None,
    node_embeddings: Any | None = None,
):
    import torch
    from torch_geometric.data import Data

    n_nodes = int(graph["num_nodes"])
    line_offsets = _line_spans_for_source(source_bytes)
    anchors, _ = find_anchor_nodes(
        graph,
        int(candidate.get("line_start") or 0),
        int(candidate.get("line_end") or 0),
        line_offsets,
    )

    view_flags = torch.tensor(graph["node_features"], dtype=torch.float32).reshape(n_nodes, 3)
    anchor_mask = torch.zeros((n_nodes, 1), dtype=torch.float32)
    for idx in anchors:
        if 0 <= idx < n_nodes:
            anchor_mask[idx, 0] = 1.0

    if node_embeddings is not None:
        emb = torch.as_tensor(node_embeddings, dtype=torch.float32)
        x = torch.cat([view_flags, anchor_mask, emb], dim=-1)
    else:
        x = torch.cat([view_flags, anchor_mask], dim=-1)

    edge_index = torch.tensor(graph["edge_index"], dtype=torch.long).reshape(2, -1)
    edge_type = torch.tensor(graph["edge_type"], dtype=torch.long)
    y = torch.tensor([int(candidate.get("label", 0))], dtype=torch.long)

    return Data(
        x=x,
        edge_index=edge_index,
        edge_type=edge_type,
        anchor_mask=anchor_mask.squeeze(-1) > 0.5,
        y=y,
        node_text=graph.get("node_text", []),
    )
