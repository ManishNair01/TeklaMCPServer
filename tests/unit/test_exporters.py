"""Tests for the export tools: file writers, part reading and the MCP handlers."""

import asyncio
import csv
import re
from types import SimpleNamespace
from unittest.mock import Mock, patch

import openpyxl
import pytest

import exporters
import mcp_server
from exporters import PartRecord, SolidRecord
from models import Settings
from tekla_utils import TeklaUtils, TeklaAPIError


def record(name="BEAM", profile="ISMB300", material_type="Steel", length=6000.0,
           weight=276.0, thickness=None, guid="g1"):
    return PartRecord(guid=guid, name=name, profile=profile, material="S355JR",
                      material_type=material_type, part_class="2", length=length,
                      weight=weight, plate_thickness=thickness)


RECORDS = [
    record(guid="g1"),
    record(guid="g2", weight=100.5),
    record(guid="g3", name="BASE PLATE", profile="PL25*450", length=450.0,
           weight=39.74, thickness=25.0),
    record(guid="g4", name="STIFFENER", profile="25", length=100.0,
           weight=1.0, thickness=25.0),
    record(guid="g5", name="SLAB", profile="150", material_type="Concrete",
           weight=51840.0, thickness=150.0),
]


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


class TestTotals:
    def test_sections_are_steel_and_not_plates(self):
        assert exporters.section_totals(RECORDS) == [
            ["Steel section", "ISMB300", 2, 12.0, 376.5]]

    def test_plates_are_grouped_by_thickness_and_leave_out_concrete(self):
        assert exporters.plate_totals(RECORDS) == [
            ["Steel plate", "25 mm", 2, None, 40.74]]

    def test_material_summary(self):
        assert exporters.material_totals(RECORDS) == [
            ["Material type", "Concrete", 1, None, 51840.0],
            ["Material type", "Steel", 4, None, 417.24],
            ["Total", "All parts", 5, None, 52257.24]]

    def test_missing_weight_counts_the_part(self):
        rows = exporters.section_totals([record(weight=None, length=None)])
        assert rows == [["Steel section", "ISMB300", 1, 0.0, 0]]


class TestPartListFiles:
    def test_csv_writes_parts_and_totals(self, tmp_path):
        parts, totals = exporters.write_csv(RECORDS, str(tmp_path / "list.csv"))

        rows = read_csv(parts)
        assert [r["GUID"] for r in rows] == ["g5", "g4", "g1", "g2", "g3"]
        assert rows[0]["Weight (kg)"] == "51840.0"
        assert totals.endswith("list_totals.csv")
        assert {r["Group"] for r in read_csv(totals)} == {
            "Steel section", "Steel plate", "Material type", "Total"}

    def test_csv_does_not_replace_an_existing_totals_file(self, tmp_path):
        (tmp_path / "list_totals.csv").write_text("keep")
        with pytest.raises(ValueError, match="already exists"):
            exporters.write_csv(RECORDS, str(tmp_path / "list.csv"))
        assert not (tmp_path / "list.csv").exists()
        assert (tmp_path / "list_totals.csv").read_text() == "keep"

    def test_xlsx_sheets_and_values(self, tmp_path):
        path = exporters.write_xlsx(RECORDS, str(tmp_path / "list.xlsx"))

        book = openpyxl.load_workbook(path)
        assert book.sheetnames == ["Parts", "Section totals", "Plate totals", "Summary"]
        assert book["Parts"].max_row == 1 + len(RECORDS)
        assert [c.value for c in book["Section totals"][2]] == [
            "Steel section", "ISMB300", 2, 12, 376.5]

    def test_a_name_like_a_formula_stays_text(self, tmp_path):
        parts = [record(name="=1+1")]
        xlsx = exporters.write_xlsx(parts, str(tmp_path / "a.xlsx"))
        csv_file = exporters.write_csv(parts, str(tmp_path / "a.csv"))[0]

        cell = openpyxl.load_workbook(xlsx)["Parts"]["B2"]
        assert (cell.value, cell.data_type) == ("=1+1", "s")
        assert read_csv(csv_file)[0]["Name"] == "'=1+1"


