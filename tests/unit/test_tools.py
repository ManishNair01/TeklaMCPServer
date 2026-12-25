"""Tests for the MCP tool layer."""

import asyncio
from unittest.mock import Mock

import pytest

import mcp_server


def test_every_listed_tool_is_built(monkeypatch):
    monkeypatch.setattr(mcp_server, "tekla_utils", Mock())
    for tool in asyncio.run(mcp_server.list_tools()):
        assert "Not implemented" not in tool.description
        try:
            reply = asyncio.run(mcp_server.handle_tool_call(tool.name, {}))
        except Exception:
            continue  # reached a handler, which wanted arguments or real Tekla
        assert not reply.startswith("Unknown tool"), tool.name


def test_zoom_to_selection_reports_views_zoomed(monkeypatch):
    tekla = Mock()
    tekla.zoom_to_selection.return_value = 2
    monkeypatch.setattr(mcp_server, "tekla_utils", tekla)

    reply = asyncio.run(mcp_server.handle_tool_call("zoom_to_selection", {}))

    assert reply == "Zoomed 2 view(s) to the selected parts."


@pytest.mark.parametrize("status, expected", [
    ("ok", "reports it as OK"),
    ("warning", "WARNING"),
    ("error", "FAILED"),
    ("unknown", "no status"),
])
def test_create_connection_reply_shows_teklas_status(status, expected, monkeypatch):
    tekla = Mock()
    tekla.create_connection.return_value = {
        "guid": "abc", "name": "Shear plate simple", "status": status,
        "parts": 1, "bolt_groups": 1, "welds": 1}
    monkeypatch.setattr(mcp_server, "tekla_utils", tekla)

    reply = asyncio.run(mcp_server.handle_tool_call("create_connection", {
        "component_number": 146,
        "main_part_guid": "main",
        "secondary_part_guids": ["sec"],
    }))

    tekla.create_connection.assert_called_once_with(146, "main", ["sec"], None)
    assert "146" in reply
    assert expected in reply
