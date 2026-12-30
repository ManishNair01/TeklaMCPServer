"""Listing, creating and printing Tekla drawings."""

import os
import re
import time
from functools import partial
from typing import Any, Dict, List, Optional

import exporters
import printing


KINDS = {
    "single_part": "SinglePartDrawing",
    "assembly": "AssemblyDrawing",
    "general_arrangement": "GADrawing",
}
# Saved drawing properties are files with these extensions
ATTRIBUTE_EXTENSIONS = {"single_part": "wd", "assembly": "ad", "general_arrangement": "gd"}
# View name: the model axes that point right and up on the sheet
VIEWS = {
    "plan": ((1, 0, 0), (0, 1, 0)),
    "front": ((1, 0, 0), (0, 0, 1)),
    "side": ((0, 1, 0), (0, 0, 1)),
}
SCALES = (5, 10, 15, 20, 25, 50, 75, 100, 150, 200, 250, 500, 1000)
# Paper millimetres the longest side of a view should fit in
VIEW_SIZE = 220
# Model millimetres left around the parts in a view
MARGIN = 500
UP_TO_DATE = ("DrawingIsUpToDate", "DrawingWasUpdated", "DrawingWasCloned", "0")


def list_drawings(utils, kind: Optional[str] = None) -> List[Dict[str, Any]]:
    """Every drawing in the model, or those of one kind."""
    return [_describe(d) for d in _drawings(utils, _handler(utils), kind)]


def create_part_drawings(utils, kind: str, attributes: str = "standard") -> Dict[str, List[str]]:
    """
    Create single part or assembly drawings of the selected parts.

    Tekla keeps one drawing for each position number, so parts that share a
    number share a drawing.

    Args:
        kind: "single_part" or "assembly"
        attributes: Name of saved drawing properties

    Returns:
        The positions "created", those that "existed" already and those that
        "failed"
    """
    handler = _ready_handler(utils)
    _check_attributes(utils, kind, attributes)
    parts = utils._selected_parts()
    unnumbered = [p for p in parts if not utils.TSO.Operation.IsNumberingUpToDate(p)]
    if unnumbered:
        raise ValueError(f"{len(unnumbered)} of the {len(parts)} selected parts need "
                         "numbering first. Use run_numbering, then try again.")

    existing = {_key(d.Mark) for d in _drawings(utils, handler, kind)}
    result = {"created": [], "existed": [], "failed": []}
    handled = set()
    for part in parts:
        if kind == "assembly":
            assembly = part.GetAssembly()
            identifier = assembly.Identifier
            position = str(utils._report(assembly.GetMainPart(), "ASSEMBLY_POS", ""))
            drawing_class = utils.TSD.AssemblyDrawing
        else:
            identifier = part.Identifier
            position = str(utils._report(part, "PART_POS", ""))
            drawing_class = utils.TSD.SinglePartDrawing
        key = _key(position)
        if key in handled:
            continue
        handled.add(key)
        if key in existing:
            result["existed"].append(position)
        elif drawing_class(identifier, attributes).Insert():
            result["created"].append(position)
        else:
            result["failed"].append(position)
    return result


