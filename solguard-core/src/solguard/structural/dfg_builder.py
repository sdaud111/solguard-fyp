"""Tracks declarations, assignments and uses through function bodies to build data-flow edges."""

from __future__ import annotations

import logging
from typing import Any

from solguard.schemas import ContractGraph, GraphEdge, GraphNode

log = logging.getLogger(__name__)


def _key(identifier: dict[str, Any]) -> Any:
    return identifier.get("referencedDeclaration", identifier.get("name"))


def _reads(expr: Any):
    if isinstance(expr, dict):
        if expr.get("nodeType") == "Identifier":
            yield _key(expr)
        for child in expr.values():
            yield from _reads(child)
    elif isinstance(expr, list):
        for child in expr:
            yield from _reads(child)


def _assignment_targets(lhs: Any) -> list[tuple[Any, str, bool]]:
    if not isinstance(lhs, dict):
        return []
    nt = lhs.get("nodeType")
    if nt == "Identifier":
        name = lhs.get("name")
        return [(_key(lhs), name, False)] if name else []
    if nt == "IndexAccess":
        return [(k, v, True) for k, v, _ in _assignment_targets(lhs.get("baseExpression"))]
    if nt == "MemberAccess":
        return [(k, v, True) for k, v, _ in _assignment_targets(lhs.get("expression"))]
    if nt == "TupleExpression":
        targets: list[tuple[Any, str, bool]] = []
        for comp in lhs.get("components", []):
            if comp:
                targets.extend(_assignment_targets(comp))
        return targets
    return []


def _lhs_index_reads(lhs: Any):
    if not isinstance(lhs, dict):
        return
    nt = lhs.get("nodeType")
    if nt == "IndexAccess":
        yield from _lhs_index_reads(lhs.get("baseExpression"))
        yield from _reads(lhs.get("indexExpression"))
    elif nt == "MemberAccess":
        yield from _lhs_index_reads(lhs.get("expression"))
    elif nt == "TupleExpression":
        for comp in lhs.get("components", []):
            if comp:
                yield from _lhs_index_reads(comp)


def _direct_calls(expr: Any):
    if isinstance(expr, dict):
        if expr.get("nodeType") == "FunctionCall":
            yield expr
            return
        for child in expr.values():
            yield from _direct_calls(child)
    elif isinstance(expr, list):
        for child in expr:
            yield from _direct_calls(child)


def _merge(paths):
    result = {}
    for path in paths:
        if path is not None:
            for key, definitions in path.items():
                result[key] = result.get(key, frozenset()) | definitions
    return result


