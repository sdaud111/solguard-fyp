"""Local HTTP bridge to the existing solguard scan command."""

import argparse
import json
import logging
import os
import queue
import subprocess
import sys
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from urllib.parse import urlsplit

MAX_BODY_BYTES = 1024 * 1024
MAX_GRAPH_BYTES = 2 * 1024 * 1024
DEFAULT_TOOLS = "slither,aderyn,solc"
SCAN_SLOT = Lock()


class ScanHandler(BaseHTTPRequestHandler):
    def _allowed(self):
        return (
            self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"
            and self.headers.get("Origin") in (None, *self.server.allowed_origins)
        )

    def _cors(self):
        origin = self.headers.get("Origin")
        if origin in self.server.allowed_origins:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

    def _reject(self, status, message):
        body = json.dumps({"message": message}).encode()
        self.send_response(status)
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        if self.path != "/api/scan" or not self._allowed():
            return self._reject(403, "Origin or route is not allowed.")
        self.send_response(204)
        self._cors()
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self):
        if not self._allowed():
            return self._reject(403, "Origin is not allowed.")
        if self.path != "/api/scan":
            return self._reject(404, "Scan route not found.")
        if self.headers.get_content_type() != "application/json":
            return self._reject(415, "Send a JSON scan request.")
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self._reject(400, "Invalid Content-Length.")
        if not 0 < size <= MAX_BODY_BYTES:
            return self._reject(413, "Scan request must be between 1 byte and 1 MiB.")
        try:
            payload = json.loads(self.rfile.read(size))
            source = payload.get("source") if isinstance(payload, dict) else None
            if not isinstance(source, str) or not source.strip():
                return self._reject(400, "Provide a Solidity source string.")
            source_bytes = source.encode("utf-8")
        except (ValueError, UnicodeError):
            return self._reject(400, "Invalid JSON or source encoding.")

        if not SCAN_SLOT.acquire(blocking=False):
            return self._reject(409, "Another scan is still running. Try again once it finishes.")
        try:
            self._scan(source_bytes)
        finally:
            SCAN_SLOT.release()

    def _scan(self, source_bytes):
        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        stage_statuses = {}
        disconnected = False

        def emit(event):
            nonlocal disconnected
            if disconnected:
                return
            try:
                self.wfile.write((json.dumps(event) + "\n").encode())
                self.wfile.flush()
            except (ConnectionError, OSError):
                disconnected = True

        def on_stage(stage_id, status, *, details, duration_ms):
            stage_statuses[stage_id] = status
            emit({"type": "stage", "id": stage_id, "status": status,
                  "details": details, "durationMs": duration_ms})

        try:
            with TemporaryDirectory(prefix="solguard-live-") as workspace:
                directory = Path(workspace)
                source_file = directory / "Contract.sol"
                source_file.write_bytes(source_bytes)
                output = directory / "output"

                on_stage("encoder", "skipped", details={
                    "reason": "No trained encoder checkpoint configured for Live Scan.",
                }, duration_ms=None)
                on_stage("analysis", "running", details=None, duration_ms=None)
                run_core(self.server, source_file, output, on_stage)

                on_stage("findings", "running", details=None, duration_ms=None)
                report = json.loads((output / "audit_report.json").read_text(encoding="utf-8-sig"))
                findings = report["findings"]
                tools = report.get("analysis_status", {})
                analysis_details = {
                    tool: {
                        "success": tools.get(tool, {}).get("success") is True,
                        "error": tools.get(tool, {}).get("error") or (
                            "No result returned." if tool not in tools else None
                        ),
                        "findings": sum(finding.get("tool") == tool for finding in findings),
                    }
                    for tool in self.server.tools
                }
                analysis_ok = all(item["success"] for item in analysis_details.values())
                on_stage("analysis", "complete" if analysis_ok else "failed",
                         details=analysis_details, duration_ms=None)

                graphs = report.get("structural_graphs", {})
                representations = {
                    name: with_graph_artifact(output, graphs[name], f"*_{name.lower()}_nx.json")
                    for name in ("AST", "CFG", "DFG") if name in graphs
                }
                structure_ok = len(representations) == 3
                if not structure_ok:
                    representations["error"] = (
                        "Core did not report all structural representations. "
                        "Check the bridge terminal for compiler or graph errors."
                    )
                on_stage("structure", "complete" if structure_ok else "failed",
                         details=representations, duration_ms=None)
                unified = graphs.get("UnifiedCPG")
                graph_status = "complete" if unified else "failed" if structure_ok else "skipped"
                graph_details = (
                    with_graph_artifact(output, unified, "*_unified_ast_cfg_dfg.json")
                    if unified else {"reason": "Core did not report a unified graph."}
                )
                on_stage("graph", graph_status, details=graph_details, duration_ms=None)

                on_stage("findings", "complete", details={"count": len(findings)}, duration_ms=None)
                emit({"type": "complete", "findings": findings,
                      "incomplete": any(status == "failed" for status in stage_statuses.values())})
        except Exception as exc:
            logging.exception("Live scan failed")
            for stage_id, status in list(stage_statuses.items()):
                if status == "running":
                    on_stage(stage_id, "failed", details={"error": str(exc)}, duration_ms=None)
            emit({"type": "error", "message": f"Core could not finish: {exc}"})


