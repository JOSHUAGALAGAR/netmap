"""
Network Mapper Tool Controller
Backend engine for all tool movements, controls, and interactions.
Provides full server-side logic for node manipulation, connections, and shapes.
"""

import json
import math
import uuid
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass, asdict, field
from enum import Enum


class ToolType(Enum):
    """Available tool types in the mapper."""
    SELECT = "select"
    ADD_ISP = "add-isp"
    ADD_SWITCH = "add-switch"
    ADD_NODE = "add-node"
    ADD_PORT = "add-port"
    ADD_FIBER_PORT = "add-fiber-port"
    CONNECT_ARROW = "connect-arrow"
    CONNECT_DOUBLE = "connect-double"
    CONNECT_FIBER = "connect-fiber-optic"
    CONNECT_OPTICAL = "connect-optical"
    SHAPE_RECT = "shape-rect"
    SHAPE_CIRCLE = "shape-circle"
    SHAPE_LINE = "shape-line"
    SHAPE_LABEL = "shape-label"


class ConnectionMedium(Enum):
    """Connection medium types."""
    FIBER = "fiber"
    WLAN = "wlan"


class NodeKind(Enum):
    """Network node types."""
    ISP = "isp"
    SWITCH = "switch"
    PORT = "port"


@dataclass
class Point:
    """2D point coordinate."""
    x: float
    y: float

    def distance_to(self, other: "Point") -> float:
        return math.sqrt((self.x - other.x) ** 2 + (self.y - other.y) ** 2)

    def move(self, dx: float, dy: float) -> "Point":
        return Point(self.x + dx, self.y + dy)

    def clamp(self, min_x: float, max_x: float, min_y: float, max_y: float) -> "Point":
        return Point(
            max(min_x, min(max_x, self.x)),
            max(min_y, min(max_y, self.y))
        )

    def to_dict(self) -> Dict[str, float]:
        return {"x": self.x, "y": self.y}


@dataclass
class ToolState:
    """Complete state of the tool controller."""
    active_tool: str = "select"
    zoom: float = 1.0
    node_positions: Dict[str, Dict[str, float]] = field(default_factory=dict)
    shapes: List[Dict[str, Any]] = field(default_factory=list)
    connection_source: Optional[str] = None
    waiting_for_second_click: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "active_tool": self.active_tool,
            "zoom": self.zoom,
            "node_positions": self.node_positions,
            "shapes": self.shapes,
            "connection_source": self.connection_source,
            "waiting_for_second_click": self.waiting_for_second_click,
        }

    @staticmethod
    def from_dict(data: dict) -> "ToolState":
        return ToolState(
            active_tool=data.get("active_tool", "select"),
            zoom=data.get("zoom", 1.0),
            node_positions=data.get("node_positions", {}),
            shapes=data.get("shapes", []),
            connection_source=data.get("connection_source"),
            waiting_for_second_click=data.get("waiting_for_second_click", False),
        )


