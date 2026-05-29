/**
 * NETWORK MAPPER - Enterprise Network Management Platform
 * Complete SPA frontend with advanced graph-based topology visualization,
 * animated connections, real-time monitoring, and device management.
 */

// ═══════════════════════════════════════════════════════════════
//  CONFIGURATION
// ═══════════════════════════════════════════════════════════════

const CONFIG = {
  ZOOM_MIN: 0.3,
  ZOOM_MAX: 2.5,
  ZOOM_STEP: 0.1,
  NODE_W: 172,
  ISP_Y: 80,
  SWITCH_Y: 240,
  POLL_INTERVAL: 10000,
  MONITOR_POLL: 15000,
  ANIMATION_INTERVAL: 50,
  FORCE_REPULSION: 8000,
  FORCE_ATTRACTION: 0.003,
  FORCE_DAMPING: 0.85,
  GRID_SIZE: 20,
};

// ═══════════════════════════════════════════════════════════════
//  STATE
// ═══════════════════════════════════════════════════════════════

const state = {
  token: localStorage.getItem("nm_token") || null,
  user: null,
  network: { isps: [], switches: [], connections: [], vlans: [], wireless: [], devices: [] },
  nodePositions: {},
  shapes: [],
  zoom: 1,
  panX: 0,
  panY: 0,
  isPanning: false,
  panStart: { x: 0, y: 0 },
  activeTool: "select",
  connectionSource: null,
  waitingForSecondClick: false,
  dragRef: null,
  dragShape: null,
  resizeShape: null,
  dragOffset: { x: 0, y: 0 },
  selectedNode: null,
  selectedShapeId: null,
  view: "topology",
  topologyMinimized: localStorage.getItem("nm_topology_minimized") === "true",
  topologyMaximized: false,
  undoStack: [],
  redoStack: [],
  clipboard: null,
  diagram: {
    grid: true,
    page: true,
    guides: true,
    arrows: true,
    pageWidth: 900,
    pageHeight: 640,
    background: "#f0ede5",
    gridSize: 20,
  },
  monitorState: {},
  alerts: [],
  logs: [],
  scanProgress: null,
  pollTimer: null,
  monitorTimer: null,
  isDark: localStorage.getItem("nm_theme") === "dark",
  animFrame: null,
  animTime: 0,
  forceLayoutRunning: false,
  vlanColors: ["#e74c3c", "#3498db", "#2ecc71", "#f39c12", "#9b59b6", "#1abc9c", "#e67e22", "#34495e"],
};

// ═══════════════════════════════════════════════════════════════
//  DOM REFERENCES
// ═══════════════════════════════════════════════════════════════

const $ = (id) => document.getElementById(id);
const el = {
  loginScreen: $("loginScreen"),
  loginForm: $("loginForm"),
  loginUser: $("loginUser"),
  loginPass: $("loginPass"),
  loginError: $("loginError"),
  appShell: $("appShell"),
  topbar: $("topbar"),
  themeToggle: $("themeToggle"),
  userBadge: $("userBadge"),
  userName: $("userName"),
  userRole: $("userRole"),
  logoutBtn: $("logoutBtn"),
  monitorDot: $("monitorDot"),
  alertsBtn: $("alertsBtn"),
  logsBtn: $("logsBtn"),
  exportBtn: $("exportBtn"),
  metricIsps: $("metricIsps"),
  metricSwitches: $("metricSwitches"),
  metricDevices: $("metricDevices"),
  metricLinks: $("metricLinks"),
  metricPorts: $("metricPorts"),
  metricWireless: $("metricWireless"),
  viewTopologyBtn: $("viewTopologyBtn"),
  viewDashboardBtn: $("viewDashboardBtn"),
  mapCanvas: $("mapCanvas"),
  mapViewport: $("mapViewport"),
  linkLayer: $("linkLayer"),
  shapeLayer: $("shapeLayer"),
  nodeLayer: $("nodeLayer"),
  emptyState: $("emptyState"),
  zoomValue: $("zoomValue"),
  zoomIn: $("zoomIn"),
  zoomOut: $("zoomOut"),
  statusMsg: $("statusMsg"),
  statusZoom: $("statusZoom"),
  statusNodes: $("statusNodes"),
  statusMonitor: $("statusMonitor"),
  sidebarLeft: $("sidebarLeft"),
  sidebarRight: $("sidebarRight"),
  ispName: $("ispName"), ispIp: $("ispIp"), ispCid: $("ispCid"), ispContact: $("ispContact"),
  ispStatus: $("ispStatus"), addIspBtn: $("addIspBtn"),
  swName: $("swName"), swLoc: $("swLoc"), swIp: $("swIp"), swModel: $("swModel"),
  swPortCount: $("swPortCount"), swPortSpeed: $("swPortSpeed"), addSwBtn: $("addSwBtn"),
  portSwitch: $("portSwitch"), portName: $("portName"), portSpeed: $("portSpeed"), addPortBtn: $("addPortBtn"),
  linkSrc: $("linkSrc"), linkTgt: $("linkTgt"), linkMedium: $("linkMedium"),
  linkBw: $("linkBw"), linkLabel: $("linkLabel"), addLinkBtn: $("addLinkBtn"),
  vlanId: $("vlanId"), vlanName: $("vlanName"), addVlanBtn: $("addVlanBtn"), vlanList: $("vlanList"),
  invSearch: $("invSearch"), invContent: $("invContent"), refreshInventoryBtn: $("refreshInventoryBtn"),
  scanBtn: $("scanBtn"), refreshBtn: $("refreshBtn"), autoLayoutBtn: $("autoLayoutBtn"),
  scanProgress: $("scanProgress"), progressFill: $("progressFill"),
  progressText: $("progressText"), progressFound: $("progressFound"), scanStopBtn: $("scanStopBtn"),
  modalOverlay: $("modalOverlay"), modalTitle: $("modalTitle"),
  modalBody: $("modalBody"), modalFooter: $("modalFooter"), modalCloseBtn: $("modalCloseBtn"),
  toastContainer: $("toastContainer"),
};

// ═══════════════════════════════════════════════════════════════
//  API CLIENT
// ═══════════════════════════════════════════════════════════════

async function api(method, path, body) {
  const headers = { "Content-Type": "application/json" };
  if (state.token) headers["Authorization"] = "Bearer " + state.token;
  const opts = { method, headers };
  if (body !== undefined) opts.body = JSON.stringify(body);
  const resp = await fetch(path, opts);
  if (!resp.ok) {
    let err = "Request failed";
    try { const d = await resp.json(); err = d.error || err; } catch (e) {}
    if (resp.status === 401) { logout(); throw new Error("Session expired"); }
    throw new Error(err);
  }
  const ct = resp.headers.get("content-type") || "";
  if (ct.includes("application/json")) return resp.json();
  return resp;
}

// ═══════════════════════════════════════════════════════════════
//  AUTHENTICATION
// ═══════════════════════════════════════════════════════════════

async function login(username, password) {
  try {
    const result = await api("POST", "/api/auth/login", { username, password });
    state.token = result.token;
    state.user = result.user;
    localStorage.setItem("nm_token", state.token);
    showApp();
    await loadNetwork();
    startPolling();
    toast("Logged in as " + result.user.name, "success");
  } catch (e) { showLoginError(e.message); }
}

function logout() {
  if (state.token) api("POST", "/api/auth/logout").catch(() => {});
  state.token = null; state.user = null;
  localStorage.removeItem("nm_token");
  stopPolling(); showLogin();
}

async function verifySession() {
  if (!state.token) return false;
  try {
    const result = await api("GET", "/api/auth/verify");
    if (result.valid) { state.user = result.user; showApp(); await loadNetwork(); startPolling(); return true; }
  } catch (e) {}
  return false;
}

function showLogin() { el.loginScreen.style.display = "flex"; el.appShell.style.display = "none"; }
function showApp() {
  el.loginScreen.style.display = "none"; el.appShell.style.display = "flex";
  el.userName.textContent = state.user?.name || "User";
  el.userRole.textContent = state.user?.role?.toUpperCase() || "VIEWER";
  updateTheme();
}
function showLoginError(msg) { el.loginError.textContent = msg; el.loginError.classList.add("is-visible"); }

// ═══════════════════════════════════════════════════════════════
//  NETWORK DATA
// ═══════════════════════════════════════════════════════════════

async function loadNetwork() {
  try {
    const data = await api("GET", "/api/network");
    state.network = data;
    state.monitorState = data._monitor || {};
    state.scanProgress = data._scan || null;
    state.nodePositions = data._positions || state.nodePositions || {};
    state.shapes = (data._shapes || state.shapes || []).map(normalizeShape);
    state.diagram = { ...state.diagram, ...(data._diagram || {}) };
    render();
  } catch (e) { setStatus(e.message, true); }
}

async function loadAlerts() { try { state.alerts = await api("GET", "/api/alerts?limit=50"); } catch (e) {} }
async function loadLogs() { try { state.logs = await api("GET", "/api/logs?limit=100"); } catch (e) {} }
async function savePositions() { try { await api("PUT", "/api/positions", { positions: state.nodePositions }); } catch (e) {} }
async function saveShapes() { try { await api("PUT", "/api/shapes", { shapes: state.shapes }); } catch (e) { toast("Shape save failed: " + e.message, "error"); } }
async function saveDiagram() { try { await api("PUT", "/api/diagram", { diagram: state.diagram }); } catch (e) { toast("Style save failed: " + e.message, "error"); } }

function startPolling() {
  stopPolling();
  state.pollTimer = setInterval(() => loadNetwork().catch(() => {}), CONFIG.POLL_INTERVAL);
  state.monitorTimer = setInterval(() => { loadAlerts().catch(() => {}); refreshMonitorDot(); }, CONFIG.MONITOR_POLL);
}
function stopPolling() {
  if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }
  if (state.monitorTimer) { clearInterval(state.monitorTimer); state.monitorTimer = null; }
}

function refreshMonitorDot() {
  const m = state.monitorState;
  const entries = Object.values(m);
  const up = entries.filter(e => e.status).length;
  const total = entries.length;
  if (total === 0) { el.monitorDot.className = "monitor-dot stopped"; el.monitorDot.title = "Monitoring: No devices"; }
  else if (up === total) { el.monitorDot.className = "monitor-dot up"; el.monitorDot.title = `Monitoring: ${up}/${total} up`; }
  else { el.monitorDot.className = "monitor-dot down"; el.monitorDot.title = `Monitoring: ${up}/${total} up (${total-up} down)`; }
}

// ═══════════════════════════════════════════════════════════════
//  CRUD OPERATIONS
// ═══════════════════════════════════════════════════════════════

async function createEntity(endpoint, payload, msg) {
  try { await api("POST", endpoint, payload); toast(msg || "Created", "success"); await loadNetwork(); }
  catch (e) { toast(e.message, "error"); }
}
async function deleteEntity(collection, id) {
  try { await api("DELETE", "/api/" + collection + "/" + id); toast("Deleted", "success"); await loadNetwork(); }
  catch (e) { toast(e.message, "error"); }
}
async function updateEntity(endpoint, payload) {
  try { await api("PUT", endpoint, payload); await loadNetwork(); } catch (e) { toast(e.message, "error"); }
}

// ═══════════════════════════════════════════════════════════════
//  FORMS & UI BINDING
// ═══════════════════════════════════════════════════════════════

function bindForms() {
  el.addIspBtn.addEventListener("click", () => {
    const name = el.ispName.value.trim();
    if (!name) { toast("Name required", "error"); return; }
    createEntity("/api/isps", { name, public_ip: el.ispIp.value.trim(), circuit_id: el.ispCid.value.trim(),
      contact: el.ispContact.value.trim(), status: el.ispStatus.value }, "ISP added");
    el.ispName.value = ""; el.ispIp.value = ""; el.ispCid.value = ""; el.ispContact.value = "";
  });
  el.addSwBtn.addEventListener("click", () => {
    const name = el.swName.value.trim();
    if (!name) { toast("Name required", "error"); return; }
    createEntity("/api/switches", { name, location: el.swLoc.value.trim(), management_ip: el.swIp.value.trim(),
      model: el.swModel.value.trim(), port_count: el.swPortCount.value, port_speed: el.swPortSpeed.value }, "Switch added");
    el.swName.value = ""; el.swLoc.value = ""; el.swIp.value = ""; el.swModel.value = "";
  });
  el.addPortBtn.addEventListener("click", () => {
    const swId = el.portSwitch.value; const name = el.portName.value.trim();
    if (!swId) { toast("Select a switch", "error"); return; }
    if (!name) { toast("Port name required", "error"); return; }
    createEntity("/api/ports", { switch_id: swId, name, speed: el.portSpeed.value, count: "1" }, "Port added");
    el.portName.value = "";
  });
  el.addLinkBtn.addEventListener("click", () => {
    const src = el.linkSrc.value; const tgt = el.linkTgt.value;
    if (!src || !tgt) { toast("Select both endpoints", "error"); return; }
    if (src === tgt) { toast("Endpoints must be different", "error"); return; }
    createEntity("/api/connections", { source: src, target: tgt, medium: el.linkMedium.value,
      bandwidth: el.linkBw.value, label: el.linkLabel.value.trim() }, "Link added");
    el.linkLabel.value = "";
  });
  el.addVlanBtn.addEventListener("click", () => {
    const id = el.vlanId.value.trim();
    if (!id) { toast("VLAN ID required", "error"); return; }
    createEntity("/api/vlans", { id, name: el.vlanName.value.trim() }, "VLAN created");
    el.vlanId.value = ""; el.vlanName.value = "";
  });
}

