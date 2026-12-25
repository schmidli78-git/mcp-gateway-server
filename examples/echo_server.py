"""Minimal demo MCP server over stdio, used to smoke-test the gateway."""
from mcp.server import Server
from mcp.server.stdio import stdio_server
import mcp.types as types


async def on_list_tools(ctx, params):
    return types.ListToolsResult(tools=[
        types.Tool(
            name="echo",
            description="Echoes the given text back.",
            input_schema={
                "type": "object",
                "properties": {"text": {"type": "string", "description": "Text to echo"}},
                "required": ["text"],
            },
        ),
        types.Tool(
            name="add",
            description="Adds two numbers.",
            input_schema={
                "type": "object",
                "properties": {
                    "a": {"type": "number"},
                    "b": {"type": "number"},
                },
                "required": ["a", "b"],
            },
        ),
    ])


async def on_call_tool(ctx, params):
    name = params.name
    arguments = params.arguments or {}
    if name == "echo":
        return types.CallToolResult(content=[types.TextContent(type="text", text=arguments.get("text", ""))])
    if name == "add":
        return types.CallToolResult(content=[types.TextContent(type="text", text=str(arguments.get("a", 0) + arguments.get("b", 0)))])
    raise ValueError(f"unknown tool {name}")


server = Server("echo-demo", on_list_tools=on_list_tools, on_call_tool=on_call_tool)


async def main():
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())