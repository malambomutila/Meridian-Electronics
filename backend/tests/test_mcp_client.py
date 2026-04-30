import pytest
import respx
import httpx

from backend.mcp_client import call_tool, MCP_URL


@pytest.mark.asyncio
async def test_call_tool_success():
    mock_response = {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "content": [{"type": "text", "text": "Found 3 products"}]
        },
    }
    with respx.mock:
        respx.post(MCP_URL).mock(return_value=httpx.Response(200, json=mock_response))
        result = await call_tool("list_products", {"category": "Monitors"})
    assert result == "Found 3 products"


@pytest.mark.asyncio
async def test_call_tool_mcp_error_raises():
    mock_response = {
        "jsonrpc": "2.0",
        "id": 1,
        "error": {"code": -32601, "message": "Tool not found"},
    }
    with respx.mock:
        respx.post(MCP_URL).mock(return_value=httpx.Response(200, json=mock_response))
        with pytest.raises(RuntimeError, match="Tool not found"):
            await call_tool("nonexistent_tool", {})


@pytest.mark.asyncio
async def test_call_tool_http_error_raises():
    with respx.mock:
        respx.post(MCP_URL).mock(return_value=httpx.Response(500))
        with pytest.raises(Exception):
            await call_tool("list_products", {})


@pytest.mark.asyncio
async def test_call_tool_joins_multiple_text_blocks():
    mock_response = {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "content": [
                {"type": "text", "text": "Block one"},
                {"type": "text", "text": "Block two"},
            ]
        },
    }
    with respx.mock:
        respx.post(MCP_URL).mock(return_value=httpx.Response(200, json=mock_response))
        result = await call_tool("list_products", {})
    assert result == "Block one\nBlock two"
