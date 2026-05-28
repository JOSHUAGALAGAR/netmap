const NODE_POSITION_KEY = "networkMapper.nodePositions.v1";
const SHAPES_KEY = "networkMapper.shapes.v1";
const ZOOM_MIN = 0.5;
const ZOOM_MAX = 1.8;
const ZOOM_STEP = 0.1;

const state = {
  network: { isps: [], switches: [], connections: [] },
  nodePositions: loadNodePositions(),
  shapes: loadShapes(),
  zoom: 1,
  activeTool: "select",
  connectionSource: null,
};

const elements = {
  ispCount: document.querySelector("#ispCount"),
  switchCount: document.querySelector("#switchCount"),
  portCount: document.querySelector("#portCount"),
  connectionCount: document.querySelector("#connectionCount"),
  statusLine: document.querySelector("#statusLine"),
  portSwitchSelect: document.querySelector("#portSwitchSelect"),
  sourceSelect: document.querySelector("#sourceSelect"),
  targetSelect: document.querySelector("#targetSelect"),
  sourceSwitchSelect: document.querySelector("#sourceSwitchSelect"),
  sourcePortSelect: document.querySelector("#sourcePortSelect"),
  targetSwitchSelect: document.querySelector("#targetSwitchSelect"),
  targetPortSelect: document.querySelector("#targetPortSelect"),
  mapSubtitle: document.querySelector("#mapSubtitle"),
  mapCanvas: document.querySelector("#mapCanvas"),
  mapSpacer: document.querySelector("#mapSpacer"),
  mapViewport: document.querySelector("#mapViewport"),
  linkLayer: document.querySelector("#linkLayer"),
  nodeLayer: document.querySelector("#nodeLayer"),
  shapeLayer: document.querySelector("#shapeLayer"),
  emptyState: document.querySelector("#emptyState"),
  ispList: document.querySelector("#ispList"),
  switchList: document.querySelector("#switchList"),
  connectionList: document.querySelector("#connectionList"),
  refreshButton: document.querySelector("#refreshButton"),
  resetLayoutButton: document.querySelector("#resetLayoutButton"),
  zoomOutButton: document.querySelector("#zoomOutButton"),
  zoomResetButton: document.querySelector("#zoomResetButton"),
  zoomInButton: document.querySelector("#zoomInButton"),
  zoomValue: document.querySelector("#zoomValue"),
};

function setStatus(message, isError) {
  if (isError === undefined) isError = false;
  elements.statusLine.textContent = message;
  if (isError) {
    elements.statusLine.classList.add("is-error");
  } else {
    elements.statusLine.classList.remove("is-error");
  }
}

async function apiRequest(path, options) {
  if (options === undefined) options = {};
  var headers = { "Content-Type": "application/json" };
  for (var k in options.headers) headers[k] = options.headers[k];
  options.headers = headers;
  var response = await fetch(path, options);
  var payload = await response.json();
  if (!response.ok) {
    throw new Error(payload.error || "Request failed");
  }
  return payload;
}

async function loadNetwork() {
  state.network = await apiRequest("/api/network");
  render();
}

function formToObject(form) {
  return Object.fromEntries(new FormData(form).entries());
}

function bindTabs() {
  document.querySelectorAll(".tab").forEach(function (button) {
    button.addEventListener("click", function () {
      switchTab(button.dataset.tab);
    });
  });
}

function switchTab(tabName) {
  document.querySelectorAll(".tab").forEach(function (tab) { tab.classList.remove("is-active"); });
  document.querySelectorAll(".asset-form").forEach(function (form) { form.classList.remove("is-active"); });
  var targetTab = document.querySelector('[data-tab="' + tabName + '"]');
  if (targetTab) targetTab.classList.add("is-active");
  var targetForm = document.querySelector('[data-form="' + tabName + '"]');
  if (targetForm) targetForm.classList.add("is-active");
}

function bindForms() {
  document.querySelector("#ispForm").addEventListener("submit", function (event) {
    submitForm(event, "/api/isps", "ISP added");
  });
  document.querySelector("#switchForm").addEventListener("submit", function (event) {
    submitForm(event, "/api/switches", "Switch added");
  });
  document.querySelector("#portForm").addEventListener("submit", function (event) {
    submitForm(event, "/api/ports", "Port(s) added");
  });
  document.querySelector("#connectionForm").addEventListener("submit", function (event) {
    event.preventDefault();
    var payload = getConnectionFormPayload(event.currentTarget);
    if (!payload.source || !payload.target) {
      setStatus("Please select both a source port and a target port", true);
      return;
    }
    if (payload.source === payload.target) {
      setStatus("Source and target ports must be different", true);
      return;
    }
    submitPayload("/api/connections", payload, "Link added (port-to-port)", event.currentTarget);
  });
  elements.refreshButton.addEventListener("click", function () { loadNetwork(); });
  elements.resetLayoutButton.addEventListener("click", resetSavedLayout);
  elements.zoomOutButton.addEventListener("click", function () { setZoom(state.zoom - ZOOM_STEP); });
  elements.zoomInButton.addEventListener("click", function () { setZoom(state.zoom + ZOOM_STEP); });
  elements.zoomResetButton.addEventListener("click", function () { setZoom(1); });
  window.addEventListener("resize", function () { renderMap(); });
}

async function submitForm(event, endpoint, successMessage) {
  event.preventDefault();
  await submitPayload(endpoint, formToObject(event.currentTarget), successMessage, event.currentTarget);
}

async function submitPayload(endpoint, payload, successMessage, form) {
  try {
    await apiRequest(endpoint, { method: "POST", body: JSON.stringify(payload) });
    if (form) form.reset();
    setStatus(successMessage);
    await loadNetwork();
  } catch (error) {
    setStatus(error.message, true);
  }
}