function updateFormSelects() {
  const swOpts = state.network.switches.map(s =>
    `<option value="${s.id}">${s.name} (${(s.ports||[]).length} ports)</option>`).join("");
  el.portSwitch.innerHTML = '<option value="">— Select —</option>' + swOpts;
  const opts = [];
  state.network.isps.forEach(i => opts.push({ v: `isp:${i.id}`, l: `ISP: ${i.name}` }));
  state.network.switches.forEach(s => opts.push({ v: `switch:${s.id}`, l: `SW: ${s.name}` }));
  state.network.switches.forEach(s => (s.ports||[]).forEach(p => opts.push({ v: `port:${p.id}`, l: `  ${s.name} / ${p.name}` })));
  state.network.isps.forEach(i => (i.ports||[]).forEach(p => opts.push({ v: `port:${p.id}`, l: `  ${i.name} / ${p.name}` })));
  const oh = opts.map(o => `<option value="${o.v}">${o.l}</option>`).join("");
  el.linkSrc.innerHTML = '<option value="">— Select source —</option>' + oh;
  el.linkTgt.innerHTML = '<option value="">— Select target —</option>' + oh;
}

function bindSidebarTabs() {
  document.querySelectorAll(".sidebar-tab").forEach(tab => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".sidebar-tab, .form-section").forEach(e => e.classList.remove("is-active"));
      tab.classList.add("is-active");
      const sec = document.getElementById("form" + tab.dataset.form.charAt(0).toUpperCase() + tab.dataset.form.slice(1));
      if (sec) sec.classList.add("is-active");
    });
  });
}

function bindViewToggle() {
  document.querySelectorAll(".nav-btn[data-view]").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".nav-btn").forEach(b => b.classList.remove("is-active"));
      btn.classList.add("is-active");
      switchView(btn.dataset.view);
    });
  });
}

function switchView(view) {
  state.view = view;
  el.mapCanvas.style.display = view === "topology" ? "flex" : "none";
  if (view === "topology") renderMap(); else renderDashboard();
}

function bindTools() {
  document.querySelectorAll(".tool-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      if (btn.dataset.tool) selectTool(btn.dataset.tool);
    });
  });
}

function updateCursor() {
  const t = state.activeTool;
  if (t === "select") el.mapCanvas.style.cursor = "default";
  else if (t.startsWith("shape-")) el.mapCanvas.style.cursor = "crosshair";
  else if (t === "add-isp" || t === "add-switch" || t === "add-node") el.mapCanvas.style.cursor = "copy";
  else el.mapCanvas.style.cursor = "pointer";
}

function updateToolStatus() {
  const msgs = { "select":"Drag nodes to reposition. Right-click for options.", "add-isp":"Click on the map to place an ISP.",
    "add-switch":"Click on the map to place a Switch.", "add-node":"Click on the map to place a device node.",
    "connect-fiber":"Click source, then target to create a fiber link.", "connect-wlan":"Click source, then target to create a WLAN link.",
    "shape-rect":"Click on the map to place a rectangle.", "shape-label":"Click on the map to add a text label." };
  setStatus(msgs[state.activeTool] || "");
}

function setupDiagramEditor() {
  if (document.getElementById("diagramPalette")) return;

  const palette = document.createElement("div");
  palette.id = "diagramPalette";
  palette.className = "diagram-palette";
  palette.innerHTML = `
    <div class="diagram-search"><input id="shapeSearch" type="text" placeholder="Search shapes"></div>
    <div class="palette-section">
      <div class="palette-title">General</div>
      <div class="shape-grid" id="shapeGrid">
        <button data-tool="shape-rect" title="Rectangle"><span class="shape-icon rect"></span></button>
        <button data-tool="shape-rounded" title="Rounded Rectangle"><span class="shape-icon rounded"></span></button>
        <button data-tool="shape-ellipse" title="Ellipse"><span class="shape-icon ellipse"></span></button>
        <button data-tool="shape-diamond" title="Diamond"><span class="shape-icon diamond"></span></button>
        <button data-tool="shape-label" title="Text Label">Aa</button>
        <button data-tool="shape-note" title="Note"><span class="shape-icon note"></span></button>
        <button data-tool="shape-line" title="Line"><span class="shape-icon line"></span></button>
        <button data-tool="shape-arrow" title="Arrow"><span class="shape-icon arrow"></span></button>
      </div>
    </div>`;
  el.sidebarLeft.prepend(palette);

  const stylePanel = document.createElement("div");
  stylePanel.id = "diagramStylePanel";
  stylePanel.className = "diagram-style-panel";
  stylePanel.innerHTML = `
    <div class="style-tabs"><button class="is-active">Diagram</button><button>Style</button></div>
    <div class="style-group">
      <label><input type="checkbox" id="styleGrid"> Grid</label>
      <label><input type="checkbox" id="stylePage"> Page View</label>
      <label><input type="checkbox" id="styleGuides"> Guides</label>
      <label><input type="checkbox" id="styleArrows"> Connection Arrows</label>
    </div>
    <div class="style-group">
      <label>Background <input type="color" id="styleBg"></label>
      <label>Grid Size <input type="number" id="styleGridSize" min="5" max="100" step="5"></label>
      <label>Fill <input type="color" id="shapeFill"></label>
      <label>Stroke <input type="color" id="shapeStroke"></label>
      <label>Text <input type="color" id="shapeTextColor"></label>
      <label>Font Size <input type="number" id="shapeFontSize" min="10" max="64"></label>
    </div>
    <div class="style-actions">
      <button class="btn btn-sm btn-secondary" id="duplicateShapeBtn">Duplicate</button>
      <button class="btn btn-sm btn-danger" id="deleteShapeBtn">Delete</button>
      <button class="btn btn-sm btn-secondary" id="clearShapesBtn">Clear Shapes</button>
    </div>`;
  el.sidebarRight.prepend(stylePanel);

  const commands = document.createElement("div");
  commands.className = "tool-group diagram-command-group";
  commands.innerHTML = `
    <button class="tool-btn" id="undoBtn" title="Undo">↶</button>
    <button class="tool-btn" id="redoBtn" title="Redo">↷</button>
    <div class="tool-separator"></div>
    <button class="tool-btn" id="minimizeTopologyBtn" title="Minimize side panels">▱</button>
    <button class="tool-btn" id="maximizeTopologyBtn" title="Maximize topology">⛶</button>
    <div class="tool-separator"></div>
    <button class="tool-btn" id="exportDiagramBtn" title="Export Diagram JSON">⇩</button>
    <button class="tool-btn" id="importDiagramBtn" title="Import Diagram JSON">⇧</button>
    <input type="file" id="importDiagramFile" accept="application/json" hidden>`;
  document.querySelector(".map-toolbar").prepend(commands);

  document.querySelectorAll("#shapeGrid button").forEach(btn => {
    btn.addEventListener("click", () => selectTool(btn.dataset.tool));
  });
  $("undoBtn").addEventListener("click", undo);
  $("redoBtn").addEventListener("click", redo);
  $("minimizeTopologyBtn").addEventListener("click", toggleTopologyMinimized);
  $("maximizeTopologyBtn").addEventListener("click", toggleTopologyMaximized);
  $("exportDiagramBtn").addEventListener("click", exportDiagram);
  $("importDiagramBtn").addEventListener("click", () => $("importDiagramFile").click());
  $("importDiagramFile").addEventListener("change", importDiagram);
  $("duplicateShapeBtn").addEventListener("click", duplicateSelectedShape);
  $("deleteShapeBtn").addEventListener("click", deleteSelectedShape);
  $("clearShapesBtn").addEventListener("click", clearShapes);

  ["styleGrid", "stylePage", "styleGuides", "styleArrows", "styleBg", "styleGridSize"].forEach(id => {
    $(id).addEventListener("change", updateDiagramFromPanel);
  });
  ["shapeFill", "shapeStroke", "shapeTextColor", "shapeFontSize"].forEach(id => {
    $(id).addEventListener("change", updateSelectedShapeFromPanel);
  });
  syncStylePanel();
  applyTopologyScreenMode();
}

function selectTool(tool) {
  document.querySelectorAll(".tool-btn").forEach(b => b.classList.toggle("is-active", b.dataset.tool === tool));
  document.querySelectorAll("#shapeGrid button").forEach(b => b.classList.toggle("is-active", b.dataset.tool === tool));
  state.activeTool = tool;
  state.connectionSource = null;
  state.waitingForSecondClick = false;
  updateCursor();
  updateToolStatus();
}

function syncStylePanel() {
  if (!$("styleGrid")) return;
  $("styleGrid").checked = !!state.diagram.grid;
  $("stylePage").checked = !!state.diagram.page;
  $("styleGuides").checked = !!state.diagram.guides;
  $("styleArrows").checked = !!state.diagram.arrows;
  $("styleBg").value = state.diagram.background || "#f0ede5";
  $("styleGridSize").value = state.diagram.gridSize || CONFIG.GRID_SIZE;
  const shape = state.shapes.find(s => s.id === state.selectedShapeId);
  const disabled = !shape;
  ["shapeFill", "shapeStroke", "shapeTextColor", "shapeFontSize", "duplicateShapeBtn", "deleteShapeBtn"].forEach(id => $(id).disabled = disabled);
  if (shape) {
    $("shapeFill").value = colorToHex(shape.fill || "#2aaa9e");
    $("shapeStroke").value = colorToHex(shape.stroke || shape.color || "#2aaa9e");
    $("shapeTextColor").value = colorToHex(shape.color || "#1f2428");
    $("shapeFontSize").value = shape.fontSize || 14;
  }
}

function colorToHex(color) {
  if (!color || !color.startsWith("#")) return "#2aaa9e";
  return color.length >= 7 ? color.slice(0, 7) : color;
}

function updateDiagramFromPanel() {
  pushHistory();
  state.diagram.grid = $("styleGrid").checked;
  state.diagram.page = $("stylePage").checked;
  state.diagram.guides = $("styleGuides").checked;
  state.diagram.arrows = $("styleArrows").checked;
  state.diagram.background = $("styleBg").value;
  state.diagram.gridSize = Number($("styleGridSize").value) || CONFIG.GRID_SIZE;
  saveDiagram();
  renderMap();
}

function updateSelectedShapeFromPanel() {
  const shape = state.shapes.find(s => s.id === state.selectedShapeId);
  if (!shape) return;
  pushHistory();
  shape.fill = $("shapeFill").value + (shape.type === "label" || shape.type === "line" || shape.type === "arrow" ? "" : "22");
  shape.stroke = $("shapeStroke").value;
  shape.color = $("shapeTextColor").value;
  shape.fontSize = Number($("shapeFontSize").value) || 14;
  saveShapes();
  renderMap();
}

