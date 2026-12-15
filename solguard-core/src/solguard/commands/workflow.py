"""Exposes the phase one workflow, single-stage commands and baseline reports."""

from __future__ import annotations

from pathlib import Path

import click

from .common import _configure_logging, console


@click.command(help="Run the full Phase 1 pipeline (ingest -> analyse -> metrics -> graphs).")
@click.option(
    "--data-dir",
    "-d",
    type=click.Path(path_type=Path),
    default=Path("data"),
    show_default=True,
    help="Root data directory.",
)
@click.option(
    "--artifacts-dir",
    "-a",
    type=click.Path(path_type=Path),
    default=Path("artifacts"),
    show_default=True,
    help="Root artifacts directory.",
)
@click.option(
    "--run-name",
    "-r",
    default="run_001",
    show_default=True,
    help="Name for this pipeline run.",
)
@click.option(
    "--tools",
    default="slither,aderyn,solc",
    show_default=True,
    help="Comma-separated list of tools to run.",
)
@click.option(
    "--slither-timeout",
    default=120,
    show_default=True,
    help="Slither per-contract timeout (seconds).",
)
@click.option(
    "--mythril-timeout",
    default=180,
    show_default=True,
    help="Mythril per-contract timeout (seconds).",
)
@click.option(
    "--wild-limit",
    default=100,
    show_default=True,
    help="Max SmartBugs Wild contracts to ingest.",
)
@click.option(
    "--no-graphs",
    is_flag=True,
    default=False,
    help="Skip structural graph extraction (faster).",
)
@click.option("--verbose", "-v", is_flag=True, default=False, help="Enable debug logging.")
def phase1(
    data_dir: Path,
    artifacts_dir: Path,
    run_name: str,
    tools: str,
    slither_timeout: int,
    mythril_timeout: int,
    wild_limit: int,
    no_graphs: bool,
    verbose: bool,
) -> None:
    _configure_logging(verbose)
    from solguard.pipeline.phase1 import Phase1Pipeline

    tool_list = [t.strip() for t in tools.split(",") if t.strip()]

    pipeline = Phase1Pipeline(
        data_dir=data_dir,
        artifacts_dir=artifacts_dir,
        tools=tool_list,
        run_name=run_name,
        slither_timeout=slither_timeout,
        mythril_timeout=mythril_timeout,
        extract_graphs=not no_graphs,
        wild_limit=wild_limit,
    )
    pipeline.run()


@click.command(help="Analyse a single Solidity contract with the selected tools.")
@click.argument("contract", type=click.Path(exists=True, path_type=Path))
@click.option(
    "--tools",
    default="slither,aderyn,solc",
    show_default=True,
    help="Comma-separated list of tools.",
)
@click.option("--output", "-o", type=click.Path(path_type=Path), default=None)
@click.option("--verbose", "-v", is_flag=True, default=False)
def analyze(contract: Path, tools: str, output: Path | None, verbose: bool) -> None:
    _configure_logging(verbose)
    from solguard.analysis.runner import AnalysisRunner
    from solguard.datasets.sanitize import extract_pragma_version
    from solguard.schemas import ContractMetadata

    source = contract.read_text(encoding="utf-8", errors="replace")
    pragma = extract_pragma_version(source)

    record = ContractMetadata(
        contract_id=f"cli/{contract.stem}",
        file_path=str(contract.resolve()),
        dataset_source="cli",
        compiler_version=pragma,
        label=-1,
    )

    tool_list = [t.strip() for t in tools.split(",") if t.strip()]
    runner = AnalysisRunner(tools=tool_list)

    out_dir = output or Path("artifacts/runs/cli")
    results = runner.run([record], output_dir=out_dir)

    for r in results:
        if not r.success:
            console.print(f"{r.analyzer.value} failed: {r.error_message}", markup=False)
            continue
        console.print(f"\n[bold]{r.analyzer.value}[/bold] -> {len(r.findings)} findings")
        for f in r.findings:
            console.print(f"  [{f.severity}] {f.swc_id or '?'} line {f.line_start}: {f.title}")