async function deleteItem(collection, id) {
  try {
    await apiRequest("/api/" + collection + "/" + id, { method: "DELETE" });
    setStatus("Item deleted");
    await loadNetwork();
  } catch (error) {
    setStatus(error.message, true);
  }
}

function allPorts() {
  var result = [];
  state.network.switches.forEach(function (networkSwitch) {
    (networkSwitch.ports || []).forEach(function (port) {
      result.push({ ...port, switch: networkSwitch });
    });
  });
  return result;
}

function entityOptions() {
  var result = [];
  state.network.isps.forEach(function (isp) {
    result.push({ value: "isp:" + isp.id, label: "ISP - " + isp.name });
  });
  state.network.switches.forEach(function (networkSwitch) {
    result.push({ value: "switch:" + networkSwitch.id, label: "Switch - " + networkSwitch.name });
  });
  allPorts().forEach(function (port) {
    result.push({ value: "port:" + port.id, label: "Port - " + port.switch.name + " / " + port.name });
  });
  return result;
}

// ===== BIND SWITCH TO PORT CASCADING DROPDOWNS =====

function populateSwitchPortSelects() {
  var switchSelects = [elements.sourceSwitchSelect, elements.targetSwitchSelect];
  switchSelects.forEach(function (select) {
    if (!select) return;
    select.innerHTML = '<option value="">Select a switch</option>';
    state.network.switches.forEach(function (sw) {
      var opt = document.createElement("option");
      opt.value = sw.id;
      opt.textContent = sw.name + " (" + (sw.ports ? sw.ports.length : 0) + " ports)";
      select.append(opt);
    });
  });
}

function populatePortsForSwitch(switchSelect, portSelect) {
  if (!switchSelect || !portSelect) return;
  var swId = switchSelect.value;
  portSelect.innerHTML = '<option value="">Select a port</option>';
  if (!swId) {
    portSelect.disabled = true;
    return;
  }
  portSelect.disabled = false;
  var sw = state.network.switches.find(function (s) { return s.id === swId; });
  if (sw && sw.ports && sw.ports.length > 0) {
    sw.ports.forEach(function (port) {
      var opt = document.createElement("option");
      opt.value = "port:" + port.id;
      var statusLabel = port.status ? " [" + port.status + "]" : "";
      opt.textContent = port.name + " (" + port.speed + ")" + statusLabel;
      portSelect.append(opt);
    });
  }
  if (portSelect.options.length <= 1) {
    portSelect.innerHTML = '<option value="">No ports on this switch - add ports first</option>';
    portSelect.disabled = true;
  }
}

function bindSwitchPortSelects() {
  if (elements.sourceSwitchSelect && elements.sourcePortSelect) {
    elements.sourceSwitchSelect.addEventListener("change", function () {
      if (elements.sourceSwitchSelect.value) {
        populatePortsForSwitch(elements.sourceSwitchSelect, elements.sourcePortSelect);
        if (elements.sourcePortSelect.options.length > 1) {
          elements.sourcePortSelect.selectedIndex = 1;
        }
      }
    });
  }
  if (elements.targetSwitchSelect && elements.targetPortSelect) {
    elements.targetSwitchSelect.addEventListener("change", function () {
      if (elements.targetSwitchSelect.value) {
        populatePortsForSwitch(elements.targetSwitchSelect, elements.targetPortSelect);
        if (elements.targetPortSelect.options.length > 1) {
          elements.targetPortSelect.selectedIndex = 1;
        }
      }
    });
  }
}

function getConnectionFormPayload(form) {
  var fd = new FormData(form);
  var srcPort = fd.get("source_port");
  var tgtPort = fd.get("target_port");
  var medium = fd.get("medium") || "fiber";
  var label = fd.get("label") || "";
  var bandwidth = fd.get("bandwidth") || "";
  if (!srcPort || !tgtPort) {
    return {
      source: "",
      target: "",
      medium: medium,
      label: label,
      bandwidth: bandwidth,
    };
  }
  return {
    source: srcPort,
    target: tgtPort,
    medium: medium,
    label: label,
    bandwidth: bandwidth,
  };
}

function renderSelects() {
  if (elements.portSwitchSelect) {
    elements.portSwitchSelect.innerHTML = '<option value="">Select a switch</option>';
    state.network.switches.forEach(function (sw) {
      var opt = document.createElement("option");
      opt.value = sw.id;
      opt.textContent = sw.name;
      elements.portSwitchSelect.append(opt);
    });
  }
  if (elements.sourceSelect && elements.targetSelect) {
    var options = entityOptions();
    [elements.sourceSelect, elements.targetSelect].forEach(function (select) {
      select.innerHTML = "";
      if (options.length < 2) {
        select.append(new Option("Add two endpoints first", ""));
        return;
      }
      options.forEach(function (option) {
        select.append(new Option(option.label, option.value));
      });
    });
    if (options.length >= 2) {
      elements.targetSelect.selectedIndex = 1;
    }
  }
  populateSwitchPortSelects();
  if (state.network.switches.length > 0) {
    if (elements.sourceSwitchSelect && !elements.sourceSwitchSelect.value && state.network.switches.length > 0) {
      elements.sourceSwitchSelect.value = state.network.switches[0].id;
      populatePortsForSwitch(elements.sourceSwitchSelect, elements.sourcePortSelect);
    } else {
      populatePortsForSwitch(elements.sourceSwitchSelect, elements.sourcePortSelect);
    }
    if (elements.targetSwitchSelect && !elements.targetSwitchSelect.value && state.network.switches.length > 1) {
      elements.targetSwitchSelect.value = state.network.switches[1].id;
      populatePortsForSwitch(elements.targetSwitchSelect, elements.targetPortSelect);
    } else {
      populatePortsForSwitch(elements.targetSwitchSelect, elements.targetPortSelect);
    }
  }
}

