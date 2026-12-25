"""Unit tests for creating connections (mock-based)."""

import uuid
from unittest.mock import Mock

import pytest

from tekla_utils import TeklaUtils, TeklaAPIError, ArrayList

MAIN, FIRST, SECOND = (str(uuid.UUID(int=n)) for n in (1, 2, 3))


class Part:
    pass


class BoltGroup:
    pass


class BaseWeld:
    pass


def enumerator(items):
    children = Mock()
    iterator = iter(items)

    def move_next():
        children.Current = next(iterator, None)
        return children.Current is not None

    children.MoveNext.side_effect = move_next
    return children


@pytest.fixture
def utils(tmp_path):
    """TeklaUtils with a mocked Tekla API and three parts in the model."""
    utils = TeklaUtils.__new__(TeklaUtils)
    utils.TSM = Mock()
    utils.TSM.Part = Part
    utils.TSM.BoltGroup = BoltGroup
    utils.TSM.BaseWeld = BaseWeld
    utils.TS = Mock()
    utils.TS.Identifier.side_effect = lambda guid: str(guid)
    parts = {guid: Part() for guid in (MAIN, FIRST, SECOND)}
    utils.parts = parts
    utils.model = Mock()
    utils.model.SelectModelObject.side_effect = parts.get
    utils.model.GetInfo.return_value.ModelPath = str(tmp_path)
    utils.TS.TeklaStructuresSettings.GetAdvancedOption.return_value = (False, "")
    (tmp_path / "attributes").mkdir()
    (tmp_path / "attributes" / "standard.j146").write_text("")

    connection = utils.TSM.Connection.return_value
    connection.LoadAttributesFromFile.return_value = True
    connection.Insert.return_value = True
    connection.GetChildren.side_effect = lambda: enumerator(
        [Part(), BoltGroup(), BaseWeld(), object()])
    connection.Status = "STATUS_OK"
    connection.Identifier.GUID.ToString.return_value = "new-guid"
    return utils


def test_connects_one_secondary(utils):
    result = utils.create_connection(146, MAIN, [FIRST])

    connection = utils.TSM.Connection.return_value
    assert connection.Number == 146
    connection.SetPrimaryObject.assert_called_once_with(utils.parts[MAIN])
    connection.SetSecondaryObject.assert_called_once_with(utils.parts[FIRST])
    connection.LoadAttributesFromFile.assert_not_called()
    utils.model.CommitChanges.assert_called_once()
    assert result == {"guid": "new-guid", "name": "Shear plate simple", "status": "ok",
                      "parts": 1, "bolt_groups": 1, "welds": 1}


def test_connects_two_secondaries_as_one_list(utils):
    utils.create_connection(143, MAIN, [FIRST, SECOND])

    connection = utils.TSM.Connection.return_value
    (items,), _ = connection.SetSecondaryObjects.call_args
    assert isinstance(items, ArrayList)
    assert items.Count == 2
    connection.SetSecondaryObject.assert_not_called()


def test_loads_the_named_setting(utils):
    utils.create_connection(146, MAIN, [FIRST], "standard")

    connection = utils.TSM.Connection.return_value
    connection.LoadAttributesFromFile.assert_called_once_with("standard")


@pytest.mark.parametrize("main, secondaries", [
    (MAIN, []),
    (MAIN, [MAIN]),
    (MAIN, [FIRST, FIRST]),
    (MAIN, ["not-a-guid"]),
    (MAIN, [str(uuid.UUID(int=99))]),
])
def test_unusable_parts_change_nothing(utils, main, secondaries):
    with pytest.raises(ValueError):
        utils.create_connection(146, main, secondaries)

    utils.TSM.Connection.return_value.Insert.assert_not_called()
    utils.model.CommitChanges.assert_not_called()


@pytest.mark.parametrize("number, setting", [(146, "missing"), (144, "standard")])
def test_missing_setting_changes_nothing(utils, number, setting):
    with pytest.raises(ValueError):
        utils.create_connection(number, MAIN, [FIRST], setting)

    utils.TSM.Connection.return_value.Insert.assert_not_called()


def test_connection_that_builds_nothing_is_removed(utils):
    connection = utils.TSM.Connection.return_value
    connection.GetChildren.side_effect = lambda: enumerator([object()])

    with pytest.raises(TeklaAPIError, match="It was removed"):
        utils.create_connection(99999, MAIN, [FIRST])

    connection.Delete.assert_called_once()


def test_refused_insert_is_an_error(utils):
    utils.TSM.Connection.return_value.Insert.return_value = False

    with pytest.raises(TeklaAPIError):
        utils.create_connection(999, MAIN, [FIRST])

    utils.model.CommitChanges.assert_not_called()
