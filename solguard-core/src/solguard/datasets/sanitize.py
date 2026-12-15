"""Parses compiler constraints, filters unreadable files and deduplicates source content."""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import subprocess
from pathlib import Path

from solguard.schemas import ContractMetadata

log = logging.getLogger(__name__)


_PRAGMA_RE = re.compile(
    r"pragma\s+solidity\s+(?P<constraint>[^;]+);",
    re.IGNORECASE,
)


_VERSION_RE = re.compile(r"(\d+\.\d+\.\d+)")


def extract_pragma_version(source: str) -> str:
    m = _PRAGMA_RE.search(source)
    return m.group("constraint").strip() if m else ""


def select_concrete_version(constraint: str) -> str:
    versions = _VERSION_RE.findall(constraint)
    if not versions:
        return "0.8.0"

    parsed = [tuple(int(x) for x in v.split(".")) for v in versions]
    parsed.sort()
    major, minor, patch = parsed[0]
    return f"{major}.{minor}.{patch}"


_SOLC_SELECT = shutil.which("solc-select") or "solc-select"


def activate_compiler_version(version: str) -> bool:
    try:
        subprocess.run(
            [_SOLC_SELECT, "install", version],
            check=True,
            capture_output=True,
            timeout=60,
        )

        subprocess.run(
            [_SOLC_SELECT, "use", version],
            check=True,
            capture_output=True,
            timeout=10,
        )
        log.debug("solc-select: activated solc %s", version)
        return True
    except FileNotFoundError:
        log.warning("solc-select not found; compiler version not managed.")
        return False
    except subprocess.CalledProcessError as exc:
        log.warning("solc-select failed for %s: %s", version, exc.stderr.decode(errors="replace"))
        return False


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def sanitize_contracts(
    records: list[ContractMetadata],
    *,
    activate_compiler: bool = False,
    min_lines: int = 5,
) -> list[ContractMetadata]:
    seen_hashes: set[str] = set()
    clean: list[ContractMetadata] = []

    for record in records:
        path = Path(record.file_path)
        if not path.exists():
            log.debug("Skipping missing file: %s", path)
            continue

        try:
            source = path.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            log.warning("Cannot read %s: %s", path, exc)
            continue

        lines = [line for line in source.splitlines() if line.strip()]
        if len(lines) < min_lines:
            log.debug("Skipping too-short file: %s (%d lines)", path, len(lines))
            continue

        h = _sha256(source)
        if h in seen_hashes:
            log.debug("Duplicate source, skipping: %s", record.contract_id)
            continue
        seen_hashes.add(h)

        if not record.compiler_version:
            record.compiler_version = extract_pragma_version(source)

        if activate_compiler and record.compiler_version:
            concrete = select_concrete_version(record.compiler_version)
            activate_compiler_version(concrete)

        clean.append(record)

    log.info("Sanitisation: %d -> %d contracts.", len(records), len(clean))
    return clean
