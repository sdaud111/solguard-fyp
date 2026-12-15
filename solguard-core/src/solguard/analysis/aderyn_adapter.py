"""Converts Aderyn report instances to SolGuard findings."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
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
from solguard.schemas.mappings import ADERYN_DETECTOR_TO_SWC as ADERYN_DETECTOR_TO_SWC

log = logging.getLogger(__name__)


def _severity_to_confidence(severity: str) -> ConfidenceLevel:
    mapping = {
        "high": ConfidenceLevel.HIGH,
        "medium": ConfidenceLevel.MEDIUM,
        "low": ConfidenceLevel.LOW,
        "informational": ConfidenceLevel.INFORMATIONAL,
        "gas": ConfidenceLevel.INFORMATIONAL,
    }
    return mapping.get(severity.lower(), ConfidenceLevel.INFORMATIONAL)


def run_aderyn(
    record: ContractMetadata,
    *,
    timeout: int = 120,
    extra_args: list[str] | None = None,
) -> AnalysisResult:
    start = time.perf_counter()
    result = AnalysisResult(
        contract_id=record.contract_id,
        file_path=record.file_path,
        analyzer=AnalyzerName.ADERYN,
        compiler_version=record.compiler_version,
    )

    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
        json_output = tmp.name
    Path(json_output).unlink(missing_ok=True)

    target_file = Path(record.file_path).resolve()
    target_dir = target_file.parent
    target_name = target_file.name

    use_wsl = False
    if shutil.which("aderyn"):
        bin_cmd = ["aderyn"]
    elif sys.platform == "win32" and shutil.which("wsl"):
        use_wsl = True
        bin_cmd = ["wsl", os.getenv("SOLGUARD_WSL_ADERYN", "aderyn")]
    else:
        result.success = False
        result.error_message = "aderyn binary not found – install via cargo or GitHub releases"
        log.error("aderyn not installed.")
        return result

    if use_wsl:
        cmd = [
            *bin_cmd,
            _to_wsl(target_dir),
            "-i",
            target_name,
            "-o",
            _to_wsl(json_output),
        ]
    else:
        cmd = [
            *bin_cmd,
            str(target_dir),
            "-i",
            target_name,
            "-o",
            str(json_output),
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

        if Path(json_output).exists():
            raw_text = Path(json_output).read_text(encoding="utf-8", errors="replace")
            data = json.loads(raw_text) if raw_text.strip() else {}
        else:
            data = {}
            if proc.returncode != 0:
                result.success = False
                result.error_message = (
                    proc.stderr.strip()
                    or proc.stdout.strip()
                    or f"Aderyn failed with exit code {proc.returncode}"
                )
                log.warning("Aderyn failed on %s: %s", record.contract_id, result.error_message)
                return result

    except subprocess.TimeoutExpired:
        result.success = False
        result.error_message = f"Aderyn timed out after {timeout}s"
        result.elapsed_seconds = timeout
        log.warning("Aderyn timeout: %s", record.contract_id)
        return result
    except FileNotFoundError:
        result.success = False
        result.error_message = "aderyn binary not found – install via cargo or GitHub releases"
        log.error("aderyn not installed.")
        return result
    except json.JSONDecodeError as exc:
        result.success = False
        result.error_message = f"JSON parse error: {exc}"
        return result
    except Exception as exc:
        result.success = False
        result.error_message = str(exc)
        log.error("Aderyn error on %s: %s", record.contract_id, exc)
        return result
    finally:
        Path(json_output).unlink(missing_ok=True)

    if not isinstance(data, dict) or not (
        any(key in data for key in ("high_issues", "low_issues"))
    ):
        result.success = False
        result.error_message = "Missing or invalid aderyn report"
        return result

    for severity_key in ("high_issues", "low_issues"):
        sev_label = "High" if severity_key == "high_issues" else "Low"
        for issue in data.get(severity_key, {}).get("issues", []):
            detector_name = issue.get("detector_name", "")
            swc = ADERYN_DETECTOR_TO_SWC.get(detector_name.lower(), "")
            for instance in issue.get("instances", []):
                lineno = int(instance.get("line_no", 0) or 0)
                result.findings.append(
                    Finding(
                        analyzer=AnalyzerName.ADERYN,
                        contract_id=record.contract_id,
                        swc_id=swc,
                        title=issue.get("title", detector_name),
                        description=issue.get("description", ""),
                        severity=sev_label,
                        confidence=_severity_to_confidence(sev_label),
                        line_start=lineno,
                        line_end=lineno,
                        function_name="",
                        raw=issue,
                    )
                )

    log.info(
        "Aderyn: %s -> %d findings in %.1fs",
        record.contract_id,
        len(result.findings),
        result.elapsed_seconds,
    )
    return result
