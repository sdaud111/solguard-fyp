# Source review and migration notes

All 56 archive files passed CRC checks. The table covers all 31 original Python files. Each keeps its module path. The package also contains focused extra modules listed below. The CLI registers 13 commands. Imports of individual CLI callbacks should use their new commands modules. Existing scripts outside src were unavailable for integration checks.

## Changes affecting experiments

- Baseline metrics now count only labeled contracts with at least one successful observation for that tool. Coverage reports failed, missing and unreviewed counts. Tools can have different denominators. A tool with no successful labeled observations receives a coverage row only. An entirely absent tool cannot be inferred from stored records.
- New SmartBugs Wild records use label -1. Loading a zero-labeled Wild record with the exact original negative-placeholder note also gives -1. Update the note when manually reviewing those records. Candidate creation skips failed analyses and nonbinary labels. Existing candidate files keep their historical labels until rebuilt.
- The CPU checkpoint uses validation F1. The original selected by test F1 and sometimes retrained a near-winning full view. The returned best_f1 stays the selected model's test score. selection_validation_f1 records the selection score. The CPU cross-dataset comparison now uses distinct stored train and validation partitions. Small three-group buckets reserve a test group. Historical results may change. The GNN cross-dataset experiment still partitions validation by row, so check group overlap before publication.
- Missing or malformed reports and failed compilation now surface more explicitly. Some tool formats can still be ambiguous. Earlier saved successful records cannot reveal past failures. Severity-derived confidence, heuristic SWC assignments, multi-file attribution and labels inferred from Web3Bugs contest descriptions still require research validation. The original enum contains eight class values while the proposal describes seven. SWC-120 carries the historical name ARITHMETIC. These identifiers were retained for compatibility.
- One compiler response supplies all three structural views in the graph workflow. A missing AST produces an error. AST fallback IDs are local to a graph. The CFG and DFG remain approximations. The unified builder uses source text when available. Graph export filenames still flatten slash-separated IDs, so check for collisions if source IDs contain underscores.
- User-specific WSL paths were removed. Compiler selection still includes the original version preferences. CLI commands resolve default output paths from the current directory. Tests used a Linux Python environment. Windows, WSL, external analyzer behavior, real datasets, training checkpoints and GPU workflows require separate integration checks.

## Source inventory

Paths are relative to src/solguard. Each row describes the responsibility retained or moved.

| Module | Responsibility and change |
| --- | --- |
| `__init__.py` | SolGuard exposes independent dataset, analysis, graph and evaluation stages through the solguard package.  |
| `analysis/__init__.py` | Exposes the analyzer runner and its shared report format.  |
| `analysis/aderyn_adapter.py` | Converts Aderyn report instances to SolGuard findings. Shares mappings with the candidate reader and checks report sections. |
| `analysis/mythril_adapter.py` | Translates Mythril JSON responses into per-contract analysis results. Treats empty output as a failed observation. |
| `analysis/runner.py` | Coordinates the configured adapters and reads and writes per-tool results as NDJSON. Checks cached identity and retries recorded failures. Exceptions become failed results. |
| `analysis/slither_adapter.py` | Converts Slither reports and their source mappings to shared findings. Uses shared mappings and checks the report success status. |
| `analysis/solc_adapter.py` | Collects Solidity compiler diagnostics and supports legacy AST requests. Records compiler failure separately from diagnostics. |
| `cli.py` | Registers commands for the SolGuard command-line interface. Command bodies moved to commands/ to keep the entry point small. |
| `datasets/__init__.py` | Exposes dataset preparation, label storage and candidate generation.  |
| `datasets/candidates.py` | Joins recorded findings with labels and assigns related contracts to the same data split. Accepts NDJSON paths and in-memory results. |
| `datasets/ground_truth.py` | Stores labeled and unreviewed contract metadata in JSON and optional SQLite tables. Invalid input raises instead of silently starting an empty store. |
| `datasets/ingest.py` | Reads benchmark repositories and local teaching examples into contract records. Embedded benchmark strings moved to samples.py to preserve line labels. |
| `datasets/sanitize.py` | Parses compiler constraints, filters unreadable files and deduplicates source content.  |
| `detection/__init__.py` | Exposes model loading, finding classification and CPU ablation evaluation.  |
| `detection/features.py` | Encodes candidate metadata, local graph structure and token features for the model inputs.  |
| `detection/models.py` | Implements the NumPy classifiers, calibration and checkpoint serialization. Optional neural architectures moved to gnn.py. |
| `detection/pipeline.py` | Preserves the original detection imports while delegating graph preparation and evaluation. Keeps checkpoint loading and filtering. CPU evaluation and graph batching moved to evaluation.py and unified/corpus.py. |
| `detection/train_gnn.py` | Runs the graph architecture and view comparisons, including cross-dataset evaluation.  |
| `metrics/__init__.py` | Exposes baseline scoring and Markdown report rendering.  |
| `metrics/scorer.py` | Computes per-tool and per-class scores for labeled contracts with successful observations.  |
| `pipeline/__init__.py` | Exposes stage results and the existing phase one workflow.  |
| `pipeline/phase1.py` | Coordinates dataset preparation, analyzer results, evaluation and optional graph export. Returns a typed summary and per-contract graph errors. |
| `schemas/__init__.py` | Defines the records exchanged by SolGuard stages and their JSON representations. Adds coverage, graph and pipeline records. |
| `structural/__init__.py` | Exposes structural results and the individual graph builders.  |
| `structural/ast_extractor.py` | Converts compact Solidity syntax trees to graphs and retains raw trees for other builders. Compiler resolution moved to compiler.py for cross-stage reuse. |
| `structural/cfg_builder.py` | Represents statement order, branch joins, loops and returns in a control-flow graph.  |
| `structural/dfg_builder.py` | Tracks declarations, assignments and uses through function bodies to build data-flow edges.  |
| `structural/graph_io.py` | Converts contract graphs to node-link JSON and tensor-friendly arrays for export.  |
| `unified/__init__.py` | Exposes graph fusion, batch generation and loading of saved graph views.  |
| `unified/build.py` | Combines compatible source spans across graph views and writes indexed graph collections. Returns the manifest. The standalone script takes explicit input and output directories. |
| `unified/loader.py` | Reads a saved graph view by contract ID and optionally converts arrays to PyTorch tensors.  |

