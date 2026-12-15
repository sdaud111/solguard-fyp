"""Connects the optional research repository ablation script."""

from __future__ import annotations

from pathlib import Path

import click

from .common import _configure_logging


@click.command(help="Display and re-generate multi-tool ablation study metrics.")
@click.option(
    "--output-dir",
    "-o",
    type=click.Path(path_type=Path),
    default=Path("artifacts/runs/ablation_study"),
)
@click.option("--verbose", "-v", is_flag=True, default=False)
def ablation(output_dir: Path, verbose: bool) -> None:
    _configure_logging(verbose)
    try:
        from scripts.run_ablation import main as run_ablation_main
    except ModuleNotFoundError as exc:
        raise click.ClickException(
            "This legacy command requires scripts/run_ablation.py from the research repository"
        ) from exc
    run_ablation_main()
