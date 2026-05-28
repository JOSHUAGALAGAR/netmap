"""
Tool Operations API Integration
Provides REST API endpoints and WebSocket handlers for tool control.
Bridges the ToolController with the web interface.
"""

from typing import Dict, Any, Optional, List
import json
from move_tool import ToolController, ToolType, Point, ConnectionMedium, NodeType
from tool_controls import ToolControls, TopologyManager, create_control_system
from enum import Enum


class OperationType(Enum):
    """Types of tool operations."""
    TOOL_ACTIVATE = "tool:activate"
    NODE_SELECT = "node:select"
    NODE_MOVE = "node:move"
    NODE_ADD = "node:add"
    CONNECTION_CREATE = "connection:create"
    CONNECTION_DELETE = "connection:delete"
    SHAPE_ADD = "shape:add"
    SHAPE_DELETE = "shape:delete"
    ZOOM_SET = "zoom:set"
    ZOOM_RESET = "zoom:reset"
    LAYOUT_RESET = "layout:reset"
    EXPORT = "export"
    IMPORT = "import"


class ToolOperationHandler:
    """Handles tool operations from API requests."""

    def __init__(self, controller: ToolController, controls: ToolControls):
        """
        Initialize handler.

        Args:
            controller: ToolController instance
            controls: ToolControls instance
        """
        self.controller = controller
        self.controls = controls
        self.operation_history: List[Dict[str, Any]] = []
        self.history_index = -1

    def handle_operation(
        self, operation: str, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Handle a tool operation.

        Args:
            operation: Operation type
            payload: Operation payload

        Returns:
            Result dictionary
        """
        try:
            op_type = OperationType(operation)

            if op_type == OperationType.TOOL_ACTIVATE:
                return self._handle_activate_tool(payload)
            elif op_type == OperationType.NODE_SELECT:
                return self._handle_select_node(payload)
            elif op_type == OperationType.NODE_MOVE:
                return self._handle_move_node(payload)
            elif op_type == OperationType.NODE_ADD:
                return self._handle_add_node(payload)
            elif op_type == OperationType.CONNECTION_CREATE:
                return self._handle_create_connection(payload)
            elif op_type == OperationType.CONNECTION_DELETE:
                return self._handle_delete_connection(payload)
            elif op_type == OperationType.SHAPE_ADD:
                return self._handle_add_shape(payload)
            elif op_type == OperationType.SHAPE_DELETE:
                return self._handle_delete_shape(payload)
            elif op_type == OperationType.ZOOM_SET:
                return self._handle_zoom_set(payload)
            elif op_type == OperationType.ZOOM_RESET:
                return self._handle_zoom_reset(payload)
            elif op_type == OperationType.LAYOUT_RESET:
                return self._handle_layout_reset(payload)
            elif op_type == OperationType.EXPORT:
                return self._handle_export(payload)
            elif op_type == OperationType.IMPORT:
                return self._handle_import(payload)
            else:
                return {"error": f"Unknown operation: {operation}"}

        except ValueError as e:
            return {"error": f"Invalid operation: {e}"}
        except Exception as e:
            return {"error": f"Operation failed: {str(e)}"}

    def _handle_activate_tool(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle tool activation."""
        tool_name = payload.get("tool", "select")
        try:
            tool = ToolType(tool_name)
            self.controls.activate_tool(tool)
            return {
                "success": True,
                "tool": tool.value,
                "info": self._get_tool_info(tool),
            }
        except ValueError:
            return {"error": f"Unknown tool: {tool_name}"}

    def _handle_select_node(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle node selection."""
        node_ref = payload.get("node")
        multi = payload.get("multi", False)
        
        if not node_ref:
            self.controller.clear_selection()
            return {"success": True, "selected": []}

        if multi:
            self.controller.select_node(node_ref, multi_select=True)
        else:
            self.controller.clear_selection()
            self.controller.select_node(node_ref)

        return {"success": True, "selected": self.controller.selected_nodes}

    def _handle_move_node(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle node movement."""
        node_ref = payload.get("node")
        x = payload.get("x")
        y = payload.get("y")
        relative = payload.get("relative", False)

        if not node_ref or x is None or y is None:
            return {"error": "Missing required fields: node, x, y"}

        pos = Point(x, y)
        success = False

        if relative:
            success = self.controller.move_node_relative(node_ref, pos)
        else:
            success = self.controller.move_node(node_ref, pos)

        if success and node_ref in self.controller.nodes:
            node = self.controller.nodes[node_ref]
            return {
                "success": True,
                "node": node_ref,
                "position": {"x": node.position.x, "y": node.position.y},
            }

        return {"error": "Failed to move node"}

    def _handle_add_node(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle node addition."""
        node_id = payload.get("id", self._generate_id())
        kind_str = payload.get("kind", "switch")
        title = payload.get("title", "New Node")
        meta = payload.get("meta", "")
        x = payload.get("x", 500)
        y = payload.get("y", 300)
        port_count = payload.get("port_count", 0)

        try:
            kind = NodeType(kind_str)
        except ValueError:
            return {"error": f"Unknown node type: {kind_str}"}

        pos = Point(x, y)
        node = self.controller.add_node(node_id, kind, title, meta, pos, port_count)

        return {
            "success": True,
            "node": {
                "id": node.id,
                "ref": node.ref,
                "kind": node.kind.value,
                "title": node.title,
                "position": {"x": node.position.x, "y": node.position.y},
            },
        }

    def _handle_create_connection(
        self, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Handle connection creation."""
        source = payload.get("source")
        target = payload.get("target")
        medium = payload.get("medium", "fiber")
        label = payload.get("label", "")
        bandwidth = payload.get("bandwidth", "")

        if not source or not target:
            return {"error": "Missing source or target"}

        try:
            medium_enum = ConnectionMedium(medium)
        except ValueError:
            return {"error": f"Unknown medium: {medium}"}

        conn_id = payload.get("id", self._generate_id())
        conn = self.controller.create_connection(
            conn_id, source, target, medium_enum, label, bandwidth
        )

        if conn:
            return {
                "success": True,
                "connection": {
                    "id": conn.id,
                    "source": conn.source,
                    "target": conn.target,
                    "medium": conn.medium.value,
                    "label": conn.label,
                },
            }

        return {"error": "Failed to create connection"}

    def _handle_delete_connection(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle connection deletion."""
        conn_id = payload.get("id")

        if not conn_id:
            return {"error": "Missing connection id"}

        success = self.controller.delete_connection(conn_id)
        return {"success": success}

    def _handle_add_shape(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle shape addition."""
        shape_type = payload.get("type")
        x = payload.get("x", 0)
        y = payload.get("y", 0)
        color = payload.get("color", "")

        if not shape_type:
            return {"error": "Missing shape type"}

        pos = Point(x, y)
        kwargs = {k: v for k, v in payload.items() if k not in ["type", "x", "y"]}

        shape = self.controller.add_shape(shape_type, pos, **kwargs)

        return {
            "success": True,
            "shape": {
                "type": shape.type,
                "x": shape.x,
                "y": shape.y,
                "color": shape.color,
            },
        }

    def _handle_delete_shape(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle shape deletion."""
        index = payload.get("index")

        if index is None:
            return {"error": "Missing shape index"}

        success = self.controller.delete_shape(index)
        return {"success": success}

    def _handle_zoom_set(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle zoom setting."""
        level = payload.get("level", 1.0)
        actual_level = self.controller.set_zoom(level)
        return {"success": True, "zoom": actual_level}

    def _handle_zoom_reset(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle zoom reset."""
        zoom = self.controller.reset_zoom()
        return {"success": True, "zoom": zoom}

    def _handle_layout_reset(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle layout reset."""
        self.controller.reset_layout()
        return {"success": True}

    def _handle_export(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle state export."""
        state = self.controller.export_state()
        return {"success": True, "data": state}

    def _handle_import(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle state import."""
        data = payload.get("data")
        if not data:
            return {"error": "Missing data"}

        success = self.controller.import_state(data)
        return {"success": success}

    def _get_tool_info(self, tool: ToolType) -> Dict[str, str]:
        """Get tool information."""
        from move_tool import get_tool_info
        return get_tool_info(tool)

    def _generate_id(self) -> str:
        """Generate a unique ID."""
        import uuid
        return str(uuid.uuid4())[:12]


class ToolStateManager:
    """Manages tool state persistence and recovery."""

    def __init__(self):
        """Initialize state manager."""
        self.saved_states: Dict[str, Dict[str, Any]] = {}
        self.current_state_name = "default"

    def save_state(
        self, name: str, controller: ToolController
    ) -> None:
        """
        Save current controller state.

        Args:
            name: State name
            controller: ToolController instance
        """
        self.saved_states[name] = controller.export_state()
        self.current_state_name = name

    def load_state(
        self, name: str, controller: ToolController
    ) -> bool:
        """
        Load saved state.

        Args:
            name: State name
            controller: ToolController instance

        Returns:
            True if state was loaded
        """
        if name not in self.saved_states:
            return False

        controller.import_state(self.saved_states[name])
        self.current_state_name = name
        return True

    def list_states(self) -> List[str]:
        """List all saved state names."""
        return list(self.saved_states.keys())

    def delete_state(self, name: str) -> bool:
        """Delete saved state."""
        if name in self.saved_states:
            del self.saved_states[name]
            return True
        return False

    def export_to_json(self) -> str:
        """Export all states as JSON."""
        return json.dumps(self.saved_states, indent=2)

    def import_from_json(self, json_data: str) -> bool:
        """Import states from JSON."""
        try:
            self.saved_states = json.loads(json_data)
            return True
        except json.JSONDecodeError:
            return False


class ToolAPIService:
    """
    Complete API service for tool operations.
    Can be integrated with Flask or other web frameworks.
    """

    def __init__(self):
        """Initialize API service."""
        controller, controls, topology = create_control_system()
        self.controller = controller
        self.controls = controls
        self.topology = topology
        self.handler = ToolOperationHandler(controller, controls)
        self.state_manager = ToolStateManager()

    def process_request(
        self, method: str, path: str, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Process API request.

        Args:
            method: HTTP method (GET, POST, DELETE)
            path: API path
            payload: Request payload

        Returns:
            Response dictionary
        """
        parts = path.strip("/").split("/")

        if method == "POST":
            if path.startswith("/api/tools/operate"):
                operation = payload.get("operation")
                return self.handler.handle_operation(operation, payload)

            elif path.startswith("/api/tools/save-state"):
                name = payload.get("name", "default")
                self.state_manager.save_state(name, self.controller)
                return {"success": True, "state": name}

            elif path.startswith("/api/tools/load-state"):
                name = payload.get("name", "default")
                success = self.state_manager.load_state(name, self.controller)
                return {"success": success}

        elif method == "GET":
            if path.startswith("/api/tools/state"):
                return {"success": True, "state": self.controller.export_state()}

            elif path.startswith("/api/tools/info"):
                return {
                    "tools": [t.value for t in ToolType],
                    "zoom": self.controller.zoom_level,
                    "nodes": len(self.controller.nodes),
                    "connections": len(self.controller.connections),
                }

            elif path.startswith("/api/tools/list-states"):
                return {
                    "states": self.state_manager.list_states(),
                    "current": self.state_manager.current_state_name,
                }

        elif method == "DELETE":
            if path.startswith("/api/tools/state"):
                name = payload.get("name", "default")
                success = self.state_manager.delete_state(name)
                return {"success": success}

        return {"error": "Unknown request"}

    def get_tool_status(self) -> Dict[str, Any]:
        """Get complete tool status."""
        return {
            "active_tool": self.controller.active_tool.value,
            "zoom": self.controller.zoom_level,
            "nodes_count": len(self.controller.nodes),
            "connections_count": len(self.controller.connections),
            "selected_nodes": self.controller.selected_nodes,
            "shapes_count": len(self.controller.shapes),
            "connectivity": self.topology.get_connectivity_info(),
        }


# Quick start helper
def create_api_service() -> ToolAPIService:
    """Create and return a complete API service."""
    return ToolAPIService()