function renderMetrics() {
  var ports = allPorts();
  elements.ispCount.textContent = state.network.isps.length;
  elements.switchCount.textContent = state.network.switches.length;
  elements.portCount.textContent = ports.length;
  elements.connectionCount.textContent = state.network.connections.length;
  var total = state.network.isps.length + state.network.switches.length;
  elements.mapSubtitle.textContent = total === 0 ? "No assets yet" : state.network.isps.length + " ISPs, " + state.network.switches.length + " switches, " + ports.length + " ports, " + state.network.connections.length + " links";
}

function entityLabel(reference) {
  var parts = reference.split(":");
  var kind = parts[0];
  var id = parts.slice(1).join(":");
  if (kind === "isp") {
    var isp = state.network.isps.find(function (i) { return i.id === id; });
    return isp ? isp.name : "Unknown ISP";
  }
  if (kind === "switch") {
    var sw = state.network.switches.find(function (s) { return s.id === id; });
    return sw ? sw.name : "Unknown switch";
  }
  var port = allPorts().find(function (p) { return p.id === id; });
  return port ? port.switch.name + " / " + port.name : "Unknown port";
}

function renderInventory() {
  elements.ispList.innerHTML = state.network.isps.map(renderIspCard).join("") || emptyList("No ISPs added");
  elements.switchList.innerHTML = state.network.switches.map(renderSwitchCard).join("") || emptyList("No switches added");
  elements.connectionList.innerHTML = state.network.connections.map(renderConnectionCard).join("") || emptyList("No links added");
  document.querySelectorAll("[data-delete]").forEach(function (button) {
    button.addEventListener("click", function () { deleteItem(button.dataset.collection, button.dataset.delete); });
  });
}

function renderIspCard(isp) {
  var details = [isp.circuit_id, isp.public_ip, isp.status].filter(Boolean).join(" | ");
  return '<article class="inventory-card"><header><div><strong>' + escapeHtml(isp.name) + '</strong><p>' + escapeHtml(details || "No circuit details") + '</p></div>' + deleteButton("isps", isp.id) + '</header></article>';
}

function renderSwitchCard(networkSwitch) {
  var details = [networkSwitch.location, networkSwitch.management_ip, networkSwitch.model].filter(Boolean).join(" | ");
  var ports = networkSwitch.ports || [];
  var portChips = ports.map(function (port) {
    return '<span class="port-chip"><small>' + escapeHtml(port.name) + '</small><small>' + escapeHtml(port.speed) + '</small><button data-delete="' + port.id + '" data-collection="ports" type="button" aria-label="Delete ' + escapeHtml(port.name) + '">x</button></span>';
  }).join("") || '<span class="empty-inline">No ports</span>';
  return '<article class="inventory-card"><header><div><strong>' + escapeHtml(networkSwitch.name) + '</strong><p>' + escapeHtml(details || "No switch details") + " | " + ports.length + " ports</p></div>" + deleteButton("switches", networkSwitch.id) + '</header><div class="ports-heading">Switch ports</div><div class="port-list">' + portChips + '</div></article>';
}

function renderConnectionCard(connection) {
  var detail = [connection.medium.toUpperCase(), connection.bandwidth, connection.label].filter(Boolean).join(" | ");
  return '<article class="inventory-card"><header><div><strong>' + escapeHtml(entityLabel(connection.source)) + " to " + escapeHtml(entityLabel(connection.target)) + '</strong><p>' + escapeHtml(detail || "No link details") + '</p></div>' + deleteButton("connections", connection.id) + '</header></article>';
}

// ===== GHOST CURSOR =====

var ghostEl = null;

function createGhost() {
  if (ghostEl) return;
  ghostEl = document.createElement("div");
  ghostEl.className = "tool-ghost";
  ghostEl.style.display = "none";
  elements.mapCanvas.append(ghostEl);
}

function updateGhost(event) {
  if (!ghostEl) return;
  var tool = state.activeTool;
  var iconMap = {
    "add-isp": "/isp.png",
    "add-switch": "/network-switch.png",
    "add-node": "/square-blue.png",
    "add-port": "/port-icon.png",
    "add-fiber-port": "/fiber-port-icon.png",
    "connect-arrow": "/arrow.png",
    "connect-double": "/double-arrow.png",
    "connect-fiber-optic": "/fiber-optic.png",
    "connect-optical": "/optical-fiber.png",
    "shape-rect": null,
    "shape-circle": null,
    "shape-line": null,
    "shape-label": null,
  };

  var icon = iconMap[tool];
  if (icon) {
    ghostEl.innerHTML = '<img src="' + icon + '" class="ghost-img">';
    ghostEl.style.display = "block";
    var rect = elements.mapCanvas.getBoundingClientRect();
    ghostEl.style.left = (event.clientX - rect.left - 18) + "px";
    ghostEl.style.top = (event.clientY - rect.top - 18) + "px";
  } else {
    ghostEl.style.display = "none";
  }
}

function hideGhost() {
  if (ghostEl) ghostEl.style.display = "none";
}

// ===== TOOLS =====

