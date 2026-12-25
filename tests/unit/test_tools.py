"""Tests for the MCP tool layer."""

import asyncio
from unittest.mock import Mock

import pytest

import mcp_server


@pytest.mark.parametrize("name", sorted(mcp_server.NOT_IMPLEMENTED_TOOLS))
def test_unbuilt_tool_says_so_and_touches_nothing(name, monkeypatch):
    tekla = Mock()
    monkeypatch.setattr(mcp_server, "tekla_utils", tekla)

    reply = asyncio.run(mcp_server.handle_tool_call(name, {}))

    assert reply.startswith("Not implemented")
    assert tekla.mock_calls == []


def test_tool_list_marks_exactly_the_unbuilt_tools():
    tools = asyncio.run(mcp_server.list_tools())

    marked = {tool.name for tool in tools
              if tool.description.startswith("Not implemented yet.")}

    assert marked == mcp_server.NOT_IMPLEMENTED_TOOLS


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
