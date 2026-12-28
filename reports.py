"""Find report templates and wait for the reports Tekla writes from them.

Nothing here talks to Tekla: TeklaUtils.create_report asks Tekla for a report.
"""

import glob
import os
import time
from html.parser import HTMLParser
from typing import List, Optional, Tuple


TEMPLATE_EXTENSION = ".rpt"
# A template named like "Parts.xls.rpt" says what kind of file it produces
OUTPUT_EXTENSIONS = {".xls", ".csv", ".htm", ".html", ".txt", ".xsr"}


def list_templates(model_dir: str) -> List[str]:
    """Names of the report templates in the model folder, without ".rpt"."""
    pattern = os.path.join(glob.escape(model_dir), "*" + TEMPLATE_EXTENSION)
    return sorted((os.path.basename(path)[:-len(TEMPLATE_EXTENSION)]
                   for path in glob.glob(pattern)), key=str.casefold)


def choose_templates(requested: Optional[List[str]], model_dir: str) -> List[str]:
    """
    The templates to run: the ones asked for, or all in the model folder.

    Names are matched ignoring case, with or without ".rpt".

    Raises:
        ValueError: If there are no templates or a name is not one of them
    """
    available = list_templates(model_dir)
    if not available:
        raise ValueError(f"There are no report templates (.rpt) in {model_dir}. "
                         "Copy them there first.")
    if not requested:
        return available

    by_name = {name.casefold(): name for name in available}
    chosen = []
    for name in requested:
        key = name.strip().casefold()
        if key.endswith(TEMPLATE_EXTENSION):
            key = key[:-len(TEMPLATE_EXTENSION)]
        if key not in by_name:
            raise ValueError(f"No report template {name!r} in the model folder. "
                             f"Available: {'; '.join(available)}")
        if by_name[key] not in chosen:
            chosen.append(by_name[key])
    return chosen


def summary_template(requested: Optional[str], model_dir: str) -> str:
    """
    The template asked for, or the model folder's material summary.

    Raises:
        ValueError: If there is no such template, or no single material summary
    """
    if requested:
        return choose_templates([requested], model_dir)[0]
    found = [name for name in choose_templates(None, model_dir)
             if "material summary" in name.casefold()]
    if len(found) != 1:
        raise ValueError(f"{len(found)} material summary templates in the model folder"
                         f"{': ' + '; '.join(found) if found else ''}. Name the report "
                         "to use.")
    return found[0]


class _TableReader(HTMLParser):
    """Collects the cells of each table row.

    Tekla templates often leave a cell unclosed, so a new cell or row ends the
    one before it.
    """

    def __init__(self):
        super().__init__()
        self.rows = []
        self._row = None
        self._cell = None
        self._spacer = False

    def handle_starttag(self, tag, attributes):
        if tag == "tr":
            self._end_row()
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._end_cell()
            self._cell = []
            self._spacer = "colspan" in dict(attributes)

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self._end_cell()
        elif tag in ("tr", "table"):
            self._end_row()

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)

    def _end_cell(self):
        if self._cell is None:
            return
        text = " ".join("".join(self._cell).split())
        # an empty cell spanning columns only indents the table
        if text or not self._spacer:
            self._row.append(text)
        self._cell = None

    def _end_row(self):
        if self._row is None:
            return
        self._end_cell()
        if any(self._row):
            self.rows.append(self._row)
        self._row = None


def parse_table(html: str) -> Tuple[List[str], List[List[str]]]:
    """
    Read the table in an HTML report.

    Returns:
        The lines above the table, such as the project and date, and the rows of
        the table, which are those with the most cells
    """
    reader = _TableReader()
    reader.feed(html)
    reader.close()
    columns = max((len(row) for row in reader.rows), default=0)
    if columns < 2:
        return [], []
    notes = [": ".join(cell.rstrip(": ") for cell in row if cell)
             for row in reader.rows if len(row) < columns]
    return notes, [row for row in reader.rows if len(row) == columns]


def report_file_name(template: str) -> str:
    """The file name Tekla's report dialog would give a template's report."""
    if os.path.splitext(template)[1].lower() in OUTPUT_EXTENSIONS:
        return template
    return template + ".xsr"


def modified_time(path: str) -> Optional[int]:
    return os.stat(path).st_mtime_ns if os.path.exists(path) else None


def wait_for_report(path: str, written_before: Optional[int],
                    timeout: float = 30.0, interval: float = 0.5) -> bool:
    """
    Wait for Tekla, which writes reports in the background, to finish one.

    Args:
        written_before: modified_time(path) from before the report was asked for

    Returns:
        True once the file is new and has stopped growing
    """
    deadline = time.monotonic() + timeout
    previous = None
    while time.monotonic() < deadline:
        if os.path.exists(path):
            stat = os.stat(path)
            current = (stat.st_mtime_ns, stat.st_size)
            if stat.st_mtime_ns != written_before and current == previous:
                return True
            previous = current
        time.sleep(interval)
    return False
