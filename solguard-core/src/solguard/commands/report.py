"""Renders per-contract status, graphs and model output into JSON and Markdown."""

from __future__ import annotations

from pathlib import Path

from .common import console


def _audit_single_contract(
    contract: Path,
    tool_list: list[str],
    out_dir: Path,
    no_graphs: bool,
    verbose_panel: bool = True,
) -> dict:
    import hashlib
    import json
    import time

    from rich.panel import Panel
    from rich.table import Table

    from solguard.analysis.runner import AnalysisRunner
    from solguard.datasets.sanitize import extract_pragma_version
    from solguard.schemas import ContractMetadata
    from solguard.structural.graph_io import save_graph_bundle

    source = contract.read_text(encoding="utf-8", errors="replace")
    pragma = extract_pragma_version(source) or "0.8.20"
    file_hash = hashlib.sha256(source.encode("utf-8")).hexdigest()[:12]
    loc = len(source.splitlines())
    cid = f"scan/{contract.stem}"
    out_dir.mkdir(parents=True, exist_ok=True)

    if verbose_panel:
        console.print(
            Panel(
                f"[bold cyan]SolGuard Autonomous Security Audit[/bold cyan]\n"
                f"[bold]Target:[/bold] {contract.resolve()}\n"
                f"[bold]Pragma:[/bold] {pragma}  |  [bold]Lines of Code:[/bold] {loc}  |  [bold]Hash:[/bold] {file_hash}\n"
                f"[bold]Artifacts Output:[/bold] {out_dir}",
                title="SolGuard Product Pipeline",
                border_style="cyan",
            )
        )

    record = ContractMetadata(
        contract_id=cid,
        file_path=str(contract.resolve()),
        dataset_source="developer_scan",
        compiler_version=pragma,
        label=-1,
    )

    console.print(
        f"[bold yellow]Running static analyzers ({contract.name}):[/bold yellow] {', '.join(tool_list)} ..."
    )
    runner = AnalysisRunner(tools=tool_list)
    results = runner.run([record], output_dir=out_dir)

    for row in results:
        if not row.success:
            console.print(f"{row.analyzer.value} failed: {row.error_message}", markup=False)
    all_findings = []
    for r in results:
        for f in r.findings:
            all_findings.append((r.analyzer.value, f))

    severity_counts = {"High": 0, "Medium": 0, "Low": 0, "Informational": 0, "Optimization": 0}

    def _val(x):
        return x.value if hasattr(x, "value") else str(x)

    for _, f in all_findings:
        s = _val(f.severity)
        if s in severity_counts:
            severity_counts[s] += 1

    findings_table = Table(title=f"Security Findings: {contract.name}")
    findings_table.add_column("Severity", justify="center")
    findings_table.add_column("Analyzer", style="magenta")
    findings_table.add_column("SWC ID", style="cyan")
    findings_table.add_column("Line", justify="right")
    findings_table.add_column("Title / Description", style="white")

    severity_styles = {
        "High": "[bold red]High[/bold red]",
        "Medium": "[bold yellow]Medium[/bold yellow]",
        "Low": "[bold cyan]Low[/bold cyan]",
        "Informational": "[dim]Info[/dim]",
        "Optimization": "[green]Opt[/green]",
    }
    order = {"High": 0, "Medium": 1, "Low": 2, "Informational": 3, "Optimization": 4}
    all_findings.sort(key=lambda x: (order.get(_val(x[1].severity), 99), x[1].line_start))

    for tool_name, f in all_findings:
        sev_str = _val(f.severity)
        sev_badge = severity_styles.get(sev_str, sev_str)
        line_str = str(f.line_start) if f.line_start > 0 else "-"
        swc_str = f.swc_id or "-"
        findings_table.add_row(sev_badge, tool_name.capitalize(), swc_str, line_str, f.title)

    if all_findings:
        console.print(findings_table)
    else:
        console.print(f"[bold green]No findings returned in {contract.name}.[/bold green]")

    graph_stats = {}
    unified_cpg = None
    if not no_graphs:
        console.print(
            f"\n[bold yellow]Extracting Structural Code Property Graphs ({contract.name})...[/bold yellow]"
        )
        graphs_dir = out_dir / "graphs"
        graphs_dir.mkdir(parents=True, exist_ok=True)
        try:
            from solguard.structural import extract_structure
            from solguard.unified import build_views
            from solguard.unified.build import write as write_unified

            graphs = extract_structure(cid, str(contract.resolve()), pragma=pragma)
            ast_g, cfg_g, dfg_g = graphs.ast, graphs.cfg, graphs.dfg
            save_graph_bundle(cid, ast_g, cfg_g, dfg_g, graphs_dir)
            unified_cpg = build_views(graphs, ("ast_cfg_dfg",))["ast_cfg_dfg"]
            slug = cid.replace("/", "_")
            write_unified(graphs_dir / f"{slug}_unified_ast_cfg_dfg.json", unified_cpg)

            graph_stats = {
                "AST": (len(ast_g.nodes), len(ast_g.edges)),
                "CFG": (len(cfg_g.nodes), len(cfg_g.edges)),
                "DFG": (len(dfg_g.nodes), len(dfg_g.edges)),
                "UnifiedCPG": (unified_cpg["num_nodes"], len(unified_cpg["edge_index"][0])),
            }

            g_table = Table(title=f"Structural Code Representations: {contract.name}")
            g_table.add_column("Graph Type", style="cyan")
            g_table.add_column("Nodes", justify="right", style="green")
            g_table.add_column("Edges / Relations", justify="right", style="magenta")
            g_table.add_column("Export Formats", style="yellow")

            g_table.add_row(
                "Abstract Syntax Tree (AST)",
                str(len(ast_g.nodes)),
                str(len(ast_g.edges)),
                "NetworkX JSON, PyG JSON",
            )
            g_table.add_row(
                "Control Flow Graph (CFG)",
                str(len(cfg_g.nodes)),
                str(len(cfg_g.edges)),
                "NetworkX JSON, PyG JSON",
            )
            g_table.add_row(
                "Data Flow Graph (DFG)",
                str(len(dfg_g.nodes)),
                str(len(dfg_g.edges)),
                "NetworkX JSON, PyG JSON",
            )
            g_table.add_row(
                "Unified CPG (AST+CFG+DFG)",
                str(unified_cpg["num_nodes"]),
                str(len(unified_cpg["edge_index"][0])),
                "Unified JSON",
            )
            console.print(g_table)
        except Exception as exc:
            console.print(
                f"[red]Failed extracting structural graphs for {contract.name}: {exc}[/red]"
            )

    from solguard.detection.pipeline import DEFAULT_CHECKPOINT_PATH, filter_findings, load_detector

    has_detector = load_detector(DEFAULT_CHECKPOINT_PATH) is not None
    scored_findings = filter_findings(
        contract, all_findings, unified_cpg, checkpoint_path=DEFAULT_CHECKPOINT_PATH
    )
    confirmed_cnt = sum(
        1
        for item in scored_findings
        if item["probability"] is not None and item["is_true_positive"]
    )
    has_detector = (
        any(item["probability"] is not None for item in scored_findings)
        if scored_findings
        else has_detector
    )
    filtered_cnt = len(scored_findings) - confirmed_cnt if has_detector else 0

    if has_detector and scored_findings:
        p2_table = Table(
            title=f"Phase 2 AI False-Positive Filter ({contract.name}): {confirmed_cnt} Confirmed / {filtered_cnt} Pruned"
        )
        p2_table.add_column("AI Verdict", justify="center")
        p2_table.add_column("Prob", justify="right", style="cyan")
        p2_table.add_column("SWC ID", style="magenta")
        p2_table.add_column("Line", justify="right")
        p2_table.add_column("Title", style="white")
        for item in scored_findings:
            f = item["finding"]
            if not f.swc_id:
                continue
            verdict = (
                "[bold red]MODEL POSITIVE[/bold red]"
                if item["is_true_positive"]
                else "[dim]MODEL NEGATIVE[/dim]"
            )
            prob_str = f"{item['probability']:.3f}" if item["probability"] is not None else "-"
            p2_table.add_row(verdict, prob_str, f.swc_id, str(f.line_start or "-"), f.title)
        console.print(p2_table)

    report_md_lines = [
        "# SolGuard Security Audit & Structural Graph Report",
        "",
        f"- **Contract**: `{contract.name}`",
        f"- **Path**: `{contract.resolve()}`",
        f"- **Pragma**: `{pragma}`",
        f"- **Lines of Code**: `{loc}`",
        f"- **Source Hash (SHA-256)**: `{file_hash}`",
        f"- **Failed tools**: {[r.analyzer.value for r in results if not r.success]}",
        f"- **Analyzers Executed**: {', '.join(tool_list)}",
        f"- **Phase 2 AI Filter**: {'Enabled' if has_detector else 'Not trained yet'} ({confirmed_cnt} confirmed, {filtered_cnt} pruned)",
        f"- **Timestamp**: `{time.strftime('%Y-%m-%d %H:%M:%S')}`",
        "",
        "---",
        "",
        "## 1. Vulnerability Findings Summary",
        "",
        "| Severity | Analyzer | SWC ID | Line | AI Verdict | Title |",
        "|---|---|---|---|---|---|",
    ]
    for item in scored_findings:
        tool_name = item["tool"]
        f = item["finding"]
        l_str = str(f.line_start) if f.line_start > 0 else "-"
        s_str = f.swc_id or "-"
        if not has_detector:
            v_str = "-"
        elif item["is_true_positive"]:
            v_str = f"Model positive ({item['probability']:.2f})"
        else:
            v_str = (
                f"Filtered FP ({item['probability']:.2f})"
                if item["probability"] is not None
                else "Filtered Lint"
            )
        report_md_lines.append(
            f"| **{_val(f.severity)}** | {tool_name.capitalize()} | {s_str} | {l_str} | {v_str} | {f.title} |"
        )

    if not all_findings:
        report_md_lines.append("| - | - | - | - | - | No findings returned |")

    report_md_lines += [
        "",
        "---",
        "",
        "## 2. Structural Code Representations (Phase 2 GNN Ready)",
        "",
        "The contract source code was parsed into multi-relational structural graphs:",
        f"- **Abstract Syntax Tree (AST)**: {graph_stats.get('AST', (0, 0))[0]} nodes, {graph_stats.get('AST', (0, 0))[1]} edges",
        f"- **Control Flow Graph (CFG)**: {graph_stats.get('CFG', (0, 0))[0]} nodes, {graph_stats.get('CFG', (0, 0))[1]} edges",
        f"- **Data Flow Graph (DFG)**: {graph_stats.get('DFG', (0, 0))[0]} nodes, {graph_stats.get('DFG', (0, 0))[1]} edges",
        f"- **Unified CPG (AST+CFG+DFG)**: {graph_stats.get('UnifiedCPG', (0, 0))[0]} nodes, {graph_stats.get('UnifiedCPG', (0, 0))[1]} edges",
        "",
        f"Graph bundles exported to: `{out_dir / 'graphs'}` in NetworkX, PyTorch Geometric, and Unified CPG formats.",
    ]

    report_path = out_dir / "audit_report.md"
    report_path.write_text("\n".join(report_md_lines), encoding="utf-8")

    report_json = {
        "contract": contract.name,
        "path": str(contract.resolve()),
        "pragma": pragma,
        "loc": loc,
        "file_hash": file_hash,
        "tools": tool_list,
        "analysis_status": {
            r.analyzer.value: dict(success=r.success, error=r.error_message) for r in results
        },
        "ai_filter_enabled": has_detector,
        "confirmed_findings_count": confirmed_cnt,
        "filtered_fp_count": filtered_cnt,
        "findings": [
            {
                "tool": item["tool"],
                "severity": _val(item["finding"].severity),
                "swc_id": item["finding"].swc_id,
                "title": item["finding"].title,
                "line_start": item["finding"].line_start,
                "line_end": item["finding"].line_end,
                "confidence": _val(item["finding"].confidence),
                "ai_probability": item["probability"],
                "ai_confirmed": item["is_true_positive"]
                if item["probability"] is not None
                else None,
            }
            for item in scored_findings
        ],
        "structural_graphs": {k: {"nodes": v[0], "edges": v[1]} for k, v in graph_stats.items()},
    }
    (out_dir / "audit_report.json").write_text(json.dumps(report_json, indent=2), encoding="utf-8")

    return {
        "contract": contract.name,
        "path": str(contract.resolve()),
        "pragma": pragma,
        "loc": loc,
        "file_hash": file_hash,
        "findings_count": len(all_findings),
        "confirmed_findings_count": confirmed_cnt,
        "severity_counts": severity_counts,
        "graph_stats": graph_stats,
        "out_dir": str(out_dir),
    }
