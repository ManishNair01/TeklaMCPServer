"""Tests for report generation."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

import mcp_server
import reports
from models import Settings
from tekla_utils import TeklaUtils, TeklaAPIError


@pytest.fixture
def model_dir(tmp_path):
    for name in ("Bolt_List.rpt", "Parts (Excel).xls.rpt", "notes.txt"):
        (tmp_path / name).write_text("x")
    return tmp_path


class TestTemplates:
    def test_all_templates_in_the_model_folder(self, model_dir):
        assert reports.choose_templates(None, str(model_dir)) == [
            "Bolt_List", "Parts (Excel).xls"]

    def test_chosen_by_name_ignoring_case_and_extension(self, model_dir):
        assert reports.choose_templates(
            ["bolt_list.RPT", "Bolt_List"], str(model_dir)) == ["Bolt_List"]

    @pytest.mark.parametrize("name", ["Missing", "../Bolt_List"])
    def test_unknown_name_lists_what_there_is(self, model_dir, name):
        with pytest.raises(ValueError, match="Bolt_List"):
            reports.choose_templates([name], str(model_dir))

    def test_no_templates_is_an_error(self, tmp_path):
        with pytest.raises(ValueError, match="no report templates"):
            reports.choose_templates(None, str(tmp_path))

    @pytest.mark.parametrize("template, file_name", [
        ("Bolt_List", "Bolt_List.xsr"),
        ("Parts (Excel).xls", "Parts (Excel).xls"),
        ("List v1.2", "List v1.2.xsr"),
    ])
    def test_report_file_name(self, template, file_name):
        assert reports.report_file_name(template) == file_name


class TestWaitForReport:
    def test_new_file_is_found(self, tmp_path):
        (tmp_path / "a.xsr").write_text("done")
        assert reports.wait_for_report(str(tmp_path / "a.xsr"), None,
                                       timeout=1, interval=0.01)

    def test_old_file_does_not_count(self, tmp_path):
        path = tmp_path / "a.xsr"
        path.write_text("old")
        before = reports.modified_time(str(path))
        assert not reports.wait_for_report(str(path), before,
                                           timeout=0.05, interval=0.01)


@pytest.fixture
def utils():
    with patch.object(TeklaUtils, '_load_tekla_assemblies'), \
         patch.object(TeklaUtils, '_initialize_model'):
        tekla = TeklaUtils(Settings(tekla_path="unused",
                                    content_attributes_file_path="unused"))
    tekla.TSO = SimpleNamespace(Operation=Mock())
    return tekla


class TestCreateReport:
    @pytest.mark.parametrize("selected_only, method", [
        (False, "CreateReportFromAll"), (True, "CreateReportFromSelected")])
    def test_asks_tekla(self, utils, selected_only, method):
        create = getattr(utils.TSO.Operation, method)
        create.return_value = True
        assert utils.create_report("Bolt_List", "out.xsr", selected_only)
        create.assert_called_once_with("Bolt_List", "out.xsr", "", "", "")

    def test_api_failure(self, utils):
        utils.TSO.Operation.CreateReportFromAll.side_effect = Exception("boom")
        with pytest.raises(TeklaAPIError):
            utils.create_report("Bolt_List", "out.xsr")


class TestGenerateReportsTool:
    @pytest.fixture
    def tekla(self, monkeypatch, model_dir):
        tekla = Mock()
        tekla.get_model_info.return_value = {"name": "Demo.db1", "path": str(model_dir)}
        tekla.is_numbering_up_to_date.return_value = True

        def create(template, path, selected_only):
            with open(path, "w") as f:
                f.write(template)
            return True

        tekla.create_report.side_effect = create
        monkeypatch.setattr(mcp_server, "tekla_utils", tekla)
        return tekla

    def call(self, **args):
        return asyncio.run(mcp_server.handle_tool_call("generate_reports", args))

    def test_writes_every_report_to_the_reports_folder(self, tekla, model_dir):
        reply = self.call()

        assert "Generated 2 of 2 reports" in reply
        assert (model_dir / "Reports" / "Bolt_List.xsr").exists()
        assert (model_dir / "Reports" / "Parts (Excel).xls").exists()
        assert "Warning" not in reply

    def test_reports_what_tekla_would_not_write(self, tekla):
        tekla.create_report.side_effect = lambda *args: False
        reply = self.call(templates=["Bolt_List"])
        assert "Generated 0 of 1" in reply and "did not write: Bolt_List" in reply

    def test_warns_when_numbering_is_out_of_date(self, tekla):
        tekla.is_numbering_up_to_date.return_value = False
        assert "numbering is not up to date" in self.call(templates=["Bolt_List"])

    def test_selected_only_needs_a_selection(self, tekla):
        tekla.get_selected_objects.return_value = []
        assert "Nothing is selected" in self.call(selected_only=True)
        tekla.create_report.assert_not_called()

    def test_tool_is_listed(self):
        names = {tool.name for tool in asyncio.run(mcp_server.list_tools())}
        assert "generate_reports" in names
