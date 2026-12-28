"""What Tekla's print call leaves out.

The Open API hands printing to DPMPrinterCommand.exe and reports success even
when that program writes nothing. This finds the folder to print to, gives the
program what it needs, checks what it wrote and reads why it did not.

Nothing here talks to Tekla.
"""

import ctypes
import glob
import os
import re
import tempfile
import xml.etree.ElementTree as ElementTree
from ctypes import wintypes
from typing import List, Optional, Tuple


# Millimetres, short side first
PAPER_SIZES = {"A0": (841, 1189), "A1": (594, 841), "A2": (420, 594),
               "A3": (297, 420), "A4": (210, 297), "A5": (148, 210)}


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
    box = re.search(rb"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", data)
    if not box:
        return None
    left, bottom, right, top = (float(value) for value in box.groups())
    return round((right - left) * 25.4 / 72), round((top - bottom) * 25.4 / 72)


def is_paper(size: Tuple[int, int], paper: str) -> bool:
    return all(abs(a - b) <= 2 for a, b in zip(sorted(size), PAPER_SIZES[paper]))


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
