"""Joins stored analysis with optional graph stages and yields one serializable contract result at a time."""

from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator

from solguard.schemas import AnalysisResult, ContractMetadata, ContractResult, StructuralResult
from solguard.structural import extract_structure
from solguard.unified import build_views


def collect_results(
    contracts: Iterable[ContractMetadata],
    analysis: Iterable[AnalysisResult],
    *,
    structure: Callable[..., StructuralResult] | None = extract_structure,
    views: tuple[str, ...] = ("ast_cfg_dfg",),
) -> Iterator[ContractResult]:
    grouped = defaultdict(list)
    for row in analysis:
        grouped[row.contract_id].append(row)
    for record in contracts:
        cid = record.contract_id
        result = ContractResult(contract=record, analysis=grouped.get(cid, []))
        if structure is not None:
            try:
                graphs = structure(cid, record.file_path, pragma=record.compiler_version or None)
                if graphs.contract_id != cid:
                    raise ValueError("Structural result belongs to another contract")
                result.structure = graphs
            except Exception as exc:
                result.errors["structural"] = str(exc)
            if result.structure and views:
                try:
                    result.unified = build_views(result.structure, views)
                except Exception as exc:
                    result.errors["unified"] = str(exc)
        yield result
