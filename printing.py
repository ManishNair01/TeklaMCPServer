"""What Tekla's print call leaves out.

The Open API hands printing to DPMPrinterCommand.exe and reports success even
when that program writes nothing. This finds the folder to print to, gives the
program what it needs, checks what it wrote and reads why it did not. It also
puts a drawing printed at full size in the middle of the right paper.

Nothing here talks to Tekla.
"""

import ctypes
import glob
import io
import math
import os
import re
import tempfile
import xml.etree.ElementTree as ElementTree
from ctypes import wintypes
from typing import List, Optional, Tuple


# Millimetres, short side first
PAPER_SIZES = {"A0": (841, 1189), "A1": (594, 841), "A2": (420, 594),
               "A3": (297, 420), "A4": (210, 297), "A5": (148, 210)}
MM = 72 / 25.4    # PDF points in a millimetre
Box = Tuple[float, float, float, float]    # left, bottom, right, top


def ensure_session_name() -> str:
    """
    Set SESSIONNAME to the Windows session's name if it is missing.

    Tekla's print program uses it to find the running Tekla. AI apps often start
    servers without it, and the program then writes no PDF and reports nothing.
    """
    name = os.environ.get("SESSIONNAME")
    if not name:
        name = _windows_session_name()
        if name:
            os.environ["SESSIONNAME"] = name
    return name or ""


def _windows_session_name() -> Optional[str]:
    """Such as "Console", or "RDP-Tcp#0" over Remote Desktop."""
    try:
        wts = ctypes.WinDLL("wtsapi32")
    except (AttributeError, OSError):
        return None    # not Windows
    query = wts.WTSQuerySessionInformationW
    query.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_int,
                      ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD)]
    wts.WTSFreeMemory.argtypes = [ctypes.c_void_p]
    buffer, size = ctypes.c_void_p(), wintypes.DWORD()
    # this server, the current session, its window station name
    if not query(None, 0xFFFFFFFF, 6, ctypes.byref(buffer), ctypes.byref(size)):
        return None
    try:
        return ctypes.wstring_at(buffer) or None
    finally:
        wts.WTSFreeMemory(buffer)


def pdf_folder(model_dir: str) -> str:
    """
    The folder the Print drawings dialog writes PDF files to for this model.

    This is the "File location" the dialog last saved, or PlotFiles if it has
    saved none.
    """
    pattern = os.path.join(glob.escape(model_dir), "attributes", "*PdfPrintOptions.xml")
    user = os.environ.get("USERNAME", "").casefold()
    files = sorted(glob.glob(pattern), reverse=True, key=lambda path: (
        os.path.basename(path).casefold().startswith(user + "_"), os.path.getmtime(path)))
    for path in files:
        try:
            location = ElementTree.parse(path).findtext(".//PDFAndPlotFileLocation")
        except (OSError, ElementTree.ParseError):
            continue
        if location and location.strip():
            location = os.path.expandvars(location.strip())
            return os.path.normpath(os.path.join(model_dir, location))
    return os.path.join(model_dir, "PlotFiles")


