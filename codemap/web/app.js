"use strict";
/* codemap viewer. Data comes from the Python scanner; see docs/json-format.md. */
const DATA = __CODEMAP_DATA__;
const $ = id => document.getElementById(id);
const FLOWS = DATA.flows || [];
const DIFF = DATA.diff || null;
const SOURCES = DATA.sources || null;
const EDITOR = DATA.editor || null;
const byId = Object.fromEntries(DATA.nodes.map(n => [n.id, n]));
const hasHistory = DATA.nodes.some(n => (n.churn || 0) > 0);

// ------------------------------------------------------------------ libraries
const LIB_OK = typeof window.cytoscape === "function";
if (LIB_OK) {
  if (!cytoscape("layout", "fcose") && window.cytoscapeFcose) cytoscape.use(window.cytoscapeFcose);
  if (!cytoscape("layout", "dagre") && window.cytoscapeDagre) cytoscape.use(window.cytoscapeDagre);
}
const HAS = { fcose: LIB_OK && !!cytoscape("layout", "fcose"), dagre: LIB_OK && !!cytoscape("layout", "dagre") };

// -------------------------------------------------------------------- helpers
const esc = t => String(t).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const jsq = t => esc(String(t).replace(/\\/g, "\\\\").replace(/'/g, "\\'"));
const plural = (n, w) => n.toLocaleString() + " " + w + (n === 1 ? "" : "s");
const icon = (name, cls = "") => `<svg class="icon ${cls}"><use href="#i-${name}"/></svg>`;
const base = p => p.split("/").pop();
const push = (m, k, v) => (m[k] = m[k] || []).push(v);
const cssVar = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const theme = () => document.documentElement.getAttribute("data-theme") || "dark";

// ------------------------------------------------------------------- indexes
const outE = {}, inE = {}, callers = {}, flowOut = {}, flowIn = {};
DATA.edges.forEach(e => { push(outE, e.source, e); push(inE, e.target, e); });
for (const [s, ds] of Object.entries(DATA.calls)) for (const d of ds) push(callers, d, s);
FLOWS.forEach(f => { push(flowOut, f.source, f); push(flowIn, f.target, f); });
const connected = new Set();
DATA.edges.forEach(e => { connected.add(e.source); connected.add(e.target); });
FLOWS.forEach(f => { connected.add(f.source); connected.add(f.target); });
const changedFiles = new Set(DIFF ? DIFF.files : []), affectedFiles = new Set(DIFF ? DIFF.affected : []);
const changedSyms = new Set(DIFF ? DIFF.symbols : []), affectedSyms = new Set(DIFF ? DIFF.affectedSymbols : []);

function reach(starts, next) {
  const seen = new Set(starts), queue = [...starts];
  while (queue.length) for (const n of next(queue.shift()) || []) if (!seen.has(n)) { seen.add(n); queue.push(n); }
  starts.forEach(s => seen.delete(s));
  return seen;
}
const dependentsOf = files => reach(files, f => (inE[f] || []).map(e => e.source));
const callersOf = syms => reach(syms, s => callers[s]);

// --------------------------------------------------------------------- colours
// The 10 biggest folders get a colour each; the rest share a neutral "other" so colours never repeat.
const PALETTES = {
  dark: ["#7aa2ff", "#3ccf8e", "#f5a524", "#c792ea", "#4dd0e1", "#ff8a65", "#aed581", "#f06292", "#ffd54f", "#9fa8da"],
  light: ["#3563e9", "#12a150", "#d97706", "#9333ea", "#0891b2", "#ea580c", "#65a30d", "#db2777", "#ca8a04", "#4f46e5"],
};
const OTHER = { dark: "#5b6475", light: "#9aa3b2" };
const groupSize = {};
DATA.nodes.forEach(n => groupSize[n.group] = (groupSize[n.group] || 0) + 1);
const GROUPS = Object.keys(groupSize).sort((a, b) => groupSize[b] - groupSize[a] || a.localeCompare(b));
const TOP_GROUPS = GROUPS.slice(0, GROUPS.length > 11 ? 10 : 11);
const groupColor = g => { const i = TOP_GROUPS.indexOf(g); return i >= 0 ? PALETTES[theme()][i % 10] || OTHER[theme()] : OTHER[theme()]; };
function heatColor(t) {
  const hex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const cold = cssVar("--heat-cold") || "#2a3140";
  const [a, b, x] = t < 0.5 ? [hex(cold), [245, 165, 36], t * 2] : [[245, 165, 36], [255, 77, 79], (t - 0.5) * 2];
  return `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * x)).join(",")})`;
}

// ---------------------------------------------------------------------- state
const state = {
  view: "files", layout: "force", funcFocus: null,
  collapse: DATA.nodes.length > 400,
  flow: FLOWS.length > 0 && FLOWS.length <= 4000,
  heat: false, diff: !!DIFF,
  hideIso: DATA.nodes.length > 150 && DATA.nodes.length <= 400,
  expanded: new Set(),
  sel: null,  // {kind: "file"|"fn"|"folder", id, mode}
};
const LAYOUT_NAMES = { force: "Force", layers: "Layers", folders: "Folders", hubs: "Hubs", grid: "Grid" };

function dirsOf(id) { const p = id.split("/"), out = []; for (let i = 1; i < p.length; i++) out.push(p.slice(0, i).join("/")); return out; }
const collapsing = () => state.collapse && state.layout !== "folders" && state.view === "files";
function unitOf(id) {
  if (!collapsing()) return id;
  for (const d of dirsOf(id)) if (!state.expanded.has(d)) return "dir:" + d;
  return id;
}
const visibleFiles = () => DATA.nodes.filter(n => !state.hideIso || connected.has(n.id));
function countUnits() { const m = new Map(); for (const n of visibleFiles()) { const u = unitOf(n.id); m.set(u, (m.get(u) || 0) + 1); } return m; }
function autoExpand() {
  // open the biggest folders until there are enough dots to be useful but not a hairball
  state.expanded = new Set();
  for (let i = 0; i < 80; i++) {
    const units = countUnits();
    if (units.size >= 18) break;
    let best = null, bestN = 1;
    for (const [u, n] of units) if (u.startsWith("dir:") && n > bestN) { best = u; bestN = n; }
    if (!best) break;
    state.expanded.add(best.slice(4));
    if (countUnits().size > 80) { state.expanded.delete(best.slice(4)); break; }
  }
}

// ------------------------------------------------------------------- elements
function fileElements() {
  const units = new Map();
  for (const n of visibleFiles()) {
    const u = unitOf(n.id);
    if (!units.has(u)) units.set(u, { files: [], loc: 0, heat: 0 });
    const x = units.get(u);
    x.files.push(n); x.loc += n.loc; x.heat = Math.max(x.heat, n.hotspot || 0);
  }
  const els = [], dirs = new Set(), nested = state.layout === "folders";
  const maxIn = Math.max(1, ...DATA.nodes.map(n => (inE[n.id] || []).length));
  for (const [u, x] of units) {
    const n0 = x.files[0];
    if (u.startsWith("dir:")) {
      els.push({ data: { id: u, label: base(u.slice(4)) + "/  " + x.files.length, isFolder: true, group: n0.group,
        members: x.files.map(f => f.id), loc: x.loc, fs: 12, heat: x.heat,
        size: Math.max(28, Math.min(84, 20 + Math.sqrt(x.loc) * 0.7)) } });
      continue;
    }
    let parent;
    if (nested && u.includes("/")) {
      const ds = dirsOf(u);
      parent = "grp:" + ds[ds.length - 1];
      ds.forEach(d => dirs.add(d));
    }
    // widely imported files get bigger labels so they stay readable; the rest appear as you zoom in
    const imp = Math.log1p((inE[u] || []).length) / Math.log1p(maxIn);
    els.push({ data: { id: u, label: base(u), parent, group: n0.group, fs: Math.round(8 + imp * 8), heat: n0.hotspot || 0,
      size: Math.max(12, Math.min(44, 8 + Math.sqrt(n0.loc) * 1.3)) } });
  }
  for (const d of dirs) {
    const p = d.includes("/") ? "grp:" + d.slice(0, d.lastIndexOf("/")) : undefined;
    els.push({ data: { id: "grp:" + d, label: base(d) + "/", parent: p, isDir: true } });
  }
  const agg = new Map();
  const add = (s, t, kind, e) => {
    const su = unitOf(s), tu = unitOf(t);
    if (su === tu || !units.has(su) || !units.has(tu)) return;
    const key = kind + "|" + su + "|" + tu;
    if (!agg.has(key)) agg.set(key, { source: su, target: tu, kind, weight: 0, cycle: false, names: new Set() });
    const a = agg.get(key);
    a.weight++;
    if (e.cycle) a.cycle = true;
    if (e.name) a.names.add(e.name);
  };
  DATA.edges.forEach(e => add(e.source, e.target, "import", e));
  if (state.flow) FLOWS.forEach(f => add(f.source, f.target, "flow", f));
  let i = 0;
  for (const a of agg.values()) {
    els.push({ data: { id: "e" + (i++), source: a.source, target: a.target, weight: a.weight, kind: a.kind,
      label: a.kind === "flow" ? [...a.names].slice(0, 3).join(", ") : "" },
      classes: [a.kind === "flow" ? "flow" : "", a.cycle ? "cycle" : ""].join(" ").trim() });
  }
  return els;
}

const FUNC_LIMIT = 500, FOCUS_LIMIT = 400;
function funcElements() {
  const deg = {};
  for (const [s, ds] of Object.entries(DATA.calls)) { deg[s] = (deg[s] || 0) + ds.length; ds.forEach(d => deg[d] = (deg[d] || 0) + 1); }
  let ids, note = "";
  if (state.funcFocus) {
    // one function's call chain: everything that (transitively) calls it, plus what it calls
    const up = [...callersOf([state.funcFocus])];
    const down = (DATA.calls[state.funcFocus] || []).filter(d => !up.includes(d));
    ids = [state.funcFocus, ...up.slice(0, FOCUS_LIMIT), ...down];
    note = `Call chain of <b>${esc(state.funcFocus.split("::")[1])}()</b> · <a onclick="state.funcFocus=null;busy(build)">show all functions</a>`;
  } else {
    ids = Object.keys(deg);
    if (ids.length > FUNC_LIMIT) {
      note = `The ${FUNC_LIMIT} most connected of ${ids.length.toLocaleString()} functions · click one to see its call chain`;
      ids = ids.sort((a, b) => deg[b] - deg[a]).slice(0, FUNC_LIMIT);
    }
  }
  const keep = new Set(ids), els = [];
  const maxCallers = Math.max(1, ...ids.map(id => (callers[id] || []).length));
  for (const id of ids) {
    const [f, name] = id.split("::"), n = byId[f];
    const imp = Math.log1p((callers[id] || []).length) / Math.log1p(maxCallers);
    els.push({ data: { id, label: name, file: f, isFunc: true, group: n.group, heat: n.hotspot || 0, fs: Math.round(8 + imp * 8),
      size: Math.max(10, Math.min(36, 9 + Math.sqrt((callers[id] || []).length) * 5)) } });
  }
  let i = 0;
  for (const [s, ds] of Object.entries(DATA.calls)) for (const d of ds)
    if (keep.has(s) && keep.has(d)) els.push({ data: { id: "c" + (i++), source: s, target: d, weight: 1, kind: "call" } });
  setNote(note);
  return els;
}

function setNote(html) { $("note").hidden = !html; $("note").innerHTML = html; }

// --------------------------------------------------------------------- layouts
function layoutFor(name, count) {
  const force = {
    name: HAS.fcose ? "fcose" : "cose", animate: false, randomize: true, padding: 30,
    quality: count > 900 ? "draft" : "default", nodeRepulsion: () => 9000, idealEdgeLength: () => 75,
    nodeSeparation: 80, packComponents: false, tile: true, numIter: count > 1200 ? 900 : 2500,
    nestingFactor: 0.15, gravityCompound: 1.4, gravityRangeCompound: 1.6,
  };
  if (name === "force" || name === "folders") return force;
  if (name === "layers") return HAS.dagre
    ? { name: "dagre", rankDir: "TB", nodeSep: 26, rankSep: 55, edgeSep: 8, ranker: "network-simplex", padding: 30, animate: false }
    : { name: "breadthfirst", directed: true, spacingFactor: 0.9, padding: 30, animate: false };
  if (name === "hubs") return { name: "concentric", animate: false, minNodeSpacing: 14, padding: 30,
    concentric: n => n.indegree(), levelWidth: () => 2 };
  return { name: "grid", animate: false, padding: 30, avoidOverlap: true };
}

// ------------------------------------------------------------------------ style
function makeStyle(count) {
  const v = cssVar, big = count > 150;
  const sel = (s, style) => ({ selector: s, style });
  return [
    sel("node", { "background-color": e => groupColor(e.data("group")), width: "data(size)", height: "data(size)",
      label: "data(label)", color: v("--label"), "font-size": "data(fs)", "text-valign": "bottom", "text-margin-y": 4,
      "text-outline-color": v("--canvas"), "text-outline-width": 2, "min-zoomed-font-size": 10,
      "text-wrap": "ellipsis", "text-max-width": "150px", "border-width": 1.5, "border-color": v("--node-outline") }),
    sel("node[?isFolder]", { shape: "round-rectangle", "background-opacity": 0.22, "border-width": 2, "border-style": "dashed",
      "border-color": e => groupColor(e.data("group")), "font-size": 12, color: v("--text"), "text-valign": "center",
      "text-margin-y": 0, "min-zoomed-font-size": 4, "font-weight": 600 }),
    sel("node[?isDir]", { shape: "round-rectangle", "background-color": v("--surface-2"), "background-opacity": 0.55,
      "border-width": 1, "border-color": v("--border-strong"), "border-style": "solid", label: "data(label)",
      "text-valign": "top", "text-halign": "center", "text-margin-y": -4, color: v("--muted"), "font-size": 11,
      "min-zoomed-font-size": 6, padding: 16 }),
    sel("node.heat", { "background-color": e => heatColor(e.data("heat") || 0), "background-opacity": 1 }),
    sel("edge", { width: "mapData(weight, 1, 40, 1, 6)", "line-color": v("--edge"), "target-arrow-color": v("--edge"),
      "target-arrow-shape": "triangle", "arrow-scale": 0.7, "curve-style": "bezier", opacity: big ? 0.28 : 0.65 }),
    sel("edge.cycle", { "line-color": v("--cycle"), "target-arrow-color": v("--cycle"), opacity: big ? 0.5 : 0.8 }),
    sel("edge.flow", { "line-color": v("--flow"), "target-arrow-color": v("--flow"), "line-style": "dashed",
      "line-dash-pattern": [6, 4], opacity: big ? 0.45 : 0.75, "target-arrow-shape": "vee" }),
    sel("edge.hl", { opacity: 1, width: 2.2, "line-color": v("--accent"), "target-arrow-color": v("--accent"), "z-index": 9 }),
    sel("node.changed", { "border-width": 4, "border-color": v("--changed"), "border-style": "solid" }),
    sel("node.affected", { "border-width": 3, "border-color": v("--affected"), "border-style": "solid" }),
    sel("node.faded", { opacity: 0.12, "min-zoomed-font-size": 999 }),   // no labels on faded dots
    sel("edge.faded", { opacity: 0.04 }),
    sel("node.focus, node.in, node.out, node.impact, node.peer, node.match", { "min-zoomed-font-size": 0, "z-index": 5, "border-style": "solid" }),
    sel("node.out", { "border-width": 3, "border-color": v("--out") }),
    sel("node.in", { "border-width": 3, "border-color": v("--in") }),
    sel("node.peer", { "border-width": 3, "border-color": v("--flow") }),
    sel("node.impact", { "border-width": 3, "border-color": v("--impact") }),
    sel("node.match", { "border-width": 3, "border-color": v("--accent") }),
    sel("node.focus", { "border-width": 4, "border-color": v("--text"), "font-size": 13, "font-weight": 600, color: v("--text"), "z-index": 10 }),
    sel("edge.out", { "line-color": v("--out"), "target-arrow-color": v("--out"), opacity: 1, width: 2 }),
    sel("edge.in", { "line-color": v("--in"), "target-arrow-color": v("--in"), opacity: 1, width: 2 }),
    sel("edge.impact", { "line-color": v("--impact"), "target-arrow-color": v("--impact"), opacity: 1 }),
    sel("edge.flow.lit", { opacity: 1, width: 2.4 }),
    sel("edge.flow.hl", { "line-color": v("--flow"), "target-arrow-color": v("--flow"), label: "data(label)", "font-size": 10,
      color: v("--flow"), "text-outline-color": v("--canvas"), "text-outline-width": 2, "text-rotation": "autorotate" }),
  ];
}

// ------------------------------------------------------------------------ graph
let cy = null, builtView = null;

function busy(fn, text) {
  // show the spinner, let the browser paint it, then do the slow work
  const el = $("loading");
  el.querySelector("span").textContent = text || "Drawing the map…";
  el.hidden = false;
  setTimeout(() => { try { fn(); } finally { el.hidden = true; } }, 20);
}

// keep: reuse the current positions and viewport (for toggles and opening/closing folders),
// so the map doesn't reshuffle; only new dots get laid out, next to where their folder was.
function build(opts = {}) {
  const keep = opts.keep && cy && builtView === state.view && state.layout !== "folders";
  const old = {};
  let zoom, pan;
  if (keep) {
    cy.nodes().forEach(n => { old[n.id()] = { x: n.position("x"), y: n.position("y") }; });
    zoom = cy.zoom(); pan = { ...cy.pan() };
  }
  const els = state.view === "files" ? fileElements() : funcElements();
  if (state.view === "files") setNote(state.layout === "folders" && state.collapse ? "Folders layout shows every file; folder collapsing is off here." : "");
  if (cy) cy.destroy();
  hideTip();
  const count = els.filter(e => !e.data.source).length;
  cy = cytoscape({ container: $("cy"), elements: els, style: makeStyle(count), wheelSensitivity: 0.3,
    minZoom: 0.03, maxZoom: 4, layout: { name: "null" } });
  builtView = state.view;
  if (keep) placeFromOld(old, zoom, pan);
  else if (state.view === "functions" && state.funcFocus) cy.layout({ ...layoutFor("layers", count), roots: [state.funcFocus] }).run();
  else cy.layout(layoutFor(state.layout, count)).run();

  cy.on("mouseover", "node", e => { showTip(e.target, e.renderedPosition); if (!e.target.data("isDir")) e.target.connectedEdges().addClass("hl"); });
  cy.on("mouseover", "edge.flow", e => showTip(e.target, e.renderedPosition));
  cy.on("mouseout", "node", e => { hideTip(); e.target.connectedEdges().removeClass("hl"); });
  cy.on("mouseout", "edge", hideTip);
  cy.on("viewport", hideTip);
  cy.on("tap", "node", e => {
    const d = e.target.data();
    if (d.isDir) return;
    if (d.isFolder) selectFolder(e.target.id().slice(4));
    else if (d.isFunc) selectSymbol(e.target.id());
    else selectFile(e.target.id());
  });
  cy.on("dbltap", "node[?isFolder]", e => expandFolder(e.target.id().slice(4)));
  cy.on("tap", e => { if (e.target === cy) clearSelection(); });
  applyClasses();
  syncControls();
  renderLegend();
  clearSelection();
}

function placeFromOld(old, zoom, pan) {
  const all = Object.values(old);
  const centroid = pts => pts.length ? { x: pts.reduce((s, p) => s + p.x, 0) / pts.length, y: pts.reduce((s, p) => s + p.y, 0) / pts.length } : { x: 0, y: 0 };
  const anchors = new Map();
  cy.nodes().forEach(n => {
    if (n.data("isDir")) return;
    const id = n.id();
    if (old[id]) { n.position(old[id]); return; }
    let a = null;
    if (id.startsWith("dir:")) {        // a folder that was just closed: where its files were
      const p = id.slice(4) + "/";
      const pts = Object.entries(old).filter(([k]) => k.startsWith(p) || k.startsWith("dir:" + p)).map(([, v]) => v);
      if (pts.length) a = centroid(pts);
    } else {                            // a file that was just revealed: where its folder was
      for (const d of dirsOf(id).reverse()) if (old["dir:" + d]) { a = old["dir:" + d]; break; }
    }
    const key = a ? a.x + "," + a.y : "c";
    if (!anchors.has(key)) anchors.set(key, { at: a || centroid(all), nodes: cy.collection() });
    anchors.get(key).nodes = anchors.get(key).nodes.union(n);
  });
  for (const { at, nodes } of anchors.values()) {
    if (nodes.length === 1) { nodes.position(at); continue; }
    const r = 30 * Math.sqrt(nodes.length) + 20;
    nodes.layout({ name: "cose", animate: false, randomize: true, fit: false, padding: 0, numIter: 600,
      boundingBox: { x1: at.x - r, y1: at.y - r, w: 2 * r, h: 2 * r } }).run();
  }
  cy.zoom(zoom); cy.pan(pan);
}

// overlay styling that doesn't need a new layout
function applyClasses() {
  if (!cy) return;
  cy.nodes().forEach(n => {
    const d = n.data();
    if (d.isDir) return;
    n.toggleClass("heat", state.heat);
    let ch = false, af = false;
    if (state.diff && DIFF) {
      if (d.isFunc) { ch = changedSyms.has(n.id()); af = !ch && affectedSyms.has(n.id()); }
      else { const m = d.members || [n.id()]; ch = m.some(f => changedFiles.has(f)); af = !ch && m.some(f => affectedFiles.has(f)); }
    }
    n.toggleClass("changed", ch).toggleClass("affected", af);
  });
}

// --------------------------------------------------------------------- tooltip
const tip = $("tip");
function hideTip() { tip.hidden = true; }
function showTip(ele, at) {
  const d = ele.data();
  let h;
  if (ele.isEdge()) {
    h = `<span class="pill flow">data flow</span><b>${esc(d.label || "")}</b><br>${esc(d.source.replace(/^dir:/, ""))} → ${esc(d.target.replace(/^dir:/, ""))}` +
      (d.weight > 1 ? `<br>${d.weight} links` : "");
  } else if (d.isDir) {
    return;
  } else if (d.isFolder) {
    h = `<b>${esc(ele.id().slice(4))}/</b><br>${plural(d.members.length, "file")} · ${d.loc.toLocaleString()} lines<br>Double-click to open`;
  } else if (d.isFunc) {
    const sym = (byId[d.file].symbols || []).find(s => s.name === d.label);
    h = `<b>${esc(d.label)}()</b><br>${esc(d.file)}${sym ? ":" + sym.line : ""}<br>` +
      `${plural((callers[ele.id()] || []).length, "caller")} · calls ${(DATA.calls[ele.id()] || []).length}`;
  } else {
    const n = byId[ele.id()];
    const fl = (flowOut[n.id] || []).length + (flowIn[n.id] || []).length;
    h = `<b>${esc(n.id)}</b><br>${esc(n.lang)} · ${n.loc.toLocaleString()} lines · ${plural(n.symbols.length, "definition")}<br>` +
      `imports ${(outE[n.id] || []).length} · imported by ${(inE[n.id] || []).length}` + (fl ? ` · ${fl} data-flow` : "") +
      (n.churn ? `<br>${plural(n.churn, "commit")} in 12 months` : "") +
      (changedFiles.has(n.id) ? `<br><span class="pill changed">changed</span>` : affectedFiles.has(n.id) ? `<br><span class="pill affected">can break</span>` : "");
  }
  tip.innerHTML = h;
  tip.hidden = false;
  const W = $("stage").clientWidth, H = $("stage").clientHeight;
  tip.style.left = Math.max(8, Math.min(at.x + 14, W - tip.offsetWidth - 8)) + "px";
  tip.style.top = Math.max(8, Math.min(at.y + 14, H - tip.offsetHeight - 8)) + "px";
}

// --------------------------------------------------------- shareable URL state
function setHash(sel) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(sel || {})) if (v) p.set(k, v);
  if (state.heat) p.set("heat", "1");
  if (state.layout !== "force") p.set("layout", state.layout);
  const h = p.toString();
  history.replaceState(null, "", h ? "#" + h : location.pathname + location.search);
}

