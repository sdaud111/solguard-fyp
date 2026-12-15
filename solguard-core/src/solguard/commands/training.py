"""Presents CPU and graph-model evaluation commands."""

from __future__ import annotations

from pathlib import Path

import click

from .common import console


@click.command(
    "train-detector",
    help="Train Phase 2 detectors across all 7 CPG views + baselines and export best checkpoint.",
)
@click.option(
    "--candidates",
    "-c",
    type=click.Path(exists=True, path_type=Path),
    default=Path("data/processed/candidates.jsonl"),
    show_default=True,
)
@click.option(
    "--unified-dir",
    "-u",
    type=click.Path(exists=True, path_type=Path),
    default=Path("artifacts/unified"),
    show_default=True,
)
@click.option(
    "--output-dir",
    "-o",
    type=click.Path(path_type=Path),
    default=Path("artifacts/runs/phase2_detection"),
    show_default=True,
)
@click.option(
    "--checkpoint",
    "-m",
    type=click.Path(path_type=Path),
    default=Path("artifacts/models/solguard_detector.json"),
    show_default=True,
)
@click.option(
    "--delexicalize",
    is_flag=True,
    default=False,
    help="Mask benchmark function-name hints (anti-lexical-bias evaluation).",
)
def train_detector_cmd(
    candidates: Path, unified_dir: Path, output_dir: Path, checkpoint: Path, delexicalize: bool
) -> None:
    from rich.table import Table

    from solguard.detection.pipeline import train_and_evaluate_ablations

    report = train_and_evaluate_ablations(
        candidates, unified_dir, output_dir, checkpoint, delexicalize=delexicalize
    )

    table = Table(title=f"Phase 2 Detection & Ablation Results (Best: {report['best_experiment']})")
    table.add_column("Experiment", style="white")
    table.add_column("View", style="cyan")
    table.add_column("Precision", justify="right")
    table.add_column("Recall", justify="right")
    table.add_column("F1", justify="right", style="bold green")
    table.add_column("FPR", justify="right", style="yellow")
    table.add_column("FP Pruned", justify="right", style="magenta")
    for r in report["experiments"]:
        table.add_row(
            r["experiment"],
            r["variant"],
            f"{r['precision']:.4f}",
            f"{r['recall']:.4f}",
            f"{r['f1']:.4f}",
            f"{r['fpr']:.4f}",
            f"{100.0 * r['fp_pruned_rate']:.1f}%",
        )
    console.print(table)
    console.print(
        f"\n[bold green]Saved production checkpoint ->[/bold green] [cyan]{checkpoint}[/cyan]"
    )
    console.print(
        f"[bold green]Saved ablation report ->[/bold green] [cyan]{output_dir / 'ablation_metrics.md'}[/cyan]"
    )


@click.command(
    "train-gnn",
    help="Train PyTorch Geometric + GraphCodeBERT SOTA suite (`GATv2`, `RGCN`, `HybridRGCN`).",
)
@click.option(
    "--candidates",
    "-c",
    type=click.Path(exists=True, path_type=Path),
    default=Path("data/processed/candidates.jsonl"),
    show_default=True,
)
@click.option(
    "--unified-dir",
    "-u",
    type=click.Path(exists=True, path_type=Path),
    default=Path("artifacts/unified"),
    show_default=True,
)
@click.option(
    "--output-dir",
    "-o",
    type=click.Path(path_type=Path),
    default=Path("artifacts/runs/phase2_gnn"),
    show_default=True,
)
@click.option(
    "--checkpoint",
    "-m",
    type=click.Path(path_type=Path),
    default=Path("artifacts/models/solguard_gnn.pt"),
    show_default=True,
)
@click.option("--encoder", default="microsoft/graphcodebert-base", show_default=True)
@click.option("--epochs", default=20, show_default=True)
@click.option("--batch-size", default=128, show_default=True)
@click.option(
    "--workers", default=2, show_default=True, help="DataLoader worker processes (0 on Windows)."
)
@click.option("--val-every", default=5, show_default=True, help="Run validation every N epochs.")
@click.option("--delexicalize/--no-delexicalize", default=True, show_default=True)
def train_gnn_cmd(
    candidates: Path,
    unified_dir: Path,
    output_dir: Path,
    checkpoint: Path,
    encoder: str,
    epochs: int,
    batch_size: int,
    workers: int,
    val_every: int,
    delexicalize: bool,
) -> None:
    from rich.table import Table

    from solguard.detection.train_gnn import run_gnn_ablation_suite

    report = run_gnn_ablation_suite(
        candidates,
        unified_dir,
        output_dir,
        checkpoint,
        encoder_name=encoder,
        delexicalize=delexicalize,
        epochs=epochs,
        batch_size=batch_size,
        workers=workers,
        val_every=val_every,
    )
    table = Table(title="Phase 2 Deep GNN + GraphCodeBERT Ablation Results")
    table.add_column("Experiment", style="white")
    table.add_column("View", style="cyan")
    table.add_column("Precision", justify="right")
    table.add_column("Recall", justify="right")
    table.add_column("F1", justify="right", style="bold green")
    table.add_column("AUROC", justify="right")
    table.add_column("FP Pruned", justify="right", style="magenta")
    for r in report["experiments"]:
        table.add_row(
            r["experiment"],
            r["variant"],
            f"{r['precision']:.4f}",
            f"{r['recall']:.4f}",
            f"{r['f1']:.4f}",
            f"{r.get('auroc', 0.0):.4f}",
            f"{100.0 * r['fp_pruned_rate']:.1f}%",
        )
    console.print(table)
    console.print(f"\n[bold green]Saved GNN checkpoint ->[/bold green] [cyan]{checkpoint}[/cyan]")
    console.print(f"[bold green]Saved LaTeX/MD tables ->[/bold green] [cyan]{output_dir}[/cyan]")
