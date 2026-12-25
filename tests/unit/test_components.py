"""Unit tests for putting details on parts and removing components (mock-based)."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import mcp_server
from tekla_utils import TeklaUtils


class Part:
    def __init__(self, components=()):
        self.StartPoint, self.EndPoint = "start-point", "end-point"
        self.components = list(components)

    def GetComponents(self):
        return enumerator(self.components)


class Plate:  # stands in for a part a component builds
    pass


class ControlPoint:
    pass


def enumerator(items):
    result = Mock()
    iterator = iter(list(items))

    def move_next():
        result.Current = next(iterator, None)
        return result.Current is not None

    result.MoveNext.side_effect = move_next
    return result


def component(ident, number, name):
    return SimpleNamespace(Identifier=SimpleNamespace(ID=ident), Number=number,
                           Name=name, Delete=Mock(return_value=True))


def make_utils(children=(Plate(), ControlPoint())):
    utils = TeklaUtils.__new__(TeklaUtils)
    utils.TSM = Mock()
    utils.TSM.ControlPoint = ControlPoint
    utils.model = Mock()
    detail = utils.TSM.Detail.return_value
    detail.Insert.return_value = True
    detail.Status = "STATUS_OK"
    detail.GetChildren.side_effect = lambda: enumerator(children)
    utils._setting_exists = Mock(return_value=True)
    return utils


# Putting a detail on a part

@pytest.mark.parametrize("at, point", [("start", "start-point"), ("end", "end-point")])
def test_detail_goes_on_the_part_at_the_asked_end(at, point):
    utils, part = make_utils(), Part()

    result = utils.insert_detail(part, 1047, "Base plate", at, None, {"tpl": 20})

    detail = utils.TSM.Detail.return_value
    assert detail.Number == 1047 and detail.Name == "Base plate"
    detail.SetPrimaryObject.assert_called_once_with(part)
    detail.SetReferencePoint.assert_called_once_with(point)
    detail.SetAttribute.assert_called_once_with("tpl", 20)
    assert result == {"status": "ok", "built": 1}  # control points do not count
    detail.Delete.assert_not_called()


def test_detail_that_builds_nothing_is_removed():
    utils = make_utils(children=[ControlPoint()])

    result = utils.insert_detail(Part(), 1004, "Base plate")

    assert result is None
    utils.TSM.Detail.return_value.Delete.assert_called_once()


def test_missing_setting_is_refused_before_anything_changes():
    utils = make_utils()
    utils._setting_exists.return_value = False

    with pytest.raises(ValueError, match="no setting"):
        utils.insert_detail(Part(), 1047, "Base plate", attributes_file="nope")

    utils.TSM.Detail.return_value.Insert.assert_not_called()


def test_part_without_ends_is_refused():
    with pytest.raises(ValueError, match="beam or column"):
        make_utils().insert_detail(object(), 1047, "Base plate")


# Removing

def test_components_are_removed_by_number_even_without_a_name():
    unnamed, other = component(1, 1047, ""), component(2, 146, "Shear plate simple")
    part = Part([unnamed, other])

    removed, present = make_utils().remove_components([part], number=1047)

    assert removed == 1
    unnamed.Delete.assert_called_once()
    other.Delete.assert_not_called()


def test_a_connection_on_two_selected_parts_is_removed_once():
    shared = component(1, 146, "Shear plate simple")

    removed, _ = make_utils().remove_components(
        [Part([shared]), Part([shared])], name="Shear plate simple")

    assert removed == 1
    shared.Delete.assert_called_once()


def test_when_nothing_matches_what_is_there_is_reported():
    part = Part([component(1, 1047, "Base plate")])

    removed, present = make_utils().remove_components([part], name="Stiffeners")

    assert (removed, present) == (0, ["1047 'Base plate'"])


def test_removing_needs_a_name_or_a_number():
    with pytest.raises(ValueError, match="name or"):
        make_utils().remove_components([Part()])


# Replies

def tool(name, arguments, monkeypatch, **returns):
    tekla = Mock()
    tekla.get_selected_objects.return_value = ["column", "beam", "plate"]
    for method, value in returns.items():
        setattr(tekla, method, Mock(**value))
    monkeypatch.setattr(mcp_server, "tekla_utils", tekla)
    return asyncio.run(mcp_server.handle_tool_call(name, arguments)), tekla


def test_put_reply_counts_what_happened(monkeypatch):
    reply, tekla = tool("put_components", {"component_number": 1047}, monkeypatch,
                        insert_detail={"side_effect": [
                            {"status": "warning", "built": 3}, None,
                            ValueError("Put details on a beam or column.")]})

    assert "Put component 1047 on 1 of 3" in reply
    assert "warning" in reply.lower()
    assert "built nothing on 1" in reply
    assert "beam or column" in reply
    assert tekla.insert_detail.call_args_list[0].args[1:4] == (1047, "Component 1047", "start")


def test_remove_reply_lists_what_was_not_matched(monkeypatch):
    reply, _ = tool("remove_components", {"component_name": "Stiffeners"}, monkeypatch,
                    remove_components={"return_value": (0, ["1047 'Base plate'"])})

    assert "Nothing was removed" in reply and "1047 'Base plate'" in reply