// ------------------------------------------------------------------ selection
function reset() { if (cy) cy.elements().removeClass("faded focus in out impact match peer lit"); }
function clearSelection() { reset(); state.sel = null; overview(); setHash({}); }
function fadeAll() { reset(); cy.elements().addClass("faded"); }
function lightFiles(files, cls) {
  let col = cy.collection();
  for (const f of files) {
    const n = cy.getElementById(state.view === "files" ? unitOf(f) : f);
    if (n.length) { n.removeClass("faded").addClass(cls); col = col.union(n); }
  }
  return col;
}
function finish(col) {
  col.ancestors().removeClass("faded");
  if (col.empty()) return;
  // fitting one or two dots would zoom all the way in; centre them at a comfortable zoom instead
  const bb = col.boundingBox();
  if (col.length < 3 || (bb.w < 200 && bb.h < 200)) cy.animate({ center: { eles: col }, zoom: 1.3, duration: 260, easing: "ease-out-cubic" });
  else cy.animate({ fit: { eles: col, padding: 70 }, duration: 260, easing: "ease-out-cubic" });
}

function ensureFileVisible(id) {
  let full = false, soft = false;
  if (state.view !== "files") { state.view = "files"; full = true; }
  if (state.hideIso && !connected.has(id)) { state.hideIso = false; full = true; }
  if (collapsing() && unitOf(id) !== id) { dirsOf(id).forEach(d => state.expanded.add(d)); soft = true; }
  if (full) build(); else if (soft) build({ keep: true });
}

