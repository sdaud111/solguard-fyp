"""Presents the existing single-file and project reporting commands."""

from __future__ import annotations

from pathlib import Path

import click

from .common import _configure_logging, console
from .report import _audit_single_contract


@click.command(
    help="End-to-end product audit: scan a single Solidity file or recursively audit an entire smart contract project directory."
)
@click.argument("contract", type=click.Path(exists=True, path_type=Path))
@click.option(
    "--tools",
    default="slither,aderyn,solc",
    show_default=True,
    help="Comma-separated list of analyzers (slither, aderyn, solc, mythril).",
)
@click.option(
    "--include-mythril",
    is_flag=True,
    default=False,
    help="Include Mythril symbolic execution (takes ~20-30s per contract).",
)
@click.option(
    "--output-dir",
    "-o",
    type=click.Path(path_type=Path),
    default=None,
    help="Directory to save audit report and extracted structural graphs.",
)
@click.option(
    "--no-graphs",
    is_flag=True,
    default=False,
    help="Skip structural Code Property Graph (AST/CFG/DFG) extraction.",
)
@click.option("--verbose", "-v", is_flag=True, default=False)
def scan(
    contract: Path,
    tools: str,
    include_mythril: bool,
    output_dir: Path | None,
    no_graphs: bool,
    verbose: bool,
) -> None:
    _configure_logging(verbose)
    import json
    import time

    from rich.panel import Panel
    from rich.table import Table

    tool_list = [t.strip().lower() for t in tools.split(",") if t.strip()]
    if include_mythril and "mythril" not in tool_list:
        tool_list.append("mythril")

    if contract.is_dir():
        ignore_parts = {
            ".git",
            "node_modules",
            "artifacts",
            "build",
            "cache",
            "out",
            ".venv",
            "__pycache__",
        }
        target_files = [
            p
            for p in sorted(contract.rglob("*.sol"))
            if not any(ign in p.parts for ign in ignore_parts)
        ]

        if not target_files:
            console.print(
                f"[bold red]No Solidity (.sol) contracts found in directory: {contract.resolve()}[/bold red]"
            )
            return

        base_out = output_dir or Path("artifacts/reports") / contract.name
        base_out.mkdir(parents=True, exist_ok=True)

        console.print(
            Panel(
                f"[bold cyan]SolGuard Multi-Contract Project Audit[/bold cyan]\n"
                f"[bold]Project Directory:[/bold] {contract.resolve()}\n"
                f"[bold]Contracts Found:[/bold] {len(target_files)} Solidity files\n"
                f"[bold]Selected Analyzers:[/bold] {', '.join(tool_list)}\n"
                f"[bold]Project Output Directory:[/bold] {base_out}",
                title="SolGuard Production Pipeline",
                border_style="cyan",
            )
        )

        project_results = []
        for sol_file in target_files:
            file_out = base_out / sol_file.relative_to(contract).with_suffix("")
            res = _audit_single_contract(
                sol_file,
                tool_list=tool_list,
                out_dir=file_out,
                no_graphs=no_graphs,
                verbose_panel=False,
            )
            project_results.append(res)

        summary_table = Table(title="Project Security Audit Summary (All Contracts)")
        summary_table.add_column("Contract", style="white")
        summary_table.add_column("Pragma", style="cyan")
        summary_table.add_column("LOC", justify="right")
        summary_table.add_column("High", justify="right", style="bold red")
        summary_table.add_column("Medium", justify="right", style="bold yellow")
        summary_table.add_column("Low", justify="right", style="bold cyan")
        summary_table.add_column("Total Findings", justify="right", style="magenta")
        summary_table.add_column("AST Nodes", justify="right", style="green")
        summary_table.add_column("CFG Blocks", justify="right", style="green")

        total_loc = 0
        total_high = 0
        total_med = 0
        total_low = 0
        total_findings = 0

        for r in project_results:
            sc = r["severity_counts"]
            high_c = sc.get("High", 0)
            med_c = sc.get("Medium", 0)
            low_c = sc.get("Low", 0)
            tot = r["findings_count"]
            ast_n = str(r["graph_stats"].get("AST", (0, 0))[0])
            cfg_n = str(r["graph_stats"].get("CFG", (0, 0))[0])

            total_loc += r["loc"]
            total_high += high_c
            total_med += med_c
            total_low += low_c
            total_findings += tot

            summary_table.add_row(
                r["contract"],
                r["pragma"],
                str(r["loc"]),
                str(high_c),
                str(med_c),
                str(low_c),
                str(tot),
                ast_n,
                cfg_n,
            )

        console.print("\n")
        console.print(summary_table)

        summary_json = {
            "project_dir": str(contract.resolve()),
            "contracts_audited": len(project_results),
            "total_loc": total_loc,
            "total_findings": total_findings,
            "severity_totals": {
                "High": total_high,
                "Medium": total_med,
                "Low": total_low,
            },
            "contracts": project_results,
        }
        (base_out / "project_audit_summary.json").write_text(
            json.dumps(summary_json, indent=2), encoding="utf-8"
        )

        summary_md = [
            "# SolGuard Project Security Audit Summary",
            "",
            f"- **Project Root**: `{contract.resolve()}`",
            f"- **Contracts Audited**: {len(project_results)}",
            f"- **Total Lines of Code**: {total_loc}",
            f"- **Total Security Warnings**: {total_findings}",
            f"- **Analyzers**: {', '.join(tool_list)}",
            f"- **Timestamp**: `{time.strftime('%Y-%m-%d %H:%M:%S')}`",
            "",
            "| Contract | Pragma | LOC | High | Medium | Low | Total Findings |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in project_results:
            sc = r["severity_counts"]
            summary_md.append(
                f"| `{r['contract']}` | `{r['pragma']}` | {r['loc']} | **{sc.get('High', 0)}** | {sc.get('Medium', 0)} | {sc.get('Low', 0)} | {r['findings_count']} |"
            )
        (base_out / "project_audit_summary.md").write_text("\n".join(summary_md), encoding="utf-8")

        console.print("\n[bold green]Project audit complete![/bold green]")
        console.print(
            f"  Project Markdown Summary -> [cyan]{base_out / 'project_audit_summary.md'}[/cyan]"
        )
        console.print(
            f"  Project JSON Summary     -> [cyan]{base_out / 'project_audit_summary.json'}[/cyan]"
        )
        console.print(
            f"  Individual Reports       -> [cyan]{base_out}/<contract>/audit_report.md[/cyan]"
        )

    else:
        out_dir = output_dir or Path("artifacts/reports") / contract.stem
        res = _audit_single_contract(
            contract,
            tool_list=tool_list,
            out_dir=out_dir,
            no_graphs=no_graphs,
            verbose_panel=True,
        )
        console.print(f"\n[bold green]Audit complete for {contract.name}![/bold green]")
        console.print(f"  Markdown Report -> [cyan]{out_dir / 'audit_report.md'}[/cyan]")
        console.print(f"  JSON Report     -> [cyan]{out_dir / 'audit_report.json'}[/cyan]")
        if not no_graphs:
            console.print(f"  Graph Bundles   -> [cyan]{out_dir / 'graphs'}[/cyan]")