function exportDiagram() {
  const payload = {
    version: 1,
    exported_at: new Date().toISOString(),
    network: state.network,
    positions: state.nodePositions,
    shapes: state.shapes,
    diagram: state.diagram,
  };
  downloadBlob(new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" }), "netmap_diagram.json");
  toast("Diagram exported", "success");
}

async function importDiagram(e) {
  const file = e.target.files && e.target.files[0];
  e.target.value = "";
  if (!file) return;
  try {
    const payload = JSON.parse(await file.text());
    pushHistory();
    state.shapes = (payload.shapes || []).map(normalizeShape);
    state.nodePositions = payload.positions || state.nodePositions;
    state.diagram = { ...state.diagram, ...(payload.diagram || {}) };
    await saveShapes(); await savePositions(); await saveDiagram();
    syncStylePanel(); renderMap();
    toast("Diagram imported", "success");
  } catch (err) { toast("Import failed: " + err.message, "error"); }
}

function duplicateSelectedShape() {
  const shape = state.shapes.find(s => s.id === state.selectedShapeId);
  if (!shape) return;
  pushHistory();
  const copy = normalizeShape({ ...shape, id: makeShapeId(), x: shape.x + 24, y: shape.y + 24 });
  state.shapes.push(copy);
  state.selectedShapeId = copy.id;
  saveShapes(); renderMap();
}

function deleteSelectedShape() {
  if (!state.selectedShapeId) return;
  pushHistory();
  state.shapes = state.shapes.filter(s => s.id !== state.selectedShapeId);
  state.selectedShapeId = null;
  saveShapes(); renderMap();
}

function clearShapes() {
  if (!state.shapes.length || !confirm("Clear all freeform diagram shapes?")) return;
  pushHistory();
  state.shapes = [];
  state.selectedShapeId = null;
  saveShapes(); renderMap();
}

function toggleTopologyMinimized() {
  state.topologyMinimized = !state.topologyMinimized;
  localStorage.setItem("nm_topology_minimized", state.topologyMinimized ? "true" : "false");
  applyTopologyScreenMode();
}

async function toggleTopologyMaximized() {
  state.topologyMaximized = !state.topologyMaximized;
  applyTopologyScreenMode();
  try {
    if (state.topologyMaximized && !document.fullscreenElement) {
      await el.appShell.requestFullscreen?.();
    } else if (!state.topologyMaximized && document.fullscreenElement) {
      await document.exitFullscreen?.();
    }
  } catch (e) {
    // CSS maximized mode still works if the browser blocks fullscreen.
  }
}

function applyTopologyScreenMode() {
  if (!el.appShell) return;
  el.appShell.classList.toggle("topology-minimized", state.topologyMinimized);
  el.appShell.classList.toggle("topology-maximized", state.topologyMaximized);
  const minBtn = $("minimizeTopologyBtn");
  const maxBtn = $("maximizeTopologyBtn");
  if (minBtn) {
    minBtn.classList.toggle("is-active", state.topologyMinimized);
    minBtn.title = state.topologyMinimized ? "Restore side panels" : "Minimize side panels";
    minBtn.textContent = state.topologyMinimized ? "▰" : "▱";
  }
  if (maxBtn) {
    maxBtn.classList.toggle("is-active", state.topologyMaximized);
    maxBtn.title = state.topologyMaximized ? "Restore topology" : "Maximize topology";
    maxBtn.textContent = state.topologyMaximized ? "🗗" : "⛶";
  }
  setTimeout(() => {
    if (state.view === "topology") renderMap();
  }, 80);
}

document.addEventListener("fullscreenchange", () => {
  if (!document.fullscreenElement && state.topologyMaximized) {
    state.topologyMaximized = false;
    applyTopologyScreenMode();
  }
});

// ═══════════════════════════════════════════════════════════════
//  ENTITY LOOKUP
// ═══════════════════════════════════════════════════════════════

function findEntityData(ref) {
  const [kind, id] = ref.split(":"); if (!id) return null;
  if (kind === "isp") return state.network.isps.find(i => i.id === id);
  if (kind === "switch") return state.network.switches.find(s => s.id === id);
  if (kind === "device") return (state.network.devices||[]).find(d => d.id === id);
  if (kind === "port") {
    for (const s of state.network.switches) for (const p of s.ports||[]) if (p.id === id) return p;
    for (const i of state.network.isps||[]) for (const p of i.ports||[]) if (p.id === id) return p;
  }
  return null;
}

function entityLabel(ref) {
  const [kind, id] = ref.split(":"); if (!id) return ref;
  if (kind === "isp") { const i = state.network.isps.find(x => x.id === id); return i ? i.name : ref; }
  if (kind === "switch") { const s = state.network.switches.find(x => x.id === id); return s ? s.name : ref; }
  if (kind === "device") { const d = (state.network.devices||[]).find(x => x.id === id); return d ? (d.hostname||d.ip) : ref; }
  if (kind === "port") {
    for (const s of state.network.switches) for (const p of s.ports||[]) if (p.id === id) return s.name+" / "+p.name;
    for (const i of state.network.isps||[]) for (const p of i.ports||[]) if (p.id === id) return i.name+" / "+p.name;
  }
  return ref;
}

function allPorts() {
  const r = [];
  state.network.switches.forEach(s => (s.ports||[]).forEach(p => r.push({...p, device: s.name, deviceId: s.id})));
  state.network.isps.forEach(i => (i.ports||[]).forEach(p => r.push({...p, device: i.name, deviceId: i.id})));
  return r;
}

function getMonitorInfoForRef(ref) {
  const d = findEntityData(ref);
  let ip = d?.management_ip || d?.public_ip || d?.ip || "";
  if (ip.includes("/")) ip = ip.split("/")[0];
  if (!ip) return null;
  const m = state.monitorState[ip];
  return m ? { up: m.status, latency: m.latency, lastSeen: m.last_seen } : null;
}

// ═══════════════════════════════════════════════════════════════
//  =============== GRAPH-BASED TOPOLOGY ENGINE ================
//  ═══════════════════════════════════════════════════════════════

// --- Force-directed layout variables ---
let graphNodes = [];
let graphEdges = [];
let forceSimulation = null;
let animationTimer = null;
let trafficAnimFrame = null;
let trafficParticles = [];

// Node types and their visual properties
const NODE_STYLES = {
  isp:    { icon: "🌐", label: "ISP",     color: "#177e75", borderColor: "#177e75", bg: "#e8f5f2", width: 170 },
  switch: { icon: "🔌", label: "SWITCH",  color: "#0c5e58", borderColor: "#0c5e58", bg: "#e8f5f2", width: 170 },
  device: { icon: "💻", label: "DEVICE",  color: "#2c6ba0", borderColor: "#2c6ba0", bg: "#ebf3fa", width: 150 },
  wireless: { icon: "📶", label: "AP",    color: "#7b4f9e", borderColor: "#7b4f9e", bg: "#f3edf8", width: 150 },
};

function clamp(v, lo, hi) { return Math.min(Math.max(v, lo), hi); }
function spread(i, t, w, p) { if (t <= 1) return w/2; return p + (i*(w-p*2))/(t-1); }
function dist(x1, y1, x2, y2) { return Math.sqrt((x2-x1)*(x2-x1) + (y2-y1)*(y2-y1)); }
function lerp(a, b, t) { return a + (b-a)*t; }
function esc(s) { if (!s) return ""; const d = document.createElement("div"); d.textContent = s; return d.innerHTML; }

function makeShapeId() {
  return "shape-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 7);
}

function normalizeShape(shape) {
  const s = { ...shape };
  s.id = s.id || makeShapeId();
  s.type = s.type || "rect";
  s.x = Number(s.x) || 120;
  s.y = Number(s.y) || 120;
  s.width = Math.max(24, Number(s.width) || (s.type === "label" ? 120 : 120));
  s.height = Math.max(18, Number(s.height) || (s.type === "label" ? 32 : 80));
  s.text = s.text || (s.type === "label" ? "Label" : "");
  s.fill = s.fill || (s.color ? s.color + "22" : "#2aaa9e22");
  s.stroke = s.stroke || s.color || "#2aaa9e";
  s.color = s.color || s.stroke || "#1f2428";
  s.fontSize = Math.max(10, Number(s.fontSize) || 14);
  s.strokeWidth = Math.max(1, Number(s.strokeWidth) || 2);
  return s;
}

function pushHistory() {
  state.undoStack.push(JSON.stringify({ shapes: state.shapes, positions: state.nodePositions, diagram: state.diagram }));
  if (state.undoStack.length > 60) state.undoStack.shift();
  state.redoStack = [];
}

function restoreHistory(snapshot) {
  const data = JSON.parse(snapshot);
  state.shapes = (data.shapes || []).map(normalizeShape);
  state.nodePositions = data.positions || {};
  state.diagram = { ...state.diagram, ...(data.diagram || {}) };
  state.selectedShapeId = null;
  renderMap();
  saveShapes(); savePositions(); saveDiagram();
}

function undo() {
  if (!state.undoStack.length) { toast("Nothing to undo", "info"); return; }
  state.redoStack.push(JSON.stringify({ shapes: state.shapes, positions: state.nodePositions, diagram: state.diagram }));
  restoreHistory(state.undoStack.pop());
}

function redo() {
  if (!state.redoStack.length) { toast("Nothing to redo", "info"); return; }
  state.undoStack.push(JSON.stringify({ shapes: state.shapes, positions: state.nodePositions, diagram: state.diagram }));
  restoreHistory(state.redoStack.pop());
}

function worldPoint(e) {
  const rect = el.mapViewport.getBoundingClientRect();
  return {
    x: (e.clientX - rect.left) / state.zoom,
    y: (e.clientY - rect.top) / state.zoom,
  };
}

function snap(v) {
  if (!state.diagram.grid) return v;
  const g = Number(state.diagram.gridSize) || CONFIG.GRID_SIZE;
  return Math.round(v / g) * g;
}

// ═══════════════════════════════════════════════════════════════
//  BUILD GRAPH FROM NETWORK DATA
// ═══════════════════════════════════════════════════════════════

function buildGraph() {
  graphNodes = [];
  graphEdges = [];
  const n = state.network;
  const cw = Math.max(el.mapCanvas.clientWidth || 900, 800);
  const ch = Math.max(el.mapCanvas.clientHeight || 600, 500);

  // Helper to get or create position
  function getPos(ref, kind, ix, totalX, totalY, row) {
    if (state.nodePositions[ref]) return { ...state.nodePositions[ref] };
    // Auto-position using grid
    const pad = 120;
    const cols = Math.min(totalX, 6);
    const col = ix % cols;
    const r = Math.floor(ix / cols);
    return {
      x: pad + (col * (cw - pad * 2)) / Math.max(cols - 1, 1),
      y: pad + row * 150 + r * 90,
    };
  }

  // Create ISP nodes
  n.isps.forEach((isp, i) => {
    const pos = getPos("isp:" + isp.id, "isp", i, n.isps.length, n.switches.length, 1);
    graphNodes.push({
      ref: "isp:" + isp.id, kind: "isp", title: isp.name,
      sub: isp.public_ip || isp.circuit_id || "ISP", vlan: "",
      status: isp.status || "active", x: pos.x, y: pos.y, vx: 0, vy: 0,
      pinned: !!state.nodePositions["isp:" + isp.id],
      ports: isp.ports || [],
    });
  });

  // Create Switch nodes
  n.switches.forEach((sw, i) => {
    const pos = getPos("switch:" + sw.id, "switch", i, n.switches.length, n.isps.length, 2);
    graphNodes.push({
      ref: "switch:" + sw.id, kind: "switch", title: sw.name,
      sub: (sw.location || sw.management_ip || "Switch") + " / " + (sw.ports||[]).length + " ports",
      vlan: sw.vlan || "", status: sw.status || "active",
      x: pos.x, y: pos.y, vx: 0, vy: 0,
      pinned: !!state.nodePositions["switch:" + sw.id],
      ports: sw.ports || [],
    });
  });

  // Create Device nodes (discovered)
  (n.devices || []).forEach((d, i) => {
    const pos = getPos("device:" + d.id, "device", i, n.devices.length, 0, 3);
    graphNodes.push({
      ref: "device:" + d.id, kind: "device", title: d.hostname || d.ip,
      sub: (d.type || "device") + " / " + (d.ip || ""), vlan: "",
      status: d.status || "active", x: pos.x, y: pos.y, vx: 0, vy: 0,
      pinned: !!state.nodePositions["device:" + d.id],
      ports: [],
    });
  });

  // Create Wireless AP nodes
  (n.wireless || []).forEach((w, i) => {
    const pos = getPos("wireless:" + w.id, "wireless", i, n.wireless.length, 0, 4);
    graphNodes.push({
      ref: "wireless:" + w.id, kind: "wireless", title: w.ssid || "AP",
      sub: "Ch." + (w.channel || "?") + " / " + (w.signal || "?") + "dBm", vlan: "",
      status: "active", x: pos.x, y: pos.y, vx: 0, vy: 0,
      pinned: !!state.nodePositions["wireless:" + w.id],
      ports: [],
    });
  });

  // Build lookup
  const nodeMap = {};
  graphNodes.forEach(gn => nodeMap[gn.ref] = gn);

  // Create connections as edges
  n.connections.forEach(conn => {
    const srcNode = nodeMap[conn.source];
    const tgtNode = nodeMap[conn.target];
    if (!srcNode || !tgtNode) return;
    // Check if source/target is a port, resolve to parent switch
    const [srcKind, srcId] = conn.source.split(":");
    const [tgtKind, tgtId] = conn.target.split(":");
    let srcRef = conn.source;
    let tgtRef = conn.target;

    if (srcKind === "port") {
      for (const s of n.switches) {
        if ((s.ports||[]).some(p => p.id === srcId)) { srcRef = "switch:" + s.id; break; }
      }
      for (const i of n.isps||[]) {
        if ((i.ports||[]).some(p => p.id === srcId)) { srcRef = "isp:" + i.id; break; }
      }
    }
    if (tgtKind === "port") {
      for (const s of n.switches) {
        if ((s.ports||[]).some(p => p.id === tgtId)) { tgtRef = "switch:" + s.id; break; }
      }
      for (const i of n.isps||[]) {
        if ((i.ports||[]).some(p => p.id === tgtId)) { tgtRef = "isp:" + i.id; break; }
      }
    }

    const srcG = nodeMap[srcRef];
    const tgtG = nodeMap[tgtRef];
    if (!srcG || !tgtG || srcRef === tgtRef) return;

    // Check for duplicate edge
    const exists = graphEdges.some(e => (e.source === srcRef && e.target === tgtRef) || (e.source === tgtRef && e.target === srcRef));
    if (exists) return;

    graphEdges.push({
      source: srcRef, target: tgtRef,
      medium: conn.medium || "fiber",
      bandwidth: conn.bandwidth || "",
      label: conn.label || "",
      id: conn.id,
    });
  });

  // Auto-connect wireless APs to nearest switch
  graphNodes.filter(n => n.kind === "wireless").forEach(wn => {
    let nearest = null;
    let nearDist = Infinity;
    graphNodes.filter(n => n.kind === "switch").forEach(sn => {
      const d = dist(wn.x, wn.y, sn.x, sn.y);
      if (d < nearDist) { nearDist = d; nearest = sn.ref; }
    });
    if (nearest) {
      const exists = graphEdges.some(e => (e.source === wn.ref && e.target === nearest) || (e.source === nearest && e.target === wn.ref));
      if (!exists) {
        graphEdges.push({ source: wn.ref, target: nearest, medium: "wlan", bandwidth: "", label: "Wireless", id: "auto-" + wn.ref });
      }
    }
  });

  return { nodes: graphNodes, edges: graphEdges, nodeMap };
}

// ═══════════════════════════════════════════════════════════════
//  FORCE-DIRECTED LAYOUT ENGINE
// ═══════════════════════════════════════════════════════════════

function runForceLayout() {
  if (state.forceLayoutRunning) return;
  state.forceLayoutRunning = true;

  const cw = Math.max(el.mapCanvas.clientWidth || 900, 800);
  const ch = Math.max(el.mapCanvas.clientHeight || 600, 500);
  const centerX = cw / 2;
  const centerY = ch / 2;

  function step() {
    if (!state.forceLayoutRunning) return;

    // Repulsion between all nodes
    for (let i = 0; i < graphNodes.length; i++) {
      for (let j = i + 1; j < graphNodes.length; j++) {
        const a = graphNodes[i], b = graphNodes[j];
        const dx = b.x - a.x, dy = b.y - a.y;
        const d = Math.max(dist(a.x, a.y, b.x, b.y), 30);
        const force = CONFIG.FORCE_REPULSION / (d * d);
        const fx = (dx / d) * force, fy = (dy / d) * force;
        if (!a.pinned) { a.vx -= fx; a.vy -= fy; }
        if (!b.pinned) { b.vx += fx; b.vy += fy; }
      }
    }

    // Attraction along edges
    graphEdges.forEach(edge => {
      const src = graphNodes.find(n => n.ref === edge.source);
      const tgt = graphNodes.find(n => n.ref === edge.target);
      if (!src || !tgt) return;
      const dx = tgt.x - src.x, dy = tgt.y - src.y;
      const d = dist(src.x, src.y, tgt.x, tgt.y);
      const force = (d - 180) * CONFIG.FORCE_ATTRACTION;
      const fx = (dx / Math.max(d, 1)) * force, fy = (dy / Math.max(d, 1)) * force;
      if (!src.pinned) { src.vx += fx; src.vy += fy; }
      if (!tgt.pinned) { tgt.vx -= fx; tgt.vy -= fy; }
    });

    // Center gravity
    graphNodes.forEach(n => {
      if (n.pinned) return;
      const dx = centerX - n.x, dy = centerY - n.y;
      n.vx += dx * 0.0005;
      n.vy += dy * 0.0005;
    });

    // Apply velocities with damping
    let totalMovement = 0;
    graphNodes.forEach(n => {
      if (n.pinned) return;
      n.vx *= CONFIG.FORCE_DAMPING;
      n.vy *= CONFIG.FORCE_DAMPING;
      // Clamp velocity
      const speed = Math.sqrt(n.vx * n.vx + n.vy * n.vy);
      if (speed > 15) { n.vx = (n.vx / speed) * 15; n.vy = (n.vy / speed) * 15; }
      n.x += n.vx;
      n.y += n.vy;
      n.x = clamp(n.x, 60, cw - 60);
      n.y = clamp(n.y, 60, ch - 60);
      totalMovement += Math.abs(n.vx) + Math.abs(n.vy);
    });

    // Re-render with current positions
    renderGraphNow();

    // Continue if still moving
    if (totalMovement > 0.5) {
      requestAnimationFrame(step);
    } else {
      state.forceLayoutRunning = false;
      // Save final positions
      graphNodes.forEach(n => { state.nodePositions[n.ref] = { x: Math.round(n.x), y: Math.round(n.y) }; });
      savePositions();
      startTrafficAnimation();
    }
  }

  step();
}

// ═══════════════════════════════════════════════════════════════
//  TRAFFIC ANIMATION SYSTEM
// ═══════════════════════════════════════════════════════════════

function startTrafficAnimation() {
  if (trafficAnimFrame) return;
  // Create particles for each edge
  trafficParticles = [];
  graphEdges.forEach((edge, ei) => {
    const src = graphNodes.find(n => n.ref === edge.source);
    const tgt = graphNodes.find(n => n.ref === edge.target);
    if (!src || !tgt) return;
    const count = edge.medium === "fiber" ? 3 : 2;
    for (let i = 0; i < count; i++) {
      trafficParticles.push({
        edgeIdx: ei, t: i / count, speed: 0.003 + Math.random() * 0.002,
        srcRef: edge.source, tgtRef: edge.target,
        color: edge.medium === "fiber" ? "#2aaa9e" : "#d4a050",
        size: edge.medium === "fiber" ? 4 : 3,
      });
    }
  });

  function animate() {
    const svg = el.linkLayer;
    // Remove old particles
    svg.querySelectorAll(".traffic-particle").forEach(e => e.remove());

    trafficParticles.forEach(p => {
      p.t += p.speed;
      if (p.t > 1) p.t = 0;
    });
    renderTrafficParticles();
    trafficAnimFrame = requestAnimationFrame(animate);
  }
  animate();
}

function stopTrafficAnimation() {
  if (trafficAnimFrame) { cancelAnimationFrame(trafficAnimFrame); trafficAnimFrame = null; }
  trafficParticles = [];
  el.linkLayer.querySelectorAll(".traffic-particle").forEach(e => e.remove());
}

function renderTrafficParticles() {
  const svg = el.linkLayer;
  const nodeMap = {};
  graphNodes.forEach(n => nodeMap[n.ref] = n);

  trafficParticles.forEach(p => {
    const src = nodeMap[p.srcRef];
    const tgt = nodeMap[p.tgtRef];
    if (!src || !tgt) return;
    const x = lerp(src.x, tgt.x, p.t);
    const y = lerp(src.y, tgt.y, p.t);
    const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    circle.setAttribute("cx", x);
    circle.setAttribute("cy", y);
    circle.setAttribute("r", p.size);
    circle.setAttribute("fill", p.color);
    circle.setAttribute("opacity", "0.9");
    circle.setAttribute("class", "traffic-particle");
    svg.append(circle);
  });
}

// ═══════════════════════════════════════════════════════════════
//  GRAPH RENDER ENGINE
// ═══════════════════════════════════════════════════════════════

function renderGraphNow() {
  el.nodeLayer.innerHTML = "";
  el.linkLayer.innerHTML = "";
  el.shapeLayer.innerHTML = "";

  const z = state.zoom;

  // Set viewport
  el.mapViewport.style.transform = `scale(${z}) translate(${state.panX}px, ${state.panY}px)`;
  const w = Math.max(el.mapCanvas.clientWidth || 900, 800);
  const h = Math.max(el.mapCanvas.clientHeight || 600, 500);
  const pageW = Math.max(w, Number(state.diagram.pageWidth) || 900);
  const pageH = Math.max(h, Number(state.diagram.pageHeight) || 640);
  el.mapViewport.style.width = w + "px";
  el.mapViewport.style.height = h + "px";
  el.mapCanvas.classList.toggle("grid-off", !state.diagram.grid);
  el.mapCanvas.classList.toggle("page-off", !state.diagram.page);
  el.mapCanvas.style.setProperty("--diagram-bg", state.diagram.background || "var(--bg-page)");
  el.mapCanvas.style.setProperty("--diagram-grid-size", (state.diagram.gridSize || CONFIG.GRID_SIZE) + "px");
  el.mapViewport.style.setProperty("--diagram-page-width", pageW + "px");
  el.mapViewport.style.setProperty("--diagram-page-height", pageH + "px");
  el.shapeLayer.setAttribute("width", pageW);
  el.shapeLayer.setAttribute("height", pageH);
  el.linkLayer.setAttribute("width", pageW);
  el.linkLayer.setAttribute("height", pageH);

  el.zoomValue.textContent = Math.round(z * 100) + "%";
  el.statusZoom.textContent = "Zoom: " + Math.round(z * 100) + "%";

  // Render shapes
  renderShapes();

  // Draw VLAN grouping bubbles
  drawVlanGroups();

  // Render edges (connections) beneath nodes
  renderEdges();

  // Render nodes
  const nodeMap = {};
  graphNodes.forEach(gn => { nodeMap[gn.ref] = gn; });

  graphNodes.forEach(gn => {
    const el2 = createGraphNode(gn);
    el.nodeLayer.append(el2);
  });

  // Empty state
  el.emptyState.classList.toggle("is-hidden", graphNodes.length > 0);
  el.statusNodes.textContent = "Nodes: " + graphNodes.length + " / Links: " + graphEdges.length;
  syncStylePanel();

  // Render connecting preview
  if (state.connectionSource && state.waitingForSecondClick) {
    const pos = state.connectionSource;
    const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
    line.setAttribute("x1", pos.x); line.setAttribute("y1", pos.y);
    line.setAttribute("x2", pos.x); line.setAttribute("y2", pos.y + 30);
    line.setAttribute("stroke", "#c0392b"); line.setAttribute("stroke-width", "2");
    line.setAttribute("stroke-dasharray", "6 4"); line.setAttribute("opacity", "0.6");
    el.linkLayer.append(line);
  }
}

// ═══════════════════════════════════════════════════════════════
//  VLAN GROUP OVERLAY
// ═══════════════════════════════════════════════════════════════

function drawVlanGroups() {
  const groups = {};
  graphNodes.forEach(n => {
    if (n.vlan) {
      if (!groups[n.vlan]) groups[n.vlan] = [];
      groups[n.vlan].push(n);
    }
  });
  const svg = el.shapeLayer;
  Object.entries(groups).forEach(([vlanId, nodes]) => {
    if (nodes.length < 2) return;
    const xs = nodes.map(n => n.x), ys = nodes.map(n => n.y);
    const minX = Math.min(...xs), maxX = Math.max(...xs);
    const minY = Math.min(...ys), maxY = Math.max(...ys);
    const margin = 50 + (nodes.length * 5);
    const color = state.vlanColors[parseInt(vlanId) % state.vlanColors.length];
    // Background rect
    const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    rect.setAttribute("x", minX - margin); rect.setAttribute("y", minY - margin);
    rect.setAttribute("width", maxX - minX + margin * 2); rect.setAttribute("height", maxY - minY + margin * 2);
    rect.setAttribute("fill", color + "15");
    rect.setAttribute("stroke", color);
    rect.setAttribute("stroke-width", "2");
    rect.setAttribute("stroke-dasharray", "8 4");
    rect.setAttribute("rx", "12");
    rect.setAttribute("class", "vlan-group");
    svg.append(rect);
    // VLAN label
    const text = document.createElementNS("http://www.w3.org/2000/svg", "text");
    text.setAttribute("x", (minX + maxX) / 2);
    text.setAttribute("y", minY - margin + 16);
    text.setAttribute("text-anchor", "middle");
    text.setAttribute("fill", color);
    text.setAttribute("font-weight", "800");
    text.setAttribute("font-size", "12");
    text.setAttribute("class", "vlan-label");
    text.textContent = "VLAN " + vlanId;
    svg.append(text);
  });
}

// ═══════════════════════════════════════════════════════════════
//  EDGE RENDERER (with status indicators)
// ═══════════════════════════════════════════════════════════════

function renderEdges() {
  const svg = el.linkLayer;
  const nodeMap = {};
  graphNodes.forEach(n => nodeMap[n.ref] = n);

  graphEdges.forEach((edge, ei) => {
    const src = nodeMap[edge.source];
    const tgt = nodeMap[edge.target];
    if (!src || !tgt) return;

    const sx = src.x, sy = src.y;
    const tx = tgt.x, ty = tgt.y;
    const isFiber = edge.medium === "fiber";

    // Link status and styling
    const linkStatus = getLinkStatus(edge);
    const isUp = linkStatus === "up";
    const isDown = linkStatus === "down";
    const primaryColor = isDown ? "#e74c3c" : isFiber ? "#0ea5e9" : "#f59e0b";
    const glowColor = isDown ? "#fca5a5" : isFiber ? "#7dd3fc" : "#fde68a";
    const baseAlpha = isDown ? "0.5" : "1";

    // Bezier control point
    const dy = Math.abs(ty - sy);
    const cv = Math.max(24, dy * 0.35);
    const d = `M ${sx} ${sy} C ${sx} ${sy+cv}, ${tx} ${ty-cv}, ${tx} ${ty}`;

    // 1) Wide background shadow/halo for visibility
    const halo = document.createElementNS("http://www.w3.org/2000/svg", "path");
    halo.setAttribute("d", d);
    halo.setAttribute("fill", "none");
    halo.setAttribute("stroke", primaryColor);
    halo.setAttribute("stroke-width", "14");
    halo.setAttribute("opacity", "0.08");
    halo.setAttribute("stroke-linecap", "round");
    svg.append(halo);

    // 2) Outer glow line
    const glow = document.createElementNS("http://www.w3.org/2000/svg", "path");
    glow.setAttribute("d", d);
    glow.setAttribute("fill", "none");
    glow.setAttribute("stroke", isDown ? primaryColor : glowColor);
    glow.setAttribute("stroke-width", isDown ? "5" : "7");
    glow.setAttribute("opacity", isDown ? "0.3" : "0.35");
    glow.setAttribute("stroke-linecap", "round");
    svg.append(glow);

    // 3) Main connection line (thick)
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", d);
    path.setAttribute("fill", "none");
    path.setAttribute("stroke", primaryColor);
    path.setAttribute("stroke-width", isDown ? "2.5" : "4.5");
    path.setAttribute("stroke-linecap", "round");
    if (!isFiber) path.setAttribute("stroke-dasharray", "10 7");
    else if (isDown) path.setAttribute("stroke-dasharray", "6 4");
    path.setAttribute("opacity", baseAlpha);
    path.setAttribute("class", "net-link");
    svg.append(path);

    // 4) Bright inner core for active links
    if (isUp) {
      const core = document.createElementNS("http://www.w3.org/2000/svg", "path");
      core.setAttribute("d", d);
      core.setAttribute("fill", "none");
      core.setAttribute("stroke", isFiber ? "#38bdf8" : "#fbbf24");
      core.setAttribute("stroke-width", "2");
      core.setAttribute("opacity", "0.8");
      core.setAttribute("stroke-linecap", "round");
      svg.append(core);
    }

    // Midpoint position
    const t = 0.5;
    const px = (1-t)*(1-t)*(1-t)*sx + 3*(1-t)*(1-t)*t*sx + 3*(1-t)*t*t*tx + t*t*t*tx;
    const py = (1-t)*(1-t)*(1-t)*sy + 3*(1-t)*(1-t)*t*(sy+cv) + 3*(1-t)*t*t*(ty-cv) + t*t*t*ty;

    // 5) Large status indicator dot at midpoint
    const dotSize = isUp ? 7 : 6;
    // White background circle
    const dotBg = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    dotBg.setAttribute("cx", px);
    dotBg.setAttribute("cy", py);
    dotBg.setAttribute("r", String(dotSize + 2));
    dotBg.setAttribute("fill", "#ffffff");
    dotBg.setAttribute("stroke", primaryColor);
    dotBg.setAttribute("stroke-width", "2");
    svg.append(dotBg);
    // Colored inner dot
    const dot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    dot.setAttribute("cx", px);
    dot.setAttribute("cy", py);
    dot.setAttribute("r", String(dotSize));
    dot.setAttribute("fill", isDown ? "#e74c3c" : isUp ? "#22c55e" : "#f59e0b");
    svg.append(dot);

    // 6) Label
    const labelParts = [];
    if (edge.bandwidth) labelParts.push(edge.bandwidth);
    if (edge.label) labelParts.push(edge.label);
    const labelText = labelParts.join(" \u00b7 ");
    if (labelText) {
      // Background rect for label
      const text = document.createElementNS("http://www.w3.org/2000/svg", "text");
      text.setAttribute("x", px); text.setAttribute("y", py - 18);
      text.setAttribute("text-anchor", "middle");
      text.setAttribute("fill", primaryColor);
      text.setAttribute("font-weight", "800");
      text.setAttribute("font-size", "12");
      text.style.paintOrder = "stroke";
      text.style.stroke = "rgba(255,255,255,0.95)";
      text.style.strokeWidth = "4px";
      text.textContent = labelText;
      svg.append(text);
    }

    // 7) Tooltip
    const tooltip = document.createElementNS("http://www.w3.org/2000/svg", "text");
    tooltip.setAttribute("x", px);
    tooltip.setAttribute("y", py + 24);
    tooltip.setAttribute("text-anchor", "middle");
    tooltip.setAttribute("fill", "#64748b");
    tooltip.setAttribute("font-weight", "600");
    tooltip.setAttribute("font-size", "10");
    tooltip.style.paintOrder = "stroke";
    tooltip.style.stroke = "rgba(255,255,255,0.9)";
    tooltip.style.strokeWidth = "3px";
    tooltip.textContent = entityLabel(edge.source) + " \u2192 " + entityLabel(edge.target);
    svg.append(tooltip);
  });
}

function getLinkStatus(edge) {
  // Check if either endpoint is down in monitoring
  const srcMon = getMonitorInfoForRef(edge.source);
  const tgtMon = getMonitorInfoForRef(edge.target);
  if (srcMon && !srcMon.up) return "down";
  if (tgtMon && !tgtMon.up) return "down";
  if (srcMon || tgtMon) return "up";
  return "unknown";
}

// ═══════════════════════════════════════════════════════════════
//  GRAPH NODE CREATOR
// ═══════════════════════════════════════════════════════════════

function createGraphNode(gn) {
  const div = document.createElement("div");
  const style = NODE_STYLES[gn.kind] || NODE_STYLES.device;
  div.className = "node node-" + gn.kind + (gn.status === "down" ? " is-down" : "");
  div.dataset.ref = gn.ref;
  div.style.left = gn.x + "px";
  div.style.top = gn.y + "px";
  div.style.width = style.width + "px";
  div.style.borderLeftColor = style.borderColor;

  // Badge
  const badge = document.createElement("span");
  badge.className = "node-badge";
  badge.innerHTML = style.icon + " " + gn.kind.toUpperCase();
  div.append(badge);

  // Title
  const title = document.createElement("div");
  title.className = "node-title";
  title.textContent = gn.title;
  div.append(title);

  // Sub
  const sub = document.createElement("div");
  sub.className = "node-sub";
  sub.textContent = gn.sub;
  div.append(sub);

  // Status row with monitoring
  const mon = getMonitorInfoForRef(gn.ref);
  const statusDiv = document.createElement("div");
  statusDiv.className = "node-status";
  const dot = document.createElement("span");
  dot.className = "status-dot";
  if (mon) {
    dot.classList.add(mon.up ? "up" : "down");
    statusDiv.append(dot);
    statusDiv.append(mon.up ? " Up " : " Down ");
    statusDiv.append(document.createTextNode(mon.latency + "ms"));
  } else {
    dot.classList.add("up");
    statusDiv.append(dot);
    statusDiv.append(gn.status || "active");
  }
  div.append(statusDiv);

  // VLAN badge
  if (gn.vlan) {
    const v = document.createElement("div");
    v.className = "node-vlan-badge";
    const color = state.vlanColors[parseInt(gn.vlan) % state.vlanColors.length];
    v.style.background = color + "33";
    v.style.color = color;
    v.textContent = "VLAN " + gn.vlan;
    div.append(v);
  }

  // Port indicators for switches
  if (gn.ports && gn.ports.length > 0) {
    const portBar = document.createElement("div");
    portBar.className = "node-ports";
    const mx = Math.min(gn.ports.length, 10);
    gn.ports.slice(0, mx).forEach((p, idx) => {
      const dot2 = document.createElement("span");
      dot2.className = "port-dot " + (p.status === "active" ? "active" : "down");
      dot2.dataset.portRef = "port:" + p.id;
      dot2.title = p.name + " (" + p.speed + ")";
      dot2.textContent = (p.name.match(/\d+$/) || [idx + 1])[0];
      dot2.addEventListener("click", (e) => { e.stopPropagation(); handlePortClick("port:" + p.id); });
      portBar.append(dot2);
    });
    if (gn.ports.length > mx) {
      const more = document.createElement("span");
      more.className = "port-more";
      more.textContent = "+" + (gn.ports.length - mx);
      portBar.append(more);
    }
    div.append(portBar);
  }

  // Drag handler
  div.addEventListener("mousedown", (e) => {
    if (state.activeTool !== "select" || e.button !== 0) return;
    state.dragRef = gn.ref;
    state.dragOffset = { x: e.clientX - gn.x * state.zoom, y: e.clientY - gn.y * state.zoom };
    state.selectedNode = gn.ref;
    gn.pinned = true;
    div.classList.add("is-dragging");
    document.querySelectorAll(".node").forEach(d => d.classList.remove("is-selected"));
    div.classList.add("is-selected");
    e.preventDefault();
  });

  // Right-click context menu
  div.addEventListener("contextmenu", (e) => { e.preventDefault(); handleNodeContextMenu(gn.ref, e); });

  return div;
}

// ═══════════════════════════════════════════════════════════════
//  DRAG HANDLING (zoom-aware)
// ═══════════════════════════════════════════════════════════════

document.addEventListener("mousemove", (e) => {
  if (state.isPanning) {
    const dx = e.clientX - state.panStart.x;
    const dy = e.clientY - state.panStart.y;
    state.panX += dx / state.zoom;
    state.panY += dy / state.zoom;
    state.panStart = { x: e.clientX, y: e.clientY };
    el.mapViewport.style.transform = `scale(${state.zoom}) translate(${state.panX}px, ${state.panY}px)`;
    return;
  }
  if (state.dragShape) {
    const shape = state.shapes.find(s => s.id === state.dragShape.id);
    if (!shape) return;
    const p = worldPoint(e);
    shape.x = snap(p.x - state.dragShape.dx);
    shape.y = snap(p.y - state.dragShape.dy);
    renderMap();
    return;
  }
  if (state.resizeShape) {
    const shape = state.shapes.find(s => s.id === state.resizeShape.id);
    if (!shape) return;
    const p = worldPoint(e);
    const dx = (p.x - state.resizeShape.start.x) * state.resizeShape.dx;
    const dy = (p.y - state.resizeShape.start.y) * state.resizeShape.dy;
    shape.width = Math.max(24, snap(state.resizeShape.width + dx));
    shape.height = Math.max(shape.type === "line" || shape.type === "arrow" ? 0 : 18, snap(state.resizeShape.height + dy));
    shape.x = snap(state.resizeShape.x + (p.x - state.resizeShape.start.x) / 2);
    shape.y = snap(state.resizeShape.y + (p.y - state.resizeShape.start.y) / 2);
    renderMap();
    return;
  }
  if (!state.dragRef) return;
  const gn = graphNodes.find(n => n.ref === state.dragRef);
  if (!gn) return;
  const z = state.zoom;
  gn.x = (e.clientX - state.dragOffset.x) / z;
  gn.y = (e.clientY - state.dragOffset.y) / z;
  const el2 = el.nodeLayer.querySelector(`[data-ref="${state.dragRef}"]`);
  if (el2) { el2.style.left = gn.x + "px"; el2.style.top = gn.y + "px"; }
  state.nodePositions[state.dragRef] = { x: Math.round(gn.x), y: Math.round(gn.y) };
  // Re-render edges during drag for live feedback
  el.linkLayer.querySelectorAll(".net-link, .link-glow, .link-label, .link-tooltip, .traffic-particle").forEach(e => e.remove());
  renderEdges();
});

document.addEventListener("mouseup", async (e) => {
  if (state.isPanning) { state.isPanning = false; return; }
  if (state.dragShape || state.resizeShape) {
    state.dragShape = null;
    state.resizeShape = null;
    await saveShapes();
    renderMap();
    return;
  }
  if (state.dragRef) {
    const el2 = el.nodeLayer.querySelector(`[data-ref="${state.dragRef}"]`);
    if (el2) el2.classList.remove("is-dragging");
    await savePositions();
    state.dragRef = null;
    // Re-render edges fully
    el.linkLayer.querySelectorAll(".net-link, .link-glow, .link-label, .link-tooltip, .traffic-particle").forEach(e => e.remove());
    renderEdges();
  }
});

// ═══════════════════════════════════════════════════════════════
//  MAP CLICK HANDLER (enhanced for graph)
// ═══════════════════════════════════════════════════════════════

function bindMapClick() {
  el.mapCanvas.addEventListener("mousedown", (e) => {
    if (e.target.closest(".diagram-shape")) return;
    if (e.target === el.mapCanvas || e.target === el.mapViewport || e.target.id === "nodeLayer" || e.target.id === "shapeLayer") {
      if (e.button === 0 && state.activeTool === "select") {
        state.isPanning = true;
        state.panStart = { x: e.clientX, y: e.clientY };
      }
    }
  });

  el.mapCanvas.addEventListener("click", async (e) => {
    if (e.target.closest(".node") || e.target.closest(".port-dot")) return;
    if (e.target.closest(".diagram-shape")) return;
    if (state.isPanning) return;

    const pt = worldPoint(e);
    const mx = pt.x;
    const my = pt.y;
    const tool = state.activeTool;

    if (tool === "select") {
      state.selectedShapeId = null;
      syncStylePanel();
      renderMap();
      return;
    }

    if (tool === "add-isp" || tool === "add-switch" || tool === "add-node") {
      const promptText = tool === "add-isp" ? "ISP name:" : tool === "add-switch" ? "Switch name:" : "Device name:";
      const name = window.prompt(promptText);
      if (!name) return;
      const endpoint = tool === "add-isp" ? "/api/isps" : tool === "add-switch" ? "/api/switches" : "/api/devices";
      const payload = tool === "add-isp" ? { name, status: "active" } : tool === "add-switch" ? { name, port_count: "0" } : { hostname: name, type: "device" };
      try {
        pushHistory();
        const result = await api("POST", endpoint, payload);
        const ref = tool === "add-isp" ? `isp:${result.id}` : tool === "add-switch" ? `switch:${result.id}` : `device:${result.id}`;
        state.nodePositions[ref] = { x: Math.round(mx), y: Math.round(my) };
        await savePositions();
        await loadNetwork();
        toast(tool === "add-isp" ? "ISP added" : tool === "add-switch" ? "Switch added" : "Device added", "success");
      } catch (err) { toast(err.message, "error"); }
      return;
    }

    if (tool === "connect-fiber" || tool === "connect-wlan") {
      const ref = findGraphNodeAt(mx, my);
      if (!ref) { setStatus("Click on a node or port", true); return; }
      if (!state.connectionSource) {
        state.connectionSource = { ref, x: mx, y: my };
        state.waitingForSecondClick = true;
        setStatus("Source: " + entityLabel(ref) + ". Click target.");
        return;
      }
      if (state.connectionSource.ref === ref) { setStatus("Same node", true); state.connectionSource = null; return; }
      const medium = tool === "connect-fiber" ? "fiber" : "wlan";
      try {
        await api("POST", "/api/connections", { source: state.connectionSource.ref, target: ref, medium, label: "", bandwidth: "" });
        toast("Link created", "success"); await loadNetwork();
      } catch (err) { toast(err.message, "error"); }
      state.connectionSource = null; state.waitingForSecondClick = false;
      return;
    }

    if (tool.startsWith("shape-")) {
      addShape(tool.replace("shape-", ""), mx, my);
      return;
    }
  });
}

function findGraphNodeAt(x, y) {
  for (let i = graphNodes.length - 1; i >= 0; i--) {
    const gn = graphNodes[i];
    const w = (NODE_STYLES[gn.kind]?.width || 160);
    const h = gn.ports?.length > 0 ? 85 : 65;
    if (x >= gn.x - w/2 && x <= gn.x + w/2 && y >= gn.y - h/2 && y <= gn.y + h/2) return gn.ref;
  }
  return null;
}

// ═══════════════════════════════════════════════════════════════
//  PORT CLICK & CONTEXT MENU
// ═══════════════════════════════════════════════════════════════

function handlePortClick(portRef) {
  const tool = state.activeTool;
  if (tool === "connect-fiber" || tool === "connect-wlan") {
    if (!state.connectionSource) {
      state.connectionSource = { ref: portRef };
      state.waitingForSecondClick = true;
      setStatus("Source: " + entityLabel(portRef) + ". Click target.");
    } else {
      const src = state.connectionSource.ref;
      if (src === portRef) { setStatus("Must be different", true); state.connectionSource = null; return; }
      const medium = tool === "connect-fiber" ? "fiber" : "wlan";
      api("POST", "/api/connections", { source: src, target: portRef, medium, label: "", bandwidth: "" })
        .then(() => { toast("Link created", "success"); loadNetwork(); })
        .catch(e => toast(e.message, "error"));
      state.connectionSource = null; state.waitingForSecondClick = false;
    }
  }
}

function handleNodeContextMenu(ref, e) {
  const menu = document.createElement("div");
  menu.style.cssText = "position:fixed;left:"+e.clientX+"px;top:"+e.clientY+"px;"+
    "background:var(--bg-card);border:1px solid var(--border-color);border-radius:var(--radius-md);"+
    "box-shadow:var(--shadow-lg);z-index:1000;min-width:160px;padding:4px;";

  const items = [
    { label:"✏️ Edit Name", action:() => editEntityName(ref) },
    { label:"📋 Clone", action:() => cloneEntity(ref) },
    null,
  ];
  if (ref.startsWith("switch:")) {
    items.push({ label:"➕ Add Port", action:() => addPortToSwitch(ref) });
    items.push({ label:"🏷️ Set VLAN", action:() => setVlanOnEntity(ref) });
  }
  items.push(null, { label:"🗑️ Delete", action:() => deleteEntityPrompt(ref) });

  items.forEach(item => {
    if (!item) {
      const sep = document.createElement("div"); sep.style.cssText = "height:1px;background:var(--border-color);margin:4px 0;"; menu.append(sep); return;
    }
    const btn = document.createElement("button");
    btn.textContent = item.label;
    btn.style.cssText = "display:block;width:100%;text-align:left;padding:6px 12px;font-size:0.82rem;border-radius:var(--radius-sm);transition:background 0.1s;";
    btn.addEventListener("mouseenter", () => btn.style.background = "var(--bg-surface-hover)");
    btn.addEventListener("mouseleave", () => btn.style.background = "transparent");
    btn.addEventListener("click", () => { menu.remove(); item.action(); });
    menu.append(btn);
  });

  document.body.append(menu);
  const close = (ev) => { if (!menu.contains(ev.target)) { menu.remove(); document.removeEventListener("click", close); } };
  document.addEventListener("click", close);
}

async function editEntityName(ref) {
  const entry = findEntityData(ref);
  if (!entry) return;
  const name = prompt("New name:", entry.name || entry.hostname || "");
  if (name && name.trim()) {
    const kind = ref.split(":")[0];
    const endpoint = kind === "isp" ? "/api/isps/" : "/api/switches/";
    await updateEntity(endpoint + entry.id, { name: name.trim() });
  }
}

async function cloneEntity(ref) {
  const entry = findEntityData(ref);
  if (!entry) return;
  const kind = ref.split(":")[0];
  const endpoint = kind === "isp" ? "/api/isps" : "/api/switches";
  const payload = kind === "isp"
    ? { name: (entry.name||"Clone")+" (clone)", public_ip: entry.public_ip||"", circuit_id: entry.circuit_id||"", contact: entry.contact||"" }
    : { name: (entry.name||"Clone")+" (clone)", location: entry.location||"", management_ip: entry.management_ip||"", model: entry.model||"", port_count: "0" };
  await createEntity(endpoint, payload, "Cloned");
}

async function deleteEntityPrompt(ref) {
  const label = entityLabel(ref);
  if (!confirm('Delete "'+label+'"?')) return;
  const kind = ref.split(":")[0];
  let collection;
  if (kind === "isp") collection = "isps";
  else if (kind === "switch") collection = "switches";
  else if (kind === "device") collection = "devices";
  else return;
  await deleteEntity(collection, ref.split(":")[1]);
}

async function addPortToSwitch(ref) {
  const swId = ref.split(":")[1];
  const name = prompt("Port name:");
  if (name && name.trim()) await createEntity("/api/ports", { switch_id: swId, name: name.trim(), speed: "1G", count: "1" }, "Port added");
}

async function setVlanOnEntity(ref) {
  const entry = findEntityData(ref);
  if (!entry) return;
  const vlan = prompt("VLAN ID:", entry.vlan || "");
  if (vlan !== null) await updateEntity("/api/switches/"+ref.split(":")[1], { vlan: vlan.trim() });
}

// ═══════════════════════════════════════════════════════════════
//  SHAPES RENDER
// ═══════════════════════════════════════════════════════════════

function renderShapes() {
  const svg = el.shapeLayer;
  const defs = document.createElementNS("http://www.w3.org/2000/svg", "defs");
  defs.innerHTML = '<marker id="diagramArrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 Z" fill="#2aaa9e"></path></marker>';
  svg.append(defs);
  state.shapes.forEach(shape => {
    shape = normalizeShape(shape);
    const common = (node) => {
      node.dataset.shapeId = shape.id;
      node.classList.add("diagram-shape");
      if (shape.id === state.selectedShapeId) node.classList.add("is-selected");
      node.style.pointerEvents = "auto";
      node.addEventListener("mousedown", (e) => startShapeDrag(e, shape.id));
      node.addEventListener("dblclick", (e) => { e.stopPropagation(); editShapeText(shape.id); });
      node.addEventListener("contextmenu", (e) => { e.preventDefault(); state.selectedShapeId = shape.id; syncStylePanel(); renderMap(); });
      return node;
    };

    if (shape.type === "rect" || shape.type === "rounded" || shape.type === "note") {
      const r = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      r.setAttribute("x", shape.x - shape.width/2); r.setAttribute("y", shape.y - shape.height/2);
      r.setAttribute("width", shape.width); r.setAttribute("height", shape.height);
      r.setAttribute("fill", shape.fill || shape.color+"33"); r.setAttribute("stroke", shape.stroke || shape.color);
      r.setAttribute("stroke-width", shape.strokeWidth || "2");
      if (shape.type === "rounded") r.setAttribute("rx", "10");
      if (shape.type === "note") r.setAttribute("stroke-dasharray", "6 4");
      svg.append(common(r));
    } else if (shape.type === "ellipse") {
      const c = document.createElementNS("http://www.w3.org/2000/svg", "ellipse");
      c.setAttribute("cx", shape.x); c.setAttribute("cy", shape.y);
      c.setAttribute("rx", shape.width / 2); c.setAttribute("ry", shape.height / 2);
      c.setAttribute("fill", shape.fill); c.setAttribute("stroke", shape.stroke);
      c.setAttribute("stroke-width", shape.strokeWidth);
      svg.append(common(c));
    } else if (shape.type === "diamond") {
      const p = document.createElementNS("http://www.w3.org/2000/svg", "polygon");
      p.setAttribute("points", `${shape.x},${shape.y-shape.height/2} ${shape.x+shape.width/2},${shape.y} ${shape.x},${shape.y+shape.height/2} ${shape.x-shape.width/2},${shape.y}`);
      p.setAttribute("fill", shape.fill); p.setAttribute("stroke", shape.stroke);
      p.setAttribute("stroke-width", shape.strokeWidth);
      svg.append(common(p));
    } else if (shape.type === "line" || shape.type === "arrow") {
      const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
      line.setAttribute("x1", shape.x - shape.width/2); line.setAttribute("y1", shape.y - shape.height/2);
      line.setAttribute("x2", shape.x + shape.width/2); line.setAttribute("y2", shape.y + shape.height/2);
      line.setAttribute("stroke", shape.stroke || shape.color);
      line.setAttribute("stroke-width", shape.strokeWidth || 2);
      line.setAttribute("stroke-linecap", "round");
      if (shape.type === "arrow" && state.diagram.arrows) line.setAttribute("marker-end", "url(#diagramArrow)");
      svg.append(common(line));
    } else if (shape.type === "label") {
      const t = document.createElementNS("http://www.w3.org/2000/svg", "text");
      t.setAttribute("x", shape.x); t.setAttribute("y", shape.y);
      t.setAttribute("fill", shape.color); t.setAttribute("font-size", shape.fontSize||14);
      t.setAttribute("font-weight", "700"); t.setAttribute("text-anchor", "middle");
      t.setAttribute("dominant-baseline", "middle");
      t.style.paintOrder = "stroke"; t.style.stroke = "rgba(255,255,255,0.9)"; t.style.strokeWidth = "3px";
      t.textContent = shape.text;
      svg.append(common(t));
    }

    if (shape.id === state.selectedShapeId) {
      drawShapeSelection(svg, shape);
    }
  });
}

function drawShapeSelection(svg, shape) {
  const box = document.createElementNS("http://www.w3.org/2000/svg", "rect");
  box.setAttribute("x", shape.x - shape.width/2 - 6);
  box.setAttribute("y", shape.y - shape.height/2 - 6);
  box.setAttribute("width", shape.width + 12);
  box.setAttribute("height", shape.height + 12);
  box.setAttribute("fill", "none");
  box.setAttribute("stroke", "#0ea5e9");
  box.setAttribute("stroke-width", "1.5");
  box.setAttribute("stroke-dasharray", "4 3");
  box.setAttribute("class", "shape-selection");
  svg.append(box);
  [["nw",-1,-1],["ne",1,-1],["sw",-1,1],["se",1,1]].forEach(([dir, dx, dy]) => {
    const h = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    h.setAttribute("x", shape.x + dx * shape.width/2 - 5);
    h.setAttribute("y", shape.y + dy * shape.height/2 - 5);
    h.setAttribute("width", "10"); h.setAttribute("height", "10");
    h.setAttribute("rx", "2");
    h.setAttribute("fill", "#ffffff");
    h.setAttribute("stroke", "#0ea5e9");
    h.style.pointerEvents = "auto";
    h.style.cursor = dir + "-resize";
    h.addEventListener("mousedown", (e) => startShapeResize(e, shape.id, dx, dy));
    svg.append(h);
  });
}

function startShapeDrag(e, shapeId) {
  if (state.activeTool !== "select" || e.button !== 0) return;
  const shape = state.shapes.find(s => s.id === shapeId);
  if (!shape) return;
  pushHistory();
  state.selectedShapeId = shapeId;
  state.selectedNode = null;
  const p = worldPoint(e);
  state.dragShape = { id: shapeId, dx: p.x - shape.x, dy: p.y - shape.y };
  syncStylePanel();
  e.preventDefault();
  e.stopPropagation();
  renderMap();
}

function startShapeResize(e, shapeId, dx, dy) {
  const shape = state.shapes.find(s => s.id === shapeId);
  if (!shape) return;
  pushHistory();
  state.selectedShapeId = shapeId;
  state.resizeShape = { id: shapeId, dx, dy, start: worldPoint(e), width: shape.width, height: shape.height, x: shape.x, y: shape.y };
  e.preventDefault();
  e.stopPropagation();
}

function editShapeText(shapeId) {
  const shape = state.shapes.find(s => s.id === shapeId);
  if (!shape) return;
  const text = prompt("Text:", shape.text || "");
  if (text === null) return;
  pushHistory();
  shape.text = text;
  if (shape.type !== "label" && text) shape.label = text;
  saveShapes();
  renderMap();
}

function addShape(type, x, y) {
  pushHistory();
  const shape = normalizeShape({
    id: makeShapeId(),
    type,
    x: snap(x),
    y: snap(y),
    width: type === "label" ? 120 : type === "line" || type === "arrow" ? 140 : 120,
    height: type === "label" ? 32 : type === "line" || type === "arrow" ? 0 : 80,
    text: type === "label" ? "Label" : "",
    fill: "#2aaa9e22",
    stroke: "#2aaa9e",
    color: "#1f2428",
    fontSize: 14,
  });
  if (type === "label") {
    const text = prompt("Label text:", "Label");
    if (text === null) { state.undoStack.pop(); return; }
    shape.text = text || "Label";
  }
  state.shapes.push(shape);
  state.selectedShapeId = shape.id;
  saveShapes();
  renderMap();
}

// ═══════════════════════════════════════════════════════════════
//  ZOOM (with wheel and pan)
// ═══════════════════════════════════════════════════════════════

function bindZoom() {
  el.zoomIn.addEventListener("click", () => setZoom(state.zoom + CONFIG.ZOOM_STEP));
  el.zoomOut.addEventListener("click", () => setZoom(state.zoom - CONFIG.ZOOM_STEP));
  el.mapCanvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    const delta = e.deltaY > 0 ? -CONFIG.ZOOM_STEP : CONFIG.ZOOM_STEP;
    setZoom(state.zoom + delta);
  }, { passive: false });
}

