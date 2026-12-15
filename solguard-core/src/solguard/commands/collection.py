"""Collects corpus result records for dataset preparation."""

from __future__ import annotations

from pathlib import Path

import click

from .common import console


@click.command(
    "scan-corpus",
    help="Incrementally run Slither + Aderyn across the expanded corpus and rebuild candidates.",
)
@click.option(
    "--data-dir", "-d", type=click.Path(path_type=Path), default=Path("data"), show_default=True
)
@click.option(
    "--seed-results",
    type=click.Path(path_type=Path),
    default=Path("artifacts/runs/ablation_study/analysis_results.ndjson"),
    show_default=True,
)
@click.option(
    "--output-dir",
    "-o",
    type=click.Path(path_type=Path),
    default=Path("artifacts/runs/phase2_corpus"),
    show_default=True,
)
@click.option("--workers", default=4, show_default=True, help="Concurrent analyzer workers.")
@click.option(
    "--limit", default=0, show_default=True, help="Optional max contracts to process (0 = all)."
)
def scan_corpus_cmd(
    data_dir: Path, seed_results: Path, output_dir: Path, workers: int, limit: int
) -> None:
    from solguard.analysis.runner import AnalysisRunner
    from solguard.datasets.candidates import build_candidates_from_results, save_candidates
    from solguard.datasets.ground_truth import GroundTruthStore
    from solguard.schemas import AnalysisResult

    store = GroundTruthStore(data_dir / "processed" / "ground_truth.json")
    contracts = store.all()
    if limit > 0:
        contracts = contracts[:limit]

    output_dir.mkdir(parents=True, exist_ok=True)

    seeded = 0
    if seed_results.exists():
        for line in seed_results.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                res = AnalysisResult.model_validate_json(line)
            except Exception:
                continue
            if res.analyzer.value not in ("slither", "aderyn") or not res.success:
                continue
            slug = res.contract_id.replace("/", "_")
            p = output_dir / f"{slug}_{res.analyzer.value}.json"
            if not p.exists():
                p.write_text(res.model_dump_json(indent=2), encoding="utf-8")
                seeded += 1

    console.print(
        f"[cyan]Seeded {seeded} successful prior results into {output_dir}. Scanning missing/failed contracts...[/cyan]"
    )
    runner = AnalysisRunner(
        tools=["slither", "aderyn"], slither_timeout=90, aderyn_timeout=90, max_workers=workers
    )
    results = runner.run(contracts, output_dir=output_dir, resume=True)
    out_ndjson = output_dir / "analysis_results.ndjson"
    runner.save_results(results, out_ndjson)

    cands, stats = build_candidates_from_results(store.all(), results)
    save_candidates(
        cands,
        stats,
        data_dir / "processed" / "candidates.jsonl",
        data_dir / "splits" / "splits.json",
    )
    console.print(
        f"[bold green]Corpus scan complete:[/bold green] {stats['total_candidates']} candidates "
        f"(TP={stats['total_tp']}, FP={stats['total_fp']}) across {stats['unique_contracts']} contracts."
    )