@click.command(help="Compute precision/recall/F1/FPR metrics from saved results.")
@click.option(
    "--results",
    type=click.Path(exists=True, path_type=Path),
    required=True,
    help="Path to analysis_results.ndjson.",
)
@click.option(
    "--ground-truth",
    type=click.Path(exists=True, path_type=Path),
    required=True,
    help="Path to ground_truth.json.",
)
@click.option("--output", "-o", type=click.Path(path_type=Path), default=None)
@click.option("--verbose", "-v", is_flag=True, default=False)
def metrics(results: Path, ground_truth: Path, output: Path | None, verbose: bool) -> None:
    _configure_logging(verbose)
    from solguard.analysis.runner import AnalysisRunner
    from solguard.datasets.ground_truth import GroundTruthStore
    from solguard.metrics.scorer import BaselineScorer, render_report

    store = GroundTruthStore(ground_truth)
    all_results = AnalysisRunner.load_results(results)
    gt_map = {r.contract_id: r for r in store.all()}

    scorer = BaselineScorer(gt_map)
    report = scorer.score(all_results)
    md = render_report(report)
    console.print(md)

    if output:
        output.write_text(md, encoding="utf-8")
        console.print(f"Saved -> {output}")


@click.command(help="Extract AST / CFG / DFG graphs from a single Solidity contract.")
@click.argument("contract", type=click.Path(exists=True, path_type=Path))
@click.option(
    "--output", "-o", type=click.Path(path_type=Path), default=Path("artifacts/graphs/cli")
)
@click.option("--verbose", "-v", is_flag=True, default=False)
def graphs(contract: Path, output: Path, verbose: bool) -> None:
    _configure_logging(verbose)
    from solguard.structural import extract_structure, save_graph_bundle

    cid = f"cli/{contract.stem}"
    try:
        result = extract_structure(cid, str(contract.resolve()))
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    ast_g, cfg_g, dfg_g = result.ast, result.cfg, result.dfg
    save_graph_bundle(cid, ast_g, cfg_g, dfg_g, output)
    console.print(f"Graphs saved to {output}/")
    console.print(f"  AST: {len(ast_g.nodes)} nodes, {len(ast_g.edges)} edges")
    console.print(f"  CFG: {len(cfg_g.nodes)} nodes, {len(cfg_g.edges)} edges")
    console.print(f"  DFG: {len(dfg_g.nodes)} nodes, {len(dfg_g.edges)} edges")


@click.command(help="Ingest datasets, sanitize pragma/versions, and build ground-truth store.")
@click.option(
    "--datasets",
    default="inline,curated,solidifi",
    show_default=True,
    help="Comma-separated list of datasets (inline, curated, solidifi, wild).",
)
@click.option(
    "--data-dir",
    "-d",
    type=click.Path(path_type=Path),
    default=Path("data"),
    show_default=True,
    help="Root data directory.",
)
@click.option(
    "--output",
    "-o",
    type=click.Path(path_type=Path),
    default=None,
    help="Output ground-truth JSON path (default: data/processed/ground_truth.json).",
)
@click.option(
    "--limit-per-category",
    default=20,
    show_default=True,
    help="Max contracts per category for SolidiFI.",
)
@click.option("--verbose", "-v", is_flag=True, default=False)
def ingest(
    datasets: str,
    data_dir: Path,
    output: Path | None,
    limit_per_category: int,
    verbose: bool,
) -> None:
    _configure_logging(verbose)
    from solguard.datasets.ground_truth import GroundTruthStore
    from solguard.datasets.ingest import (
        ingest_inline_samples,
        ingest_smartbugs_curated,
        ingest_smartbugs_wild,
        ingest_solidifi,
    )
    from solguard.datasets.sanitize import sanitize_contracts

    raw_dir = data_dir / "raw"
    processed_dir = data_dir / "processed"
    raw_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)

    ds_set = {d.strip().lower() for d in datasets.split(",") if d.strip()}
    all_records = []

    if "inline" in ds_set:
        all_records.extend(ingest_inline_samples(raw_dir))
    if "curated" in ds_set:
        all_records.extend(ingest_smartbugs_curated(raw_dir))
    if "solidifi" in ds_set:
        all_records.extend(ingest_solidifi(raw_dir, limit_per_category=limit_per_category))
    if "wild" in ds_set:
        all_records.extend(ingest_smartbugs_wild(raw_dir, max_contracts=50))

    clean_records = sanitize_contracts(all_records)
    gt_path = output or (processed_dir / "ground_truth.json")
    store = GroundTruthStore(gt_path)
    store.add_many(clean_records, overwrite=True)
    store.save()

    console.print("[bold green]Ingestion complete![/bold green]")
    console.print(f"Total contracts: {len(store)}")
    console.print(f"Ground truth saved -> {gt_path}")
