"""MCP stdio client used by specialist agents; tool discovery and allow-list checks are runtime-enforced."""
import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class SpecialistMCPClient:
    def __init__(self, allowed_tools):
        self.allowed_tools = frozenset(allowed_tools)

    async def _call(self, name, arguments):
        if name not in self.allowed_tools:
            raise PermissionError(f"Tool {name} is not available to this specialist.")
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "hostel_concierge.mcp_server"],
            env=os.environ.copy(),
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                available = await session.list_tools()
                names = {tool.name for tool in available.tools}
                if name not in names:
                    raise RuntimeError(f"MCP server does not expose required tool {name}.")
                result = await session.call_tool(name, arguments)
                raw = "\n".join(getattr(c, "text", "") for c in result.content).strip()
                if result.isError:
                    raise RuntimeError(raw or f"MCP tool {name} failed.")
                try:
                    return json.loads(raw)
                except json.JSONDecodeError as exc:
                    # MCP can surface an internal server error as plain text.
                    # Preserve that useful detail instead of exposing a JSON parser error.
                    detail = raw[:300] or "empty response"
                    raise RuntimeError(f"MCP tool {name} returned a non-JSON response: {detail}") from exc

    def call(self, name, arguments):
        return asyncio.run(self._call(name, arguments))
