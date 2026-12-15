"""Checks stage boundaries, label handling, CLI registration and report round trips with local fixtures."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from click.testing import CliRunner

from solguard.analysis import AnalysisRunner
from solguard.cli import main
from solguard.datasets import GroundTruthStore
from solguard.datasets.candidates import CandidateRecord, assign_group_splits
from solguard.metrics import BaselineScorer
from solguard.pipeline import collect_results
from solguard.schemas import (
    AnalysisResult,
    ContractGraph,
    ContractMetadata,
    ContractResult,
    GraphNode,
)
from solguard.unified import ABLATION_VARIANTS


def contract(cid, label=0):
    return ContractMetadata(
        contract_id=cid, file_path="sample.sol", dataset_source="test", label=label
    )


def observation(cid, success=True):
    return AnalysisResult(
        contract_id=cid, file_path="sample.sol", analyzer="slither", success=success
    )


class CoreTests(TestCase):
    def test_coverage(self):
        rows = [contract("a"), contract("b", 1), contract("c"), contract("d", -1)]
        report = BaselineScorer({r.contract_id: r for r in rows}).score(
            [observation("b", False), observation("a"), observation("d")]
        )
        self.assertEqual(
            report.coverage["slither"], dict(scored=1, missing=1, failed=1, unreviewed=1)
        )
        self.assertEqual(report.per_tool[0].tn, 1)
        self.assertEqual(report.per_tool[0].fn, 0)

    def test_original_wild_label(self):
        with TemporaryDirectory() as folder:
            store = GroundTruthStore(Path(folder) / "data.json")
            row = ContractMetadata(
                contract_id="old",
                file_path="x",
                dataset_source="SmartBugs-Wild",
                notes="no ground-truth; used as negative class",
                label=0,
            )
            store.add(row)
            store.save()
            self.assertEqual(store.summary().unreviewed, 1)
            self.assertEqual(store.summary().safe, 0)

    def test_stage_handoff(self):
        graph = ContractGraph(
            contract_id="x",
            nodes=[
                GraphNode(
                    id=1, label="SourceUnit", node_type="ast", attributes={"nodeType": "SourceUnit"}
                )
            ],
        )
        with patch(
            "solguard.structural.stage.extract_ast_and_raw",
            return_value=(graph, {"nodeType": "SourceUnit"}),
        ) as compiler:
            result = next(
                collect_results([contract("x")], [observation("x", False)], views=ABLATION_VARIANTS)
            )
            compiler.assert_called_once()
        self.assertEqual(result.errors, {})
        self.assertEqual(len(result.unified), 7)
        self.assertEqual(
            ContractResult.model_validate_json(result.model_dump_json()).model_dump_json(),
            result.model_dump_json(),
        )

    def test_empty_ast(self):
        with patch(
            "solguard.structural.stage.extract_ast_and_raw",
            return_value=(ContractGraph(contract_id="x"), {}),
        ):
            result = next(collect_results([contract("x")], [observation("x")]))
        self.assertIn("structural", result.errors)
        self.assertTrue(result.analysis[0].success)

    def test_saved_results(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "saved.ndjson"
            AnalysisRunner.save_results([observation("a"), observation("b")], path)
            rows = list(
                collect_results(
                    [contract("b"), contract("a")],
                    AnalysisRunner.load_results(path),
                    structure=None,
                )
            )
            self.assertEqual([r.analysis[0].contract_id for r in rows], ["b", "a"])

    def test_small_groups(self):
        rows = [
            CandidateRecord(
                candidate_id=str(i), contract_id=str(i), file_path="test", analyzer="test", label=1
            )
            for i in range(3)
        ]
        self.assertTrue(all(assign_group_splits(rows).values()))

    def test_cli(self):
        self.assertEqual(len(main.commands), 13)
        for name in main.commands:
            result = CliRunner().invoke(main, [name, "--help"])
            self.assertEqual(result.exit_code, 0, result.output)

    def test_candidate_inputs(self):
        from solguard.datasets import build_candidates_from_results
        from solguard.schemas import Finding

        result = observation("test")
        result.findings.append(
            Finding(contract_id="test", analyzer="slither", swc_id="SWC-104", line_start=1)
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "result.ndjson"
            AnalysisRunner.save_results([result], path)
            rows = [contract("test")]
            memory = build_candidates_from_results(rows, [result])
            self.assertEqual(memory, build_candidates_from_results(rows, path))
            self.assertEqual(len(memory[0]), 1)
            result.success = False
            self.assertEqual(build_candidates_from_results(rows, [result])[0], [])
