"""Builds three graph views from one compiler response and returns them together."""

from solguard.schemas import StructuralResult

from .ast_extractor import extract_ast_and_raw
from .cfg_builder import build_cfg
from .dfg_builder import build_dfg


def extract_structure(
    contract_id: str, file_path: str, *, pragma: str | None = None
) -> StructuralResult:
    ast, raw = extract_ast_and_raw(contract_id, file_path, pragma=pragma)
    if not raw or not ast.nodes:
        raise ValueError(f"No usable compiler AST for {contract_id}")
    return StructuralResult(
        contract_id=contract_id,
        ast=ast,
        cfg=build_cfg(contract_id, raw),
        dfg=build_dfg(contract_id, raw),
    )