def build_dfg(contract_id: str, ast_data: dict[str, Any]) -> ContractGraph:
    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []

    def add_node(func_name: str, label: str, src: str, **attrs) -> int:
        nid = len(nodes) + 1
        nodes.append(
            GraphNode(
                id=nid,
                label=label,
                node_type="dfg",
                attributes=dict(func=func_name, src=src, **attrs),
            )
        )
        return nid

    def add_dependencies(keys, env: dict[Any, frozenset[int]], target: int, kind: str) -> None:
        sources = {nid for key in keys for nid in env.get(key, ())}
        for nid in sorted(sources):
            edges.append(GraphEdge(source=nid, target=target, edge_type=kind))

    def emit_calls(func_name: str, expr: Any, env: dict[Any, frozenset[int]]) -> list[int]:
        call_nids: list[int] = []
        for call in _direct_calls(expr):
            call_src = call.get("src", "")
            nid = add_node(func_name, f"CALL [{call_src}]", call_src)
            add_dependencies(_reads(call), env, nid, "use")
            call_nids.append(nid)
        return call_nids

    def function(ast: dict[str, Any], contract_env: dict[Any, frozenset[int]]) -> None:
        name = ast.get("name") or ast.get("kind") or "<anonymous>"

        def node(label: str, src: str, **attrs) -> int:
            return add_node(name, label, src, **attrs)

        def dependencies(expr: Any, env: dict[Any, frozenset[int]], target: int, kind: str) -> None:
            add_dependencies(_reads(expr), env, target, kind)

        def record_write(
            lhs: dict[str, Any],
            rhs: Any,
            op: str,
            write_src: str,
            env: dict[Any, frozenset[int]],
        ) -> None:
            targets = _assignment_targets(lhs)
            if not targets:
                emit_calls(name, rhs, env)
                return

            call_nids = emit_calls(name, rhs, env)
            read_keys = list(_reads(rhs)) + list(_lhs_index_reads(lhs))
            if op != "=":
                read_keys.extend(_reads(lhs))

            for target_key, var, is_partial in targets:
                nid = node(f"ASSIGN:{var}", write_src, var=var)
                add_dependencies(read_keys, env, nid, "data_dep")
                for cnid in call_nids:
                    edges.append(GraphEdge(source=cnid, target=nid, edge_type="data_dep"))
                if is_partial:
                    env[target_key] = env.get(target_key, frozenset()) | frozenset([nid])
                else:
                    env[target_key] = frozenset([nid])

        def statement(stmt: dict[str, Any] | None, env: dict[Any, frozenset[int]] | None):
            if not stmt or env is None:
                return env

            kind = stmt.get("nodeType")
            src = stmt.get("src", "")

            if kind == "Block":
                for child in stmt.get("statements", []):
                    env = statement(child, env)
                return env

            if kind == "IfStatement":
                cond = stmt.get("condition")
                if cond:
                    cond_nid = node(f"IF [{src}]", src)
                    dependencies(cond, env, cond_nid, "use")
                    emit_calls(name, cond, env)
                yes = statement(stmt.get("trueBody"), env.copy())
                no = statement(stmt.get("falseBody"), env.copy())
                return None if yes is None and no is None else _merge([yes, no])

            if kind in ("ForStatement", "WhileStatement", "DoWhileStatement"):
                if kind == "ForStatement" and stmt.get("initializationExpression"):
                    env = statement(stmt.get("initializationExpression"), env)
                    if env is None:
                        return None
                cond = stmt.get("condition")
                if cond:
                    cond_nid = node(f"{kind} [{src}]", src)
                    dependencies(cond, env, cond_nid, "use")
                    emit_calls(name, cond, env)
                after = statement(stmt.get("body"), env.copy())
                if after is not None and kind == "ForStatement" and stmt.get("loopExpression"):
                    after = statement(stmt.get("loopExpression"), after)
                return after if kind == "DoWhileStatement" else _merge([env, after])

            if kind == "VariableDeclarationStatement":
                iv = stmt.get("initialValue")
                call_nids = emit_calls(name, iv, env) if iv else []
                updates = {}
                for decl in stmt.get("declarations", []):
                    if decl and decl.get("name"):
                        var = decl["name"]
                        nid = node(f"DEF:{var}", decl.get("src", ""), var=var)
                        dependencies(iv, env, nid, "data_dep")
                        for cnid in call_nids:
                            edges.append(GraphEdge(source=cnid, target=nid, edge_type="data_dep"))
                        updates[decl.get("id", var)] = frozenset([nid])
                env.update(updates)

            elif kind == "Return":
                expr = stmt.get("expression")
                if expr:
                    call_nids = emit_calls(name, expr, env)
                    nid = node(f"RETURN [{src}]", src)
                    dependencies(expr, env, nid, "use")
                    for cnid in call_nids:
                        edges.append(GraphEdge(source=cnid, target=nid, edge_type="use"))
                return None

            elif kind in ("ExpressionStatement", "EmitStatement"):
                expr = stmt.get("eventCall") or stmt.get("expression", {})
                expr_src = expr.get("src", "")
                expr_type = expr.get("nodeType")

                if expr_type == "Assignment":
                    record_write(
                        expr.get("leftHandSide", {}),
                        expr.get("rightHandSide"),
                        expr.get("operator", "="),
                        expr_src,
                        env,
                    )
                elif expr_type == "UnaryOperation" and expr.get("operator") in (
                    "delete",
                    "++",
                    "--",
                ):
                    sub = expr.get("subExpression", {})
                    op = "=" if expr.get("operator") == "delete" else expr.get("operator", "++")
                    record_write(sub, None, op, expr_src, env)
                elif expr_type in ("FunctionCall", "EmitStatement"):
                    nid = node(f"CALL [{expr_src}]", expr_src)
                    dependencies(expr, env, nid, "use")
                else:
                    emit_calls(name, expr, env)

            return env

        env = dict(contract_env)
        for param in (ast.get("parameters") or {}).get("parameters", []):
            var = param.get("name")
            if var:
                nid = node(f"PARAM:{var}", param.get("src", ""), var=var)
                env[param.get("id", var)] = frozenset([nid])

        statement(ast.get("body"), env)

    def walk(ast: dict[str, Any], contract_env: dict[Any, frozenset[int]] | None = None) -> None:
        nt = ast.get("nodeType")
        if nt == "ContractDefinition":
            cname = ast.get("name", "<contract>")
            state_env = dict(contract_env or {})
            for child in ast.get("nodes", []):
                if isinstance(child, dict) and child.get("nodeType") == "VariableDeclaration":
                    var = child.get("name")
                    if var:
                        nid = add_node(
                            cname, f"DEF:{var}", child.get("src", ""), var=var, state_var=True
                        )
                        if child.get("value"):
                            add_dependencies(_reads(child["value"]), state_env, nid, "data_dep")
                        state_env[child.get("id", var)] = frozenset([nid])
            for child in ast.get("nodes", []):
                if isinstance(child, dict):
                    walk(child, state_env)
        elif nt in ("FunctionDefinition", "ModifierDefinition"):
            function(ast, contract_env or {})
        else:
            for child in ast.get("nodes", []):
                if isinstance(child, dict):
                    walk(child, contract_env)

    sources = ast_data.get("sources")
    if sources:
        for info in sources.values():
            walk(info.get("ast", info))
    else:
        walk(ast_data)

    log.info("DFG: %s -> %d nodes, %d edges.", contract_id, len(nodes), len(edges))
    return ContractGraph(
        contract_id=contract_id,
        nodes=nodes,
        edges=edges,
        metadata={
            "source": "dfg",
            "node_count": len(nodes),
            "edge_count": len(edges),
        },
    )