def check_writable(folder: str) -> None:
    try:
        os.makedirs(folder, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            pass
    except OSError as error:
        raise ValueError(f"Cannot write to the PDF folder {folder}: "
                         f"{error.strerror or error}") from error


def page_size(path: str) -> Optional[Tuple[int, int]]:
    """
    The width and height in millimetres of a PDF's first page.

    Returns None if the file is not a PDF or does not say.
    """
    with open(path, "rb") as handle:
        data = handle.read()
    if not data.startswith(b"%PDF"):
        return None
    box = re.search(rb"/MediaBox\s*\[" + rb"\s*(-?[\d.]+)" * 4, data)
    if not box:
        return None
    left, bottom, right, top = (float(value) for value in box.groups())
    return round((right - left) / MM), round((top - bottom) / MM)


def is_paper(size: Tuple[int, int], paper: str) -> bool:
    return all(abs(a - b) <= 2 for a, b in zip(sorted(size), PAPER_SIZES[paper]))


def fits(sheet: Tuple[float, float], paper: Tuple[float, float]) -> bool:
    """Whether a paper, turned to suit, has room for a drawing sheet at full size."""
    return all(side <= room + 1 for side, room in zip(sorted(sheet), sorted(paper)))


def best_paper(sheet: Tuple[float, float], page: Tuple[float, float]) -> Tuple[float, float]:
    """
    The paper for a sheet at full size: the smallest A size it fits on.

    Tekla's own page would not do. It wants a margin around the sheet, which an A4
    sheet does not have on A4, and it takes American sizes if they are smaller. Its
    page is kept when the A size is much bigger, as for a long sheet.
    """
    sizes = [size for size in PAPER_SIZES.values() if fits(sheet, size)]
    best = min(sizes, key=math.prod, default=page)
    return best if math.prod(best) < 1.1 * math.prod(page) else page


def placed(path: str, sheet: Tuple[float, float]) -> Optional[Tuple[float, Box]]:
    """
    How Tekla put a drawing sheet on the page of a PDF, read from the file.

    Every line is drawn through the same matrix, which holds the scale and the
    sheet's lower left corner.

    Returns:
        The scale, 1 being full size, and the sheet's place in millimetres; None
        if the file does not tell
    """
    import pypdfium2
    import pypdfium2.raw as raw

    if min(sheet) <= 0:
        return None
    try:
        document = pypdfium2.PdfDocument(path)
    except pypdfium2.PdfiumError:
        return None
    try:
        lines = document[0].get_objects(filter=[raw.FPDF_PAGEOBJ_PATH], max_depth=1)
        line = next(lines, None)
        if line is None:
            return None
        matrix = line.get_matrix()
    finally:
        document.close()
    # The sheet is drawn downwards, in points
    corners = [matrix.on_point(x * MM, -y * MM) for x in (0, sheet[0]) for y in (0, sheet[1])]
    across, up = zip(*corners)
    return math.hypot(matrix.a, matrix.b), (min(across) / MM, min(up) / MM,
                                            max(across) / MM, max(up) / MM)


def holds(page: Tuple[float, float], box: Box) -> bool:
    """Whether a page as Tekla wrote it shows the whole of a sheet, to a millimetre."""
    left, bottom, right, top = box
    return left > -1 and bottom > -1 and right < page[0] + 1 and top < page[1] + 1


def is_full_size(scale: Optional[float]) -> bool:
    return scale is not None and abs(scale - 1) < 0.0005


def set_paper(path: str, box: Box, paper: Tuple[float, float]) -> None:
    """
    Make a PDF's page a paper, turned to suit, with the sheet at box in its middle.

    Only the edges of the page move. What is drawn on it keeps its size.
    """
    import pypdfium2

    left, bottom, right, top = box
    width, height = sorted(paper, reverse=right - left >= top - bottom)
    x, y = (left + right - width) / 2, (bottom + top - height) / 2
    with open(path, "rb") as handle:
        document = pypdfium2.PdfDocument(handle.read())
    changed = io.BytesIO()
    try:
        document[0].set_mediabox(*(round(edge * MM, 3)
                                   for edge in (x, y, x + width, y + height)))
        document.save(changed)
    finally:
        document.close()
    with open(path, "wb") as handle:
        handle.write(changed.getvalue())


def log_folders() -> List[str]:
    """Where Tekla's print program writes its logs."""
    return glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Trimble",
                                  "Tekla Structures", "*", "Logs"))


def logged_errors(since: float) -> List[str]:
    """The errors Tekla's print program has logged since a time.time()."""
    found = []
    for folder in log_folders():
        for path in glob.glob(os.path.join(glob.escape(folder), "DPMPrinter*.log")):
            if os.path.getmtime(path) < since - 2:    # file times are a little coarse
                continue
            with open(path, encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    match = re.search(r"\] : (?:Error\b[^:]*: (.+)|.*(Invalid paper size.+))",
                                      line)
                    if match:
                        message = (match.group(1) or match.group(2)).strip()
                        if message not in found:
                            found.append(message)
    return found
