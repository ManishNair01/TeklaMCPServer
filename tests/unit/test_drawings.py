"""Unit tests for listing, creating and printing drawings (mock-based)."""

import asyncio
import math
import os
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pypdfium2
import pytest

import drawings
import mcp_server
import printing


# Papers Tekla chooses from besides the A sizes, in millimetres
OTHER_PAPERS = [(216, 279), (254, 356), (279, 432), (432, 559), (457, 610), (610, 914),
                (914, 1219), (297, 1051), (891, 2102)]


def make_drawing(type_name, mark, label, name="STANDARD", status="DrawingIsUpToDate",
                 sheet=(557, 383)):
    drawing = Mock()
    drawing.GetType.return_value = SimpleNamespace(__name__=type_name)
    drawing.GetType.return_value.Name = type_name
    drawing.Mark = mark
    drawing.Name = name
    drawing.Title1 = " "
    drawing.UpToDateStatus = status
    drawing.GetPlotFileName.return_value = label
    drawing.GetSheet.return_value.Width, drawing.GetSheet.return_value.Height = sheet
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


def pdf(width=594, height=420, scale=1.0, corner=5.0, line="0 0 m 99 0 l S"):
    """A PDF with a page of that many millimetres, drawn on the way Tekla does."""
    mm = printing.MM
    content = f"{scale} 0 0 {-scale} {corner * mm} {corner * mm} cm {line}"
    return ("%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
            "2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
            "3 0 obj<</Type/Page/Parent 2 0 R/Contents 4 0 R"
            f"/MediaBox[0 0 {width * mm:.3f} {height * mm:.3f}]>>endobj\n"
            f"4 0 obj<</Length {len(content)}>>stream\n{content}\nendstream endobj\n"
            "trailer<</Root 1 0 R>>").encode()


def writes_pdf(drawing, attributes, path):
    with open(path, "wb") as handle:
        handle.write(pdf())
    return True


def like_tekla(utils):
    """
    A print call that does what Tekla 2026's was measured to do.

    For Auto paper it takes the smallest that leaves 5 mm around the sheet, of any
    kind. It scales the sheet to fill the paper unless it is given a scale, and
    puts it in the lower left corner.
    """
    utils.TSD.DPMPrinterAttributes.side_effect = SimpleNamespace
    named = {getattr(utils.TSD.DotPrintPaperSize, name): size
             for name, size in printing.PAPER_SIZES.items()}
    papers = OTHER_PAPERS + list(named.values())

    def print_drawing(drawing, attributes, path):
        width, height = drawing.GetSheet().Width, drawing.GetSheet().Height
        roomy = [paper for paper in papers if paper[0] >= min(width, height) + 10
                 and paper[1] >= max(width, height) + 10]
        paper = named.get(attributes.PaperSize) or min(
            roomy, key=math.prod, default=max(papers, key=math.prod))
        page = sorted(paper, reverse=width >= height)
        scale = min((page[0] - 20) / (width - 10), (page[1] - 20) / (height - 10))
        if getattr(attributes, "ScalingMethod", None) is utils.TSD.DotPrintScalingType.Scale:
            scale = attributes.ScaleFactor
        with open(path, "wb") as handle:
            handle.write(pdf(*page, scale, 10 - 5 * scale))
        return True

    return print_drawing


def margins(path, sheet):
    """The clear space left, below, right and above a sheet on its page."""
    document = pypdfium2.PdfDocument(path)
    page = [edge / printing.MM for edge in document[0].get_mediabox()]
    document.close()
    _, box = printing.placed(path, sheet)
    return [box[0] - page[0], box[1] - page[1], page[2] - box[2], page[3] - box[3]]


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


def one_ga(tmp_path, monkeypatch, sheet=(557, 383)):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    utils = make_utils(tmp_path, [make_drawing("GADrawing", "[1]", "1 - GA", sheet=sheet)])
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
    utils, handler = one_ga(tmp_path, monkeypatch, sheet=(1152, 804))    # too big for A1
    handler.PrintDrawing.side_effect = writes_pdf    # writes an A2 page

    result = drawings.print_drawings(utils, paper_size="A1")

    assert handler.PrintDrawing.call_args.args[1].PaperSize is utils.TSD.DotPrintPaperSize.A1
    assert result["sizes"] == [(594, 420)]
    assert result["warnings"] == ["1 - GA: asked for A1, but the page is 594 x 420 mm"]