class TestExportPath:
    def resolve(self, folder, file_path=None, extension=".csv", overwrite=False):
        return exporters.resolve_export_path(file_path, str(folder), "model",
                                             extension, overwrite)

    def test_default_name_is_in_the_default_folder(self, tmp_path):
        path = self.resolve(tmp_path / "Exports")
        assert re.fullmatch(r"model_\d{8}_\d{6}\.csv", path.rsplit("\\", 1)[-1]
                            .rsplit("/", 1)[-1])
        assert (tmp_path / "Exports").is_dir()

    @pytest.mark.parametrize("outside", [
        "../parts.csv", "sub/../../parts.csv", "C:/elsewhere/parts.csv",
        "Z:/parts.csv"])
    def test_a_path_out_of_the_exports_folder_is_refused(self, tmp_path, outside):
        with pytest.raises(ValueError, match="only saved in"):
            self.resolve(tmp_path / "Exports", outside)
        assert not (tmp_path / "parts.csv").exists()

    def test_subfolder_of_the_exports_folder_is_allowed(self, tmp_path):
        path = self.resolve(tmp_path, "demo/parts.csv")
        assert path == str(tmp_path / "demo" / "parts.csv")

    def test_relative_name_gets_the_extension(self, tmp_path):
        assert self.resolve(tmp_path, "parts") == str(tmp_path / "parts.csv")

    def test_stp_is_accepted_for_step(self, tmp_path):
        assert self.resolve(tmp_path, "a.stp", ".step").endswith("a.stp")

    def test_wrong_extension_is_refused(self, tmp_path):
        with pytest.raises(ValueError, match="must end in .csv"):
            self.resolve(tmp_path, "settings.json")

    def test_existing_file_needs_overwrite(self, tmp_path):
        (tmp_path / "parts.csv").write_text("x")
        with pytest.raises(ValueError, match="already exists"):
            self.resolve(tmp_path, "parts.csv")
        assert self.resolve(tmp_path, "parts.csv", overwrite=True)


def box_faces(size=10.0, at=0.0):
    """The six faces of a cube, deliberately wound the wrong way."""
    s, a = size, at
    p = lambda x, y, z: (x * s + a, y * s, z * s)
    faces = [
        ([p(0, 0, 0), p(0, 1, 0), p(1, 1, 0), p(1, 0, 0)], (0, 0, -1)),
        ([p(0, 0, 1), p(1, 0, 1), p(1, 1, 1), p(0, 1, 1)], (0, 0, 1)),
        ([p(0, 0, 0), p(1, 0, 0), p(1, 0, 1), p(0, 0, 1)], (0, -1, 0)),
        ([p(0, 1, 0), p(0, 1, 1), p(1, 1, 1), p(1, 1, 0)], (0, 1, 0)),
        ([p(0, 0, 0), p(0, 0, 1), p(0, 1, 1), p(0, 1, 0)], (-1, 0, 0)),
        ([p(1, 0, 0), p(1, 1, 0), p(1, 1, 1), p(1, 0, 1)], (1, 0, 0)),
    ]
    return [exporters.orient_face([loop[::-1]], normal) for loop, normal in faces]


class TestStep:
    def write(self, tmp_path, solids):
        path = tmp_path / "parts.step"
        result = exporters.write_step(solids, str(path))
        return result, path.read_text(encoding="ascii")

    def test_orient_face_puts_the_outer_loop_first_and_holes_opposite(self):
        outer = [(0, 0, 0), (0, 10, 0), (10, 10, 0), (10, 0, 0)]
        hole = [(2, 2, 0), (4, 2, 0), (4, 4, 0), (2, 4, 0)]
        first, second = exporters.orient_face([hole, outer], (0, 0, 1))
        assert exporters.newell(first)[2] == 200
        assert exporters.newell(second)[2] == -8

    def test_closed_cube_is_one_solid(self, tmp_path):
        faces = box_faces()
        assert exporters.is_closed(faces)
        assert exporters.signed_volume(faces) == pytest.approx(1000)

        result, text = self.write(tmp_path, [SolidRecord("g1", "BOX", faces)])

        assert result == {"solids": ["g1"], "surfaces": [], "skipped": []}
        assert text.startswith("ISO-10303-21;")
        assert text.rstrip().endswith("END-ISO-10303-21;")
        for entity, count in (("MANIFOLD_SOLID_BREP", 1), ("ADVANCED_FACE", 6),
                              ("EDGE_CURVE", 12), ("ORIENTED_EDGE", 24),
                              ("VERTEX_POINT", 8)):
            assert len(re.findall(rf"={entity}\(", text)) == count, entity

    def test_every_reference_exists(self, tmp_path):
        _, text = self.write(tmp_path, [SolidRecord("g1", "BOX", box_faces())])
        defined = set(re.findall(r"^#(\d+)=", text, re.M))
        assert set(re.findall(r"#(\d+)", text)) <= defined

    def test_separate_lumps_are_separate_solids(self, tmp_path):
        faces = box_faces() + box_faces(at=50)
        _, text = self.write(tmp_path, [SolidRecord("g1", "BOX", faces)])
        assert text.count("=MANIFOLD_SOLID_BREP(") == 2
        assert text.count("=PRODUCT(") == 1

    def test_open_solid_is_written_as_surfaces(self, tmp_path):
        solid = SolidRecord("g1", "BOX", box_faces()[:5])
        result, text = self.write(tmp_path, [solid])
        assert result["surfaces"] == ["g1"]
        assert "OPEN_SHELL" in text and "MANIFOLD_SOLID_BREP" not in text

    def test_part_without_faces_is_skipped(self, tmp_path):
        solids = [SolidRecord("g1", "BOX", box_faces()), SolidRecord("g2", "X", [])]
        assert self.write(tmp_path, solids)[0]["skipped"] == ["g2"]

    def test_nothing_to_write_is_an_error(self, tmp_path):
        with pytest.raises(ValueError):
            exporters.write_step([SolidRecord("g2", "X", [])], str(tmp_path / "a.step"))
        assert not (tmp_path / "a.step").exists()

    def test_names_are_escaped(self, tmp_path):
        solid = SolidRecord("g1", "Bob's Ø", box_faces())
        _, text = self.write(tmp_path, [solid])
        assert "'Bob''s \\X2\\00D8\\X0\\'" in text


