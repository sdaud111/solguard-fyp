"""Converts contract graphs to node-link JSON and tensor-friendly arrays for export."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from solguard.schemas import ContractGraph

log = logging.getLogger(__name__)


def to_networkx_json(graph: ContractGraph) -> dict[str, Any]:
    nx_nodes = []
    for n in graph.nodes:
        node_dict = {"id": n.id, "label": n.label, "node_type": n.node_type}
        node_dict.update(n.attributes)
        nx_nodes.append(node_dict)

    nx_links = []
    for e in graph.edges:
        nx_links.append(
            {
                "source": e.source,
                "target": e.target,
                "edge_type": e.edge_type,
            }
        )

    return {
        "directed": True,
        "multigraph": False,
        "graph": graph.metadata,
        "nodes": nx_nodes,
        "links": nx_links,
    }


def save_networkx_json(graph: ContractGraph, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    data = to_networkx_json(graph)
    output_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    log.debug("Saved networkx graph -> %s", output_path)


def load_networkx_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


_NODE_TYPE_VOCAB: dict[str, int] = {}
_EDGE_TYPE_VOCAB: dict[str, int] = {}


def _encode(value: str, vocab: dict[str, int]) -> int:
    if value not in vocab:
        vocab[value] = len(vocab)
    return vocab[value]


def to_pyg_format(graph: ContractGraph) -> dict[str, Any]:
    node_features = []
    id_to_idx: dict[int, int] = {}

    for idx, n in enumerate(graph.nodes):
        id_to_idx[n.id] = idx
        nt_id = _encode(n.node_type, _NODE_TYPE_VOCAB)
        node_features.append([nt_id, n.id])

    sources = []
    targets = []
    edge_attrs = []
    for e in graph.edges:
        src_idx = id_to_idx.get(e.source)
        tgt_idx = id_to_idx.get(e.target)
        if src_idx is None or tgt_idx is None:
            continue
        sources.append(src_idx)
        targets.append(tgt_idx)
        edge_attrs.append(_encode(e.edge_type, _EDGE_TYPE_VOCAB))

    return {
        "contract_id": graph.contract_id,
        "num_nodes": len(graph.nodes),
        "node_features": node_features,
        "edge_index": [sources, targets],
        "edge_attr": edge_attrs,
        "y": None,
        "metadata": graph.metadata,
    }


def save_pyg_json(graph: ContractGraph, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    data = to_pyg_format(graph)
    output_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    log.debug("Saved PyG graph -> %s", output_path)


def save_graph_bundle(
    contract_id: str,
    ast_graph: ContractGraph,
    cfg_graph: ContractGraph,
    dfg_graph: ContractGraph,
    output_dir: Path,
) -> None:
    slug = contract_id.replace("/", "_")
    save_networkx_json(ast_graph, output_dir / f"{slug}_ast_nx.json")
    save_networkx_json(cfg_graph, output_dir / f"{slug}_cfg_nx.json")
    save_networkx_json(dfg_graph, output_dir / f"{slug}_dfg_nx.json")
    save_pyg_json(ast_graph, output_dir / f"{slug}_ast_pyg.json")
    save_pyg_json(cfg_graph, output_dir / f"{slug}_cfg_pyg.json")
    save_pyg_json(dfg_graph, output_dir / f"{slug}_dfg_pyg.json")