def create_general_arrangement(utils, name: str = "GA", views: Optional[List[str]] = None,
                               scale: Optional[float] = None, attributes: str = "standard",
                               selected_only: bool = False) -> Dict[str, Any]:
    """
    Create a general arrangement drawing with plan and elevation views.

    Args:
        name: Drawing name
        views: Any of "plan", "front" and "side"; all of them if None
        scale: 50 means 1:50; chosen from the size of the model if None
        attributes: Name of saved drawing properties
        selected_only: Make the views cover the selected parts, not every part.
                       Whatever else lies within that space is shown too.

    Returns:
        The drawing's "label", its "views" and the "scale" used
    """
    views = list(views or VIEWS)
    unknown = [view for view in views if view not in VIEWS]
    if unknown:
        raise ValueError(f"Unknown view: {', '.join(unknown)}. Use plan, front or side.")
    if scale is not None and scale <= 0:
        raise ValueError("The scale must be more than 0.")
    handler = _ready_handler(utils)
    _check_attributes(utils, "general_arrangement", attributes)

    with utils._model_coordinates():
        parts = utils._selected_parts() if selected_only else utils._all_parts()
        if not parts:
            raise ValueError("The model has no parts to draw.")
        low, high = _box(parts)
    if scale is None:
        longest = max(high[i] - low[i] + 2 * MARGIN for i in range(3))
        scale = next((s for s in SCALES if longest / s <= VIEW_SIZE), SCALES[-1])

    drawing = utils.TSD.GADrawing(name, attributes)
    if not drawing.Insert():
        raise ValueError("Tekla did not create the drawing.")
    finished = False
    try:
        if not handler.SetActiveDrawing(drawing, False):
            raise ValueError("Tekla could not open the new drawing to add its views.")
        sheet = drawing.GetSheet()
        for view_name in views:
            _add_view(utils, sheet, view_name, low, high, scale)
        drawing.PlaceViews()
        drawing.CommitChanges()
        finished = True
    finally:
        if handler.IsAnyDrawingOpen():
            handler.CloseActiveDrawing(finished)
        if not finished:
            drawing.Delete()
    return {"label": _label(drawing), "views": views, "scale": scale}


def print_drawings(utils, names: Optional[List[str]] = None, kind: Optional[str] = None,
                   paper_size: str = "Auto", color: str = "BlackAndWhite",
                   overwrite: bool = False) -> Dict[str, Any]:
    """
    Print drawings to PDF files, one each, true to scale if the paper allows it.

    They go to the folder the Print drawings dialog uses for this model, or to
    PlotFiles if it has saved none.

    Args:
        names: Drawing marks, names or list labels; every drawing if None
        kind: Only print drawings of this kind
        paper_size: "A0" to "A5", or "Auto" for the smallest that holds the sheet
        color: "BlackAndWhite", "GreyScale" or "Color"
        overwrite: Replace PDF files that are already there

    Returns:
        The "folder", the "files" written and checked, their page "sizes" and
        "scales", 1 being full size and None unknown, "failed" as (label, reason),
        "warnings" and the labels printed though "out_of_date"
    """
    if paper_size != "Auto" and paper_size not in printing.PAPER_SIZES:
        raise ValueError(f"Unknown paper size: {paper_size}. Use Auto or "
                         f"{', '.join(printing.PAPER_SIZES)}.")
    handler = _ready_handler(utils)
    drawings = _drawings(utils, handler, kind)
    if names:
        wanted = {_key(name): name for name in names}
        chosen = [d for d in drawings if wanted.keys() & _keys(d)]
        found = set().union(*(_keys(d) for d in chosen)) if chosen else set()
        missing = [name for key, name in wanted.items() if key not in found]
        if missing:
            raise ValueError(f"No drawing matches: {', '.join(missing)}. "
                             "Use list_drawings to see what there is.")
        drawings = chosen
    if not drawings:
        raise ValueError("There are no drawings to print.")

    folder = printing.pdf_folder(utils.get_model_info()["path"])
    jobs, taken = [], set()
    for drawing in drawings:
        stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", _label(drawing)).strip(" .") or "drawing"
        path, number = os.path.join(folder, stem + ".pdf"), 2
        while path.lower() in taken:
            path, number = os.path.join(folder, f"{stem} ({number}).pdf"), number + 1
        taken.add(path.lower())
        exporters.check_free(path, overwrite)
        jobs.append((drawing, path))
    printing.check_writable(folder)
    session = printing.ensure_session_name()

    result = {"folder": folder, "files": [], "sizes": [], "scales": [], "failed": [],
              "warnings": [], "out_of_date": []}
    for drawing, path in jobs:
        label, status = _label(drawing), str(drawing.UpToDateStatus)
        write = partial(_write_pdf, utils, handler, drawing, path, color, session)
        try:
            size, scale, notes = _print_to_scale(write, drawing, path, paper_size)
        except ValueError as error:
            result["failed"].append((label, str(error)))
            continue
        except Exception as error:
            result["failed"].append(
                (label, f"Tekla's print call raised {type(error).__name__}: {error}"))
            continue
        result["files"].append(path)
        result["sizes"].append(size)
        result["scales"].append(scale)
        result["warnings"] += [f"{label}: {note}" for note in notes]
        if paper_size != "Auto" and not printing.is_paper(size, paper_size):
            result["warnings"].append(
                f"{label}: asked for {paper_size}, but the page is {size[0]} x {size[1]} mm")
        if status not in UP_TO_DATE:
            result["out_of_date"].append(f"{label} ({status})")
    return result