class Part:
    """Stands in for Tekla.Structures.Model.Part."""

    def __init__(self, profile="ISMB300", material="S355JR", **report):
        self.Name = "BEAM"
        self.Class = "2"
        self.Profile = SimpleNamespace(ProfileString=profile)
        self.Material = SimpleNamespace(MaterialString=material)
        self.Identifier = SimpleNamespace(GUID=SimpleNamespace(ToString=lambda: "g1"))
        self.report = report

    def GetReportProperty(self, name, default):
        return name in self.report, self.report.get(name, default)


@pytest.fixture
def utils():
    with patch.object(TeklaUtils, '_load_tekla_assemblies'), \
         patch.object(TeklaUtils, '_initialize_model'):
        tekla = TeklaUtils(Settings(tekla_path="unused",
                                    content_attributes_file_path="unused"))
    tekla.TSM = SimpleNamespace(Part=Part)
    tekla.model = Mock()
    known = {"S355JR": "MATERIAL_STEEL", "M30": "MATERIAL_CONCRETE"}

    def material_item():
        item = Mock()

        def select(name):
            item.Type.ToString.return_value = known.get(name)
            return name in known

        item.Select.side_effect = select
        return item

    tekla.TSC = SimpleNamespace(MaterialItem=material_item)
    return tekla


class TestReadParts:
    def test_selected_parts_leave_out_other_objects(self, utils):
        part = Part()
        utils.get_selected_objects = Mock(return_value=[part, object()])
        assert utils.get_export_parts() == [part]

    def test_nothing_selected_is_an_error(self, utils):
        utils.get_selected_objects = Mock(return_value=[object()])
        with pytest.raises(ValueError, match="whole_model"):
            utils.get_export_parts()

    def test_whole_model_reads_every_part(self, utils):
        part = Part()
        selector = utils.model.GetModelObjectSelector.return_value
        selector.GetAllObjects.return_value = [object(), part]
        assert utils.get_export_parts(whole_model=True) == [part]

    def test_records_use_report_properties_and_the_material_catalog(self, utils):
        beam = Part(PROFILE_TYPE="I", LENGTH=6000.0, WEIGHT=276.0,
                    HEIGHT=300.0, WIDTH=140.0)
        plate = Part("8", PROFILE_TYPE="B", HEIGHT=1200.0, WIDTH=8.0)
        slab = Part("150", "M30", PROFILE_TYPE="B", HEIGHT=12000.0, WIDTH=150.0)
        odd = Part(material="MYSTERY")

        records = utils.get_part_records([beam, plate, slab, odd])

        assert [r.material_type for r in records] == [
            "Steel", "Steel", "Concrete", "Unknown"]
        assert [r.plate_thickness for r in records] == [None, 8.0, 150.0, None]
        assert (records[0].length, records[0].weight) == (6000.0, 276.0)
        assert records[1].weight is None


