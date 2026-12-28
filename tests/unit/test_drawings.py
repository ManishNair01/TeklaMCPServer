"""Unit tests for listing, creating and printing drawings (mock-based)."""

import asyncio
import os
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

import drawings
import mcp_server
import printing
import reports


def make_drawing(type_name, mark, label, name="STANDARD", status="DrawingIsUpToDate"):
    drawing = Mock()
    drawing.GetType.return_value = SimpleNamespace(__name__=type_name)
    drawing.GetType.return_value.Name = type_name
    drawing.Mark = mark
    drawing.Name = name
    drawing.Title1 = " "
    drawing.UpToDateStatus = status
    drawing.GetPlotFileName.return_value = label
    return drawing


def make_utils(tmp_path, existing=(), positions=(), up_to_date=True):
    """positions: the part position of each selected part."""
    utils = MagicMock()
    utils.get_model_info.return_value = {"path": str(tmp_path)}
    utils._model_coordinates.return_value = nullcontext()
    handler = utils.TSD.DrawingHandler.return_value
    handler.GetConnectionStatus.return_value = True
    handler.IsAnyDrawingOpen.return_value = False
    handler.GetDrawings.side_effect = lambda: list(existing)

    parts = []
    for number, position in enumerate(positions):
        part = Mock()
        part.Identifier = number
        part.position = position
        parts.append(part)
    utils._selected_parts.return_value = parts
    utils._report.side_effect = lambda part, name, default: part.position
    utils.TSO.Operation.IsNumberingUpToDate.return_value = up_to_date
    return utils


def pdf(width=594, height=420):
    """The start of a PDF whose page is that many millimetres."""
    return (f"%PDF-1.4\n/MediaBox[0 0 {width * 72 / 25.4:.3f} "
            f"{height * 72 / 25.4:.3f}]").encode()


def writes_pdf(drawing, attributes, path):
    with open(path, "wb") as handle:
        handle.write(pdf())
    return True


def test_parts_with_the_same_number_share_one_drawing(tmp_path):
    utils = make_utils(tmp_path, positions=["P1", "P1", "P2"])

    result = drawings.create_part_drawings(utils, "single_part")

    assert result == {"created": ["P1", "P2"], "existed": [], "failed": []}
    assert utils.TSD.SinglePartDrawing.call_count == 2


def test_a_position_that_has_a_drawing_is_left_alone(tmp_path):
    existing = [make_drawing("SinglePartDrawing", "[P.1]", "P1 - STANDARD")]
    utils = make_utils(tmp_path, existing, positions=["P1"])

    result = drawings.create_part_drawings(utils, "single_part")

    assert result["existed"] == ["P1"]
    utils.TSD.SinglePartDrawing.assert_not_called()


def test_unnumbered_parts_are_refused(tmp_path):
    utils = make_utils(tmp_path, positions=["P0(?)"], up_to_date=False)

    with pytest.raises(ValueError, match="run_numbering"):
        drawings.create_part_drawings(utils, "single_part")
    utils.TSD.SinglePartDrawing.assert_not_called()


@pytest.mark.parametrize("create", [
    lambda utils: drawings.create_part_drawings(utils, "assembly"),
    lambda utils: drawings.create_general_arrangement(utils),
    lambda utils: drawings.print_drawings(utils),
])
def test_an_open_drawing_is_never_closed_for_the_user(tmp_path, create):
    utils = make_utils(tmp_path, positions=["P1"])
    handler = utils.TSD.DrawingHandler.return_value
    handler.IsAnyDrawingOpen.return_value = True

    with pytest.raises(ValueError, match="open in Tekla"):
        create(utils)
    handler.CloseActiveDrawing.assert_not_called()


def test_missing_drawing_properties_are_refused(tmp_path):
    utils = make_utils(tmp_path, positions=["P1"])
    utils._settings_folders.return_value = [str(tmp_path)]

    with pytest.raises(ValueError, match="workshop.wd"):
        drawings.create_part_drawings(utils, "single_part", "workshop")


def make_model(utils, low, high):
    part = Mock()
    solid = part.GetSolid.return_value
    solid.MinimumPoint = SimpleNamespace(X=low[0], Y=low[1], Z=low[2])
    solid.MaximumPoint = SimpleNamespace(X=high[0], Y=high[1], Z=high[2])
    utils._all_parts.return_value = [part]


def test_the_scale_fits_the_model(tmp_path):
    utils = make_utils(tmp_path)
    make_model(utils, (0, 0, 0), (9400, 8800, 4900))

    made = drawings.create_general_arrangement(utils)

    assert made["scale"] == 50 and made["views"] == ["plan", "front", "side"]
    assert utils.TSD.View.return_value.Insert.call_count == 3
    utils.TSD.DrawingHandler.return_value.SetActiveDrawing.assert_called_once()