function selectFile(id, mode) {
  ensureFileVisible(id);
  fadeAll();
  const node = cy.getElementById(id);
  let col = node, deps = null;
  if (mode === "impact") {
    deps = [...dependentsOf([id])];
    col = col.union(lightFiles(deps, "impact"));
    col.edgesWith(col).removeClass("faded").addClass("impact");
  } else {
    const imp = (outE[id] || []).map(e => e.target), by = (inE[id] || []).map(e => e.source);
    col = col.union(lightFiles(imp, "out")).union(lightFiles(by, "in"));
    node.outgoers("edge").not(".flow").removeClass("faded").addClass("out");
    node.incomers("edge").not(".flow").removeClass("faded").addClass("in");
    if (state.flow) {
      const peers = [...(flowOut[id] || []).map(f => f.target), ...(flowIn[id] || []).map(f => f.source)];
      col = col.union(lightFiles(peers.filter(p => !col.has(cy.getElementById(unitOf(p)))), "peer"));
      node.connectedEdges(".flow").removeClass("faded").addClass("lit");
    }
  }
  node.removeClass("faded in out impact peer").addClass("focus");
  finish(col);
  state.sel = { kind: "file", id, mode };
  renderFile(id, mode, deps);
  setHash({ file: id, mode });
}

function selectSymbol(sid) {
  const file = sid.split("::")[0];
  const affected = callersOf([sid]);
  if (state.view === "functions") {
    if (state.funcFocus !== sid) { state.funcFocus = sid; build(); }
    fadeAll();
    const node = cy.getElementById(sid);
    let col = node;
    for (const s of affected) { const n = cy.getElementById(s); if (n.length) { n.removeClass("faded").addClass("impact"); col = col.union(n); } }
    for (const s of DATA.calls[sid] || []) { const n = cy.getElementById(s); if (n.length && !col.has(n)) { n.removeClass("faded").addClass("out"); col = col.union(n); } }
    col.edgesWith(col).removeClass("faded");
    node.removeClass("faded").addClass("focus");
    finish(col);
  } else {
    ensureFileVisible(file);
    fadeAll();
    const files = new Set([...affected].map(x => x.split("::")[0]));
    files.delete(file);
    const focus = cy.getElementById(file);
    const col = focus.union(lightFiles(files, "impact"));
    col.edgesWith(col).not(".flow").removeClass("faded").addClass("impact");
    focus.removeClass("faded").addClass("focus");
    finish(col);
  }
  state.sel = { kind: "fn", id: sid };
  renderSymbol(sid, affected);
  setHash({ fn: sid, view: state.view === "functions" ? "functions" : "" });
}