class ToolController:
    """
    Main controller for all tool movements and interactions.
    Manages node positioning, connections, and shape drawing.
    Provides the backend logic that the frontend JavaScript calls via API.
    """

    def __init__(self, network_data: dict):
        """
        Initialize the tool controller with network data.

        Args:
            network_data: Dictionary containing isps, switches, connections
        """
        self.network = network_data
        self.state = ToolState()
        self._build_node_map()

    def _build_node_map(self):
        """Build a lookup map of all nodes (ISPs and Switches) by ref."""
        self.node_map: Dict[str, dict] = {}
        for isp in self.network.get("isps", []):
            ref = "isp:" + isp["id"]
            self.node_map[ref] = isp
        for sw in self.network.get("switches", []):
            ref = "switch:" + sw["id"]
            self.node_map[ref] = sw

        # Also index ports
        for sw in self.network.get("switches", []):
            for port in sw.get("ports", []):
                ref = "port:" + port["id"]
                self.node_map[ref] = {**port, "_switch": sw}

    def refresh(self, network_data: dict):
        """Refresh with new network data."""
        self.network = network_data
        self._build_node_map()

    def set_active_tool(self, tool: str) -> dict:
        """
        Activate a tool and return updated state.

        Args:
            tool: Tool type string

        Returns:
            Status response
        """
        self.state.active_tool = tool
        self.state.connection_source = None
        self.state.waiting_for_second_click = False
        return {"status": "ok", "tool": tool, "message": self._tool_status_message(tool)}

    def _tool_status_message(self, tool: str) -> str:
        """Get status message for a tool."""
        messages = {
            "select": "Selection mode - drag nodes to reposition them",
            "add-isp": "Click on the map to place a new ISP",
            "add-switch": "Click on the map to place a new Switch",
            "add-node": "Click on the map to place a new node",
            "add-port": "Click on a switch node to add a port",
            "add-fiber-port": "Click on a switch node to add a fiber port",
            "connect-arrow": "Click a source node/port, then click a target",
            "connect-double": "Click a source node/port, then click a target",
            "connect-fiber-optic": "Click a source node/port, then click a target",
            "connect-optical": "Click a source node/port, then click a target",
            "shape-rect": "Click on the map to place a rectangle",
            "shape-circle": "Click on the map to place a circle",
            "shape-line": "Click start point, then end point for line",
            "shape-label": "Click on the map to place a label",
        }
        return messages.get(tool, "Tool selected")

    def get_node_at_position(self, x: float, y: float) -> Optional[str]:
        """
        Find a node or port icon at the given position.

        Args:
            x: X coordinate
            y: Y coordinate

        Returns:
            Node reference if found, None otherwise
        """
        # Check ports first (they have smaller hit areas)
        for ref, node in self.node_map.items():
            if not ref.startswith("port:"):
                continue
            pos = self.state.node_positions.get(ref)
            if not pos:
                # Port positions are derived from their switch
                port_id = ref.split(":")[1]
                for sw in self.network.get("switches", []):
                    for port in sw.get("ports", []):
                        if port["id"] == port_id:
                            sw_ref = "switch:" + sw["id"]
                            sw_pos = self.state.node_positions.get(sw_ref)
                            if sw_pos:
                                port_idx = sw["ports"].index(port)
                                px = sw_pos["x"] - 40 + (port_idx % 8) * 12
                                py = sw_pos["y"] + 45
                                pos = {"x": px, "y": py}
                                break
            if pos:
                d = math.sqrt((x - pos["x"]) ** 2 + (y - pos["y"]) ** 2)
                if d < 14:  # Port hit radius
                    return ref

        # Check ISP and Switch nodes
        for ref, node in self.node_map.items():
            if ref.startswith("port:"):
                continue
            pos = self.state.node_positions.get(ref)
            if not pos:
                pos = self._default_position(ref)
                if pos:
                    self.state.node_positions[ref] = pos
            if pos:
                d = math.sqrt((x - pos["x"]) ** 2 + (y - pos["y"]) ** 2)
                if d < 60:  # Node hit radius
                    return ref
        return None

    def _default_position(self, ref: str) -> Optional[Dict[str, float]]:
        """Get default position for a node based on index."""
        isps = self.network.get("isps", [])
        switches = self.network.get("switches", [])
        canvas_width = 720

        if ref.startswith("isp:"):
            isp_id = ref.split(":")[1]
            for i, isp in enumerate(isps):
                if isp["id"] == isp_id:
                    if len(isps) <= 1:
                        return {"x": canvas_width / 2, "y": 82}
                    padding = 100
                    x = padding + (i * (canvas_width - padding * 2)) / (len(isps) - 1)
                    return {"x": x, "y": 82}
        elif ref.startswith("switch:"):
            sw_id = ref.split(":")[1]
            for i, sw in enumerate(switches):
                if sw["id"] == sw_id:
                    lane_width = canvas_width / max(len(switches), 1)
                    x = i * lane_width + lane_width / 2
                    return {"x": clamp(x, 92, canvas_width - 92), "y": 250}
        return None

    def move_node(self, ref: str, x: float, y: float) -> dict:
        """
        Move a node to a new position.

        Args:
            ref: Node reference
            x: New X position
            y: New Y position

        Returns:
            Status response
        """
        if ref not in self.node_map:
            return {"status": "error", "message": "Node not found"}
        self.state.node_positions[ref] = {"x": x, "y": y}
        return {"status": "ok", "ref": ref, "position": {"x": x, "y": y}}

    def add_shape(self, shape_data: dict) -> dict:
        """
        Add a shape to the canvas.

        Args:
            shape_data: Shape properties (type, x, y, color, etc.)

        Returns:
            Status response with shape index
        """
        shape_type = shape_data.get("type", "")
        valid_types = {"rect", "circle", "line", "label"}
        if shape_type not in valid_types:
            return {"status": "error", "message": f"Invalid shape type: {shape_type}"}

        self.state.shapes.append(shape_data)
        return {"status": "ok", "index": len(self.state.shapes) - 1, "shape": shape_data}

    def clear_shapes(self) -> dict:
        """Clear all shapes."""
        self.state.shapes = []
        return {"status": "ok", "message": "All shapes cleared"}

    def delete_shape(self, index: int) -> dict:
        """Delete a shape by index."""
        if 0 <= index < len(self.state.shapes):
            self.state.shapes.pop(index)
            return {"status": "ok", "message": "Shape deleted"}
        return {"status": "error", "message": "Shape not found"}

    def set_zoom(self, level: float) -> dict:
        """Set zoom level."""
        level = max(0.5, min(1.8, level))
        self.state.zoom = level
        return {"status": "ok", "zoom": level}

    def get_state(self) -> dict:
        """Get the current tool state."""
        return self.state.to_dict()

    def get_full_state(self) -> dict:
        """Get complete state with all data for frontend."""
        return {
            "tool": self.state.to_dict(),
            "network": self.network,
        }

    def calculate_connection_path(self, source_ref: str, target_ref: str) -> Optional[dict]:
        """
        Calculate a visual path for a connection between two entities.

        Args:
            source_ref: Source reference
            target_ref: Target reference

        Returns:
            Path data or None if invalid
        """
        src_pos = self.state.node_positions.get(source_ref)
        tgt_pos = self.state.node_positions.get(target_ref)

        if not src_pos or not tgt_pos:
            return None

        # If source is a port, offset from its switch
        if source_ref.startswith("port:"):
            port_id = source_ref.split(":")[1]
            for sw in self.network.get("switches", []):
                for port in sw.get("ports", []):
                    if port["id"] == port_id:
                        sw_pos = self.state.node_positions.get("switch:" + sw["id"])
                        if sw_pos:
                            port_idx = sw["ports"].index(port)
                            src_pos = {"x": sw_pos["x"] - 40 + (port_idx % 8) * 12, "y": sw_pos["y"] + 45}
                        break

        if target_ref.startswith("port:"):
            port_id = target_ref.split(":")[1]
            for sw in self.network.get("switches", []):
                for port in sw.get("ports", []):
                    if port["id"] == port_id:
                        sw_pos = self.state.node_positions.get("switch:" + sw["id"])
                        if sw_pos:
                            port_idx = sw["ports"].index(port)
                            tgt_pos = {"x": sw_pos["x"] - 40 + (port_idx % 8) * 12, "y": sw_pos["y"] + 45}
                        break

        if not src_pos or not tgt_pos:
            return None

        dx = abs(tgt_pos["x"] - src_pos["x"])
        dy = abs(tgt_pos["y"] - src_pos["y"])
        curve = max(24, min(dx, dy) * 0.3)

        return {
            "type": "bezier",
            "start_x": src_pos["x"],
            "start_y": src_pos["y"],
            "end_x": tgt_pos["x"],
            "end_y": tgt_pos["y"],
            "curve": round(curve, 1),
        }

    def export_positions(self) -> Dict[str, Dict[str, float]]:
        """Export all node positions."""
        return dict(self.state.node_positions)

    def import_positions(self, positions: Dict[str, Dict[str, float]]):
        """Import node positions."""
        self.state.node_positions = dict(positions)

    def reset_layout(self):
        """Reset all positions to defaults."""
        self.state.node_positions = {}

    def get_port_positions(self, switch_ref: str) -> List[Dict[str, Any]]:
        """Get positions of all ports on a switch for rendering."""
        result = []
        if switch_ref not in self.node_map:
            return result
        sw = self.node_map[switch_ref]
        sw_pos = self.state.node_positions.get(switch_ref)
        if not sw_pos:
            return result

        ports = sw.get("ports", [])
        for i, port in enumerate(ports):
            result.append({
                "ref": "port:" + port["id"],
                "name": port["name"],
                "speed": port["speed"],
                "x": sw_pos["x"] - 40 + (i % 8) * 12,
                "y": sw_pos["y"] + 45,
            })
        return result