function setZoom(z) {
  state.zoom = Math.min(Math.max(Number(z.toFixed(2)), CONFIG.ZOOM_MIN), CONFIG.ZOOM_MAX);
  el.zoomIn.disabled = state.zoom >= CONFIG.ZOOM_MAX;
  el.zoomOut.disabled = state.zoom <= CONFIG.ZOOM_MIN;
  renderMap();
}

// ═══════════════════════════════════════════════════════════════
//  MAIN RENDER FUNCTIONS
// ═══════════════════════════════════════════════════════════════

function render() {
  updateMetrics(); updateFormSelects(); renderInventory(); renderVlanList();
  if (state.view === "topology") renderMap();
}

function updateMetrics() {
  const n = state.network; const pts = allPorts(); const devices = n.devices||[]; const wireless = n.wireless||[];
  el.metricIsps.textContent = n.isps.length; el.metricSwitches.textContent = n.switches.length;
  el.metricDevices.textContent = devices.length; el.metricLinks.textContent = n.connections.length;
  el.metricPorts.textContent = pts.length; el.metricWireless.textContent = wireless.length;
  el.statusNodes.textContent = "Nodes: " + (n.isps.length + n.switches.length + devices.length);
  refreshMonitorDot();
}

function renderMap() {
  if (state.view !== "topology") return;

  // Stop previous animations
  stopTrafficAnimation();
  state.forceLayoutRunning = false;

  // Build graph from current network data
  const graph = buildGraph();
  graphNodes = graph.nodes;
  graphEdges = graph.edges;

  // Initial render
  renderGraphNow();

  // Run force layout if positions aren't saved
  const hasSavedPositions = graphNodes.some(n => n.pinned);
  if (!hasSavedPositions && graphNodes.length > 0) {
    runForceLayout();
  } else {
    // Save positions for any unpinned nodes
    graphNodes.forEach(n => {
      if (!state.nodePositions[n.ref]) {
        state.nodePositions[n.ref] = { x: Math.round(n.x), y: Math.round(n.y) };
      }
    });
    startTrafficAnimation();
  }
}

