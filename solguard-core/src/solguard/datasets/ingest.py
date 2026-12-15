"""Reads benchmark repositories and local teaching examples into contract records."""

from __future__ import annotations

import json
import logging
import re
import subprocess
from pathlib import Path
from typing import Iterator

from solguard.schemas import TARGETED_SWCS, ContractMetadata

from .samples import ingest_inline_samples

log = logging.getLogger(__name__)


SMARTBUGS_DIR_TO_SWC: dict[str, str] = {
    "reentrancy": "SWC-107",
    "unchecked_return_values_for_low_level_calls": "SWC-104",
    "unchecked_low_level_calls": "SWC-104",
    "suicide": "SWC-106",
    "delegatecall": "SWC-112",
    "integer_overflow_and_underflow": "SWC-101",
    "denial_of_service": "SWC-128",
    "locked_ether": "SWC-113",
    "bad_randomness": "SWC-120",
    "access_control": "SWC-115",
    "front_running": "SWC-114",
    "time_manipulation": "SWC-116",
    "arithmetic": "SWC-101",
    "short_addresses": "SWC-104",
    "other": "",
    "safe": "",
}


SOLIDIFI_BUG_TO_SWC: dict[str, str] = {
    "Re-entrancy": "SWC-107",
    "re-entrancy": "SWC-107",
    "Unchecked-Send": "SWC-104",
    "unchecked-send": "SWC-104",
    "Unhandled-Exceptions": "SWC-104",
    "unhandled-exceptions": "SWC-104",
    "Suicidal": "SWC-106",
    "suicidal": "SWC-106",
    "Overflow-Underflow": "SWC-101",
    "overflow-underflow": "SWC-101",
    "integer-overflow": "SWC-101",
    "TOD": "SWC-114",
    "tod": "SWC-114",
    "Timestamp-Dependency": "SWC-116",
    "timestamp-dependency": "SWC-116",
    "tx.origin": "SWC-115",
    "tx-origin": "SWC-115",
}


def _clone_or_update(repo_url: str, target_dir: Path) -> None:
    if target_dir.exists() and any(target_dir.iterdir()):
        log.info("Repository already present at %s – skipping clone.", target_dir)
        return
    target_dir.mkdir(parents=True, exist_ok=True)
    log.info("Cloning %s …", repo_url)
    subprocess.run(
        ["git", "clone", "--depth", "1", repo_url, str(target_dir)],
        check=True,
        capture_output=True,
    )


def _iter_sol_files(root: Path) -> Iterator[Path]:
    for path in root.rglob("*.sol"):
        yield path


def _parse_pragma(source: str) -> str:
    match = re.search(
        r"pragma\s+solidity\s+([^;]+);",
        source,
        re.IGNORECASE,
    )
    if match:
        return match.group(1).strip()
    return ""


SMARTBUGS_CURATED_URL = "https://github.com/smartbugs/smartbugs-curated.git"


def _parse_smartbugs_annotations(repo_dir: Path) -> dict[str, tuple[list[int], list[str]]]:
    vuln_json = repo_dir / "vulnerabilities.json"
    by_rel_path: dict[str, tuple[list[int], list[str]]] = {}
    if not vuln_json.exists():
        return by_rel_path
    try:
        entries = json.loads(vuln_json.read_text(encoding="utf-8"))
        for entry in entries:
            rel = str(entry.get("path", "")).replace("\\", "/")
            lines: set[int] = set()
            swcs: list[str] = []
            for v in entry.get("vulnerabilities", []):
                for ln in v.get("lines", []):
                    try:
                        lines.add(int(ln))
                    except (TypeError, ValueError):
                        pass
                cat = str(v.get("category", "")).lower()
                swc = SMARTBUGS_DIR_TO_SWC.get(cat, "")
                if swc and swc in TARGETED_SWCS and swc not in swcs:
                    swcs.append(swc)
            if rel:
                by_rel_path[rel] = (sorted(lines), swcs)
                by_rel_path[Path(rel).name] = (sorted(lines), swcs)
    except Exception as exc:
        log.warning("Failed parsing SmartBugs vulnerabilities.json: %s", exc)
    return by_rel_path


