"""Prepares candidate sets and batches unified graphs."""

from __future__ import annotations

from pathlib import Path

import click

from .common import console


@click.command(
    "expand-corpus",
    help="Expand ground_truth.json (SolidiFI 350 + SmartBugs + Web3Bugs) and build TP/FP candidate splits.",
)
@click.option(
    "--data-dir", "-d", type=click.Path(path_type=Path), default=Path("data"), show_default=True
)
@click.option(
    "--results",
    "-r",
    type=click.Path(path_type=Path),
    default=Path("artifacts/runs/ablation_study/analysis_results.ndjson"),
    show_default=True,
)
@click.option("--web3bugs-limit", default=360, show_default=True)
def expand_corpus(data_dir: Path, results: Path, web3bugs_limit: int) -> None:
    from rich.table import Table

    from solguard.datasets.candidates import build_candidates_from_results, save_candidates
    from solguard.datasets.ground_truth import GroundTruthStore
    from solguard.datasets.ingest import ingest_all
    from solguard.datasets.sanitize import sanitize_contracts

    raw_dir = data_dir / "raw"
    gt_json = data_dir / "processed" / "ground_truth.json"
    gt_db = data_dir / "processed" / "ground_truth.db"

    records = ingest_all(
        raw_dir,
        include_wild=False,
        include_solidifi=True,
        solidifi_limit=None,
        include_smartbugs=True,
        include_inline=True,
        include_web3bugs=True,
        web3bugs_limit=web3bugs_limit,
    )
    records = sanitize_contracts(records, activate_compiler=False)

    store = GroundTruthStore(gt_json, gt_db)
    store.add_many(records, overwrite=True)
    store.save()
    summary = store.summary()

    t = Table(title="Expanded Ground Truth Corpus")
    t.add_column("Metric", style="cyan")
    t.add_column("Value", style="green")
    t.add_row("Total Contracts", str(summary.total_contracts))
    t.add_row("Vulnerable (label=1)", str(summary.vulnerable))
    t.add_row("Safe (label=0)", str(summary.safe))
    t.add_row("With Line Annotations", str(sum(1 for r in store.all() if r.vuln_lines)))
    t.add_row("Datasets", ", ".join(f"{k}: {v}" for k, v in sorted(summary.datasets.items())))
    console.print(t)

    if results.exists():
        cands, stats = build_candidates_from_results(store.all(), results)
        save_candidates(
            cands,
            stats,
            data_dir / "processed" / "candidates.jsonl",
            data_dir / "splits" / "splits.json",
        )
        console.print(
            f"[bold green]Candidates built:[/bold green] {stats['total_candidates']} "
            f"(TP={stats['total_tp']}, FP={stats['total_fp']}) across {stats['unique_contracts']} contracts."
        )


@click.command(
    "build-unified",
    help="Batch-extract all 7 unified CPG variants (`ast`..`ast_cfg_dfg`) for the corpus.",
)
@click.option(
    "--data-dir", "-d", type=click.Path(path_type=Path), default=Path("data"), show_default=True
)
@click.option(
    "--unified-dir",
    "-u",
    type=click.Path(path_type=Path),
    default=Path("artifacts/unified"),
    show_default=True,
)
@click.option("--no-resume", is_flag=True, default=False)
def build_unified_cmd(data_dir: Path, unified_dir: Path, no_resume: bool) -> None:
    from solguard.datasets.ground_truth import GroundTruthStore
    from solguard.unified import batch_build_unified_corpus

    store = GroundTruthStore(data_dir / "processed" / "ground_truth.json")
    summary = batch_build_unified_corpus(store.all(), unified_dir, resume=not no_resume)
    console.print(f"[bold green]Unified CPG batch complete:[/bold green] {summary}")
