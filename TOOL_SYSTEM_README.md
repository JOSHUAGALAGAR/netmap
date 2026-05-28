# Network Mapper Tool System Documentation

## Overview

The move_tool.py system provides a complete, fully-functional toolset for controlling and managing the network topology in the Network Mapper application. It enables:

- **Node Management**: Add, move, select, and manage network nodes (ISPs, Switches, Ports)
- **Connection Control**: Create and manage connections between nodes with different mediums
- **Shape Drawing**: Draw rectangles, circles, lines, and labels on the canvas
- **Zoom Control**: Dynamic zoom in/out with bounds checking
- **Tool Activation**: Switch between different editing tools
- **State Management**: Save, load, and manage application states
- **API Integration**: RESTful API endpoints for all operations

## Architecture

### Core Modules

#### 1. **move_tool.py** - Core Tool Controller
Main controller for all tool operations.

```python
from move_tool import ToolController, ToolType, Point, ConnectionMedium, NodeType
```

**Key Classes:**
- `ToolController`: Main controller managing nodes, connections, and state
- `ToolType`: Enum of available tools
- `ConnectionMedium`: Fiber/WLAN connection types
- `NodeType`: ISP/Switch/Port node types
- `Point`: 2D coordinate with distance/movement calculations
- `Node`: Represents network nodes with position and metadata
- `Connection`: Represents connections between nodes
- `Shape`: Represents drawable shapes

**Key Methods:**
```python
controller = ToolController()

# Node operations
node = controller.add_node(id, kind, title, meta, position, port_count)
controller.move_node(node_ref, new_position)
controller.move_node_relative(node_ref, delta)
node_ref = controller.get_node_at_position(position, hit_radius)

# Selection
controller.select_node(node_ref, multi_select=False)
controller.deselect_node(node_ref)
controller.clear_selection()

# Connections
connection = controller.create_connection(id, source, target, medium, label, bandwidth)
controller.delete_connection(connection_id)
connections = controller.get_connections_for_node(node_ref)

# Shapes
shape = controller.add_shape(type, position, **kwargs)
controller.delete_shape(index)
controller.clear_shapes()

# Zoom
controller.set_zoom(level)  # 0.5 to 1.8
controller.zoom_in()
controller.zoom_out()
controller.reset_zoom()

# State
state = controller.export_state()
controller.import_state(state)
```

#### 2. **tool_controls.py** - Advanced Controls
High-level control interface with event handling.

```python
from tool_controls import ToolControls, TopologyManager, create_control_system
```

**Key Classes:**
- `ToolControls`: Advanced control operations with event system
- `DragState`: Represents current drag operation
- `TopologyManager`: Manages topology layout and analysis

**Key Methods:**
```python
controls = ToolControls(controller)

# Event system
controls.register_listener("node_moved", callback)
controls.emit("tool_changed", data)

# Tool activation
controls.activate_tool(ToolType.SELECT)

# Node movement
controls.move_selected_nodes(delta)

# Quick operations
controls.quick_connect(source_ref, target_ref, medium)
controls.add_shape_with_size(type, pos, width, height, color)

# Batch operations
count = controls.select_all()
count = controls.delete_selected()

# View control
controls.pan_view(delta)
center = controls.center_view()
controls.set_snap_grid(enabled, size)

# Topology
topology.auto_layout_nodes()
clusters = topology.get_node_clusters()
info = topology.get_connectivity_info()
```

#### 3. **tool_api.py** - API Integration
REST API integration for web interface.

```python
from tool_api import ToolAPIService, ToolOperationHandler, ToolStateManager
```

**Key Classes:**
- `ToolAPIService`: Complete API service
- `ToolOperationHandler`: Handles individual operations
- `ToolStateManager`: Manages state persistence
- `OperationType`: Enum of API operations

**API Endpoints:**

```python
service = ToolAPIService()

# Process requests
result = service.process_request(method, path, payload)

# Supported operations
{
    "operation": "tool:activate",
    "tool": "select"
}

{
    "operation": "node:move",
    "node": "switch:123",
    "x": 200,
    "y": 150,
    "relative": False
}

{
    "operation": "connection:create",
    "source": "isp:1",
    "target": "switch:1",
    "medium": "fiber",
    "label": "Upstream"
}

{
    "operation": "shape:add",
    "type": "rect",
    "x": 100,
    "y": 100,
    "width": 200,
    "height": 150,
    "color": "#177e75"
}

{
    "operation": "zoom:set",
    "level": 1.2
}
```