// ═══════════════════════════════════════════════════════════════
//  INVENTORY RENDER
// ═══════════════════════════════════════════════════════════════

function renderInventory() {
  const filter = el.invSearch.value.trim().toLowerCase();
  const n = state.network;
  let html = "";

  if (n.isps.length > 0) {
    html += '<div class="inv-section"><div class="inv-section-header"><h4>ISPs</h4><span class="inv-count">'+n.isps.length+'</span></div>';
    n.isps.forEach(isp => {
      if (filter && !isp.name.toLowerCase().includes(filter)) return;
      html += invCard(isp.name, isp.public_ip||isp.circuit_id||"No details", "isps", isp.id, isp.status);
    });
    html += '</div>';
  }

  if (n.switches.length > 0) {
    html += '<div class="inv-section"><div class="inv-section-header"><h4>Switches</h4><span class="inv-count">'+n.switches.length+'</span></div>';
    n.switches.forEach(sw => {
      if (filter && !sw.name.toLowerCase().includes(filter)) return;
      const detail = (sw.location||sw.management_ip||"")+" / "+(sw.ports||[]).length+" ports";
      const extra = (sw.ports||[]).slice(0,3).map(p => '<span class="extra-chip">'+esc(p.name)+'</span>').join("");
      html += invCard(sw.name, detail, "switches", sw.id, sw.status, extra);
    });
    html += '</div>';
  }

  const devices = n.devices||[];
  if (devices.length > 0) {
    html += '<div class="inv-section"><div class="inv-section-header"><h4>Devices</h4><span class="inv-count">'+devices.length+'</span></div>';
    devices.forEach(d => {
      if (filter && !(d.hostname||"").toLowerCase().includes(filter) && !(d.ip||"").includes(filter)) return;
      html += invCard(d.hostname||d.ip, (d.type||"device")+" / "+(d.ip||""), "devices", d.id, d.status);
    });
    html += '</div>';
  }

  const wireless = n.wireless||[];
  if (wireless.length > 0) {
    html += '<div class="inv-section"><div class="inv-section-header"><h4>Wireless</h4><span class="inv-count">'+wireless.length+'</span></div>';
    wireless.forEach(w => {
      if (filter && !(w.ssid||"").toLowerCase().includes(filter)) return;
      html += invCard(w.ssid||"AP", "Ch."+(w.channel||"?")+" / "+(w.signal||"?")+"dBm");
    });
    html += '</div>';
  }

  if (n.connections.length > 0) {
    html += '<div class="inv-section"><div class="inv-section-header"><h4>Links</h4><span class="inv-count">'+n.connections.length+'</span></div>';
    n.connections.forEach(c => {
      const src = entityLabel(c.source); const tgt = entityLabel(c.target);
      if (filter && !src.toLowerCase().includes(filter) && !tgt.toLowerCase().includes(filter)) return;
      const detail = c.medium.toUpperCase()+(c.bandwidth?" / "+c.bandwidth:"");
      html += invCard(src+" \u2192 "+tgt, detail, "connections", c.id);
    });
    html += '</div>';
  }

  const vlans = n.vlans||[];
  if (vlans.length > 0) {
    html += '<div class="inv-section"><div class="inv-section-header"><h4>VLANs</h4><span class="inv-count">'+vlans.length+'</span></div>';
    vlans.forEach(v => html += invCard("VLAN "+v.id, v.name||"", "vlans", v.id));
  }

  if (!html) html = '<div class="inv-empty">'+(filter?"No items match your search":"No network items yet")+'</div>';
  el.invContent.innerHTML = html;
  el.invContent.querySelectorAll("[data-delete]").forEach(btn => {
    btn.addEventListener("click", (e) => { e.stopPropagation(); deleteEntity(btn.dataset.collection, btn.dataset.delete); });
  });
}

