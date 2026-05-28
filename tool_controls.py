"""
Advanced Tool Controls and Interactions
Handles complex tool behaviors, drag operations, and topology interactions.
"""

from typing import Optional, Tuple, List, Dict, Any, Callable
from dataclasses import dataclass
from move_tool import (
    ToolController, ToolType, Point, ConnectionMedium, NodeType,
    ToolValidator, NodePositionHelper, get_tool_info
)
import json
import uuid
from enum import Enum


class DragMode(Enum):
    """Drag operation modes."""
    NONE = "none"
    NODE = "node"
    SHAPE_START = "shape_start"
    SHAPE_END = "shape_end"


@dataclass
class DragState:
    """Represents current drag operation state."""
    mode: DragMode
    source_ref: Optional[str] = None
    start_pos: Optional[Point] = None
    current_pos: Optional[Point] = None
    offset: Point = None

    def __post_init__(self):
        if self.offset is None:
            self.offset = Point(0, 0)


class ToolControls:
    """Advanced controls for tool interactions."""

    def __init__(self, controller: ToolController):
        """
        Initialize tool controls.

        Args:
            controller: ToolController instance
        """
        self.controller = controller
        self.drag_state = DragState(DragMode.NONE)
        self.connection_preview: Optional[Dict[str, Any]] = None
        self.snap_grid = False
        self.snap_size = 10
        self.multi_select_mode = False
        self.listeners: Dict[str, List[Callable]] = {
            "node_moved": [],
            "node_selected": [],
            "connection_created": [],
            "tool_changed": [],
            "zoom_changed": [],
            "shape_added": [],
        }

    def register_listener(self, event: str, callback: Callable) -> None:
        """
        Register event listener.

        Args:
            event: Event name
            callback: Callback function
        """
        if event not in self.listeners:
            self.listeners[event] = []
        self.listeners[event].append(callback)

    def emit(self, event: str, data: Any = None) -> None:
        """
        Emit event to all listeners.

        Args:
            event: Event name
            data: Event data
        """
        if event in self.listeners:
            for callback in self.listeners[event]:
                try:
                    callback(data)
                except Exception as e:
                    print(f"Error in event listener for {event}: {e}")

    def handle_pointer_down(
        self, pos: Point, button: int = 0, shift: bool = False
    ) -> bool:
        """
        Handle pointer down event.

        Args:
            pos: Pointer position
            button: Mouse button (0=left, 1=middle, 2=right)
            shift: Shift key pressed

        Returns:
            True if event was handled
        """
        if button != 0:
            return False

        tool = self.controller.get_active_tool()

        # Handle select/move tool
        if tool == ToolType.SELECT:
            return self._handle_select_down(pos, shift)

        # Handle connection tools
        if tool.value.startswith("connect-"):
            return self._handle_connection_down(pos)

        # Handle shape tools
        if tool.value.startswith("shape-"):
            return self._handle_shape_start(pos)

        return False

    def handle_pointer_move(self, pos: Point) -> bool:
        """
        Handle pointer move event.

        Args:
            pos: Pointer position

        Returns:
            True if event was handled
        """
        if self.drag_state.mode == DragMode.NODE:
            return self._handle_node_drag(pos)

        if self.drag_state.mode == DragMode.SHAPE_START:
            return self._handle_shape_preview(pos)

        tool = self.controller.get_active_tool()
        if tool.value.startswith("connect-"):
            # Update connection preview
            if self.controller.connection_source:
                source = self.controller.nodes.get(
                    self.controller.connection_source
                )
                if source:
                    path = self.controller.calculate_connection_path(
                        self.controller.connection_source, ""
                    )
                    self.connection_preview = {
                        "type": "preview",
                        "from": source.position,
                        "to": pos,
                    }

        return False

    def handle_pointer_up(self, pos: Point) -> bool:
        """
        Handle pointer up event.

        Args:
            pos: Pointer position

        Returns:
            True if event was handled
        """
        handled = False

        if self.drag_state.mode == DragMode.NODE:
            handled = self._handle_node_drag_end(pos)

        if self.drag_state.mode == DragMode.SHAPE_START:
            handled = self._handle_shape_end(pos)

        self.drag_state = DragState(DragMode.NONE)
        return handled

    def activate_tool(self, tool: ToolType) -> bool:
        """
        Activate a tool.

        Args:
            tool: Tool to activate

        Returns:
            True if tool was activated
        """
        if self.controller.set_active_tool(tool):
            self.emit("tool_changed", {"tool": tool.value})
            return True
        return False

    def move_selected_nodes(self, delta: Point) -> int:
        """
        Move all selected nodes by delta.

        Args:
            delta: Offset to apply

        Returns:
            Number of nodes moved
        """
        if not self.controller.selected_nodes:
            return 0

        count = 0
        for node_ref in self.controller.selected_nodes:
            snapped_delta = self._apply_snap(delta)
            if self.controller.move_node_relative(node_ref, snapped_delta):
                count += 1

        if count > 0:
            self.emit("node_moved", {"nodes": self.controller.selected_nodes})

        return count

    def quick_connect(
        self, source_ref: str, target_ref: str, medium: str = "fiber"
    ) -> bool:
        """
        Quickly create a connection.

        Args:
            source_ref: Source node reference
            target_ref: Target node reference
            medium: Connection medium (fiber/wlan)

        Returns:
            True if connection was created
        """
        is_valid, error = ToolValidator.validate_connection(
            source_ref, target_ref
        )
        if not is_valid:
            return False

        try:
            medium_enum = ConnectionMedium(medium)
        except ValueError:
            return False

        connection_id = str(uuid.uuid4())[:12]
        conn = self.controller.create_connection(
            connection_id,
            source_ref,
            target_ref,
            medium_enum,
        )

        if conn:
            self.emit("connection_created", {
                "connection": {
                    "id": conn.id,
                    "source": conn.source,
                    "target": conn.target,
                    "medium": conn.medium.value,
                }
            })
            return True

        return False

    def add_shape_with_size(
        self,
        shape_type: str,
        pos: Point,
        width: Optional[float] = None,
        height: Optional[float] = None,
        color: str = "",
    ) -> bool:
        """
        Add shape with specified size.

        Args:
            shape_type: Type of shape
            pos: Position
            width: Width (for rect)
            height: Height (for rect)
            color: Color

        Returns:
            True if shape was added
        """
        kwargs = {"color": color}
        if width is not None:
            kwargs["width"] = width
        if height is not None:
            kwargs["height"] = height

        shape = self.controller.add_shape(shape_type, pos, **kwargs)
        self.emit("shape_added", {"shape": {
            "type": shape.type,
            "x": shape.x,
            "y": shape.y,
        }})
        return True

    def undo_last_shape(self) -> bool:
        """Delete the last added shape."""
        if self.controller.shapes:
            self.controller.delete_shape(len(self.controller.shapes) - 1)
            return True
        return False

    def set_snap_grid(self, enabled: bool, size: int = 10) -> None:
        """
        Enable/disable snap to grid.

        Args:
            enabled: Enable snap grid
            size: Grid size in pixels
        """
        self.snap_grid = enabled
        self.snap_size = size

    def pan_view(self, delta: Point) -> None:
        """
        Pan the view (move all nodes).

        Args:
            delta: Pan amount
        """
        for node_ref in self.controller.nodes:
            self.controller.move_node_relative(node_ref, delta)

    def center_view(self) -> Point:
        """
        Center view on all nodes.

        Returns:
            Center point
        """
        if not self.controller.nodes:
            return Point(0, 0)

        bounds = self.controller.get_topology_bounds()
        center = Point(
            (bounds[0] + bounds[2]) / 2,
            (bounds[1] + bounds[3]) / 2,
        )
        return center

    def select_all(self) -> int:
        """
        Select all nodes.

        Returns:
            Number of nodes selected
        """
        for node_ref in self.controller.nodes:
            self.controller.select_node(node_ref, multi_select=True)
        return len(self.controller.selected_nodes)

    def delete_selected(self) -> int:
        """
        Delete all selected nodes and their connections.

        Returns:
            Number of nodes deleted
        """
        count = len(self.controller.selected_nodes)
        for node_ref in self.controller.selected_nodes[:]:
            # Delete connections involving this node
            connections = self.controller.get_connections_for_node(node_ref)
            for conn in connections:
                self.controller.delete_connection(conn.id)

            # Delete node
            if node_ref in self.controller.nodes:
                del self.controller.nodes[node_ref]

        self.controller.clear_selection()
        return count

    # Private helper methods

    def _handle_select_down(self, pos: Point, shift: bool) -> bool:
        """Handle select tool pointer down."""
        # Check if clicking on a node
        node_ref = self.controller.get_node_at_position(pos, hit_radius=50)

        if node_ref:
            if not shift:
                self.controller.clear_selection()
            self.controller.select_node(node_ref, multi_select=shift)
            self.emit("node_selected", {"node": node_ref})

            # Start drag
            if node_ref in self.controller.nodes:
                node = self.controller.nodes[node_ref]
                self.drag_state = DragState(
                    mode=DragMode.NODE,
                    source_ref=node_ref,
                    start_pos=pos,
                    current_pos=pos,
                    offset=Point(node.position.x - pos.x, node.position.y - pos.y),
                )
                return True
        else:
            if not shift:
                self.controller.clear_selection()

        return False

    def _handle_node_drag(self, pos: Point) -> bool:
        """Handle node drag movement."""
        if self.drag_state.source_ref not in self.controller.nodes:
            return False

        self.drag_state.current_pos = pos
        new_pos = Point(
            pos.x + self.drag_state.offset.x,
            pos.y + self.drag_state.offset.y,
        )

        snapped_pos = self._apply_snap_to_point(new_pos)
        self.controller.move_node(self.drag_state.source_ref, snapped_pos)
        return True

    def _handle_node_drag_end(self, pos: Point) -> bool:
        """Handle node drag end."""
        if self.drag_state.source_ref:
            self.emit("node_moved", {"node": self.drag_state.source_ref})
            return True
        return False

    def _handle_connection_down(self, pos: Point) -> bool:
        """Handle connection tool pointer down."""
        # Check for node or port at position
        node_ref = self.controller.get_node_at_position(pos, hit_radius=50)
        port_result = self.controller.get_port_at_position(pos)

        target_ref = None
        if port_result:
            switch_ref, port_id = port_result
            target_ref = f"port:{port_id}"
        elif node_ref:
            target_ref = node_ref

        if not target_ref:
            return False

        if not self.controller.connection_source:
            # Set source
            self.controller.connection_source = target_ref
            return True
        else:
            # Set target and create connection
            source = self.controller.connection_source
            if target_ref == source:
                self.controller.connection_source = None
                return False

            tool = self.controller.get_active_tool()
            medium = "wlan" if tool == ToolType.CONNECT_ARROW else "fiber"

            success = self.quick_connect(source, target_ref, medium)
            self.controller.connection_source = None
            return success

    def _handle_shape_start(self, pos: Point) -> bool:
        """Handle shape tool start."""
        tool = self.controller.get_active_tool()

        if tool == ToolType.SHAPE_LABEL:
            # For labels, just add immediately
            self.controller.add_shape("label", pos, text="New Label", color="#1f2428")
            return True

        if tool == ToolType.SHAPE_LINE:
            # For lines, wait for second click
            self.drag_state = DragState(
                mode=DragMode.SHAPE_START,
                start_pos=pos,
                current_pos=pos,
            )
            return True

        # For rect and circle, let user specify size via dialog
        return False

    def _handle_shape_preview(self, pos: Point) -> bool:
        """Handle shape preview during drawing."""
        self.drag_state.current_pos = pos
        return True

    def _handle_shape_end(self, pos: Point) -> bool:
        """Handle shape tool end."""
        tool = self.controller.get_active_tool()

        if tool == ToolType.SHAPE_LINE:
            start = self.drag_state.start_pos
            color = "#b84a62"  # Default line color
            self.controller.add_shape(
                "line",
                start,
                x2=pos.x,
                y2=pos.y,
                color=color,
            )
            self.emit("shape_added", {
                "type": "line",
                "x1": start.x,
                "y1": start.y,
                "x2": pos.x,
                "y2": pos.y,
            })
            return True

        return False

    def _apply_snap(self, delta: Point) -> Point:
        """Apply snap to grid for delta movement."""
        if not self.snap_grid:
            return delta

        return Point(
            round(delta.x / self.snap_size) * self.snap_size,
            round(delta.y / self.snap_size) * self.snap_size,
        )

    def _apply_snap_to_point(self, point: Point) -> Point:
        """Apply snap to grid for absolute point."""
        if not self.snap_grid:
            return point

        return Point(
            round(point.x / self.snap_size) * self.snap_size,
            round(point.y / self.snap_size) * self.snap_size,
        )


