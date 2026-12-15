"""Converts compact Solidity syntax trees to graphs and retains raw trees for other builders."""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from solguard.compiler import _win_to_wsl_path as _win_to_wsl_path
from solguard.compiler import discover_solc_remappings as discover_solc_remappings
from solguard.compiler import resolve_solc_bin as resolve_solc_bin
from solguard.compiler import resolve_solc_cmd
from solguard.schemas import ContractGraph, GraphEdge, GraphNode

log = logging.getLogger(__name__)


def _is_ast_node(obj: Any) -> bool:
    return isinstance(obj, dict) and "nodeType" in obj


def _flatten_ast(
    node: dict[str, Any],
    parent_id: int | None,
    nodes: list[GraphNode],
    edges: list[GraphEdge],
    seen_ids: set[int] | None = None,
) -> int:
    if seen_ids is None:
        seen_ids = {n.id for n in nodes}

    raw_id = node.get("id")
    if isinstance(raw_id, int) and raw_id not in seen_ids:
        node_id = raw_id
    else:
        node_id = -len(nodes) - 1
        while node_id in seen_ids:
            node_id -= 1
    seen_ids.add(node_id)

    node_type = node.get("nodeType", "Unknown")
    name = node.get("name", "")
    src = node.get("src", "")

    attrs: dict[str, Any] = {}
    children: list[dict[str, Any]] = []
    for k, v in node.items():
        if k in ("id", "nodeType", "name", "src"):
            continue
        if _is_ast_node(v):
            children.append(v)
        elif isinstance(v, list):
            for item in v:
                if _is_ast_node(item):
                    children.append(item)
        elif not isinstance(v, dict):
            attrs[k] = v

    nodes.append(
        GraphNode(
            id=node_id,
            label=name or node_type,
            node_type="ast",
            attributes={"src": src, "nodeType": node_type, **attrs},
        )
    )

    if parent_id is not None:
        edges.append(GraphEdge(source=parent_id, target=node_id, edge_type="child"))

    for child in children:
        _flatten_ast(child, node_id, nodes, edges, seen_ids)

    return node_id


def extract_ast_and_raw(
    contract_id: str,
    file_path: str,
    *,
    pragma: str | None = None,
    timeout: int = 60,
) -> tuple[ContractGraph, dict[str, Any]]:
    cmd_prefix, target_arg = resolve_solc_cmd(file_path, pragma)
    cmd = [*cmd_prefix, "--ast-compact-json", target_arg]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        raw = proc.stdout or ""
        start = raw.find("{")
        if start < 0:
            log.debug("No JSON in solc AST output for %s.", file_path)
            return ContractGraph(contract_id=contract_id), {}

        ast_data = json.loads(raw[start:])
    except FileNotFoundError:
        log.warning("solc not found; AST extraction skipped for %s.", contract_id)
        return ContractGraph(contract_id=contract_id), {}
    except subprocess.TimeoutExpired:
        log.warning("solc AST timeout for %s.", contract_id)
        return ContractGraph(contract_id=contract_id), {}
    except Exception as exc:
        log.debug("AST extraction failed for %s: %s", contract_id, exc)
        return ContractGraph(contract_id=contract_id), {}

    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []
    seen_ids: set[int] = set()

    sources = ast_data.get("sources", {})
    if sources:
        for src_info in sources.values():
            ast_node = src_info.get("ast", src_info)
            _flatten_ast(ast_node, None, nodes, edges, seen_ids)
    else:
        _flatten_ast(ast_data, None, nodes, edges, seen_ids)

    graph = ContractGraph(
        contract_id=contract_id,
        nodes=nodes,
        edges=edges,
        metadata={
            "source": "solc-ast",
            "file_path": file_path,
            "node_count": len(nodes),
            "edge_count": len(edges),
        },
    )
    log.info("AST: %s -> %d nodes, %d edges.", contract_id, len(nodes), len(edges))
    return graph, ast_data


def extract_ast_graph(
    contract_id: str,
    file_path: str,
    *,
    pragma: str | None = None,
    timeout: int = 60,
) -> ContractGraph:
    graph, _ = extract_ast_and_raw(contract_id, file_path, pragma=pragma, timeout=timeout)
    return graph


def extract_ast_from_source(
    contract_id: str,
    source_code: str,
    *,
    pragma_version: str = "0.8.0",
) -> ContractGraph:
    with tempfile.NamedTemporaryFile(
        suffix=".sol", mode="w", encoding="utf-8", delete=False
    ) as tmp:
        tmp.write(source_code)
        tmp_path = tmp.name
    try:
        return extract_ast_graph(contract_id, tmp_path)
    finally:
        Path(tmp_path).unlink(missing_ok=True)