function invCard(title, detail, collection, id, status, extra) {
  const dot = status ? '<span class="inv-status-dot" style="background:'+(status==="active"?"var(--status-up)":"var(--status-down)")+'"></span>' : "";
  const del = collection&&id ? `<button class="inv-delete-btn" data-collection="${collection}" data-delete="${id}" title="Delete">\u2715</button>` : "";
  return `<div class="inv-card"><div class="inv-card-header"><span class="inv-card-name">${dot}${esc(title)}</span>${del}</div>
    <div class="inv-card-detail">${esc(detail)}</div>${extra?'<div class="inv-card-extra">'+extra+'</div>':''}</div>`;
}

function renderVlanList() {
  const vlans = state.network.vlans||[];
  el.vlanList.innerHTML = vlans.length === 0
    ? '<div style="font-size:0.8rem;color:var(--text-muted);padding:8px 0;">No VLANs created yet</div>'
    : vlans.map(v => `<div style="display:flex;justify-content:space-between;padding:4px 0;font-size:0.82rem;border-bottom:1px solid var(--border-light);">
      <span><strong>VLAN ${v.id}</strong></span><span style="color:var(--text-muted)">${esc(v.name||"")}</span></div>`).join("");
}

// ═══════════════════════════════════════════════════════════════
//  DASHBOARD
// ═══════════════════════════════════════════════════════════════

