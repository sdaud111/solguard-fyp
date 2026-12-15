"""Coordinates dataset preparation, analyzer results, evaluation and optional graph export."""

from __future__ import annotations

import logging
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.progress import track
from rich.table import Table

from solguard.analysis.runner import AnalysisRunner
from solguard.datasets.ground_truth import GroundTruthStore
from solguard.datasets.ingest import ingest_all
from solguard.datasets.sanitize import sanitize_contracts
from solguard.metrics import BaselineScorer, render_report
from solguard.schemas import MetricsReport, Phase1Result
from solguard.structural import save_graph_bundle

from .results import collect_results

log = logging.getLogger(__name__)
console = Console()


class Phase1Pipeline:
    def __init__(
        self,
        data_dir: Path,
        artifacts_dir: Path,
        *,
        tools: list[str] | None = None,
        run_name: str = "run_001",
        slither_timeout: int = 120,
        mythril_timeout: int = 180,
        extract_graphs: bool = True,
        wild_limit: int = 100,
    ) -> None:
        self.data_dir = data_dir
        self.artifacts_dir = artifacts_dir
        self.tools = ["slither", "aderyn", "solc"] if tools is None else tools
        self.run_name = run_name
        self.slither_timeout = slither_timeout
        self.mythril_timeout = mythril_timeout
        self.extract_graphs = extract_graphs
        self.wild_limit = wild_limit

        self.raw_dir = data_dir / "raw"
        self.processed_dir = data_dir / "processed"
        self.run_dir = artifacts_dir / "runs" / run_name
        self.graphs_dir = artifacts_dir / "graphs" / run_name
        self.gt_json = self.processed_dir / "ground_truth.json"
        self.gt_db = self.processed_dir / "ground_truth.db"
        self.results_ndjson = self.run_dir / "analysis_results.ndjson"
        self.metrics_json = self.run_dir / "metrics.json"
        self.metrics_md = self.run_dir / "metrics_report.md"

    def step1_ingest_and_sanitize(self) -> GroundTruthStore:
        console.print(Panel("[bold cyan]Step 1: Data Ingestion & Sanitisation[/bold cyan]"))

        store = GroundTruthStore(self.gt_json, self.gt_db)

        records = ingest_all(
            self.raw_dir,
            include_wild=(self.wild_limit > 0),
            wild_limit=self.wild_limit,
            include_solidifi=True,
            include_smartbugs=True,
            include_inline=True,
        )

        records = sanitize_contracts(records, activate_compiler=False)
        store.add_many(records, overwrite=False)
        store.save()

        summary = store.summary()
        table = Table(title="Dataset Summary")
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="green")
        table.add_row("Total contracts", str(summary.total_contracts))
        table.add_row("Vulnerable (label=1)", str(summary.vulnerable))
        table.add_row("Safe (label=0)", str(summary.safe))
        table.add_row("Unreviewed", str(summary.unreviewed))
        table.add_row("Datasets", ", ".join(summary.datasets.keys()))
        table.add_row("SWC classes", ", ".join(summary.swc_distribution.keys()))
        console.print(table)

        return store

    def step2_run_analysis(self, store: GroundTruthStore) -> list:
        console.print(Panel("[bold cyan]Step 2: Multi-Analyzer Execution[/bold cyan]"))

        contracts = store.all()
        console.print(f"  Tools: {self.tools}")
        console.print(f"  Contracts: {len(contracts)}")

        runner = AnalysisRunner(
            tools=self.tools,
            slither_timeout=self.slither_timeout,
            mythril_timeout=self.mythril_timeout,
        )

        self.run_dir.mkdir(parents=True, exist_ok=True)
        results = runner.run(contracts, output_dir=self.run_dir, resume=True)

        runner.save_results(results, self.results_ndjson)

        from collections import Counter

        tool_counts = Counter(r.analyzer.value for r in results)
        finding_counts = Counter()
        for r in results:
            finding_counts[r.analyzer.value] += len(r.findings)

        table = Table(title="Analysis Summary")
        table.add_column("Tool")
        table.add_column("Contracts Analysed")
        table.add_column("Total Findings")
        for tool, cnt in tool_counts.items():
            table.add_row(tool, str(cnt), str(finding_counts[tool]))
        console.print(table)

        return results

    def step3_compute_metrics(self, store: GroundTruthStore, results: list) -> MetricsReport:
        console.print(Panel("[bold cyan]Step 3: Metrics Telemetry[/bold cyan]"))

        gt_map = {r.contract_id: r for r in store.all()}
        scorer = BaselineScorer(gt_map)
        report = scorer.score(results)

        self.metrics_json.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        md_text = render_report(report)
        self.metrics_md.write_text(md_text, encoding="utf-8")

        console.print(f"  Metrics saved -> {self.metrics_md}")
        console.print()
        console.print(md_text)

        return report

    def step4_extract_graphs(self, store: GroundTruthStore) -> dict[str, str]:
        errors = {}
        if self.extract_graphs:
            for item in track(
                collect_results(store.all(), [], views=()),
                total=len(store),
                description="Extracting graphs",
            ):
                cid = item.contract.contract_id
                g = item.structure
                if g is None:
                    errors[cid] = item.errors["structural"]
                    continue
                try:
                    save_graph_bundle(cid, g.ast, g.cfg, g.dfg, self.graphs_dir)
                except Exception as exc:
                    errors[cid] = str(exc)
            console.print(f"Graph exports: {len(store) - len(errors)}/{len(store)}")
        return errors

    def run(self) -> Phase1Result:
        console.print(
            Panel(
                f"[bold green]SolGuard Phase 1 Pipeline -- Run: {self.run_name}[/bold green]",
                subtitle="Data -> Analysis -> Metrics -> Graphs",
            )
        )

        store = self.step1_ingest_and_sanitize()
        results = self.step2_run_analysis(store)
        report = self.step3_compute_metrics(store, results)
        failures = self.step4_extract_graphs(store)

        console.print(
            Panel(
                "[bold green]Phase 1 Complete![/bold green]\n"
                f"  Ground truth -> {self.gt_json}\n"
                f"  Analysis results -> {self.results_ndjson}\n"
                f"  Metrics report -> {self.metrics_md}\n"
                f"  Graphs -> {self.graphs_dir}",
            )
        )

        return Phase1Result(
            contracts=store.all(),
            analysis=results,
            metrics=report,
            graph_directory=str(self.graphs_dir) if self.extract_graphs else None,
            graph_errors=failures,
        )