def test_a_drawing_that_cannot_be_finished_is_removed(tmp_path):
    utils = make_utils(tmp_path)
    make_model(utils, (0, 0, 0), (1000, 1000, 1000))
    utils.TSD.View.return_value.Insert.return_value = False
    handler = utils.TSD.DrawingHandler.return_value
    handler.IsAnyDrawingOpen.side_effect = [False, True]

    with pytest.raises(ValueError, match="plan view"):
        drawings.create_general_arrangement(utils)
    handler.CloseActiveDrawing.assert_called_once_with(False)
    utils.TSD.GADrawing.return_value.Delete.assert_called_once()


def test_a_side_view_looks_along_x():
    start, end = drawings._view_area(drawings.VIEWS["side"], (0, 100, 200), (1000, 2000, 3000))

    assert start == [-400, -300, -500]
    assert end == [2500, 3500, 1500]


def test_printing_by_mark(tmp_path):
    existing = [make_drawing("SinglePartDrawing", "[P.1]", "P1 - STANDARD"),
                make_drawing("SinglePartDrawing", "[P.2]", "P2 - STANDARD",
                             status="PartsWereModified")]
    utils = make_utils(tmp_path, existing)
    utils.TSD.DrawingHandler.return_value.PrintDrawing.side_effect = writes_pdf

    result = drawings.print_drawings(utils, ["p2"])

    assert result["files"] == [str(tmp_path / "PlotFiles" / "P2 - STANDARD.pdf")]
    assert result["out_of_date"] == ["P2 - STANDARD (PartsWereModified)"]


def test_a_name_that_matches_nothing_is_reported(tmp_path):
    utils = make_utils(tmp_path, [make_drawing("GADrawing", "[1]", "1 - GA")])

    with pytest.raises(ValueError, match="P9"):
        drawings.print_drawings(utils, ["P9"])


def test_an_existing_pdf_is_not_replaced(tmp_path):
    utils = make_utils(tmp_path, [make_drawing("GADrawing", "[1]", "1 - GA")])
    (tmp_path / "PlotFiles").mkdir()
    (tmp_path / "PlotFiles" / "1 - GA.pdf").write_text("old")

    with pytest.raises(ValueError, match="already exists"):
        drawings.print_drawings(utils)
    utils.TSD.DrawingHandler.return_value.PrintDrawing.assert_not_called()


