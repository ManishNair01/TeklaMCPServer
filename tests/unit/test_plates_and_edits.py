"""Unit tests for plates, slabs and editing selected parts (mock-based)."""

import asyncio
import math
from unittest.mock import MagicMock, Mock

import pytest

import mcp_server
from tekla_utils import TeklaAPIError, TeklaUtils


SQUARE = [[0, 0, 0], [1000, 0, 0], [1000, 1000, 0], [0, 1000, 0]]


class FakeContourPlate(MagicMock):
    """Stands in for TSM.ContourPlate, so isinstance works."""


def make_utils():
    utils = TeklaUtils.__new__(TeklaUtils)
    utils.TSM = MagicMock()
    utils.TSM.ContourPlate = FakeContourPlate
    utils.TSG = Mock()
    utils.TSO = Mock()
    utils.model = MagicMock()
    utils._catalog_names = Mock(return_value=(
        {"HEA300": "HEA300", "PL12*200": "PL12*200"},
        {"PL", "HEA"}, {"S355JR": "S355JR", "C30/37": "C30/37"}))
    utils._material_type = Mock(
        side_effect=lambda name: "Concrete" if name == "C30/37" else "Steel")
    utils.select_objects = Mock()
    utils.get_user_defined_attributes = Mock(return_value={})
    return utils


def select(utils, *parts):
    utils._selected_parts = Mock(return_value=list(parts))
    return parts


def fake_part(number=1):
    part = MagicMock()
    part.Identifier.ID = number
    part.Modify.return_value = True
    part.Delete.return_value = True
    return part


# Plates

@pytest.mark.parametrize("points", [SQUARE, SQUARE[::-1], SQUARE + [SQUARE[0]]])
def test_flat_outlines_come_out_anticlockwise_from_above(points):
    corners = TeklaUtils._outline(points)

    area = sum(a[0] * b[1] - b[0] * a[1]
               for a, b in zip(corners, corners[1:] + corners[:1]))
    assert len(corners) == 4 and area > 0


@pytest.mark.parametrize("points, message", [
    (SQUARE[:2], "three"),
    ([[0, 0, 0], [1, 0], [0, 1, 0]], "list of"),
    ([[0, 0, 0], [1000, 0, 0], [2000, 0, 0]], "no area"),
    ([[0, 0, 0], [1000, 0, 0], [1000, 1000, 500], [0, 1000, 0]], "flat plane"),
    ([[0, 0, 0], [1000, 1000, 0], [1000, 0, 0], [0, 800, 0]], "crosses itself"),
    (SQUARE + [[1000, 0, 0]], "twice"),
])
def test_bad_outlines_are_refused(points, message):
    with pytest.raises(ValueError, match=message):
        TeklaUtils._outline(points)


def test_an_upright_outline_is_accepted():
    wall = [[0, 0, 0], [0, 1000, 0], [0, 1000, 500], [0, 0, 500]]

    assert len(TeklaUtils._outline(wall)) == 4


@pytest.mark.parametrize("material, profile", [("s355jr", "PL12"), ("c30/37", "12")])
def test_thickness_becomes_the_profile_for_the_material(material, profile):
    spec = make_utils()._plate_specs(
        [{"points": SQUARE, "thickness": 12, "material": material}])[0]

    assert spec["profile"] == profile


@pytest.mark.parametrize("change, message", [
    ({"material": "WOOD"}, "unknown material"),
    ({"thickness": None}, "either thickness or profile"),
    ({"thickness": 0}, "positive"),
    ({"thickness": None, "profile": "HEA300"}, "not a plate thickness"),
    ({"thickness": None, "profile": "PL12*200"}, "not a plate thickness"),
    ({"depth": "below"}, "depth"),
])
def test_one_bad_plate_stops_the_whole_list(change, message):
    utils = make_utils()
    good = {"points": SQUARE, "thickness": 10, "material": "S355JR"}

    with pytest.raises(ValueError, match=message):
        utils.create_plates([good, {**good, **change}])

    utils.model.CommitChanges.assert_not_called()


def test_a_plate_is_created_tagged_and_the_work_plane_restored():
    utils = make_utils()
    plate = MagicMock()
    utils.TSM.ContourPlate = Mock(return_value=plate)
    handler = utils.model.GetWorkPlaneHandler.return_value

    result = utils.create_plates(
        [{"points": SQUARE, "thickness": 10, "material": "S355JR"}], batch="P1")

    assert result == {"plates": 1, "batch": "P1"}
    assert plate.AddContourPoint.call_count == 4
    assert plate.Profile.ProfileString == "PL10" and plate.Name == "PLATE"
    plate.SetUserProperty.assert_called_once_with("MCP_BATCH", "P1")
    saved = handler.GetCurrentTransformationPlane.return_value
    assert handler.SetCurrentTransformationPlane.call_args.args == (saved,)


def test_a_failed_plate_removes_the_ones_already_made():
    utils = make_utils()
    first, second = MagicMock(), MagicMock()
    second.Insert.return_value = False
    utils.TSM.ContourPlate = Mock(side_effect=[first, second])
    plate = {"points": SQUARE, "thickness": 10, "material": "S355JR"}

    with pytest.raises(TeklaAPIError, match="nothing was kept"):
        utils.create_plates([plate, plate])

    first.Delete.assert_called_once()