class TopologyManager:
    """Manages topology operations and layout."""

    def __init__(self, controller: ToolController):
        """
        Initialize topology manager.

        Args:
            controller: ToolController instance
        """
        self.controller = controller
        self.auto_layout_enabled = True
        self.layout_type = "hierarchical"  # hierarchical, circular, force-directed

    def auto_layout_nodes(self) -> None:
        """Perform automatic layout of all nodes."""
        isps = [
            (ref, node) for ref, node in self.controller.nodes.items()
            if node.kind == NodeType.ISP
        ]
        switches = [
            (ref, node) for ref, node in self.controller.nodes.items()
            if node.kind == NodeType.SWITCH
        ]

        if self.layout_type == "hierarchical":
            self._layout_hierarchical(isps, switches)

    def _layout_hierarchical(
        self, isps: List[Tuple[str, Any]], switches: List[Tuple[str, Any]]
    ) -> None:
        """Layout nodes hierarchically (ISPs on top, switches below)."""
        canvas_width = 1000
        isp_positions = NodePositionHelper.create_isp_layout(len(isps), canvas_width)
        switch_positions = NodePositionHelper.create_switch_layout(
            len(switches), canvas_width
        )

        for (ref, node), pos in zip(isps, isp_positions):
            self.controller.move_node(ref, pos)

        for (ref, node), pos in zip(switches, switch_positions):
            self.controller.move_node(ref, pos)

    def get_node_clusters(self) -> Dict[str, List[str]]:
        """
        Get clusters of connected nodes.

        Returns:
            Dictionary mapping cluster ID to list of node references
        """
        clusters = {}
        visited = set()

        for start_ref in self.controller.nodes:
            if start_ref in visited:
                continue

            cluster = self._trace_cluster(start_ref, visited)
            if cluster:
                cluster_id = str(len(clusters))
                clusters[cluster_id] = cluster

        return clusters

    def _trace_cluster(
        self, start_ref: str, visited: set
    ) -> List[str]:
        """Trace connected component starting from a node."""
        cluster = []
        stack = [start_ref]

        while stack:
            ref = stack.pop()
            if ref in visited:
                continue

            visited.add(ref)
            cluster.append(ref)

            # Add connected nodes
            connections = self.controller.get_connections_for_node(ref)
            for conn in connections:
                other = (
                    conn.target
                    if conn.source == ref
                    else conn.source
                )
                if other not in visited:
                    stack.append(other)

        return cluster

    def get_connectivity_info(self) -> Dict[str, Any]:
        """Get connectivity information about the topology."""
        node_count = len(self.controller.nodes)
        connection_count = len(self.controller.connections)
        clusters = self.get_node_clusters()

        return {
            "nodes": node_count,
            "connections": connection_count,
            "clusters": len(clusters),
            "density": (
                (2 * connection_count) / (node_count * (node_count - 1))
                if node_count > 1
                else 0
            ),
        }


# Integration helper
def create_control_system(
    network_data: Optional[Dict[str, Any]] = None,
) -> Tuple[ToolController, ToolControls, TopologyManager]:
    """
    Create a complete control system.

    Args:
        network_data: Optional network data to load

    Returns:
        Tuple of (controller, controls, topology_manager)
    """
    controller = ToolController()
    controls = ToolControls(controller)
    topology = TopologyManager(controller)

    if network_data:
        try:
            controller.import_state(network_data)
        except Exception as e:
            print(f"Error loading network data: {e}")

    return controller, controls, topology
