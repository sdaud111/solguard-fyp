"""Registers commands for the SolGuard command-line interface."""

import click

from .commands.collection import scan_corpus_cmd
from .commands.common import _configure_logging
from .commands.corpus import build_unified_cmd, expand_corpus
from .commands.experiments import ablation
from .commands.export import export_colab_bundle_cmd
from .commands.scan import scan
from .commands.training import train_detector_cmd, train_gnn_cmd
from .commands.workflow import analyze, graphs, ingest, metrics, phase1


@click.group(help="SolGuard - autonomous smart contract vulnerability analysis pipeline.")
@click.option("--verbose", "-v", is_flag=True, default=False, help="Enable debug logging.")
def main(verbose: bool) -> None:
    _configure_logging(verbose)


main.add_command(phase1)
main.add_command(analyze)
main.add_command(metrics)
main.add_command(graphs)
main.add_command(ingest)
main.add_command(scan)
main.add_command(ablation)
main.add_command(expand_corpus)
main.add_command(build_unified_cmd)
main.add_command(train_detector_cmd)
main.add_command(train_gnn_cmd)
main.add_command(scan_corpus_cmd)
main.add_command(export_colab_bundle_cmd)

if __name__ == "__main__":
    main()