function bindTools() {
  var toolButtons = document.querySelectorAll(".tool-btn");
  var toolTabMap = {
    "select": null,
    "add-isp": "isp",
    "add-switch": "switch",
    "add-node": null,
    "add-port": "port",
    "add-fiber-port": "port",
    "connect-arrow": "connection",
    "connect-double": "connection",
    "connect-fiber-optic": "connection",
    "connect-optical": "connection",
    "shape-rect": null,
    "shape-circle": null,
    "shape-line": null,
    "shape-label": null,
  };

  toolButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      toolButtons.forEach(function (b) { b.classList.remove("is-active"); });
      btn.classList.add("is-active");
      var tool = btn.dataset.tool;
      state.activeTool = tool;
      state.connectionSource = null;
      state.waitingForSecondClick = false;
      var tab = toolTabMap[tool];
      if (tab) switchTab(tab);
      cursorForTool(tool);

      if (tool === "add-port" || tool === "add-fiber-port") {
        setStatus("Click on a switch node in the topology to add a port");
      } else if (tool.startsWith("connect-")) {
        setStatus("Click a source node/port in the topology, then click a target node/port");
      } else if (tool.startsWith("shape-")) {
        state.waitingForSecondClick = false;
        setStatus("Click on the map to place a " + tool.replace("shape-", ""));
      } else {
        setStatus(tool === "select" ? "Select mode - drag nodes" : "Click on the map to place a " + btn.title);
      }
    });
  });
}

function cursorForTool(tool) {
  if (tool === "select") {
    elements.mapCanvas.style.cursor = "default";
  } else if (tool.startsWith("shape-")) {
    elements.mapCanvas.style.cursor = "crosshair";
  } else if (tool === "add-isp" || tool === "add-switch" || tool === "add-node") {
    elements.mapCanvas.style.cursor = "copy";
  } else {
    elements.mapCanvas.style.cursor = "pointer";
  }
}

function findEntityAtPoint(x, y) {
  var portIcons = elements.nodeLayer.querySelectorAll(".node-port-icon");
  for (var i = 0; i < portIcons.length; i++) {
    var portIcon = portIcons[i];
    var rect = portIcon.getBoundingClientRect();
    var vpRect = elements.mapViewport.getBoundingClientRect();
    var px = (rect.left + rect.width / 2 - vpRect.left) / state.zoom;
    var py = (rect.top + rect.height / 2 - vpRect.top) / state.zoom;
    var hitRadius = 12 / state.zoom;
    if (x >= px - hitRadius && x <= px + hitRadius && y >= py - hitRadius && y <= py + hitRadius) {
      var ref = portIcon.dataset.portRef;
      if (ref) return ref;
    }
  }

  var items = elements.nodeLayer.querySelectorAll(".node");
  for (var i = 0; i < items.length; i++) {
    var el = items[i];
    var nx = parseFloat(el.style.left);
    var ny = parseFloat(el.style.top);
    var w = el.offsetWidth;
    var h = el.offsetHeight;
    if (x >= nx - w / 2 && x <= nx + w / 2 && y >= ny - h / 2 && y <= ny + h / 2) {
      return el.dataset.ref;
    }
  }
  return null;
}

// ===== ADD ASSETS VIA CLICK =====

function createAssetOnClick(tool, px, py) {
  if (tool === "add-isp") {
    var name = prompt("Enter ISP name:");
    if (name && name.trim()) {
      submitPayload("/api/isps", { name: name.trim() }, "ISP added").then(function () {
        setTimeout(function () {
          var last = state.network.isps[state.network.isps.length - 1];
          if (last) {
            state.nodePositions["isp:" + last.id] = { x: Math.round(px), y: Math.round(py) };
            saveNodePositions();
            renderMap();
          }
        }, 100);
      });
    }
    return true;
  }

  if (tool === "add-switch" || tool === "add-node") {
    var name = prompt("Enter " + (tool === "add-switch" ? "switch" : "node") + " name:");
    if (name && name.trim()) {
      submitPayload("/api/switches", { name: name.trim(), port_count: "0" }, "Added").then(function () {
        setTimeout(function () {
          var items = state.network.switches;
          var last = items[items.length - 1];
          if (last) {
            state.nodePositions["switch:" + last.id] = { x: Math.round(px), y: Math.round(py) };
            saveNodePositions();
            renderMap();
          }
        }, 100);
      });
    }
    return true;
  }

  if (tool === "add-port" || tool === "add-fiber-port") {
    var ref = findEntityAtPoint(px, py);
    if (ref && ref.startsWith("switch:")) {
      var switchId = ref.split(":")[1];
      var sw = state.network.switches.find(function (s) { return s.id === switchId; });
      if (sw) {
        var name = prompt("Port name for " + sw.name + " (e.g. Gi0/1):");
        if (name && name.trim()) {
          submitPayload("/api/ports", {
            switch_id: switchId,
            name: name.trim(),
            count: "1",
            speed: tool === "add-fiber-port" ? "10G" : "1G",
            status: "active"
          }, "Port added");
        }
      }
    } else {
      setStatus("Click on a switch node to add a port", true);
    }
    return true;
  }

  if (tool.startsWith("connect-")) {
    var ref = findEntityAtPoint(px, py);
    if (!ref) {
      setStatus("Click on a node or port (ISP/Switch/Port)", true);
      return true;
    }

    if (!state.connectionSource) {
      state.connectionSource = { ref: ref, x: px, y: py };
      var label = entityLabel(ref);
      state.waitingForSecondClick = true;
      setStatus("Source: " + label + ". Now click the target node or port.");
      renderMap();
      return true;
    }

    var sourceRef = state.connectionSource.ref;
    var targetRef = ref;

    if (sourceRef === targetRef) {
      setStatus("Source and target must be different", true);
      state.connectionSource = null;
      state.waitingForSecondClick = false;
      renderMap();
      return true;
    }

    var medium = "fiber";
    if (tool === "connect-arrow") medium = "wlan";

    var label = prompt("Connection label (optional):");
    submitPayload("/api/connections", {
      source: sourceRef,
      target: targetRef,
      medium: medium,
      label: label || "",
      bandwidth: medium === "fiber" ? "10Gbps" : "1Gbps"
    }, "Port-to-port connection created");

    state.connectionSource = null;
    state.waitingForSecondClick = false;
    return true;
  }

  return false;
}