def _print_to_scale(write, drawing, path: str, paper_size: str):
    """
    Print a drawing at full size, or shrunk to fit if the paper is too small for it.

    Returns the page size, the scale it was printed at and what to warn about.
    """
    view, notes = drawing.GetSheet(), []
    sheet = float(view.Width), float(view.Height)
    paper = printing.PAPER_SIZES.get(paper_size)    # none for Auto
    full_size = not paper or printing.fits(sheet, paper)
    if full_size:
        # Left to itself, Tekla scales the sheet to fill the paper. At full size it
        # wants a margin around it as well, so it chooses a page that is big enough
        size, place = write("Auto", 1.0), printing.placed(path, sheet)
        if place and not printing.holds(size, place[1]):
            os.remove(path)    # cut off, being bigger than any paper Tekla has
            full_size = False
    if not full_size:
        size, place = write(paper_size, None), printing.placed(path, sheet)
    elif place:
        try:
            printing.set_paper(path, place[1], paper or printing.best_paper(sheet, size))
            size = printing.page_size(path)
        except (OSError, RuntimeError) as error:
            notes.append("its page is as Tekla made it, with the sheet off centre, because "
                         f"the PDF could not be changed ({error})")

    scale = place[0] if place else None
    if scale is None:
        notes.append("could not check that it is complete and to scale")
    elif not printing.is_full_size(scale):
        why = "" if full_size else (
            f" because its {sheet[0]:.0f} x {sheet[1]:.0f} mm sheet does not fit on "
            f"{paper_size if paper else 'any paper Tekla has'}")
        notes.append(f"not to scale, printed at {scale:.1%} of full size{why}")
    return size, scale, notes


def _write_pdf(utils, handler, drawing, path: str, color: str, session: str, paper: str,
               scaling: Optional[float]):
    """
    Have Tekla print a drawing to a PDF, scaled to fill the paper if scaling is None.

    Returns the page size. Raises ValueError saying why if there is no PDF.
    """
    attributes = utils.TSD.DPMPrinterAttributes()
    attributes.OutputType = utils.TSD.DotPrintOutputType.PDF
    attributes.PaperSize = getattr(utils.TSD.DotPrintPaperSize, paper)
    attributes.ColorMode = getattr(utils.TSD.DotPrintColor, color)
    if scaling:
        attributes.ScalingMethod = utils.TSD.DotPrintScalingType.Scale
        attributes.ScaleFactor = scaling
    before, started = _modified(path), time.time()
    accepted = handler.PrintDrawing(drawing, attributes, path)
    if _modified(path) in (None, before):
        raise ValueError(_why_not_printed(accepted, started, session))
    size = printing.page_size(path)
    if not size:
        raise ValueError("the file Tekla wrote is not a readable PDF")
    return size


def _why_not_printed(accepted: bool, started: float, session: str) -> str:
    """Why Tekla wrote no file, as far as it can be told."""
    errors = printing.logged_errors(started)
    if errors:
        return "Tekla's print program logged: " + "; ".join(errors[-3:])
    if not accepted:
        return ("Tekla's print call returned False, which it does when "
                "DPMPrinterCommand.exe is missing from the Tekla installation")
    logs = ", ".join(printing.log_folders()) or "no log folder found"
    return ("Tekla's print program ran but wrote no file and logged no error. It does "
            "this when it cannot read the drawing's views from the running Tekla, which "
            f"it finds by the Windows session name ({session or 'unknown'}). Logs: {logs}")


