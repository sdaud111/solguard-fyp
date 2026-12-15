"""Renders a saved SolGuard scan into an optional PDF with analysis, detection and graph pages."""

import argparse
import json
import textwrap
from pathlib import Path


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def summary_lines(report):
    yield "ANALYZERS"
    for name, status in report.get("analysis_status", {}).items():
        yield f"{name} | {'Completed' if status['success'] else 'Failed'}"
        if status.get("error"):
            yield status["error"]
    findings = report.get("findings", [])
    scored = sum(item.get("ai_probability") is not None for item in findings)
    yield ""
    yield "DETECTION"
    yield f"Findings returned: {len(findings)}   |   Findings scored by model: {scored}"
    if not scored:
        yield "No model scores recorded. Check for findings and an available checkpoint."
    for item in findings:
        details = (
            f"{item['tool']} | {item['severity']} | line {item['line_start']} | {item['title']}"
        )
        if item.get("ai_probability") is not None:
            details += f" | model probability {item['ai_probability']:.3f}"
        yield details
    yield ""
    yield "GRAPH EXPORTS"
    for name, counts in report.get("structural_graphs", {}).items():
        yield f"{name} | {counts['nodes']} nodes | {counts['edges']} edges"


def graph_data(path, view):
    data = read_json(path)
    if view != "Unified":
        nodes = {node["id"]: node["label"] for node in data["nodes"]}
        edges = [(edge["source"], edge["target"]) for edge in data["links"]]
        return nodes, edges
    nodes = dict(enumerate(data["node_text"]))
    edges = list(zip(*data["edge_index"], strict=True))
    return nodes, edges


def render(scan_dir, output, max_nodes):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import networkx as nx
    from matplotlib.backends.backend_pdf import PdfPages

    report = read_json(scan_dir / "audit_report.json")
    graph_files = []
    for view, suffix in (
        ("AST", "_ast_nx.json"),
        ("CFG", "_cfg_nx.json"),
        ("DFG", "_dfg_nx.json"),
        ("Unified", "_unified_ast_cfg_dfg.json"),
    ):
        matches = sorted((scan_dir / "graphs").glob(f"*{suffix}"))
        if len(matches) > 1:
            raise ValueError(f"Multiple {view} exports. Use an individual contract scan directory.")
        graph_files.append((view, matches[0] if matches else None))

    lines = []
    for line in summary_lines(report):
        lines.extend(textwrap.wrap(line, 95) or [""])
    with PdfPages(output) as pdf:
        for start in range(0, len(lines), 35):
            fig = plt.figure(figsize=(11.7, 8.3))
            fig.text(0.06, 0.92, f"SolGuard scan  |  {report['contract']}", fontsize=22)
            for index, line in enumerate(lines[start : start + 35]):
                fig.text(0.06, 0.85 - index * 0.022, line, fontsize=10, parse_math=False)
            pdf.savefig(fig)
            plt.close(fig)

        for view, path in graph_files:
            fig, ax = plt.subplots(figsize=(11.7, 8.3))
            fig.suptitle(f"{report['contract']}  |  {view}", fontsize=22, parse_math=False)
            ax.set_axis_off()
            if path is None:
                ax.text(0.5, 0.5, "No graph export found for this view.", ha="center")
            else:
                labels, edges = graph_data(path, view)
                graph = nx.DiGraph()
                graph.add_nodes_from(list(labels)[:max_nodes])
                graph.add_edges_from((a, b) for a, b in edges if a in graph and b in graph)
                ax.set_title(
                    f"Showing {len(graph)} of {len(labels)} nodes and "
                    f"{graph.number_of_edges()} of {len(edges)} saved edges "
                    "(parallel edges combined in the drawing)",
                    fontsize=10,
                )
                if graph:
                    positions = nx.spring_layout(graph, seed=42)
                    nx.draw_networkx(
                        graph,
                        pos=positions,
                        ax=ax,
                        node_size=130,
                        node_color="#bae6fd",
                        edge_color="#64748b",
                        arrowsize=8,
                        labels={node: textwrap.shorten(labels[node], width=24) for node in graph},
                        font_size=6,
                    )
                else:
                    ax.text(0.5, 0.5, "This graph has no nodes.", ha="center")
            pdf.savefig(fig)
            plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scan_dir", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--max-nodes", type=int, default=60)
    args = parser.parse_args()
    if args.max_nodes < 1:
        parser.error("--max-nodes must be at least 1")
    output = args.output or args.scan_dir / "scan_report.pdf"
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_name(output.name + ".tmp")
        try:
            render(args.scan_dir, temporary, args.max_nodes)
            temporary.replace(output)
        finally:
            temporary.unlink(missing_ok=True)
    except (OSError, ValueError, KeyError, ImportError) as exc:
        parser.exit(1, f"PDF export failed: {exc}\n")
    print(f"PDF saved to {output}")


if __name__ == "__main__":
    main()
