"""Configures the shared terminal console and logging."""

from __future__ import annotations

import logging

from rich.console import Console
from rich.logging import RichHandler

console = Console(legacy_windows=False)


def _configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[RichHandler(console=console, rich_tracebacks=True)],
    )
