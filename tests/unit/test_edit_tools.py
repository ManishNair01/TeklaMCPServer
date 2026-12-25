"""Unit tests for the label, assembly, cut and convert tools (mock-based)."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import mcp_server
from tekla_utils import TeklaUtils, TeklaAPIError


class Part:
    """A box-shaped part standing in for a Tekla part."""

    def __init__(self, ident, low=(0, 0, 0), high=(10, 10, 10), cls="2",
                 profile="P", volume=1000.0):
        self.Identifier = SimpleNamespace(ID=ident, GUID=f"guid-{ident}")
        self.low, self.high = low, high
        self.Class, self.Name = cls, f"part-{ident}"
        self.Profile = SimpleNamespace(ProfileString=profile)
        self.Material = SimpleNamespace(MaterialString="S355")
        self.Finish = ""
        self.volume = volume
        self.booleans, self.assembly = [], None
        self.Delete = Mock(return_value=True)
        self.Insert = Mock(return_value=True)

    def GetSolid(self):
        point = lambda c: SimpleNamespace(X=c[0], Y=c[1], Z=c[2])
        return SimpleNamespace(MinimumPoint=point(self.low), MaximumPoint=point(self.high))

    def GetReportProperty(self, name, default):
        values = {"VOLUME": self.volume, "WEIGHT": 12.345, "PART_POS": "B/1"}
        return (name in values, values.get(name, default))

    def GetBooleans(self):
        return enumerator(self.booleans)

    def GetAssembly(self):
        return self.assembly


class Boolean:
    BooleanOperativeClassName = "BlOpCl"
    BooleanTypeEnum = SimpleNamespace(BOOLEAN_CUT="cut", BOOLEAN_ADD="add")
    removes = 100.0  # volume each new cut takes out of its father
    made = []

    def __init__(self, operative=None, kind="cut"):
        self.OperativePart, self.Type = operative, kind
        self.Father = None
        self.Delete = Mock(return_value=True)

    def SetOperativePart(self, part):
        self.OperativePart = part
        return True

    def Insert(self):
        self.Father.volume -= self.removes
        self.Father.booleans.append(self)
        Boolean.made.append(self)
        return True


class Assembly:
    def __init__(self, ident, main, secondaries=(), subs=()):
        self.Identifier = SimpleNamespace(ID=ident)
        self.main, self.secondaries, self.subs = main, list(secondaries), list(subs)
        self.parent = None
        for assembly in subs:
            assembly.parent = self
        for part in [main, *secondaries]:
            part.assembly = self

    def GetAssembly(self):
        return self.parent

    def GetMainPart(self):
        return self.main

    def GetSecondaries(self):
        return self.secondaries

    def GetSubAssemblies(self):
        return self.subs


def enumerator(items):
    result = Mock()
    iterator = iter(list(items))

    def move_next():
        result.Current = next(iterator, None)
        return result.Current is not None

    result.MoveNext.side_effect = move_next
    return result


def make_utils(selected, model_parts=()):
    """TeklaUtils over fake parts; `selected` is the Tekla selection."""
    Boolean.made, Boolean.removes = [], 100.0
    utils = TeklaUtils.__new__(TeklaUtils)
    utils.TSM = Mock()
    utils.TSM.Part, utils.TSM.Assembly, utils.TSM.BooleanPart = Part, Assembly, Boolean
    utils.TSO = Mock()
    utils.TSG = Mock()
    utils.TSG.Point = lambda *c: c
    everything = list({p.Identifier.ID: p for p in [*selected, *model_parts]}.values())
    utils.model = Mock()
    utils.model.SelectModelObject.side_effect = lambda identifier: next(
        p for p in everything if p.Identifier is identifier)
    utils.model.GetModelObjectSelector.return_value.GetAllObjects.side_effect = (
        lambda: enumerator(everything))
    utils.get_selected_objects = Mock(return_value=list(selected))
    utils.select_objects = Mock()
    return utils


def picked(utils):
    (objects,), _ = utils.select_objects.call_args
    return [o.Identifier.ID for o in objects]


# Assemblies and main parts

def test_main_parts_of_the_selection_are_selected_once_each():
    main, plate = Part(1), Part(2)
    Assembly(10, main, [plate])
    utils = make_utils([plate, main])

    assert utils.select_assemblies_or_main_parts("main_parts") == (1, 1)
    assert picked(utils) == [1]


def test_assemblies_select_every_part_including_subassemblies():
    main, plate, sub_main = Part(1), Part(2), Part(3)
    sub = Assembly(11, sub_main)
    Assembly(10, main, [plate], [sub])
    utils = make_utils([plate])

    assert utils.select_assemblies_or_main_parts("assemblies") == (1, 3)
    assert picked(utils) == [1, 2, 3]


def test_a_subassembly_part_leads_to_the_whole_assembly():
    main, sub_main = Part(1), Part(3)
    Assembly(10, main, subs=[Assembly(11, sub_main)])
    utils = make_utils([sub_main])

    assert utils.select_assemblies_or_main_parts("assemblies") == (1, 2)
    assert picked(utils) == [1, 3]


def test_selection_without_parts_is_refused():
    utils = make_utils([])

    with pytest.raises(ValueError, match="Select parts"):
        utils.select_assemblies_or_main_parts("main_parts")


# Labels

def test_label_is_drawn_at_the_middle_of_each_part():
    utils = make_utils([Part(1, (0, 0, 0), (10, 20, 30))])
    utils.get_user_defined_attributes = Mock(return_value={"comment": "check"})

    drawn, empty = utils.draw_labels(["position", "profile", "weight", "comment"])

    point, text, _ = utils.TSM.UI.GraphicsDrawer.return_value.DrawText.call_args.args
    assert point == (5, 10, 15)
    assert text == "B/1 | P | 12.35 kg | check"
    assert (drawn, empty) == (1, [])


def test_label_shows_a_dash_and_reports_a_property_no_part_has():
    utils = make_utils([Part(1)])
    utils.get_user_defined_attributes = Mock(return_value={})

    drawn, empty = utils.draw_labels(["name", "nothing"])

    text = utils.TSM.UI.GraphicsDrawer.return_value.DrawText.call_args.args[1]
    assert text == "part-1 | -"
    assert empty == ["nothing"]


def test_labels_need_an_active_view():
    utils = make_utils([Part(1)])
    utils.TSM.UI.ViewHandler.GetActiveView.return_value = None

    with pytest.raises(TeklaAPIError, match="view"):
        utils.draw_labels(["name"])


# Cutting

def beam_and_cutter():
    target = Part(1, (0, 0, 0), (100, 10, 10))
    cutter = Part(2, (40, -5, 0), (60, 15, 10), cls="0", profile="C")
    return target, cutter


def test_selected_class_0_part_cuts_the_other_selected_part():
    target, cutter = beam_and_cutter()
    utils = make_utils([target, cutter])

    result = utils.cut_with_zero_class_parts()

    assert (result["cuts"], result["parts"], result["cutters"]) == (1, 1, 1)
    assert result["from_selection"]
    assert Boolean.made[0].OperativePart is cutter
    assert cutter.Class == "BlOpCl"
    cutter.Delete.assert_not_called()


def test_class_0_parts_are_found_in_the_model_when_none_is_selected():
    target, cutter = beam_and_cutter()
    far_away = Part(3, (500, 0, 0), (510, 10, 10), cls="0")
    utils = make_utils([target], [cutter, far_away])

    result = utils.cut_with_zero_class_parts(delete_cutting_parts=True)

    assert result["cuts"] == 1 and not result["from_selection"]
    cutter.Delete.assert_called_once()
    far_away.Delete.assert_not_called()


def test_a_cut_that_removes_nothing_is_taken_back():
    target, cutter = beam_and_cutter()
    utils = make_utils([target, cutter])
    Boolean.removes = 0.0

    result = utils.cut_with_zero_class_parts(delete_cutting_parts=True)

    assert result["cuts"] == 0
    Boolean.made[0].Delete.assert_called_once()
    cutter.Delete.assert_not_called()


def test_an_existing_cut_is_not_made_twice():
    target, cutter = beam_and_cutter()
    target.booleans = [Boolean(Part(9, cutter.low, cutter.high, profile="C"))]
    utils = make_utils([target, cutter])

    result = utils.cut_with_zero_class_parts()

    assert (result["cuts"], result["already"]) == (0, 1)
    assert Boolean.made == []


def test_cutting_needs_a_part_that_is_not_class_0():
    _, cutter = beam_and_cutter()
    utils = make_utils([cutter])

    with pytest.raises(ValueError, match="not class 0"):
        utils.cut_with_zero_class_parts()


# Converting cuts to parts

def cut_beam(kind="cut"):
    operative = Part(9, (40, 0, 0), (60, 10, 10), cls="BlOpCl", profile="C")
    target = Part(1, (0, 0, 0), (100, 10, 10))
    target.booleans = [Boolean(operative, kind)]
    return target, operative


def test_cut_becomes_a_real_class_0_part_and_stays():
    target, operative = cut_beam()
    utils = make_utils([target])

    result = utils.convert_cuts_to_parts()

    assert (result["created"], result["existing"], result["removed"]) == (1, 0, 0)
    operative.Insert.assert_called_once()
    assert operative.Class == "0"
    target.booleans[0].Delete.assert_not_called()


def test_cut_can_be_removed_once_its_part_exists():
    target, operative = cut_beam()
    utils = make_utils([target])

    result = utils.convert_cuts_to_parts(remove_cuts=True)

    assert result["removed"] == 1
    target.booleans[0].Delete.assert_called_once()


def test_no_second_part_where_one_already_is():
    target, operative = cut_beam()
    twin = Part(2, operative.low, operative.high, cls="0", profile="C")
    utils = make_utils([target], [twin])

    result = utils.convert_cuts_to_parts()

    assert (result["created"], result["existing"]) == (0, 1)
    operative.Insert.assert_not_called()


def test_added_material_is_not_converted():
    target, operative = cut_beam(kind="add")
    utils = make_utils([target])

    assert utils.convert_cuts_to_parts()["created"] == 0
    operative.Insert.assert_not_called()


# Replies

@pytest.mark.parametrize("name, args, method, result, expected", [
    ("select_elements_assemblies_or_main_parts", {"selection_type": "assemblies"},
     "select_assemblies_or_main_parts", (2, 7), "7 part(s) from 2 assembly(ies)"),
    ("select_elements_assemblies_or_main_parts", {"selection_type": "main_parts"},
     "select_assemblies_or_main_parts", (2, 2), "2 main part(s)"),
    ("draw_elements_labels", {"label_properties": ["name"]},
     "draw_labels", (3, []), "Labelled 3 parts"),
    ("cut_elements_with_zero_class_parts", {}, "cut_with_zero_class_parts",
     {"cuts": 2, "parts": 1, "cutters": 2, "already": 0, "failed": 0,
      "deleted": 0, "from_selection": False}, "from the whole model"),
    ("convert_cut_parts_to_real_parts", {}, "convert_cuts_to_parts",
     {"created": 2, "existing": 1, "removed": 0, "failed": 0}, "Created 2"),
])
def test_reply_says_what_happened(name, args, method, result, expected, monkeypatch):
    tekla = Mock()
    getattr(tekla, method).return_value = result
    monkeypatch.setattr(mcp_server, "tekla_utils", tekla)

    reply = asyncio.run(mcp_server.handle_tool_call(name, args))

    assert expected in reply