@pytest.fixture
def ifc_utils(utils, tmp_path):
    """TeklaUtils whose IFC exporter writes a stub file."""
    operation = Mock()

    def write(path, *args):
        with open(path, "w") as f:
            f.write("ISO-10303-21;")
        return True

    operation.CreateIFC4ExportFromAll.side_effect = write
    operation.CreateIFC4ExportFromSelected.side_effect = write
    utils.TSO = SimpleNamespace(Operation=operation)
    utils.TS = SimpleNamespace(TeklaStructuresSettings=SimpleNamespace(
        GetAdvancedOption=lambda name, default: (True, str(tmp_path))))
    return utils


def add_ifc_property_file(data_dir):
    folder = data_dir / "Environments" / "common" / "collaboration" / "ifc"
    folder.mkdir(parents=True)
    (folder / "Reference view default properties (IFC4).xml").write_text("<x/>")


class TestIfc:
    @pytest.mark.parametrize("whole_model, method", [
        (True, "CreateIFC4ExportFromAll"), (False, "CreateIFC4ExportFromSelected")])
    def test_uses_tekla_exporter_with_its_property_sets(
            self, ifc_utils, tmp_path, whole_model, method):
        add_ifc_property_file(tmp_path)

        assert ifc_utils.export_ifc(str(tmp_path / "a.ifc"), whole_model) is True

        args = getattr(ifc_utils.TSO.Operation, method).call_args.args
        assert args[0] == str(tmp_path / "a.ifc")
        assert [p.rsplit("\\", 1)[-1].rsplit("/", 1)[-1] for p in args[4]] == [
            "Reference view default properties (IFC4).xml"]

    def test_says_when_the_property_file_is_missing(self, ifc_utils, tmp_path):
        assert ifc_utils.export_ifc(str(tmp_path / "a.ifc")) is False

    @pytest.mark.parametrize("returned", [True, False])
    def test_no_new_file_is_an_error(self, ifc_utils, tmp_path, returned):
        (tmp_path / "a.ifc").write_text("old")
        operation = ifc_utils.TSO.Operation
        operation.CreateIFC4ExportFromSelected.side_effect = lambda *args: returned
        with pytest.raises(TeklaAPIError, match="did not write"):
            ifc_utils.export_ifc(str(tmp_path / "a.ifc"))


@pytest.fixture
def server_tekla(monkeypatch, tmp_path):
    tekla = Mock()
    tekla.get_model_info.return_value = {"name": "Demo.db1", "path": str(tmp_path)}
    tekla.get_export_parts.return_value = [object()]
    tekla.get_part_records.return_value = RECORDS
    tekla.get_part_solids.return_value = [SolidRecord("g1", "BOX", box_faces())]
    monkeypatch.setattr(mcp_server, "tekla_utils", tekla)
    return tekla


class TestExportTools:
    def call(self, name, **args):
        return asyncio.run(mcp_server.handle_tool_call(name, args))

    @pytest.mark.parametrize("name, pattern", [
        ("export_to_csv", "Demo_*.csv"),
        ("export_to_xlsx", "Demo_*.xlsx"),
        ("export_to_step", "Demo_*.step"),
        ("export_to_ifc", "Demo_*.ifc"),
    ])
    def test_writes_to_the_model_exports_folder(self, server_tekla, tmp_path,
                                                name, pattern):
        server_tekla.export_ifc.side_effect = lambda path, whole: open(path, "w").close()
        reply = self.call(name)

        written = list((tmp_path / "Exports").glob(pattern))
        assert written and str(written[0]) in reply
        server_tekla.get_export_parts.assert_called_once_with(False)

    def test_whole_model_is_passed_on(self, server_tekla):
        reply = self.call("export_to_csv", whole_model=True)
        server_tekla.get_export_parts.assert_called_once_with(True)
        assert "Steel: 4 parts, 417.24 kg" in reply

    def test_ifc_does_not_replace_teklas_side_files(self, server_tekla, tmp_path):
        (tmp_path / "Exports").mkdir()
        (tmp_path / "Exports" / "a.htm").write_text("keep")
        with pytest.raises(ValueError, match="already exists"):
            self.call("export_to_ifc", file_path="a.ifc")
        server_tekla.export_ifc.assert_not_called()

    def test_tools_are_listed(self):
        names = {tool.name for tool in asyncio.run(mcp_server.list_tools())}
        assert {"export_to_csv", "export_to_xlsx", "export_to_step",
                "export_to_ifc"} <= names