def _parse_inline_vuln_lines(source: str) -> list[int]:
    m = re.search(r"@vulnerable_at_lines:\s*([0-9,\s]+)", source)
    if not m:
        return []
    lines: list[int] = []
    for tok in m.group(1).split(","):
        tok = tok.strip()
        if tok.isdigit():
            lines.append(int(tok))
    return sorted(set(lines))


def ingest_smartbugs_curated(raw_dir: Path) -> list[ContractMetadata]:
    repo_dir = raw_dir / "smartbugs-curated"
    _clone_or_update(SMARTBUGS_CURATED_URL, repo_dir)

    annotations = _parse_smartbugs_annotations(repo_dir)

    contracts_root = repo_dir / "dataset"
    if not contracts_root.exists():
        contracts_root = repo_dir

    records: list[ContractMetadata] = []
    for sol_file in sorted(_iter_sol_files(contracts_root)):
        category = sol_file.parent.name.lower()
        swc = SMARTBUGS_DIR_TO_SWC.get(category, "")
        is_safe = category == "safe" or swc == ""
        label = 0 if is_safe else 1

        try:
            source = sol_file.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            log.warning("Could not read %s: %s", sol_file, exc)
            continue

        pragma = _parse_pragma(source)
        vuln_classes = [swc] if swc and swc in TARGETED_SWCS else []

        rel_key = sol_file.relative_to(repo_dir).as_posix()
        ann_lines, ann_swcs = annotations.get(rel_key) or annotations.get(sol_file.name, ([], []))
        for extra_swc in ann_swcs:
            if extra_swc not in vuln_classes:
                vuln_classes.append(extra_swc)
        vuln_lines = ann_lines or _parse_inline_vuln_lines(source)

        records.append(
            ContractMetadata(
                contract_id=f"smartbugs_curated/{sol_file.stem}",
                file_path=str(sol_file.resolve()),
                dataset_source="SmartBugs-Curated",
                compiler_version=pragma,
                label=label,
                vuln_classes=vuln_classes,
                vuln_lines=vuln_lines,
                notes=f"category={category}",
            )
        )

    log.info("SmartBugs Curated: %d contracts ingested.", len(records))
    return records


SMARTBUGS_WILD_URL = "https://github.com/smartbugs/smartbugs-wild.git"


def ingest_smartbugs_wild(raw_dir: Path, max_contracts: int = 500) -> list[ContractMetadata]:
    if max_contracts <= 0:
        return []

    repo_dir = raw_dir / "smartbugs-wild"
    _clone_or_update(SMARTBUGS_WILD_URL, repo_dir)

    records: list[ContractMetadata] = []
    for i, sol_file in enumerate(_iter_sol_files(repo_dir)):
        if i >= max_contracts:
            break
        try:
            source = sol_file.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            log.warning("Could not read %s: %s", sol_file, exc)
            continue

        pragma = _parse_pragma(source)
        records.append(
            ContractMetadata(
                contract_id=f"smartbugs_wild/{sol_file.stem}",
                file_path=str(sol_file.resolve()),
                dataset_source="SmartBugs-Wild",
                compiler_version=pragma,
                label=-1,
                vuln_classes=[],
                vuln_lines=[],
                notes="Unreviewed benchmark sample",
            )
        )

    log.info("SmartBugs Wild: %d contracts ingested.", len(records))
    return records


SOLIDIFI_URL = "https://github.com/DependableSystemsLab/SolidiFI-benchmark.git"


