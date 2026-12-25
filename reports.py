"""Find report templates and wait for the reports Tekla writes from them.

Nothing here talks to Tekla: TeklaUtils.create_report asks Tekla for a report.
"""

import glob
import os
import time
from typing import List, Optional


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
