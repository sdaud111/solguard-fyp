"""Represents statement order, branch joins, loops and returns in a control-flow graph."""

from __future__ import annotations

import logging
from typing import Any

from solguard.schemas import ContractGraph, GraphEdge, GraphNode

log = logging.getLogger(__name__)


def build_cfg(contract_id: str, ast_data: dict[str, Any]) -> ContractGraph:
    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []

    def node(label, **attrs):
        nid = len(nodes) + 1
        nodes.append(GraphNode(id=nid, label=label, node_type="cfg", attributes=attrs))
        return nid

    def connect(incoming, target):
        for source, kind in incoming:
            edges.append(GraphEdge(source=source, target=target, edge_type=kind))

    def statement(stmt, incoming, exit_id):
        if not stmt or not incoming:
            return incoming

        kind = stmt.get("nodeType", "")
        src = stmt.get("src", "")

        if kind == "Block":
            for child in stmt.get("statements", []):
                incoming = statement(child, incoming, exit_id)
            return incoming

        if kind == "IfStatement":
            condition = node(f"IF [{src}]", src=src)
            connect(incoming, condition)
            join = node("JOIN")

            exits = []
            for field, label in (("trueBody", "true"), ("falseBody", "false")):
                exits.extend(statement(stmt.get(field), [(condition, label)], exit_id))

            connect(exits, join)
            return [(join, "seq")] if exits else []

        if kind in ("ForStatement", "WhileStatement", "DoWhileStatement"):
            header = node(f"{kind} [{src}]", src=src)
            connect(incoming, header)
            tails = statement(stmt.get("body"), [(header, "seq")], exit_id)

            for tail, _ in tails:
                connect([(tail, "loop_back")], header)

            return [(header, "seq")]

        label = kind
        if kind == "ExpressionStatement":
            label = stmt.get("expression", {}).get("nodeType", "Expr")
        elif kind == "Return":
            label = "RETURN"

        current = node(f"{label} [{src}]", src=src)
        connect(incoming, current)

        if kind == "Return":
            connect([(current, "seq")], exit_id)
            return []

        return [(current, "seq")]

    def walk(ast):
        if ast.get("nodeType") in ("FunctionDefinition", "ModifierDefinition"):
            name = ast.get("name") or ast.get("kind") or "<anonymous>"
            entry = node(f"ENTRY:{name}", src=ast.get("src", ""))
            exit_id = node(f"EXIT:{name}")

            tails = statement(ast.get("body"), [(entry, "seq")], exit_id)
            connect(tails, exit_id)
        else:
            for child in ast.get("nodes", []):
                if isinstance(child, dict):
                    walk(child)

    sources = ast_data.get("sources")
    if sources:
        for info in sources.values():
            walk(info.get("ast", info))
    else:
        walk(ast_data)

    log.info("CFG: %s -> %d nodes, %d edges.", contract_id, len(nodes), len(edges))
    return ContractGraph(
        contract_id=contract_id,
        nodes=nodes,
        edges=edges,
        metadata={
            "source": "cfg",
            "node_count": len(nodes),
            "edge_count": len(edges),
        },
    )