## Added modules

| Module | Responsibility and change |
| --- | --- |
| `commands/__init__.py` | Groups related CLI actions while keeping command registration in solguard.cli.  |
| `commands/collection.py` | Collects corpus result records for dataset preparation.  |
| `commands/common.py` | Configures the shared terminal console and logging.  |
| `commands/corpus.py` | Prepares candidate sets and batches unified graphs.  |
| `commands/experiments.py` | Connects the optional research repository ablation script.  |
| `commands/export.py` | Bundles selected graph views, labels and offsets for notebook use.  |
| `commands/report.py` | Renders per-contract status, graphs and model output into JSON and Markdown.  |
| `commands/scan.py` | Presents the existing single-file and project reporting commands.  |
| `commands/training.py` | Presents CPU and graph-model evaluation commands.  |
| `commands/workflow.py` | Exposes the phase one workflow, single-stage commands and baseline reports.  |
| `compiler.py` | Resolves compiler paths, WSL paths and project import mappings for the existing adapters.  |
| `datasets/samples.py` | Keeps embedded benchmark source text and its line annotations together.  |
| `detection/evaluation.py` | Runs CPU comparisons on stored candidates and reports validation selection and test scores.  |
| `detection/gnn.py` | Defines optional PyTorch Geometric architectures and their graph pooling operations.  |
| `pipeline/results.py` | Joins stored analysis with optional graph stages and yields one serializable contract result at a time.  |
| `schemas/mappings.py` | Shares the existing benchmark label mappings between report readers and candidate preparation.  |
| `structural/stage.py` | Builds three graph views from one compiler response and returns them together.  |
| `unified/corpus.py` | Builds selected graph combinations from structural results and manages the batch manifest.  |

## Remaining archive entries and checks

The 13 compiled Python cache files were excluded. The three example_inputs JSON files were used as fixtures. All seven generated outputs and the manifest matched a fresh original-builder run byte for byte. Compared with the eight archived output JSON files, the manifest matched and only node_text differed in each graph. Those saved graphs include snippets from auction.sol, which was absent from the archive. The previous unified/README.md described the standalone example and was replaced by the package guide. Generated JSON and fixture directories stay out of the code package.

The eight regression tests cover CLI help, saved results, stage failure isolation, one AST call, graph combinations, coverage, historical labels, group splits and candidate input parity. A separate smoke run used dummy labels and repeated sample graphs to exercise the CPU evaluation code. Its scores have no research meaning.
