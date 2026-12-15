"""Stores labeled and unreviewed contract metadata in JSON and optional SQLite tables."""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Optional

from solguard.schemas import ContractMetadata, DatasetSummary

log = logging.getLogger(__name__)


class GroundTruthStore:
    def __init__(self, json_path: Path, db_path: Optional[Path] = None) -> None:
        self.json_path = json_path
        self.db_path = db_path
        self._records: dict[str, ContractMetadata] = {}

        if json_path.exists():
            self._load_json()
        if db_path is not None:
            self._init_db()

    def _load_json(self) -> None:
        try:
            raw = json.loads(self.json_path.read_text(encoding="utf-8"))
            self._records = {r["contract_id"]: ContractMetadata(**r) for r in raw}
            log.info("Loaded %d records from %s.", len(self._records), self.json_path)
        except Exception as exc:
            raise ValueError(f"Invalid metadata in {self.json_path}") from exc

    def save_json(self) -> None:
        self.json_path.parent.mkdir(parents=True, exist_ok=True)
        data = [r.model_dump() for r in self._records.values()]
        self.json_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        log.info("Saved %d records to %s.", len(data), self.json_path)

    def _init_db(self) -> None:
        assert self.db_path is not None
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.db_path)
        con.execute("""
            CREATE TABLE IF NOT EXISTS contracts (
                contract_id      TEXT PRIMARY KEY,
                file_path        TEXT,
                dataset_source   TEXT,
                compiler_version TEXT,
                label            INTEGER,
                vuln_classes     TEXT,
                vuln_lines       TEXT,
                notes            TEXT
            )
        """)
        con.commit()
        con.close()

    def _sync_db(self) -> None:
        if self.db_path is None:
            return
        con = sqlite3.connect(self.db_path)
        for r in self._records.values():
            con.execute(
                """
                INSERT OR REPLACE INTO contracts VALUES (?,?,?,?,?,?,?,?)
                """,
                (
                    r.contract_id,
                    r.file_path,
                    r.dataset_source,
                    r.compiler_version,
                    r.label,
                    json.dumps(r.vuln_classes),
                    json.dumps(r.vuln_lines),
                    r.notes,
                ),
            )
        con.commit()
        con.close()

    def save(self) -> None:
        self.save_json()
        self._sync_db()

    def add(self, record: ContractMetadata, overwrite: bool = False) -> None:
        if record.contract_id in self._records and not overwrite:
            return
        self._records[record.contract_id] = record

    def add_many(self, records: list[ContractMetadata], overwrite: bool = False) -> None:
        for r in records:
            self.add(r, overwrite=overwrite)

    def get(self, contract_id: str) -> Optional[ContractMetadata]:
        return self._records.get(contract_id)

    def all(self) -> list[ContractMetadata]:
        return list(self._records.values())

    def __len__(self) -> int:
        return len(self._records)

    def filter_by_swc(self, swc_id: str) -> list[ContractMetadata]:
        return [r for r in self._records.values() if swc_id in r.vuln_classes]

    def filter_by_label(self, label: int) -> list[ContractMetadata]:
        return [r for r in self._records.values() if r.label == label]

    def filter_by_dataset(self, dataset_source: str) -> list[ContractMetadata]:
        return [r for r in self._records.values() if r.dataset_source == dataset_source]

    def summary(self) -> DatasetSummary:
        records = self.all()
        swc_dist: dict[str, int] = {}
        version_dist: dict[str, int] = {}
        dataset_dist: dict[str, int] = {}
        vulnerable = 0

        for r in records:
            if r.label == 1:
                vulnerable += 1
            for swc in r.vuln_classes:
                swc_dist[swc] = swc_dist.get(swc, 0) + 1
            ver = r.compiler_version or "unknown"
            version_dist[ver] = version_dist.get(ver, 0) + 1
            dataset_dist[r.dataset_source] = dataset_dist.get(r.dataset_source, 0) + 1

        return DatasetSummary(
            total_contracts=len(records),
            vulnerable=vulnerable,
            safe=sum(r.label == 0 for r in records),
            unreviewed=sum(r.label not in (0, 1) for r in records),
            swc_distribution=swc_dist,
            compiler_versions=version_dist,
            datasets=dataset_dist,
        )