// ===== SHAPES =====

function createShapeOnClick(tool, px, py) {
  if (tool === "shape-rect") {
    var w = prompt("Rectangle width (px):", "120");
    var h = prompt("Rectangle height (px):", "80");
    var color = prompt("Color (hex or name):", "#177e75");
    if (w && h) {
      state.shapes.push({ type: "rect", x: px, y: py, width: parseInt(w), height: parseInt(h), color: color || "#177e75", label: "" });
      saveShapes();
      renderMap();
    }
    return true;
  }

  if (tool === "shape-circle") {
    var r = prompt("Circle radius (px):", "50");
    var color = prompt("Color (hex or name):", "#c47a21");
    if (r) {
      state.shapes.push({ type: "circle", x: px, y: py, radius: parseInt(r), color: color || "#c47a21", label: "" });
      saveShapes();
      renderMap();
    }
    return true;
  }

  if (tool === "shape-line") {
    if (!state.connectionSource) {
      state.connectionSource = { x: px, y: py, ref: null };
      state.waitingForSecondClick = true;
      setStatus("Line start set. Click where the line should end.");
      return true;
    }
    var sx = state.connectionSource.x;
    var sy = state.connectionSource.y;
    var color = prompt("Line color (hex or name):", "#b84a62");
    state.shapes.push({ type: "line", x1: sx, y1: sy, x2: px, y2: py, color: color || "#b84a62" });
    state.connectionSource = null;
    state.waitingForSecondClick = false;
    saveShapes();
    renderMap();
    setStatus("Line drawn");
    return true;
  }

  if (tool === "shape-label") {
    var text = prompt("Label text:");
    if (text && text.trim()) {
      state.shapes.push({ type: "label", x: px, y: py, text: text.trim(), color: "#1f2428", fontSize: 14 });
      saveShapes();
      renderMap();
    }
    return true;
  }

  return false;
}

function loadShapes() {
  try {
    return JSON.parse(localStorage.getItem(SHAPES_KEY)) || [];
  } catch (e) {
    return [];
  }
}

function saveShapes() {
  try {
    localStorage.setItem(SHAPES_KEY, JSON.stringify(state.shapes));
  } catch (e) {}
}

function clearAllShapes() {
  state.shapes = [];
  saveShapes();
  renderMap();
  setStatus("All shapes cleared");
}

function renderShapes() {
  var svg = elements.linkLayer;
  state.shapes.forEach(function (shape, index) {
    if (shape.type === "rect") {
      var rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      rect.setAttribute("x", shape.x - shape.width / 2);
      rect.setAttribute("y", shape.y - shape.height / 2);
      rect.setAttribute("width", shape.width);
      rect.setAttribute("height", shape.height);
      rect.setAttribute("fill", shape.color + "33");
      rect.setAttribute("stroke", shape.color);
      rect.setAttribute("stroke-width", "2");
      rect.setAttribute("stroke-dasharray", "6 4");
      rect.dataset.shapeIndex = index;
      svg.append(rect);
    } else if (shape.type === "circle") {
      var circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      circle.setAttribute("cx", shape.x);
      circle.setAttribute("cy", shape.y);
      circle.setAttribute("r", shape.radius);
      circle.setAttribute("fill", shape.color + "33");
      circle.setAttribute("stroke", shape.color);
      circle.setAttribute("stroke-width", "2");
      circle.setAttribute("stroke-dasharray", "6 4");
      circle.dataset.shapeIndex = index;
      svg.append(circle);
    } else if (shape.type === "line") {
      var line = document.createElementNS("http://www.w3.org/2000/svg", "line");
      line.setAttribute("x1", shape.x1);
      line.setAttribute("y1", shape.y1);
      line.setAttribute("x2", shape.x2);
      line.setAttribute("y2", shape.y2);
      line.setAttribute("stroke", shape.color);
      line.setAttribute("stroke-width", "3");
      line.setAttribute("stroke-dasharray", "8 4");
      line.dataset.shapeIndex = index;
      svg.append(line);
    } else if (shape.type === "label") {
      var textEl = document.createElementNS("http://www.w3.org/2000/svg", "text");
      textEl.setAttribute("x", shape.x);
      textEl.setAttribute("y", shape.y);
      textEl.setAttribute("fill", shape.color);
      textEl.setAttribute("font-size", shape.fontSize || 14);
      textEl.setAttribute("font-weight", "900");
      textEl.setAttribute("text-anchor", "middle");
      textEl.setAttribute("dominant-baseline", "middle");
      textEl.style.paintOrder = "stroke";
      textEl.style.stroke = "rgba(255,255,255,0.9)";
      textEl.style.strokeWidth = "3px";
      textEl.style.strokeLinejoin = "round";
      textEl.textContent = shape.text;
      textEl.dataset.shapeIndex = index;
      svg.append(textEl);
    }
  });
}

// ===== END SHAPES =====

function setZoom(nextZoom) {
  state.zoom = Math.min(Math.max(Number(nextZoom.toFixed(2)), ZOOM_MIN), ZOOM_MAX);
  elements.zoomOutButton.disabled = state.zoom <= ZOOM_MIN;
  elements.zoomInButton.disabled = state.zoom >= ZOOM_MAX;
  renderMap();
}

function deleteButton(collection, id) {
  return '<button class="delete-button" data-delete="' + id + '" data-collection="' + collection + '" type="button">Remove</button>';
}

function emptyList(message) {
  return '<div class="empty-list">' + message + '</div>';
}