function selectFolder(path) {
  const node = cy.getElementById("dir:" + path);
  if (!node.length) { focusPrefix(path); return; }
  fadeAll();
  const outs = node.outgoers("edge").not(".flow"), ins = node.incomers("edge").not(".flow");
  outs.removeClass("faded").addClass("out"); outs.targets().removeClass("faded").addClass("out");
  ins.removeClass("faded").addClass("in"); ins.sources().removeClass("faded").addClass("in");
  if (state.flow) { const fl = node.connectedEdges(".flow"); fl.removeClass("faded").addClass("lit"); fl.connectedNodes().removeClass("faded"); }
  node.removeClass("faded in out").addClass("focus");
  finish(node.closedNeighborhood());
  state.sel = { kind: "folder", id: path };
  renderFolder(path);
  setHash({ folder: path });
}

function focusPrefix(path) {
  // a folder that is open (or never collapsed): light up everything inside it
  if (cy.getElementById("dir:" + path).length) return selectFolder(path);
  fadeAll();
  const files = DATA.nodes.filter(n => n.id.startsWith(path + "/")).map(n => n.id);
  const col = lightFiles(files, "match");
  col.edgesWith(col).removeClass("faded");
  finish(col);
  state.sel = { kind: "folder", id: path };
  renderFolder(path);
  setHash({ folder: path });
}

