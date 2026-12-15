import { useEffect, useMemo, useRef, useState } from "react";
import {
  FiCheckCircle, FiChevronLeft, FiChevronRight, FiCircle, FiFolderPlus,
  FiLoader, FiMinusCircle, FiPlay, FiSquare, FiTerminal, FiXCircle,
} from "react-icons/fi";
import BinaryBackground from "../components/BinaryBackground";

const keywords = new Set(
  "abstract address as assembly bool break bytes calldata case catch constant constructor continue contract delete do else emit enum error event external fallback false for function if immutable import indexed interface internal is library mapping memory modifier new override payable pragma private public pure receive return returns revert solidity storage string struct true try type unchecked using view virtual while".split(" ")
);

const panel = "rounded-2xl border border-white/10 bg-[#101c21]/[0.60]";
const iconButton = "inline-flex min-h-10 min-w-10 items-center justify-center gap-2 rounded-lg border border-white/10 px-3 text-sm text-slate-200 hover:bg-white/10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#43d9bd] disabled:cursor-not-allowed disabled:opacity-40";
const codeStyle = "m-0 whitespace-pre border-0 font-mono text-sm leading-6 [tab-size:4]";
function highlight(source) {
  const tokens = source.split(
    /(\/\*[\s\S]*?(?:\*\/|$)|\/\/[^\n]*|"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?|\b(?:0x[\da-fA-F]+|\d+)\b|\b[A-Za-z_]\w*\b)/g
  );
  return tokens.map((token, index) => {
    let color;
    if (token.startsWith("//") || token.startsWith("/*")) color = "#8da89d";
    else if (token.startsWith('"') || token.startsWith("'")) color = "#a7e29d";
    else if (/^\d/.test(token)) color = "#f3c894";
    else if (keywords.has(token) || /^(u?int\d*|bytes\d+)$/.test(token)) color = "#c7a8fa";

    return color ? <span key={index} style={{ color }}>{token}</span> : token;
  });
}

const pipeline = [
  {
    id: "analysis", label: "Analysis", output: "Source inspection",
    description: "Run the configured analyzers and review each tool’s result.",
  },
  {
    id: "structure", label: "Structural Representations", output: "Structural summary",
    description: "Represent the contract’s declarations and control flow.",
  },
  {
    id: "graph", label: "Unified Graph", output: "Graph relationships",
    description: "Combine structural relationships into a graph for the encoder.",
  },
  {
    id: "encoder", label: "Encoder", output: "Encoding summary",
    description: "Convert the graph into features for the findings stage.",
  },
  {
    id: "findings", label: "Findings", output: "Contract assessment",
    description: "Review the final assessment and any findings returned by the scan.",
  },
];

const checkpoint = {
  pending: { icon: FiCircle, label: "Pending", color: "text-slate-400" },
  running: { icon: FiLoader, label: "Running", color: "text-amber-300" },
  finished: { icon: FiCircle, label: "Awaiting result", color: "text-slate-300" },
  complete: { icon: FiCheckCircle, label: "Complete", color: "text-[#43d9bd]" },
  failed: { icon: FiXCircle, label: "Failed", color: "text-rose-300" },
  canceled: { icon: FiSquare, label: "Canceled", color: "text-slate-400" },
  skipped: { icon: FiMinusCircle, label: "Skipped", color: "text-slate-400" },
};

const endpoint = import.meta.env?.VITE_SCAN_URL || "http://127.0.0.1:8787/api/scan";

async function readEvents(response, onEvent) {
  if (!response.ok) {
    const info = await response.json().catch(() => null);
    throw new Error(info?.message || `Scan API returned HTTP ${response.status}.`);
  }
  if (!response.body || !response.headers.get("content-type")?.includes("application/x-ndjson")) {
    throw new Error("Expected a scan event stream from solGuard Core.");
  }

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  let completed = false;

  function dispatch(line) {
    if (!line.trim()) return;
    const event = JSON.parse(line);
    if (event.type === "error") throw new Error(event.message || "Core could not finish the scan.");
    onEvent(event);
    completed = event.type === "complete";
  }

  try {
    while (!completed) {
      const { done, value } = await reader.read();
      if (done) {
        dispatch(pending);
        break;
      }
      pending += value;
      const lines = pending.split("\n");
      pending = lines.pop();
      for (const line of lines) {
        dispatch(line);
        if (completed) break;
      }
    }
    if (!completed) throw new Error("The scan connection closed before the results arrived.");
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

const graphPreviewLimit = 25;

function downloadGraph(graph) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(graph.artifact, null, 2)], { type: "application/json" })
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = graph.filename || "graph.json";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const diagramLimit = 100;
const nodeWidth = 166;
const nodeHeight = 48;
const columnStep = 198;
const rowStep = 106;
const diagramPadding = 24;

const graphColors = {
  AST: "#43d9bd",
  CFG: "#93c5fd",
  DFG: "#c4b5fd",
};

function graphLayout(raw, graphName) {
  const unified = Array.isArray(raw.edge_index);
  const rawNodes = unified
    ? (raw.nodes || raw.node_text || []).slice(0, diagramLimit).map((node, index) => {
        const view = ["ast", "cfg", "dfg"].find((name) => node?.[name]);
        return {
          id: index,
          label: node?.[view]?.label || raw.node_text?.[index] || `Node ${index}`,
          type: view?.toUpperCase() || "Unified",
        };
      })
    : (raw.nodes || []).slice(0, diagramLimit).map((node) => ({
        id: node.id,
        label: node.label || node.node_type || String(node.id),
        type: graphName,
      }));
  const byId = new Map(rawNodes.map((node) => [node.id, node]));
  const incoming = new Map(rawNodes.map(({ id }) => [id, 0]));
  const outgoing = new Map(rawNodes.map(({ id }) => [id, []]));

  const rawEdges = unified
    ? raw.edge_index[0].map((from, index) => ({
        from,
        to: raw.edge_index[1][index],
        kind: raw.relation_names?.[raw.edge_type?.[index]],
      }))
    : (raw.links || []).map(({ source, target, edge_type }) => ({
        from: source, to: target, kind: edge_type,
      }));
  const edges = rawEdges.filter(({ from, to }) => byId.has(from) && byId.has(to));
  for (const { from, to } of edges) {
    if (from === to) continue;
    incoming.set(to, incoming.get(to) + 1);
    outgoing.get(from).push(to);
  }

  const rows = [];
  const placed = new Set();
  let frontier = rawNodes.filter(({ id }) => incoming.get(id) === 0).map(({ id }) => id);
  while (placed.size < rawNodes.length) {
    if (!frontier.length) {
      frontier = [rawNodes.find(({ id }) => !placed.has(id)).id];
    }
    for (const id of frontier) placed.add(id);
    for (let offset = 0; offset < frontier.length; offset += 5) {
      rows.push(frontier.slice(offset, offset + 5));
    }
    frontier = [...new Set(frontier.flatMap((id) => outgoing.get(id)))].filter((id) => !placed.has(id));
  }

  const columns = Math.max(1, ...rows.map((row) => row.length));
  const width = columns * columnStep - (columnStep - nodeWidth) + diagramPadding * 2;
  const height = Math.max(1, rows.length) * rowStep - (rowStep - nodeHeight) + diagramPadding * 2;
  const positions = new Map();
  rows.forEach((row, rowIndex) => {
    const rowWidth = row.length * columnStep - (columnStep - nodeWidth);
    row.forEach((id, columnIndex) => {
      positions.set(id, {
        ...byId.get(id),
        x: (width - rowWidth) / 2 + columnIndex * columnStep,
        y: diagramPadding + rowIndex * rowStep,
      });
    });
  });
  return { positions, edges, width, height };
}

function drawGraph(canvas, layout) {
  const { positions, edges, width, height } = layout;
  // Constrain the backing bitmap for deep graphs while keeping the displayed size.
  const scale = Math.min(window.devicePixelRatio || 1, 2, 4096 / Math.max(width, height));
  canvas.width = Math.ceil(width * scale);
  canvas.height = Math.ceil(height * scale);
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.scale(scale, scale);
  ctx.font = "12px ui-monospace, monospace";

  for (const edge of edges) {
    const from = positions.get(edge.from);
    const to = positions.get(edge.to);
    const x = from.x + nodeWidth / 2;
    const y = from.y + nodeHeight;
    const tx = to.x + nodeWidth / 2;
    const ty = to.y;
    const color = graphColors[edge.kind?.split(".")[0]?.toUpperCase()] || "#548b89";
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.moveTo(x, y);
    if (ty > y) {
      const midpoint = (y + ty) / 2;
      ctx.bezierCurveTo(x, midpoint, tx, midpoint, tx, ty);
    } else {
      const side = Math.min(width - 8, Math.max(from.x, to.x) + nodeWidth + 12);
      const lead = edge.from === edge.to ? 12 : 18;
      ctx.bezierCurveTo(side, y + lead, side, ty - lead, tx, ty);
    }
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(tx, ty - 1);
    ctx.lineTo(tx - 4, ty - 8);
    ctx.lineTo(tx + 4, ty - 8);
    ctx.closePath();
    ctx.fill();
  }

  for (const { id, label, type, x, y } of positions.values()) {
    const color = graphColors[type?.toUpperCase()] || graphColors.AST;
    ctx.beginPath();
    ctx.roundRect(x, y, nodeWidth, nodeHeight, 8);
    ctx.fillStyle = "#101e24";
    ctx.fill();
    ctx.strokeStyle = color;
    ctx.stroke();
    ctx.fillStyle = color;
    ctx.fillText(`${type} · ${id}`.slice(0, 22), x + 10, y + 17, nodeWidth - 20);
    ctx.fillStyle = "#e2e8f0";
    const title = String(label).replace(/\s+/g, " ").trim();
    ctx.fillText(title.length > 20 ? `${title.slice(0, 19)}…` : title, x + 10, y + 35, nodeWidth - 20);
  }
}

function GraphDiagram({ raw, graphName, totalNodes }) {
  const canvas = useRef(null);
  const [zoom, setZoom] = useState(1);
  const layout = useMemo(() => graphLayout(raw, graphName), [raw, graphName]);

  useEffect(() => {
    if (canvas.current) drawGraph(canvas.current, layout);
  }, [layout]);

  if (!layout.positions.size) {
    return <p className="text-sm text-slate-300">This graph contains no nodes.</p>;
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-slate-300">
          {layout.positions.size} of {totalNodes ?? layout.positions.size} nodes · {layout.edges.length} edges shown
        </p>
        <div role="group" aria-label="Graph zoom" className="flex items-center gap-1.5">
          <button type="button" className={iconButton} aria-label="Zoom out" disabled={zoom <= 0.5} onClick={() => setZoom((value) => Math.max(0.5, value - 0.25))}>−</button>
          <button type="button" className={iconButton} aria-label="Reset zoom" onClick={() => setZoom(1)}>{Math.round(zoom * 100)}%</button>
          <button type="button" className={iconButton} aria-label="Zoom in" disabled={zoom >= 2} onClick={() => setZoom((value) => Math.min(2, value + 0.25))}>+</button>
        </div>
      </div>
      <div
        tabIndex={0}
        role="region"
        aria-label={`${graphName} diagram. Scroll to explore the graph.`}
        className="max-h-[34rem] overflow-auto rounded-xl border border-[#43d9bd]/20 bg-[#080f16] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#43d9bd]"
        style={{ backgroundImage: "radial-gradient(#264048 1px, transparent 1px)", backgroundSize: "18px 18px" }}
      >
        <canvas
          ref={canvas}
          aria-hidden="true"
          className="mx-auto block max-w-none"
          style={{ width: layout.width * zoom, height: layout.height * zoom }}
        />
      </div>
    </div>
  );
}

function GraphInspection({ graph, graphName }) {
  const [expanded, setExpanded] = useState(false);
  const raw = graph.artifact;
  if (!raw) {
    return graph.artifactMessage && <p className="mt-3 text-sm text-slate-300">{graph.artifactMessage}</p>;
  }

  const unified = Array.isArray(raw.edge_index);
  const nodes = unified ? (raw.node_text || []) : (raw.nodes || []);
  const sources = raw.edge_index?.[0] || [];
  const links = raw.links || [];
  const edges = unified ? sources : links;

  return (
    <details onToggle={(event) => setExpanded(event.currentTarget.open)} className="mt-3 border-t border-white/10 pt-3">
      <summary className="cursor-pointer text-sm font-medium text-[#43d9bd]">Inspect graph</summary>
      <div className="mt-3 space-y-4">
        {expanded && <GraphDiagram raw={raw} graphName={graphName} totalNodes={graph.nodes} />}
        <button type="button" onClick={() => downloadGraph(graph)} className={iconButton}>Download JSON</button>
        <div className="space-y-3">
          <div>
            <p className="mb-1 text-xs font-semibold text-slate-300">
              Nodes · {Math.min(nodes.length, graphPreviewLimit)} of {nodes.length}
            </p>
            <ul className="max-h-52 space-y-1 overflow-auto rounded-lg bg-black/20 p-3 font-mono text-xs text-slate-300">
              {nodes.slice(0, graphPreviewLimit).map((node, index) => (
                <li key={index} className="break-words">
                  <span className="text-[#43d9bd]">{unified ? index : node.id}</span>
                  {" · "}{unified ? node : (node.label || node.node_type)}
                </li>
              ))}
            </ul>
          </div>
          <div>
            <p className="mb-1 text-xs font-semibold text-slate-300">
              Edges · {Math.min(edges.length, graphPreviewLimit)} of {edges.length}
            </p>
            <ul className="max-h-52 space-y-1 overflow-auto rounded-lg bg-black/20 p-3 font-mono text-xs text-slate-300">
              {edges.slice(0, graphPreviewLimit).map((edge, index) => (
                <li key={index} className="break-words">
                  {unified ? edge : edge.source} → {unified ? raw.edge_index[1]?.[index] : edge.target}
                  {" · "}{unified ? `Type ${raw.edge_type?.[index] ?? "—"}` : edge.edge_type}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </details>
  );
}

function StageDetails({ stageId, details, findings, jumpToLine }) {
  if (stageId === "findings") {
    if (!findings) return null;
    if (!findings.length) return <p className="mt-4 text-sm text-slate-300">The analyzers returned no findings.</p>;
    return (
      <ul className="mt-5 max-h-[32rem] space-y-3 overflow-auto">
        {findings.map((finding, index) => (
          <li key={index} className="rounded-lg border border-white/10 p-4">
            <p className="font-mono text-xs text-[#43d9bd]">
              {[finding.severity || "Unspecified severity", finding.tool, finding.swc_id].filter(Boolean).join(" · ")}
            </p>
            <h4 className="mt-2 text-sm font-semibold">{finding.title}</h4>
            {finding.description && <p className="mt-2 whitespace-pre-wrap break-words text-sm leading-6 text-slate-300">{finding.description}</p>}
            {finding.line_start > 0 && (
              <button type="button" onClick={() => jumpToLine(finding.line_start)} className="mt-3 rounded text-sm text-[#43d9bd] hover:underline focus-visible:outline focus-visible:outline-2">
                Go to line {finding.line_start}
              </button>
            )}
          </li>
        ))}
      </ul>
    );
  }

  if (!details) return null;
  if (stageId !== "structure" && (details.error || details.reason)) {
    return <p className="mt-4 break-words text-sm text-slate-300">{details.error || details.reason}</p>;
  }
  if (stageId === "analysis") {
    return (
      <ul className="mt-5 divide-y divide-white/10">
        {Object.entries(details).map(([tool, result]) => (
          <li key={tool} className="py-3 text-sm">
            <div className="flex flex-wrap justify-between gap-2">
              <span className="font-medium">{tool}</span>
              <span className={result.success ? "text-[#43d9bd]" : "text-rose-300"}>
                {result.success ? "Complete" : "Failed"} · {result.findings} findings
              </span>
            </div>
            {result.error && <p className="mt-2 break-words text-slate-300">{result.error}</p>}
          </li>
        ))}
      </ul>
    );
  }

  const graphs = stageId === "graph" ? { "Unified CPG": details } : details;
  return (
    <>
      {details.error && <p className="mt-4 break-words text-sm text-rose-300">{details.error}</p>}
      <div className="mt-5 grid items-start gap-3">
        {Object.entries(graphs).filter(([label]) => label !== "error").map(([label, graph]) => (
          <article key={label} className="min-w-0 rounded-lg border border-white/10 p-4">
            <h4 className="text-sm font-semibold">{label}</h4>
            <p className="mt-1 font-mono text-xs text-slate-300">{graph.nodes} nodes · {graph.edges} edges</p>
            <GraphInspection graph={graph} graphName={label} />
          </article>
        ))}
      </div>
    </>
  );
}

function PipelineResults({ stages, selected, status, findings, onSelect, resultsRef, jumpToLine }) {
  const stage = pipeline[selected];
  const stageResult = stages[stage.id];
  const viewState = checkpoint[stageResult?.status || "pending"];
  const contractIssue = Boolean(findings?.length);
  const VerdictIcon = contractIssue ? FiXCircle : FiCheckCircle;

  return (
    <section
      ref={resultsRef}
      aria-labelledby="scan-pipeline-heading"
      className={`${panel} mt-8 scroll-mt-24 p-5 sm:p-7`}
    >
      <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h2 id="scan-pipeline-heading" className="text-xl font-semibold">Scan pipeline</h2>
        <div className="flex flex-wrap items-center gap-3">
          {status === "complete" && (
            <span className={`inline-flex items-center gap-2 text-sm font-semibold ${contractIssue ? "text-rose-300" : "text-[#43d9bd]"}`}>
              <VerdictIcon aria-hidden="true" />
              {contractIssue ? "Contract issue detected" : "No issues flagged"}
            </span>
          )}
          {(status === "failed" || status === "incomplete") && (
            <span className="inline-flex items-center gap-2 text-sm font-semibold text-amber-300">
              <FiXCircle aria-hidden="true" /> {status === "incomplete" ? "Scan incomplete" : "Scan failed"}
            </span>
          )}
        </div>
      </header>

      <ol className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
        {pipeline.map(({ id, label }, index) => {
          const state = stages[id]?.status || "pending";
          const { icon: Icon, label: stateLabel, color } = checkpoint[state];
          return (
            <li key={id} className="min-w-0">
              <button
                type="button"
                aria-current={selected === index ? "step" : undefined}
                aria-controls="solguard-stage-result"
                onClick={() => onSelect(index)}
                className={`flex h-full w-full items-center gap-3 rounded-xl border p-3 text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#43d9bd] ${selected === index ? "border-[#43d9bd]/60 bg-[#43d9bd]/10" : "border-white/10 bg-black/15 hover:bg-white/5"}`}
              >
                <Icon aria-hidden="true" className={`shrink-0 text-lg ${color} ${state === "running" ? "motion-safe:animate-spin" : ""}`} />
                <span>
                  <span className="block text-sm font-semibold">{label}</span>
                  <span className={`mt-1 block font-mono text-xs ${color}`}>{stateLabel}</span>
                </span>
              </button>
            </li>
          );
        })}
      </ol>

      <div id="solguard-stage-result" className="mt-6 rounded-xl border border-white/10 bg-[#080f16]/70 p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-lg font-semibold">{stage.output}</h3>
          <span role="status" className={`font-mono text-xs ${viewState.color}`}>{stage.label} · {viewState.label}{Number.isFinite(stageResult?.durationMs) ? ` · ${stageResult.durationMs} ms` : ""}</span>
        </div>
        <p className="mt-2 text-sm leading-6 text-slate-300">{stage.description}</p>

        <StageDetails stageId={stage.id} details={stageResult?.details} findings={findings} jumpToLine={jumpToLine} />
        {viewState === checkpoint.running && (
          <p className="mt-4 text-sm text-slate-400">Waiting for this stage’s output…</p>
        )}
        {viewState === checkpoint.pending && (
          <p className="mt-4 text-sm text-slate-400">This stage hasn’t started.</p>
        )}

        <div className="mt-6 flex items-center justify-between gap-3 border-t border-white/10 pt-4">
          <button type="button" disabled={selected === 0} onClick={() => onSelect(selected - 1)} className={iconButton}>
            <FiChevronLeft aria-hidden="true" /> Previous
          </button>
          <span className="text-xs text-slate-400">{selected + 1} / {pipeline.length}</span>
          <button type="button" disabled={selected === pipeline.length - 1} onClick={() => onSelect(selected + 1)} className={iconButton}>
            Next <FiChevronRight aria-hidden="true" />
          </button>
        </div>
      </div>
    </section>
  );
}

export default function LiveScan() {
  const [source, setSource] = useState("");
  const [filename, setFilename] = useState("Contract.sol");
  const [active, setActive] = useState(0);
  const [selected, setSelected] = useState(0);
  const [follow, setFollow] = useState(true);
  const [stages, setStages] = useState({});
  const [findings, setFindings] = useState(null);
  const [status, setStatus] = useState("idle");
  const [error, setError] = useState("");
  const [uploading, setUploading] = useState(false);

  const editor = useRef(null);
  const preview = useRef(null);
  const gutter = useRef(null);
  const fileInput = useRef(null);
  const results = useRef(null);
  const request = useRef(null);
  const coloredSource = useMemo(() => highlight(source), [source]);
  const lines = useMemo(() => source.split("\n"), [source]);
  const busy = status === "scanning";
  const showResults = status !== "idle";

  useEffect(() => () => request.current?.abort(), []);

  useEffect(() => {
    if (!busy) return;

    const frame = window.requestAnimationFrame(() => {
      const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      results.current?.scrollIntoView({
        block: "start",
        behavior: reduceMotion ? "instant" : "smooth",
      });
    });

    return () => window.cancelAnimationFrame(frame);
  }, [busy]);

  function resetResults() {
    setActive(0);
    setSelected(0);
    setFollow(true);
    setStages({ encoder: { status: "skipped", details: { reason: "No trained encoder checkpoint configured for Live Scan." } } });
    setFindings(null);
    setStatus("idle");
    setError("");
  }

  function syncScroll() {
    const { scrollTop, scrollLeft } = editor.current;
    preview.current.style.transform = `translate(${-scrollLeft}px, ${-scrollTop}px)`;
    gutter.current.style.transform = `translateY(${-scrollTop}px)`;
  }

  async function openFile(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;

    if (!/\.sol$/i.test(file.name)) {
      setError("Choose a Solidity file with a .sol extension.");
      return;
    }

    setUploading(true);
    setError("");
    try {
      const content = await file.text();
      setFilename(file.name);
      setSource(content.replace(/\r\n?/g, "\n"));
      resetResults();
      editor.current.scrollTo(0, 0);
      syncScroll();
      editor.current.focus();
    } catch {
      setError("The selected file could not be opened.");
    } finally {
      setUploading(false);
    }
  }

  function jumpToLine(line) {
    if (line < 1 || line > lines.length) return;
    const offset = lines.slice(0, line - 1).reduce((total, text) => total + text.length + 1, 0);
    const field = editor.current;
    field.focus();
    field.setSelectionRange(offset, offset + lines[line - 1].length);
    field.scrollTop = Math.max(0, (line - 1) * 24 - field.clientHeight / 3);
    field.scrollLeft = 0;
    syncScroll();
  }

  async function runScan() {
    if (request.current || uploading || !source.trim()) return;
    const controller = new AbortController();
    request.current = controller;
    resetResults();
    setStatus("scanning");

    try {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/x-ndjson" },
        body: JSON.stringify({ source }),
        signal: controller.signal,
      });
      await readEvents(response, (event) => {
        if (event.type === "stage" && Object.hasOwn(checkpoint, event.status)) {
          const index = pipeline.findIndex(({ id }) => id === event.id);
          if (index < 0) return;
          setStages((previous) => ({ ...previous, [event.id]: event }));
          if (event.status === "running" || event.status === "failed") setActive(index);
        }
        if (event.type === "complete") {
          setFindings(event.findings);
          setStatus(event.incomplete ? "incomplete" : "complete");
        }
      });
    } catch (cause) {
      const aborted = controller.signal.aborted;
      setStatus(aborted ? "canceled" : "failed");
      setStages((previous) => Object.fromEntries(
        Object.entries(previous).map(([id, stage]) => [
          id,
          stage.status === "running" ? { ...stage, status: aborted ? "canceled" : "failed" } : stage,
        ])
      ));
      if (!aborted) setError(cause instanceof Error ? cause.message : "Could not contact solGuard Core.");
    } finally {
      request.current = null;
    }
  }

  const statusMessage = {
    idle: "Ready to scan",
    scanning: "Scan in progress",
    complete: "Scan complete",
    incomplete: "Scan incomplete",
    canceled: "Stopped waiting for Core",
    failed: "Scan failed",
  }[status];

  return (
    <div className="relative isolate min-h-[85vh] text-white">
      <BinaryBackground color="#43d9bd" spacing={20} radius={200} />
      <div className="relative z-10 mx-auto max-w-[100rem] px-4 py-10 sm:px-8 lg:py-14">
        <header className="mb-7">
          <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">Live Scan</h1>
          <p className="mt-2 text-sm text-slate-300">Paste Solidity code or open a .sol file. Run a scan to see each stage as solGuard Core processes the contract.</p>
        </header>

        {error && (
          <p role="alert" className="mb-5 rounded-xl border border-rose-300/25 bg-rose-950/40 p-4 text-sm text-rose-200">
            {error}
          </p>
        )}

        <div>
          <section aria-label="Solidity editor" className={`${panel} min-w-0 overflow-hidden`}>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 px-4 py-3">
              <div className="flex min-w-0 items-center gap-2 font-mono text-sm text-slate-200">
                <FiTerminal aria-hidden="true" className="shrink-0 text-[#43d9bd]" />
                <span className="truncate" title={filename}>{filename}</span>
              </div>
              <div className="flex items-center gap-2" role="group" aria-label="Editor actions">
                <input ref={fileInput} type="file" accept=".sol" hidden onChange={openFile} />
                <button type="button" title="Open Solidity file" aria-label="Open Solidity file" disabled={busy || uploading} onClick={() => fileInput.current.click()} className={iconButton}>
                  <FiFolderPlus aria-hidden="true" />
                </button>
                {busy && (
                  <button type="button" title="Stop waiting (Core may still be running)" aria-label="Stop waiting for Core" onClick={() => request.current?.abort()} className={iconButton}>
                    <FiSquare aria-hidden="true" />
                  </button>
                )}
                <button
                  type="button"
                  title="Run scan"
                  disabled={busy || uploading || !source.trim()}
                  onClick={runScan}
                  className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-[#43d9bd] px-4 text-sm font-semibold text-[#062822] hover:bg-[#70e6cf] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#43d9bd] disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <FiPlay aria-hidden="true" /> {busy ? "Scanning…" : "Run Scan"}
                </button>
              </div>
            </div>

            <div className="grid h-[68vh] min-h-[20rem] grid-cols-[3.5rem_minmax(0,1fr)] bg-[#080f16]/80">
              <div aria-hidden="true" className="overflow-hidden border-r border-white/5 pt-4 text-right text-slate-400">
                <div ref={gutter} className={codeStyle}>
                  {lines.map((_, index) => (
                    <div key={index} className="pr-3">{index + 1}</div>
                  ))}
                </div>
              </div>
              <div className="relative min-w-0 overflow-hidden">
                <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden p-4">
                  <pre ref={preview} className={`${codeStyle} text-slate-200`}>{coloredSource}{"\n"}</pre>
                </div>
                <textarea
                  aria-label="Solidity source code"
                  ref={editor}
                  value={source}
                  readOnly={busy || uploading}
                  wrap="off"
                  spellCheck={false}
                  autoCapitalize="none"
                  autoComplete="off"
                  placeholder="Paste a Solidity contract here…"
                  onScroll={syncScroll}
                  onChange={(event) => {
                    setSource(event.target.value);
                    resetResults();
                  }}
                  className={`${codeStyle} absolute inset-0 h-full w-full resize-none overflow-auto bg-transparent p-4 text-transparent caret-[#43d9bd] outline-none placeholder:text-slate-400 selection:bg-teal-300/25 focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-[#43d9bd]/50`}
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/10 px-4 py-3 font-mono text-xs text-slate-300">
              <span>Solidity · {lines.length} {lines.length === 1 ? "line" : "lines"}</span>
              <span role="status">{statusMessage}</span>
            </div>
          </section>
        </div>

        {showResults && (
          <PipelineResults
            stages={stages}
            selected={follow ? active : selected}
            status={status}
            findings={findings}
            jumpToLine={jumpToLine}
            resultsRef={results}
            onSelect={(index) => {
              setFollow(false);
              setSelected(index);
            }}
          />
        )}
      </div>
    </div>
  );
}
