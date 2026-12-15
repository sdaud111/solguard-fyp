"""Reads a saved graph view by contract ID and optionally converts arrays to PyTorch tensors."""

import json
from pathlib import Path


def load_graph(output_dir, contract_id, variant="ast_cfg_dfg"):
    root = Path(output_dir)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    path = root / manifest[contract_id][variant]
    return json.loads(path.read_text(encoding="utf-8"))


def as_tensors(graph):
    import torch

    return {
        "x": torch.tensor(graph["node_features"], dtype=torch.float32).reshape(-1, 3),
        "edge_index": torch.tensor(graph["edge_index"], dtype=torch.long).reshape(2, -1),
        "edge_type": torch.tensor(graph["edge_type"], dtype=torch.long),
        "node_text": graph["node_text"],
    }
