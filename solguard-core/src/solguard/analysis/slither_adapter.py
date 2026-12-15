"""Converts Slither reports and their source mappings to shared findings."""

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
from typing import Any

from solguard.schemas import (
    AnalysisResult,
    AnalyzerName,
    ConfidenceLevel,
    ContractMetadata,
    Finding,
)
from solguard.schemas.mappings import SLITHER_DETECTOR_TO_SWC as SLITHER_DETECTOR_TO_SWC

log = logging.getLogger(__name__)


SLITHER_IMPACT_TO_CONFIDENCE: dict[str, ConfidenceLevel] = {
    "High": ConfidenceLevel.HIGH,
    "Medium": ConfidenceLevel.MEDIUM,
    "Low": ConfidenceLevel.LOW,
    "Informational": ConfidenceLevel.INFORMATIONAL,
    "Optimization": ConfidenceLevel.INFORMATIONAL,
}


def _extract_lines(element: dict[str, Any]) -> tuple[int, int]:
    sm = element.get("source_mapping", {})
    lines: list[int] = sm.get("lines", [])
    if lines:
        return min(lines), max(lines)
    return 0, 0


def _extract_function(element: dict[str, Any]) -> str:
    if element.get("type") == "function":
        return element.get("name", "")
    return ""


def run_slither(
    record: ContractMetadata,
    *,
    timeout: int = 120,
    extra_args: list[str] | None = None,
) -> AnalysisResult:
    start = time.perf_counter()
    result = AnalysisResult(
        contract_id=record.contract_id,
        file_path=record.file_path,
        analyzer=AnalyzerName.SLITHER,
        compiler_version=record.compiler_version,
    )

    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
        json_output = tmp.name
    Path(json_output).unlink(missing_ok=True)

    slither_bin = shutil.which("slither")
    slither_bin = slither_bin or "slither"

    from solguard.compiler import _win_to_wsl_path, resolve_solc_cmd

    solc_cmd, resolved_target = resolve_solc_cmd(record.file_path, record.compiler_version or None)
    use_wsl = solc_cmd[0] == "wsl"

    if use_wsl and sys.platform == "win32" and shutil.which("wsl"):
        wsl_solc = solc_cmd[1]
        wsl_json = _win_to_wsl_path(json_output)
        cmd = [
            "wsl",
            os.getenv("SOLGUARD_WSL_SLITHER", "slither"),
            resolved_target,
            "--solc",
            wsl_solc,
            "--json",
            wsl_json,
            "--no-fail-pedantic",
        ]
    else:
        cmd = [
            slither_bin,
            record.file_path,
            "--json",
            json_output,
            "--no-fail-pedantic",
        ]
        if solc_cmd[0] != "solc" and solc_cmd[0] != "wsl":
            cmd.extend(["--solc", solc_cmd[0]])

    env = os.environ.copy()
    scripts_dir = str(Path(sys.prefix) / "Scripts")
    if scripts_dir not in env.get("PATH", ""):
        env["PATH"] = f"{scripts_dir}{os.pathsep}{env.get('PATH', '')}"

    if extra_args:
        cmd.extend(extra_args)

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            env=env,
        )
        elapsed = time.perf_counter() - start
        result.elapsed_seconds = round(elapsed, 3)

        if Path(json_output).exists():
            raw_json = Path(json_output).read_text(encoding="utf-8", errors="replace")
            data = json.loads(raw_json) if raw_json.strip() else {}
        else:
            data = {}
            if proc.returncode != 0:
                err_text = proc.stderr.decode("utf-8", errors="replace").strip()
                result.success = False
                result.error_message = err_text or "Slither did not generate output JSON"
                log.debug("Slither execution non-zero without JSON: %s", result.error_message)

    except subprocess.TimeoutExpired:
        result.success = False
        result.error_message = f"Slither timed out after {timeout}s"
        result.elapsed_seconds = timeout
        log.warning("Slither timeout: %s", record.contract_id)
        return result
    except FileNotFoundError:
        result.success = False
        result.error_message = "slither binary not found"
        log.error("slither executable not found on system.")
        return result
    except Exception as exc:
        result.success = False
        result.error_message = str(exc)
        log.error("Slither error on %s: %s", record.contract_id, exc)
        return result
    finally:
        Path(json_output).unlink(missing_ok=True)

    if not isinstance(data, dict) or not (
        isinstance(data.get("results"), dict) and data.get("success", True)
    ):
        result.success = False
        result.error_message = "Missing or invalid slither report"
        return result

    detectors = data.get("results", {}).get("detectors", [])
    for det in detectors:
        swc = SLITHER_DETECTOR_TO_SWC.get(det.get("check", ""), "")
        elements = det.get("elements", [])
        line_start, line_end = (0, 0)
        func_name = ""
        for elem in elements:
            ls, le = _extract_lines(elem)
            if ls:
                line_start, line_end = ls, le
            fn = _extract_function(elem)
            if fn:
                func_name = fn

        impact = det.get("impact", "Low")
        confidence = SLITHER_IMPACT_TO_CONFIDENCE.get(impact, ConfidenceLevel.LOW)

        result.findings.append(
            Finding(
                analyzer=AnalyzerName.SLITHER,
                contract_id=record.contract_id,
                swc_id=swc,
                title=det.get("check", ""),
                description=det.get("description", ""),
                severity=impact,
                confidence=confidence,
                line_start=line_start,
                line_end=line_end,
                function_name=func_name,
                raw=det,
            )
        )

    log.info(
        "Slither: %s -> %d findings in %.1fs",
        record.contract_id,
        len(result.findings),
        result.elapsed_seconds,
    )
    return result