def _parse_solidifi_buglog(sol_file: Path) -> list[int]:
    import csv

    stem = sol_file.stem
    num = stem.replace("buggy_", "") if stem.startswith("buggy_") else stem
    csv_path = sol_file.parent / f"BugLog_{num}.csv"
    if not csv_path.exists():
        return []
    lines: set[int] = set()
    try:
        with csv_path.open("r", encoding="utf-8", errors="replace") as f:
            for row in csv.DictReader(f):
                try:
                    loc = int(row["loc"])
                    length = max(1, int(row.get("length", 1) or 1))
                    for ln in range(loc, loc + length):
                        lines.add(ln)
                except (KeyError, TypeError, ValueError):
                    continue
    except Exception as exc:
        log.debug("Failed parsing BugLog %s: %s", csv_path, exc)
    return sorted(lines)


def ingest_solidifi(raw_dir: Path, limit_per_category: int | None = None) -> list[ContractMetadata]:
    repo_dir = (
        raw_dir / "solidifi" if (raw_dir / "solidifi").exists() else raw_dir / "SolidiFI-benchmark"
    )
    _clone_or_update(SOLIDIFI_URL, repo_dir)

    buggy_root = repo_dir / "buggy_contracts"
    records: list[ContractMetadata] = []

    if not buggy_root.exists():
        log.warning("SolidiFI: expected path %s not found.", buggy_root)
        return records

    for bug_type_dir in sorted(buggy_root.iterdir(), key=lambda p: p.name):
        if not bug_type_dir.is_dir():
            continue
        swc = SOLIDIFI_BUG_TO_SWC.get(bug_type_dir.name, "")
        count = 0
        for sol_file in sorted(_iter_sol_files(bug_type_dir)):
            if limit_per_category and count >= limit_per_category:
                break
            try:
                source = sol_file.read_text(encoding="utf-8", errors="replace")
            except Exception as exc:
                log.warning("Could not read %s: %s", sol_file, exc)
                continue

            pragma = _parse_pragma(source)
            vuln_classes = [swc] if swc and swc in TARGETED_SWCS else ([swc] if swc else [])
            vuln_lines = _parse_solidifi_buglog(sol_file)

            records.append(
                ContractMetadata(
                    contract_id=f"solidifi/{bug_type_dir.name}/{sol_file.stem}",
                    file_path=str(sol_file.resolve()),
                    dataset_source="SolidiFI",
                    compiler_version=pragma,
                    label=1,
                    vuln_classes=vuln_classes,
                    vuln_lines=vuln_lines,
                    notes=f"bug_type={bug_type_dir.name}",
                )
            )
            count += 1

    log.info("SolidiFI: %d contracts ingested.", len(records))
    return records


WEB3BUGS_URL = "https://github.com/ZhangZhuoSJTU/Web3Bugs.git"
_WEB3BUGS_SKIP_DIRS = {
    "artifacts",
    "build",
    "cache",
    "out",
    "node_modules",
    ".git",
    "test",
    "tests",
    "mock",
    "mocks",
    "interfaces",
    "typechain",
}