function renderMap() {
  var layout = buildMapLayout();
  var nodes = layout.nodes;
  elements.mapViewport.style.width = layout.width + "px";
  elements.mapViewport.style.height = layout.height + "px";
  elements.mapViewport.style.transform = "scale(" + state.zoom + ")";
  elements.mapSpacer.style.width = (layout.width * state.zoom) + "px";
  elements.mapSpacer.style.height = (layout.height * state.zoom) + "px";
  elements.zoomValue.textContent = Math.round(state.zoom * 100) + "%";
  elements.zoomOutButton.disabled = state.zoom <= ZOOM_MIN;
  elements.zoomInButton.disabled = state.zoom >= ZOOM_MAX;
  elements.nodeLayer.innerHTML = "";
  elements.emptyState.classList.toggle("is-hidden", nodes.length > 0);

  nodes.forEach(function (node) {
    var item = document.createElement("article");
    item.className = "node tooltip is-" + node.kind;
    item.dataset.ref = node.ref;
    item.style.left = node.x + "px";
    item.style.top = node.y + "px";
    item.setAttribute("data-tooltip", nodeTooltip(node));
    var iconSrc = node.kind === "isp" ? "/isp.png" : "/network-switch.png";
    item.innerHTML = '<span class="node-type"><img src="' + iconSrc + '" alt="" class="node-icon"> ' + node.kind + '</span><div class="node-title">' + escapeHtml(node.title) + '</div><div class="node-meta">' + escapeHtml(node.meta) + '</div>';

    if (node.ports && node.ports.length > 0) {
      var portBar = document.createElement("div");
      portBar.className = "node-ports";
      node.ports.forEach(function (port, idx) {
        var p = document.createElement("span");
        p.className = "node-port-icon";
        p.dataset.portRef = "port:" + port.id;
        p.title = port.name + " (" + port.speed + ")";
        var portNum = port.name.replace(/^.*?(\d+)$/, "$1") || (idx + 1);
        p.innerHTML = '<img src="/port-icon.png" alt="port" class="port-badge"><span class="port-number">' + escapeHtml(portNum) + '</span>';
        portBar.append(p);
      });
      item.append(portBar);
    } else if (node.portCount > 0) {
      var portBar = document.createElement("div");
      portBar.className = "node-ports node-ports-empty";
      for (var i = 0; i < Math.min(node.portCount, 8); i++) {
        var p = document.createElement("span");
        p.className = "node-port-icon";
        p.title = "Port " + (i + 1);
        p.innerHTML = '<img src="/port-icon.png" alt="port" class="port-badge"><span class="port-number">' + (i + 1) + '</span>';
        portBar.append(p);
      }
      if (node.portCount > 8) {
        var more = document.createElement("span");
        more.className = "node-port-more";
        more.textContent = "+" + (node.portCount - 8);
        portBar.append(more);
      }
      item.append(portBar);
    }

    elements.nodeLayer.append(item);
    bindNodeDrag(item, node, nodes);
  });

  requestAnimationFrame(function () {
    renderLinks(nodes);
    renderShapes();
    renderConnectingLine();
  });
}

function renderConnectingLine() {
  if (!state.connectionSource || !state.connectionSource.ref) return;
  var svg = elements.linkLayer;
  var ref = state.connectionSource.ref;
  var pos = findEntityPosition(ref);
  if (!pos) return;
  var line = document.createElementNS("http://www.w3.org/2000/svg", "line");
  line.setAttribute("x1", pos.x);
  line.setAttribute("y1", pos.y);
  line.setAttribute("x2", pos.x);
  line.setAttribute("y2", pos.y + 30);
  line.setAttribute("stroke", "#b84a62");
  line.setAttribute("stroke-width", "3");
  line.setAttribute("stroke-dasharray", "6 4");
  line.setAttribute("opacity", "0.6");
  svg.append(line);
}

function findEntityPosition(ref) {
  var items = elements.nodeLayer.querySelectorAll(".node");
  for (var i = 0; i < items.length; i++) {
    var el = items[i];
    if (el.dataset.ref === ref) {
      return { x: parseFloat(el.style.left), y: parseFloat(el.style.top) };
    }
  }
  var portIcons = elements.nodeLayer.querySelectorAll(".node-port-icon");
  for (var i = 0; i < portIcons.length; i++) {
    if (portIcons[i].dataset.portRef === ref) {
      var parent = portIcons[i].closest(".node");
      if (parent) {
        return { x: parseFloat(parent.style.left), y: parseFloat(parent.style.top) + 30 };
      }
    }
  }
  return null;
}

function buildMapLayout() {
  var canvasWidth = Math.max(elements.mapCanvas.clientWidth || 680, 720);
  var nodes = [];
  var ispY = 82;
  var switchY = 250;
  var switchCount = Math.max(state.network.switches.length, 1);
  var laneWidth = canvasWidth / switchCount;

  state.network.isps.forEach(function (isp, index) {
    nodes.push({
      ref: "isp:" + isp.id,
      kind: "isp",
      title: isp.name,
      meta: isp.public_ip || isp.circuit_id || "ISP",
      x: spreadPixelPosition(index, state.network.isps.length, canvasWidth, 100),
      y: ispY,
    });
  });

  state.network.switches.forEach(function (networkSwitch, index) {
    var laneLeft = index * laneWidth;
    var switchRef = "switch:" + networkSwitch.id;
    var switchX = laneLeft + laneWidth / 2;
    var ports = networkSwitch.ports || [];

    nodes.push({
      ref: switchRef,
      kind: "switch",
      title: networkSwitch.name,
      meta: switchMeta(networkSwitch, ports),
      portCount: ports.length,
      ports: ports,
      x: clamp(switchX, 92, canvasWidth - 92),
      y: switchY,
    });
  });

  var layoutHeight = 620;
  var savedMaxY = 0;
  nodes.forEach(function (node) {
    var pos = state.nodePositions[node.ref];
    if (pos && pos.y > savedMaxY) savedMaxY = pos.y;
  });
  var height = Math.max(layoutHeight, savedMaxY + 120);

  applySavedNodePositions(nodes, canvasWidth, height);
  return { nodes: nodes, width: canvasWidth, height: height };
}