def one_ga(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    utils = make_utils(tmp_path, [make_drawing("GADrawing", "[1]", "1 - GA")])
    return utils, utils.TSD.DrawingHandler.return_value


def print_log(tmp_path, line):
    logs = tmp_path / "appdata" / "Trimble" / "Tekla Structures" / "2026.0" / "Logs"
    logs.mkdir(parents=True, exist_ok=True)
    with open(logs / "DPMPrinter-1.log", "a") as handle:
        handle.write(f"[1/1/2027 1:00:00 PM] : {line}\n")


def test_a_print_that_writes_nothing_has_failed_and_says_why(tmp_path, monkeypatch):
    utils, handler = one_ga(tmp_path, monkeypatch)
    handler.PrintDrawing.return_value = True

    result = drawings.print_drawings(utils)

    assert result["files"] == []
    [(label, reason)] = result["failed"]
    assert label == "1 - GA" and "logged no error" in reason


def test_the_error_tekla_logged_is_passed_on(tmp_path, monkeypatch):
    utils, handler = one_ga(tmp_path, monkeypatch)

    def fails(drawing, attributes, path):
        print_log(tmp_path, "Information : DPMPrinter started")
        print_log(tmp_path, "Error       : Print to PDF: Error writing pdf: Access denied")
        return True

    handler.PrintDrawing.side_effect = fails

    [(_, reason)] = drawings.print_drawings(utils)["failed"]

    assert reason.endswith("Print to PDF: Error writing pdf: Access denied")


def test_a_refused_print_names_the_likely_cause(tmp_path, monkeypatch):
    utils, handler = one_ga(tmp_path, monkeypatch)
    handler.PrintDrawing.return_value = False

    [(_, reason)] = drawings.print_drawings(utils)["failed"]

    assert "DPMPrinterCommand.exe" in reason


def test_an_api_error_fails_that_drawing_only(tmp_path, monkeypatch):
    existing = [make_drawing("GADrawing", "[1]", "1 - GA"),
                make_drawing("SinglePartDrawing", "[P.2]", "P2 - STANDARD")]
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    utils = make_utils(tmp_path, existing)

    def first_fails(drawing, attributes, path):
        if drawing is existing[0]:
            raise RuntimeError("Printed drawing cannot be active!")
        return writes_pdf(drawing, attributes, path)

    utils.TSD.DrawingHandler.return_value.PrintDrawing.side_effect = first_fails

    result = drawings.print_drawings(utils)

    assert len(result["files"]) == 1
    [(label, reason)] = result["failed"]
    assert label == "1 - GA" and "cannot be active" in reason


def test_the_paper_size_is_passed_to_tekla_and_checked(tmp_path, monkeypatch):
    utils, handler = one_ga(tmp_path, monkeypatch)
    handler.PrintDrawing.side_effect = writes_pdf    # writes an A2 page

    result = drawings.print_drawings(utils, paper_size="A1")

    assert handler.PrintDrawing.call_args.args[1].PaperSize is utils.TSD.DotPrintPaperSize.A1
    assert result["sizes"] == [(594, 420)]
    assert result["warnings"] == ["1 - GA: asked for A1, but the page is 594 x 420 mm"]


def test_pdfs_go_where_the_print_dialog_saves_them(tmp_path, monkeypatch):
    utils, handler = one_ga(tmp_path, monkeypatch)
    handler.PrintDrawing.side_effect = writes_pdf
    monkeypatch.setenv("USERNAME", "me")
    attributes = tmp_path / "attributes"
    attributes.mkdir()
    for user, folder in (("other", "Theirs"), ("me", ".\\PDF\\A4\\")):
        (attributes / f"{user}_PdfPrintOptions.xml").write_text(
            f"<PdfPrintOptions><Options><PDFAndPlotFileLocation>{folder}"
            "</PDFAndPlotFileLocation></Options></PdfPrintOptions>")

    result = drawings.print_drawings(utils)

    assert result["files"] == [str(tmp_path / "PDF" / "A4" / "1 - GA.pdf")]


def test_a_missing_session_name_is_filled_in(monkeypatch):
    monkeypatch.delenv("SESSIONNAME", raising=False)
    monkeypatch.setattr(printing, "_windows_session_name", lambda: "Console")

    assert printing.ensure_session_name() == "Console"
    assert os.environ["SESSIONNAME"] == "Console"


# An unclosed cell, as Tekla's templates write it
REPORT = """<table><tr><td colspan=2></td><td>Project:</td><td>Demo</td></tr>
<tr><td colspan=2></td><td>SNo.</td><td>SIZE</td><td>MATERIAL</td></tr>
<tr><td colspan=2></td><td> 1 &nbsp;</td><td>ISMB300</td><td>S355JR
</tr></table>"""


def test_a_report_table_is_read():
    notes, rows = reports.parse_table(REPORT)

    assert notes == ["Project: Demo"]
    assert rows == [["SNo.", "SIZE", "MATERIAL"], ["1", "ISMB300", "S355JR"]]


def report_utils(tmp_path, existing):
    (tmp_path / "Summary-Material Summary.xls.rpt").write_text("template")
    utils = make_utils(tmp_path, existing)

    def create_report(template, path):
        with open(path, "w") as handle:
            handle.write(REPORT)
        return True

    utils.create_report.side_effect = create_report
    handler = utils.TSD.DrawingHandler.return_value
    handler.IsAnyDrawingOpen.side_effect = [False, True]
    return utils, handler


def test_a_report_is_drawn_on_the_general_arrangement(tmp_path, monkeypatch):
    monkeypatch.setattr(reports.time, "sleep", lambda seconds: None)
    ga = make_drawing("GADrawing", "[1]", "1 - GA")
    sheet = ga.GetSheet.return_value
    sheet.Width, sheet.Height = 804, 557
    old = Mock()
    old.GetUserProperty.return_value = (True, "Summary-Material Summary.xls")
    other = Mock()
    other.GetUserProperty.return_value = (False, "")
    sheet.GetObjects.return_value = [old, other]
    sheet.GetViews.return_value = []
    utils, handler = report_utils(tmp_path, [ga])

    made = drawings.add_report(utils)

    assert made["label"] == "1 - GA" and made["rows"] == 2 and made["replaced"] == 1
    old.Delete.assert_called_once()
    other.Delete.assert_not_called()
    written = [call.args[2] for call in utils.TSD.Text.call_args_list]
    assert written == ["MATERIAL SUMMARY", "Project: Demo", "SNo.", "SIZE", "MATERIAL",
                       "1", "ISMB300", "S355JR"]
    handler.CloseActiveDrawing.assert_called_once_with(True)
    assert list((tmp_path / "Reports").iterdir()) == []


def test_a_table_that_cannot_be_drawn_is_not_saved(tmp_path, monkeypatch):
    monkeypatch.setattr(reports.time, "sleep", lambda seconds: None)
    ga = make_drawing("GADrawing", "[1]", "1 - GA")
    ga.GetSheet.return_value.Width = 804
    ga.GetSheet.return_value.Height = 557
    ga.GetSheet.return_value.GetObjects.return_value = []
    utils, handler = report_utils(tmp_path, [ga])
    utils.TSD.Text.return_value.Insert.return_value = False

    with pytest.raises(ValueError, match="did not draw"):
        drawings.add_report(utils)
    handler.CloseActiveDrawing.assert_called_once_with(False)
    ga.CommitChanges.assert_not_called()


def test_the_list_shows_type_and_status(tmp_path, monkeypatch):
    existing = [make_drawing("AssemblyDrawing", "[A.1]", "A1 - STANDARD")]
    monkeypatch.setattr(mcp_server, "tekla_utils", make_utils(tmp_path, existing))

    reply = asyncio.run(mcp_server.handle_tool_call("list_drawings", {}))

    assert "A1 - STANDARD (assembly, mark [A.1]): up to date" in reply
