"""Collects Solidity compiler diagnostics and supports legacy AST requests."""

from __future__ import annotations

import json
import logging
import re
import subprocess
import time
from typing import Any

from solguard.schemas import (
    AnalysisResult,
    AnalyzerName,
    ConfidenceLevel,
    ContractMetadata,
    Finding,
)

log = logging.getLogger(__name__)


_WARNING_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"integer overflow", re.I), "SWC-101"),
    (re.compile(r"underflow", re.I), "SWC-101"),
    (re.compile(r"selfdestruct", re.I), "SWC-106"),
    (re.compile(r"delegatecall", re.I), "SWC-112"),
    (re.compile(r"reentr", re.I), "SWC-107"),
    (re.compile(r"unchecked.*call", re.I), "SWC-104"),
    (re.compile(r"block\.timestamp|now\b", re.I), "SWC-116"),
    (re.compile(r"tx\.origin", re.I), "SWC-115"),
    (re.compile(r"blockhash|block\.hash", re.I), "SWC-120"),
    (re.compile(r"send\(|transfer\(", re.I), "SWC-104"),
]

_SOLC_WARNING_RE = re.compile(
    r"(?P<file>[^\s:]+):(?P<line>\d+):(?P<col>\d+):\s*(?P<sev>Warning|Error|Info):\s*(?P<msg>.*)"
)


def _classify_warning(message: str) -> str:
    for pattern, swc in _WARNING_PATTERNS:
        if pattern.search(message):
            return swc
    return ""


def get_ast_json(
    file_path: str,
    *,
    pragma: str | None = None,
    timeout: int = 60,
) -> dict[str, Any]:
    from solguard.compiler import resolve_solc_cmd

    cmd_prefix, target_arg = resolve_solc_cmd(file_path, pragma)
    cmd = [*cmd_prefix, "--ast-compact-json", target_arg]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            text=True,
        )

        stdout = proc.stdout
        brace_idx = stdout.find("{")
        if brace_idx >= 0:
            return json.loads(stdout[brace_idx:])
        return {}
    except FileNotFoundError:
        log.warning("solc not found; AST extraction skipped.")
        return {}
    except Exception as exc:
        log.debug("AST extraction failed for %s: %s", file_path, exc)
        return {}


def run_solc(
    record: ContractMetadata,
    *,
    timeout: int = 60,
    extra_args: list[str] | None = None,
) -> AnalysisResult:
    start = time.perf_counter()
    result = AnalysisResult(
        contract_id=record.contract_id,
        file_path=record.file_path,
        analyzer=AnalyzerName.SOLC,
        compiler_version=record.compiler_version,
    )

    from solguard.compiler import resolve_solc_cmd

    cmd_prefix, target_arg = resolve_solc_cmd(record.file_path, record.compiler_version)
    cmd = [*cmd_prefix, "--combined-json", "abi", target_arg]
    if extra_args:
        cmd.extend(extra_args)

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            text=True,
        )
        elapsed = time.perf_counter() - start
        result.elapsed_seconds = round(elapsed, 3)

        if proc.returncode:
            result.success = False
            result.error_message = proc.stderr.strip() or "Compiler failed"
        output = proc.stdout + proc.stderr

    except subprocess.TimeoutExpired:
        result.success = False
        result.error_message = f"solc timed out after {timeout}s"
        result.elapsed_seconds = timeout
        log.warning("solc timeout: %s", record.contract_id)
        return result
    except FileNotFoundError:
        result.success = False
        result.error_message = "solc binary not found"
        log.error("solc not installed.")
        return result
    except Exception as exc:
        result.success = False
        result.error_message = str(exc)
        return result

    for line in output.splitlines():
        m = _SOLC_WARNING_RE.match(line.strip())
        if not m:
            continue
        sev = m.group("sev")
        if sev == "Info":
            continue
        msg = m.group("msg")
        lineno = int(m.group("line") or 0)
        swc = _classify_warning(msg)
        confidence = ConfidenceLevel.HIGH if sev == "Error" else ConfidenceLevel.LOW

        result.findings.append(
            Finding(
                analyzer=AnalyzerName.SOLC,
                contract_id=record.contract_id,
                swc_id=swc,
                title=f"solc {sev}",
                description=msg,
                severity=sev,
                confidence=confidence,
                line_start=lineno,
                line_end=lineno,
                function_name="",
                raw={"line": line},
            )
        )

    log.info(
        "solc: %s -> %d findings in %.1fs",
        record.contract_id,
        len(result.findings),
        result.elapsed_seconds,
    )
    return result