function switchMeta(networkSwitch, ports) {
  return (networkSwitch.management_ip || networkSwitch.location || "Switch") + " | " + ports.length + " ports";
}

function applySavedNodePositions(nodes, canvasWidth, canvasHeight) {
  nodes.forEach(function (node) {
    var savedPosition = state.nodePositions[node.ref];
    if (savedPosition) {
      node.x = clamp(Number(savedPosition.x) || node.x, 70, canvasWidth - 70);
      node.y = clamp(Number(savedPosition.y) || node.y, 52, canvasHeight - 52);
    }
  });
}

function spreadPixelPosition(index, total, width, padding) {
  if (total <= 1) return width / 2;
  return padding + (index * (width - padding * 2)) / (total - 1);
}

function clamp(value, min, max) {
  return Math.min(Math.max(value, min), max);
}

// ===== PORT-TO-PORT LINK RENDERING =====

function renderLinks(nodes) {
  elements.linkLayer.innerHTML = "";
  var nodeByRef = new Map();
  nodes.forEach(function (node) { nodeByRef.set(node.ref, node); });
  var width = elements.mapViewport.offsetWidth;
  var height = elements.mapViewport.offsetHeight;
  elements.linkLayer.setAttribute("viewBox", "0 0 " + width + " " + height);
  var allPortsList = allPorts();

  state.network.connections.forEach(function (connection) {
    var sourceRef = connection.source;
    var targetRef = connection.target;
    var sourcePos = null;
    var targetPos = null;

    if (sourceRef.startsWith("port:")) {
      var port = allPortsList.find(function (p) { return "port:" + p.id === sourceRef; });
      if (port) {
        var switchRef = "switch:" + port.switch.id;
        var swNode = nodeByRef.get(switchRef);
        if (swNode) {
          var portIndex = (port.switch.ports || []).indexOf(port);
          var portX = swNode.x - 40 + (portIndex % 8) * 12;
          var portY = swNode.y + 45;
          sourcePos = { x: portX, y: portY };
        }
      }
    } else {
      var srcNode = nodeByRef.get(sourceRef);
      if (srcNode) sourcePos = { x: srcNode.x, y: srcNode.y };
    }

    if (targetRef.startsWith("port:")) {
      var port = allPortsList.find(function (p) { return "port:" + p.id === targetRef; });
      if (port) {
        var switchRef = "switch:" + port.switch.id;
        var swNode = nodeByRef.get(switchRef);
        if (swNode) {
          var portIndex = (port.switch.ports || []).indexOf(port);
          var portX = swNode.x - 40 + (portIndex % 8) * 12;
          var portY = swNode.y + 45;
          targetPos = { x: portX, y: portY };
        }
      }
    } else {
      var tgtNode = nodeByRef.get(targetRef);
      if (tgtNode) targetPos = { x: tgtNode.x, y: tgtNode.y };
    }

    if (!sourcePos || !targetPos) return;

    var medium = connection.medium || "fiber";
    var linkOptions = {
      stroke: medium === "fiber" ? "#177e75" : "#c47a21",
      strokeWidth: 3,
      dash: medium === "wlan" ? "9 9" : "",
      label: connectionMapLabel(connection),
      tooltip: entityLabel(sourceRef) + " to " + entityLabel(targetRef) + " (" + medium.toUpperCase() + ")",
    };

    if (sourceRef === targetRef) {
      drawSelfLink(sourcePos, linkOptions);
      return;
    }

    drawPortLink(sourcePos, targetPos, linkOptions);

    var mx = (sourcePos.x + targetPos.x) / 2;
    var my = (sourcePos.y + targetPos.y) / 2;
    var iconEl = document.createElementNS("http://www.w3.org/2000/svg", "image");
    var midIcon = medium === "fiber" ? "/fiber-optic.png" : "/arrow.png";
    iconEl.setAttribute("href", midIcon);
    iconEl.setAttribute("x", String(mx - 12));
    iconEl.setAttribute("y", String(my - 8));
    iconEl.setAttribute("width", "24");
    iconEl.setAttribute("height", "16");
    iconEl.setAttribute("opacity", "0.85");
    elements.linkLayer.append(iconEl);
  });
}

function drawPortLink(sourcePos, targetPos, options) {
  var dx = Math.abs(targetPos.x - sourcePos.x);
  var dy = Math.abs(targetPos.y - sourcePos.y);
  var curve = Math.max(24, Math.min(dx, dy) * 0.3);
  var path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  var pathData = "M " + sourcePos.x + " " + sourcePos.y + " C " + sourcePos.x + " " + (sourcePos.y + curve) + ", " + targetPos.x + " " + (targetPos.y - curve) + ", " + targetPos.x + " " + targetPos.y;
  path.setAttribute("d", pathData);
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", options.stroke);
  path.setAttribute("stroke-width", String(options.strokeWidth));
  path.setAttribute("stroke-linecap", "round");
  if (options.dash) path.setAttribute("stroke-dasharray", options.dash);
  if (options.tooltip) {
    var title = document.createElementNS("http://www.w3.org/2000/svg", "title");
    title.textContent = options.tooltip;
    path.append(title);
  }
  elements.linkLayer.append(path);

  if (options.label) {
    var labelEl = document.createElementNS("http://www.w3.org/2000/svg", "text");
    labelEl.classList.add("link-label");
    labelEl.setAttribute("x", String((sourcePos.x + targetPos.x) / 2));
    labelEl.setAttribute("y", String((sourcePos.y + targetPos.y) / 2 - 14));
    labelEl.setAttribute("text-anchor", "middle");
    labelEl.textContent = String(options.label).slice(0, 28);
    elements.linkLayer.append(labelEl);
  }
}

