"""Bundles selected graph views, labels and offsets for notebook use."""

from __future__ import annotations

from pathlib import Path

import click

from .common import console


@click.command(
    "export-colab-bundle",
    help="Package candidates, splits, line_offsets.json, and 7-view CPGs into a ~59 MB zip for Colab GPU training.",
)
@click.option(
    "--data-dir", "-d", type=click.Path(path_type=Path), default=Path("data"), show_default=True
)
@click.option(
    "--unified-dir",
    "-u",
    type=click.Path(exists=True, path_type=Path),
    default=Path("artifacts/unified"),
    show_default=True,
)
@click.option(
    "--output",
    "-o",
    type=click.Path(path_type=Path),
    default=Path("artifacts/solguard_colab_bundle.zip"),
    show_default=True,
)
def export_colab_bundle_cmd(data_dir: Path, unified_dir: Path, output: Path) -> None:
    import json
    import zipfile

    from solguard.datasets.candidates import load_candidates
    from solguard.detection.features import _line_spans_for_source, load_source_bytes
    from solguard.detection.train_gnn import ABLATION_VARIANTS, resolve_portable_source_path

    candidates = load_candidates(data_dir / "processed" / "candidates.jsonl")
    cids = sorted({c.contract_id for c in candidates})
    src_map = {c.contract_id: c.file_path for c in candidates}

    line_offsets: dict[str, list[int]] = {}
    for cid in cids:
        fp = resolve_portable_source_path(src_map[cid])
        if fp is not None:
            sb = load_source_bytes(fp)
            line_offsets[cid] = _line_spans_for_source(sb)

    offsets_path = unified_dir / "line_offsets.json"
    offsets_path.write_text(json.dumps(line_offsets, separators=(",", ":")), encoding="utf-8")

    output.parent.mkdir(parents=True, exist_ok=True)
    added_graphs = 0
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for rel in (
            "pyproject.toml",
            "README.md",
            "data/processed/candidates.jsonl",
            "data/processed/ground_truth.json",
            "data/splits/splits.json",
        ):
            p = data_dir / Path(rel).relative_to("data") if rel.startswith("data/") else Path(rel)
            if p.exists():
                zf.write(p, rel)
        src_root = Path("src/solguard")
        if src_root.exists():
            for py_file in sorted(src_root.rglob("*.py")):
                if "__pycache__" not in py_file.parts:
                    zf.write(py_file, py_file.as_posix())
        zf.write(offsets_path, "artifacts/unified/line_offsets.json")
        if (unified_dir / "manifest.json").exists():
            zf.write(unified_dir / "manifest.json", "artifacts/unified/manifest.json")
        for cid in cids:
            for v in ABLATION_VARIANTS:
                gp = unified_dir / v / f"{cid}.json"
                if gp.exists():
                    zf.write(gp, f"artifacts/unified/{v}/{cid}.json")
                    added_graphs += 1

    size_mb = output.stat().st_size / 1e6
    console.print(
        f"[bold green]Colab bundle ready ->[/bold green] [cyan]{output}[/cyan] "
        f"({size_mb:.2f} MB, {len(cids)} contracts, {added_graphs} graphs, {len(line_offsets)} line maps)."
    )
