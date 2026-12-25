"""Unit tests for the saved filter, show-only and UDA tools (mock-based)."""

import asyncio
from unittest.mock import Mock

import pytest

import mcp_server
from tekla_utils import TeklaUtils, TeklaAPIError, ArrayList


def enumerator(items):
    result = Mock()
    iterator = iter(items)

    def move_next():
        result.Current = next(iterator, None)
        return result.Current is not None

    result.MoveNext.side_effect = move_next
    return result


@pytest.fixture
def utils(tmp_path):
    """TeklaUtils with a mocked Tekla API and one saved filter."""
    utils = TeklaUtils.__new__(TeklaUtils)
    utils.TSM = Mock()
    utils.TSO = Mock()
    utils.TS = Mock()
    utils.model = Mock()
    utils.model.GetInfo.return_value.ModelPath = str(tmp_path)
    utils.TS.TeklaStructuresSettings.GetAdvancedOption.return_value = (False, "")
    (tmp_path / "attributes").mkdir()
    (tmp_path / "attributes" / "steel.SObjGrp").write_text("")
    utils.TSM.UI.ModelObjectSelector.return_value.Select.return_value = True
    return utils


def objects_from_filter(utils):
    return utils.model.GetModelObjectSelector.return_value.GetObjectsByFilterName


def selected(utils, objects):
    selector = utils.TSM.UI.ModelObjectSelector.return_value
    selector.GetSelectedObjects.return_value = objects


def test_filter_name_selects_what_the_filter_returns(utils):
    objects_from_filter(utils).return_value = enumerator(["beam", "column"])
    selected(utils, ["beam", "column"])

    assert utils.select_by_filter_name("steel") == 2

    objects_from_filter(utils).assert_called_once_with("steel")
    (items,), _ = utils.TSM.UI.ModelObjectSelector.return_value.Select.call_args
    assert isinstance(items, ArrayList)
    assert items.Count == 2


def test_filter_name_with_no_matches_keeps_the_selection(utils):
    objects_from_filter(utils).return_value = enumerator([])

    assert utils.select_by_filter_name("steel") == 0
    utils.TSM.UI.ModelObjectSelector.return_value.Select.assert_not_called()


def test_unknown_filter_name_is_refused_and_lists_the_known_ones(utils):
    with pytest.raises(ValueError, match="steel"):
        utils.select_by_filter_name("nothing")

    objects_from_filter(utils).assert_not_called()


def test_filter_name_is_found_in_the_environment_folders(utils, tmp_path):
    folder = tmp_path / "system"
    folder.mkdir()
    (folder / "plates.SObjGrp").write_text("")
    utils.TS.TeklaStructuresSettings.GetAdvancedOption.side_effect = (
        lambda option, value: (True, f"{folder};") if option == "XS_SYSTEM"
        else (False, ""))
    objects_from_filter(utils).return_value = enumerator(["plate"])
    selected(utils, ["plate"])

    assert utils.select_by_filter_name("plates") == 1


@pytest.mark.parametrize("mode, enum_name", [
    ("hidden", "Hidden"),
    ("transparent", "Transparent"),
    ("sticks", "AsSticks"),
])
def test_show_only_selected_uses_the_asked_mode(utils, mode, enum_name):
    selected(utils, ["beam", "column"])

    assert utils.show_only_selected(mode) == 2

    operation = utils.TSO.Operation
    operation.ShowOnlySelected.assert_called_once_with(
        getattr(operation.UnselectedModeEnum, enum_name))


def test_show_only_selected_needs_a_selection(utils):
    selected(utils, [])

    with pytest.raises(ValueError, match="selected"):
        utils.show_only_selected("hidden")

    utils.TSO.Operation.ShowOnlySelected.assert_not_called()


def test_show_only_selected_needs_an_active_view(utils):
    selected(utils, ["beam"])
    utils.TSM.UI.ViewHandler.GetActiveView.return_value = None

    with pytest.raises(TeklaAPIError):
        utils.show_only_selected("hidden")

    utils.TSO.Operation.ShowOnlySelected.assert_not_called()


def test_udas_are_read_from_teklas_table(utils):
    obj = Mock()
    obj.GetAllUserProperties.return_value = (True, {"comment": "check", "PHASE_NO": 2})

    assert utils.get_user_defined_attributes(obj) == {"comment": "check", "PHASE_NO": 2}


def test_object_without_udas_gives_nothing(utils):
    obj = Mock()
    obj.GetAllUserProperties.return_value = (False, {})

    assert utils.get_user_defined_attributes(obj) == {}


def test_uda_reply_lists_each_objects_attributes(monkeypatch):
    first, second = Mock(), Mock()
    first.Name, second.Name = "BEAM", "COLUMN"
    first.Identifier.GUID.ToString.return_value = "guid-1"
    second.Identifier.GUID.ToString.return_value = "guid-2"
    tekla = Mock()
    tekla.get_selected_objects.return_value = [first, second]
    tekla.get_user_defined_attributes.side_effect = [{"comment": "check"}, {}]
    monkeypatch.setattr(mcp_server, "tekla_utils", tekla)

    reply = asyncio.run(mcp_server.handle_tool_call("get_all_elements_udas", {}))

    assert "BEAM" in reply and "guid-1" in reply and "comment: check" in reply
    assert "guid-2" in reply and "no custom attributes" in reply


def test_show_only_reply_says_how_to_undo(monkeypatch):
    tekla = Mock()
    tekla.show_only_selected.return_value = 3
    monkeypatch.setattr(mcp_server, "tekla_utils", tekla)

    reply = asyncio.run(mcp_server.handle_tool_call("show_only_selected", {}))

    tekla.show_only_selected.assert_called_once_with("hidden")
    assert "3" in reply and "Redraw" in reply
