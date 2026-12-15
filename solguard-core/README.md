# SolGuard Core

This standalone Python package preserves the solguard import namespace. Install it in a separate environment from the research checkout because both packages provide the same module name. Run the following in PowerShell from the extracted solguard-core directory.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\solguard.exe --help
```

Use Python 3.10 or newer. The optional gnn extra declares the deep learning dependencies. Dataset acquisition uses Git. The original analyzer executables and Solidity compiler are external. The legacy ablation command imports scripts/run_ablation.py from the research checkout. The source archive contained no packaging metadata, so dependency ranges here are inferred from imports.

## Working with results

| Module | Public call | Output |
| --- | --- | --- |
| datasets | GroundTruthStore(path).all() | List of ContractMetadata records |
| analysis | AnalysisRunner.load_results(path) or runner.run(records) | AnalysisResult per contract and tool |
| structural | extract_structure(contract_id, file_path) | StructuralResult with ast, cfg and dfg |
| unified | build_views(structure) | Seven named graph dictionaries |
| pipeline | collect_results(records, results) | Iterator of ContractResult objects |
| datasets | build_candidates_from_results(records, results) | Labeled candidates and split statistics |
| metrics | BaselineScorer(by_id).score(results) | MetricsReport with coverage |
| detection | train_and_evaluate_ablations(...) | Experiment report and saved CPU checkpoint |
| pipeline | Phase1Pipeline.run() | Phase1Result including report, graph directory and failure map |

To inspect existing records, point these paths at the files from a previous run. This example uses saved reports only.

```python
from pathlib import Path
from solguard.analysis import AnalysisRunner
from solguard.datasets import GroundTruthStore
from solguard.pipeline import collect_results

metadata = Path("data/processed/ground_truth.json")
reports = Path("artifacts/runs/run_001/analysis_results.ndjson")
records = GroundTruthStore(metadata).all()
rows = AnalysisRunner.load_results(reports)
for item in collect_results(records, rows, structure=None):
    print(item.contract.contract_id, [(r.analyzer.value, r.success) for r in item.analysis])
    payload = item.model_dump(mode="json")
```

Use the default structure argument to include graphs when local source paths and the compiler are available. An alternate structural callable receives contract ID, file path and the pragma keyword and returns StructuralResult. Pass views=() to keep raw graphs only. The default builds ast_cfg_dfg. Pass solguard.unified.ABLATION_VARIANTS for all seven. Each item exposes analysis, structure, unified and errors. Tool failures live on individual AnalysisResult objects. An empty analysis list means no matching observation. The join uses contract_id, so use inputs from the same revision. Results stream one contract at a time after indexing the analysis rows.

The phase one workflow writes graph bundles to disk to bound memory. The CPU and GNN training entry points still consume saved candidates and graph directories. Default relative outputs resolve from the working directory. Use a fresh run directory for new source versions, compiler settings and experiment configurations. The resume cache does not fingerprint source contents or tool versions.

Windows WSL overrides are SOLGUARD_WSL_ADERYN, SOLGUARD_WSL_SLITHER, SOLGUARD_WSL_MYTH and SOLGUARD_WSL_SOLC. The compiler override accepts a {version} placeholder. The default uses executable names on the WSL path. See REVIEW.md before comparing results with historical experiments.