## Tools Reference

### Selection & Movement Tool
```
Type: select
Description: Select nodes and drag to move them
Cursor: default
```

### Node Addition Tools
```
Type: add-isp
Description: Click to add ISP node
Cursor: copy

Type: add-switch
Description: Click to add Switch node
Cursor: copy

Type: add-node
Description: Click to add generic node
Cursor: copy
```

### Port Tools
```
Type: add-port
Description: Click on switch to add ports
Cursor: pointer

Type: add-fiber-port
Description: Click on switch to add high-speed ports
Cursor: pointer
```

### Connection Tools
```
Type: connect-arrow
Description: Create WLAN connection
Cursor: pointer

Type: connect-double
Description: Create switch-to-switch connection
Cursor: pointer

Type: connect-fiber
Description: Create fiber optic connection
Cursor: pointer

Type: connect-optical
Description: Create optical fiber connection
Cursor: pointer
```

### Shape Tools
```
Type: shape-rect
Description: Draw rectangle
Cursor: crosshair

Type: shape-circle
Description: Draw circle
Cursor: crosshair

Type: shape-line
Description: Draw line
Cursor: crosshair

Type: shape-label
Description: Add text label
Cursor: text
```

## Usage Examples

### Basic Node Management
```python
from move_tool import ToolController, Point, NodeType, ConnectionMedium

# Create controller
controller = ToolController()

# Add ISP
isp = controller.add_node(
    "isp1",
    NodeType.ISP,
    "PLDT Primary",
    "DIA Circuit",
    Point(100, 50)
)

# Add switches
sw1 = controller.add_node(
    "sw1",
    NodeType.SWITCH,
    "Core Switch",
    "Location A",
    Point(200, 250),
    port_count=8
)

sw2 = controller.add_node(
    "sw2",
    NodeType.SWITCH,
    "Edge Switch",
    "Location B",
    Point(400, 250),
    port_count=5
)

# Move node
controller.move_node(sw1.ref, Point(300, 300))

# Select and move together
controller.select_node(sw1.ref)
controller.select_node(sw2.ref, multi_select=True)
```

### Creating Connections
```python
# Create fiber connection
fiber_conn = controller.create_connection(
    "conn1",
    isp.ref,
    sw1.ref,
    ConnectionMedium.FIBER,
    label="Upstream Link",
    bandwidth="10Gbps"
)

# Create WLAN connection
wlan_conn = controller.create_connection(
    "conn2",
    sw1.ref,
    sw2.ref,
    ConnectionMedium.WLAN,
    label="Wireless Backup"
)

# Get node connections
connections = controller.get_connections_for_node(sw1.ref)
for conn in connections:
    print(f"{conn.source} -> {conn.target} ({conn.medium.value})")
```

### Drawing Shapes
```python
# Add rectangle
rect = controller.add_shape(
    "rect",
    Point(100, 100),
    width=200,
    height=150,
    color="#177e75"
)

# Add circle
circle = controller.add_shape(
    "circle",
    Point(500, 300),
    radius=75,
    color="#c47a21"
)

# Add line
line = controller.add_shape(
    "line",
    Point(50, 50),
    x2=400,
    y2=400,
    color="#b84a62"
)

# Add label
label = controller.add_shape(
    "label",
    Point(250, 400),
    text="Datacentre Area",
    color="#1f2428",
    font_size=16
)
```

### Zoom Operations
```python
# Set zoom level
controller.set_zoom(1.5)  # 150%

# Zoom in/out
controller.zoom_in()    # +10%
controller.zoom_out()   # -10%

# Reset to 100%
controller.reset_zoom()

# Check bounds
print(controller.zoom_level)   # Current zoom
print(controller.zoom_min)     # 0.5
print(controller.zoom_max)     # 1.8
```

### Advanced Control Features
```python
from tool_controls import create_control_system

controller, controls, topology = create_control_system()

# Register event listeners
def on_node_moved(data):
    print(f"Nodes moved: {data['nodes']}")

controls.register_listener("node_moved", on_node_moved)

# Tool activation with info
controls.activate_tool(ToolType.ADD_SWITCH)

# Snap to grid
controls.set_snap_grid(enabled=True, size=20)

# Select all nodes
count = controls.select_all()

# Move selected nodes
controls.move_selected_nodes(Point(50, 50))

# Quick connection
controls.quick_connect(
    source_ref="switch:sw1",
    target_ref="switch:sw2",
    medium="fiber"
)

# Topology analysis
info = topology.get_connectivity_info()
# Returns: {nodes, connections, clusters, density}
```

