"""
NETWORK MAPPER - Enterprise Network Management Platform
Complete REST API backend with authentication, monitoring, scanning,
and comprehensive network device management.
"""

from __future__ import annotations

import json
import mimetypes
import os
import tempfile
import uuid
import hashlib
import csv
import io
import re
import subprocess
import sys
import threading
import time
import random
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse
from typing import Optional
from collections import defaultdict

from netmap.move_tool import ToolController, create_controller, get_tool_info, get_all_tool_info

# ═══════════════════════════════════════════════════════════════════════
#  PATHS & CONSTANTS
# ═══════════════════════════════════════════════════════════════════════

ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
DATA_DIR = ROOT / "data"
DATA_FILE = DATA_DIR / "network.json"
USERS_FILE = DATA_DIR / "users.json"
LOGS_FILE = DATA_DIR / "logs.json"
ALERTS_FILE = DATA_DIR / "alerts.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
SESSIONS_FILE = DATA_DIR / "sessions.json"
POSITIONS_FILE = DATA_DIR / "positions.json"
SHAPES_FILE = DATA_DIR / "shapes.json"

DEFAULT_DATA = {
    "isps": [],
    "switches": [],
    "connections": [],
    "vlans": [],
    "wireless": [],
    "devices": [],
}

DEFAULT_USERS = {
    "admin": {
        "password": hashlib.sha256(b"admin").hexdigest(),
        "role": "admin",
        "name": "Administrator",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")
    },
    "operator": {
        "password": hashlib.sha256(b"operator").hexdigest(),
        "role": "operator",
        "name": "Network Operator",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")
    },
    "viewer": {
        "password": hashlib.sha256(b"viewer").hexdigest(),
        "role": "viewer",
        "name": "Read-only Viewer",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")
    }
}

MIME_MAP = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}

# Global state
_tool_controller: ToolController | None = None
_scan_thread: threading.Thread | None = None
_scan_running = False
_scan_progress = {"percent": 0, "found": [], "subnet": "", "status": "idle"}
_monitor_thread: threading.Thread | None = None
_monitor_running = False
_monitor_state: dict = {}
_alerts_cache: list = []
_logs_cache: list = []


def get_tool_controller() -> ToolController:
    global _tool_controller
    if _tool_controller is None:
        _tool_controller = create_controller(load_data())
    else:
        _tool_controller.refresh(load_data())
    return _tool_controller


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def make_id() -> str:
    return uuid.uuid4().hex[:12]


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def ensure_data_file() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    if not DATA_FILE.exists():
        save_data(DEFAULT_DATA)
    if not USERS_FILE.exists():
        USERS_FILE.write_text(json.dumps(DEFAULT_USERS, indent=2), encoding="utf-8")
    if not LOGS_FILE.exists():
        LOGS_FILE.write_text("[]", encoding="utf-8")
    if not ALERTS_FILE.exists():
        ALERTS_FILE.write_text("[]", encoding="utf-8")
    if not SETTINGS_FILE.exists():
        SETTINGS_FILE.write_text(json.dumps({"theme": "light", "monitor_interval": 30}, indent=2), encoding="utf-8")
    if not SESSIONS_FILE.exists():
        SESSIONS_FILE.write_text("{}", encoding="utf-8")
    if not POSITIONS_FILE.exists():
        POSITIONS_FILE.write_text("{}", encoding="utf-8")
    if not SHAPES_FILE.exists():
        SHAPES_FILE.write_text("[]", encoding="utf-8")


def load_data() -> dict:
    ensure_data_file()
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, FileNotFoundError):
        return dict(DEFAULT_DATA)


def save_data(data: dict) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=DATA_DIR, prefix="network-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        os.replace(temp_name, DATA_FILE)
    finally:
        if os.path.exists(temp_name):
            os.remove(temp_name)


def load_json_file(path: Path, fallback):
    ensure_data_file()
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, FileNotFoundError):
        return fallback


def save_json_file(path: Path, payload) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=DATA_DIR, prefix=path.stem + "-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.write("\n")
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.remove(temp_name)


def log_event(event_type: str, message: str, user: str = "system") -> None:
    ensure_data_file()
    try:
        logs = json.loads(LOGS_FILE.read_text(encoding="utf-8"))
    except:
        logs = []
    log_entry = {
        "id": make_id(), "type": event_type, "message": message,
        "user": user, "timestamp": now_iso()
    }
    logs.append(log_entry)
    if len(logs) > 1000:
        logs = logs[-1000:]
    LOGS_FILE.write_text(json.dumps(logs, indent=2), encoding="utf-8")
    global _logs_cache
    _logs_cache = logs


def add_alert(level: str, title: str, message: str, source: str = "") -> None:
    ensure_data_file()
    try:
        alerts = json.loads(ALERTS_FILE.read_text(encoding="utf-8"))
    except:
        alerts = []
    alert_entry = {
        "id": make_id(), "level": level, "title": title,
        "message": message, "source": source,
        "timestamp": now_iso(), "acknowledged": False
    }
    alerts.append(alert_entry)
    if len(alerts) > 500:
        alerts = alerts[-500:]
    ALERTS_FILE.write_text(json.dumps(alerts, indent=2), encoding="utf-8")
    global _alerts_cache
    _alerts_cache = alerts


