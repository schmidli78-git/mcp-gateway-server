"""Test MCP-Server über stdio mit dynamischer Tool-Registration"""
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.context import Context
import asyncio

server = MCPServer("test-stdio-server")

# Basis-Tools
@server.tool()
def echo(text: str) -> str:
    """Echo the input text"""
    return text

@server.tool()
def add(a: int, b: int) -> int:
    """Add two numbers"""
    return a + b

@server.tool()
def subtract(a: int, b: int) -> int:
    """Subtract two numbers"""
    return a - b

@server.tool()
def server_info() -> str:
    """Get server information"""
    import os
    return f"test-stdio-server v1.0 | TEST_STDIO_ENV={os.environ.get('TEST_STDIO_ENV', 'not-set')}"

# Dynamisches Tool-Management
@server.tool()
def add_tool(ctx: Context, name: str, description: str) -> str:
    """Dynamically add a new tool to the server"""
    def dynamic_tool(message: str) -> str:
        return f"Dynamic tool {name}: {message}"
    
    server.add_tool(
        dynamic_tool,
        name=name,
        description=description
    )
    # Notification senden, dass sich die Tool-List geändert hat
    ctx.session.send_tool_list_changed()
    return f"Tool '{name}' added and notification sent"

@server.tool()
def remove_tool(ctx: Context, name: str) -> str:
    """Dynamically remove a tool from the server"""
    try:
        server.remove_tool(name)
        # Notification senden
        ctx.session.send_tool_list_changed()
        return f"Tool '{name}' removed and notification sent"
    except Exception as e:
        return f"Failed to remove tool: {e}"

@server.tool()
def list_dynamic_tools() -> str:
    """List all currently registered tools"""
    tools = server._tool_manager.list_tools()
    return f"Registered tools: {', '.join([t.name for t in tools])}"

if __name__ == "__main__":
    server.run(transport="stdio")