function renderDashboard() {
  if (state.view !== "dashboard") return;
  const n = state.network; const pts = allPorts(); const dev = n.devices||[]; const wl = n.wireless||[];
  const html = `
  <div class="dashboard-view is-active">
    <div class="dash-header"><h2>📊 Network Dashboard</h2><p>Real-time overview of your network infrastructure</p></div>
    <div class="dash-stats">
      <div class="dash-stat-card"><div class="stat-top"><span class="stat-icon">🌐</span><span class="stat-value" style="color:var(--accent-amber)">${n.isps.length}</span></div><div class="stat-label">Internet Service Providers</div></div>
      <div class="dash-stat-card"><div class="stat-top"><span class="stat-icon">🔌</span><span class="stat-value" style="color:var(--accent-teal)">${n.switches.length}</span></div><div class="stat-label">Network Switches</div></div>
      <div class="dash-stat-card"><div class="stat-top"><span class="stat-icon">💻</span><span class="stat-value" style="color:var(--accent-blue)">${dev.length}</span></div><div class="stat-label">Discovered Devices</div></div>
      <div class="dash-stat-card"><div class="stat-top"><span class="stat-icon">🔗</span><span class="stat-value" style="color:var(--accent-purple)">${n.connections.length}</span></div><div class="stat-label">Network Links</div></div>
      <div class="dash-stat-card"><div class="stat-top"><span class="stat-icon">🔌</span><span class="stat-value" style="color:var(--accent-green)">${pts.length}</span></div><div class="stat-label">Ports</div></div>
      <div class="dash-stat-card"><div class="stat-top"><span class="stat-icon">📶</span><span class="stat-value" style="color:var(--status-warn)">${wl.length}</span></div><div class="stat-label">Wireless APs</div></div>
    </div>
    <div class="dash-grid">
      <div class="dash-panel"><div class="dash-panel-header"><h3>🔔 Recent Alerts</h3><span id="alertCount" style="font-size:0.8rem;color:var(--text-muted)"></span></div><div class="dash-panel-body" id="dashAlerts"><div style="text-align:center;color:var(--text-muted);padding:20px;">Loading...</div></div></div>
      <div class="dash-panel"><div class="dash-panel-header"><h3>📋 Recent Logs</h3></div><div class="dash-panel-body" id="dashLogs"><div style="text-align:center;color:var(--text-muted);padding:20px;">Loading...</div></div></div>
    </div>
    <div class="dash-panel dash-panel-wide"><div class="dash-panel-header"><h3>🚀 Quick Actions</h3></div><div class="dash-panel-body" style="display:flex;gap:8px;flex-wrap:wrap;">
      <button class="btn btn-sm btn-secondary" onclick="document.getElementById('scanBtn').click()">🔍 Scan Network</button>
      <button class="btn btn-sm btn-secondary" onclick="exportJSON()">📥 Export JSON</button>
      <button class="btn btn-sm btn-secondary" onclick="exportCSV()">📥 Export CSV</button>
      <button class="btn btn-sm btn-secondary" onclick="location.reload()">🔄 Refresh</button>
    </div></div>
  </div>`;

  const existing = el.mapCanvas.parentElement.querySelector(".dashboard-view");
  if (existing) existing.remove();
  el.mapCanvas.insertAdjacentHTML("afterend", html);
  loadAlerts().then(() => renderDashAlerts());
  loadLogs().then(() => renderDashLogs());
}