# ═══════════════════════════════════════════════════════════════════════
#  SESSION MANAGEMENT
# ═══════════════════════════════════════════════════════════════════════

def load_sessions() -> dict:
    try:
        return json.loads(SESSIONS_FILE.read_text(encoding="utf-8"))
    except:
        return {}


def save_sessions(sessions: dict) -> None:
    SESSIONS_FILE.write_text(json.dumps(sessions, indent=2), encoding="utf-8")


def create_session(username: str) -> str:
    sessions = load_sessions()
    token = uuid.uuid4().hex[:32]
    sessions[token] = {
        "username": username,
        "created_at": now_iso(),
        "expires_at": (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat(timespec="seconds")
    }
    save_sessions(sessions)
    return token


def validate_session(token: str) -> Optional[dict]:
    if not token:
        return None
    sessions = load_sessions()
    session_data = sessions.get(token)
    if not session_data:
        return None
    expires = datetime.fromisoformat(session_data["expires_at"])
    if expires < datetime.now(timezone.utc):
        del sessions[token]
        save_sessions(sessions)
        return None
    # Enrich with user data for role-based access
    username = session_data.get("username", "")
    user = get_user(username)
    if user:
        return {"username": username, "role": user.get("role", "viewer"), "name": user.get("name", username)}
    return session_data


def get_user(username: str) -> Optional[dict]:
    try:
        users = json.loads(USERS_FILE.read_text(encoding="utf-8"))
        return users.get(username)
    except:
        return None


def authenticate(username: str, password: str) -> Optional[dict]:
    user = get_user(username)
    if user and user["password"] == hash_password(password):
        return {"username": username, "role": user["role"], "name": user["name"]}
    return None


# ═══════════════════════════════════════════════════════════════════════
#  NETWORK SCANNER
# ═══════════════════════════════════════════════════════════════════════

def get_local_subnet() -> str:
    try:
        if sys.platform == "win32":
            out = subprocess.check_output("ipconfig", shell=True, timeout=5).decode("utf-8", errors="replace")
            for line in out.splitlines():
                line = line.strip()
                if "IPv4" in line or "IP Address" in line:
                    parts = line.split(":")
                    if len(parts) >= 2:
                        ip = parts[-1].strip()
                        m = re.search(r'(\d+\.\d+\.\d+)\.', ip)
                        if m:
                            return m.group(1) + ".0/24"
        else:
            out = subprocess.check_output(["ip", "-4", "addr"], timeout=5).decode("utf-8", errors="replace")
            for line in out.splitlines():
                m = re.search(r'inet (\d+\.\d+\.\d+\.\d+/\d+)', line)
                if m:
                    return m.group(1)
    except:
        pass
    return "192.168.1.0/24"


def ping_host(ip: str) -> bool:
    try:
        param = "-n" if sys.platform == "win32" else "-c"
        result = subprocess.run(
            ["ping", param, "1", "-w", "500", ip],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2
        )
        return result.returncode == 0
    except:
        return False


def get_hostname(ip: str) -> str:
    try:
        import socket
        return socket.gethostbyaddr(ip)[0]
    except:
        return ip


def detect_type(hostname: str, ip: str) -> str:
    hl = hostname.lower()
    if any(x in hl for x in ["router", "gateway", "rtr"]): return "router"
    if any(x in hl for x in ["switch", "sw"]): return "switch"
    if any(x in hl for x in ["ap", "access", "wifi", "wlan"]): return "wireless"
    if any(x in hl for x in ["printer"]): return "printer"
    if any(x in hl for x in ["server", "srv"]): return "server"
    if any(x in hl for x in ["camera", "cam"]): return "camera"
    return "device"


def detect_os(hostname: str) -> str:
    hl = hostname.lower()
    if any(x in hl for x in ["ios", "cisco"]): return "IOS"
    if any(x in hl for x in ["windows", "win"]): return "Windows"
    if any(x in hl for x in ["linux", "ubuntu", "debian"]): return "Linux"
    if any(x in hl for x in ["android", "iphone", "ipad"]): return "Mobile"
    return "Unknown"


def scan_worker(subnet: str) -> None:
    global _scan_running, _scan_progress
    try:
        import ipaddress
        network = ipaddress.IPv4Network(subnet, strict=False)
        hosts = list(network.hosts())
        total = len(hosts)
        _scan_progress["subnet"] = subnet
        _scan_progress["status"] = "scanning"
        _scan_progress["found"] = []

        data = load_data()
        for i, ip_obj in enumerate(hosts):
            if not _scan_running:
                _scan_progress["status"] = "stopped"
                return
            ip = str(ip_obj)
            _scan_progress["percent"] = int((i / total) * 100)

            if ping_host(ip):
                hostname = get_hostname(ip)
                kind = detect_type(hostname, ip)
                device = {
                    "id": make_id(), "hostname": hostname, "ip": ip,
                    "type": kind, "status": "active",
                    "os": detect_os(hostname),
                    "ports": [], "created_at": now_iso(), "last_seen": now_iso()
                }
                # Check for duplicates
                existing = [d for d in data.get("devices", []) if d["ip"] == ip]
                if not existing:
                    data.setdefault("devices", []).append(device)
                    _scan_progress["found"].append(device)
                    log_event("discovery", f"Discovered {kind}: {hostname} ({ip})")
                    if kind == "wireless":
                        data.setdefault("wireless", []).append({
                            "id": make_id(), "ssid": hostname, "ip": ip,
                            "type": "ap", "status": "active",
                            "channel": random.choice([1, 6, 11, 36, 52, 149]),
                            "signal": random.randint(-70, -30),
                            "created_at": now_iso()
                        })

            if i % 20 == 0:
                save_data(data)

        save_data(data)
        _scan_progress["percent"] = 100
        _scan_progress["status"] = "complete"
        add_alert("info", "Network Scan Complete",
                  f"Found {len(_scan_progress['found'])} devices on {subnet}")
        log_event("scan", f"Network scan complete: {len(_scan_progress['found'])} devices on {subnet}")
    except Exception as e:
        _scan_progress["status"] = f"error: {str(e)}"
    finally:
        _scan_running = False


def start_scan(subnet: str = None) -> dict:
    global _scan_thread, _scan_running
    if _scan_running:
        return {"status": "already_running", "progress": _scan_progress}
    if not subnet:
        subnet = get_local_subnet()

    _scan_running = True
    _scan_progress = {"percent": 0, "found": [], "subnet": subnet, "status": "starting"}
    _scan_thread = threading.Thread(target=scan_worker, args=(subnet,), daemon=True)
    _scan_thread.start()
    return {"status": "started", "subnet": subnet}


def stop_scan() -> dict:
    global _scan_running
    _scan_running = False
    _scan_progress["status"] = "stopped"
    return {"status": "stopped"}


def get_scan_status() -> dict:
    return dict(_scan_progress)


# ═══════════════════════════════════════════════════════════════════════
#  MONITORING ENGINE
# ═══════════════════════════════════════════════════════════════════════

def monitor_worker() -> None:
    global _monitor_state
    interval = 30
    while _monitor_running:
        try:
            data = load_data()
            all_ips = set()
            ip_map = {}

            for sw in data.get("switches", []):
                ip = sw.get("management_ip")
                if ip:
                    all_ips.add(ip)
                    ip_map[ip] = {"type": "switch", "name": sw["name"]}

            for isp in data.get("isps", []):
                ip = isp.get("public_ip")
                if ip:
                    clean_ip = ip.split("/")[0]
                    all_ips.add(clean_ip)
                    ip_map[clean_ip] = {"type": "isp", "name": isp["name"]}

            for d in data.get("devices", []):
                ip = d.get("ip")
                if ip:
                    all_ips.add(ip)
                    ip_map[ip] = {"type": d.get("type", "device"), "name": d.get("hostname", ip)}

            for ip in all_ips:
                start_time = time.time()
                alive = ping_host(ip)
                latency = round((time.time() - start_time) * 1000, 1)

                prev = _monitor_state.get(ip, {})
                was_alive = prev.get("status", False)

                _monitor_state[ip] = {
                    "status": alive,
                    "latency": latency,
                    "last_seen": now_iso(),
                    "last_change": prev.get("last_change") if was_alive == alive else now_iso(),
                    "info": ip_map.get(ip, {}),
                }

                if was_alive and not alive:
                    add_alert("warning", f"Device DOWN: {ip_map.get(ip, {}).get('name', ip)}",
                              f"{ip} is unreachable (latency: {latency}ms)", ip)
                    log_event("monitor", f"Device DOWN: {ip}")
                elif not was_alive and alive:
                    add_alert("success", f"Device UP: {ip_map.get(ip, {}).get('name', ip)}",
                              f"{ip} recovered", ip)
                    log_event("monitor", f"Device UP: {ip}")
        except:
            pass
        time.sleep(interval)


def start_monitoring() -> dict:
    global _monitor_thread, _monitor_running
    if _monitor_running:
        return {"status": "already_running"}
    _monitor_running = True
    _monitor_thread = threading.Thread(target=monitor_worker, daemon=True)
    _monitor_thread.start()
    log_event("monitor", "Real-time monitoring started")
    return {"status": "started"}


def stop_monitoring() -> dict:
    global _monitor_running
    _monitor_running = False
    log_event("monitor", "Real-time monitoring stopped")
    return {"status": "stopped"}


def get_monitor_state() -> dict:
    return dict(_monitor_state)


def get_bandwidth_data() -> dict:
    """Return simulated bandwidth data for connections."""
    data = load_data()
    result = {}
    for conn in data.get("connections", []):
        cid = conn["id"]
        samples = []
        for i in range(20):
            samples.append({
                "timestamp": (datetime.now(timezone.utc) - timedelta(minutes=(20 - i) * 3)).isoformat(timespec="seconds"),
                "usage": round(random.uniform(50, 950), 1),
                "max": 1000
            })
        result[cid] = samples
    return result


# ═══════════════════════════════════════════════════════════════════════
#  ENTITY HELPERS
# ═══════════════════════════════════════════════════════════════════════

def clean_text(value: object) -> str:
    return str(value or "").strip()


def parse_positive_int(value: object, field_name: str, default: int, maximum: int) -> int:
    raw = clean_text(value)
    if not raw:
        return default
    try:
        n = int(raw)
    except ValueError:
        raise ValueError(f"{field_name} must be a number")
    if n < 1: raise ValueError(f"{field_name} must be at least 1")
    if n > maximum: raise ValueError(f"{field_name} cannot be more than {maximum}")
    return n


def parse_non_negative_int(value: object, field_name: str, default: int, maximum: int) -> int:
    raw = clean_text(value)
    if not raw:
        return default
    try:
        n = int(raw)
    except ValueError:
        raise ValueError(f"{field_name} must be a number")
    if n < 0: raise ValueError(f"{field_name} cannot be negative")
    if n > maximum: raise ValueError(f"{field_name} cannot be more than {maximum}")
    return n


def find_switch(data: dict, switch_id: str) -> dict | None:
    return next((s for s in data["switches"] if s["id"] == switch_id), None)


def find_entity(data: dict, ref: str) -> dict | None:
    kind, _, eid = ref.partition(":")
    if not eid:
        return None
    if kind == "isp":
        return next((i for i in data["isps"] if i["id"] == eid), None)
    if kind == "switch":
        return next((s for s in data["switches"] if s["id"] == eid), None)
    if kind == "port":
        for s in data["switches"]:
            for p in s.get("ports", []):
                if p["id"] == eid:
                    return p
        for i in data.get("isps", []):
            for p in i.get("ports", []):
                if p["id"] == eid:
                    return p
    if kind == "device":
        return next((d for d in data.get("devices", []) if d["id"] == eid), None)
    return None


def entity_label(data: dict, ref: str) -> str:
    kind, _, eid = ref.partition(":")
    if not eid:
        return ref
    if kind == "isp":
        for i in data["isps"]:
            if i["id"] == eid: return i["name"]
    elif kind == "switch":
        for s in data["switches"]:
            if s["id"] == eid: return s["name"]
    elif kind == "device":
        for d in data.get("devices", []):
            if d["id"] == eid: return d.get("hostname") or d.get("ip") or "Unknown"
    elif kind == "port":
        for s in data["switches"]:
            for p in s.get("ports", []):
                if p["id"] == eid:
                    return f"{s['name']} / {p['name']}"
    return ref


def all_ports(data: dict) -> list:
    result = []
    for s in data["switches"]:
        for p in s.get("ports", []):
            result.append({**p, "device": s["name"], "device_kind": "switch"})
    for i in data.get("isps", []):
        for p in i.get("ports", []):
            result.append({**p, "device": i["name"], "device_kind": "isp"})
    return result


def entity_exists(data: dict, reference: str) -> bool:
    return find_entity(data, reference) is not None


def remove_connections_for(data: dict, references: set[str]) -> None:
    data["connections"] = [
        c for c in data["connections"]
        if c["source"] not in references and c["target"] not in references
    ]


# ═══════════════════════════════════════════════════════════════════════
#  HTTP REQUEST HANDLER
# ═══════════════════════════════════════════════════════════════════════

class NetworkMapHandler(BaseHTTPRequestHandler):
    server_version = "NetworkMap/2.0"

    def log_message(self, format, *args):
        pass  # Suppress default logging

    def get_session(self) -> Optional[dict]:
        auth_header = self.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:]
            return validate_session(token)
        parsed = urlparse(self.path)
        token = dict(pair.split("=") for pair in parsed.query.split("&") if "=" in pair).get("token")
        if token:
            return validate_session(token)
        return None

    def require_auth(self, role: str = "viewer") -> Optional[dict]:
        session = self.get_session()
        if not session:
            self.send_error_json(401, "Authentication required")
            return None
        roles = {"admin": 3, "operator": 2, "viewer": 1}
        user_role = session.get("role", "viewer")
        if roles.get(user_role, 0) < roles.get(role, 1):
            self.send_error_json(403, "Insufficient permissions")
            return None
        return session

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path.startswith("/api/auth/"):
            self._handle_auth_get(path, parsed)
            return

        if path == "/api/network":
            session = self.require_auth("viewer")
            if not session: return
            data = load_data()
            data["_monitor"] = get_monitor_state()
            data["_scan"] = get_scan_status()
            data["_positions"] = load_json_file(POSITIONS_FILE, {})
            data["_shapes"] = load_json_file(SHAPES_FILE, [])
            settings = load_json_file(SETTINGS_FILE, {"theme": "light", "monitor_interval": 30})
            data["_diagram"] = settings.get("diagram", {})
            self.send_json(data)
            return

        if path == "/api/tools":
            self.send_json(get_all_tool_info())
            return

        if path == "/api/tools/state":
            session = self.require_auth("viewer")
            if not session: return
            self.send_json(get_tool_controller().get_full_state())
            return

        if path == "/api/alerts":
            session = self.require_auth("viewer")
            if not session: return
            try:
                alerts = json.loads(ALERTS_FILE.read_text(encoding="utf-8"))
            except:
                alerts = []
            self.send_json(list(reversed(alerts[-50:])))
            return

        if path == "/api/logs":
            session = self.require_auth("viewer")
            if not session: return
            try:
                logs = json.loads(LOGS_FILE.read_text(encoding="utf-8"))
            except:
                logs = []
            self.send_json(list(reversed(logs[-100:])))
            return

        if path == "/api/scan":
            session = self.require_auth("operator")
            if not session: return
            self.send_json(get_scan_status())
            return

        if path == "/api/monitor":
            session = self.require_auth("viewer")
            if not session: return
            self.send_json({
                "status": "running" if _monitor_running else "stopped",
                "devices": get_monitor_state(),
                "bandwidth": get_bandwidth_data(),
            })
            return

        if path == "/api/settings":
            session = self.require_auth("admin")
            if not session: return
            try:
                settings = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            except:
                settings = {"theme": "light", "monitor_interval": 30}
            self.send_json(settings)
            return

        if path == "/api/users":
            session = self.require_auth("admin")
            if not session: return
            try:
                users = json.loads(USERS_FILE.read_text(encoding="utf-8"))
            except:
                users = {}
            safe_users = {}
            for uname, uinfo in users.items():
                safe_users[uname] = {k: v for k, v in uinfo.items() if k != "password"}
            self.send_json(safe_users)
            return

        if path == "/api/stats":
            session = self.require_auth("viewer")
            if not session: return
            data = load_data()
            pts = all_ports(data)
            devices = data.get("devices", [])
            wireless = data.get("wireless", [])
            self.send_json({
                "isps": len(data["isps"]),
                "switches": len(data["switches"]),
                "ports": len(pts),
                "connections": len(data["connections"]),
                "devices": len(devices),
                "wireless": len(wireless),
                "monitor_status": "running" if _monitor_running else "stopped",
                "scan_status": _scan_progress.get("status", "idle"),
            })
            return

        if path == "/api/export/json":
            data = load_data()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Disposition", 'attachment; filename="network_export.json"')
            self.end_headers()
            self.wfile.write(json.dumps(data, indent=2).encode("utf-8"))
            return

        if path == "/api/export/csv":
            data = load_data()
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(["Type", "Name", "IP", "Location", "Ports", "Status"])
            for i in data.get("isps", []):
                writer.writerow(["ISP", i["name"], i.get("public_ip", ""), "", "", i.get("status", "active")])
            for s in data.get("switches", []):
                writer.writerow(["Switch", s["name"], s.get("management_ip", ""), s.get("location", ""),
                                len(s.get("ports", [])), s.get("status", "active")])
            for d in data.get("devices", []):
                writer.writerow([d.get("type", "Device"), d.get("hostname", ""), d.get("ip", ""), "", "", d.get("status", "active")])
            content = output.getvalue()
            self.send_response(200)
            self.send_header("Content-Type", "text/csv")
            self.send_header("Content-Disposition", 'attachment; filename="network_export.csv"')
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content.encode("utf-8"))
            return

        self.serve_static(path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/auth/login":
            self._handle_login()
            return
        if path == "/api/auth/logout":
            self._handle_logout()
            return

        if path == "/api/scan/start":
            session = self.require_auth("operator")
            if not session: return
            try:
                payload = self.read_json()
                subnet = payload.get("subnet", get_local_subnet())
            except:
                subnet = get_local_subnet()
            result = start_scan(subnet)
            log_event("scan", f"Scan started on {subnet}", session.get("username", "unknown"))
            self.send_json(result)
            return

        if path == "/api/scan/stop":
            session = self.require_auth("operator")
            if not session: return
            result = stop_scan()
            log_event("scan", "Scan stopped", session.get("username", "unknown"))
            self.send_json(result)
            return

        if path == "/api/monitor/start":
            session = self.require_auth("operator")
            if not session: return
            result = start_monitoring()
            self.send_json(result)
            return

        if path == "/api/monitor/stop":
            session = self.require_auth("operator")
            if not session: return
            result = stop_monitoring()
            self.send_json(result)
            return

        if path.startswith("/api/alerts/") and path.endswith("/ack"):
            session = self.require_auth("operator")
            if not session: return
            alert_id = path.split("/")[3]
            try:
                alerts = json.loads(ALERTS_FILE.read_text(encoding="utf-8"))
                for a in alerts:
                    if a["id"] == alert_id:
                        a["acknowledged"] = True
                        break
                ALERTS_FILE.write_text(json.dumps(alerts, indent=2), encoding="utf-8")
                self.send_json({"status": "acknowledged"})
            except:
                self.send_error_json(500, "Failed to acknowledge alert")
            return

        data = load_data()
        session = self.require_auth("operator")
        if not session: return

        try:
            payload = self.read_json()
            if path == "/api/isps":
                created = self.create_isp(data, payload)
            elif path == "/api/switches":
                created = self.create_switch(data, payload)
            elif path == "/api/ports":
                created = self.create_port(data, payload)
            elif path == "/api/connections":
                created = self.create_connection(data, payload)
            elif path == "/api/vlans":
                created = self.create_vlan(data, payload)
            elif path == "/api/devices":
                created = self.create_device(data, payload)
            elif path == "/api/import":
                created = self._import_data(data, payload)
            elif path == "/api/settings":
                created = self._update_settings(payload)
            elif path == "/api/alert":
                add_alert(payload.get("level", "info"), payload.get("title", ""), payload.get("message", ""), payload.get("source", ""))
                self.send_json({"status": "alert_created"})
                return
            elif path == "/api/log":
                log_event(payload.get("type", "info"), payload.get("message", ""), session.get("username", "unknown"))
                self.send_json({"status": "logged"})
                return
            else:
                self.send_error_json(404, "Endpoint not found")
                return
        except ValueError as e:
            self.send_error_json(400, str(e))
            return

        save_data(data)
        self.send_json(created, status=201)

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        session = self.require_auth("operator")
        if not session: return

        data = load_data()
        try:
            payload = self.read_json()

            if path == "/api/positions":
                positions = payload.get("positions", {})
                if isinstance(positions, dict):
                    save_json_file(POSITIONS_FILE, positions)
                self.send_json({"status": "saved"})
                return

            if path == "/api/shapes":
                shapes = payload.get("shapes", [])
                if not isinstance(shapes, list):
                    self.send_error_json(400, "Shapes must be a list")
                    return
                save_json_file(SHAPES_FILE, shapes)
                self.send_json({"status": "saved", "count": len(shapes)})
                return

            if path == "/api/diagram":
                settings = load_json_file(SETTINGS_FILE, {"theme": "light", "monitor_interval": 30})
                diagram = settings.get("diagram", {})
                if isinstance(payload.get("diagram"), dict):
                    diagram.update(payload["diagram"])
                else:
                    diagram.update(payload)
                settings["diagram"] = diagram
                save_json_file(SETTINGS_FILE, settings)
                self.send_json({"status": "saved", "diagram": diagram})
                return

            if path.startswith("/api/switches/"):
                switch_id = path.split("/")[3]
                sw = find_switch(data, switch_id)
                if not sw:
                    self.send_error_json(404, "Switch not found")
                    return
                for key in ["name", "location", "management_ip", "model", "status", "vlan"]:
                    if key in payload:
                        sw[key] = clean_text(payload[key])
                save_data(data)
                self.send_json(sw)
                log_event("update", f"Switch updated: {sw['name']}", session.get("username", "unknown"))
                return

            if path.startswith("/api/isps/"):
                isp_id = path.split("/")[3]
                isp = next((i for i in data["isps"] if i["id"] == isp_id), None)
                if not isp:
                    self.send_error_json(404, "ISP not found")
                    return
                for key in ["name", "public_ip", "circuit_id", "contact", "status"]:
                    if key in payload:
                        isp[key] = clean_text(payload[key])
                save_data(data)
                self.send_json(isp)
                log_event("update", f"ISP updated: {isp['name']}", session.get("username", "unknown"))
                return

            self.send_error_json(404, "Endpoint not found")
        except Exception as e:
            self.send_error_json(500, str(e))

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        parts = [unquote(p) for p in parsed.path.strip("/").split("/")]

        if len(parts) < 3 or parts[0] != "api":
            self.send_error_json(404, "Endpoint not found")
            return

        session = self.require_auth("operator")
        if not session: return

        data = load_data()
        collection, item_id = parts[1], parts[2]
        deleted = False

        if collection == "isps":
            deleted = self.delete_isp(data, item_id)
        elif collection == "switches":
            deleted = self.delete_switch(data, item_id)
        elif collection == "ports":
            deleted = self.delete_port(data, item_id)
        elif collection == "connections":
            deleted = self.delete_connection(data, item_id)
        elif collection == "devices":
            before = len(data.get("devices", []))
            data["devices"] = [d for d in data.get("devices", []) if d["id"] != item_id]
            deleted = len(data["devices"]) != before
        elif collection == "vlans":
            before = len(data.get("vlans", []))
            data["vlans"] = [v for v in data.get("vlans", []) if v["id"] != item_id]
            deleted = len(data["vlans"]) != before
        elif collection == "alerts":
            try:
                alerts = json.loads(ALERTS_FILE.read_text(encoding="utf-8"))
                before = len(alerts)
                alerts = [a for a in alerts if a["id"] != item_id]
                ALERTS_FILE.write_text(json.dumps(alerts, indent=2), encoding="utf-8")
                deleted = len(alerts) != before
            except:
                self.send_error_json(500, "Failed to delete alert")
                return
        else:
            self.send_error_json(404, "Endpoint not found")
            return

        if not deleted:
            self.send_error_json(404, "Item not found")
            return

        save_data(data)
        self.send_json({"deleted": item_id})

    def _handle_auth_get(self, path: str, parsed) -> None:
        if path == "/api/auth/verify":
            session = self.get_session()
            if session:
                self.send_json({"valid": True, "user": session})
            else:
                self.send_json({"valid": False})
            return

        if path == "/api/auth/users":
            try:
                users = json.loads(USERS_FILE.read_text(encoding="utf-8"))
                self.send_json({"users": list(users.keys())})
            except:
                self.send_json({"users": ["admin"]})
            return

    def _handle_login(self) -> None:
        try:
            payload = self.read_json()
            username = payload.get("username", "")
            password = payload.get("password", "")
            user = authenticate(username, password)
            if user:
                token = create_session(username)
                self.send_json({
                    "token": token,
                    "user": user,
                })
                log_event("auth", f"User {username} logged in", username)
            else:
                self.send_error_json(401, "Invalid credentials")
        except Exception as e:
            self.send_error_json(400, str(e))

    def _handle_logout(self) -> None:
        auth_header = self.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:]
            sessions = load_sessions()
            if token in sessions:
                username = sessions[token].get("username", "unknown")
                del sessions[token]
                save_sessions(sessions)
                log_event("auth", f"User {username} logged out", username)
        self.send_json({"status": "logged_out"})

    def create_isp(self, data: dict, payload: dict) -> dict:
        name = clean_text(payload.get("name"))
        if not name:
            raise ValueError("ISP name is required")
        isp = {
            "id": make_id(), "name": name,
            "circuit_id": clean_text(payload.get("circuit_id")),
            "public_ip": clean_text(payload.get("public_ip")),
            "contact": clean_text(payload.get("contact")),
            "status": clean_text(payload.get("status")) or "active",
            "ports": [], "created_at": now_iso(),
        }
        data["isps"].append(isp)
        log_event("create", f"ISP created: {name}")
        return isp

    def create_switch(self, data: dict, payload: dict) -> dict:
        name = clean_text(payload.get("name"))
        if not name:
            raise ValueError("Switch name is required")
        sw = {
            "id": make_id(), "name": name,
            "location": clean_text(payload.get("location")),
            "management_ip": clean_text(payload.get("management_ip")),
            "model": clean_text(payload.get("model")),
            "status": "active", "vlan": "", "ports": [], "created_at": now_iso(),
        }
        port_count = parse_non_negative_int(payload.get("port_count"), "Port count", 0, 256)
        if port_count:
            speed = clean_text(payload.get("port_speed")) or "1G"
            ts = now_iso()
            for i in range(1, port_count + 1):
                sw["ports"].append({
                    "id": make_id(), "name": f"Port {i}",
                    "speed": speed, "vlan": "", "status": "active", "created_at": ts
                })
        data["switches"].append(sw)
        log_event("create", f"Switch created: {name} ({port_count} ports)")
        return sw

    def create_port(self, data: dict, payload: dict) -> dict:
        switch_id = clean_text(payload.get("switch_id"))
        sw = find_switch(data, switch_id)
        if not sw:
            raise ValueError("A valid switch is required")

        template = clean_text(payload.get("name"))
        if not template:
            raise ValueError("Port label or prefix is required")

        count = parse_positive_int(payload.get("count"), "Port quantity", 1, 256)
        start = parse_positive_int(payload.get("start"), "Port start", 1, 10000)
        force_sequence = clean_text(payload.get("force_sequence")).lower() == "true"

        names = []
        for number in range(start, start + count):
            if count == 1 and not force_sequence:
                names.append(template)
            elif "{n}" in template:
                names.append(template.replace("{n}", str(number)))
            else:
                names.append(f"{template}{number}")

        existing = {p["name"].lower() for p in sw.get("ports", [])}
        duplicates = [n for n in names if n.lower() in existing]
        if duplicates:
            raise ValueError(f"Port already exists: {duplicates[0]}")

        ts = now_iso()
        ports = []
        for name in names:
            ports.append({
                "id": make_id(), "name": name,
                "speed": clean_text(payload.get("speed")) or "1G",
                "vlan": clean_text(payload.get("vlan")),
                "status": clean_text(payload.get("status")) or "active",
                "created_at": ts,
            })

        sw.setdefault("ports", []).extend(ports)
        if len(ports) == 1:
            return ports[0]
        return {"created": len(ports), "ports": ports}

    def create_connection(self, data: dict, payload: dict) -> dict:
        source = clean_text(payload.get("source"))
        target = clean_text(payload.get("target"))
        medium = clean_text(payload.get("medium")).lower()
        if medium not in {"fiber", "wlan"}:
            raise ValueError("Connection medium must be fiber or wlan")
        if source == target:
            raise ValueError("Connection endpoints must be different")
        if not entity_exists(data, source) or not entity_exists(data, target):
            raise ValueError("Both connection endpoints must exist")

        conn = {
            "id": make_id(), "source": source, "target": target,
            "medium": medium, "label": clean_text(payload.get("label")),
            "bandwidth": clean_text(payload.get("bandwidth")),
            "notes": clean_text(payload.get("notes")), "created_at": now_iso(),
        }
        data["connections"].append(conn)
        log_event("connection", f"Link created: {entity_label(data, source)} -> {entity_label(data, target)}")
        return conn

    def create_vlan(self, data: dict, payload: dict) -> dict:
        vid = clean_text(payload.get("id"))
        if not vid:
            raise ValueError("VLAN ID is required")
        name = clean_text(payload.get("name")) or f"VLAN {vid}"
        if "vlans" not in data:
            data["vlans"] = []
        vlan = {"id": vid, "name": name, "created_at": now_iso()}
        data["vlans"].append(vlan)
        log_event("create", f"VLAN created: {vid} ({name})")
        return vlan

    def create_device(self, data: dict, payload: dict) -> dict:
        name = clean_text(payload.get("hostname") or payload.get("name"))
        ip = clean_text(payload.get("ip"))
        if not name:
            raise ValueError("Device name is required")
        device = {
            "id": make_id(),
            "hostname": name,
            "ip": ip,
            "type": clean_text(payload.get("type")) or "device",
            "status": clean_text(payload.get("status")) or "active",
            "os": clean_text(payload.get("os")) or "Unknown",
            "ports": [],
            "created_at": now_iso(),
            "last_seen": now_iso(),
        }
        data.setdefault("devices", []).append(device)
        log_event("create", f"Device created: {name}")
        return device

    def _import_data(self, data: dict, payload: dict) -> dict:
        imported = payload.get("data", payload)
        count = 0
        if "isps" in imported:
            for isp_data in imported["isps"]:
                isp_data["id"] = make_id()
                isp_data["created_at"] = now_iso()
                if "ports" not in isp_data:
                    isp_data["ports"] = []
                data["isps"].append(isp_data)
                count += 1
        if "switches" in imported:
            for sw_data in imported["switches"]:
                sw_data["id"] = make_id()
                sw_data["created_at"] = now_iso()
                if "ports" not in sw_data:
                    sw_data["ports"] = []
                for p in sw_data.get("ports", []):
                    p["id"] = make_id()
                    p["created_at"] = now_iso()
                data["switches"].append(sw_data)
                count += 1
        if "connections" in imported:
            for conn_data in imported["connections"]:
                conn_data["id"] = make_id()
                conn_data["created_at"] = now_iso()
                data["connections"].append(conn_data)
        log_event("import", f"Imported {count} devices")
        return {"imported": count}

    def _update_settings(self, payload: dict) -> dict:
        try:
            settings = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except:
            settings = {}
        for key in ["theme", "monitor_interval"]:
            if key in payload:
                settings[key] = payload[key]
        SETTINGS_FILE.write_text(json.dumps(settings, indent=2), encoding="utf-8")
        return settings

    def delete_isp(self, data: dict, item_id: str) -> bool:
        before = len(data["isps"])
        data["isps"] = [i for i in data["isps"] if i["id"] != item_id]
        deleted = len(data["isps"]) != before
        if deleted:
            remove_connections_for(data, {f"isp:{item_id}"})
            log_event("delete", f"ISP deleted: {item_id}")
        return deleted

    def delete_switch(self, data: dict, item_id: str) -> bool:
        sw = find_switch(data, item_id)
        if not sw:
            return False
        refs = {f"switch:{item_id}"}
        refs.update(f"port:{p['id']}" for p in sw.get("ports", []))
        data["switches"] = [s for s in data["switches"] if s["id"] != item_id]
        remove_connections_for(data, refs)
        log_event("delete", f"Switch deleted: {sw['name']}")
        return True

    def delete_port(self, data: dict, item_id: str) -> bool:
        for sw in data["switches"]:
            before = len(sw.get("ports", []))
            sw["ports"] = [p for p in sw.get("ports", []) if p["id"] != item_id]
            if len(sw["ports"]) != before:
                remove_connections_for(data, {f"port:{item_id}"})
                return True
        return False

    def delete_connection(self, data: dict, item_id: str) -> bool:
        before = len(data["connections"])
        data["connections"] = [c for c in data["connections"] if c["id"] != item_id]
        deleted = len(data["connections"]) != before
        if deleted:
            log_event("delete", "Connection deleted")
        return deleted

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except json.JSONDecodeError:
            raise ValueError("Request body must be valid JSON")

    def serve_static(self, request_path: str) -> None:
        relative_path = "index.html" if request_path in {"/", ""} else request_path.lstrip("/")
        file_path = (STATIC_DIR / relative_path).resolve()
        try:
            file_path.relative_to(STATIC_DIR.resolve())
        except ValueError:
            self.send_error(403)
            return
        if not file_path.exists() or not file_path.is_file():
            self.send_error(404)
            return

        ext = file_path.suffix.lower()
        content_type = MIME_MAP.get(ext) or mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"

        if ext == ".html":
            content = file_path.read_text(encoding="utf-8")
            try:
                settings = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
                theme = settings.get("theme", "light")
            except:
                theme = "light"
            content = content.replace('</head>', f'<meta name="theme" content="{theme}"></head>', 1)
            body = content.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(file_path.stat().st_size))
            self.end_headers()
            with file_path.open("rb") as f:
                self.wfile.write(f.read())

    def send_json(self, payload: dict | list, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, status: int, message: str) -> None:
        self.send_json({"error": message}, status=status)

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.end_headers()


# ═══════════════════════════════════════════════════════════════════════
#  ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════

def run() -> None:
    ensure_data_file()
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), NetworkMapHandler)
    start_monitoring()
    print("=" * 55)
    print("  Network Mapper - Enterprise Edition")
    print("=" * 55)
    print(f"  Web UI:  http://localhost:{port}/")
    print(f"  API:     http://localhost:{port}/api/network")
    print("=" * 55)
    print("  Default login: admin / admin")
    print("=" * 55)
    server.serve_forever()


if __name__ == "__main__":
    run()
