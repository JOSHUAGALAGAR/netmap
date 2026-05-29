"""
NETWORK MAPPER - Enterprise Network Management Tool
A comprehensive system for automatic network discovery, visualization,
monitoring, and management of network infrastructure.
"""

import json
import math
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import simpledialog, messagebox, filedialog, ttk
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional, List, Dict, Any, Callable
import uuid
import copy
import hashlib
import csv
import ipaddress
import logging
import queue
import random
from collections import defaultdict

import customtkinter as ctk

# ═══════════════════════════════════════════════════════════════════════
#  PATHS & CONSTANTS
# ═══════════════════════════════════════════════════════════════════════

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
DATA_FILE = DATA_DIR / "network.json"
TOOL_DIR = ROOT / "tool"
POSITIONS_FILE = DATA_DIR / "positions.json"
USERS_FILE = DATA_DIR / "users.json"
LOGS_FILE = DATA_DIR / "logs.json"
ALERTS_FILE = DATA_DIR / "alerts.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
DEFAULT_DATA = {"isps": [], "switches": [], "connections": [], "vlans": [], "wireless": []}

# Undo
UNDO_STACK = []
UNDO_LIMIT = 25


# ═══════════════════════════════════════════════════════════════════════
#  HELPER FUNCTIONS
# ═══════════════════════════════════════════════════════════════════════

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def make_id() -> str:
    return uuid.uuid4().hex[:12]


def ensure_data_file():
    DATA_DIR.mkdir(exist_ok=True)
    if not DATA_FILE.exists():
        save_data(DEFAULT_DATA)
    for f in [USERS_FILE, LOGS_FILE, ALERTS_FILE, SETTINGS_FILE]:
        if not f.exists():
            f.write_text("{}" if f != LOGS_FILE else "[]", encoding="utf-8")


def load_data() -> dict:
    ensure_data_file()
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, FileNotFoundError):
        return dict(DEFAULT_DATA)


def save_data(data: dict):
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


def push_undo(data: dict):
    global UNDO_STACK
    UNDO_STACK.append(copy.deepcopy(data))
    if len(UNDO_STACK) > UNDO_LIMIT:
        UNDO_STACK.pop(0)


def pop_undo() -> Optional[dict]:
    global UNDO_STACK
    if UNDO_STACK:
        return UNDO_STACK.pop()
    return None


def log_event(event_type: str, message: str, user: str = "system"):
    ensure_data_file()
    try:
        logs = json.loads(LOGS_FILE.read_text(encoding="utf-8"))
    except:
        logs = []
    logs.append({
        "id": make_id(), "type": event_type, "message": message,
        "user": user, "timestamp": now_iso()
    })
    if len(logs) > 1000:
        logs = logs[-1000:]
    LOGS_FILE.write_text(json.dumps(logs, indent=2), encoding="utf-8")


def add_alert(level: str, title: str, message: str, source: str = ""):
    ensure_data_file()
    try:
        alerts = json.loads(ALERTS_FILE.read_text(encoding="utf-8"))
    except:
        alerts = []
    alerts.append({
        "id": make_id(), "level": level, "title": title,
        "message": message, "source": source,
        "timestamp": now_iso(), "acknowledged": False
    })
    if len(alerts) > 500:
        alerts = alerts[-500:]
    ALERTS_FILE.write_text(json.dumps(alerts, indent=2), encoding="utf-8")


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def spread(i, total, w, pad=100):
    if total <= 1:
        return w / 2
    return pad + (i * (w - pad * 2)) / (total - 1)


