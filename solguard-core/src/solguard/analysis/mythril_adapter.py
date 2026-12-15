"""Translates Mythril JSON responses into per-contract analysis results."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from solguard.compiler import _win_to_wsl_path as _to_wsl
from solguard.schemas import (
    AnalysisResult,
    AnalyzerName,
    ConfidenceLevel,
    ContractMetadata,
    Finding,
)

log = logging.getLogger(__name__)


MYTHRIL_SEVERITY_TO_CONFIDENCE: dict[str, ConfidenceLevel] = {
    "High": ConfidenceLevel.HIGH,
    "Medium": ConfidenceLevel.MEDIUM,
    "Low": ConfidenceLevel.LOW,
}


def run_mythril(
    record: ContractMetadata,
    *,
    timeout: int = 180,
    execution_timeout: int = 90,
    extra_args: list[str] | None = None,
) -> AnalysisResult:
    start = time.perf_counter()
    result = AnalysisResult(
        contract_id=record.contract_id,
        file_path=record.file_path,
        analyzer=AnalyzerName.MYTHRIL,
        compiler_version=record.compiler_version,
    )

    target_file = Path(record.file_path).resolve()
    use_wsl = False

    if shutil.which("myth"):
        bin_cmd = ["myth"]
    elif sys.platform == "win32" and shutil.which("wsl"):
        use_wsl = True
        bin_cmd = ["wsl", os.getenv("SOLGUARD_WSL_MYTH", "myth")]
    else:
        result.success = False
        result.error_message = "myth binary not found - install mythril"
        log.error("myth not installed.")
        return result

    target_path = _to_wsl(target_file) if use_wsl else str(target_file)

    cmd = [
        *bin_cmd,
        "analyze",
        target_path,
        "-o",
        "json",
        "--execution-timeout",
        str(execution_timeout),
    ]
    if extra_args:
        cmd.extend(extra_args)

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        elapsed = time.perf_counter() - start
        result.elapsed_seconds = round(elapsed, 3)

        stdout = proc.stdout.strip()
        if not stdout:
            result.success = False
            result.error_message = proc.stderr.strip() or "Missing Mythril report"
            return result
        try:
            data = json.loads(stdout)
        except json.JSONDecodeError:
            left = stdout.find("{")
            right = stdout.rfind("}")
            if left != -1 and right != -1:
                data = json.loads(stdout[left : right + 1])
            else:
                result.success = False
                result.error_message = f"Failed to parse Mythril output: {stdout[:200]}"
                return result

    except subprocess.TimeoutExpired:
        result.success = False
        result.error_message = f"Mythril timed out after {timeout}s"
        result.elapsed_seconds = timeout
        log.warning("Mythril timeout: %s", record.contract_id)
        return result
    except FileNotFoundError:
        result.success = False
        result.error_message = "myth binary not found - install mythril"
        log.error("myth not installed.")
        return result
    except json.JSONDecodeError as exc:
        result.success = False
        result.error_message = f"JSON parse error: {exc}"
        log.error("Mythril JSON parse error on %s: %s", record.contract_id, exc)
        return result
    except Exception as exc:
        result.success = False
        result.error_message = str(exc)
        log.error("Mythril error on %s: %s", record.contract_id, exc)
        return result

    if not data.get("success", True):
        result.success = False
        result.error_message = data.get("error", "unknown mythril error")
        return result

    if not isinstance(data, dict) or not (isinstance(data.get("issues"), list)):
        result.success = False
        result.error_message = "Missing or invalid mythril report"
        return result
    for issue in data.get("issues", []):
        swc_num = str(issue.get("swc-id", "")).strip()
        swc_id = f"SWC-{swc_num}" if swc_num else ""
        severity = issue.get("severity", "Low")
        lineno = int(issue.get("lineno", 0) or 0)

        result.findings.append(
            Finding(
                analyzer=AnalyzerName.MYTHRIL,
                contract_id=record.contract_id,
                swc_id=swc_id,
                title=issue.get("title", ""),
                description=issue.get("description", ""),
                severity=severity,
                confidence=MYTHRIL_SEVERITY_TO_CONFIDENCE.get(severity, ConfidenceLevel.MEDIUM),
                line_start=lineno,
                line_end=lineno,
                function_name="",
                raw=issue,
            )
        )

    log.info(
        "Mythril: %s -> %d findings in %.1fs",
        record.contract_id,
        len(result.findings),
        result.elapsed_seconds,
    )
    return result
