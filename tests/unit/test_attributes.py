"""Unit tests for setting and reporting custom attributes (mock-based)."""

import asyncio
from unittest.mock import Mock

import pytest

import mcp_server
from models import ElementProperties
from tekla_utils import TeklaUtils


def make_utils():
    utils = TeklaUtils.__new__(TeklaUtils)
    utils.model = Mock()
    return utils


def part_with(values):
    obj = Mock()
    obj.GetAllUserProperties.return_value = (bool(values), dict(values))
    obj.SetUserProperty.return_value = True
    return obj


@pytest.mark.parametrize("existing", ["old", 0, 2.5])
def test_keep_existing_leaves_a_value_alone(existing):
    obj = part_with({"comment": existing})

    result = make_utils().set_user_defined_attribute(obj, "comment", "new", True)

    assert result is None
    obj.SetUserProperty.assert_not_called()


@pytest.mark.parametrize("values", [{}, {"comment": ""}, {"other": "x"}])
def test_keep_existing_fills_an_empty_one(values):
    obj = part_with(values)

    assert make_utils().set_user_defined_attribute(obj, "comment", "new", True) is True
    obj.SetUserProperty.assert_called_once_with("comment", "new")


def test_without_keep_existing_the_value_is_replaced():
    obj = part_with({"comment": "old"})

    assert make_utils().set_user_defined_attribute(obj, "comment", "new") is True
    obj.SetUserProperty.assert_called_once_with("comment", "new")


def test_a_value_tekla_refuses_is_not_reported_as_set():
    utils = make_utils()
    obj = part_with({})
    obj.SetUserProperty.return_value = False

    assert utils.set_user_defined_attribute(obj, "comment", "new") is False
    utils.model.CommitChanges.assert_not_called()


def test_set_reply_counts_set_kept_and_refused(monkeypatch):
    tekla = Mock()
    tekla.get_selected_objects.return_value = ["beam", "column"]
    tekla.set_user_defined_attribute.side_effect = [True, None, None, False]
    monkeypatch.setattr(mcp_server, "tekla_utils", tekla)

    reply = asyncio.run(mcp_server.handle_tool_call("set_elements_udas", {
        "attributes": {"a": 1, "b": 2}, "keep_existing": True}))

    assert "Set 1 value(s) on 2 element(s)." in reply
    assert "Kept 2 existing value(s)." in reply
    assert "Tekla refused 1." in reply


def properties_reply(monkeypatch, arguments, udas):
    tekla = Mock()
    tekla.get_selected_objects.return_value = ["beam"]
    tekla.get_element_properties.return_value = ElementProperties(
        guid="g1", name="BEAM", profile="P", finish="PAINT",
        position="(0.0, 0.0, 0.0)")
    tekla.get_user_defined_attributes.return_value = udas
    monkeypatch.setattr(mcp_server, "tekla_utils", tekla)
    reply = asyncio.run(mcp_server.handle_tool_call("get_elements_properties", arguments))
    return reply, tekla


def test_properties_include_custom_attributes_when_asked(monkeypatch):
    reply, _ = properties_reply(monkeypatch, {"include_custom_properties": True},
                                {"comment": "check"})

    assert "comment: check" in reply
    assert "Finish: PAINT" in reply and "Start point: (0.0, 0.0, 0.0)" in reply


def test_properties_say_when_there_are_no_custom_attributes(monkeypatch):
    reply, _ = properties_reply(monkeypatch, {"include_custom_properties": True}, {})

    assert "Custom properties: none" in reply


def test_custom_attributes_are_not_read_unless_asked(monkeypatch):
    reply, tekla = properties_reply(monkeypatch, {}, {"comment": "check"})

    assert "comment" not in reply
    tekla.get_user_defined_attributes.assert_not_called()
