from __future__ import annotations

import json
import mimetypes
import os
import tempfile
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from move_tool import ToolController, create_controller, get_tool_info, get_all_tool_info

ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
DATA_DIR = ROOT / "data"
DATA_FILE = DATA_DIR / "network.json"

DEFAULT_DATA = {
    "isps": [],
    "switches": [],
    "connections": [],
}

# Global tool controller
_tool_controller: ToolController | None = None

def get_tool_controller() -> ToolController:
    global _tool_controller
    if _tool_controller is None:
        _tool_controller = create_controller(load_data())
    else:
        _tool_controller.refresh(load_data())
    return _tool_controller


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_data_file() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    if not DATA_FILE.exists():
        save_data(DEFAULT_DATA)


def load_data() -> dict:
    ensure_data_file()
    with DATA_FILE.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_data(data: dict) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=DATA_DIR, prefix="network-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=2)
            file.write("\n")
        os.replace(temp_name, DATA_FILE)
    finally:
        if os.path.exists(temp_name):
            os.remove(temp_name)


def make_id() -> str:
    return uuid.uuid4().hex[:12]


def clean_text(value: object) -> str:
    return str(value or "").strip()


def parse_positive_int(
    value: object,
    field_name: str,
    default: int,
    maximum: int,
) -> int:
    raw_value = clean_text(value)
    if not raw_value:
        return default
    try:
        number = int(raw_value)
    except ValueError as error:
        raise ValueError(f"{field_name} must be a number") from error
    if number < 1:
        raise ValueError(f"{field_name} must be at least 1")
    if number > maximum:
        raise ValueError(f"{field_name} cannot be more than {maximum}")
    return number


def parse_non_negative_int(
    value: object,
    field_name: str,
    default: int,
    maximum: int,
) -> int:
    raw_value = clean_text(value)
    if not raw_value:
        return default
    try:
        number = int(raw_value)
    except ValueError as error:
        raise ValueError(f"{field_name} must be a number") from error
    if number < 0:
        raise ValueError(f"{field_name} cannot be negative")
    if number > maximum:
        raise ValueError(f"{field_name} cannot be more than {maximum}")
    return number


def find_switch(data: dict, switch_id: str) -> dict | None:
    return next((item for item in data["switches"] if item["id"] == switch_id), None)


def entity_exists(data: dict, reference: str) -> bool:
    kind, _, entity_id = reference.partition(":")
    if not entity_id:
        return False
    if kind == "isp":
        return any(item["id"] == entity_id for item in data["isps"])
    if kind == "switch":
        return any(item["id"] == entity_id for item in data["switches"])
    if kind == "port":
        return any(
            port["id"] == entity_id
            for switch in data["switches"]
            for port in switch.get("ports", [])
        )
    return False


def remove_connections_for(data: dict, references: set[str]) -> None:
    data["connections"] = [
        connection
        for connection in data["connections"]
        if connection["source"] not in references and connection["target"] not in references
    ]


