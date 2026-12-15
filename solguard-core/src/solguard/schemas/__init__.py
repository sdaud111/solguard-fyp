"""Defines the records exchanged by SolGuard stages and their JSON representations."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class VulnClass(str, Enum):
    REENTRANCY = "SWC-107"
    UNCHECKED_CALL = "SWC-104"
    SUICIDAL = "SWC-106"
    CONTROLLED_DELEGATECALL = "SWC-112"
    INTEGER_OVERFLOW = "SWC-101"
    DOS_GAS = "SWC-128"
    LOCKED_ETHER = "SWC-113"
    ARITHMETIC = "SWC-120"


SWC_TO_VULN: dict[str, VulnClass] = {v.value: v for v in VulnClass}

TARGETED_SWCS: set[str] = {v.value for v in VulnClass}


class AnalyzerName(str, Enum):
    SLITHER = "slither"
    MYTHRIL = "mythril"
    ADERYN = "aderyn"
    SOLC = "solc"


class ConfidenceLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFORMATIONAL = "informational"


class ContractMetadata(BaseModel):
    contract_id: str = Field(..., description="Unique slug: dataset_name/filename_stem")
    file_path: str = Field(..., description="Absolute or relative path to .sol file")
    dataset_source: str = Field(..., description="E.g. 'SmartBugs', 'SCVHunter'")
    compiler_version: str = Field("", description="Parsed from pragma directive")
    label: int = Field(..., description="1 = vulnerable, 0 = safe, -1 = unreviewed")
    vuln_classes: list[str] = Field(default_factory=list, description="Ground-truth SWC IDs")
    vuln_lines: list[int] = Field(default_factory=list, description="Known vulnerable line numbers")
    notes: str = Field("", description="Provenance notes")

    def model_post_init(self, context: Any) -> None:
        if (
            self.dataset_source == "SmartBugs-Wild"
            and self.notes == "no ground-truth; used as negative class"
            and self.label == 0
        ):
            self.label = -1


class DatasetSummary(BaseModel):
    total_contracts: int = 0
    vulnerable: int = 0
    safe: int = 0
    unreviewed: int = 0
    swc_distribution: dict[str, int] = Field(default_factory=dict)
    compiler_versions: dict[str, int] = Field(default_factory=dict)
    datasets: dict[str, int] = Field(default_factory=dict)


class Finding(BaseModel):
    analyzer: AnalyzerName
    contract_id: str
    swc_id: str = Field("", description="SWC identifier, empty if unknown")
    title: str = Field("", description="Short human-readable title")
    description: str = Field("", description="Full description from tool")
    severity: str = Field("", description="Tool-native severity string")
    confidence: ConfidenceLevel = ConfidenceLevel.MEDIUM
    line_start: int = Field(0, ge=0)
    line_end: int = Field(0, ge=0)
    function_name: str = Field("")
    raw: dict[str, Any] = Field(default_factory=dict, description="Verbatim tool output")


class AnalysisResult(BaseModel):
    contract_id: str
    file_path: str
    analyzer: AnalyzerName
    compiler_version: str = ""
    success: bool = True
    error_message: str = ""
    elapsed_seconds: float = 0.0
    findings: list[Finding] = Field(default_factory=list)


class BinaryMetrics(BaseModel):
    analyzer: str
    swc_id: str = "all"
    tp: int = 0
    fp: int = 0
    tn: int = 0
    fn: int = 0
    precision: float = 0.0
    recall: float = 0.0
    f1: float = 0.0
    fpr: float = 0.0
    support: int = 0


class MetricsReport(BaseModel):
    per_tool: list[BinaryMetrics] = Field(default_factory=list)
    per_tool_per_swc: list[BinaryMetrics] = Field(default_factory=list)
    coverage: dict[str, dict[str, int]] = Field(default_factory=dict)
    generated_at: str = ""


class ASTNode(BaseModel):
    node_id: int
    node_type: str
    name: str = ""
    src: str = ""
    children: list[int] = Field(default_factory=list)
    attributes: dict[str, Any] = Field(default_factory=dict)


class GraphNode(BaseModel):
    id: int
    label: str
    node_type: str
    attributes: dict[str, Any] = Field(default_factory=dict)


class GraphEdge(BaseModel):
    source: int
    target: int
    edge_type: str


class ContractGraph(BaseModel):
    contract_id: str
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class StructuralResult(BaseModel):
    contract_id: str
    ast: ContractGraph
    cfg: ContractGraph
    dfg: ContractGraph


class ContractResult(BaseModel):
    contract: ContractMetadata
    analysis: list[AnalysisResult]
    structure: StructuralResult | None = None
    unified: dict[str, dict[str, Any]] = Field(default_factory=dict)
    errors: dict[str, str] = Field(default_factory=dict)


class Phase1Result(BaseModel):
    contracts: list[ContractMetadata]
    analysis: list[AnalysisResult]
    metrics: MetricsReport
    graph_directory: str | None = None
    graph_errors: dict[str, str] = Field(default_factory=dict)
