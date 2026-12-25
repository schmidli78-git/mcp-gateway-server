"""Einfacher stdio-Server OHNE dynamische Tools oder Notifications"""
from mcp.server.mcpserver import MCPServer

server = MCPServer("simple-stdio-server")

@server.tool()
def hello(name: str) -> str:
    """Say hello"""
    return f"Hello, {name}!"

@server.tool()
def add(a: int, b: int) -> int:
    """Add two numbers"""
    return a + b

if __name__ == "__main__":
    server.run(transport="stdio")
