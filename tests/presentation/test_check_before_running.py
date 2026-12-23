"""Cherry-pick and revert look for conflicts before they start."""

from __future__ import annotations

from unittest.mock import ANY, MagicMock, patch

import pytest
from PySide6.QtWidgets import QDialog
from shiboken6 import delete

from git_gui.domain.entities import ConflictForecast, ConflictKind, ForecastFile
from git_gui.presentation.asked_repo import skipped_after_repo_switch
from git_gui.presentation.widgets.background import start_daemon_thread
from tests.presentation.window_helpers import wired_window

DIALOG = "git_gui.presentation.main_window.forecast_flow.ConflictDialog"
OID = "a" * 40
CHECKING = "Checking for conflicts…"
CONFLICT = ConflictForecast((ForecastFile("a.txt", ConflictKind.BINARY),))


@pytest.fixture(params=["Cherry-pick", "Revert"])
def op(request, qtbot):
    action = request.param
    win = wired_window(qtbot)
    win._log_panel, win._reload = MagicMock(), MagicMock()
    held: list = []
    win._forecast_runner = held.append
    cherry = action == "Cherry-pick"
    query = getattr(win._queries, "forecast_cherry_pick" if cherry else "forecast_revert").execute
    query.return_value = ConflictForecast()
    command = getattr(win._commands, "cherry_pick" if cherry else "revert_commit").execute
    start = win._on_cherry_pick if cherry else win._on_revert
    return MagicMock(
        win=win,
        held=held,
        query=query,
        command=command,
        click=lambda: start(OID),
        answer=lambda: held.pop(0)(),
        action=action,
        log=win._log_panel,
        label=f"{action} aaaaaaa",
    )


def _ask(op, reply=QDialog.Accepted) -> MagicMock:
    """Click and answer, with a dialog that replies *reply* if one is shown."""
    with patch(DIALOG) as dialog_cls:
        dialog_cls.return_value.exec.return_value = reply
        op.click()
        op.answer()
    return dialog_cls


def test_a_clean_check_runs_without_asking(op):
    op.click()
    op.command.assert_not_called()
    assert op.win.statusBar().currentMessage() == CHECKING
    with patch(DIALOG) as dialog_cls:
        op.answer()
    dialog_cls.assert_not_called()
    op.query.assert_called_once_with(OID)
    op.command.assert_called_once_with(OID)
    op.log.log_action.assert_called_once_with(f"{op.action}: aaaaaaa", "Undo", ANY)
    assert op.win.statusBar().currentMessage() == ""


def test_a_conflict_asks_and_cancel_runs_nothing(op):
    op.query.return_value = CONFLICT
    dialog_cls = _ask(op, QDialog.Rejected)
    dialog_cls.assert_called_once_with(op.label, op.action, CONFLICT, parent=op.win)
    dialog_cls.return_value.deleteLater.assert_called_once_with()
    op.command.assert_not_called()
    op.log.log_error.assert_not_called()


def test_anyway_runs_it(op):
    op.query.return_value = CONFLICT
    _ask(op)
    op.command.assert_called_once_with(OID)
    op.log.log_action.assert_called_once_with(f"{op.action}: aaaaaaa", "Undo", ANY)


def test_a_failed_check_runs_it_and_says_so(op):
    op.query.side_effect = RuntimeError("boom")
    _ask(op)
    op.command.assert_called_once_with(OID)
    op.log.log.assert_any_call(f"{op.label} — not checked for conflicts")


def test_a_checkout_during_the_check_skips_it(op):
    op.click()
    op.win._queries.get_head_oid.execute.return_value = "c" * 40
    op.answer()
    op.command.assert_not_called()
    op.log.log_error.assert_called_once_with(
        f"{op.label} — skipped: the branch changed during the check."
    )


def test_a_repo_switch_during_the_check_skips_it(op):
    op.click()
    op.win._commands = MagicMock()
    op.answer()
    op.command.assert_not_called()
    op.log.log_error.assert_called_once_with(skipped_after_repo_switch(op.label))


def test_a_second_check_is_refused(op):
    op.click()
    op.click()
    assert len(op.held) == 1
    op.log.log_error.assert_called_once_with(
        f"{op.label} — skipped: another check is still running."
    )


def test_the_next_one_works_after_a_cancel(op):
    op.query.return_value = CONFLICT
    _ask(op, QDialog.Rejected)
    _ask(op)
    op.command.assert_called_once_with(OID)


@pytest.mark.parametrize("still_running", [True, False])
def test_it_runs_during_a_fetch(op, still_running):
    op.win._remote_running, op.win._remote_op_name = True, "Fetch origin"
    op.click()
    op.win._remote_running = still_running
    op.answer()
    op.command.assert_called_once_with(OID)
    message = op.win.statusBar().currentMessage()
    assert message == ("⏳ Fetch origin..." if still_running else "")


def test_a_message_set_during_the_check_is_left(op):
    op.click()
    op.win.statusBar().showMessage("Copied bbbbbbb")
    op.answer()
    assert op.win.statusBar().currentMessage() == "Copied bbbbbbb"


@pytest.mark.parametrize("when", ["click", "answer"])
def test_an_unreadable_position_is_logged_and_runs_nothing(op, when):
    read = op.win._queries.get_head_oid.execute
    if when == "click":
        read.side_effect = RuntimeError("gone")
    op.click()
    read.side_effect = RuntimeError("gone")
    if when == "answer":
        op.answer()
    assert op.held == []
    op.command.assert_not_called()
    op.log.log_error.assert_called_once_with(f"{op.label} — ERROR: gone")
    read.side_effect = None
    _ask(op)
    op.command.assert_called_once_with(OID)


def _destroy(win) -> None:
    win.close = win.deleteLater = lambda: None  # qtbot calls both afterwards
    delete(win)


def test_an_answer_after_the_window_is_gone_does_nothing(op):
    op.click()
    _destroy(op.win)
    op.answer()
    op.command.assert_not_called()
    op.log.log_error.assert_not_called()


def test_a_window_destroyed_under_the_dialog_runs_nothing(op):
    op.query.return_value = CONFLICT
    with patch(DIALOG) as dialog_cls:
        dialog_cls.return_value.exec.side_effect = lambda: _destroy(op.win) or QDialog.Accepted
        op.click()
        op.answer()
    op.command.assert_not_called()


def test_the_check_answers_from_its_own_thread(qtbot, op):
    op.win._forecast_runner = start_daemon_thread
    op.click()
    qtbot.waitUntil(lambda: op.command.called)