def _handler(utils):
    handler = utils.TSD.DrawingHandler()
    if not handler.GetConnectionStatus():
        raise ValueError("Cannot reach Tekla's drawings. Is a model open?")
    return handler


def _ready_handler(utils):
    """A handler, once no drawing is open for the user to lose work in."""
    handler = _handler(utils)
    if handler.IsAnyDrawingOpen():
        raise ValueError("A drawing is open in Tekla. Save and close it, then try again.")
    return handler


def _drawings(utils, handler, kind: Optional[str]) -> List:
    if kind is not None and kind not in KINDS:
        raise ValueError(f"Unknown drawing type: {kind}. Use one of {', '.join(KINDS)}.")
    return [drawing for drawing in handler.GetDrawings()
            if kind is None or drawing.GetType().Name == KINDS[kind]]


def _describe(drawing) -> Dict[str, Any]:
    type_name = drawing.GetType().Name
    status = str(drawing.UpToDateStatus)
    return {
        "type": next((kind for kind, name in KINDS.items() if name == type_name), type_name),
        "label": _label(drawing),
        "mark": str(drawing.Mark),
        "name": str(drawing.Name),
        "title": str(drawing.Title1).strip(),
        "status": "up to date" if status in UP_TO_DATE else status,
    }


def _label(drawing) -> str:
    """What identifies a drawing to the user, such as "P1 - STANDARD"."""
    return str(drawing.GetPlotFileName(False)) or f"{drawing.Mark} {drawing.Name}".strip()


def _key(text) -> str:
    """So that "[P.1]", "P/1" and "p1" count as the same."""
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def _keys(drawing) -> set:
    return {_key(text) for text in (drawing.Mark, drawing.Name, _label(drawing))} - {""}


def _check_attributes(utils, kind: str, name: str) -> None:
    """Tekla quietly uses other settings when the named ones are missing."""
    if name == "standard":
        return
    file_name = f"{name}.{ATTRIBUTE_EXTENSIONS[kind]}"
    if not any(os.path.isfile(os.path.join(folder, file_name))
               for folder in utils._settings_folders()):
        raise ValueError(f"No saved drawing properties named {name!r} ({file_name}).")


def _box(parts):
    """The corners of the space the parts take up."""
    corners = []
    for part in parts:
        solid = part.GetSolid()
        corners += [(p.X, p.Y, p.Z) for p in (solid.MinimumPoint, solid.MaximumPoint)]
    return ([min(c[i] for c in corners) for i in range(3)],
            [max(c[i] for c in corners) for i in range(3)])


def _view_area(axes, low, high):
    """The box around low..high in a view's own coordinates."""
    (ax, ay) = axes
    az = (ax[1] * ay[2] - ax[2] * ay[1],
          ax[2] * ay[0] - ax[0] * ay[2],
          ax[0] * ay[1] - ax[1] * ay[0])
    bounds = []
    for axis in (ax, ay, az):
        ends = [(axis[i] * low[i], axis[i] * high[i]) for i in range(3)]
        bounds.append((sum(map(min, ends)) - MARGIN, sum(map(max, ends)) + MARGIN))
    return [b[0] for b in bounds], [b[1] for b in bounds]


def _add_view(utils, sheet, name: str, low, high, scale: float) -> None:
    tsg = utils.TSG
    ax, ay = VIEWS[name]
    system = tsg.CoordinateSystem(tsg.Point(0, 0, 0), tsg.Vector(*ax), tsg.Vector(*ay))
    start, end = _view_area(VIEWS[name], low, high)
    area = tsg.AABB(tsg.Point(*start), tsg.Point(*end))
    view = utils.TSD.View(sheet, system, system, area)
    view.Name = name.upper()
    view.Attributes.Scale = float(scale)
    if not view.Insert():
        raise ValueError(f"Tekla did not create the {name} view.")


def _modified(path: str) -> Optional[int]:
    return os.stat(path).st_mtime_ns if os.path.isfile(path) else None