class NetworkMapHandler(BaseHTTPRequestHandler):
    server_version = "NetworkMap/1.0"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/network":
            self.send_json(load_data())
            return

        if path == "/api/tools":
            from move_tool import get_all_tool_info
            self.send_json(get_all_tool_info())
            return

        if path == "/api/tools/state":
            self.send_json(get_tool_controller().get_full_state())
            return

        self.serve_static(path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        data = load_data()

        try:
            payload = self.read_json()
            if parsed.path == "/api/isps":
                created = self.create_isp(data, payload)
            elif parsed.path == "/api/switches":
                created = self.create_switch(data, payload)
            elif parsed.path == "/api/ports":
                created = self.create_port(data, payload)
            elif parsed.path == "/api/connections":
                created = self.create_connection(data, payload)
            else:
                self.send_error_json(404, "Endpoint not found")
                return
        except ValueError as error:
            self.send_error_json(400, str(error))
            return

        save_data(data)
        self.send_json(created, status=201)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        parts = [unquote(part) for part in parsed.path.strip("/").split("/")]
        if len(parts) != 3 or parts[0] != "api":
            self.send_error_json(404, "Endpoint not found")
            return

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
        else:
            self.send_error_json(404, "Endpoint not found")
            return

        if not deleted:
            self.send_error_json(404, "Item not found")
            return

        save_data(data)
        self.send_json({"deleted": item_id})

    def create_isp(self, data: dict, payload: dict) -> dict:
        name = clean_text(payload.get("name"))
        if not name:
            raise ValueError("ISP name is required")

        isp = {
            "id": make_id(),
            "name": name,
            "circuit_id": clean_text(payload.get("circuit_id")),
            "public_ip": clean_text(payload.get("public_ip")),
            "contact": clean_text(payload.get("contact")),
            "status": clean_text(payload.get("status")) or "active",
            "created_at": now_iso(),
        }
        data["isps"].append(isp)
        return isp

    def create_switch(self, data: dict, payload: dict) -> dict:
        name = clean_text(payload.get("name"))
        if not name:
            raise ValueError("Switch name is required")

        network_switch = {
            "id": make_id(),
            "name": name,
            "location": clean_text(payload.get("location")),
            "management_ip": clean_text(payload.get("management_ip")),
            "model": clean_text(payload.get("model")),
            "ports": [],
            "created_at": now_iso(),
        }
        port_count = parse_non_negative_int(
            payload.get("port_count"),
            "Switch port quantity",
            0,
            256,
        )
        if port_count:
            port_payload = {
                "name": "Port ",
                "start": "1",
                "count": str(port_count),
                "speed": clean_text(payload.get("port_speed")) or "1G",
                "vlan": "",
                "status": "active",
                "force_sequence": "true",
            }
            network_switch["ports"] = self.build_ports(network_switch, port_payload)
        data["switches"].append(network_switch)
        return network_switch

    def create_port(self, data: dict, payload: dict) -> dict:
        switch_id = clean_text(payload.get("switch_id"))
        network_switch = find_switch(data, switch_id)
        if not network_switch:
            raise ValueError("A valid switch is required")

        ports = self.build_ports(network_switch, payload)
        network_switch.setdefault("ports", []).extend(ports)
        if len(ports) == 1:
            return ports[0]
        return {"created": len(ports), "ports": ports}

    def build_ports(self, network_switch: dict, payload: dict) -> list[dict]:
        template = clean_text(payload.get("name"))
        if not template:
            raise ValueError("Port label or prefix is required")

        count = parse_positive_int(payload.get("count"), "Port quantity", 1, 256)
        start = parse_positive_int(payload.get("start"), "Port start", 1, 10000)
        force_sequence = clean_text(payload.get("force_sequence")).lower() == "true"
        names = [
            self.make_port_name(template, number, count, force_sequence)
            for number in range(start, start + count)
        ]
        lowered_names = [name.lower() for name in names]
        if len(set(lowered_names)) != len(lowered_names):
            raise ValueError("Generated port names must be unique")

        existing_names = {
            port["name"].lower() for port in network_switch.setdefault("ports", [])
        }
        duplicate_names = [
            name for name in names if name.lower() in existing_names
        ]
        if duplicate_names:
            raise ValueError(f"Port already exists: {duplicate_names[0]}")

        timestamp = now_iso()
        return [
            {
                "id": make_id(),
                "name": name,
                "speed": clean_text(payload.get("speed")) or "1G",
                "vlan": clean_text(payload.get("vlan")),
                "status": clean_text(payload.get("status")) or "active",
                "created_at": timestamp,
            }
            for name in names
        ]

    def make_port_name(
        self,
        template: str,
        number: int,
        count: int,
        force_sequence: bool = False,
    ) -> str:
        if count == 1 and not force_sequence:
            return template
        if "{n}" in template:
            return template.replace("{n}", str(number))
        return f"{template}{number}"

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

        connection = {
            "id": make_id(),
            "source": source,
            "target": target,
            "medium": medium,
            "label": clean_text(payload.get("label")),
            "bandwidth": clean_text(payload.get("bandwidth")),
            "notes": clean_text(payload.get("notes")),
            "created_at": now_iso(),
        }
        data["connections"].append(connection)
        return connection

    def delete_isp(self, data: dict, item_id: str) -> bool:
        before = len(data["isps"])
        data["isps"] = [item for item in data["isps"] if item["id"] != item_id]
        deleted = len(data["isps"]) != before
        if deleted:
            remove_connections_for(data, {f"isp:{item_id}"})
        return deleted

    def delete_switch(self, data: dict, item_id: str) -> bool:
        network_switch = find_switch(data, item_id)
        if not network_switch:
            return False

        references = {f"switch:{item_id}"}
        references.update(f"port:{port['id']}" for port in network_switch.get("ports", []))
        data["switches"] = [item for item in data["switches"] if item["id"] != item_id]
        remove_connections_for(data, references)
        return True

    def delete_port(self, data: dict, item_id: str) -> bool:
        for network_switch in data["switches"]:
            before = len(network_switch.get("ports", []))
            network_switch["ports"] = [
                port for port in network_switch.get("ports", []) if port["id"] != item_id
            ]
            if len(network_switch["ports"]) != before:
                remove_connections_for(data, {f"port:{item_id}"})
                return True
        return False

    def delete_connection(self, data: dict, item_id: str) -> bool:
        before = len(data["connections"])
        data["connections"] = [
            connection for connection in data["connections"] if connection["id"] != item_id
        ]
        return len(data["connections"]) != before

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        raw_body = self.rfile.read(length)
        try:
            return json.loads(raw_body.decode("utf-8"))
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

        content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(file_path.stat().st_size))
        self.end_headers()
        with file_path.open("rb") as file:
            self.wfile.write(file.read())

    def send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, status: int, message: str) -> None:
        self.send_json({"error": message}, status=status)


def run() -> None:
    ensure_data_file()
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer(("127.0.0.1", port), NetworkMapHandler)
    print(f"Network mapper running at http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    run()
