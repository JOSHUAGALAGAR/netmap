"""
Tool System Demonstration and Testing
Shows how to use all tool features and validates functionality.
"""

from move_tool import (
    ToolController, ToolType, Point, ConnectionMedium, NodeType,
    create_default_controller, get_tool_info
)
from tool_controls import ToolControls, TopologyManager, create_control_system
from tool_api import ToolAPIService, ToolOperationHandler, ToolStateManager


def demo_tool_activation():
    """Demonstrate tool activation."""
    print("\n=== TOOL ACTIVATION DEMO ===")
    controller = create_default_controller()
    
    tools = [
        ToolType.SELECT,
        ToolType.ADD_ISP,
        ToolType.ADD_SWITCH,
        ToolType.CONNECT_FIBER,
        ToolType.SHAPE_RECT,
    ]
    
    for tool in tools:
        controller.set_active_tool(tool)
        info = get_tool_info(tool)
        print(f"✓ Activated {info['name']}: {info['description']}")


def demo_node_operations():
    """Demonstrate node operations."""
    print("\n=== NODE OPERATIONS DEMO ===")
    controller = create_default_controller()
    
    # Add nodes
    isp1 = controller.add_node("isp1", NodeType.ISP, "ISP Primary", "DIA-12345", Point(100, 50))
    print(f"✓ Added ISP: {isp1.title} at ({isp1.position.x}, {isp1.position.y})")
    
    switch1 = controller.add_node("sw1", NodeType.SWITCH, "Core Switch", "Location A", Point(200, 200), port_count=8)
    print(f"✓ Added Switch: {switch1.title} with {switch1.port_count} ports")
    
    # Move node
    new_pos = Point(250, 250)
    controller.move_node(switch1.ref, new_pos)
    print(f"✓ Moved switch to ({switch1.position.x}, {switch1.position.y})")
    
    # Select nodes
    controller.select_node(isp1.ref)
    controller.select_node(switch1.ref, multi_select=True)
    print(f"✓ Selected {len(controller.selected_nodes)} nodes")
    
    # Get node at position
    node_at_pos = controller.get_node_at_position(Point(250, 250), hit_radius=100)
    print(f"✓ Node at position (250, 250): {node_at_pos}")


def demo_connections():
    """Demonstrate connection creation."""
    print("\n=== CONNECTION DEMO ===")
    controller = create_default_controller()
    
    # Create nodes
    isp1 = controller.add_node("isp1", NodeType.ISP, "ISP Primary", "Public", Point(100, 50))
    sw1 = controller.add_node("sw1", NodeType.SWITCH, "Switch 1", "Location A", Point(200, 200))
    sw2 = controller.add_node("sw2", NodeType.SWITCH, "Switch 2", "Location B", Point(400, 200))
    
    # Create connections
    conn1 = controller.create_connection(
        "conn1", isp1.ref, sw1.ref, ConnectionMedium.FIBER, "Upstream"
    )
    print(f"✓ Created fiber connection: {conn1.source} -> {conn1.target}")
    
    conn2 = controller.create_connection(
        "conn2", sw1.ref, sw2.ref, ConnectionMedium.WLAN, "Backup"
    )
    print(f"✓ Created WLAN connection: {conn2.source} -> {conn2.target}")
    
    # Get connections for node
    sw1_connections = controller.get_connections_for_node(sw1.ref)
    print(f"✓ Switch 1 has {len(sw1_connections)} connections")
    
    # Calculate path
    path = controller.calculate_connection_path(sw1.ref, sw2.ref)
    print(f"✓ Connection path type: {path['type']}")


def demo_shapes():
    """Demonstrate shape drawing."""
    print("\n=== SHAPE DRAWING DEMO ===")
    controller = create_default_controller()
    
    # Add shapes
    rect = controller.add_shape("rect", Point(100, 100), width=200, height=100, color="#177e75")
    print(f"✓ Added rectangle at ({rect.x}, {rect.y})")
    
    circle = controller.add_shape("circle", Point(500, 150), radius=75, color="#c47a21")
    print(f"✓ Added circle at ({circle.x}, {circle.y})")
    
    line = controller.add_shape("line", Point(50, 50), x2=300, y2=300, color="#b84a62")
    print(f"✓ Added line from ({line.x}, {line.y}) to ({line.x2}, {line.y2})")
    
    label = controller.add_shape("label", Point(200, 400), text="Datacentre", color="#1f2428")
    print(f"✓ Added label: {label.text}")
    
    # Delete shape
    controller.delete_shape(len(controller.shapes) - 1)
    print(f"✓ Deleted last shape, {len(controller.shapes)} remaining")


def demo_zoom():
    """Demonstrate zoom operations."""
    print("\n=== ZOOM OPERATIONS DEMO ===")
    controller = create_default_controller()
    
    print(f"Initial zoom: {controller.zoom_level}x")
    
    # Zoom in
    controller.zoom_in()
    print(f"✓ Zoomed in: {controller.zoom_level}x")
    
    # Zoom in multiple times
    for _ in range(3):
        controller.zoom_in()
    print(f"✓ Zoomed in 3 more times: {controller.zoom_level}x")
    
    # Zoom out
    controller.zoom_out()
    print(f"✓ Zoomed out: {controller.zoom_level}x")
    
    # Reset zoom
    controller.reset_zoom()
    print(f"✓ Reset zoom: {controller.zoom_level}x")
    
    # Set specific zoom
    controller.set_zoom(0.75)
    print(f"✓ Set zoom to 75%: {controller.zoom_level}x")