function renderDashAlerts() {
  const c = document.getElementById("dashAlerts"); const cnt = document.getElementById("alertCount");
  if (!c) return; const alerts = state.alerts.slice(0,15);
  if (cnt) cnt.textContent = alerts.length+" alerts";
  c.innerHTML = alerts.length === 0 ? '<div style="text-align:center;color:var(--text-muted);padding:20px;">No alerts</div>'
    : alerts.map(a => `<div class="alert-item"><span class="alert-level ${a.level}">${a.level.toUpperCase()}</span><span class="alert-title">${esc(a.title)}</span><span class="alert-time">${(a.timestamp||"").includes("T")?a.timestamp.split("T")[1].slice(0,5):""}</span></div>`).join("");
}

function renderDashLogs() {
  const c = document.getElementById("dashLogs"); if (!c) return; const logs = state.logs.slice(0,15);
  c.innerHTML = logs.length === 0 ? '<div style="text-align:center;color:var(--text-muted);padding:20px;">No log entries</div>'
    : logs.map(l => `<div class="log-row"><span class="log-type">[${esc(l.type||"?")}]</span><span class="log-msg">${esc(l.message||"")}</span><span class="log-user">${esc(l.user||"")}</span><span class="log-time">${(l.timestamp||"").includes("T")?l.timestamp.split("T")[1].slice(0,5):""}</span></div>`).join("");
}

// ═══════════════════════════════════════════════════════════════
//  MODALS
// ═══════════════════════════════════════════════════════════════

function showModal(title, bodyHtml, footerHtml) {
  el.modalTitle.textContent = title; el.modalBody.innerHTML = bodyHtml;
  el.modalFooter.innerHTML = footerHtml||""; el.modalOverlay.classList.add("is-visible");
}
function closeModal() { el.modalOverlay.classList.remove("is-visible"); }
function bindModal() {
  el.modalCloseBtn.addEventListener("click", closeModal);
  el.modalOverlay.addEventListener("click", (e) => { if (e.target === el.modalOverlay) closeModal(); });
}

el.alertsBtn.addEventListener("click", async () => {
  await loadAlerts();
  const alerts = state.alerts.slice(0,100);
  const html = alerts.length === 0 ? '<div style="text-align:center;padding:20px;color:var(--text-muted)">No alerts</div>'
    : alerts.map(a => `<div class="alert-item"><span class="alert-level ${a.level}">${a.level.toUpperCase()}</span><span class="alert-title">${esc(a.title)}</span><span class="alert-time">${(a.timestamp||"").includes("T")?a.timestamp.split("T")[1].slice(0,5)+" "+a.timestamp.split("T")[0]:""}</span></div>`).join("");
  showModal("🔔 Network Alerts ("+alerts.length+")", html, '<button class="btn btn-sm btn-secondary" onclick="closeModal()">Close</button>');
});

el.logsBtn.addEventListener("click", async () => {
  await loadLogs();
  const logs = state.logs.slice(0,100);
  const html = logs.length === 0 ? '<div style="text-align:center;padding:20px;color:var(--text-muted)">No logs</div>'
    : logs.map(l => `<div class="log-row"><span class="log-type">[${esc(l.type||"?")}]</span><span class="log-msg">${esc(l.message||"")}</span><span class="log-user">${esc(l.user||"")}</span><span class="log-time">${(l.timestamp||"").includes("T")?l.timestamp.split("T")[1].slice(0,5)+" "+l.timestamp.split("T")[0]:""}</span></div>`).join("");
  showModal("📋 Event Logs ("+logs.length+")", html, '<button class="btn btn-sm btn-secondary" onclick="closeModal()">Close</button>');
});

el.exportBtn.addEventListener("click", () => {
  showModal("📤 Export Network",
    '<div style="display:flex;flex-direction:column;gap:10px;padding:10px 0;">' +
    '<button class="btn btn-primary" onclick="exportJSON();closeModal()" style="width:auto">📥 Export as JSON</button>' +
    '<button class="btn btn-secondary" onclick="exportCSV();closeModal()" style="width:auto">📥 Export as CSV</button></div>',
    '<button class="btn btn-sm btn-secondary" onclick="closeModal()">Cancel</button>');
});

async function exportJSON() {
  try {
    const data = await api("GET", "/api/export/json");
    downloadBlob(new Blob([JSON.stringify(data,null,2)], {type:"application/json"}), "network_export.json");
    toast("Exported as JSON", "success");
  } catch (e) { toast("Export failed: "+e.message, "error"); }
}

async function exportCSV() {
  try {
    const resp = await fetch("/api/export/csv", {headers:{"Authorization":"Bearer "+state.token}});
    downloadBlob(new Blob([await resp.text()], {type:"text/csv"}), "network_export.csv");
    toast("Exported as CSV", "success");
  } catch (e) { toast("Export failed: "+e.message, "error"); }
}

function downloadBlob(blob, filename) { const url = URL.createObjectURL(blob); const a = document.createElement("a"); a.href=url; a.download=filename; a.click(); URL.revokeObjectURL(url); }

// ═══════════════════════════════════════════════════════════════
//  THEME
// ═══════════════════════════════════════════════════════════════

function updateTheme() {
  document.documentElement.setAttribute("data-theme", state.isDark ? "dark" : "light");
  el.themeToggle.textContent = state.isDark ? "☀️" : "🌙";
  localStorage.setItem("nm_theme", state.isDark ? "dark" : "light");
}
el.themeToggle.addEventListener("click", () => { state.isDark = !state.isDark; updateTheme(); });

// ═══════════════════════════════════════════════════════════════
//  NETWORK SCANNING
// ═══════════════════════════════════════════════════════════════

let scanPollTimer = null;
el.scanBtn.addEventListener("click", async () => {
  if (el.scanProgress.classList.contains("is-visible")) {
    await api("POST", "/api/scan/stop"); clearScanPoll();
    el.scanProgress.classList.remove("is-visible"); setStatus("Scan stopped"); return;
  }
  const subnet = prompt("Enter subnet to scan:", "192.168.1.0/24");
  if (!subnet) return;
  try {
    const result = await api("POST", "/api/scan/start", { subnet });
    if (result.status === "already_running") { setStatus("Scan already running", true); return; }
    el.scanProgress.classList.add("is-visible"); setStatus("Scanning "+subnet+"...");
    startScanPoll();
  } catch (e) { toast(e.message, "error"); }
});

el.scanStopBtn.addEventListener("click", async () => {
  await api("POST", "/api/scan/stop"); clearScanPoll();
  el.scanProgress.classList.remove("is-visible"); setStatus("Scan stopped");
});

function startScanPoll() {
  clearScanPoll();
  scanPollTimer = setInterval(async () => {
    try {
      const data = await api("GET", "/api/scan");
      el.progressFill.style.width = data.percent+"%"; el.progressText.textContent = data.percent+"%";
      el.progressFound.textContent = "— "+data.found.length+" found";
      if (data.status === "complete") {
        clearScanPoll(); el.scanProgress.classList.remove("is-visible");
        toast("Scan complete: "+data.found.length+" devices found", "success");
        await loadNetwork();
      } else if (data.status === "stopped" || data.status === "error") {
        clearScanPoll(); el.scanProgress.classList.remove("is-visible"); setStatus("Scan "+data.status);
      }
    } catch (e) { clearScanPoll(); el.scanProgress.classList.remove("is-visible"); }
  }, 1000);
}
function clearScanPoll() { if (scanPollTimer) { clearInterval(scanPollTimer); scanPollTimer = null; } }

// ═══════════════════════════════════════════════════════════════
//  AUTO LAYOUT BUTTON
// ═══════════════════════════════════════════════════════════════

el.autoLayoutBtn.addEventListener("click", () => {
  state.nodePositions = {};
  savePositions().then(() => { loadNetwork(); toast("Running auto layout...", "info"); });
});

el.refreshBtn.addEventListener("click", loadNetwork);
el.refreshInventoryBtn.addEventListener("click", renderInventory);
el.invSearch.addEventListener("input", renderInventory);

// ═══════════════════════════════════════════════════════════════
//  STATUS & TOAST
// ═══════════════════════════════════════════════════════════════

function setStatus(msg, isError) {
  el.statusMsg.textContent = msg;
  el.statusMsg.classList.toggle("is-error", !!isError);
}

function toast(msg, type) {
  type = type || "info";
  const div = document.createElement("div");
  div.className = "toast is-" + type;
  div.textContent = msg;
  el.toastContainer.append(div);
  setTimeout(() => { div.style.opacity = "0"; div.style.transition = "opacity 0.3s"; setTimeout(() => div.remove(), 300); }, 3500);
}

// ═══════════════════════════════════════════════════════════════
//  KEYBOARD SHORTCUTS
// ═══════════════════════════════════════════════════════════════

document.addEventListener("keydown", (e) => {
  if (e.ctrlKey && e.key.toLowerCase() === "z") { e.preventDefault(); undo(); }
  if (e.ctrlKey && e.key.toLowerCase() === "y") { e.preventDefault(); redo(); }
  if (e.key === "Escape") { closeModal(); state.connectionSource = null; state.waitingForSecondClick = false; }
  if (e.key === "Delete" && state.selectedShapeId) { e.preventDefault(); deleteSelectedShape(); return; }
  if (e.key === "Delete" && state.selectedNode) deleteEntityPrompt(state.selectedNode);
});

// ═══════════════════════════════════════════════════════════════
//  INITIALIZATION
// ═══════════════════════════════════════════════════════════════

async function init() {
  state.isDark = localStorage.getItem("nm_theme") === "dark";
  updateTheme();
  setupDiagramEditor();
  bindSidebarTabs(); bindForms(); bindTools(); bindMapClick(); bindZoom(); bindModal(); bindViewToggle();

  el.loginForm.addEventListener("submit", (e) => { e.preventDefault(); login(el.loginUser.value, el.loginPass.value); });
  el.logoutBtn.addEventListener("click", logout);

  const valid = await verifySession();
  if (!valid) showLogin();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