def _load_tool_image(path, size=None):
    if not path.exists():
        return None
    try:
        img = tk.PhotoImage(file=str(path))
        if size and (img.width() != size or img.height() != size):
            img = img.subsample(max(1, img.width() // size),
                                max(1, img.height() // size))
        return img
    except Exception:
        return None


def _load_connection_icons():
    return {
        "arrow": _load_tool_image(TOOL_DIR / "arrow.png", 24),
        "double_arrow": _load_tool_image(TOOL_DIR / "double arrow.png", 24),
        "fiber_optic": _load_tool_image(TOOL_DIR / "fiber optic.png", 24),
        "optical_fiber": _load_tool_image(TOOL_DIR / "optical fiber.png", 24),
        "utp": _load_tool_image(TOOL_DIR / "UTP.png", 24),
    }


def get_local_subnet():
    """Detect local subnet for scanning."""
    try:
        if sys.platform == "win32":
            out = subprocess.check_output("ipconfig", shell=True, timeout=5).decode("utf-8", errors="replace")
            for line in out.splitlines():
                line = line.strip()
                if "IPv4" in line or "IP Address" in line:
                    parts = line.split(":")
                    if len(parts) >= 2:
                        ip = parts[-1].strip()
                        # Extract subnet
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
    """Ping a single host."""
    try:
        param = "-n" if sys.platform == "win32" else "-c"
        result = subprocess.run(
            ["ping", param, "1", "-w", "500", ip],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=2
        )
        return result.returncode == 0
    except:
        return False


def get_hostname(ip: str) -> str:
    """Try to resolve hostname."""
    try:
        import socket
        return socket.gethostbyaddr(ip)[0]
    except:
        return ip


# ═══════════════════════════════════════════════════════════════════════
#  DATA MODELS
# ═══════════════════════════════════════════════════════════════════════

def find_entity(data, ref):
    kind, _, eid = ref.partition(":")
    if not eid:
        return None
    if kind == "isp":
        for i in data["isps"]:
            if i["id"] == eid:
                return i
    elif kind == "switch":
        for s in data["switches"]:
            if s["id"] == eid:
                return s
    elif kind == "port":
        for s in data["switches"]:
            for p in s.get("ports", []):
                if p["id"] == eid:
                    return p
        for i in data.get("isps", []):
            for p in i.get("ports", []):
                if p["id"] == eid:
                    return p
    elif kind == "device":
        for d in data.get("devices", []):
            if d["id"] == eid:
                return d
    return None


def entity_label(data, ref):
    kind, _, eid = ref.partition(":")
    if not eid:
        return ref
    if kind == "isp":
        for i in data["isps"]:
            if i["id"] == eid:
                return i["name"]
    elif kind == "switch":
        for s in data["switches"]:
            if s["id"] == eid:
                return s["name"]
    elif kind == "device":
        for d in data.get("devices", []):
            if d["id"] == eid:
                return d.get("hostname") or d.get("ip") or "Unknown"
    elif kind == "port":
        for s in data["switches"]:
            for p in s.get("ports", []):
                if p["id"] == eid:
                    return f"{s['name']} / {p['name']}"
        for i in data.get("isps", []):
            for p in i.get("ports", []):
                if p["id"] == eid:
                    return f"{i['name']} / {p['name']}"
    return ref


def all_ports(data):
    r = []
    for s in data["switches"]:
        for p in s.get("ports", []):
            r.append({**p, "switch": s, "device": s["name"], "device_kind": "switch"})
    for i in data.get("isps", []):
        for p in i.get("ports", []):
            r.append({**p, "isp": i, "device": i["name"], "device_kind": "isp"})
    return r


# ═══════════════════════════════════════════════════════════════════════
#  NETWORK SCANNER
# ═══════════════════════════════════════════════════════════════════════

class NetworkScanner:
    """Performs automatic network discovery via ping sweep."""

    def __init__(self, app):
        self.app = app
        self.scanning = False
        self.progress = 0
        self.found_hosts = []
        self.scan_thread = None

    def scan_subnet(self, subnet: str = None):
        """Start scanning a subnet in background thread."""
        if self.scanning:
            return
        if not subnet:
            subnet = get_local_subnet()

        self.scanning = True
        self.found_hosts = []
        self.progress = 0
        self.scan_thread = threading.Thread(target=self._do_scan, args=(subnet,), daemon=True)
        self.scan_thread.start()

    def _do_scan(self, subnet: str):
        """Perform ping sweep."""
        try:
            network = ipaddress.IPv4Network(subnet, strict=False)
            hosts = list(network.hosts())
            total = len(hosts)
            self.app.status(f"Scanning {subnet} ({total} hosts)...")

            for i, ip_obj in enumerate(hosts):
                if not self.scanning:
                    break
                ip = str(ip_obj)
                self.progress = int((i / total) * 100)

                if ping_host(ip):
                    hostname = get_hostname(ip)
                    self.found_hosts.append({"ip": ip, "hostname": hostname})
                    # Try to detect device type via hostname patterns
                    kind = self._detect_type(hostname, ip)
                    self.app.event_generated("scan_found", {
                        "ip": ip, "hostname": hostname, "type": kind
                    })

                if i % 10 == 0:
                    self.app.status(f"Scanning... {self.progress}% ({len(self.found_hosts)} found)")

            self.scanning = False
            self.app.status(f"Scan complete: {len(self.found_hosts)} devices found on {subnet}")
            add_alert("info", "Network Scan Complete",
                      f"Found {len(self.found_hosts)} devices on {subnet}")
            log_event("scan", f"Network scan complete: {len(self.found_hosts)} devices on {subnet}")
        except Exception as e:
            self.scanning = False
            self.app.status(f"Scan error: {e}", True)

    def _detect_type(self, hostname: str, ip: str) -> str:
        hl = hostname.lower()
        if any(x in hl for x in ["router", "gateway", "rtr"]):
            return "router"
        if any(x in hl for x in ["switch", "sw"]):
            return "switch"
        if any(x in hl for x in ["ap", "access", "wifi", "wlan"]):
            return "wireless"
        if any(x in hl for x in ["printer"]):
            return "printer"
        if any(x in hl for x in ["server", "srv"]):
            return "server"
        if any(x in hl for x in ["camera", "cam"]):
            return "camera"
        return "device"

    def stop_scan(self):
        self.scanning = False


# ═══════════════════════════════════════════════════════════════════════
#  MONITORING ENGINE
# ═══════════════════════════════════════════════════════════════════════

class MonitoringEngine:
    """Real-time device monitoring with threading."""

    def __init__(self, app):
        self.app = app
        self.monitoring = False
        self.monitor_thread = None
        self.interval = 30  # seconds
        self.device_status = {}  # ip -> {"status": bool, "latency": ms, "last_seen": str}
        self.bandwidth_data = {}  # conn_id -> [samples...]
        self.callbacks = []

    def start(self):
        if self.monitoring:
            return
        self.monitoring = True
        self.monitor_thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self.monitor_thread.start()
        log_event("monitor", "Real-time monitoring started")

    def stop(self):
        self.monitoring = False
        log_event("monitor", "Real-time monitoring stopped")

    def _monitor_loop(self):
        while self.monitoring:
            try:
                self._check_devices()
                self._update_bandwidth()
            except:
                pass
            time.sleep(self.interval)

    def _check_devices(self):
        """Ping all known devices."""
        data = self.app.data
        all_ips = set()

        # Collect IPs from switches and ISPs
        for sw in data.get("switches", []):
            ip = sw.get("management_ip")
            if ip:
                all_ips.add(ip)
        for isp in data.get("isps", []):
            ip = isp.get("public_ip")
            if ip:
                all_ips.add(ip)
        # Discovered devices
        for d in data.get("devices", []):
            ip = d.get("ip")
            if ip:
                all_ips.add(ip)

        for ip in all_ips:
            start = time.time()
            alive = ping_host(ip)
            latency = round((time.time() - start) * 1000, 1)

            prev = self.device_status.get(ip, {})
            was_alive = prev.get("status", False)

            self.device_status[ip] = {
                "status": alive,
                "latency": latency,
                "last_seen": now_iso(),
                "last_change": prev.get("last_change") if was_alive == alive else now_iso(),
            }

            # Generate alert on status change
            if was_alive and not alive:
                add_alert("warning", f"Device {ip} went DOWN",
                          f"Device {ip} is unreachable (latency: {latency}ms)", ip)
                log_event("monitor", f"Device DOWN: {ip}")
            elif not was_alive and alive:
                add_alert("success", f"Device {ip} is UP",
                          f"Device {ip} recovered", ip)
                log_event("monitor", f"Device UP: {ip}")

        # Notify app
        self.app.event_generated("monitor_update", dict(self.device_status))

    def _update_bandwidth(self):
        """Simulate bandwidth data collection."""
        data = self.app.data
        for conn in data.get("connections", []):
            cid = conn["id"]
            if cid not in self.bandwidth_data:
                self.bandwidth_data[cid] = []
            # Simulate bandwidth sample (in Mbps)
            sample = random.uniform(10, 1000)
            self.bandwidth_data[cid].append({
                "timestamp": now_iso(),
                "usage": round(sample, 1),
                "max": 1000
            })
            # Keep last 60 samples
            if len(self.bandwidth_data[cid]) > 60:
                self.bandwidth_data[cid] = self.bandwidth_data[cid][-60:]

    def get_device_status(self, ip: str) -> dict:
        return self.device_status.get(ip, {"status": False, "latency": 0, "last_seen": "never"})

    def get_bandwidth(self, conn_id: str) -> list:
        return self.bandwidth_data.get(conn_id, [])


# ═══════════════════════════════════════════════════════════════════════
#  USER AUTH SYSTEM
# ═══════════════════════════════════════════════════════════════════════

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def init_users():
    if not USERS_FILE.exists():
        users = {
            "admin": {
                "password": hash_password("admin"),
                "role": "admin",
                "name": "Administrator",
                "created_at": now_iso()
            },
            "operator": {
                "password": hash_password("operator"),
                "role": "operator",
                "name": "Operator",
                "created_at": now_iso()
            },
            "viewer": {
                "password": hash_password("viewer"),
                "role": "viewer",
                "name": "Viewer",
                "created_at": now_iso()
            }
        }
        USERS_FILE.write_text(json.dumps(users, indent=2), encoding="utf-8")


def load_users() -> dict:
    init_users()
    try:
        return json.loads(USERS_FILE.read_text(encoding="utf-8"))
    except:
        return {}


def save_users(users: dict):
    USERS_FILE.write_text(json.dumps(users, indent=2), encoding="utf-8")


def authenticate(username: str, password: str) -> Optional[dict]:
    users = load_users()
    if username in users and users[username]["password"] == hash_password(password):
        return {"username": username, **users[username]}
    return None


# ═══════════════════════════════════════════════════════════════════════
#  SETTINGS MANAGER
# ═══════════════════════════════════════════════════════════════════════

class SettingsManager:
    """Persistent application settings manager."""

    DEFAULTS = {
        "appearance_mode": "System",
        "monitor_interval": 30,
        "scan_subnet": "192.168.1.0/24",
        "ping_timeout_ms": 500,
        "max_log_entries": 1000,
        "max_alert_entries": 500,
        "auto_save_interval_min": 5,
        "dashboard_refresh_sec": 5,
        "enable_alerts": True,
        "enable_bandwidth_mon": True,
    }

    def __init__(self):
        self._settings = dict(self.DEFAULTS)
        self._load()

    def _load(self):
        try:
            if SETTINGS_FILE.exists():
                data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
                self._settings.update(data)
        except Exception:
            pass

    def save(self):
        try:
            SETTINGS_FILE.write_text(json.dumps(self._settings, indent=2), encoding="utf-8")
        except Exception:
            pass

    def get(self, key: str, default=None):
        return self._settings.get(key, default)

    def set(self, key: str, value):
        self._settings[key] = value
        self.save()

    def get_all(self) -> dict:
        return dict(self._settings)

    def update(self, data: dict):
        self._settings.update(data)
        self.save()


# ═══════════════════════════════════════════════════════════════════════
#  IPAM (IP ADDRESS MANAGEMENT)
# ═══════════════════════════════════════════════════════════════════════

IPAM_FILE = DATA_DIR / "ipam.json"

class IPAMManager:
    """IP Address Management for subnet tracking and IP allocation."""

    def __init__(self):
        self._data = self._load()

    def _load(self) -> dict:
        try:
            if IPAM_FILE.exists():
                return json.loads(IPAM_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
        return {"subnets": [], "reservations": [], "allocations": []}

    def save(self):
        try:
            IPAM_FILE.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        except Exception:
            pass

    def add_subnet(self, cidr: str, name: str = "", description: str = ""):
        """Add a subnet for management."""
        net = ipaddress.IPv4Network(cidr, strict=False)
        subnet = {
            "id": make_id(),
            "cidr": str(net),
            "network": str(net.network_address),
            "netmask": str(net.netmask),
            "prefix": net.prefixlen,
            "name": name or f"Subnet {cidr}",
            "description": description,
            "total_ips": net.num_addresses,
            "used_ips": 0,
            "created_at": now_iso()
        }
        self._data["subnets"].append(subnet)
        self.save()
        return subnet

    def remove_subnet(self, subnet_id: str):
        self._data["subnets"] = [s for s in self._data["subnets"] if s["id"] != subnet_id]
        self.save()

    def get_subnets(self) -> list:
        return list(self._data["subnets"])

    def allocate_ip(self, subnet_id: str, ip: str, hostname: str = "", mac: str = "",
                     description: str = ""):
        """Allocate an IP address in a subnet."""
        alloc = {
            "id": make_id(),
            "subnet_id": subnet_id,
            "ip": ip,
            "hostname": hostname,
            "mac": mac,
            "description": description,
            "allocated_at": now_iso(),
            "status": "active"
        }
        self._data["allocations"].append(alloc)
        # Update usage count
        for s in self._data["subnets"]:
            if s["id"] == subnet_id:
                s["used_ips"] = sum(1 for a in self._data["allocations"]
                                    if a["subnet_id"] == subnet_id and a["status"] == "active")
        self.save()
        return alloc

    def release_ip(self, alloc_id: str):
        for a in self._data["allocations"]:
            if a["id"] == alloc_id:
                a["status"] = "released"
                a["released_at"] = now_iso()
                break
        self.save()

    def get_allocations(self, subnet_id: str = None) -> list:
        if subnet_id:
            return [a for a in self._data["allocations"] if a["subnet_id"] == subnet_id]
        return list(self._data["allocations"])

    def find_ip(self, ip: str) -> Optional[dict]:
        for a in self._data["allocations"]:
            if a["ip"] == ip and a["status"] == "active":
                return a
        return None

    def detect_conflicts(self) -> list:
        """Detect IP conflicts across allocations."""
        conflicts = []
        ips = defaultdict(list)
        for a in self._data["allocations"]:
            if a["status"] == "active":
                ips[a["ip"]].append(a)
        for ip, allocs in ips.items():
            if len(allocs) > 1:
                conflicts.append({"ip": ip, "allocations": allocs})
        return conflicts


# ═══════════════════════════════════════════════════════════════════════
#  DEVICE TAG MANAGER
# ═══════════════════════════════════════════════════════════════════════

TAGS_FILE = DATA_DIR / "tags.json"

class TagManager:
    """Simple tag/keyword system for devices and entities."""

    def __init__(self):
        self._data = self._load()

    def _load(self) -> dict:
        try:
            if TAGS_FILE.exists():
                return json.loads(TAGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
        return {"tags": [], "entity_tags": {}}

    def save(self):
        try:
            TAGS_FILE.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        except Exception:
            pass

    def get_all_tags(self) -> list:
        return list(self._data["tags"])

    def add_tag(self, tag: str):
        tag = tag.strip().lower()
        if tag and tag not in self._data["tags"]:
            self._data["tags"].append(tag)
            self.save()

    def remove_tag(self, tag: str):
        tag = tag.strip().lower()
        if tag in self._data["tags"]:
            self._data["tags"].remove(tag)
            # Remove from all entities
            for eid in list(self._data["entity_tags"].keys()):
                if tag in self._data["entity_tags"].get(eid, []):
                    self._data["entity_tags"][eid].remove(tag)
            self.save()

    def get_entity_tags(self, entity_id: str) -> list:
        return list(self._data["entity_tags"].get(entity_id, []))

    def set_entity_tags(self, entity_id: str, tags: list):
        self._data["entity_tags"][entity_id] = [t.strip().lower() for t in tags if t.strip()]
        self.save()

    def add_entity_tag(self, entity_id: str, tag: str):
        tag = tag.strip().lower()
        if not tag:
            return
        if entity_id not in self._data["entity_tags"]:
            self._data["entity_tags"][entity_id] = []
        if tag not in self._data["entity_tags"][entity_id]:
            self._data["entity_tags"][entity_id].append(tag)
            if tag not in self._data["tags"]:
                self._data["tags"].append(tag)
            self.save()

    def remove_entity_tag(self, entity_id: str, tag: str):
        tag = tag.strip().lower()
        if entity_id in self._data["entity_tags"] and tag in self._data["entity_tags"][entity_id]:
            self._data["entity_tags"][entity_id].remove(tag)
            self.save()

    def search_by_tag(self, tag: str) -> list:
        tag = tag.strip().lower()
        return [eid for eid, tags in self._data["entity_tags"].items() if tag in tags]


# ═══════════════════════════════════════════════════════════════════════
#  VENDOR / MAC LOOKUP (built-in OUI database)
# ═══════════════════════════════════════════════════════════════════════

# Common MAC OUI prefixes for vendor identification
MAC_VENDORS = {
    "00037F": "Cisco",
    "0003E8": "HP",
    "000C29": "VMware",
    "0013C3": "Aruba",
    "00155D": "Microsoft",
    "0017C8": "Dell",
    "001C23": "HP",
    "001E49": "Cisco",
    "002137": "Intel",
    "00215A": "Dell",
    "002268": "Netgear",
    "002481": "Cisco",
    "002590": "MikroTik",
    "0025B3": "Ubiquiti",
    "00278C": "Lenovo",
    "002A6A": "Apple",
    "003018": "Dell",
    "003048": "Intel",
    "0030F1": "Cisco",
    "0050B6": "Cisco",
    "00605C": "Apple",
    "008037": "Apple",
    "00904C": "IBM",
    "0090D0": "HP",
    "00A0C9": "Intel",
    "00B0D0": "Intel",
    "00D0B7": "Intel",
    "00E04C": "HP",
    "00E0B0": "3Com",
    "00E0F7": "Dell",
    "080007": "Apple",
    "08002B": "DEC",
    "080046": "Sun",
    "0C4DE9": "Ubiquiti",
    "18E2C3": "Huawei",
    "1C1B0D": "D-Link",
    "1C69A5": "Cisco",
    "24A43C": "Huawei",
    "28C2DD": "HP",
    "2C541D": "Motorola",
    "34A395": "HP",
    "3C970E": "Cisco",
    "44D9E7": "Raspberry Pi",
    "483C0C": "Cisco",
    "4C5E0C": "Cisco",
    "5056BF": "VMware",
    "585076": "Raspberry Pi",
    "5C3A45": "Huawei",
    "6038E0": "HP",
    "64B9E8": "Google",
    "68A3C4": "Juniper",
    "6C8CDB": "HP",
    "70B3D5": "MikroTik",
    "74DA38": "Apple",
    "784476": "HP",
    "78D6F0": "VMware",
    "7C213E": "Huawei",
    "80C5F2": "HP",
    "8863DF": "HP",
    "8CB64F": "Cisco",
    "90F652": "Apple",
    "98D6F7": "Dell",
    "A0369F": "Ubiquiti",
    "A41F72": "Dell",
    "A44CC8": "Cisco",
    "AC8D14": "Samsung",
    "B0A9F3": "Asus",
    "B4B676": "Cisco",
    "B81CA0": "Huawei",
    "BCAEC5": "HP",
    "C0EAE4": "Cisco",
    "C43C3C": "Cisco",
    "C89CDC": "Cisco",
    "CCD8C1": "HP",
    "D067E5": "Cisco",
    "D4CA6D": "Cisco",
    "DC2B2A": "TP-Link",
    "E0CB4E": "Apple",
    "E07C53": "MikroTik",
    "E488B7": "Xiaomi",
    "F083F8": "Aruba",
    "F4E6D7": "Huawei",
    "F84F57": "Ubiquiti",
    "F8E71E": "D-Link",
    "FC1D59": "HP",
}


def lookup_vendor(mac: str) -> str:
    """Look up vendor by MAC address."""
    mac_clean = mac.upper().replace(":", "").replace("-", "").replace(".", "")
    if len(mac_clean) < 6:
        return "Unknown"
    prefix = mac_clean[:6]
    return MAC_VENDORS.get(prefix, "Unknown")


def generate_mac() -> str:
    """Generate a random MAC address."""
    return ":".join(f"{random.randint(0, 255):02x}" for _ in range(6))


# ═══════════════════════════════════════════════════════════════════════
#  COLOR SYSTEM (Professional Theme Palette)
# ═══════════════════════════════════════════════════════════════════════

# Primary palette
TEAL = "#148f83"
TEAL_DARK = "#0b6b62"
TEAL_LIGHT = "#e6f6f3"
TEAL_MID = "#1aad9f"

# Accent palette
AMBER = "#d4871c"
AMBER_LIGHT = "#fdf0dc"
ROSE = "#b84a62"
ROSE_LIGHT = "#fbe8ed"

# Semantic palette
GREEN = "#2d9049"
GREEN_LIGHT = "#e8f5ec"
RED = "#c0392b"
RED_LIGHT = "#fbe9e7"
BLUE = "#2563a8"
BLUE_LIGHT = "#e3eef8"

# Neutrals
INK = "#1a1a2e"
MUTED = "#6b7280"
SURFACE_LIGHT = "#f8f9fb"
SURFACE_DARK = "#1e1e2e"
BORDER_LIGHT = "#e2e5ea"
BORDER_DARK = "#33363e"
SHADOW = "#e0e0e0"

# Typography scale
FONT_FAMILY = "Segoe UI"
FONT_XS = 8
FONT_SM = 9
FONT_MD = 10
FONT_BASE = 11
FONT_LG = 13
FONT_XL = 16
FONT_2XL = 20
FONT_3XL = 26

# Spacing scale
SP_XS = 2
SP_SM = 4
SP_MD = 8
SP_LG = 12
SP_XL = 16
SP_2XL = 24


# ═══════════════════════════════════════════════════════════════════════
#  TOPOLOGY CANVAS (Enhanced)
# ═══════════════════════════════════════════════════════════════════════

class TopologyCanvas(ctk.CTkCanvas):
    """Interactive topology canvas with full visualization capabilities."""

    NODE_W = 178
    ISP_Y = 80
    SWITCH_Y = 240

    def __init__(self, parent, app, **kwargs):
        bg_color = app._apply_appearance_mode(
            ctk.ThemeManager.theme["CTkFrame"]["fg_color"])
        super().__init__(parent, bg=bg_color, highlightthickness=0, **kwargs)
        self.app = app
        self.data = app.data
        self.zoom = 1.0
        self.cw = 720
        self.ch = 600

        # Icons
        self.conn_icons = _load_connection_icons()
        self.isp_icon = _load_tool_image(TOOL_DIR / "isp.png", 16)
        self.switch_icon = _load_tool_image(TOOL_DIR / "network-switch.png", 16)

        # State
        self.drag_ref = None
        self.drag_sx = self.drag_sy = self.drag_ox = self.drag_oy = 0
        self.selected_node = None
        self.conn_src = None
        self.conn_src_pos = None
        self.conn_preview = None

        # Data structures
        self.node_info = {}
        self.port_items = {}
        self.link_ids = []
        self.link_conn_map = {}
        self.arrow_items = []
        self.icon_items = []

        # VLAN overlay colors
        self.vlan_colors = ["#e74c3c", "#3498db", "#2ecc71", "#f39c12",
                            "#9b59b6", "#1abc9c", "#e67e22", "#34495e"]

        self.bind("<Button-1>", self.on_click)
        self.bind("<B1-Motion>", self.on_drag)
        self.bind("<ButtonRelease-1>", self.on_release)
        self.bind("<Button-3>", self.on_right_click)
        self.bind("<MouseWheel>", self.on_wheel)
        self.bind("<Button-4>", self.on_wheel)
        self.bind("<Button-5>", self.on_wheel)
        self.bind("<Configure>", self.on_resize)

    def on_resize(self, e):
        self.cw = max(e.width, 720)
        self.ch = max(e.height, 500)
        self.configure(scrollregion=(0, 0, self.cw, self.ch))
        self.redraw()

    def on_wheel(self, e):
        if e.num == 4 or e.delta > 0:
            self.zoom = clamp(self.zoom * 1.1, 0.4, 2.0)
        else:
            self.zoom = clamp(self.zoom / 1.1, 0.4, 2.0)
        self.redraw()

    def zoom_in(self):
        self.zoom = clamp(self.zoom * 1.15, 0.4, 2.0);
        self.redraw()

    def zoom_out(self):
        self.zoom = clamp(self.zoom / 1.15, 0.4, 2.0);
        self.redraw()

    def reset_zoom(self):
        self.zoom = 1.0;
        self.redraw()

    def _theme_colors(self):
        is_dark = ctk.get_appearance_mode() == "Dark"
        if is_dark:
            return {
                "grid": "#2d2d3d",
                "card_bg": "#252535",
                "card_outline": "#3a3a4e",
                "card_outline_active": TEAL_MID,
                "card_outline_down": RED,
                "accent_bar_isp": AMBER,
                "accent_bar_sw": TEAL,
                "text": "#e8e8f0",
                "subtext": "#8888a0",
                "badge_bg": "#2d2d3d",
                "port_area": "#1e2e2c",
                "port_dot": GREEN,
                "port_dot_down": RED,
                "fiber_line": TEAL_MID,
                "wlan_line": AMBER,
                "link_label": "#aaaac0",
                "selection_glow": TEAL_MID,
                "selection_fill": "#1e2e2c",
                "shadow": "#1c1c1c",
            }
        return {
            "grid": "#e8eaee",
            "card_bg": "#ffffff",
            "card_outline": "#d4d7de",
            "card_outline_active": TEAL,
            "card_outline_down": RED,
            "accent_bar_isp": AMBER,
            "accent_bar_sw": TEAL,
            "text": "#1a1a2e",
            "subtext": "#6b7280",
            "badge_bg": "#f0f2f5",
            "port_area": "#e6f4f1",
            "port_dot": GREEN,
            "port_dot_down": RED,
            "fiber_line": TEAL,
            "wlan_line": AMBER,
            "link_label": "#555570",
            "selection_glow": TEAL,
                "selection_fill": "#eef6f4",
                "shadow": "#ededed",
        }

    def redraw(self):
        self.delete("all")
        self.node_info = {}
        self.port_items = {}
        self.link_ids = []
        self.link_conn_map = {}
        self.arrow_items = []
        self.icon_items = []

        self.data = self.app.data
        self.cw = max(self.winfo_width(), 720)
        self.ch = max(self.winfo_height(), 500)

        self._draw_grid()
        layout = self._build_layout()
        self._draw_vlan_overlay(layout)
        self._draw_nodes(layout)
        self._draw_connections(layout)
        self._draw_discovered_devices()
        self._draw_preview()
        self._draw_selection()
        self.app.set_zoom_text()

    def _draw_grid(self):
        c = self._theme_colors()
        s = 30
        for x in range(0, int(self.cw), s):
            for y in range(0, int(self.ch), s):
                self.create_oval(x - 0.5, y - 0.5, x + 0.5, y + 0.5,
                                 fill=c["grid"], outline="", tags="g")

    def _build_layout(self):
        nodes = []
        cw = self.cw

        # ISPs
        for i, isp in enumerate(self.data["isps"]):
            nodes.append({
                "ref": "isp:" + isp["id"], "kind": "isp",
                "title": isp["name"],
                "sub": isp.get("public_ip") or isp.get("circuit_id") or "ISP",
                "x": spread(i, len(self.data["isps"]), cw, 100), "y": self.ISP_Y,
                "ports": isp.get("ports", []), "status": isp.get("status", "active"),
            })

        # Switches
        sc = max(len(self.data["switches"]), 1)
        lw = cw / sc
        for i, sw in enumerate(self.data["switches"]):
            pts = sw.get("ports", [])
            nodes.append({
                "ref": "switch:" + sw["id"], "kind": "switch",
                "title": sw["name"],
                "sub": (sw.get("location") or sw.get("management_ip") or "Switch") +
                       f" · {len(pts)} ports",
                "x": clamp(i * lw + lw / 2, 90, cw - 90), "y": self.SWITCH_Y,
                "ports": pts, "status": sw.get("status", "active"),
                "vlan": sw.get("vlan"),
            })

        # Apply saved positions
        for n in nodes:
            s = self.app.node_pos.get(n["ref"])
            if s:
                n["x"] = clamp(float(s["x"]), 70, cw - 70)
                n["y"] = clamp(float(s["y"]), 50, max(self.ch, 600) - 50)

        my = 600
        for n in nodes:
            if n["y"] + 60 > my:
                my = n["y"] + 120
        self.ch = max(self.ch, my)
        return nodes

    def _draw_vlan_overlay(self, layout):
        """Draw VLAN grouping bubbles around nodes."""
        vlan_groups = defaultdict(list)
        for n in layout:
            vlan = n.get("vlan")
            if vlan:
                vlan_groups[vlan].append(n)

        for idx, (vlan_id, nodes) in enumerate(vlan_groups.items()):
            if len(nodes) < 2:
                continue
            xs = [n["x"] * self.zoom for n in nodes]
            ys = [n["y"] * self.zoom for n in nodes]
            min_x, max_x = min(xs), max(xs)
            min_y, max_y = min(ys), max(ys)
            margin = 60 * self.zoom
            color = self.vlan_colors[idx % len(self.vlan_colors)]
            self.create_rectangle(
                min_x - margin, min_y - margin,
                max_x + margin, max_y + margin,
                outline=color, width=2, dash=(8, 4),
                fill=color, tags="vlan"
            )
            self.create_text(
                (min_x + max_x) / 2, min_y - margin + 14 * self.zoom,
                text=f"VLAN {vlan_id}", fill=color,
                font=("Segoe UI", int(10 * self.zoom), "bold"), tags="vlan"
            )

    def _draw_nodes(self, layout):
        c = self._theme_colors()
        z = self.zoom
        for n in layout:
            x, y = n["x"] * z, n["y"] * z
            w = self.NODE_W * z
            is_isp = n["kind"] == "isp"
            accent = c["accent_bar_isp"] if is_isp else c["accent_bar_sw"]
            lx = x - w / 2
            rx = x + w / 2

            pts = n.get("ports", [])
            has_ports = len(pts) > 0
            h = (82 if has_ports else 68) * z
            ty = y - h / 2
            by = y + h / 2

            status = n.get("status", "active")
            outline_clr = c["card_outline_down"] if status == "down" else c["card_outline"]

            # Subtle shadow behind card
            shadow_off = 3 * z
            self.create_rectangle(
                lx + shadow_off, ty + shadow_off,
                rx + shadow_off, by + shadow_off,
                fill=c["shadow"], outline="", tags=("n", n["ref"]))

            self.create_rectangle(lx, ty, rx, by, fill=c["card_bg"],
                                  outline=outline_clr,
                                  width=1 if status == "active" else 2,
                                  tags=("n", n["ref"]))

            bar_color = c["card_outline_down"] if status == "down" else accent
            self.create_rectangle(lx, ty, lx + 5 * z, by, fill=bar_color,
                                  outline="", tags=("n", n["ref"]))

            # Badge
            badge_w = 54 * z
            self.create_rectangle(lx + 8 * z, ty + 6 * z, lx + 8 * z + badge_w,
                                  ty + 22 * z, fill=c["badge_bg"], outline="",
                                  tags=("n", n["ref"]))
            icon = self.isp_icon if is_isp else self.switch_icon
            if icon:
                self.create_image(lx + 10 * z, ty + 14 * z, image=icon,
                                  anchor="w", tags=("n", n["ref"]))
            else:
                self.create_text(lx + 8 * z + badge_w / 2, ty + 14 * z,
                                 text=n["kind"].upper(), fill=c["subtext"],
                                 font=("Segoe UI", int(8 * z), "bold"),
                                 tags=("n", n["ref"]))

            # VLAN badge
            vlan = n.get("vlan")
            if vlan:
                vlan_color = self.vlan_colors[int(vlan) % len(self.vlan_colors)]
                self.create_text(rx - 6 * z, ty + 28 * z, text=f"VLAN{vlan}",
                                 fill=vlan_color,
                                 font=("Segoe UI", int(6 * z), "bold"),
                                 anchor="e", tags=("n", n["ref"]))

            self.create_text(x, ty + 15 * z, text=n["title"][:22],
                             fill=c["text"],
                             font=("Segoe UI", int(11 * z), "bold"),
                             anchor="n", tags=("n", n["ref"]))

            self.create_text(x, ty + 34 * z, text=n["sub"][:28],
                             fill=c["subtext"],
                             font=("Segoe UI", int(8 * z)),
                             anchor="n", tags=("n", n["ref"]))

            # Monitoring status indicator
            mon_status = self.app.monitor.get_device_status(
                n.get("management_ip") or n.get("public_ip") or "")
            if mon_status.get("status", False):
                self.create_oval(rx - 12 * z, ty + 8 * z, rx - 6 * z, ty + 14 * z,
                                 fill=GREEN, outline="", tags=("n", n["ref"]))
                lat = mon_status.get("latency", 0)
                self.create_text(rx - 9 * z, ty + 10 * z, text=f"{lat}ms",
                                 fill=c["subtext"],
                                 font=("Segoe UI", int(5 * z), "bold"),
                                 tags=("n", n["ref"]))
            else:
                self.create_oval(rx - 12 * z, ty + 8 * z, rx - 6 * z, ty + 14 * z,
                                 fill=c["card_outline"], outline="", tags=("n", n["ref"]))

            # Ports
            if has_ports:
                py = ty + 46 * z
                pb = ty + 70 * z
                self.create_rectangle(lx + 2, py, rx - 2, pb,
                                      fill=c["port_area"], outline="",
                                      tags=("n", n["ref"]))
                mx = min(len(pts), 10)
                sp = (w - 12) / mx
                for j in range(mx):
                    p = pts[j]
                    px = lx + 6 + j * sp + sp / 2
                    p_status = p.get("status", "active")
                    dot_color = c["port_dot_down"] if p_status == "down" else c["port_dot"]
                    pid = self.create_oval(px - 4 * z, py + 8 * z,
                                           px + 4 * z, py + 16 * z,
                                           fill=dot_color, outline="",
                                           tags=("p", "port:" + p["id"]))
                    self.port_items["port:" + p["id"]] = pid
                    port_num = p.get("name", str(j + 1))
                    short_label = port_num.replace("Port ", "").replace("port ", "")[:5]
                    self.create_text(px, py + 20 * z, text=short_label,
                                     fill=c["subtext"],
                                     font=("Segoe UI", int(6 * z), "bold"),
                                     tags=("n", n["ref"]))
                if len(pts) > mx:
                    self.create_text(rx - 14 * z, py + 12 * z,
                                     text=f"+{len(pts) - mx}",
                                     fill=c["subtext"],
                                     font=("Segoe UI", int(7 * z), "bold"),
                                     tags=("n", n["ref"]))

            self.node_info[n["ref"]] = {"x": n["x"], "y": n["y"], "w": w / z, "h": h / z}

    def _draw_connections(self, layout):
        c = self._theme_colors()
        nbr = {n["ref"]: n for n in layout}
        pp = {}
        for n in layout:
            for p in n.get("ports", []):
                ref = "port:" + p["id"]
                idx = n["ports"].index(p)
                mx = min(len(n["ports"]), 10)
                sp = (self.NODE_W - 12) / mx
                px = n["x"] - self.NODE_W / 2 + 6 + idx * sp + sp / 2
                py = n["y"] + 35
                pp[ref] = (px, py)

        for conn in self.data["connections"]:
            sr, tr = conn["source"], conn["target"]
            med = conn.get("medium", "fiber")

            sp = pp.get(sr) if sr.startswith("port:") else \
                (nbr[sr]["x"], nbr[sr]["y"]) if sr in nbr else None
            tp = pp.get(tr) if tr.startswith("port:") else \
                (nbr[tr]["x"], nbr[tr]["y"]) if tr in nbr else None
            if not sp or not tp:
                continue

            clr = c["fiber_line"] if med == "fiber" else c["wlan_line"]
            z = self.zoom
            sx, sy = sp[0] * z, sp[1] * z
            tx, ty = tp[0] * z, tp[1] * z
            dx, dy = abs(tx - sx), abs(ty - sy)
            cv = max(20, min(dx, dy) * 0.3)

            lid = self.create_line(sx, sy, sx, sy + cv, tx, ty - cv, tx, ty,
                                   smooth=True, splinesteps=24,
                                   fill=clr, width=2,
                                   dash=(8, 6) if med == "wlan" else (),
                                   capstyle="round", tags="l")
            self.link_ids.append(lid)
            self.link_conn_map[lid] = conn

            # Arrow
            p0x, p0y = sx, sy
            p1x, p1y = sx, sy + cv
            p2x, p2y = tx, ty - cv
            p3x, p3y = tx, ty
            t = 0.5
            bz_x = (1-t)**3*p0x + 3*(1-t)**2*t*p1x + 3*(1-t)*t**2*p2x + t**3*p3x
            bz_y = (1-t)**3*p0y + 3*(1-t)**2*t*p1y + 3*(1-t)*t**2*p2y + t**3*p3y
            dt = 0.01
            bz_x2 = (1-t-dt)**3*p0x + 3*(1-t-dt)**2*(t+dt)*p1x + 3*(1-t-dt)*(t+dt)**2*p2x + (t+dt)**3*p3x
            bz_y2 = (1-t-dt)**3*p0y + 3*(1-t-dt)**2*(t+dt)*p1y + 3*(1-t-dt)*(t+dt)**2*p2y + (t+dt)**3*p3y
            angle = math.atan2(bz_y2 - bz_y, bz_x2 - bz_x)
            arrow_size = 8 * z
            ax1 = bz_x - arrow_size * math.cos(angle - math.radians(25))
            ay1 = bz_y - arrow_size * math.sin(angle - math.radians(25))
            ax2 = bz_x - arrow_size * math.cos(angle + math.radians(25))
            ay2 = bz_y - arrow_size * math.sin(angle + math.radians(25))
            arrow_id = self.create_polygon(bz_x, bz_y, ax1, ay1, ax2, ay2,
                                           fill=clr, outline=clr, tags="l")
            self.arrow_items.append(arrow_id)

            # Icon
            icon_img = self.conn_icons.get("fiber_optic") or self.conn_icons.get("optical_fiber") \
                if med == "fiber" else self.conn_icons.get("arrow") or self.conn_icons.get("utp")
            if icon_img:
                self.create_image(bz_x - 12, bz_y - 12, image=icon_img, anchor="nw", tags="l")

            # Labels
            label_parts = []
            if conn.get("bandwidth"):
                label_parts.append(conn["bandwidth"])
            if conn.get("label"):
                label_parts.append(conn["label"])
            label_text = " · ".join(label_parts) if label_parts else ""
            if label_text:
                self.create_text(bz_x, bz_y - 14 * z, text=label_text[:24],
                                 fill=c["link_label"],
                                 font=("Segoe UI", int(7 * z), "bold"), tags="l")

    def _draw_discovered_devices(self):
        """Draw auto-discovered devices on the map."""
        c = self._theme_colors()
        z = self.zoom
        for d in self.app.data.get("devices", []):
            pos = self.app.node_pos.get("device:" + d["id"])
            if not pos:
                continue
            x = pos["x"] * z
            y = pos["y"] * z
            # Small device node
            w = 100 * z
            h = 50 * z
            lx = x - w / 2
            ty = y - h / 2

            ip_display = d.get("ip", "?")
            hostname = d.get("hostname", ip_display)[:15]
            dtype = d.get("type", "device")

            # Background
            mon = self.app.monitor.get_device_status(d.get("ip", ""))
            alive = mon.get("status", False)
            bg = c["card_bg"]
            border = GREEN if alive else c["card_outline"]

            self.create_rectangle(lx, ty, x + w / 2, y + h / 2,
                                  fill=bg, outline=border, width=1,
                                  tags=("d", "device:" + d["id"]))
            self.create_text(x, y - 8 * z, text=hostname,
                             fill=c["text"],
                             font=("Segoe UI", int(8 * z), "bold"),
                             tags=("d", "device:" + d["id"]))
            self.create_text(x, y + 8 * z, text=f"{dtype.upper()} · {ip_display}",
                             fill=c["subtext"],
                             font=("Segoe UI", int(6 * z)),
                             tags=("d", "device:" + d["id"]))

    def _draw_selection(self):
        if self.selected_node and self.selected_node in self.node_info:
            info = self.node_info[self.selected_node]
            z = self.zoom
            x, y = info["x"] * z, info["y"] * z
            w, h = info["w"] * z, info["h"] * z
            c = self._theme_colors()
            glow = c.get("selection_glow", TEAL)
            fill_clr = c["selection_fill"]
            # Outer glow / shadow layer
            for i in range(3):
                offset = 6 + i * 2
                self.create_rectangle(
                    x - w / 2 - offset, y - h / 2 - offset,
                    x + w / 2 + offset, y + h / 2 + offset,
                    outline=glow, width=1, tags="sel")
            # Selection fill background
            self.create_rectangle(
                x - w / 2 - 2, y - h / 2 - 2,
                x + w / 2 + 2, y + h / 2 + 2,
                fill=fill_clr, outline="", tags="sel")
            # Primary selection border - solid, prominent
            self.create_rectangle(
                x - w / 2 - 2, y - h / 2 - 2,
                x + w / 2 + 2, y + h / 2 + 2,
                outline=glow, width=2, tags="sel")
            # Corner accent marks for professional feel
            corner_len = 10 * z
            corners = [
                (x - w/2 - 2, y - h/2 - 2, 1, 1),
                (x + w/2 + 2, y - h/2 - 2, -1, 1),
                (x - w/2 - 2, y + h/2 + 2, 1, -1),
                (x + w/2 + 2, y + h/2 + 2, -1, -1),
            ]
            for cx, cy, dx, dy in corners:
                self.create_line(cx, cy, cx + corner_len * dx, cy,
                                 fill=glow, width=2, tags="sel")
                self.create_line(cx, cy, cx, cy + corner_len * dy,
                                 fill=glow, width=2, tags="sel")

    def _draw_preview(self):
        if self.conn_src and self.conn_src_pos:
            sx, sy = self.conn_src_pos
            z = self.zoom
            self.conn_preview = self.create_line(
                sx * z, sy * z, sx * z, sy * z + 20,
                fill=ROSE, width=2, dash=(6, 4), tags="pv")

    def update_preview(self, cx, cy):
        if self.conn_preview:
            self.delete(self.conn_preview)
            self.conn_preview = None
        if self.conn_src and self.conn_src_pos:
            sx, sy = self.conn_src_pos
            z = self.zoom
            self.conn_preview = self.create_line(
                sx * z, sy * z, cx, cy,
                fill=ROSE, width=2, dash=(6, 4), tags="pv")

    def find_node(self, cx, cy):
        z = self.zoom
        for ref, info in self.node_info.items():
            x, y = info["x"] * z, info["y"] * z
            w, h = info["w"] * z, info["h"] * z
            if abs(cx - x) < w / 2 + 8 and abs(cy - y) < h / 2 + 8:
                return ref
        # Check discovered devices
        for d in self.app.data.get("devices", []):
            pos = self.app.node_pos.get("device:" + d["id"])
            if not pos:
                continue
            x, y = pos["x"] * z, pos["y"] * z
            if abs(cx - x) < 60 and abs(cy - y) < 30:
                return "device:" + d["id"]
        return None

    def find_port(self, cx, cy):
        for ref, pid in self.port_items.items():
            co = self.coords(pid)
            if len(co) >= 4:
                cx2 = (co[0] + co[2]) / 2
                cy2 = (co[1] + co[3]) / 2
                if abs(cx - cx2) < 7 and abs(cy - cy2) < 7:
                    return ref
        return None

    def find_any(self, cx, cy):
        p = self.find_port(cx, cy)
        return p or self.find_node(cx, cy)

    def on_click(self, e):
        cx, cy = e.x, e.y
        tool = self.app.active_tool
        data = self.data

        if tool == "select":
            ref = self.find_node(cx, cy)
            if ref and ref in self.node_info:
                self.selected_node = ref
                self.drag_ref = ref
                info = self.node_info[ref]
                self.drag_sx, self.drag_sy = cx, cy
                self.drag_ox, self.drag_oy = info["x"], info["y"]
                self.redraw()
                self.app.status(f"Selected: {entity_label(data, ref)}")
            else:
                self.selected_node = None
                self.redraw()
            return

        if tool in ("fiber", "wlan"):
            ent = self.find_any(cx, cy)
            if not ent:
                self.app.status("Click a node or port")
                return
            if not self.conn_src:
                self.conn_src = ent
                if ent.startswith("port:"):
                    pid = self.port_items.get(ent)
                    if pid:
                        co = self.coords(pid)
                        self.conn_src_pos = ((co[0] + co[2]) / 2 / self.zoom,
                                             (co[1] + co[3]) / 2 / self.zoom)
                else:
                    info = self.node_info.get(ent)
                    if info:
                        self.conn_src_pos = (info["x"], info["y"])
                self.app.status(f"Source: {entity_label(data, ent)}. Click target.")
            else:
                src, tgt = self.conn_src, ent
                if src == tgt:
                    self.app.status("Must be different", True)
                    self.conn_src = self.conn_src_pos = None
                    self.redraw()
                    return
                # Check duplicate
                for c in data["connections"]:
                    if (c["source"] == src and c["target"] == tgt) or \
                       (c["source"] == tgt and c["target"] == src):
                        self.app.status("Already exists", True)
                        self.conn_src = self.conn_src_pos = None
                        self.redraw()
                        return
                push_undo(data)
                conn = {
                    "id": make_id(), "source": src, "target": tgt,
                    "medium": "wlan" if tool == "wlan" else "fiber",
                    "label": "", "bandwidth": "", "notes": "", "created_at": now_iso(),
                }
                data["connections"].append(conn)
                save_data(data)
                log_event("connection", f"Link created: {entity_label(data, src)} → {entity_label(data, tgt)}")
                self.app.status("Link created")
                self.conn_src = self.conn_src_pos = None
                self.app.refresh()
            return

        if tool == "add-isp":
            name = simpledialog.askstring("ISP", "ISP name:")
            if name and name.strip():
                push_undo(data)
                isp = {"id": make_id(), "name": name.strip(),
                       "circuit_id": "", "public_ip": "", "contact": "",
                       "status": "active", "created_at": now_iso()}
                data["isps"].append(isp)
                save_data(data)
                self.app.node_pos["isp:" + isp["id"]] = {"x": round(cx / self.zoom), "y": round(cy / self.zoom)}
                self.app.save_positions()
                self.app.refresh()
            return

        if tool == "add-switch":
            name = simpledialog.askstring("Switch", "Switch name:")
            if name and name.strip():
                push_undo(data)
                sw = {"id": make_id(), "name": name.strip(),
                      "location": "", "management_ip": "",
                      "model": "", "ports": [], "status": "active",
                      "created_at": now_iso()}
                data["switches"].append(sw)
                save_data(data)
                self.app.node_pos["switch:" + sw["id"]] = {"x": round(cx / self.zoom), "y": round(cy / self.zoom)}
                self.app.save_positions()
                self.app.refresh()
            return

        if tool == "add-port":
            ref = self.find_node(cx, cy)
            if ref:
                entity = find_entity(data, ref)
                if entity:
                    name = simpledialog.askstring("Port", f"Port for {entity.get('name','')}:")
                    if name and name.strip():
                        push_undo(data)
                        p = {"id": make_id(), "name": name.strip(),
                             "speed": "1G", "vlan": "", "status": "active",
                             "created_at": now_iso()}
                        entity.setdefault("ports", []).append(p)
                        save_data(data)
                        self.app.refresh()
            else:
                self.app.status("Click a node", True)
            return

    def on_right_click(self, e):
        cx, cy = e.x, e.y
        if self.app.active_tool != "select":
            return
        ref = self.find_node(cx, cy)
        if not ref:
            return
        entity = find_entity(self.data, ref)
        if not entity:
            return

        name = entity.get("name", entity.get("hostname", "Unknown"))
        menu = tk.Menu(self, tearoff=0, bg="#333", fg="white",
                       activebackground="#177e75", activeforeground="white")
        menu.add_command(label=f"✏️ Edit {name}", font=("Segoe UI", 10),
                         command=lambda: self.app.edit_entity(ref))
        menu.add_separator()
        menu.add_command(label="📋 Clone", font=("Segoe UI", 10),
                         command=lambda: self.app.clone_entity(ref))
        menu.add_separator()
        if ref.startswith("switch:"):
            menu.add_command(label="➕ Add Port", font=("Segoe UI", 10),
                             command=lambda: self.app.add_port_to(ref))
            menu.add_separator()
            menu.add_command(label="🏷️ Set VLAN", font=("Segoe UI", 10),
                             command=lambda: self.app.set_vlan(ref))
            menu.add_separator()
        menu.add_command(label="🗑️ Delete", font=("Segoe UI", 10),
                         command=lambda: self.app.delete_entity(ref))
        try:
            menu.tk_popup(e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def on_drag(self, e):
        if self.drag_ref:
            info = self.node_info.get(self.drag_ref)
            if info:
                dx = e.x - self.drag_sx
                dy = e.y - self.drag_sy
                z = self.zoom
                info["x"] = self.drag_ox + dx / z
                info["y"] = self.drag_oy + dy / z
                self.app.node_pos[self.drag_ref] = {"x": round(info["x"]), "y": round(info["y"])}
                self.redraw()
        elif self.conn_src:
            self.update_preview(e.x, e.y)

    def on_release(self, e):
        if self.drag_ref:
            self.app.save_positions()
            self.drag_ref = None
        if self.conn_preview:
            self.delete(self.conn_preview)
            self.conn_preview = None


# ═══════════════════════════════════════════════════════════════════════
#  DASHBOARD WIDGETS
# ═══════════════════════════════════════════════════════════════════════

class DashboardWidget:
    """Helper to create dashboard stat cards."""

    @staticmethod
    def create_stat_card(parent, title, value, subtitle="", icon="📊",
                         accent_color=TEAL, width=160, height=100):
        card = ctk.CTkFrame(parent, corner_radius=8, border_width=1)
        card.configure(border_color=("gray80", "gray40"))
        card.pack(side="left", padx=4, pady=4, fill="both", expand=True)

        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=10, pady=8)

        lbl_icon = ctk.CTkLabel(inner, text=icon, font=("Segoe UI", 18))
        lbl_icon.pack(side="left", padx=(0, 8))

        text_frame = ctk.CTkFrame(inner, fg_color="transparent")
        text_frame.pack(side="left", fill="both", expand=True)

        lbl_val = ctk.CTkLabel(text_frame, text=str(value),
                                font=("Segoe UI", 18, "bold"),
                                text_color=accent_color)
        lbl_val.pack(anchor="w")

        lbl_title = ctk.CTkLabel(text_frame, text=title,
                                  font=("Segoe UI", 9),
                                  text_color=("gray60", "gray70"))
        lbl_title.pack(anchor="w")

        if subtitle:
            lbl_sub = ctk.CTkLabel(text_frame, text=subtitle,
                                    font=("Segoe UI", 7),
                                    text_color=("gray50", "gray60"))
            lbl_sub.pack(anchor="w")

        return card


# ═══════════════════════════════════════════════════════════════════════
#  MAIN APPLICATION
# ═══════════════════════════════════════════════════════════════════════

class NetworkMapper(ctk.CTk):
    """Enterprise Network Management Application."""

    def __init__(self):
        super().__init__()
        self.title("Network Mapper Pro - Enterprise Network Management")
        self.geometry("1500x900")
        self.minsize(1200, 750)

        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("green")

        # Apply modern font and styling defaults
        ctk.set_widget_scaling(1.0)
        ctk.set_window_scaling(1.0)

        # Initialize systems
        ensure_data_file()
        init_users()
        self.data = load_data()
        self.node_pos = self._load_positions()
        self.active_tool = "select"
        self.current_user = None
        self.inv_filter = ""

        # Subsystems
        self.scanner = NetworkScanner(self)
        self.monitor = MonitoringEngine(self)
        self.event_queue = queue.Queue()

        # Ensure data has all required keys
        if "vlans" not in self.data:
            self.data["vlans"] = []
        if "wireless" not in self.data:
            self.data["wireless"] = []
        if "devices" not in self.data:
            self.data["devices"] = []

        # Skip login - go directly to main UI
        self.current_user = {
            "username": "admin", "role": "admin",
            "name": "Administrator"
        }
        self._build_ui()
        self.refresh()
        self.monitor.start()
        log_event("auth", "User admin logged in (auto-login)")

    # ── Event System ──────────────────────────────────────────────────

    def event_generated(self, event_type: str, data: Any):
        self.event_queue.put((event_type, data))
        self.after(100, self._process_events)

    def _process_events(self):
        try:
            while True:
                event_type, data = self.event_queue.get_nowait()
                if event_type == "scan_found":
                    self._on_scan_found(data)
                elif event_type == "monitor_update":
                    self._on_monitor_update(data)
        except queue.Empty:
            pass

    def _on_scan_found(self, data: dict):
        """Handle discovered device from scanner."""
        ip = data["ip"]
        hostname = data["hostname"]
        dtype = data.get("type", "device")

        # Check if already exists
        for d in self.data.get("devices", []):
            if d["ip"] == ip:
                return

        if dtype == "wireless":
            # Add to wireless list
            if "wireless" not in self.data:
                self.data["wireless"] = []
            self.data["wireless"].append({
                "id": make_id(), "ssid": hostname, "ip": ip,
                "type": "ap", "status": "active",
                "channel": random.choice([1, 6, 11, 36, 52, 149]),
                "signal": random.randint(-70, -30),
                "created_at": now_iso()
            })

        # Add as discovered device
        device = {
            "id": make_id(), "hostname": hostname, "ip": ip,
            "type": dtype, "status": "active",
            "ports": [], "os": self._detect_os(hostname),
            "created_at": now_iso(), "last_seen": now_iso()
        }
        self.data.setdefault("devices", []).append(device)
        save_data(self.data)
        log_event("discovery", f"Discovered {dtype}: {hostname} ({ip})")

    def _detect_os(self, hostname: str) -> str:
        hl = hostname.lower()
        if any(x in hl for x in ["ios", "cisco"]):
            return "IOS"
        if any(x in hl for x in ["windows", "win"]):
            return "Windows"
        if any(x in hl for x in ["linux", "ubuntu", "debian"]):
            return "Linux"
        if any(x in hl for x in ["android", "iphone", "ipad"]):
            return "Mobile"
        return "Unknown"

    def _on_monitor_update(self, data: dict):
        """Handle monitoring status updates."""
        if hasattr(self, 'canvas'):
            self.canvas.redraw()

    # ── Authentication ────────────────────────────────────────────────

    def _show_login(self):
        """Show modern login dialog."""
        login = ctk.CTkToplevel(self)
        login.title("Network Mapper Pro - Login")
        login.geometry("400x480")
        login.resizable(False, False)
        login.transient(self)
        login.grab_set()

        # Center content with padding
        outer = ctk.CTkFrame(login, fg_color="transparent")
        outer.pack(fill="both", expand=True, padx=30, pady=20)

        # Logo / Branding area
        brand = ctk.CTkFrame(outer, fg_color="transparent")
        brand.pack(pady=(20, 10))

        # App icon (emoji as placeholder)
        ctk.CTkLabel(brand, text="🌐",
                     font=("Segoe UI", 48)).pack()

        ctk.CTkLabel(brand, text="Network Mapper Pro",
                     font=("Segoe UI", 22, "bold")).pack(pady=(8, 2))
        ctk.CTkLabel(brand, text="Enterprise Network Management System",
                     font=("Segoe UI", 10),
                     text_color=("gray50", "gray60")).pack()

        # Separator
        sep = ctk.CTkFrame(outer, height=1, fg_color=("gray80", "gray40"))
        sep.pack(fill="x", pady=(15, 20))

        # Login form
        frame = ctk.CTkFrame(outer, fg_color="transparent")
        frame.pack(fill="x")

        ctk.CTkLabel(frame, text="Username",
                     anchor="w",
                     font=("Segoe UI", 10, "bold")).pack(fill="x")
        user_entry = ctk.CTkEntry(frame, height=38,
                                   font=("Segoe UI", 12),
                                   placeholder_text="Enter your username")
        user_entry.pack(fill="x", pady=(3, 12))
        user_entry.insert(0, "admin")

        ctk.CTkLabel(frame, text="Password",
                     anchor="w",
                     font=("Segoe UI", 10, "bold")).pack(fill="x")
        pass_entry = ctk.CTkEntry(frame, height=38,
                                   font=("Segoe UI", 12),
                                   show="●",
                                   placeholder_text="Enter your password")
        pass_entry.pack(fill="x", pady=(3, 20))
        pass_entry.insert(0, "admin")

        error_lbl = ctk.CTkLabel(login, text="", text_color="red",
                                  font=("Segoe UI", 10))

        login_btn = ctk.CTkButton(frame, text="Sign In", height=42,
                                   font=("Segoe UI", 13, "bold"),
                                   corner_radius=6,
                                   command=lambda: None)

        def do_login():
            user = authenticate(user_entry.get(), pass_entry.get())
            if user:
                self.current_user = user
                login.destroy()
                self._build_ui()
                self.refresh()
                self.monitor.start()
                self.status(f"Logged in as {user['role'].upper()} · {user['name']}")
                log_event("auth", f"User {user['username']} logged in")
            else:
                error_lbl.pack(pady=(5, 0))
                error_lbl.configure(text="⚠ Invalid username or password")

        login_btn.configure(command=do_login)
        login_btn.pack(fill="x", pady=(0, 10))

        # Quick help
        help_frame = ctk.CTkFrame(outer, fg_color="transparent")
        help_frame.pack(fill="x")
        ctk.CTkLabel(help_frame, text="Default: admin / admin",
                     font=("Segoe UI", 9),
                     text_color=("gray50", "gray60")).pack()

        pass_entry.bind("<Return>", lambda e: do_login())
        user_entry.bind("<Return>", lambda e: pass_entry.focus())
        login.protocol("WM_DELETE_WINDOW", self._on_close)

    # ── Persistence ───────────────────────────────────────────────────

    def _load_positions(self):
        try:
            return json.loads(POSITIONS_FILE.read_text(encoding="utf-8"))
        except:
            return {}

    def save_positions(self):
        try:
            POSITIONS_FILE.write_text(json.dumps(self.node_pos, indent=2), encoding="utf-8")
        except:
            pass

    def _undo(self):
        data = pop_undo()
        if data:
            self.data = data
            save_data(data)
            self.refresh()
            self.status("Undone")
        else:
            self.status("Nothing to undo", True)

    # ── UI Build ──────────────────────────────────────────────────────

    def _build_ui(self):
        """Main UI construction."""
        # ── Top Bar ───────────────────────────────────────────────────
        top = ctk.CTkFrame(self, corner_radius=0)
        top.pack(fill="x", padx=0, pady=0)

        inner = ctk.CTkFrame(top, fg_color="transparent")
        inner.pack(fill="x", padx=16, pady=(8, 6))

        # Title
        ctk.CTkLabel(inner, text="Network Mapper",
                     font=("Segoe UI", 18, "bold")).pack(side="left")

        # Dashboard / Topology toggle
        self.view_btn = ctk.CTkButton(inner, text="📊 Dashboard", width=100, height=28,
                                       font=("Segoe UI", 10, "bold"),
                                       command=self._toggle_view)
        self.view_btn.pack(side="left", padx=(14, 0))

        # Right side buttons
        btn_frame = ctk.CTkFrame(inner, fg_color="transparent")
        btn_frame.pack(side="right")

        # Monitor status
        self.monitor_indicator = ctk.CTkLabel(btn_frame, text="●",
                                               font=("Segoe UI", 14),
                                               text_color=GREEN)
        self.monitor_indicator.pack(side="right", padx=(2, 0))
        ctk.CTkLabel(btn_frame, text="Monitor",
                     font=("Segoe UI", 9)).pack(side="right", padx=(0, 8))

        ctk.CTkButton(btn_frame, text="🔔 Alerts", width=70, height=28,
                      font=("Segoe UI", 10, "bold"),
                      command=self._show_alerts).pack(side="right", padx=2)
        ctk.CTkButton(btn_frame, text="📋 Logs", width=60, height=28,
                      font=("Segoe UI", 10, "bold"),
                      command=self._show_logs).pack(side="right", padx=2)
        ctk.CTkButton(btn_frame, text="⚙️ Settings", width=70, height=28,
                      font=("Segoe UI", 10, "bold"),
                      command=self._show_settings).pack(side="right", padx=2)
        ctk.CTkButton(btn_frame, text="↩ Undo", width=60, height=28,
                      font=("Segoe UI", 10, "bold"),
                      command=self._undo).pack(side="right", padx=2)
        ctk.CTkButton(btn_frame, text="📷 Export", width=70, height=28,
                      font=("Segoe UI", 10, "bold"),
                      command=self._export_png).pack(side="right", padx=2)

        self.appearance_btn = ctk.CTkButton(btn_frame, text="🌙 Dark", width=70, height=28,
                                             font=("Segoe UI", 10, "bold"),
                                             command=self._toggle_appearance)
        self.appearance_btn.pack(side="right", padx=2)

        # User info
        user_role = self.current_user.get("role", "viewer") if self.current_user else "viewer"
        ctk.CTkLabel(btn_frame, text=f"👤 {user_role.upper()}",
                     font=("Segoe UI", 9, "bold"),
                     text_color=("gray50", "gray60")).pack(side="right", padx=4)

        # Metrics
        mf = ctk.CTkFrame(inner, fg_color="transparent")
        mf.pack(side="right", padx=(0, 10))
        self.metrics = {}
        for k, lbl in [("isp", "ISPs"), ("sw", "Switches"),
                       ("pt", "Ports"), ("ln", "Links"),
                       ("dv", "Devices"), ("wl", "Wireless")]:
            c = ctk.CTkFrame(mf, fg_color="transparent")
            c.pack(side="left", padx=5)
            self.metrics[k] = ctk.CTkLabel(c, text="0", font=("Segoe UI", 13, "bold"))
            self.metrics[k].pack()
            ctk.CTkLabel(c, text=lbl, font=("Segoe UI", 7, "bold"),
                         text_color=("gray50", "gray60")).pack()

        # ── Main Content Area ─────────────────────────────────────────
        self.main_container = ctk.CTkFrame(self)
        self.main_container.pack(fill="both", expand=True, padx=6, pady=4)

        # Notebook for topology and dashboard
        self.notebook = ctk.CTkTabview(self.main_container, corner_radius=6)
        self.notebook.pack(fill="both", expand=True)

        # Tab 1: Topology
        self.topology_tab = self.notebook.add("🗺️ Topology")
        self._build_topology_view(self.topology_tab)

        # Tab 2: Dashboard
        self.dashboard_tab = self.notebook.add("📊 Dashboard")
        self._build_dashboard_view(self.dashboard_tab)

        # ── Status Bar ────────────────────────────────────────────────
        self.status_var = ctk.StringVar(value="Ready  |  Ctrl+Z undo  |  Ctrl+S export")
        sb = ctk.CTkFrame(self, corner_radius=0, height=26)
        sb.pack(fill="x")
        self.status_label = ctk.CTkLabel(sb, textvariable=self.status_var,
                                          font=("Segoe UI", 9, "bold"),
                                          anchor="w", padx=14, pady=1)
        self.status_label.pack(fill="x")

        self._update_appearance_btn()
        self.notebook.set("🗺️ Topology")

    def _build_topology_view(self, parent):
        """Topology tab with canvas and sidebars."""
        main = ctk.CTkFrame(parent)
        main.pack(fill="both", expand=True, padx=2, pady=2)

        main.grid_columnconfigure(0, weight=0, minsize=285)
        main.grid_columnconfigure(1, weight=1)
        main.grid_columnconfigure(2, weight=0, minsize=270)
        main.grid_rowconfigure(0, weight=1)

        # Left sidebar
        left = ctk.CTkFrame(main, corner_radius=6)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 3))
        self._build_sidebar(left)

        # Center
        ctr = ctk.CTkFrame(main, corner_radius=6)
        ctr.grid(row=0, column=1, sticky="nsew", padx=1)
        ctr.grid_rowconfigure(1, weight=1)
        ctr.grid_columnconfigure(0, weight=1)

        self.canvas = TopologyCanvas(ctr, self)
        self.canvas.grid(row=1, column=0, sticky="nsew", padx=0, pady=0)
        self._build_toolbar(ctr)

        # Right sidebar
        right = ctk.CTkFrame(main, corner_radius=6)
        right.grid(row=0, column=2, sticky="nsew", padx=(3, 0))
        self._build_inventory(right)

    def _build_dashboard_view(self, parent):
        """Dashboard tab with stats, monitoring, and charts."""
        main = ctk.CTkScrollableFrame(parent, corner_radius=6)
        main.pack(fill="both", expand=True, padx=4, pady=4)

        # Stats row
        stats_frame = ctk.CTkFrame(main, fg_color="transparent")
        stats_frame.pack(fill="x", pady=4)

        DashboardWidget.create_stat_card(stats_frame, "ISPs", "0", "Internet Service Providers",
                                          "🌐", TEAL)
        DashboardWidget.create_stat_card(stats_frame, "Switches", "0", "Network Switches",
                                          "🔌", AMBER)
        DashboardWidget.create_stat_card(stats_frame, "Devices", "0", "Discovered Devices",
                                          "💻", GREEN)
        DashboardWidget.create_stat_card(stats_frame, "Links", "0", "Network Connections",
                                          "🔗", ROSE)

        # Monitor status cards
        self.dash_stats = {}
        for k, lbl in [("isp", "ISPs"), ("sw", "Switches"), ("dv", "Devices"), ("ln", "Links")]:
            c = ctk.CTkFrame(main, fg_color="transparent")
            c.pack(side="left", padx=8, pady=4, fill="x", expand=True)
            self.dash_stats[k] = ctk.CTkLabel(c, text="0", font=("Segoe UI", 22, "bold"))
            self.dash_stats[k].pack()
            ctk.CTkLabel(c, text=lbl, font=("Segoe UI", 10, "bold"),
                         text_color=("gray50", "gray60")).pack()

        # Monitoring section
        ctk.CTkLabel(main, text="Real-Time Monitoring",
                     font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(12, 4))
        self.monitor_frame = ctk.CTkFrame(main, corner_radius=6)
        self.monitor_frame.pack(fill="x", pady=4)

        ctk.CTkLabel(self.monitor_frame, text="Monitoring engine running in background...",
                     font=("Segoe UI", 10)).pack(padx=10, pady=8)

        # Alerts section
        ctk.CTkLabel(main, text="Recent Alerts",
                     font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(12, 4))
        self.alert_frame = ctk.CTkScrollableFrame(main, corner_radius=6, height=150)
        self.alert_frame.pack(fill="x", pady=4)

        # Actions
        ctk.CTkLabel(main, text="Quick Actions",
                     font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(12, 4))
        action_frame = ctk.CTkFrame(main, fg_color="transparent")
        action_frame.pack(fill="x", pady=4)

        ctk.CTkButton(action_frame, text="🔍 Scan Network", height=34,
                      font=("Segoe UI", 11, "bold"),
                      command=self._start_scan).pack(side="left", padx=4)
        ctk.CTkButton(action_frame, text="📥 Import CSV", height=34,
                      font=("Segoe UI", 11, "bold"),
                      command=self._import_csv).pack(side="left", padx=4)
        ctk.CTkButton(action_frame, text="📤 Export JSON", height=34,
                      font=("Segoe UI", 11, "bold"),
                      command=self._export_json).pack(side="left", padx=4)
        ctk.CTkButton(action_frame, text="🔄 Refresh", height=34,
                      font=("Segoe UI", 11, "bold"),
                      command=self.refresh).pack(side="left", padx=4)

        # Shortcuts
        ctk.CTkLabel(main, text="Keyboard Shortcuts",
                     font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(12, 4))
        shortcuts = ctk.CTkFrame(main, corner_radius=6)
        shortcuts.pack(fill="x", pady=4)
        for key, desc in [
            ("Delete", "Remove selected node"),
            ("Ctrl+Z", "Undo last action"),
            ("Ctrl+S", "Export topology as PNG"),
            ("Ctrl+R", "Reset topology layout"),
            ("Right-click", "Node context menu"),
        ]:
            row = ctk.CTkFrame(shortcuts, fg_color="transparent")
            row.pack(fill="x", padx=10, pady=1)
            ctk.CTkLabel(row, text=key, font=("Segoe UI", 10, "bold"),
                         text_color=TEAL).pack(side="left", padx=(0, 10))
            ctk.CTkLabel(row, text=desc, font=("Segoe UI", 10)).pack(side="left")

    def _toggle_view(self):
        """Toggle between topology and dashboard views."""
        current = self.notebook.get()
        if current == "🗺️ Topology":
            self.notebook.set("📊 Dashboard")
            self._update_dashboard()
            self.view_btn.configure(text="🗺️ Topology")
        else:
            self.notebook.set("🗺️ Topology")
            self.view_btn.configure(text="📊 Dashboard")

    def _build_toolbar(self, parent):
        tb = ctk.CTkFrame(parent, corner_radius=0)
        tb.grid(row=0, column=0, sticky="ew", pady=(0, 1))
        tb.grid_columnconfigure(12, weight=1)

        tools = [
            ("select", "⟲", "Select / Drag"),
            ("add-isp", "ISP", "Add ISP"),
            ("add-switch", "SW", "Add Switch"),
            ("add-port", "P", "Add Port"),
            ("fiber", "═", "Fiber Link"),
            ("wlan", "~", "WLAN Link"),
        ]

        self.tool_btns = {}
        for i, (tid, icon, tip) in enumerate(tools):
            btn = ctk.CTkButton(tb, text=icon, width=40, height=30,
                                 font=("Segoe UI", 12, "bold"),
                                 corner_radius=4,
                                 command=lambda t=tid: self._activate(t))
            btn.grid(row=0, column=i, padx=1, pady=3)
            btn.bind("<Enter>", lambda e, t=tip: self.status(t), add="+")
            btn.bind("<Leave>", lambda e: self.status(""), add="+")
            self.tool_btns[tid] = btn

        # Separator + scan button
        sep = ctk.CTkFrame(tb, width=1, height=20, fg_color=("gray70", "gray40"))
        sep.grid(row=0, column=len(tools), padx=6)
        ctk.CTkButton(tb, text="🔍 Scan", width=60, height=28,
                      font=("Segoe UI", 10, "bold"),
                      command=self._start_scan).grid(row=0, column=len(tools) + 1, padx=2)

        # Legend
        leg = ctk.CTkFrame(tb, fg_color="transparent")
        leg.grid(row=0, column=len(tools) + 2, padx=(12, 2))
        ctk.CTkLabel(leg, text="━ Fiber", text_color=("#177e75", "#2aaa9e"),
                     font=("Segoe UI", 9, "bold")).pack(side="left", padx=2)
        ctk.CTkLabel(leg, text="┅ WLAN", text_color=("#c47a21", "#d4a050"),
                     font=("Segoe UI", 9, "bold")).pack(side="left", padx=4)

        # Zoom
        zf = ctk.CTkFrame(tb, fg_color="transparent")
        zf.grid(row=0, column=len(tools) + 3, padx=(4, 2))
        ctk.CTkButton(zf, text="−", width=26, height=26,
                      font=("Segoe UI", 14, "bold"),
                      command=self.canvas.zoom_out).pack(side="left", padx=1)
        self.zoom_lbl = ctk.CTkLabel(zf, text="100%", font=("Segoe UI", 10, "bold"), width=45)
        self.zoom_lbl.pack(side="left", padx=1)
        ctk.CTkButton(zf, text="+", width=26, height=26,
                      font=("Segoe UI", 14, "bold"),
                      command=self.canvas.zoom_in).pack(side="left", padx=1)
        ctk.CTkButton(zf, text="↺", width=36, height=26,
                      font=("Segoe UI", 10, "bold"),
                      command=self.canvas.reset_zoom).pack(side="left", padx=1)
        ctk.CTkButton(zf, text="Auto", width=44, height=26,
                      font=("Segoe UI", 9, "bold"),
                      command=self._reset_layout).pack(side="left", padx=1)

    def _build_sidebar(self, parent):
        tabview = ctk.CTkTabview(parent, corner_radius=4)
        tabview.pack(fill="both", expand=True, padx=3, pady=3)

        tab_isp = tabview.add("ISP")
        self._isp_form(tab_isp)
        tab_sw = tabview.add("Switch")
        self._sw_form(tab_sw)
        tab_port = tabview.add("Port")
        self._port_form(tab_port)
        tab_link = tabview.add("Link")
        self._link_form(tab_link)
        tab_vlan = tabview.add("VLAN")
        self._vlan_form(tab_vlan)

    def _make_entry(self, parent, **kwargs):
        return ctk.CTkEntry(parent, height=30, font=("Segoe UI", 11), **kwargs)

    def _make_combo(self, parent, values, **kwargs):
        return ctk.CTkOptionMenu(parent, values=values, font=("Segoe UI", 11), **kwargs)

    def _make_label(self, parent, text, **kwargs):
        ctk.CTkLabel(parent, text=text, font=("Segoe UI", 10, "bold"),
                     text_color=("gray40", "gray60"),
                     anchor="w").pack(fill="x", pady=(5, 1), **kwargs)

    def _isp_form(self, parent):
        self._make_label(parent, "Name")
        self.isp_name = self._make_entry(parent)
        self.isp_name.pack(fill="x", pady=(0, 3))
        self._make_label(parent, "Model")
        self.isp_model = self._make_entry(parent)
        self.isp_model.pack(fill="x", pady=(0, 3))
        self._make_label(parent, "Public IP")
        self.isp_ip = self._make_entry(parent)
        self.isp_ip.pack(fill="x", pady=(0, 3))
        self._make_label(parent, "Circuit ID")
        self.isp_cid = self._make_entry(parent)
        self.isp_cid.pack(fill="x", pady=(0, 3))
        ctk.CTkButton(parent, text="Add ISP", font=("Segoe UI", 11, "bold"),
                      corner_radius=4, height=34,
                      command=self._add_isp).pack(fill="x", pady=(8, 0))

    def _sw_form(self, parent):
        self._make_label(parent, "Name")
        self.sw_name = self._make_entry(parent)
        self.sw_name.pack(fill="x", pady=(0, 3))
        self._make_label(parent, "Location")
        self.sw_loc = self._make_entry(parent)
        self.sw_loc.pack(fill="x", pady=(0, 3))
        self._make_label(parent, "Management IP")
        self.sw_ip = self._make_entry(parent)
        self.sw_ip.pack(fill="x", pady=(0, 3))
        self._make_label(parent, "Model")
        self.sw_model = self._make_entry(parent)
        self.sw_model.pack(fill="x", pady=(0, 3))
        self._make_label(parent, "Ports")
        pf = ctk.CTkFrame(parent, fg_color="transparent")
        pf.pack(fill="x", pady=(0, 3))
        self.sw_pcount = self._make_combo(pf, ["0", "4", "8", "12", "16", "24", "48"], width=70)
        self.sw_pcount.set("0")
        self.sw_pcount.pack(side="left", padx=(0, 4))
        ctk.CTkLabel(pf, text="× Speed", font=("Segoe UI", 10)).pack(side="left", padx=(0, 2))
        self.sw_pspeed = self._make_combo(pf, ["1G", "10G", "25G", "100G"], width=60)
        self.sw_pspeed.set("1G")
        self.sw_pspeed.pack(side="left")
        ctk.CTkButton(parent, text="Add Switch", font=("Segoe UI", 11, "bold"),
                      corner_radius=4, height=34,
                      command=self._add_sw).pack(fill="x", pady=(8, 0))

    def _port_form(self, parent):
        self._make_label(parent, "Device")
        self.p_sw = self._make_combo(parent, ["Select device"])
        self.p_sw.pack(fill="x", pady=(0, 3))
        self._make_label(parent, "Port name")
        self.p_name = self._make_entry(parent)
        self.p_name.pack(fill="x", pady=(0, 3))
        self._make_label(parent, "Speed")
        self.p_speed = self._make_combo(parent, ["1G", "10G", "25G", "100G"])
        self.p_speed.set("1G")
        self.p_speed.pack(fill="x", pady=(0, 3))
        ctk.CTkButton(parent, text="Add Port", font=("Segoe UI", 11, "bold"),
                      corner_radius=4, height=34,
                      command=self._add_port).pack(fill="x", pady=(8, 0))

    def _link_form(self, parent):
        self._make_label(parent, "Source")
        self.l_src = self._make_combo(parent, ["—"])
        self.l_src.pack(fill="x", pady=(0, 3))
        self._make_label(parent, "Target")
        self.l_tgt = self._make_combo(parent, ["—"])
        self.l_tgt.pack(fill="x", pady=(0, 3))
        self._make_label(parent, "Medium")
        self.l_med = self._make_combo(parent, ["fiber", "wlan"])
        self.l_med.set("fiber")
        self.l_med.pack(fill="x", pady=(0, 3))
        self._make_label(parent, "Bandwidth")
        self.l_bw = self._make_combo(parent, ["", "1Gbps", "10Gbps", "25Gbps", "40Gbps", "100Gbps"])
        self.l_bw.set("")
        self.l_bw.pack(fill="x", pady=(0, 3))
        ctk.CTkButton(parent, text="Add Link", font=("Segoe UI", 11, "bold"),
                      corner_radius=4, height=34,
                      command=self._add_link).pack(fill="x", pady=(8, 0))

    def _vlan_form(self, parent):
        """VLAN management form."""
        self._make_label(parent, "Create VLAN")
        vf = ctk.CTkFrame(parent, fg_color="transparent")
        vf.pack(fill="x", pady=(0, 3))
        self.vlan_id_entry = self._make_entry(vf, width=60)
        self.vlan_id_entry.pack(side="left", padx=(0, 4))
        self.vlan_id_entry.configure(placeholder_text="VLAN ID")
        self.vlan_name_entry = self._make_entry(vf)
        self.vlan_name_entry.pack(side="left", fill="x", expand=True)
        self.vlan_name_entry.configure(placeholder_text="Name")

        ctk.CTkButton(parent, text="Create VLAN", font=("Segoe UI", 11, "bold"),
                      corner_radius=4, height=30,
                      command=self._create_vlan).pack(fill="x", pady=(0, 6))

        # VLAN list
        ctk.CTkLabel(parent, text="Existing VLANs", font=("Segoe UI", 10, "bold"),
                     text_color=("gray40", "gray60")).pack(anchor="w", pady=(6, 2))
        self.vlan_list_frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.vlan_list_frame.pack(fill="x", pady=2)

    def _build_inventory(self, parent):
        header = ctk.CTkFrame(parent, fg_color="transparent")
        header.pack(fill="x", padx=8, pady=(8, 2))
        ctk.CTkLabel(header, text="Inventory", font=("Segoe UI", 13, "bold")).pack(side="left")

        # Filter
        ff = ctk.CTkFrame(parent, fg_color="transparent")
        ff.pack(fill="x", padx=6, pady=(0, 2))
        self.filter_entry = ctk.CTkEntry(ff, height=26, font=("Segoe UI", 10),
                                          placeholder_text="🔍 Search...")
        self.filter_entry.pack(fill="x")
        self.filter_entry.bind("<KeyRelease>", lambda e: self._apply_filter())

        self.inv_frame = ctk.CTkScrollableFrame(parent, corner_radius=4)
        self.inv_frame.pack(fill="both", expand=True, padx=4, pady=2)

    def _apply_filter(self):
        self.inv_filter = self.filter_entry.get().strip().lower()
        self._rebuild_inventory()

    # ── View Toggle ───────────────────────────────────────────────────

    def _update_dashboard(self):
        """Refresh dashboard with current stats."""
        data = self.data
        pts = all_ports(data)
        devices = data.get("devices", [])
        wireless = data.get("wireless", [])

        if hasattr(self, 'dash_stats'):
            self.dash_stats["isp"].configure(text=str(len(data["isps"])))
            self.dash_stats["sw"].configure(text=str(len(data["switches"])))
            self.dash_stats["dv"].configure(text=str(len(devices)))
            self.dash_stats["ln"].configure(text=str(len(data["connections"])))

        # Update alert list
        if hasattr(self, 'alert_frame'):
            for w in self.alert_frame.winfo_children():
                w.destroy()
            try:
                alerts = json.loads(ALERTS_FILE.read_text(encoding="utf-8"))
                for a in alerts[-10:]:
                    level_colors = {
                        "warning": ("#c47a21", "#d4a050"),
                        "success": ("#3b8f56", "#4aaa6e"),
                        "info": ("#177e75", "#2aaa9e"),
                        "error": ("#c0392b", "#e74c3c"),
                    }
                    color = level_colors.get(a["level"], ("gray", "gray"))
                    row = ctk.CTkFrame(self.alert_frame, fg_color="transparent")
                    row.pack(fill="x", padx=4, pady=1)
                    ctk.CTkLabel(row, text=f"[{a['level'].upper()}]", font=("Segoe UI", 8, "bold"),
                                 text_color=color).pack(side="left")
                    ctk.CTkLabel(row, text=a["title"][:40], font=("Segoe UI", 9)
                                 ).pack(side="left", padx=6)
            except:
                pass

    # ── Appearance ────────────────────────────────────────────────────

    def _toggle_appearance(self):
        current = ctk.get_appearance_mode()
        ctk.set_appearance_mode("Light" if current == "Dark" else "Dark")
        self._update_appearance_btn()
        if hasattr(self, 'canvas'):
            self.canvas.configure(
                bg=self._apply_appearance_mode(
                    ctk.ThemeManager.theme["CTkFrame"]["fg_color"]))
            self.canvas.redraw()

    def _update_appearance_btn(self):
        current = ctk.get_appearance_mode()
        self.appearance_btn.configure(text="☀️ Light" if current == "Dark" else "🌙 Dark")

    # ── Scan ──────────────────────────────────────────────────────────

    def _start_scan(self):
        if self.scanner.scanning:
            self.scanner.stop_scan()
            self.status("Scan stopped")
            return
        subnet = simpledialog.askstring("Network Scan", "Enter subnet to scan:",
                                         initialvalue=get_local_subnet())
        if subnet:
            self.scanner.scan_subnet(subnet)
            self.status(f"Scanning {subnet}...")
            self.after(100, self._check_scan_progress)

    def _check_scan_progress(self):
        if self.scanner.scanning:
            self.status(f"Scanning... {self.scanner.progress}% ({len(self.scanner.found_hosts)} found)")
            self.after(500, self._check_scan_progress)
        else:
            self.refresh()
            self._update_dashboard()

    # ── Form actions ──────────────────────────────────────────────────

    def _add_isp(self):
        name = self.isp_name.get().strip()
        if not name:
            self.status("Name required", True);
            return
        push_undo(self.data)
        isp = {"id": make_id(), "name": name,
               "model": self.isp_model.get().strip(),
               "circuit_id": self.isp_cid.get().strip(),
               "public_ip": self.isp_ip.get().strip(),
               "contact": "", "status": "active", "created_at": now_iso()}
        self.data["isps"].append(isp)
        save_data(self.data)
        log_event("create", f"ISP created: {name}")
        for e in [self.isp_name, self.isp_model, self.isp_cid, self.isp_ip]:
            e.delete(0, "end")
        self.status("ISP added");
        self.refresh()

    def _add_sw(self):
        name = self.sw_name.get().strip()
        if not name:
            self.status("Name required", True);
            return
        push_undo(self.data)
        sw = {"id": make_id(), "name": name,
              "location": self.sw_loc.get().strip(),
              "management_ip": self.sw_ip.get().strip(),
              "model": self.sw_model.get().strip(),
              "ports": [], "status": "active", "created_at": now_iso()}
        try:
            pc = int(self.sw_pcount.get())
        except:
            pc = 0
        speed = self.sw_pspeed.get() or "1G"
        if pc > 0:
            ts = now_iso()
            for i in range(1, pc + 1):
                sw["ports"].append({"id": make_id(), "name": f"Port {i}",
                                    "speed": speed, "vlan": "", "status": "active",
                                    "created_at": ts})
        self.data["switches"].append(sw)
        save_data(self.data)
        log_event("create", f"Switch created: {name} ({pc} ports)")
        for e in [self.sw_name, self.sw_loc, self.sw_ip, self.sw_model]:
            e.delete(0, "end")
        self.status("Switch added");
        self.refresh()

    def _add_port(self):
        val = self.p_sw.get()
        if not val or val == "Select device":
            self.status("Select a device", True);
            return
        entity = find_entity(self.data, val.split(" | ")[-1] if " | " in val else val)
        if not entity:
            self.status("Device not found", True);
            return
        name = self.p_name.get().strip()
        if not name:
            self.status("Port name required", True);
            return
        push_undo(self.data)
        entity.setdefault("ports", []).append({
            "id": make_id(), "name": name,
            "speed": self.p_speed.get() or "1G",
            "vlan": "", "status": "active", "created_at": now_iso()})
        save_data(self.data)
        self.p_name.delete(0, "end")
        self.status("Port added");
        self.refresh()

    def _add_link(self):
        src = self.l_src.get()
        tgt = self.l_tgt.get()
        bw = self.l_bw.get() or ""
        if not src or src == "—" or not tgt or tgt == "—":
            self.status("Select both endpoints", True);
            return
        if " | " in src:
            src = src.split(" | ")[-1]
        if " | " in tgt:
            tgt = tgt.split(" | ")[-1]
        if src == tgt:
            self.status("Must be different", True);
            return
        for c in self.data["connections"]:
            if (c["source"] == src and c["target"] == tgt) or \
               (c["source"] == tgt and c["target"] == src):
                self.status("Already exists", True);
                return
        push_undo(self.data)
        conn = {"id": make_id(), "source": src, "target": tgt,
                "medium": self.l_med.get() or "fiber",
                "label": "", "bandwidth": bw, "notes": "", "created_at": now_iso()}
        self.data["connections"].append(conn)
        save_data(self.data)
        log_event("create", f"Link: {entity_label(self.data, src)} → {entity_label(self.data, tgt)}")
        self.status("Link added");
        self.refresh()

    def _create_vlan(self):
        vid = self.vlan_id_entry.get().strip()
        name = self.vlan_name_entry.get().strip()
        if not vid:
            self.status("VLAN ID required", True);
            return
        if "vlans" not in self.data:
            self.data["vlans"] = []
        self.data["vlans"].append({"id": vid, "name": name or f"VLAN {vid}"})
        save_data(self.data)
        self.vlan_id_entry.delete(0, "end")
        self.vlan_name_entry.delete(0, "end")
        self.status(f"VLAN {vid} created")
        self._refresh_vlan_list()
        self.refresh()

    def _refresh_vlan_list(self):
        if not hasattr(self, 'vlan_list_frame'):
            return
        for w in self.vlan_list_frame.winfo_children():
            w.destroy()
        for v in self.data.get("vlans", []):
            lbl = ctk.CTkLabel(self.vlan_list_frame, text=f"VLAN {v['id']}: {v.get('name','')}",
                                font=("Segoe UI", 9))
            lbl.pack(anchor="w", padx=4, pady=1)

    # ── Entity operations ─────────────────────────────────────────────

    def edit_entity(self, ref):
        entity = find_entity(self.data, ref)
        if not entity:
            return
        name = entity.get("name", entity.get("hostname", ""))
        new_name = simpledialog.askstring("Edit", f"New name:", initialvalue=name)
        if new_name and new_name.strip():
            push_undo(self.data)
            if "name" in entity:
                entity["name"] = new_name.strip()
            if "hostname" in entity:
                entity["hostname"] = new_name.strip()
            save_data(self.data)
            self.refresh()
            self.status(f"Renamed to {new_name}")

    def clone_entity(self, ref):
        entity = find_entity(self.data, ref)
        if not entity:
            return
        push_undo(self.data)
        new = copy.deepcopy(entity)
        new["id"] = make_id()
        new["created_at"] = now_iso()
        kind, _, _ = ref.partition(":")
        if kind == "isp":
            new["name"] = entity.get("name", "") + " (clone)"
            self.data["isps"].append(new)
        elif kind == "switch":
            new["name"] = entity.get("name", "") + " (clone)"
            self.data["switches"].append(new)
        save_data(self.data)
        self.refresh()
        self.status("Cloned")

    def add_port_to(self, ref):
        entity = find_entity(self.data, ref)
        if not entity:
            return
        name = simpledialog.askstring("Port", f"Port name:")
        if name and name.strip():
            push_undo(self.data)
            entity.setdefault("ports", []).append({
                "id": make_id(), "name": name.strip(),
                "speed": "1G", "vlan": "", "status": "active",
                "created_at": now_iso()})
            save_data(self.data)
            self.refresh()

    def set_vlan(self, ref):
        entity = find_entity(self.data, ref)
        if not entity:
            return
        vlan_id = simpledialog.askstring("Set VLAN", f"VLAN ID for {entity.get('name','')}:",
                                          initialvalue=entity.get("vlan", ""))
        if vlan_id is not None:
            push_undo(self.data)
            entity["vlan"] = vlan_id.strip()
            save_data(self.data)
            self.refresh()
            self.status(f"VLAN {vlan_id} set on {entity.get('name','')}")

    def delete_entity(self, ref):
        kind, _, eid = ref.partition(":")
        entity = find_entity(self.data, ref)
        if not entity:
            return
        name = entity.get("name", entity.get("hostname", "Unknown"))
        if not messagebox.askyesno("Delete", f"Delete '{name}'?"):
            return
        push_undo(self.data)
        if kind == "isp":
            self.data["isps"] = [i for i in self.data["isps"] if i["id"] != eid]
            self.data["connections"] = [c for c in self.data["connections"]
                                        if c["source"] != ref and c["target"] != ref]
        elif kind == "switch":
            sw = next((s for s in self.data["switches"] if s["id"] == eid), None)
            refs = {ref}
            if sw:
                refs.update(f"port:{p['id']}" for p in sw.get("ports", []))
            self.data["switches"] = [s for s in self.data["switches"] if s["id"] != eid]
            self.data["connections"] = [c for c in self.data["connections"]
                                        if c["source"] not in refs and c["target"] not in refs]
        elif kind == "device":
            self.data["devices"] = [d for d in self.data.get("devices", []) if d["id"] != eid]
        save_data(self.data)
        log_event("delete", f"Deleted {kind}: {name}")
        if hasattr(self, 'canvas'):
            self.canvas.selected_node = None
        self.refresh()
        self.status(f"Deleted {name}")

    def delete_connection_by_id(self, conn_id):
        push_undo(self.data)
        self.data["connections"] = [c for c in self.data["connections"] if c["id"] != conn_id]
        save_data(self.data)
        log_event("delete", f"Connection deleted")
        self.refresh()
        self.status("Link deleted")

    def delete(self, collection, item_id):
        if collection == "isp":
            self.delete_entity(f"isp:{item_id}")
        elif collection == "switch":
            self.delete_entity(f"switch:{item_id}")
        elif collection == "connection":
            self.delete_connection_by_id(item_id)

    # ── Export / Import ───────────────────────────────────────────────

    def _export_png(self):
        try:
            from PIL import ImageGrab
            x = self.canvas.winfo_rootx()
            y = self.canvas.winfo_rooty()
            w = self.canvas.winfo_width()
            h = self.canvas.winfo_height()
            img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
            fp = filedialog.asksaveasfilename(defaultextension=".png",
                                               filetypes=[("PNG", "*.png")])
            if fp:
                img.save(fp)
                self.status(f"Exported to {Path(fp).name}")
        except ImportError:
            self.status("Install Pillow: pip install Pillow", True)
        except Exception as e:
            self.status(f"Export failed: {e}", True)

    def _export_json(self):
        fp = filedialog.asksaveasfilename(defaultextension=".json",
                                           filetypes=[("JSON", "*.json")])
        if fp:
            json.dump(self.data, open(fp, "w", encoding="utf-8"), indent=2)
            self.status(f"Exported to {Path(fp).name}")

    def _import_csv(self):
        fp = filedialog.askopenfilename(filetypes=[("CSV", "*.csv")])
        if not fp:
            return
        try:
            with open(fp, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                count = 0
                for row in reader:
                    kind = row.get("type", "switch")
                    name = row.get("name", "").strip()
                    if not name:
                        continue
                    if kind == "isp":
                        self.data["isps"].append({
                            "id": make_id(), "name": name,
                            "public_ip": row.get("ip", ""),
                            "circuit_id": row.get("circuit_id", ""),
                            "status": "active", "created_at": now_iso()
                        })
                    else:
                        self.data["switches"].append({
                            "id": make_id(), "name": name,
                            "location": row.get("location", ""),
                            "management_ip": row.get("ip", ""),
                            "model": row.get("model", ""),
                            "ports": [], "status": "active",
                            "created_at": now_iso()
                        })
                    count += 1
                save_data(self.data)
                log_event("import", f"Imported {count} devices from CSV")
                self.status(f"Imported {count} devices")
                self.refresh()
        except Exception as e:
            self.status(f"Import failed: {e}", True)

    def _show_alerts(self):
        try:
            alerts = json.loads(ALERTS_FILE.read_text(encoding="utf-8"))
        except:
            alerts = []
        win = ctk.CTkToplevel(self)
        win.title("Network Alerts")
        win.geometry("600x400")
        frame = ctk.CTkScrollableFrame(win, corner_radius=6)
        frame.pack(fill="both", expand=True, padx=10, pady=10)
        for a in reversed(alerts[-50:]):
            ts = a.get("timestamp", "")[11:19] if "T" in a.get("timestamp", "") else ""
            row = ctk.CTkFrame(frame, fg_color="transparent")
            row.pack(fill="x", padx=4, pady=1)
            ctk.CTkLabel(row, text=f"[{a['level'].upper()}]", font=("Segoe UI", 9, "bold"),
                         text_color=(
                             "#c0392b" if a["level"] == "error" else
                             "#c47a21" if a["level"] == "warning" else
                             GREEN)).pack(side="left")
            ctk.CTkLabel(row, text=a["title"][:50], font=("Segoe UI", 9)).pack(side="left", padx=6)
            ctk.CTkLabel(row, text=ts, font=("Segoe UI", 8),
                         text_color=("gray50", "gray60")).pack(side="right")

    def _show_logs(self):
        try:
            logs = json.loads(LOGS_FILE.read_text(encoding="utf-8"))
        except:
            logs = []
        win = ctk.CTkToplevel(self)
        win.title("Event Logs")
        win.geometry("700x450")
        frame = ctk.CTkScrollableFrame(win, corner_radius=6)
        frame.pack(fill="both", expand=True, padx=10, pady=10)
        for log in reversed(logs[-100:]):
            ts = log.get("timestamp", "")[11:19] if "T" in log.get("timestamp", "") else ""
            row = ctk.CTkFrame(frame, fg_color="transparent")
            row.pack(fill="x", padx=4, pady=1)
            ctk.CTkLabel(row, text=f"[{log.get('type','?')}]", font=("Segoe UI", 9, "bold"),
                         text_color=TEAL).pack(side="left")
            ctk.CTkLabel(row, text=log.get("message", "")[:60], font=("Segoe UI", 9)
                         ).pack(side="left", padx=6)
            ctk.CTkLabel(row, text=f"{ts} · {log.get('user','')}", font=("Segoe UI", 8),
                         text_color=("gray50", "gray60")).pack(side="right")

    # ── Tool activation ───────────────────────────────────────────────

    def _activate(self, tool_id):
        self.active_tool = tool_id
        for tid, btn in self.tool_btns.items():
            if tid == tool_id:
                btn.configure(fg_color=(TEAL, TEAL_MID),
                              text_color=("white", "white"),
                              border_width=0)
            else:
                btn.configure(fg_color=("gray88", "gray28"),
                              text_color=("gray30", "gray80"),
                              border_width=0)
        if tool_id == "select":
            self.canvas.configure(cursor="")
        else:
            self.canvas.configure(cursor="crosshair")
        msgs = {
            "select": "Drag nodes · Right-click for options",
            "add-isp": "Click map to place ISP",
            "add-switch": "Click map to place Switch",
            "add-port": "Click any node to add port",
            "fiber": "Click source, then target for fiber link",
            "wlan": "Click source, then target for WLAN link",
        }
        self.canvas.conn_src = None
        self.canvas.conn_src_pos = None
        self.status(msgs.get(tool_id, ""))

    def _reset_layout(self):
        push_undo(self.data)
        self.node_pos = {}
        self.save_positions()
        self.canvas.redraw()
        self.status("Layout reset")

    # ── UI updates ────────────────────────────────────────────────────

    def status(self, msg, err=False):
        self.status_var.set(("⚠ " if err else "") + msg)
        if err:
            self.status_label.configure(text_color=("red", "#ff6b6b"))
        else:
            self.status_label.configure(text_color=("gray20", "gray80"))

    def set_zoom_text(self):
        if hasattr(self, 'zoom_lbl'):
            self.zoom_lbl.configure(text=f"{round(self.canvas.zoom * 100)}%")

    def refresh(self):
        self.data = load_data()
        if "vlans" not in self.data:
            self.data["vlans"] = []
        if "wireless" not in self.data:
            self.data["wireless"] = []
        if "devices" not in self.data:
            self.data["devices"] = []
        self._update_metrics()
        self._update_sidebar_selects()
        self._rebuild_inventory()
        self._refresh_vlan_list()
        if hasattr(self, 'canvas'):
            self.canvas.redraw()
        self._update_dashboard()

    def _update_metrics(self):
        pts = all_ports(self.data)
        devices = self.data.get("devices", [])
        wireless = self.data.get("wireless", [])
        self.metrics["isp"].configure(text=str(len(self.data["isps"])))
        self.metrics["sw"].configure(text=str(len(self.data["switches"])))
        self.metrics["pt"].configure(text=str(len(pts)))
        self.metrics["ln"].configure(text=str(len(self.data["connections"])))
        self.metrics["dv"].configure(text=str(len(devices)))
        self.metrics["wl"].configure(text=str(len(wireless)))

    def _update_sidebar_selects(self):
        # Device options for port form
        device_opts = []
        for s in self.data["switches"]:
            device_opts.append(f"SW: {s['name']} | switch:{s['id']}")
        for i in self.data.get("isps", []):
            device_opts.append(f"ISP: {i['name']} | isp:{i['id']}")
        if hasattr(self, 'p_sw'):
            if device_opts:
                self.p_sw.configure(values=device_opts)
                self.p_sw.set(device_opts[0])
            else:
                self.p_sw.configure(values=["Select device"])
                self.p_sw.set("Select device")

        # Link form options
        opts = []
        for i in self.data["isps"]:
            opts.append(f"ISP: {i['name']} | isp:{i['id']}")
        for s in self.data["switches"]:
            opts.append(f"SW: {s['name']} | switch:{s['id']}")
            for p in s.get("ports", []):
                opts.append(f"  {p['name']} ({p['speed']}) | port:{p['id']}")
        for i in self.data.get("isps", []):
            for p in i.get("ports", []):
                opts.append(f"  {p['name']} ({p['speed']}) | port:{p['id']}")
        if hasattr(self, 'l_src'):
            if opts:
                d = ["—"] + opts
                self.l_src.configure(values=d)
                self.l_tgt.configure(values=d)
                self.l_src.set("—")
                self.l_tgt.set("—")
            else:
                self.l_src.configure(values=["—"])
                self.l_tgt.configure(values=["—"])
                self.l_src.set("—")
                self.l_tgt.set("—")

    def _rebuild_inventory(self):
        if not hasattr(self, 'inv_frame'):
            return
        for w in self.inv_frame.winfo_children():
            w.destroy()

        filt = self.inv_filter

        # ISPs
        if self.data["isps"]:
            ctk.CTkLabel(self.inv_frame, text="ISPs",
                         font=("Segoe UI", 9, "bold"),
                         text_color=("gray50", "gray60")).pack(anchor="w", padx=4, pady=(5, 1))
            for isp in self.data["isps"]:
                if filt and filt not in isp["name"].lower():
                    continue
                self._inv_card(self.inv_frame, isp["name"],
                               isp.get("public_ip") or isp.get("circuit_id") or "",
                               lambda i=isp["id"]: self.delete("isp", i),
                               status=isp.get("status", "active"))

        # Switches
        if self.data["switches"]:
            ctk.CTkLabel(self.inv_frame, text="Switches",
                         font=("Segoe UI", 9, "bold"),
                         text_color=("gray50", "gray60")).pack(anchor="w", padx=4, pady=(5, 1))
            for sw in self.data["switches"]:
                if filt and filt not in sw["name"].lower():
                    continue
                pts = sw.get("ports", [])
                detail = (sw.get("location") or sw.get("management_ip") or "") + \
                    f" · {len(pts)} ports" if pts else (sw.get("location") or "No ports")
                ps = ", ".join([f"{p['name']} ({p['speed']})" for p in pts[:4]])
                if len(pts) > 4:
                    ps += f" +{len(pts) - 4} more"
                self._inv_card(self.inv_frame, sw["name"], detail,
                               lambda i=sw["id"]: self.delete("switch", i),
                               extra=ps if pts else None,
                               status=sw.get("status", "active"))

        # Devices
        devices = self.data.get("devices", [])
        if devices:
            ctk.CTkLabel(self.inv_frame, text="Discovered Devices",
                         font=("Segoe UI", 9, "bold"),
                         text_color=("gray50", "gray60")).pack(anchor="w", padx=4, pady=(5, 1))
            for d in devices:
                if filt and filt not in d.get("hostname", "").lower() and filt not in d.get("ip", ""):
                    continue
                self._inv_card(self.inv_frame, d.get("hostname", "?"),
                               f"{d.get('type','?')} · {d.get('ip','?')}",
                               lambda i=d["id"]: self.delete_entity("device:" + i),
                               status=d.get("status", "active"))

        # Wireless
        wireless = self.data.get("wireless", [])
        if wireless:
            ctk.CTkLabel(self.inv_frame, text="Wireless",
                         font=("Segoe UI", 9, "bold"),
                         text_color=("gray50", "gray60")).pack(anchor="w", padx=4, pady=(5, 1))
            for w in wireless:
                if filt and filt not in w.get("ssid", "").lower():
                    continue
                self._inv_card(self.inv_frame, w.get("ssid", "?"),
                               f"AP · Ch.{w.get('channel','?')} · {w.get('signal','?')}dBm",
                               lambda: None)

        # Connections
        if self.data["connections"]:
            ctk.CTkLabel(self.inv_frame, text="Links",
                         font=("Segoe UI", 9, "bold"),
                         text_color=("gray50", "gray60")).pack(anchor="w", padx=4, pady=(5, 1))
            for c in self.data["connections"]:
                src = entity_label(self.data, c["source"])
                tgt = entity_label(self.data, c["target"])
                if filt and filt not in src.lower() and filt not in tgt.lower():
                    continue
                detail = c.get("medium", "").upper()
                if c.get("bandwidth"):
                    detail += f" · {c['bandwidth']}"
                self._inv_card(self.inv_frame, f"{src} → {tgt}", detail,
                               lambda i=c["id"]: self.delete("connection", i))

        if not any(w.winfo_children() for w in [self.inv_frame]):
            ctk.CTkLabel(self.inv_frame, text="No items match" if filt else "No items yet",
                         text_color=("gray50", "gray60"),
                         font=("Segoe UI", 10)).pack(pady=20)

    def _inv_card(self, parent, title, detail, del_cmd, extra=None, status="active"):
        # Determine border accent based on status
        border_clr = (BORDER_LIGHT, BORDER_DARK)
        if status == "down":
            border_clr = (RED_LIGHT, "#5a1a15")

        card = ctk.CTkFrame(parent, corner_radius=6, border_width=1)
        card.configure(border_color=border_clr)
        card.pack(fill="x", padx=4, pady=2)

        # Left accent stripe for active items
        if status != "down":
            accent_bar = ctk.CTkFrame(card, width=3, fg_color=TEAL, corner_radius=1)
            accent_bar.pack(side="left", fill="y", padx=(0, 1))

        content = ctk.CTkFrame(card, fg_color="transparent")
        content.pack(side="left", fill="x", expand=True)

        hdr = ctk.CTkFrame(content, fg_color="transparent")
        hdr.pack(fill="x", padx=6, pady=(4, 0))
        ctk.CTkLabel(hdr, text=title, font=("Segoe UI", 10, "bold")).pack(side="left")
        if status == "down":
            ctk.CTkLabel(hdr, text="DOWN", font=("Segoe UI", 8, "bold"),
                         text_color=RED).pack(side="left", padx=(6, 0))
        if del_cmd:
            ctk.CTkButton(hdr, text="\u2715", width=22, height=22,
                          font=("Segoe UI", 9, "bold"), corner_radius=4,
                          fg_color=("gray85", "gray30"),
                          hover_color=(RED, "#8b0000"),
                          text_color=("gray40", "gray70"),
                          command=del_cmd).pack(side="right")
        ctk.CTkLabel(content, text=detail, font=("Segoe UI", 9),
                     text_color=MUTED,
                     anchor="w").pack(fill="x", padx=6, pady=(1, 1))
        if extra:
            ctk.CTkLabel(content, text=extra, font=("Segoe UI", 8),
                         text_color=GREEN,
                         anchor="w").pack(fill="x", padx=6, pady=(0, 4))

    # ── NEW: Settings Panel ───────────────────────────────────────────

    def _show_settings(self):
        """Settings dialog for application configuration."""
        settings = SettingsManager()
        win = ctk.CTkToplevel(self)
        win.title("Settings")
        win.geometry("520x500")
        win.transient(self)
        win.grab_set()

        main = ctk.CTkScrollableFrame(win, corner_radius=6)
        main.pack(fill="both", expand=True, padx=10, pady=10)

        ctk.CTkLabel(main, text="Application Settings",
                     font=("Segoe UI", 16, "bold")).pack(anchor="w", pady=(0, 10))

        # Appearance
        ctk.CTkLabel(main, text="Appearance", font=("Segoe UI", 12, "bold"),
                     text_color=("gray40", "gray60")).pack(anchor="w", pady=(8, 2))
        app_frame = ctk.CTkFrame(main, fg_color="transparent")
        app_frame.pack(fill="x", pady=2)
        app_mode = ctk.CTkOptionMenu(app_frame, values=["System", "Dark", "Light"],
                                      font=("Segoe UI", 10))
        app_mode.set(settings.get("appearance_mode", "System"))
        app_mode.pack(side="left", padx=(0, 10))
        ctk.CTkLabel(app_frame, text="Interface theme",
                     font=("Segoe UI", 9)).pack(side="left")

        # Monitoring
        ctk.CTkLabel(main, text="Monitoring", font=("Segoe UI", 12, "bold"),
                     text_color=("gray40", "gray60")).pack(anchor="w", pady=(8, 2))
        mon_frame = ctk.CTkFrame(main, fg_color="transparent")
        mon_frame.pack(fill="x", pady=2)
        ctk.CTkLabel(mon_frame, text="Poll interval (sec):",
                     font=("Segoe UI", 9)).pack(side="left")
        mon_interval = ctk.CTkEntry(mon_frame, width=60, font=("Segoe UI", 10))
        mon_interval.insert(0, str(settings.get("monitor_interval", 30)))
        mon_interval.pack(side="left", padx=(6, 0))

        mon_frame2 = ctk.CTkFrame(main, fg_color="transparent")
        mon_frame2.pack(fill="x", pady=2)
        ctk.CTkLabel(mon_frame2, text="Ping timeout (ms):",
                     font=("Segoe UI", 9)).pack(side="left")
        ping_timeout = ctk.CTkEntry(mon_frame2, width=60, font=("Segoe UI", 10))
        ping_timeout.insert(0, str(settings.get("ping_timeout_ms", 500)))
        ping_timeout.pack(side="left", padx=(6, 0))

        # Alerts toggle
        alert_var = ctk.BooleanVar(value=settings.get("enable_alerts", True))
        ctk.CTkCheckBox(main, text="Enable alerts", variable=alert_var,
                        font=("Segoe UI", 10)).pack(anchor="w", pady=4)

        bw_var = ctk.BooleanVar(value=settings.get("enable_bandwidth_mon", True))
        ctk.CTkCheckBox(main, text="Enable bandwidth monitoring",
                        variable=bw_var, font=("Segoe UI", 10)).pack(anchor="w", pady=2)

        # Scan
        ctk.CTkLabel(main, text="Network Scan", font=("Segoe UI", 12, "bold"),
                     text_color=("gray40", "gray60")).pack(anchor="w", pady=(8, 2))
        scan_frame = ctk.CTkFrame(main, fg_color="transparent")
        scan_frame.pack(fill="x", pady=2)
        ctk.CTkLabel(scan_frame, text="Default subnet:",
                     font=("Segoe UI", 9)).pack(side="left")
        scan_subnet = ctk.CTkEntry(scan_frame, width=140, font=("Segoe UI", 10))
        scan_subnet.insert(0, settings.get("scan_subnet", "192.168.1.0/24"))
        scan_subnet.pack(side="left", padx=(6, 0))

        # Data
        ctk.CTkLabel(main, text="Data Management", font=("Segoe UI", 12, "bold"),
                     text_color=("gray40", "gray60")).pack(anchor="w", pady=(8, 2))
        max_logs = ctk.CTkEntry(main, width=80, font=("Segoe UI", 10),
                                 placeholder_text="Max log entries")
        max_logs.insert(0, str(settings.get("max_log_entries", 1000)))
        max_logs.pack(anchor="w", pady=2)

        max_alerts = ctk.CTkEntry(main, width=80, font=("Segoe UI", 10),
                                   placeholder_text="Max alert entries")
        max_alerts.insert(0, str(settings.get("max_alert_entries", 500)))
        max_alerts.pack(anchor="w", pady=2)

        # Save button
        def save_settings():
            settings.set("appearance_mode", app_mode.get())
            settings.set("monitor_interval", int(mon_interval.get() or 30))
            settings.set("ping_timeout_ms", int(ping_timeout.get() or 500))
            settings.set("scan_subnet", scan_subnet.get() or "192.168.1.0/24")
            settings.set("enable_alerts", alert_var.get())
            settings.set("enable_bandwidth_mon", bw_var.get())
            settings.set("max_log_entries", int(max_logs.get() or 1000))
            settings.set("max_alert_entries", int(max_alerts.get() or 500))
            # Apply appearance
            ctk.set_appearance_mode(app_mode.get())
            self._update_appearance_btn()
            self.status("Settings saved")
            win.destroy()

        ctk.CTkButton(main, text="Save Settings", height=34,
                      font=("Segoe UI", 11, "bold"),
                      command=save_settings).pack(pady=(12, 4))

    # ── NEW: IPAM Management ──────────────────────────────────────────

    def _show_ipam(self):
        """IP Address Management dialog."""
        ipam = IPAMManager()
        win = ctk.CTkToplevel(self)
        win.title("IP Address Management (IPAM)")
        win.geometry("700x500")
        win.transient(self)
        win.grab_set()

        tabview = ctk.CTkTabview(win, corner_radius=6)
        tabview.pack(fill="both", expand=True, padx=6, pady=6)

        # Subnets tab
        sub_tab = tabview.add("Subnets")
        subnet_frame = ctk.CTkScrollableFrame(sub_tab, corner_radius=4)
        subnet_frame.pack(fill="both", expand=True, padx=4, pady=4)

        def refresh_subnets():
            for w in subnet_frame.winfo_children():
                w.destroy()
            for s in ipam.get_subnets():
                row = ctk.CTkFrame(subnet_frame, fg_color="transparent")
                row.pack(fill="x", padx=4, pady=1)
                usage_pct = (s["used_ips"] / max(s["total_ips"], 1)) * 100
                ctk.CTkLabel(row, text=f"{s['cidr']}", font=("Segoe UI", 10, "bold"),
                             text_color=TEAL).pack(side="left", padx=(0, 8))
                ctk.CTkLabel(row, text=f"{s['name']}", font=("Segoe UI", 10)
                             ).pack(side="left", padx=(0, 8))
                ctk.CTkLabel(row, text=f"{s['used_ips']}/{s['total_ips']} used ({usage_pct:.0f}%)",
                             font=("Segoe UI", 9)).pack(side="left")

        add_sub_frame = ctk.CTkFrame(sub_tab, fg_color="transparent")
        add_sub_frame.pack(fill="x", padx=4, pady=4)
        ctk.CTkLabel(add_sub_frame, text="Add Subnet (CIDR):",
                     font=("Segoe UI", 9)).pack(side="left")
        cidr_entry = ctk.CTkEntry(add_sub_frame, width=120, font=("Segoe UI", 10))
        cidr_entry.pack(side="left", padx=4)
        cidr_entry.insert(0, "192.168.1.0/24")
        sub_name_entry = ctk.CTkEntry(add_sub_frame, width=120, font=("Segoe UI", 10),
                                       placeholder_text="Name (optional)")
        sub_name_entry.pack(side="left", padx=4)
        ctk.CTkButton(add_sub_frame, text="Add", width=50, height=28,
                      font=("Segoe UI", 10), command=lambda: [
                          ipam.add_subnet(cidr_entry.get(), sub_name_entry.get()),
                          refresh_subnets()
                      ]).pack(side="left", padx=4)
        refresh_subnets()

        # Allocations tab
        alloc_tab = tabview.add("Allocations")
        alloc_frame = ctk.CTkScrollableFrame(alloc_tab, corner_radius=4)
        alloc_frame.pack(fill="both", expand=True, padx=4, pady=4)

        def refresh_allocations():
            for w in alloc_frame.winfo_children():
                w.destroy()
            for a in ipam.get_allocations():
                if a["status"] != "active":
                    continue
                row = ctk.CTkFrame(alloc_frame, fg_color="transparent")
                row.pack(fill="x", padx=4, pady=1)
                ctk.CTkLabel(row, text=a["ip"], font=("Segoe UI", 10, "bold"),
                             text_color=GREEN).pack(side="left", padx=(0, 8))
                ctk.CTkLabel(row, text=a.get("hostname", "?"), font=("Segoe UI", 10)
                             ).pack(side="left", padx=(0, 8))
                ctk.CTkLabel(row, text=a.get("mac", ""), font=("Segoe UI", 9),
                             text_color=("gray50", "gray60")).pack(side="left")

        # Conflict detection tab
        conf_tab = tabview.add("Conflicts")
        conf_frame = ctk.CTkScrollableFrame(conf_tab, corner_radius=4)
        conf_frame.pack(fill="both", expand=True, padx=4, pady=4)

        def refresh_conflicts():
            for w in conf_frame.winfo_children():
                w.destroy()
            conflicts = ipam.detect_conflicts()
            if not conflicts:
                ctk.CTkLabel(conf_frame, text="No IP conflicts detected ✓",
                             font=("Segoe UI", 12, "bold"),
                             text_color=GREEN).pack(pady=20)
                return
            for c in conflicts:
                ctk.CTkLabel(conf_frame, text=f"⚠ Conflict: {c['ip']}",
                             font=("Segoe UI", 11, "bold"),
                             text_color="red").pack(anchor="w", padx=4, pady=(4, 0))
                for a in c["allocations"]:
                    ctk.CTkLabel(conf_frame, text=f"  {a.get('hostname','?')} ({a.get('mac','?')})",
                                 font=("Segoe UI", 9)).pack(anchor="w", padx=14)

        ctk.CTkButton(alloc_tab, text="Refresh Allocations", height=28,
                      font=("Segoe UI", 10), command=refresh_allocations).pack(pady=4)
        ctk.CTkButton(conf_tab, text="Check Conflicts", height=28,
                      font=("Segoe UI", 10), command=refresh_conflicts).pack(pady=4)
        refresh_allocations()
        refresh_conflicts()

    # ── NEW: Tag Editor ────────────────────────────────────────────────

    def _show_tag_editor(self, ref: str = None):
        """Dialog to manage tags for an entity or globally."""
        tag_mgr = TagManager()
        entity = find_entity(self.data, ref) if ref else None
        name = entity.get("name", entity.get("hostname", "?")) if entity else "Global"

        win = ctk.CTkToplevel(self)
        win.title(f"Tags - {name}")
        win.geometry("400x350")
        win.transient(self)
        win.grab_set()

        ctk.CTkLabel(win, text=f"Manage Tags for: {name}",
                     font=("Segoe UI", 14, "bold")).pack(pady=(10, 4))

        # Current tags
        current_frame = ctk.CTkFrame(win, fg_color="transparent")
        current_frame.pack(fill="x", padx=10, pady=4)

        tags_lbl = ctk.CTkLabel(current_frame, text="Current Tags:",
                                font=("Segoe UI", 10, "bold"))
        tags_lbl.pack(anchor="w")

        tags_container = ctk.CTkFrame(current_frame, fg_color="transparent")
        tags_container.pack(fill="x", pady=2)

        def refresh_tags():
            for w in tags_container.winfo_children():
                w.destroy()
            if ref and entity:
                tags = tag_mgr.get_entity_tags(entity.get("id", ""))
            else:
                tags = tag_mgr.get_all_tags()
            if not tags:
                ctk.CTkLabel(tags_container, text="No tags",
                             font=("Segoe UI", 9)).pack(anchor="w")
                return
            for t in tags:
                tag_frame = ctk.CTkFrame(tags_container, fg_color="transparent")
                tag_frame.pack(side="left", padx=2, pady=1)
                ctk.CTkLabel(tag_frame, text=f"#{t}", font=("Segoe UI", 9, "bold"),
                             text_color=TEAL).pack(side="left")

        # Add tag
        add_frame = ctk.CTkFrame(win, fg_color="transparent")
        add_frame.pack(fill="x", padx=10, pady=6)
        tag_entry = ctk.CTkEntry(add_frame, font=("Segoe UI", 10),
                                  placeholder_text="Enter tag...")
        tag_entry.pack(side="left", fill="x", expand=True, padx=(0, 4))

        def add_tag():
            tag = tag_entry.get().strip()
            if not tag:
                return
            if ref and entity:
                tag_mgr.add_entity_tag(entity["id"], tag)
            else:
                tag_mgr.add_tag(tag)
            tag_entry.delete(0, "end")
            refresh_tags()

        tag_entry.bind("<Return>", lambda e: add_tag())
        ctk.CTkButton(add_frame, text="Add", width=50, height=28,
                      font=("Segoe UI", 10), command=add_tag).pack(side="right")

        # All tags list
        ctk.CTkLabel(win, text="All Tags:", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10)
        all_frame = ctk.CTkScrollableFrame(win, corner_radius=4)
        all_frame.pack(fill="both", expand=True, padx=10, pady=4)

        def refresh_all_tags():
            for w in all_frame.winfo_children():
                w.destroy()
            for t in tag_mgr.get_all_tags():
                row = ctk.CTkFrame(all_frame, fg_color="transparent")
                row.pack(fill="x", padx=4, pady=1)
                ctk.CTkLabel(row, text=f"#{t}", font=("Segoe UI", 10, "bold"),
                             text_color=TEAL).pack(side="left")
                def make_remover(tag=t):
                    return lambda: [tag_mgr.remove_tag(tag), refresh_all_tags(), refresh_tags()]
                ctk.CTkButton(row, text="✕", width=24, height=22,
                              font=("Segoe UI", 8), corner_radius=3,
                              fg_color=("red", "#8b0000"),
                              command=make_remover()).pack(side="right")

        refresh_tags()
        refresh_all_tags()

    # ── NEW: Device Detail Editor ──────────────────────────────────────

    def _edit_device_details(self, ref: str):
        """Edit device details including MAC, vendor, tags, notes."""
        entity = find_entity(self.data, ref)
        if not entity:
            self.status("Entity not found", True)
            return

        kind, _, eid = ref.partition(":")
        win = ctk.CTkToplevel(self)
        win.title(f"Edit: {entity.get('name', entity.get('hostname', '?'))}")
        win.geometry("420x480")
        win.transient(self)
        win.grab_set()

        main = ctk.CTkScrollableFrame(win, corner_radius=6)
        main.pack(fill="both", expand=True, padx=10, pady=10)

        ctk.CTkLabel(main, text="Device Properties",
                     font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(0, 8))

        # Common fields
        fields = {}
        for field, label, default in [
            ("name", "Name", entity.get("name", entity.get("hostname", ""))),
            ("ip", "IP Address", entity.get("management_ip") or entity.get("public_ip") or entity.get("ip", "")),
            ("mac", "MAC Address", entity.get("mac", "")),
            ("location", "Location", entity.get("location", "")),
            ("model", "Model", entity.get("model", "")),
        ]:
            ctk.CTkLabel(main, text=label, font=("Segoe UI", 10, "bold"),
                         text_color=("gray40", "gray60")).pack(anchor="w", pady=(4, 1))
            entry = ctk.CTkEntry(main, font=("Segoe UI", 10))
            entry.insert(0, default)
            entry.pack(fill="x", pady=(0, 2))
            fields[field] = entry

        # Vendor detection
        vendor_label = ctk.CTkLabel(main, text="", font=("Segoe UI", 9),
                                     text_color=("gray50", "gray60"))
        vendor_label.pack(anchor="w")

        def on_mac_change(*args):
            mac = fields["mac"].get().strip()
            vendor = lookup_vendor(mac)
            vendor_label.configure(text=f"Vendor: {vendor}")

        fields["mac"].bind("<KeyRelease>", on_mac_change)
        on_mac_change()

        # Status
        ctk.CTkLabel(main, text="Status", font=("Segoe UI", 10, "bold"),
                     text_color=("gray40", "gray60")).pack(anchor="w", pady=(4, 1))
        status_combo = ctk.CTkOptionMenu(main, values=["active", "down", "maintenance"],
                                          font=("Segoe UI", 10))
        status_combo.set(entity.get("status", "active"))
        status_combo.pack(fill="x")

        # Notes
        ctk.CTkLabel(main, text="Notes", font=("Segoe UI", 10, "bold"),
                     text_color=("gray40", "gray60")).pack(anchor="w", pady=(4, 1))
        notes_text = ctk.CTkTextbox(main, height=80, font=("Segoe UI", 10))
        notes_text.insert("1.0", entity.get("notes", ""))
        notes_text.pack(fill="x", pady=(0, 6))

        def save_details():
            push_undo(self.data)
            entity["name"] = fields["name"].get().strip()
            if "management_ip" in entity:
                entity["management_ip"] = fields["ip"].get().strip()
            if "public_ip" in entity:
                entity["public_ip"] = fields["ip"].get().strip()
            if "ip" in entity:
                entity["ip"] = fields["ip"].get().strip()
            entity["mac"] = fields["mac"].get().strip()
            entity["location"] = fields["location"].get().strip()
            entity["model"] = fields["model"].get().strip()
            entity["status"] = status_combo.get()
            entity["notes"] = notes_text.get("1.0", "end").strip()
            save_data(self.data)
            log_event("update", f"Updated {kind}: {entity.get('name', '?')}")
            self.refresh()
            self.status("Details saved")
            win.destroy()

        ctk.CTkButton(main, text="Save Changes", height=34,
                      font=("Segoe UI", 11, "bold"),
                      command=save_details).pack(pady=(8, 0))

    # ── NEW: Enhanced Right-Click Menu ─────────────────────────────────

    def _enhanced_right_click(self, ref: str, e):
        """Enhanced right-click context menu with more options."""
        entity = find_entity(self.data, ref)
        if not entity:
            return
        name = entity.get("name", entity.get("hostname", "Unknown"))

        menu = tk.Menu(self, tearoff=0, bg="#333", fg="white",
                       activebackground="#177e75", activeforeground="white")
        menu.add_command(label=f"✏️ Edit {name}", font=("Segoe UI", 10),
                         command=lambda: self.edit_entity(ref))
        menu.add_command(label="🔧 Properties", font=("Segoe UI", 10),
                         command=lambda: self._edit_device_details(ref))
        menu.add_command(label="🏷️ Tags", font=("Segoe UI", 10),
                         command=lambda: self._show_tag_editor(ref))
        menu.add_separator()
        menu.add_command(label="📋 Clone", font=("Segoe UI", 10),
                         command=lambda: self.clone_entity(ref))
        menu.add_separator()
        if ref.startswith("switch:"):
            menu.add_command(label="➕ Add Port", font=("Segoe UI", 10),
                             command=lambda: self.add_port_to(ref))
            menu.add_command(label="🏷️ Set VLAN", font=("Segoe UI", 10),
                             command=lambda: self.set_vlan(ref))
            menu.add_separator()
        menu.add_command(label="🧹 Ping Test", font=("Segoe UI", 10),
                         command=lambda: self._ping_test(ref))
        menu.add_separator()
        menu.add_command(label="🗑️ Delete", font=("Segoe UI", 10),
                         command=lambda: self.delete_entity(ref))
        try:
            menu.tk_popup(e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def _ping_test(self, ref: str):
        """Ping a device and show result."""
        entity = find_entity(self.data, ref)
        if not entity:
            self.status("Entity not found", True)
            return
        ip = entity.get("management_ip") or entity.get("public_ip") or entity.get("ip", "")
        if not ip:
            self.status("No IP address", True)
            return
        self.status(f"Pinging {ip}...")
        self.update_idletasks()
        alive = ping_host(ip)
        if alive:
            self.status(f"✅ {ip} is UP", False)
        else:
            self.status(f"❌ {ip} is DOWN (or unreachable)", True)

    # ── NEW: Network Health Score ──────────────────────────────────────

    def _compute_health_score(self) -> dict:
        """Compute overall network health score."""
        data = self.data
        total_devices = len(data.get("isps", [])) + len(data.get("switches", [])) + \
                        len(data.get("devices", []))
        if total_devices == 0:
            return {"score": 100, "online": 0, "offline": 0, "total": 0}

        online = 0
        offline = 0
        total_latency = 0
        latency_count = 0

        for sw in data.get("switches", []):
            ip = sw.get("management_ip")
            if ip:
                mon = self.monitor.get_device_status(ip)
                if mon.get("status", False):
                    online += 1
                    total_latency += mon.get("latency", 0)
                    latency_count += 1
                else:
                    offline += 1

        for isp in data.get("isps", []):
            ip = isp.get("public_ip")
            if ip:
                mon = self.monitor.get_device_status(ip)
                if mon.get("status", False):
                    online += 1
                    total_latency += mon.get("latency", 0)
                    latency_count += 1
                else:
                    offline += 1

        for d in data.get("devices", []):
            ip = d.get("ip")
            if ip:
                mon = self.monitor.get_device_status(ip)
                if mon.get("status", False):
                    online += 1
                else:
                    offline += 1

        # Score calculation
        uptime_ratio = online / max(total_devices, 1)
        avg_latency = total_latency / max(latency_count, 1) if latency_count > 0 else 0
        latency_score = max(0, 100 - (avg_latency / 10))
        score = int((uptime_ratio * 70) + (latency_score * 30))

        return {
            "score": min(100, score),
            "online": online,
            "offline": offline,
            "total": total_devices,
            "avg_latency": round(avg_latency, 1)
        }

    # ── NEW: Enhanced Dashboard with Health Score ──────────────────────

    def _build_enhanced_dashboard_section(self, parent):
        """Add health score and bandwidth charts to dashboard."""
        health = self._compute_health_score()

        # Health score card
        health_frame = ctk.CTkFrame(parent, corner_radius=8, border_width=1)
        health_frame.pack(fill="x", pady=4)

        inner = ctk.CTkFrame(health_frame, fg_color="transparent")
        inner.pack(fill="x", padx=12, pady=8)

        ctk.CTkLabel(inner, text="Network Health Score",
                     font=("Segoe UI", 12, "bold")).pack(anchor="w")

        score_color = GREEN if health["score"] >= 80 else (AMBER if health["score"] >= 50 else RED)
        score_frame = ctk.CTkFrame(inner, fg_color="transparent")
        score_frame.pack(fill="x", pady=4)

        ctk.CTkLabel(score_frame, text=str(health["score"]),
                     font=("Segoe UI", 36, "bold"),
                     text_color=score_color).pack(side="left", padx=(0, 16))

        details = ctk.CTkFrame(score_frame, fg_color="transparent")
        details.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(details, text=f"● {health['online']} Online   ● {health['offline']} Offline",
                     font=("Segoe UI", 10, "bold"),
                     text_color=GREEN).pack(anchor="w")
        ctk.CTkLabel(details, text=f"Avg Latency: {health['avg_latency']}ms",
                     font=("Segoe UI", 9),
                     text_color=("gray50", "gray60")).pack(anchor="w")

        # Bandwidth overview
        bw_frame = ctk.CTkFrame(parent, corner_radius=8, border_width=1)
        bw_frame.pack(fill="x", pady=4)

        bw_inner = ctk.CTkFrame(bw_frame, fg_color="transparent")
        bw_inner.pack(fill="x", padx=12, pady=8)

        ctk.CTkLabel(bw_inner, text="Bandwidth Usage (Links)",
                     font=("Segoe UI", 12, "bold")).pack(anchor="w")

        bw_data = []
        for conn in self.data.get("connections", []):
            samples = self.monitor.get_bandwidth(conn["id"])
            if samples:
                avg_usage = sum(s["usage"] for s in samples) / len(samples)
                bw_data.append((conn, avg_usage))

        if bw_data:
            for conn, avg in sorted(bw_data, key=lambda x: x[1], reverse=True)[:5]:
                src = entity_label(self.data, conn["source"])
                tgt = entity_label(self.data, conn["target"])
                bw_row = ctk.CTkFrame(bw_inner, fg_color="transparent")
                bw_row.pack(fill="x", pady=1)
                ctk.CTkLabel(bw_row, text=f"{src} → {tgt}",
                             font=("Segoe UI", 9)).pack(side="left")
                ctk.CTkLabel(bw_row, text=f"{avg:.0f} Mbps",
                             font=("Segoe UI", 9, "bold"),
                             text_color=TEAL).pack(side="right")
        else:
            ctk.CTkLabel(bw_inner, text="No bandwidth data yet",
                         font=("Segoe UI", 9),
                         text_color=("gray50", "gray60")).pack(anchor="w")

    # ── NEW: Enhanced CSV Import ──────────────────────────────────────

    def _import_csv_enhanced(self):
        """Enhanced CSV import with more fields."""
        fp = filedialog.askopenfilename(filetypes=[("CSV", "*.csv")])
        if not fp:
            return
        try:
            with open(fp, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                count = 0
                for row in reader:
                    kind = row.get("type", "switch")
                    name = row.get("name", "").strip()
                    if not name:
                        continue

                    if kind == "isp":
                        entry = {
                            "id": make_id(), "name": name,
                            "public_ip": row.get("ip", row.get("public_ip", "")),
                            "circuit_id": row.get("circuit_id", ""),
                            "contact": row.get("contact", ""),
                            "mac": row.get("mac", ""),
                            "status": row.get("status", "active"),
                            "created_at": now_iso()
                        }
                        self.data["isps"].append(entry)
                    elif kind == "switch":
                        ports_raw = row.get("ports", "")
                        port_count = 0
                        try:
                            port_count = int(ports_raw)
                        except:
                            pass
                        ports = []
                        speed = row.get("speed", "1G")
                        for i in range(1, port_count + 1):
                            ports.append({
                                "id": make_id(), "name": f"Port {i}",
                                "speed": speed, "vlan": "",
                                "status": "active", "created_at": now_iso()
                            })
                        entry = {
                            "id": make_id(), "name": name,
                            "location": row.get("location", ""),
                            "management_ip": row.get("ip", row.get("management_ip", "")),
                            "model": row.get("model", ""),
                            "mac": row.get("mac", ""),
                            "ports": ports,
                            "status": row.get("status", "active"),
                            "created_at": now_iso()
                        }
                        self.data["switches"].append(entry)
                    elif kind == "device":
                        entry = {
                            "id": make_id(),
                            "hostname": name,
                            "ip": row.get("ip", ""),
                            "mac": row.get("mac", ""),
                            "type": row.get("device_type", "device"),
                            "os": row.get("os", "Unknown"),
                            "status": row.get("status", "active"),
                            "created_at": now_iso(),
                            "last_seen": now_iso()
                        }
                        self.data.setdefault("devices", []).append(entry)
                    elif kind == "connection":
                        entry = {
                            "id": make_id(),
                            "source": row.get("source", ""),
                            "target": row.get("target", ""),
                            "medium": row.get("medium", "fiber"),
                            "bandwidth": row.get("bandwidth", ""),
                            "label": row.get("label", ""),
                            "notes": "",
                            "created_at": now_iso()
                        }
                        self.data["connections"].append(entry)
                    count += 1
                save_data(self.data)
                log_event("import", f"Imported {count} items from CSV")
                self.status(f"Imported {count} items")
                self.refresh()
        except Exception as e:
            self.status(f"Import failed: {e}", True)

    # ── NEW: Register Keyboard Shortcuts ──────────────────────────────

    def _register_shortcuts(self):
        """Register all keyboard shortcuts."""
        self.bind("<Control-z>", lambda e: self._undo())
        self.bind("<Control-Z>", lambda e: self._undo())
        self.bind("<Control-s>", lambda e: self._export_png())
        self.bind("<Control-S>", lambda e: self._export_png())
        self.bind("<Control-r>", lambda e: self._reset_layout())
        self.bind("<Control-R>", lambda e: self._reset_layout())
        self.bind("<Control-e>", lambda e: self._export_json())
        self.bind("<Control-E>", lambda e: self._export_json())
        self.bind("<Control-i>", lambda e: self._import_csv_enhanced())
        self.bind("<Control-I>", lambda e: self._import_csv_enhanced())
        self.bind("<Control-p>", lambda e: self._show_ipam())
        self.bind("<Control-P>", lambda e: self._show_ipam())
        self.bind("<Control-d>", lambda e: self._toggle_appearance())
        self.bind("<Control-D>", lambda e: self._toggle_appearance())
        self.bind("<Delete>", lambda e: self._delete_selected())
        self.bind("<F5>", lambda e: self.refresh())

        # Update status bar if it exists (may be called before UI is built)
        if hasattr(self, 'status_var'):
            self.status_var.set("Ready  |  Ctrl+Z undo  |  Ctrl+S export  |  Ctrl+P IPAM  |  F5 refresh")

    def _delete_selected(self):
        """Delete currently selected node."""
        if hasattr(self, 'canvas') and self.canvas.selected_node:
            self.delete_entity(self.canvas.selected_node)

    # ── NEW: Quick Action Bar in Dashboard ────────────────────────────

    def _add_dashboard_quick_actions(self, parent):
        """Extended quick actions for dashboard."""
        action_frame = ctk.CTkFrame(parent, fg_color="transparent")
        action_frame.pack(fill="x", pady=4)

        actions = [
            ("🔍 Scan", self._start_scan),
            ("📥 CSV Import", self._import_csv_enhanced),
            ("📤 JSON Export", self._export_json),
            ("🌐 IPAM", self._show_ipam),
            ("⚙️ Settings", self._show_settings),
            ("🏷️ Tags", lambda: self._show_tag_editor(None)),
            ("🔄 Refresh", self.refresh),
        ]
        for text, cmd in actions:
            ctk.CTkButton(action_frame, text=text, height=30,
                          font=("Segoe UI", 10, "bold"),
                          command=cmd).pack(side="left", padx=2)

    # ── NEW: Device Info Panel ────────────────────────────────────────

    def _show_device_info(self, ref: str):
        """Show detailed device info in a popup."""
        entity = find_entity(self.data, ref)
        if not entity:
            return
        name = entity.get("name", entity.get("hostname", "Unknown"))
        win = ctk.CTkToplevel(self)
        win.title(f"Device Info - {name}")
        win.geometry("450x400")
        win.transient(self)
        win.grab_set()

        main = ctk.CTkScrollableFrame(win, corner_radius=6)
        main.pack(fill="both", expand=True, padx=10, pady=10)

        ctk.CTkLabel(main, text=name, font=("Segoe UI", 16, "bold")).pack(anchor="w")

        # Build info rows
        info_rows = [
            ("ID", entity.get("id", "?")),
            ("Type", ref.split(":")[0] if ":" in ref else "device"),
            ("Status", entity.get("status", "active")),
            ("IP", entity.get("management_ip") or entity.get("public_ip") or entity.get("ip", "—")),
            ("MAC", entity.get("mac", "—")),
            ("Vendor", lookup_vendor(entity.get("mac", "")) if entity.get("mac") else "—"),
            ("Model", entity.get("model", "—")),
            ("Location", entity.get("location", "—")),
            ("Created", entity.get("created_at", "—")[:10] if entity.get("created_at") else "—"),
        ]

        for label, value in info_rows:
            row = ctk.CTkFrame(main, fg_color="transparent")
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=label, font=("Segoe UI", 10, "bold"),
                         text_color=("gray50", "gray60"), width=80).pack(side="left")
            ctk.CTkLabel(row, text=str(value), font=("Segoe UI", 10)).pack(side="left", padx=(6, 0))

        # Tags
        tag_mgr = TagManager()
        tags = tag_mgr.get_entity_tags(entity.get("id", ""))
        if tags:
            ctk.CTkLabel(main, text="Tags:", font=("Segoe UI", 10, "bold"),
                         text_color=("gray50", "gray60")).pack(anchor="w", pady=(8, 2))
            tag_frame = ctk.CTkFrame(main, fg_color="transparent")
            tag_frame.pack(fill="x")
            for t in tags:
                ctk.CTkLabel(tag_frame, text=f"#{t}", font=("Segoe UI", 9, "bold"),
                             text_color=TEAL).pack(side="left", padx=2)

        # Monitoring
        ip = entity.get("management_ip") or entity.get("public_ip") or entity.get("ip", "")
        if ip:
            mon = self.monitor.get_device_status(ip)
            ctk.CTkLabel(main, text="Monitoring:", font=("Segoe UI", 10, "bold"),
                         text_color=("gray50", "gray60")).pack(anchor="w", pady=(8, 2))
            status_text = "🟢 Online" if mon.get("status") else "🔴 Offline"
            ctk.CTkLabel(main, text=f"Status: {status_text}",
                         font=("Segoe UI", 10)).pack(anchor="w")
            ctk.CTkLabel(main, text=f"Latency: {mon.get('latency', 0)}ms",
                         font=("Segoe UI", 10)).pack(anchor="w")
            ctk.CTkLabel(main, text=f"Last Seen: {mon.get('last_seen', 'never')[:19]}",
                         font=("Segoe UI", 9),
                         text_color=("gray50", "gray60")).pack(anchor="w")

    # ── Override: Enhanced _on_close ──────────────────────────────────

    def _on_close(self):
        self.monitor.stop()
        self.save_positions()
        log_event("auth", f"User {self.current_user.get('username','?') if self.current_user else '?'} logged out")
        self.destroy()


# ═══════════════════════════════════════════════════════════════════════
#  ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════

def main():
    ensure_data_file()
    app = NetworkMapper()
    # Register keyboard shortcuts after the UI is built
    app._register_shortcuts()
    app.mainloop()


if __name__ == "__main__":
    main()