def clamp(value: float, min_val: float, max_val: float) -> float:
    """Clamp a value between min and max."""
    return max(min_val, min(max_val, value))


def create_controller(network_data: dict) -> ToolController:
    """Create a tool controller with network data."""
    return ToolController(network_data)


def get_tool_info(tool: str) -> dict:
    """Get information about a specific tool."""
    tool_info = {
        "select": {"name": "Select / Move", "description": "Select and drag nodes to reposition them", "cursor": "default"},
        "add-isp": {"name": "Add ISP", "description": "Click to add a new ISP circuit", "cursor": "copy"},
        "add-switch": {"name": "Add Switch", "description": "Click to add a new network switch", "cursor": "copy"},
        "add-node": {"name": "Add Node", "description": "Click to add a generic node", "cursor": "copy"},
        "add-port": {"name": "Add Port", "description": "Click on a switch to add ports", "cursor": "pointer"},
        "add-fiber-port": {"name": "Add Fiber Port", "description": "Click on a switch to add high-speed ports", "cursor": "pointer"},
        "connect-arrow": {"name": "WLAN Connection", "description": "Click source, then target for wireless link", "cursor": "pointer"},
        "connect-double": {"name": "Switch Connection", "description": "Create connection between two switches", "cursor": "pointer"},
        "connect-fiber-optic": {"name": "Fiber Connection", "description": "Create fiber optic connection", "cursor": "pointer"},
        "connect-optical": {"name": "Optical Fiber", "description": "Create optical fiber connection", "cursor": "pointer"},
        "shape-rect": {"name": "Rectangle", "description": "Draw a rectangle on the canvas", "cursor": "crosshair"},
        "shape-circle": {"name": "Circle", "description": "Draw a circle on the canvas", "cursor": "crosshair"},
        "shape-line": {"name": "Line", "description": "Draw a line on the canvas", "cursor": "crosshair"},
        "shape-label": {"name": "Label", "description": "Add text label on the canvas", "cursor": "text"},
    }
    return tool_info.get(tool, {"name": "Unknown", "description": "", "cursor": "default"})


def get_all_tool_info() -> dict:
    """Get information about all tools."""
    return {t.value: get_tool_info(t.value) for t in ToolType}