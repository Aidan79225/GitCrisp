"""Cherry-pick and revert look for conflicts before they start."""

from __future__ import annotations

import threading
from unittest.mock import ANY, MagicMock, call, patch

import pytest
from PySide6.QtWidgets import QDialog
from shiboken6 import delete

from git_gui.domain.entities import (
    ConflictForecast,
    ConflictKind,
    ForecastFile,
    RepoState,
    RepoStateInfo,
)
from git_gui.presentation.asked_repo import skipped_after_repo_switch
from git_gui.presentation.main_window import forecast_flow
from git_gui.presentation.widgets.background import start_daemon_thread
from tests.presentation.window_helpers import wired_window

DIALOG = "git_gui.presentation.main_window.forecast_flow.ConflictDialog"
OID = "a" * 40
CHECKING = "Checking for conflicts…"
CONFLICT = ConflictForecast((ForecastFile("a.txt", ConflictKind.BINARY),))


def _on_branch(win, branch, state=RepoState.CLEAN) -> None:
    win._queries.get_repo_state.execute.return_value = RepoStateInfo(state, branch)


@pytest.fixture(params=["Cherry-pick", "Revert"])
def op(request, qtbot):
    action = request.param
    win = wired_window(qtbot)
    _on_branch(win, "main")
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


@pytest.mark.parametrize("failure", [None, RuntimeError("boom")], ids=["clean", "failed"])
def test_a_clean_or_failed_check_runs_it_without_asking(op, failure):
    op.query.side_effect = failure
    op.click()
    op.command.assert_not_called()
    assert op.win.statusBar().currentMessage() == CHECKING
    with patch(DIALOG) as dialog_cls:
        op.answer()
    dialog_cls.assert_not_called()
    op.query.assert_called_once_with(OID)
    op.command.assert_called_once_with(OID)
    note = [call(f"{op.label} — not checked for conflicts")] if failure else []
    assert op.log.log.call_args_list == note
    op.log.log_action.assert_called_once_with(f"{op.action}: aaaaaaa", "Undo", ANY)
    assert op.win.statusBar().currentMessage() == ""


def test_a_conflict_asks_cancel_runs_nothing_and_anyway_runs_it(op):
    op.query.return_value = CONFLICT
    dialog_cls = _ask(op, QDialog.Rejected)
    dialog_cls.assert_called_once_with(op.label, op.action, CONFLICT, parent=op.win)
    dialog_cls.return_value.deleteLater.assert_called_once_with()
    op.command.assert_not_called()
    op.log.log_error.assert_not_called()
    _ask(op)
    op.command.assert_called_once_with(OID)
    op.log.log_action.assert_called_once_with(f"{op.action}: aaaaaaa", "Undo", ANY)


MOVES = {
    "commit": lambda w: setattr(w._queries.get_head_oid.execute, "return_value", "c" * 40),
    "branch": lambda w: _on_branch(w, "other"),
    "state": lambda w: _on_branch(w, "main", RepoState.MERGING),
    "repo": lambda w: setattr(w, "_commands", MagicMock()),
}


@pytest.mark.parametrize("when", ["during the check", "during a failed check", "under the dialog"])
@pytest.mark.parametrize("move", MOVES)
def test_a_change_since_the_click_skips_it(op, move, when):
    op.query.side_effect = [RuntimeError("boom") if "failed" in when else CONFLICT]
    with patch(DIALOG) as dialog_cls:
        dialog_cls.return_value.exec.side_effect = lambda: MOVES[move](op.win) or QDialog.Accepted
        op.click()
        if when != "under the dialog":
            MOVES[move](op.win)
        op.answer()
    assert dialog_cls.called == (when == "under the dialog")
    op.command.assert_not_called()
    op.log.log.assert_not_called()
    op.log.log_error.assert_called_once_with(
        skipped_after_repo_switch(op.label)
        if move == "repo"
        else f"{op.label} — skipped: the repository changed during the check."
    )


@pytest.mark.parametrize("result", [ConflictForecast(), CONFLICT, RuntimeError("boom")])
def test_another_open_dialog_skips_it(op, result):
    op.query.side_effect = [result]
    op.click()
    other = QDialog(op.win)
    other.open()
    with patch(DIALOG) as dialog_cls:
        op.answer()
    other.close()  # or it stays the active modal for the next test
    dialog_cls.assert_not_called()
    op.command.assert_not_called()
    op.log.log.assert_not_called()
    op.log.log_error.assert_called_once_with(
        f"{op.label} — skipped: another dialog was open when the check finished."
    )
    assert op.win.statusBar().currentMessage() == ""


@pytest.mark.parametrize(
    ("meanwhile", "left"),
    [
        (lambda w: None, "⏳ Fetch origin..."),
        (lambda w: setattr(w, "_remote_running", False), ""),
        (lambda w: w.statusBar().showMessage("Copied bbbbbbb"), "Copied bbbbbbb"),
    ],
    ids=["fetch-goes-on", "fetch-ends", "another-message"],
)
def test_it_runs_during_a_fetch_and_leaves_the_status_bar_right(op, meanwhile, left):
    op.win._remote_running, op.win._remote_op_name = True, "Fetch origin"
    op.click()
    meanwhile(op.win)
    op.answer()
    op.command.assert_called_once_with(OID)
    assert op.win.statusBar().currentMessage() == left


@pytest.mark.parametrize("when", ["at the click", "starting the check", "at the answer"])
def test_an_error_around_the_check_runs_nothing(qtbot, op, monkeypatch, when):
    monkeypatch.setattr(forecast_flow, "FORECAST_SECONDS", 0.01)
    read = op.win._queries.get_head_oid.execute
    if when == "at the click":
        read.side_effect = RuntimeError("gone")
    if when == "starting the check":
        op.win._forecast_runner = MagicMock(side_effect=RuntimeError("gone"))
    op.click()
    if when == "at the answer":
        read.side_effect = RuntimeError("gone")
        op.answer()
    qtbot.wait(50)  # long enough for a timer left armed to fire
    op.command.assert_not_called()
    op.log.log_error.assert_called_once_with(f"{op.label} — ERROR: gone")
    assert op.win.statusBar().currentMessage() == ""
    read.side_effect, op.win._forecast_runner = None, op.held.append
    _ask(op)
    op.command.assert_called_once_with(OID)


def _destroy(win) -> None:
    win.close = win.deleteLater = lambda: None  # qtbot calls both afterwards
    delete(win)


@pytest.mark.parametrize("under_dialog", [False, True])
def test_a_destroyed_window_runs_nothing(op, under_dialog):
    op.query.return_value = CONFLICT
    with patch(DIALOG) as dialog_cls:
        dialog_cls.return_value.exec.side_effect = lambda: _destroy(op.win) or QDialog.Accepted
        op.click()
        if not under_dialog:
            _destroy(op.win)
        op.answer()
    assert dialog_cls.called == under_dialog
    op.command.assert_not_called()
    op.log.log_error.assert_not_called()


def test_the_check_answers_from_its_own_thread(qtbot, op):
    ran_on: list = []
    op.command.side_effect = lambda _oid: ran_on.append(threading.current_thread())
    op.win._forecast_runner = start_daemon_thread
    for count in (1, 2):
        op.click()
        qtbot.waitUntil(lambda: len(ran_on) == count)
    assert ran_on == [threading.main_thread()] * 2
