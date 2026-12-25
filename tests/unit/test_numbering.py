"""Unit tests for running numbering through a macro (mock-based)."""

import asyncio
from unittest.mock import Mock

import pytest

import mcp_server
from tekla_utils import TeklaAPIError, TeklaUtils


def make_utils(tmp_path, up_to_date):
    """up_to_date: what successive numbering checks answer."""
    (tmp_path / "modeling").mkdir()
    utils = TeklaUtils.__new__(TeklaUtils)
    utils.TS = Mock()
    utils.TS.TeklaStructuresSettings.GetAdvancedOption.return_value = (
        True, f"{tmp_path};C:/nowhere")
    utils.TSO = Mock()
    operation = utils.TSO.Operation
    operation.IsNumberingUpToDateAll.side_effect = up_to_date
    operation.IsNumberingAllowed.return_value = True
    operation.RunMacro.return_value = True
    operation.IsMacroRunning.return_value = False
    utils._all_parts = Mock(return_value=["a", "b"])
    utils._report = Mock(side_effect=["P1", "P0(?)"])
    return utils


def test_the_macro_is_written_and_run(tmp_path):
    utils = make_utils(tmp_path, [False, True])

    result = utils.run_numbering()

    assert result == {"ran": True, "parts": 2, "unnumbered": 1}
    utils.TSO.Operation.RunMacro.assert_called_once_with("MCP_NumberModified.cs")
    macro = (tmp_path / "modeling" / "MCP_NumberModified.cs").read_text()
    assert '"Numbering.NumberModifiedObjects"' in macro


def test_nothing_runs_when_numbering_is_up_to_date(tmp_path):
    utils = make_utils(tmp_path, [True])

    assert utils.run_numbering()["ran"] is False
    utils.TSO.Operation.RunMacro.assert_not_called()


def test_selected_parts_use_the_other_macro(tmp_path):
    utils = make_utils(tmp_path, [])
    utils._selected_parts = Mock(return_value=["a"])
    utils.TSO.Operation.IsNumberingUpToDate.side_effect = [False, True]

    utils.run_numbering(selected_only=True)

    utils.TSO.Operation.RunMacro.assert_called_once_with("MCP_NumberSelected.cs")


@pytest.mark.parametrize("method, answer, message", [
    ("IsNumberingAllowed", False, "does not allow"),
    ("RunMacro", False, "did not find"),
])
def test_tekla_refusing_is_an_error(tmp_path, method, answer, message):
    utils = make_utils(tmp_path, [False])
    getattr(utils.TSO.Operation, method).return_value = answer

    with pytest.raises(TeklaAPIError, match=message):
        utils.run_numbering()


def test_it_gives_up_when_numbering_never_finishes(tmp_path):
    utils = make_utils(tmp_path, [False, False, False])

    with pytest.raises(TeklaAPIError, match="Numbering window"):
        utils.run_numbering(timeout=-1)


def test_the_reply_says_the_model_was_saved(monkeypatch):
    tekla = Mock()
    tekla.run_numbering.return_value = {"ran": True, "parts": 72, "unnumbered": 0}
    monkeypatch.setattr(mcp_server, "tekla_utils", tekla)

    reply = asyncio.run(mcp_server.handle_tool_call("run_numbering", {}))

    assert reply.startswith("Numbering finished for 72 part(s).")
    assert "Save numbers" in reply and "Cancel button undoes" in reply
