"""Computes per-tool and per-class scores for labeled contracts with successful observations."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timezone

from solguard.schemas import (
    TARGETED_SWCS,
    AnalysisResult,
    BinaryMetrics,
    ContractMetadata,
    MetricsReport,
)

log = logging.getLogger(__name__)


def _safe_div(num: float, den: float) -> float:
    return round(num / den, 4) if den > 0 else 0.0


def compute_binary_metrics(
    tp: int, fp: int, tn: int, fn: int, *, analyzer: str, swc_id: str = "all"
) -> BinaryMetrics:
    precision = _safe_div(tp, tp + fp)
    recall = _safe_div(tp, tp + fn)
    f1 = _safe_div(2 * precision * recall, precision + recall)
    fpr = _safe_div(fp, fp + tn)
    return BinaryMetrics(
        analyzer=analyzer,
        swc_id=swc_id,
        tp=tp,
        fp=fp,
        tn=tn,
        fn=fn,
        precision=precision,
        recall=recall,
        f1=f1,
        fpr=fpr,
        support=tp + fn,
    )


class BaselineScorer:
    def __init__(
        self,
        ground_truth: dict[str, ContractMetadata],
        targeted_swcs: set[str] | None = None,
    ) -> None:
        self.ground_truth = ground_truth
        self.targeted_swcs = targeted_swcs or TARGETED_SWCS

    def _has_targeted_finding(
        self,
        results_for_contract: list[AnalysisResult],
        swc_filter: str | None = None,
    ) -> bool:
        for ar in results_for_contract:
            for f in ar.findings:
                if not f.swc_id:
                    continue
                if swc_filter:
                    if f.swc_id == swc_filter:
                        return True
                else:
                    if f.swc_id in self.targeted_swcs:
                        return True
        return False

    def score(self, results: list[AnalysisResult]) -> MetricsReport:
        report = MetricsReport(generated_at=datetime.now(timezone.utc).isoformat())
        labeled = {cid: r for cid, r in self.ground_truth.items() if r.label in (0, 1)}
        grouped = defaultdict(lambda: defaultdict(list))
        for result in results:
            grouped[result.analyzer.value][result.contract_id].append(result)
        for tool, records in grouped.items():
            valid = {
                cid: [r for r in rows if r.success]
                for cid, rows in records.items()
                if cid in labeled
            }
            covered = {cid: rows for cid, rows in valid.items() if rows}
            report.coverage[tool] = dict(
                scored=len(covered),
                failed=len(valid) - len(covered),
                missing=len(labeled) - len(valid),
                unreviewed=len(self.ground_truth) - len(labeled),
            )
            for swc in [None, *sorted(self.targeted_swcs)]:
                tp = fp = tn = fn = 0
                for cid, rows in covered.items():
                    meta = labeled[cid]
                    actual = meta.label == 1 if swc is None else swc in meta.vuln_classes
                    predicted = self._has_targeted_finding(rows, swc)
                    if predicted:
                        if actual:
                            tp += 1
                        else:
                            fp += 1
                    elif actual:
                        fn += 1
                    else:
                        tn += 1
                if swc is None:
                    if covered:
                        report.per_tool.append(
                            compute_binary_metrics(tp, fp, tn, fn, analyzer=tool)
                        )
                elif tp + fn:
                    report.per_tool_per_swc.append(
                        compute_binary_metrics(tp, fp, tn, fn, analyzer=tool, swc_id=swc)
                    )
        return report


def render_report(report: MetricsReport) -> str:
    lines = [
        "# SolGuard Phase 1 - Baseline Metrics Report",
        f"Generated: {report.generated_at}",
        "",
        "## Per-Tool Overall (all targeted SWCs)",
        "",
        "| Tool | Precision | Recall | F1 | FPR | TP | FP | TN | FN | Support |",
        "|------|-----------|--------|----|-----|----|----|----|----|---------|",
    ]
    for m in sorted(report.per_tool, key=lambda x: x.analyzer):
        lines.append(
            f"| {m.analyzer} | {m.precision:.3f} | {m.recall:.3f} | {m.f1:.3f} "
            f"| {m.fpr:.3f} | {m.tp} | {m.fp} | {m.tn} | {m.fn} | {m.support} |"
        )

    lines += [
        "",
        "## Per-Tool Per-SWC",
        "",
        "| Tool | SWC | Precision | Recall | F1 | FPR | Support |",
        "|------|-----|-----------|--------|----|-----|---------|",
    ]
    for m in sorted(report.per_tool_per_swc, key=lambda x: (x.analyzer, x.swc_id)):
        lines.append(
            f"| {m.analyzer} | {m.swc_id} | {m.precision:.3f} | {m.recall:.3f} "
            f"| {m.f1:.3f} | {m.fpr:.3f} | {m.support} |"
        )

    lines.extend(
        [
            "",
            "## Coverage",
            "",
            "| Tool | Scored | Failed | Missing | Unreviewed |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for tool, c in report.coverage.items():
        lines.append(
            f"| {tool} | {c['scored']} | {c['failed']} | {c['missing']} | {c['unreviewed']} |"
        )
    return "\n".join(lines)
