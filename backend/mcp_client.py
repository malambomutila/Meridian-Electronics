import httpx
import os
from typing import Any

MCP_URL = os.environ["MCP_SERVER_URL"]
HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}


async def call_tool(name: str, arguments: dict[str, Any]) -> str:
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(MCP_URL, headers=HEADERS, json=payload)
        resp.raise_for_status()
        data = resp.json()

    if "error" in data:
        raise RuntimeError(f"MCP error: {data['error']['message']}")

    content_blocks = data.get("result", {}).get("content", [])
    return "\n".join(block["text"] for block in content_blocks if block.get("type") == "text")
