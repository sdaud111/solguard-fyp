"""Combines compatible source spans across graph views and writes indexed graph collections."""

import argparse
import json
import re
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parent
VIEWS = ("ast", "cfg", "dfg")
RELATIONS = (
    "ast.child",
    "cfg.seq",
    "cfg.true",
    "cfg.false",
    "cfg.loop_back",
    "dfg.data_dep",
    "dfg.use",
)
DFG_KINDS = {
    "CALL": "FunctionCall",
    "ASSIGN": "Assignment",
    "DEF": "VariableDeclaration",
    "PARAM": "VariableDeclaration",
    "RETURN": "Return",
    "IF": "IfStatement",
    "ForStatement": "ForStatement",
    "WhileStatement": "WhileStatement",
    "DoWhileStatement": "DoWhileStatement",
}
_CONTAINER_KINDS = {"SourceUnit", "ContractDefinition", "Block"}


def _load_source_bytes(graphs, source_path=None):
    candidates = []
    if source_path is not None:
        candidates.append(Path(source_path))
    meta_path = graphs.get("ast", {}).get("graph", {}).get("file_path")
    if meta_path:
        candidates.append(Path(meta_path))
    for p in candidates:
        try:
            if p.is_file():
                return p.read_bytes()
        except OSError:
            continue
    return None


def _slice_snippet(source_bytes, span, syntax_kind, max_len=160):
    if not source_bytes or not isinstance(span, str) or syntax_kind in _CONTAINER_KINDS:
        return None
    parts = span.split(":")
    if len(parts) != 3:
        return None
    try:
        offset, length, file_idx = int(parts[0]), int(parts[1]), int(parts[2])
    except ValueError:
        return None
    if file_idx != 0 or offset < 0 or length <= 0 or offset + length > len(source_bytes):
        return None
    text = " ".join(
        source_bytes[offset : offset + length].decode("utf-8", errors="replace").split()
    )
    if not text:
        return None
    return text if len(text) <= max_len else text[: max_len - 3] + "..."


def kind(view, node):
    label = node["label"].split(" [", 1)[0].split(":", 1)[0]
    if view == "ast":
        return node.get("nodeType")
    if view == "dfg":
        return DFG_KINDS.get(label)
    if label in {"ENTRY", "EXIT", "JOIN"}:
        return None
    return {"IF": "IfStatement", "RETURN": "Return"}.get(label, label)


def anchor(view, node):
    span = node.get("src", "")
    syntax = kind(view, node)
    if syntax and isinstance(span, str) and re.fullmatch(r"\d+:[1-9]\d*:\d+", span):
        return span, syntax
    return None


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(value, f, ensure_ascii=False, separators=(",", ":"))
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    tmp.replace(path)


def read_graph(path, view):
    g = json.loads(path.read_text(encoding="utf-8-sig"))
    ids = set()
    for n in g["nodes"]:
        if n["id"] in ids or n.get("node_type") != view:
            raise ValueError(f"{path}: duplicate ID or unexpected node type at {n}")
        ids.add(n["id"])
    for e in g["links"]:
        if e["source"] not in ids or e["target"] not in ids:
            raise ValueError(f"{path}: edge has missing endpoint: {e}")
        if f"{view}.{e['edge_type']}" not in RELATIONS:
            raise ValueError(
                f"{path}: unknown edge type {e['edge_type']}; append it to RELATIONS first"
            )
    return g


def combine(contract, views, graphs, source_bytes=None):
    if source_bytes is None:
        source_bytes = _load_source_bytes(graphs)

    counts = defaultdict(Counter)
    for view in views:
        for n in graphs[view]["nodes"]:
            key = anchor(view, n)
            if key:
                counts[key][view] += 1

    nodes, memberships, texts, snippets = [], [], [], []
    anchors, indices = {}, {}
    for view in views:
        for n in graphs[view]["nodes"]:
            key = anchor(view, n)
            unique = key is not None and max(counts[key].values()) == 1
            idx = anchors.get(key) if unique else None
            if idx is None:
                idx = len(nodes)
                nodes.append({})
                memberships.append([0, 0, 0])
                texts.append([])
                snippets.append(None)
                if unique:
                    anchors[key] = idx
            indices[view, n["id"]] = idx
            nodes[idx][view] = n
            memberships[idx][VIEWS.index(view)] = 1
            label = n["label"].split(" [", 1)[0]
            k = kind(view, n)
            fields = [view, k, label, n.get("operator"), n.get("memberName")]
            texts[idx].append(" ".join(str(x) for x in fields if x is not None))
            if snippets[idx] is None:
                snippets[idx] = _slice_snippet(source_bytes, n.get("src"), k)

    node_text = [(" | ".join(t) + (f" :: {s}" if s else "")) for t, s in zip(texts, snippets)]

    sources, targets, types = [], [], []
    for view in views:
        for e in graphs[view]["links"]:
            sources.append(indices[view, e["source"]])
            targets.append(indices[view, e["target"]])
            types.append(RELATIONS.index(f"{view}.{e['edge_type']}"))
    return dict(
        schema_version=1,
        contract_id=contract,
        views=views,
        num_nodes=len(nodes),
        node_features=memberships,
        node_text=node_text,
        nodes=nodes,
        edge_index=[sources, targets],
        edge_type=types,
        relation_names=RELATIONS,
    )


def build(source, out):
    bundles = defaultdict(dict)
    for view in VIEWS:
        suffix = f"_{view}_nx.json"
        for path in sorted(source.rglob("*" + suffix)):
            rel = path.relative_to(source)
            contract = (rel.parent / rel.name[: -len(suffix)]).as_posix()
            bundles[contract][view] = path
    if not bundles:
        raise ValueError(f"No *_ast_nx.json, *_cfg_nx.json or *_dfg_nx.json in {source}")
    for contract, paths in bundles.items():
        missing = set(VIEWS) - paths.keys()
        if missing:
            raise ValueError(f"{contract}: missing {', '.join(sorted(missing))} export")

    index = {}
    for contract, paths in sorted(bundles.items()):
        graphs = {view: read_graph(paths[view], view) for view in VIEWS}
        source_bytes = _load_source_bytes(graphs)
        index[contract] = {}
        for size in (1, 2, 3):
            for views in combinations(VIEWS, size):
                name = "_".join(views)
                path = Path(name) / (contract + ".json")
                write(out / path, combine(contract, views, graphs, source_bytes=source_bytes))
                index[contract][name] = path.as_posix()
    write(out / "manifest.json", index)
    return index


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        build(args.input, args.output)
    except (ValueError, KeyError, OSError) as error:
        parser.exit(1, f"Build failed: {error}\n")