### State Management
```python
from tool_api import ToolStateManager

manager = ToolStateManager()

# Save current state
manager.save_state("checkpoint1", controller)

# Modify state
controller.nodes.clear()

# Load saved state
manager.load_state("checkpoint1", controller)

# List saved states
states = manager.list_states()

# Export/Import JSON
json_data = manager.export_to_json()
manager.import_from_json(json_data)
```

### API Integration
```python
from tool_api import ToolAPIService

service = ToolAPIService()

# Activate tool via API
result = service.process_request("POST", "/api/tools/operate", {
    "operation": "tool:activate",
    "tool": "add-switch"
})

# Add node via API
result = service.process_request("POST", "/api/tools/operate", {
    "operation": "node:add",
    "kind": "switch",
    "title": "New Switch",
    "meta": "Location A",
    "x": 200,
    "y": 150,
    "port_count": 8
})

# Create connection via API
result = service.process_request("POST", "/api/tools/operate", {
    "operation": "connection:create",
    "source": "isp:isp1",
    "target": "switch:sw1",
    "medium": "fiber",
    "label": "Link 1",
    "bandwidth": "10Gbps"
})

# Get tool status
status = service.get_tool_status()
# Returns: {active_tool, zoom, nodes_count, connections_count, selected_nodes, ...}
```

## Data Model

### Node Reference Format
```
"isp:node_id"      # ISP node
"switch:node_id"   # Switch node
"port:port_id"     # Port reference
```

### Position Format
```python
Point(x=100.0, y=200.0)
# Methods: distance_to(), move(), clamp()
```

### Connection Medium
```
"fiber"  # Fiber optic connection
"wlan"   # Wireless connection
```

### Shape Types
```
"rect"    # Rectangle with width/height
"circle"  # Circle with radius
"line"    # Line with x2/y2 endpoints
"label"   # Text label
```

## Event System

The control system emits events for UI updates:

```python
# Available events
"node_moved"         # Node position changed
"node_selected"      # Node selection changed
"connection_created" # New connection created
"tool_changed"       # Active tool changed
"zoom_changed"       # Zoom level changed
"shape_added"        # Shape added to canvas
```

## Validation

The system includes built-in validation:

```python
from move_tool import ToolValidator

# Validate connections
is_valid, error = ToolValidator.validate_connection(
    source_ref="isp:1",
    target_ref="switch:2"
)

# Validate positions
is_valid, error = ToolValidator.validate_node_position(
    position=Point(500, 300),
    canvas_width=1000,
    canvas_height=600
)

# Validate shapes
is_valid, error = ToolValidator.validate_shape(
    "rect",
    width=100,
    height=50
)
```

## Helpers

### Node Position Helper
```python
from move_tool import NodePositionHelper

# Calculate spread position for ISPs
pos = NodePositionHelper.spread_position(
    index=0,
    total=5,
    width=1000,
    padding=100
)

# Create ISP layout
isp_positions = NodePositionHelper.create_isp_layout(
    count=3,
    width=1000
)

# Create switch layout
switch_positions = NodePositionHelper.create_switch_layout(
    count=4,
    width=1000,
    height=250
)
```

## Performance Considerations

- **Hit Detection**: Default radius of 50px for nodes, 12px for ports
- **Bounds Checking**: Prevents nodes from moving outside 70px padding
- **Snap Grid**: Optional grid snapping to improve alignment
- **Multi-select**: Efficient batch operations on selected nodes
- **Connection Caching**: Bezier curve calculations cached per path

## Error Handling

All operations return results with error information:

```python
result = {
    "success": True/False,
    "error": "Error message if failed",
    "data": {...}  # Operation-specific data
}
```

## Testing

Run the demonstration suite:
```bash
python tool_demo.py
```

This will test:
- Tool activation
- Node operations
- Connection creation
- Shape drawing
- Zoom controls
- State management
- API operations
- Validation rules

## Future Enhancements

- Undo/Redo support
- Copy/Paste nodes
- Force-directed layout
- Custom tool creation
- Plugin system
- Real-time collaboration