def ingest_web3bugs(
    raw_dir: Path,
    max_contracts: int = 360,
    *,
    standalone_only: bool = True,
) -> list[ContractMetadata]:
    repo_dir = raw_dir / "web3bugs"
    _clone_or_update(WEB3BUGS_URL, repo_dir)

    contracts_root = repo_dir / "contracts"
    if not contracts_root.exists():
        log.warning("Web3Bugs: expected path %s not found.", contracts_root)
        return []

    bugs_csv = repo_dir / "results" / "bugs.csv"
    contest_to_swc: dict[str, list[str]] = {}
    if bugs_csv.exists():
        import csv

        try:
            with bugs_csv.open("r", encoding="utf-8", errors="replace") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    cid = str(row.get("Contest ID", "")).strip()
                    desc = str(row.get("Bug Description", "")).lower()
                    swcs: list[str] = []
                    if "re-entrancy" in desc or "reentrancy" in desc:
                        swcs.append("SWC-107")
                    if "transfer" in desc and (
                        "unhandled" in desc or "return" in desc or "unchecked" in desc
                    ):
                        swcs.append("SWC-104")
                    if "arbitrary" in desc or "unauthorized" in desc or "access control" in desc:
                        swcs.append("SWC-105")
                    if "overflow" in desc or "underflow" in desc:
                        swcs.append("SWC-101")
                    if "delegatecall" in desc:
                        swcs.append("SWC-112")
                    if "selfdestruct" in desc or "suicidal" in desc:
                        swcs.append("SWC-106")
                    if "timestamp" in desc:
                        swcs.append("SWC-116")
                    if "random" in desc:
                        swcs.append("SWC-120")
                    if "dos" in desc or "gas" in desc:
                        swcs.append("SWC-128")
                    if cid and swcs:
                        contest_to_swc.setdefault(cid, []).extend(swcs)
        except Exception as exc:
            log.warning("Failed parsing Web3Bugs bugs.csv: %s", exc)

    records: list[ContractMetadata] = []
    count = 0
    for contest_dir in sorted(contracts_root.iterdir(), key=lambda p: p.name):
        if not contest_dir.is_dir():
            continue
        contest_id = contest_dir.name
        swcs = sorted(set(contest_to_swc.get(contest_id, [])))
        for sol_file in sorted(_iter_sol_files(contest_dir)):
            if max_contracts and count >= max_contracts:
                break
            lower_parts = {part.lower() for part in sol_file.parts}
            lower_name = sol_file.name.lower()
            if (lower_parts & _WEB3BUGS_SKIP_DIRS) or "test" in lower_name or "mock" in lower_name:
                continue

            try:
                source = sol_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            if standalone_only:
                if re.search(r"^\s*import\s+", source, re.M):
                    continue
                if "contract " not in source and "library " not in source:
                    continue

            pragma = _parse_pragma(source)
            records.append(
                ContractMetadata(
                    contract_id=f"web3bugs/{contest_id}/{sol_file.stem}",
                    file_path=str(sol_file.resolve()),
                    dataset_source="Web3Bugs",
                    compiler_version=pragma,
                    label=1 if swcs else 0,
                    vuln_classes=swcs,
                    vuln_lines=[],
                    notes=f"contest_id={contest_id}; standalone={standalone_only}",
                )
            )
            count += 1
        if max_contracts and count >= max_contracts:
            break

    log.info("Web3Bugs: %d contracts ingested.", len(records))
    return records


def ingest_all(
    raw_dir: Path,
    *,
    include_wild: bool = True,
    wild_limit: int = 300,
    include_solidifi: bool = True,
    solidifi_limit: int | None = None,
    include_smartbugs: bool = True,
    include_inline: bool = True,
    include_web3bugs: bool = True,
    web3bugs_limit: int = 360,
) -> list[ContractMetadata]:
    all_records: list[ContractMetadata] = []

    if include_inline:
        all_records.extend(ingest_inline_samples(raw_dir))

    if include_smartbugs:
        try:
            all_records.extend(ingest_smartbugs_curated(raw_dir))
        except Exception as exc:
            log.error("SmartBugs Curated ingestion failed: %s", exc)

    if include_wild:
        try:
            all_records.extend(ingest_smartbugs_wild(raw_dir, max_contracts=wild_limit))
        except Exception as exc:
            log.error("SmartBugs Wild ingestion failed: %s", exc)

    if include_solidifi:
        try:
            all_records.extend(ingest_solidifi(raw_dir, limit_per_category=solidifi_limit))
        except Exception as exc:
            log.error("SolidiFI ingestion failed: %s", exc)

    if include_web3bugs:
        try:
            all_records.extend(ingest_web3bugs(raw_dir, max_contracts=web3bugs_limit))
        except Exception as exc:
            log.error("Web3Bugs ingestion failed: %s", exc)

    seen: set[str] = set()
    unique: list[ContractMetadata] = []
    for r in all_records:
        if r.contract_id not in seen:
            seen.add(r.contract_id)
            unique.append(r)

    log.info("Total unique contracts after ingestion: %d", len(unique))
    return unique