# Editing

def test_modify_sets_only_what_is_given_with_catalogue_names():
    utils = make_utils()
    part, = select(utils, fake_part())
    part.Name = "OLD"

    result = utils.modify_parts({"profile": "hea300", "material": "s355jr",
                                 "name": None, "class": "3"})

    assert result == {"changed": 1, "refused": 0}
    assert part.Profile.ProfileString == "HEA300"
    assert part.Material.MaterialString == "S355JR"
    assert part.Class == "3" and part.Name == "OLD"
    utils.model.CommitChanges.assert_called_once()


@pytest.mark.parametrize("changes, message", [
    ({}, "Give a"),
    ({"material": "WOOD"}, "Unknown material"),
    ({"profile": "NOPE1X"}, "not a profile"),
])
def test_a_bad_change_modifies_nothing(changes, message):
    utils = make_utils()
    part, = select(utils, fake_part())

    with pytest.raises(ValueError, match=message):
        utils.modify_parts(changes)

    part.Modify.assert_not_called()


def test_plates_and_members_cannot_get_one_profile_together():
    utils = make_utils()
    plate = FakeContourPlate()
    select(utils, plate, fake_part())

    with pytest.raises(ValueError, match="one kind"):
        utils.modify_parts({"profile": "PL12"})

    plate.Modify.assert_not_called()


def test_a_plate_does_not_get_a_section_profile():
    utils = make_utils()
    select(utils, FakeContourPlate())

    with pytest.raises(ValueError, match="a plate"):
        utils.modify_parts({"profile": "HEA300"})


def test_move_counts_what_tekla_refuses():
    utils = make_utils()
    select(utils, fake_part(1), fake_part(2))
    utils.TSO.Operation.MoveObject.side_effect = [True, False]

    assert utils.move_parts([0, 0, 500]) == {"moved": 1, "refused": 1}
    utils.TSG.Vector.assert_called_once_with(0.0, 0.0, 500.0)


@pytest.mark.parametrize("offset", [[0, 0, 0], [1, 2], "up"])
def test_move_needs_a_real_offset(offset):
    utils = make_utils()
    select(utils, fake_part())

    with pytest.raises(ValueError, match="offset|zero"):
        utils.move_parts(offset)

    utils.TSO.Operation.MoveObject.assert_not_called()


def test_copies_are_spaced_selected_and_taken_out_of_the_batch():
    utils = make_utils()
    original, first, second = fake_part(1), fake_part(2), fake_part(3)
    select(utils, original)
    utils._all_parts = Mock(side_effect=[[original], [original, first, second]])
    utils.get_user_defined_attributes = Mock(return_value={"MCP_BATCH": "b1"})
    utils.TSG.Vector = Mock(side_effect=lambda *values: values)

    result = utils.copy_parts([3000, 0, 0], copies=2)

    assert result == {"created": 2, "refused": 0}
    assert [c.args[1][0] for c in utils.TSO.Operation.CopyObject.call_args_list] \
        == [3000.0, 6000.0]
    first.SetUserProperty.assert_called_once_with("MCP_BATCH", "")
    original.SetUserProperty.assert_not_called()
    utils.select_objects.assert_called_once_with([first, second])


def test_mirror_passes_a_point_and_the_angle_of_the_line():
    utils = make_utils()
    part, = select(utils, fake_part())

    utils.mirror_parts([[100, 0], [100, 500]], copy=False)

    args = utils.TSO.Operation.MoveObjectMirror.call_args.args
    assert args[:3] == (part, 100.0, 0.0)
    assert args[3] == pytest.approx(math.pi / 2)


def test_mirror_line_needs_two_different_points():
    utils = make_utils()
    select(utils, fake_part())

    with pytest.raises(ValueError, match="same"):
        utils.mirror_parts([[1, 1], [1, 1]])


# Tool replies

def test_delete_only_lists_until_confirmed(monkeypatch):
    tekla = Mock()
    tekla.describe_selected_parts.return_value = ["2 x BEAM HEA300"]
    tekla.delete_parts.return_value = {"deleted": 2, "refused": 0}
    monkeypatch.setattr(mcp_server, "tekla_utils", tekla)
    call = lambda args: asyncio.run(
        mcp_server.handle_tool_call("delete_elements", args))

    for args in ({}, {"confirm": False}, {"confirm": "false"}):
        assert "Nothing was deleted" in call(args)
    tekla.delete_parts.assert_not_called()

    assert call({"confirm": True}) == "Deleted 2 part(s)."


def test_plate_tool_fills_in_the_shared_material(monkeypatch):
    tekla = Mock()
    tekla.create_plates.return_value = {"plates": 1, "batch": "P1"}
    monkeypatch.setattr(mcp_server, "tekla_utils", tekla)

    reply = asyncio.run(mcp_server.handle_tool_call("create_plates", {
        "material": "S355JR", "plates": [{"points": SQUARE, "thickness": 10}]}))

    assert "P1" in reply
    assert tekla.create_plates.call_args.args[0][0]["material"] == "S355JR"