function expandFolder(path) {
  state.expanded.add(path); dirsOf(path + "/x").forEach(d => state.expanded.add(d));
  build({ keep: true });
  const kids = cy.nodes().filter(n => n.id().startsWith(path + "/") || n.id().startsWith("dir:" + path + "/"));
  if (kids.nonempty()) cy.animate({ fit: { eles: kids.closedNeighborhood(), padding: 70 }, duration: 260 });
  focusPrefix(path);
}
function collapseFolder(path) {
  for (const d of [...state.expanded]) if (d === path || d.startsWith(path + "/")) state.expanded.delete(d);
  build({ keep: true });
  selectFolder(path);
}

function focusGroup(g) {
  fadeAll();
  const col = state.view === "files" ? lightFiles(DATA.nodes.filter(n => n.group === g).map(n => n.id), "match")
    : cy.nodes().filter(n => n.data("file") && byId[n.data("file")].group === g).removeClass("faded").addClass("match");
  col.edgesWith(col).removeClass("faded");
  finish(col);
}

function showDiff() {
  if (state.view !== "files") { state.view = "files"; build(); }
  if (!state.diff) { state.diff = true; applyClasses(); syncControls(); renderLegend(); }
  fadeAll();
  const col = lightFiles([...changedFiles], "changed").union(lightFiles([...affectedFiles], "affected"));
  col.edgesWith(col).removeClass("faded").addClass("impact");
  finish(col);
}

function showHotspots() {
  if (!state.heat) { state.heat = true; applyClasses(); syncControls(); renderLegend(); }
  fadeAll();
  finish(lightFiles(DATA.stats.hotspots || [], "match"));
}

// ---------------------------------------------------------------------- panel
const panel = $("panel");
const closedSections = new Set();
document.addEventListener("toggle", e => {
  const d = e.target;
  if (d.matches && d.matches("details.sec") && d.dataset.key) d.open ? closedSections.delete(d.dataset.key) : closedSections.add(d.dataset.key);
}, true);

const fileLink = f => `<a onclick="selectFile('${jsq(f)}')" title="${esc(f)}">${esc(f)}</a>`;
const symLink = id => { const [f, n] = id.split("::"); return `<a onclick="selectSymbol('${jsq(id)}')" title="${esc(id)}">${esc(n)}()</a><span class="dim">${esc(base(f))}</span>`; };
function list(items, fn, empty, max = 25) {
  if (!items.length) return `<p class="empty">${empty}</p>`;
  const li = items.map((x, i) => `<li${i >= max ? ' class="extra" hidden' : ""}>${fn(x)}</li>`).join("");
  const more = items.length > max
    ? `<button class="more" onclick="this.previousElementSibling.querySelectorAll('.extra').forEach(e=>e.hidden=false);this.remove()">Show ${items.length - max} more</button>` : "";
  return `<ul class="list">${li}</ul>${more}`;
}
function section(key, title, iconName, count, body, open = true) {
  const isOpen = open && !closedSections.has(key);
  return `<details class="sec" data-key="${key}"${isOpen ? " open" : ""}><summary>${icon(iconName)}${title}` +
    (count !== undefined && count !== null ? ` <span class="pill">${count.toLocaleString()}</span>` : "") +
    `${icon("chevron-right", "chev")}</summary>${body}</details>`;
}
const card = (value, label, cls = "") => `<div class="card ${cls}"><b>${typeof value === "number" ? value.toLocaleString() : value}</b><small>${label}</small></div>`;
function crumbs(path, withFile = true) {
  const parts = path.split("/");
  const segs = parts.slice(0, withFile ? -1 : parts.length).map((p, i) =>
    `<a onclick="focusPrefix('${jsq(parts.slice(0, i + 1).join("/"))}')">${esc(p)}</a>`);
  return `<div class="crumbs"><a onclick="clearSelection()">${esc(DATA.root)}</a>${segs.map(s => "<span>/</span>" + s).join("")}</div>`;
}
function editorLink(file, line) {
  if (!EDITOR) return "";
  const url = EDITOR.url.replace("{path}", encodeURI(EDITOR.root + "/" + file)).replace("{line}", line || 1);
  return `<a class="btn" href="${esc(url)}">${icon("external-link")}Open in editor</a>`;
}
function codeBlock(file, from, to) {
  if (!SOURCES || SOURCES[file] === undefined) return "";
  const lines = SOURCES[file].split("\n");
  const end = Math.min(to || from, from + 199, lines.length);
  const rows = [];
  for (let i = from; i <= end; i++) rows.push(`<span class="row"><span class="ln">${i}</span>${esc(lines[i - 1] || "")}</span>`);
  return `<pre class="code">${rows.join("")}${end < to ? `<span class="row"><span class="ln">…</span></span>` : ""}</pre>`;
}
const kindLabel = k => ({ class: "class", method: "meth", type: "type" }[k] || "fn");

