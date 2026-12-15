"""Coordinates the configured adapters and reads and writes per-tool results as NDJSON."""

from __future__ import annotations

import concurrent.futures
import logging
from pathlib import Path
from typing import Callable

from tqdm import tqdm

from solguard.schemas import AnalysisResult, AnalyzerName, ContractMetadata

log = logging.getLogger(__name__)


def _load_adapters(tools: list[str]) -> dict[str, Callable]:
    adapters: dict[str, Callable] = {}
    for tool in tools:
        if tool == "slither":
            from solguard.analysis.slither_adapter import run_slither

            adapters["slither"] = run_slither
        elif tool == "mythril":
            from solguard.analysis.mythril_adapter import run_mythril

            adapters["mythril"] = run_mythril
        elif tool == "aderyn":
            from solguard.analysis.aderyn_adapter import run_aderyn

            adapters["aderyn"] = run_aderyn
        elif tool == "solc":
            from solguard.analysis.solc_adapter import run_solc

            adapters["solc"] = run_solc
        else:
            log.warning("Unknown tool: %s – skipped.", tool)
    return adapters


class AnalysisRunner:
    def __init__(
        self,
        tools: list[str] | None = None,
        *,
        slither_timeout: int = 120,
        mythril_timeout: int = 180,
        aderyn_timeout: int = 120,
        solc_timeout: int = 60,
        max_workers: int = 1,
    ) -> None:
        self.tools = ["slither", "aderyn", "solc"] if tools is None else tools
        self.timeouts: dict[str, int] = {
            "slither": slither_timeout,
            "mythril": mythril_timeout,
            "aderyn": aderyn_timeout,
            "solc": solc_timeout,
        }
        self.max_workers = max_workers
        self._adapters = _load_adapters(self.tools)

    def _run_one(self, record: ContractMetadata, tool: str) -> AnalysisResult:
        adapter = self._adapters[tool]
        kwargs = {"timeout": self.timeouts.get(tool, 120)}
        if tool == "mythril":
            kwargs["execution_timeout"] = self.timeouts[tool] - 30
        return adapter(record, **kwargs)

    def run(
        self,
        contracts: list[ContractMetadata],
        *,
        output_dir: Path | None = None,
        resume: bool = True,
    ) -> list[AnalysisResult]:
        if output_dir:
            output_dir.mkdir(parents=True, exist_ok=True)

        all_results: list[AnalysisResult] = []
        pending: list[tuple[ContractMetadata, str]] = []

        for record in contracts:
            for tool in self.tools:
                if tool not in self._adapters:
                    continue
                if output_dir and resume:
                    result_path = output_dir / f"{record.contract_id.replace('/', '_')}_{tool}.json"
                    if result_path.exists():
                        try:
                            existing = AnalysisResult.model_validate_json(
                                result_path.read_text(encoding="utf-8")
                            )
                            if (
                                existing.success
                                and existing.contract_id == record.contract_id
                                and existing.analyzer.value == tool
                                and existing.file_path == record.file_path
                                and existing.compiler_version == record.compiler_version
                            ):
                                all_results.append(existing)
                                continue
                        except Exception:
                            pass
                pending.append((record, tool))

        def _exec_and_save(item: tuple[ContractMetadata, str]) -> AnalysisResult:
            record, tool = item
            try:
                result = self._run_one(record, tool)
            except Exception as exc:
                result = AnalysisResult(
                    contract_id=record.contract_id,
                    file_path=record.file_path,
                    analyzer=AnalyzerName(tool),
                    success=False,
                    error_message=str(exc),
                )
            if output_dir:
                result_file = output_dir / f"{record.contract_id.replace('/', '_')}_{tool}.json"
                result_file.parent.mkdir(parents=True, exist_ok=True)
                result_file.write_text(result.model_dump_json(indent=2), encoding="utf-8")
            return result

        if self.max_workers <= 1:
            for item in tqdm(pending, desc="Analysing contracts"):
                all_results.append(_exec_and_save(item))
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers) as pool:
                for res in tqdm(
                    pool.map(_exec_and_save, pending),
                    total=len(pending),
                    desc="Analysing contracts",
                ):
                    all_results.append(res)

        log.info(
            "Analysis complete: %d (contract x tool) results.",
            len(all_results),
        )
        return all_results

    @staticmethod
    def save_results(results: list[AnalysisResult], path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as fh:
            for r in results:
                fh.write(r.model_dump_json() + "\n")
        log.info("Saved %d results to %s.", len(results), path)

    @staticmethod
    def load_results(path: Path) -> list[AnalysisResult]:
        results = []
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    results.append(AnalysisResult.model_validate_json(line))
        return results
