"""Einstiegspunkt für das MCP Gateway.

Ruft gateway.main() auf (async). Der Service (mcp-gateway.service) und
INSTALL.md verweisen auf diese Datei statt auf gateway.py.
"""
import asyncio

import gateway


if __name__ == "__main__":
    asyncio.run(gateway.main())