function renderFile(id, mode, deps) {
  const n = byId[id];
  const imports = (outE[id] || []).map(e => e.target).sort();
  const importedBy = (inE[id] || []).map(e => e.source).sort();
  const blast = deps ? deps.length : dependentsOf([id]).size;
  const sends = flowOut[id] || [], recvs = flowIn[id] || [];
  const dirs = dirsOf(id), parentDir = dirs[dirs.length - 1];
  const chips = [];
  if (n.churn !== undefined) chips.push(`<span class="chip">${icon("git-compare")}${plural(n.churn, "commit")} · ${plural(n.authors, "author")}</span>`);
  if (n.hotspot) chips.push(`<span class="chip">${icon("flame")}hotspot <span class="bar" style="width:${Math.max(6, Math.round(n.hotspot * 50))}px"></span></span>`);
  if ((inE[id] || []).some(e => e.cycle) || (outE[id] || []).some(e => e.cycle)) chips.push(`<span class="chip" style="color:var(--cycle)">${icon("triangle-alert")}in an import cycle</span>`);
  const flowLine = (f, out) => `<span class="pill flow">${esc(f.kind)}</span><span class="grow"><code>${esc(f.name)}</code> ${out ? "→" : "←"} ${fileLink(out ? f.target : f.source)}</span>`;
  const syms = n.symbols.map(sy => {
    const sid = id + "::" + sy.name, used = (callers[sid] || []).length;
    return `<span class="kind">${kindLabel(sy.kind)}</span><a onclick="selectSymbol('${jsq(sid)}')">${esc(sy.name)}</a>` +
      (changedSyms.has(sid) ? `<span class="pill changed">changed</span>` : "") +
      (used ? `<span class="pill in">${used}</span>` : "") + `<span class="dim">:${sy.line}</span>`;
  });
  panel.innerHTML = `
    ${crumbs(id)}
    <div class="title">${icon("file-code")}${esc(base(id))}</div>
    <div class="sub">${esc(n.lang)} · ${plural(n.loc, "line")} · ${plural(n.symbols.length, "definition")}</div>
    ${chips.length ? `<div class="chips">${chips.join("")}</div>` : ""}
    ${changedFiles.has(id) ? `<div class="callout diff">${icon("git-compare")}<div>Changed since <code>${esc(DIFF.ref)}</code></div></div>` :
      affectedFiles.has(id) ? `<div class="callout affected">${icon("zap")}<div>Can break: depends on a file changed since <code>${esc(DIFF.ref)}</code></div></div>` : ""}
    <div class="actions">
      <button class="btn${mode === "impact" ? "" : " primary"}" onclick="selectFile('${jsq(id)}')">${icon("network")}Neighbours</button>
      <button class="btn${mode === "impact" ? " primary" : ""}" onclick="selectFile('${jsq(id)}','impact')">${icon("zap")}What breaks? <span class="pill impact">${blast}</span></button>
      ${editorLink(id, 1)}
      ${collapsing() && parentDir ? `<button class="btn" onclick="collapseFolder('${jsq(parentDir)}')">${icon("fold-vertical")}Close ${esc(base(parentDir))}/</button>` : ""}
    </div>
    ${mode === "impact" ? section("affected", "Affected files", "zap", deps.length, list(deps.sort(), fileLink, "Nothing in this repo imports this file.")) : ""}
    ${section("imports", "Imports", "arrow-up-right", imports.length, list(imports, fileLink, "No local imports."))}
    ${section("importedby", "Imported by", "arrow-down-left", importedBy.length, list(importedBy, fileLink, "Not imported anywhere."))}
    ${sends.length || recvs.length ? section("flow", "Data flow", "waypoints", sends.length + recvs.length,
      list([...sends.map(f => [f, true]), ...recvs.map(f => [f, false])], ([f, o]) => flowLine(f, o), "")) : ""}
    ${section("symbols", "Functions & classes", "square-function", n.symbols.length, list(syms, x => x, "None found.", 40))}
    ${n.external.length ? section("external", "External packages", "box", n.external.length,
      `<div class="chips">${n.external.map(x => `<span class="chip">${esc(x)}</span>`).join("")}</div>`, false) : ""}
    ${n.unresolved.length ? section("unresolved", "Unresolved imports", "triangle-alert", n.unresolved.length,
      `<div class="chips">${n.unresolved.map(x => `<code>${esc(x)}</code>`).join("")}</div>`) : ""}`;
}

function renderSymbol(sid, affected) {
  const [file, name] = sid.split("::");
  const files = new Set([...affected].map(x => x.split("::")[0]));
  const direct = (callers[sid] || []).slice().sort();
  const calls = (DATA.calls[sid] || []).slice().sort();
  const sym = (byId[file].symbols || []).find(s => s.name === name);
  panel.innerHTML = `
    ${crumbs(file, false)}
    <div class="title">${icon("square-function")}${esc(name)}()</div>
    <div class="sub">${sym ? esc(sym.kind) + " · lines " + sym.line + "–" + (sym.end || sym.line) + " · " : ""}<a onclick="selectFile('${jsq(file)}')">${esc(base(file))}</a></div>
    ${changedSyms.has(sid) ? `<div class="callout diff">${icon("git-compare")}<div>Changed since <code>${esc(DIFF.ref)}</code></div></div>` : ""}
    <div class="cards">${card(affected.size, "functions affected", "")}${card(files.size, "other files affected", "")}${card(direct.length, "direct callers", "")}</div>
    <div class="actions">
      ${state.view === "files" ? `<button class="btn primary" onclick="state.view='functions';state.funcFocus=null;selectSymbol('${jsq(sid)}')">${icon("workflow")}Call chain graph</button>`
        : `<button class="btn" onclick="selectFile('${jsq(file)}')">${icon("file-code")}Show file</button>`}
      ${editorLink(file, sym ? sym.line : 1)}
    </div>
    ${sym ? codeBlock(file, sym.line, sym.end) : ""}
    ${section("callers", "Called directly by", "arrow-down-left", direct.length, list(direct, symLink, "Nothing calls this (that codemap can see)."))}
    ${section("everything", "Everything affected", "zap", affected.size, list([...affected].sort(), symLink, "None."), affected.size <= 60)}
    ${section("calls", "Calls", "arrow-up-right", calls.length, list(calls, symLink, "None found."))}`;
}

function renderFolder(path) {
  const files = DATA.nodes.filter(n => n.id.startsWith(path + "/"));
  const loc = files.reduce((s, n) => s + n.loc, 0);
  const inside = new Set(files.map(n => n.id));
  const outside = new Map(), from = new Map();
  for (const f of inside) {
    for (const e of outE[f] || []) if (!inside.has(e.target)) outside.set(e.target, (outside.get(e.target) || 0) + 1);
    for (const e of inE[f] || []) if (!inside.has(e.source)) from.set(e.source, (from.get(e.source) || 0) + 1);
  }
  const rank = m => [...m.entries()].sort((a, b) => b[1] - a[1]);
  const isCollapsed = cy && cy.getElementById("dir:" + path).length;
  panel.innerHTML = `
    ${crumbs(path, false)}
    <div class="title">${icon(isCollapsed ? "folder" : "folder-open")}${esc(base(path))}/</div>
    <div class="sub">${plural(files.length, "file")} · ${plural(loc, "line")}</div>
    <div class="actions">
      ${isCollapsed ? `<button class="btn primary" onclick="expandFolder('${jsq(path)}')">${icon("folder-open")}Open folder</button>`
        : collapsing() ? `<button class="btn" onclick="collapseFolder('${jsq(path)}')">${icon("fold-vertical")}Close folder</button>` : ""}
    </div>
    ${section("fuses", "Uses from outside", "arrow-up-right", outside.size, list(rank(outside), ([f, c]) => fileLink(f) + `<span class="dim">×${c}</span>`, "Nothing outside this folder.", 15))}
    ${section("fusedby", "Used by outside", "arrow-down-left", from.size, list(rank(from), ([f, c]) => fileLink(f) + `<span class="dim">×${c}</span>`, "Nothing outside uses this folder.", 15))}
    ${section("ffiles", "Files", "file-code", files.length, list([...files].sort((a, b) => b.loc - a.loc), n => fileLink(n.id) + `<span class="dim">${n.loc.toLocaleString()} lines</span>`, "", 25))}`;
}