def with_graph_artifact(output, counts, pattern):
    """Read the graph before Core's temporary scan directory is removed."""
    artifact = next((output / "graphs").glob(pattern), None)
    if artifact is None:
        return {**counts, "artifactMessage": "Core did not export a graph file."}

    try:
        with artifact.open("rb") as file:
            contents = file.read(MAX_GRAPH_BYTES + 1)
        if len(contents) > MAX_GRAPH_BYTES:
            return {**counts, "artifactMessage": "The graph exceeds the 2 MiB preview limit."}
        return {**counts, "artifact": json.loads(contents), "filename": artifact.name}
    except (ValueError, OSError):
        return {**counts, "artifactMessage": "The exported graph could not be read."}


def run_core(server, source_file, output, on_stage):
    command = [
        str(server.core_python), "-u", "-m", "solguard.cli", "scan", str(source_file),
        "--tools", ",".join(server.tools), "--output-dir", str(output),
    ]
    environment = dict(os.environ, PYTHONIOENCODING="utf-8", NO_COLOR="1", COLUMNS="160")
    core_src = server.core / "src"
    if (core_src / "solguard" / "cli.py").is_file():
        inherited_path = environment.get("PYTHONPATH")
        environment["PYTHONPATH"] = os.pathsep.join(
            [str(core_src), inherited_path] if inherited_path else [str(core_src)]
        )
    logs = queue.Queue()
    last_lines = deque(maxlen=10)

    with subprocess.Popen(
        command, cwd=server.core, env=environment, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
    ) as process:
        def read_logs():
            try:
                for line in process.stdout:
                    logs.put(line.rstrip())
            finally:
                logs.put(None)

        Thread(target=read_logs, daemon=True).start()
        deadline = time.monotonic() + server.scan_timeout
        structure_started = False
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("The scan exceeded the bridge time limit.")
                try:
                    line = logs.get(timeout=remaining)
                except queue.Empty:
                    raise TimeoutError("The scan exceeded the bridge time limit.") from None
                if line is None:
                    break
                if line:
                    last_lines.append(line)
                    logging.info("Core: %s", line)
                if not structure_started and "Extracting Structural Code Property Graphs" in line:
                    structure_started = True
                    on_stage("analysis", "finished", details=None, duration_ms=None)
                    on_stage("structure", "running", details=None, duration_ms=None)
            code = process.wait(timeout=max(0.1, deadline - time.monotonic()))
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

    if code:
        message = " ".join(last_lines)[-600:]
        raise RuntimeError(f"solguard scan exited with code {code}. {message}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--core", type=Path, default=Path(__file__).resolve().parent.parent / "solguard-core")
    parser.add_argument("--python", type=Path, help="Python executable with solguard-core installed.")
    parser.add_argument("--tools", default=DEFAULT_TOOLS, help="Comma-separated Core analyzers.")
    parser.add_argument("--timeout", type=float, default=600, help="Maximum seconds for one scan.")
    parser.add_argument("--origin", action="append", help="Allowed frontend origin. Repeat to allow more.")
    args = parser.parse_args()
    core = args.core.resolve()
    if not core.is_dir():
        parser.error(f"Core folder not found at {core}. Pass --core with its path.")
    windows_python = core / ".venv" / "Scripts" / "python.exe"
    posix_python = core / ".venv" / "bin" / "python"
    default_python = next((path for path in (windows_python, posix_python) if path.is_file()), Path(sys.executable))
    core_python = args.python.absolute() if args.python else default_python
    if not core_python.is_file():
        parser.error(f"Python executable not found at {core_python}.")
    tools = list(dict.fromkeys(tool.strip().lower() for tool in args.tools.split(",") if tool.strip()))
    if not tools or any(tool not in {"slither", "aderyn", "solc", "mythril"} for tool in tools):
        parser.error("Choose analyzers from slither, aderyn, solc, and mythril.")
    if args.timeout <= 0:
        parser.error("--timeout must be positive.")
    origins = args.origin or ["http://localhost:5173", "http://127.0.0.1:5173"]
    for origin in origins:
        url = urlsplit(origin)
        if url.scheme not in {"http", "https"} or url.hostname not in {"localhost", "127.0.0.1"} or url.path or url.query or url.fragment:
            parser.error("--origin must be a loopback web origin without a trailing slash.")

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    with ThreadingHTTPServer(("127.0.0.1", args.port), ScanHandler) as server:
        server.allowed_origins = frozenset(origins)
        server.core = core
        server.core_python = core_python
        server.tools = tools
        server.scan_timeout = args.timeout
        print(f"solGuard Live Scan API listening at http://127.0.0.1:{server.server_port}/api/scan")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
