"""Unit tests for building members and grids from a list (mock-based)."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

import mcp_server
from tekla_utils import TeklaUtils


BEAM = {"name": "B1", "profile": "ipe300", "material": "s355jr",
        "start": [0, 0, 3000], "end": [6000, 0, 3000]}
COLUMN = {"name": "C1", "profile": "HEA300", "material": "S355JR",
          "start": [0, 0, 0], "end": [0, 0, 3000]}


def make_utils():
    utils = TeklaUtils.__new__(TeklaUtils)
    utils.TSM = MagicMock()
    utils.TSG = Mock()
    utils.model = Mock()
    utils._catalog_names = Mock(return_value=(
        {"IPE300": "IPE300", "HEA300": "HEA300"},
        {"PL"}, {"S355JR": "S355JR"}))
    utils.created = []

    def new_beam(*args):
        beam = MagicMock()
        beam.Insert.return_value = True
        utils.created.append(beam)
        return beam

    utils.TSM.Beam.side_effect = new_beam
    return utils


def test_members_are_created_with_catalogue_names_and_one_commit():
    utils = make_utils()

    result = utils.create_members([BEAM, COLUMN], batch="b1")

    assert result == {"members": 2, "batch": "b1", "grid": False}
    beam, column = utils.created
    assert beam.Profile.ProfileString == "IPE300"
    assert beam.Material.MaterialString == "S355JR"
    assert beam.Name == "B1"
    beam.SetUserProperty.assert_called_once_with("MCP_BATCH", "b1")
    utils.model.CommitChanges.assert_called_once()


def test_only_a_vertical_member_is_a_column():
    utils = make_utils()

    utils.create_members([BEAM, COLUMN])

    assert utils.TSM.Beam.call_args_list[0].args == ()
    assert utils.TSM.Beam.call_args_list[1].args == (utils.TSM.Beam.BeamTypeEnum.COLUMN,)


@pytest.mark.parametrize("change, message", [
    ({"profile": "IPE999"}, "unknown profile"),
    ({"material": "WOOD"}, "unknown material"),
    ({"end": [0, 0, 3000]}, "same point"),
    ({"start": [0, 0]}, "three numbers"),
    ({"depth": "below"}, "depth"),
])
def test_one_bad_member_stops_the_whole_list(change, message):
    utils = make_utils()

    with pytest.raises(ValueError, match=message):
        utils.create_members([COLUMN, {**BEAM, **change}])

    assert utils.created == []
    utils.model.CommitChanges.assert_not_called()


def test_parametric_profiles_are_accepted():
    utils = make_utils()

    result = utils.create_members([{**BEAM, "profile": "PL12*100"}], check_only=True)

    assert result["members"] == 1 and utils.created == []


def test_a_failed_insert_removes_the_ones_already_made():
    utils = make_utils()
    original = utils.TSM.Beam.side_effect

    def second_fails(*args):
        beam = original(*args)
        beam.Insert.return_value = len(utils.created) < 2
        return beam

    utils.TSM.Beam.side_effect = second_fails

    with pytest.raises(Exception, match="nothing was kept"):
        utils.create_members([BEAM, COLUMN])

    utils.created[0].Delete.assert_called_once()


def test_grid_x_and_y_are_spacings_and_z_is_levels():
    utils = make_utils()

    utils.create_members([BEAM], grid={
        "x": [0, 3000, 9000], "y": [0, 5000], "z": [0, 3000],
        "x_labels": ["1", "m", "2"], "y_labels": ["A", "B"],
        "z_labels": ["+0", "+3000"]})

    grid = utils.TSM.Grid.return_value
    assert grid.CoordinateX == "0 3000 6000"
    assert grid.CoordinateY == "0 5000"
    assert grid.CoordinateZ == "0 3000"
    assert grid.LabelX == "1 m 2"
    grid.Insert.assert_called_once()


def test_grid_needs_a_label_for_each_line():
    with pytest.raises(ValueError, match="x_labels"):
        make_utils().create_members([BEAM], grid={
            "x": [0, 6000], "y": [0, 1], "z": [0], "x_labels": ["1"]})


def test_a_batch_can_be_removed():
    utils = make_utils()
    mine, other = Mock(), Mock()
    utils._all_parts = Mock(return_value=[mine, other])
    utils.get_user_defined_attributes = Mock(
        side_effect=lambda part: {"MCP_BATCH": "b1"} if part is mine else {})

    assert utils.remove_members("b1") == 1
    mine.Delete.assert_called_once()
    other.Delete.assert_not_called()


def test_tool_reads_a_member_file(monkeypatch, tmp_path):
    path = tmp_path / "members.json"
    path.write_text(json.dumps({"material": "S355JR", "members": [
        {key: value for key, value in BEAM.items() if key != "material"}]}))
    tekla = Mock()
    tekla.create_members.return_value = {"members": 1, "batch": "b1", "grid": False}
    monkeypatch.setattr(mcp_server, "tekla_utils", tekla)

    reply = asyncio.run(mcp_server.handle_tool_call(
        "create_steel_members", {"members_file": str(path)}))

    assert "Created 1 member(s)" in reply and "b1" in reply
    assert tekla.create_members.call_args.args[0][0]["material"] == "S355JR"


@pytest.mark.parametrize("works", [True, False])
def test_members_go_to_global_coordinates_whatever_the_work_plane(works):
    utils = make_utils()
    planes = utils.model.GetWorkPlaneHandler.return_value
    before = planes.GetCurrentTransformationPlane.return_value
    seen = []

    def insert():
        seen.append(planes.SetCurrentTransformationPlane.call_args.args[0])
        return works

    utils.TSM.Beam.side_effect = lambda *args: MagicMock(Insert=insert)
    if works:
        utils.create_members([BEAM])
    else:
        with pytest.raises(Exception, match="nothing was kept"):
            utils.create_members([BEAM])

    assert seen == [utils.TSM.TransformationPlane.return_value]
    assert planes.SetCurrentTransformationPlane.call_args.args[0] is before