function drawSelfLink(pos, options) {
  var path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", "M " + (pos.x + 76) + " " + (pos.y - 12) + " C " + (pos.x + 90) + " " + (pos.y - 62) + ", " + (pos.x + 90) + " " + (pos.y + 62) + ", " + (pos.x + 76) + " " + (pos.y + 12));
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", options.stroke);
  path.setAttribute("stroke-width", String(options.strokeWidth));
  path.setAttribute("stroke-linecap", "round");
  if (options.dash) path.setAttribute("stroke-dasharray", options.dash);
  if (options.tooltip) {
    var title = document.createElementNS("http://www.w3.org/2000/svg", "title");
    title.textContent = options.tooltip;
    path.append(title);
  }
  elements.linkLayer.append(path);
}

function endpointVisualRef(reference) {
  return reference;
}

function connectionMapLabel(connection) {
  var sourceLabel = entityLabel(connection.source).split(" / ").pop();
  var targetLabel = entityLabel(connection.target).split(" / ").pop();
  if (connection.label) return connection.label;
  if (sourceLabel && targetLabel) {
    return sourceLabel + " → " + targetLabel;
  }
  return "Link";
}

function bindNodeDrag(element, node, nodes) {
  var isDragging = false;
  var offsetX = 0;
  var offsetY = 0;
  var renderFrame = 0;

  element.addEventListener("pointerdown", function (event) {
    if (event.button !== 0) return;
    if (state.activeTool !== "select") return;
    event.preventDefault();
    var pointer = pointerToMapPoint(event);
    offsetX = pointer.x - node.x;
    offsetY = pointer.y - node.y;
    isDragging = true;
    element.classList.add("is-dragging");
    element.setPointerCapture(event.pointerId);
  });

  element.addEventListener("pointermove", function (event) {
    if (!isDragging) return;
    var pointer = pointerToMapPoint(event);
    var halfWidth = element.offsetWidth / 2;
    var halfHeight = element.offsetHeight / 2;
    node.x = clamp(pointer.x - offsetX, halfWidth, elements.mapViewport.offsetWidth - halfWidth);
    node.y = clamp(pointer.y - offsetY, halfHeight, elements.mapViewport.offsetHeight - halfHeight);
    element.style.left = node.x + "px";
    element.style.top = node.y + "px";
    if (!renderFrame) {
      renderFrame = requestAnimationFrame(function () {
        renderFrame = 0;
        renderLinks(nodes);
      });
    }
  });

  var stopDragging = function (event) {
    if (!isDragging) return;
    isDragging = false;
    element.classList.remove("is-dragging");
    state.nodePositions[node.ref] = { x: Math.round(node.x), y: Math.round(node.y) };
    saveNodePositions();
    if (element.hasPointerCapture(event.pointerId)) element.releasePointerCapture(event.pointerId);
  };

  element.addEventListener("pointerup", stopDragging);
  element.addEventListener("pointercancel", stopDragging);
}

function pointerToMapPoint(event) {
  var viewportRect = elements.mapViewport.getBoundingClientRect();
  return {
    x: (event.clientX - viewportRect.left) / state.zoom,
    y: (event.clientY - viewportRect.top) / state.zoom,
  };
}

function nodeTooltip(node) {
  if (node.kind === "switch") return node.title + " has " + (node.portCount || 0) + " ports. Use the Link form to create port-to-port connections.";
  return node.title + ". Drag to reposition this " + node.kind + ".";
}

function render() {
  renderMetrics();
  renderSelects();
  renderInventory();
  renderMap();
}

function escapeHtml(value) {
  var s = String(value || "");
  var a = String.fromCharCode(38);
  s = s.split("&").join(a + "amp;");
  s = s.split("<").join(a + "lt;");
  s = s.split(">").join(a + "gt;");
  s = s.split(String.fromCharCode(34)).join(a + "quot;");
  s = s.split(String.fromCharCode(39)).join(a + "#039;");
  return s;
}

function loadNodePositions() {
  try {
    return JSON.parse(localStorage.getItem(NODE_POSITION_KEY)) || {};
  } catch (e) { return {}; }
}

function saveNodePositions() {
  try {
    localStorage.setItem(NODE_POSITION_KEY, JSON.stringify(state.nodePositions));
  } catch (e) { setStatus("Layout could not be saved", true); }
}

function resetSavedLayout() {
  state.nodePositions = {};
  saveNodePositions();
  renderMap();
  setStatus("Layout reset to auto-layout");
}

// ===== BIND MAP CLICK =====

function bindMapClick() {
  elements.mapViewport.addEventListener("pointerdown", function (event) {
    if (event.button !== 0) return;
    var tool = state.activeTool;
    if (tool === "select") return;

    event.preventDefault();
    var pointer = pointerToMapPoint(event);
    var px = pointer.x;
    var py = pointer.y;

    if (createAssetOnClick(tool, px, py)) return;
    if (createShapeOnClick(tool, px, py)) return;
  });

  elements.mapViewport.addEventListener("pointermove", function (event) {
    updateGhost(event);
  });

  elements.mapViewport.addEventListener("pointerleave", function () {
    hideGhost();
  });
}

state.activeTool = "select";
state.waitingForSecondClick = false;

createGhost();
bindTabs();
bindForms();
bindTools();
bindMapClick();
bindSwitchPortSelects();
loadNetwork().catch(function (error) { setStatus(error.message, true); });