function overview() {
  const s = DATA.stats;
  const kinds = {};
  FLOWS.forEach(f => kinds[f.kind] = (kinds[f.kind] || 0) + 1);
  const cyc = [...new Set(DATA.edges.filter(e => e.cycle).flatMap(e => [e.source, e.target]))].sort();
  const unresolved = DATA.nodes.filter(n => n.unresolved.length);
  const hot = s.hotspots || [];
  panel.innerHTML = `
    <div class="title">${icon("network")}${esc(DATA.root)}</div>
    <div class="sub">${s.languages.map(esc).join(", ")}${s.truncated ? ` · <span style="color:var(--cycle)">incomplete: file limit reached</span>` : ""}</div>
    <div class="cards">
      ${card(s.files, "files")}${card(s.symbols, "functions")}${card(s.loc, "lines")}
      ${card(s.edges, "imports")}${card(s.flows, "data-flow links", s.flows ? "flow" : "")}${card(s.cycleEdges, "cycle edges", s.cycleEdges ? "warn" : "")}
    </div>
    ${DIFF ? `<div class="callout diff">${icon("git-compare")}<div><b>Changes since <code>${esc(DIFF.ref)}</code></b><br>
      ${plural(DIFF.files.length, "file")} and ${plural(DIFF.symbols.length, "function")} changed ·
      <span style="color:var(--affected)">${plural(DIFF.affected.length, "more file")}</span> can break
      <div class="actions" style="margin:8px 0 0"><button class="btn primary" onclick="showDiff()">${icon("zap")}Show blast radius</button></div></div></div>` : ""}
    <p class="sub">Click a file to see what it uses, what uses it, and what breaks if you change it.${collapsing() ? " Double-click a folder to open it." : ""}</p>
    ${DIFF && DIFF.files.length ? section("changed", "Changed files", "git-compare", DIFF.files.length, list(DIFF.files, fileLink, "", 12)) : ""}
    ${hot.length ? section("hot", "Hotspots", "flame", hot.length, list(hot, f => fileLink(f) + `<span class="bar" style="width:${Math.max(6, Math.round((byId[f].hotspot || 0) * 50))}px"></span>`, "") +
      `<button class="more" onclick="showHotspots()">Colour the map by hotspots</button>`) : ""}
    ${section("top", "Most imported", "arrow-down-left", s.mostImported.length, list(s.mostImported, f => fileLink(f) + `<span class="pill in">${(inE[f] || []).length}</span>`, "No imports found."))}
    ${FLOWS.length ? section("flows", "Data flow", "waypoints", FLOWS.length,
      `<div class="chips">${Object.entries(kinds).map(([k, v]) => `<span class="chip">${v} ${esc(k)}</span>`).join("")}</div>` +
      list(FLOWS, f => `<span class="pill flow">${esc(f.kind)}</span><span class="grow"><code>${esc(f.name)}</code> ${fileLink(f.source)} → ${fileLink(f.target)}</span>`, "", 12)) : ""}
    ${section("cycles", "Files in import cycles", "triangle-alert", cyc.length, cyc.length ? list(cyc, fileLink, "", 15) : `<p class="empty">No import cycles.</p>`, cyc.length > 0)}
    ${unresolved.length ? section("unres", "Unresolved imports", "triangle-alert", s.unresolved,
      list(unresolved, n => `<span class="grow">${fileLink(n.id)}<br>${n.unresolved.map(u => `<code>${esc(u)}</code>`).join(" ")}</span>`, ""), false) : ""}
    <p class="hint"><kbd>/</kbd> search · <kbd>F</kbd> fit · <kbd>Esc</kbd> clear · hover a dot for details</p>`;
}

// ---------------------------------------------------------------------- legend
function renderLegend() {
  const L = $("legend");
  const keys = [[["--out"], "imports"], [["--in"], "imported by"], [["--impact"], "affected"], [["--cycle"], "cycle"]];
  if (state.flow && FLOWS.length && state.view === "files") keys.push([["--flow"], "data flow"]);
  if (state.diff && DIFF) keys.push([["--changed"], "changed"], [["--affected"], "can break"]);
  const keyHtml = `<div class="keys">${keys.map(([[c], t]) => `<span><i style="background:var(${c})"></i>${t}</span>`).join("")}</div>`;
  if (state.heat) {
    L.innerHTML = `<h4>Changes in 12 months</h4><div class="heatbar"></div><div class="ends"><span>rarely</span><span>constantly</span></div>` + keyHtml;
    return;
  }
  const rows = TOP_GROUPS.map(g => `<div class="row" data-g="${esc(g)}"><i style="background:${groupColor(g)}"></i>${esc(g)}<em>${groupSize[g]}</em></div>`);
  const rest = GROUPS.filter(g => !TOP_GROUPS.includes(g));
  if (rest.length) rows.push(`<div class="row"><i style="background:${OTHER[theme()]}"></i>other (${rest.length} folders)<em>${rest.reduce((s, g) => s + groupSize[g], 0)}</em></div>`);
  L.innerHTML = `<h4>Folders</h4>` + rows.join("") + keyHtml;
}
$("legend").addEventListener("click", e => { const r = e.target.closest(".row[data-g]"); if (r) focusGroup(r.dataset.g); });

// ---------------------------------------------------------------------- search
// Fuzzy match: letters in order, rewarding consecutive runs and word starts ("ust" finds UserService.ts).
function fuzzy(q, text) {
  const t = text.toLowerCase();
  let ti = 0, prev = -2, score = 0;
  const idx = [];
  for (const ch of q) {
    const i = t.indexOf(ch, ti);
    if (i < 0) return null;
    idx.push(i);
    score += i === prev + 1 ? 6 : 1;
    const c0 = text[i - 1] || "/";
    if ("/_.-:".includes(c0) || (text[i] >= "A" && text[i] <= "Z" && c0 >= "a" && c0 <= "z")) score += 5;
    prev = i; ti = i + 1;
  }
  if (t.includes(q)) score += 12;
  return { score: score - text.length * 0.03, idx };
}
function marked(text, idx) {
  const set = new Set(idx);
  return [...text].map((c, i) => set.has(i) ? `<mark>${esc(c)}</mark>` : esc(c)).join("");
}
const SEARCH_INDEX = [];
DATA.nodes.forEach(n => {
  SEARCH_INDEX.push({ kind: "file", id: n.id, name: base(n.id), where: n.id });
  n.symbols.forEach(s => SEARCH_INDEX.push({ kind: "fn", id: n.id + "::" + s.name, name: s.name, where: n.id + ":" + s.line }));
});
const search = $("search"), results = $("results");
let hits = [], active = 0;
function runSearch() {
  const q = search.value.trim().toLowerCase();
  if (!q) { results.hidden = true; hits = []; if (state.sel === null) reset(); return; }
  const scored = [];
  for (const it of SEARCH_INDEX) {
    const m = fuzzy(q, it.name) || null;
    const p = it.kind === "file" && !m ? fuzzy(q, it.id) : null;
    const r = m ? { ...m, score: m.score + 4 } : p;
    if (r) scored.push({ it, r, onName: !!m });
  }
  scored.sort((a, b) => b.r.score - a.r.score);
  const files = scored.filter(s => s.it.kind === "file").slice(0, 8);
  const fns = scored.filter(s => s.it.kind === "fn").slice(0, 10);
  hits = [...files, ...fns];
  active = 0;
  const item = (s, i) => `<div class="item${i === active ? " active" : ""}" data-i="${i}" role="option">` +
    icon(s.it.kind === "file" ? "file-code" : "square-function") +
    `<b>${s.onName ? marked(s.it.name, s.r.idx) : esc(s.it.name)}${s.it.kind === "fn" ? "()" : ""}</b>` +
    `<small>${s.onName || s.it.kind === "fn" ? esc(s.it.where) : marked(s.it.id, s.r.idx)}</small></div>`;
  results.innerHTML = !hits.length ? `<div class="empty">No files or functions match “${esc(q)}”.</div>` :
    (files.length ? `<div class="group">Files</div>` + files.map((s, i) => item(s, i)).join("") : "") +
    (fns.length ? `<div class="group">Functions</div>` + fns.map((s, i) => item(s, i + files.length)).join("") : "");
  results.hidden = false;
  // show where the matches are on the map
  if (cy) {
    fadeAll();
    const ids = scored.slice(0, 200).map(s => s.it.kind === "file" ? s.it.id : (state.view === "files" ? s.it.id.split("::")[0] : s.it.id));
    lightFiles(ids, "match");
  }
}
function pick(i) {
  const s = hits[i];
  if (!s) return;
  results.hidden = true;
  search.blur();
  if (s.it.kind === "file") selectFile(s.it.id); else selectSymbol(s.it.id);
}
search.addEventListener("input", runSearch);
search.addEventListener("focus", () => { if (search.value.trim()) runSearch(); });
search.addEventListener("keydown", e => {
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    if (!hits.length) return;
    active = (active + (e.key === "ArrowDown" ? 1 : hits.length - 1)) % hits.length;
    results.querySelectorAll(".item").forEach(el => el.classList.toggle("active", +el.dataset.i === active));
    const el = results.querySelector(".item.active");
    if (el) el.scrollIntoView({ block: "nearest" });
  } else if (e.key === "Enter") { pick(active); }
  else if (e.key === "Escape") { search.value = ""; results.hidden = true; search.blur(); if (state.sel === null) reset(); }
});
results.addEventListener("mousedown", e => { const el = e.target.closest(".item"); if (el) { e.preventDefault(); pick(+el.dataset.i); } });
search.addEventListener("blur", () => setTimeout(() => { results.hidden = true; }, 120));