@pytest.mark.parametrize("sheet, page", [
    ((1152, 804), (1189, 841)),
    ((804, 557), (841, 594)),
    ((260, 173), (297, 210)),     # Tekla chooses Letter
    ((297, 210), (297, 210)),     # Tekla wants a margin that A4 has no room for
    ((210, 297), (210, 297)),
    ((1000, 257), (1051, 297)),   # the A size it fits on is A0, so Tekla's choice stays
])
def test_a_drawing_is_printed_at_full_size_in_the_middle_of_its_paper(
        tmp_path, monkeypatch, sheet, page):
    utils, handler = one_ga(tmp_path, monkeypatch, sheet)
    handler.PrintDrawing.side_effect = like_tekla(utils)

    result = drawings.print_drawings(utils)

    assert result["sizes"] == [page]
    assert result["scales"] == [pytest.approx(1)]
    assert result["warnings"] == []
    left, bottom, right, top = margins(result["files"][0], sheet)
    assert (left, bottom) == pytest.approx((right, top), abs=0.01)
    assert (left, bottom) == pytest.approx(((page[0] - sheet[0]) / 2,
                                            (page[1] - sheet[1]) / 2), abs=0.01)


def test_a_bigger_paper_does_not_enlarge_the_drawing(tmp_path, monkeypatch):
    utils, handler = one_ga(tmp_path, monkeypatch, sheet=(804, 557))
    handler.PrintDrawing.side_effect = like_tekla(utils)

    result = drawings.print_drawings(utils, paper_size="A0")

    assert result["sizes"] == [(1189, 841)] and result["scales"] == [pytest.approx(1)]
    assert result["warnings"] == []


def test_a_drawing_too_big_for_the_paper_asked_for_is_shrunk_with_a_warning(
        tmp_path, monkeypatch):
    utils, handler = one_ga(tmp_path, monkeypatch, sheet=(804, 557))
    handler.PrintDrawing.side_effect = like_tekla(utils)

    result = drawings.print_drawings(utils, paper_size="A3")

    assert result["sizes"] == [(420, 297)]
    assert result["scales"] == [pytest.approx(0.5038, abs=0.0001)]
    assert result["warnings"] == ["1 - GA: not to scale, printed at 50.4% of full size "
                                  "because its 804 x 557 mm sheet does not fit on A3"]


def test_a_sheet_bigger_than_any_paper_is_shrunk_and_not_cut_off(tmp_path, monkeypatch):
    utils, handler = one_ga(tmp_path, monkeypatch, sheet=(2400, 900))
    handler.PrintDrawing.side_effect = like_tekla(utils)

    result = drawings.print_drawings(utils)

    [path] = result["files"]
    scale, box = printing.placed(path, (2400, 900))
    assert scale < 1 and printing.holds(result["sizes"][0], box)
    assert "does not fit on any paper Tekla has" in result["warnings"][0]


def test_a_pdf_that_cannot_be_changed_is_kept_as_tekla_wrote_it(tmp_path, monkeypatch):
    utils, handler = one_ga(tmp_path, monkeypatch, sheet=(260, 173))
    handler.PrintDrawing.side_effect = like_tekla(utils)
    monkeypatch.setattr(printing, "set_paper", Mock(side_effect=PermissionError("in use")))

    result = drawings.print_drawings(utils)

    assert result["sizes"] == [(279, 216)] and result["scales"] == [pytest.approx(1)]
    assert "off centre" in result["warnings"][0] and "in use" in result["warnings"][0]


def test_a_print_whose_scale_cannot_be_read_says_so(tmp_path, monkeypatch):
    utils, handler = one_ga(tmp_path, monkeypatch)

    def writes_no_lines(drawing, attributes, path):
        with open(path, "wb") as handle:
            handle.write(pdf(line=""))
        return True

    handler.PrintDrawing.side_effect = writes_no_lines

    result = drawings.print_drawings(utils)

    assert result["scales"] == [None]
    assert result["warnings"] == ["1 - GA: could not check that it is complete and to scale"]


def test_the_reply_says_which_prints_are_to_scale(tmp_path, monkeypatch):
    existing = [make_drawing("GADrawing", "[1]", "1 - GA", sheet=(804, 557)),
                make_drawing("SinglePartDrawing", "[P.1]", "P1 - STANDARD", sheet=(297, 210))]
    utils = make_utils(tmp_path, existing)
    utils.TSD.DrawingHandler.return_value.PrintDrawing.side_effect = like_tekla(utils)
    monkeypatch.setattr(mcp_server, "tekla_utils", utils)

    reply = asyncio.run(mcp_server.print_drawings({"paper_size": "A4"}))

    assert "1 - GA.pdf (297 x 210 mm, 34.7% of full size)" in reply
    assert "P1 - STANDARD.pdf (297 x 210 mm, true to scale)" in reply
    assert "Warning, 1 - GA: not to scale" in reply and "100% (actual size)" in reply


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


def test_the_list_shows_type_and_status(tmp_path, monkeypatch):
    existing = [make_drawing("AssemblyDrawing", "[A.1]", "A1 - STANDARD")]
    monkeypatch.setattr(mcp_server, "tekla_utils", make_utils(tmp_path, existing))

    reply = asyncio.run(mcp_server.handle_tool_call("list_drawings", {}))

    assert "A1 - STANDARD (assembly, mark [A.1]): up to date" in reply