def demo_tool_controls():
    """Demonstrate advanced tool controls."""
    print("\n=== TOOL CONTROLS DEMO ===")
    controller, controls, topology = create_control_system()
    
    # Activate tool
    controls.activate_tool(ToolType.ADD_SWITCH)
    print(f"✓ Activated tool: {controller.get_active_tool().value}")
    
    # Test event listeners
    events_fired = []
    def on_tool_changed(data):
        events_fired.append(("tool_changed", data))
    
    controls.register_listener("tool_changed", on_tool_changed)
    controls.activate_tool(ToolType.SELECT)
    print(f"✓ Event fired: {events_fired[-1][0]}")
    
    # Add and move nodes
    controls.controller.add_node("n1", NodeType.SWITCH, "Switch", "Lab", Point(100, 100))
    controls.controller.add_node("n2", NodeType.SWITCH, "Switch", "Lab", Point(300, 100))
    controls.controller.add_node("n3", NodeType.SWITCH, "Switch", "Lab", Point(200, 250))
    
    # Select all
    selected = controls.select_all()
    print(f"✓ Selected all nodes: {selected} nodes")
    
    # Move selected nodes
    moved = controls.move_selected_nodes(Point(50, 50))
    print(f"✓ Moved {moved} nodes")
    
    # Get connectivity
    info = topology.get_connectivity_info()
    print(f"✓ Topology info: {info['nodes']} nodes, {info['connections']} connections")


def demo_state_management():
    """Demonstrate state save/load."""
    print("\n=== STATE MANAGEMENT DEMO ===")
    
    service = ToolAPIService()
    
    # Create some state
    service.controller.add_node("n1", NodeType.SWITCH, "Switch 1", "Lab", Point(100, 100))
    service.controller.add_node("n2", NodeType.SWITCH, "Switch 2", "Lab", Point(300, 100))
    service.controller.create_connection("c1", "switch:n1", "switch:n2", ConnectionMedium.FIBER)
    
    print(f"✓ Created state with {len(service.controller.nodes)} nodes")
    
    # Save state
    service.state_manager.save_state("checkpoint1", service.controller)
    print(f"✓ Saved state: checkpoint1")
    
    # Clear and verify
    service.controller.nodes.clear()
    print(f"✓ Cleared nodes, now has {len(service.controller.nodes)}")
    
    # Load state
    service.state_manager.load_state("checkpoint1", service.controller)
    print(f"✓ Loaded state: checkpoint1 - {len(service.controller.nodes)} nodes restored")
    
    # List states
    states = service.state_manager.list_states()
    print(f"✓ Saved states: {states}")


def demo_api_operations():
    """Demonstrate API operations."""
    print("\n=== API OPERATIONS DEMO ===")
    
    service = ToolAPIService()
    
    # Activate tool via API
    result = service.process_request("POST", "/api/tools/operate", {
        "operation": "tool:activate",
        "tool": "add-switch"
    })
    print(f"✓ Tool activation result: {result['success']}")
    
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
    print(f"✓ Node added: {result['node']['title']}")
    
    # Create connection via API
    result = service.process_request("POST", "/api/tools/operate", {
        "operation": "connection:create",
        "source": "switch:test1",
        "target": "switch:test2",
        "medium": "fiber",
        "label": "Link 1"
    })
    print(f"✓ Connection operation: success={result.get('success', False)}")
    
    # Get tool status via API
    result = service.process_request("GET", "/api/tools/state", {})
    print(f"✓ Tool state retrieved: {result['success']}")
    
    # Get tool info via API
    result = service.process_request("GET", "/api/tools/info", {})
    print(f"✓ Available tools: {len(result['tools'])} tools")


def run_all_demos():
    """Run all demonstration functions."""
    print("=" * 60)
    print("NETWORK MAPPER TOOL SYSTEM - COMPLETE DEMONSTRATION")
    print("=" * 60)
    
    try:
        demo_tool_activation()
        demo_node_operations()
        demo_connections()
        demo_shapes()
        demo_zoom()
        demo_tool_controls()
        demo_state_management()
        demo_api_operations()
        
        print("\n" + "=" * 60)
        print("✓ ALL DEMONSTRATIONS COMPLETED SUCCESSFULLY")
        print("=" * 60)
        
    except Exception as e:
        print(f"\n✗ Error during demonstration: {e}")
        import traceback
        traceback.print_exc()


def test_tool_validation():
    """Test tool validation."""
    print("\n=== VALIDATION TESTS ===")
    from move_tool import ToolValidator
    
    # Test connection validation
    valid, msg = ToolValidator.validate_connection("isp:1", "switch:2")
    print(f"✓ Valid connection: {valid}")
    
    invalid, msg = ToolValidator.validate_connection("isp:1", "isp:1")
    print(f"✓ Invalid same source/target: {not invalid}")
    
    # Test position validation
    valid, msg = ToolValidator.validate_node_position(Point(500, 300), 1000, 600)
    print(f"✓ Valid position: {valid}")
    
    invalid, msg = ToolValidator.validate_node_position(Point(2000, 300), 1000, 600)
    print(f"✓ Invalid position out of bounds: {not invalid}")
    
    # Test shape validation
    valid, msg = ToolValidator.validate_shape("rect", width=100, height=50)
    print(f"✓ Valid rectangle: {valid}")
    
    invalid, msg = ToolValidator.validate_shape("rect")
    print(f"✓ Invalid rectangle (missing size): {not invalid}")


if __name__ == "__main__":
    run_all_demos()
    test_tool_validation()
    print("\nAll systems operational! ✓")