// ------------------------------------------------------------------- controls
function syncControls() {
  $("viewFiles").setAttribute("aria-selected", state.view === "files");
  $("viewFunctions").setAttribute("aria-selected", state.view === "functions");
  $("layoutName").textContent = LAYOUT_NAMES[state.layout];
  document.querySelectorAll("#layoutMenu button").forEach(b => b.classList.toggle("active", b.dataset.layout === state.layout));
  $("collapse").checked = state.collapse; $("flow").checked = state.flow; $("heat").checked = state.heat;
  $("diff").checked = state.diff; $("hideIso").checked = state.hideIso;
  const off = (id, disabled, why) => {
    $(id).classList.toggle("off", disabled); $(id).querySelector("input").disabled = disabled;
    if (why) $(id).title = why; else $(id).removeAttribute("title");
  };
  off("collapseL", state.view !== "files" || state.layout === "folders", state.layout === "folders" ? "The Folders layout always shows every file" : "");
  off("flowL", !FLOWS.length || state.view !== "files", FLOWS.length ? "" : "No runtime links (remotes, services, HTTP, events) were found");
  off("heatL", !hasHistory, hasHistory ? "" : "Needs a git repository with history");
  off("hideIsoL", state.view !== "files");
  $("diffL").hidden = !DIFF;
  const n = [state.flow && FLOWS.length, state.heat, state.diff && DIFF].filter(Boolean).length;
  $("viewCount").hidden = !n; $("viewCount").textContent = n;
  $("theme").innerHTML = icon(theme() === "dark" ? "sun" : "moon");
}

function toggleMenu(btn, menu, force) {
  const open = force !== undefined ? force : menu.hidden;
  document.querySelectorAll(".dropdown .menu").forEach(m => { if (m !== menu) m.hidden = true; });
  document.querySelectorAll(".dropdown .btn").forEach(b => { if (b !== btn) b.setAttribute("aria-expanded", "false"); });
  menu.hidden = !open;
  btn.setAttribute("aria-expanded", open);
}
$("layoutBtn").onclick = e => { e.stopPropagation(); toggleMenu($("layoutBtn"), $("layoutMenu")); };
$("viewBtn").onclick = e => { e.stopPropagation(); toggleMenu($("viewBtn"), $("viewMenu")); };
document.addEventListener("click", e => { if (!e.target.closest(".dropdown")) document.querySelectorAll(".dropdown").forEach(d => toggleMenu(d.querySelector(".btn"), d.querySelector(".menu"), false)); });
$("layoutMenu").onclick = e => {
  const b = e.target.closest("button[data-layout]");
  if (!b) return;
  toggleMenu($("layoutBtn"), $("layoutMenu"), false);
  state.layout = b.dataset.layout;
  busy(build);
};
document.querySelectorAll(".segmented button").forEach(b => b.onclick = () => {
  if (state.view === b.dataset.view) return;
  state.view = b.dataset.view; state.funcFocus = null;
  busy(build);
});
$("collapse").onchange = e => { state.collapse = e.target.checked; if (state.collapse) autoExpand(); busy(build); };
$("hideIso").onchange = e => { state.hideIso = e.target.checked; if (state.collapse) autoExpand(); busy(build); };
$("flow").onchange = e => { state.flow = e.target.checked; build({ keep: true }); };
$("heat").onchange = e => {
  state.heat = e.target.checked; applyClasses(); renderLegend(); syncControls();
  const cur = Object.fromEntries(new URLSearchParams(location.hash.slice(1))); delete cur.heat; delete cur.layout; setHash(cur);
};
$("diff").onchange = e => { state.diff = e.target.checked; applyClasses(); renderLegend(); syncControls(); };
$("theme").onclick = () => {
  const t = theme() === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", t);
  try { localStorage.setItem("codemap-theme", t); } catch (e) { /* private mode */ }
  if (cy) cy.style(makeStyle(cy.nodes().length));
  syncControls(); renderLegend();
};
$("fit").onclick = () => cy && cy.animate({ fit: { padding: 30 }, duration: 250 });
$("zoomIn").onclick = () => cy && cy.zoom({ level: cy.zoom() * 1.3, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
$("zoomOut").onclick = () => cy && cy.zoom({ level: cy.zoom() / 1.3, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
$("locate").onclick = () => { const f = cy && cy.$(".focus"); if (f && f.nonempty()) cy.animate({ center: { eles: f }, zoom: Math.max(cy.zoom(), 1), duration: 250 }); };
document.addEventListener("keydown", e => {
  if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
  if (e.key === "/") { e.preventDefault(); search.focus(); search.select(); }
  else if (e.key === "f" || e.key === "F") $("fit").click();
  else if (e.key === "Escape") { document.querySelectorAll(".dropdown").forEach(d => toggleMenu(d.querySelector(".btn"), d.querySelector(".menu"), false)); clearSelection(); }
});

// ------------------------------------------------------------------------ start
// restore a shared link: #file=…&mode=impact, #fn=…, #folder=…, &heat=1, &layout=layers, &view=functions
(function start() {
  if (!LIB_OK) {
    $("loading").innerHTML = `${icon("triangle-alert")}<span>Couldn't load the graph library. This map was made with <code>--cdn</code> and needs internet.<br>` +
      `Re-run codemap without <code>--cdn</code> for a map that works offline.</span>`;
    overview();
    return;
  }
  const H = new URLSearchParams(location.hash.slice(1));
  if (H.get("theme") === "light" || H.get("theme") === "dark") document.documentElement.setAttribute("data-theme", H.get("theme"));
  if (H.get("heat") === "1" && hasHistory) state.heat = true;
  if (LAYOUT_NAMES[H.get("layout")]) state.layout = H.get("layout");
  syncControls();
  busy(() => {
    if (state.collapse) autoExpand();
    build();
    if (H.get("file") && byId[H.get("file")]) selectFile(H.get("file"), H.get("mode") || undefined);
    else if (H.get("fn") && byId[H.get("fn").split("::")[0]]) {
      if (H.get("view") === "functions") state.view = "functions";
      selectSymbol(H.get("fn"));
    } else if (H.get("folder")) focusPrefix(H.get("folder"));
  }, `Drawing ${plural(DATA.nodes.length, "file")}…`);
})();
