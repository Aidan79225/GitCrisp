"""Cherry-pick, revert and rebase look for conflicts before they start."""

from __future__ import annotations

import logging
import threading
from unittest.mock import ANY, MagicMock, call, patch

import pytest
from PySide6.QtWidgets import QDialog
from shiboken6 import delete

from git_gui.domain.entities import (
    Branch,
    ConflictForecast,
    ConflictKind,
    ForecastFile,
    RepoState,
    RepoStateInfo,
)
from git_gui.domain.ports import ForecastTimedOut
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


REBASES = ["Rebase onto feature", "Rebase onto commit aaaaaaa"]
APPLIES = ["Cherry-pick", "Revert"]


@pytest.fixture(params=APPLIES + REBASES)
def op(request, qtbot):
    win = wired_window(qtbot)
    _on_branch(win, "main")
    win._log_panel, win._reload = MagicMock(), MagicMock()
    held: list = []
    win._forecast_runner = held.append
    queries, commands = win._queries, win._commands
    if request.param in APPLIES:
        label, action = f"{request.param} aaaaaaa", request.param
        cherry = action == "Cherry-pick"
        query = queries.forecast_cherry_pick if cherry else queries.forecast_revert
        command = commands.cherry_pick if cherry else commands.revert_commit
        click = lambda: (win._on_cherry_pick if cherry else win._on_revert)(OID)  # noqa: E731
        args, asked, title = (OID,), (OID,), label
        done, started = f"{action}: aaaaaaa", []
    else:
        label, action = request.param, "Rebase"
        win._remote_op_runner = lambda work: work()  # git exits at once
        queries.get_branches.execute.return_value = [Branch("feature", False, False, OID)]
        query = queries.forecast_rebase
        if request.param == REBASES[0]:
            target, command, arg = "feature", commands.rebase, "feature"
            click = lambda: win._on_rebase("feature")  # noqa: E731
        else:
            target, command, arg = "commit aaaaaaa", commands.rebase_onto_commit, OID
            click = lambda: win._on_rebase_onto_commit(OID)  # noqa: E731
        args, asked = (arg,), (OID, target, forecast_flow.FORECAST_SECONDS)
        title = f"Rebase main onto {target}"
        done, started = f"{label} — done", [call(f"{label} — started...")]
    query.execute.return_value = ConflictForecast()
    return MagicMock(
        win=win,
        held=held,
        query=query.execute,
        command=command.execute,
        click=click,
        answer=lambda: held.pop(0)(),
        label=label,
        action=action,
        args=args,
        asked=asked,
        title=title,
        done=done,
        started=started,
        log=win._log_panel,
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
    op.query.assert_called_once_with(*op.asked)
    op.command.assert_called_once_with(*op.args)
    note = [call(f"{op.label} — not checked for conflicts")] if failure else []
    assert op.log.log.call_args_list == note + op.started
    op.log.log_action.assert_called_once_with(op.done, "Undo", ANY)
    assert op.win.statusBar().currentMessage() == ""


def test_a_conflict_asks_cancel_runs_nothing_and_anyway_runs_it(op):
    op.query.return_value = CONFLICT
    dialog_cls = _ask(op, QDialog.Rejected)
    dialog_cls.assert_called_once_with(op.title, op.action, CONFLICT, parent=op.win)
    dialog_cls.return_value.deleteLater.assert_called_once_with()
    op.command.assert_not_called()
    op.log.log_error.assert_not_called()
    _ask(op)
    op.command.assert_called_once_with(*op.args)
    op.log.log_action.assert_called_once_with(op.done, "Undo", ANY)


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
    assert not op.win._remote_running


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
    assert not op.win._remote_running


@pytest.mark.parametrize("op", APPLIES, indirect=True)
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
    op.command.assert_called_once_with(*op.args)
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
    assert not op.win._remote_running
    read.side_effect, op.win._forecast_runner = None, op.held.append
    _ask(op)
    op.command.assert_called_once_with(*op.args)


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
    assert not op.win._remote_running


def test_the_check_answers_from_its_own_thread(qtbot, op):
    ran_on: list = []
    op.command.side_effect = lambda _target: ran_on.append(threading.current_thread())
    op.win._forecast_runner = start_daemon_thread
    for count in (1, 2):
        op.click()
        qtbot.waitUntil(lambda: len(ran_on) == count)
    assert ran_on == [threading.main_thread()] * 2


def _refused(op, name: str, running: str):
    return call(f"{name} — skipped: {running} is still running. Try again once it finishes.")


@pytest.mark.parametrize("op", REBASES, indirect=True)
def test_a_rebase_is_refused_during_a_fetch(op):
    op.win._remote_running, op.win._remote_op_name = True, "Fetch origin"
    op.click()
    op.query.assert_not_called()
    assert op.held == []
    assert op.log.log_error.call_args_list == [_refused(op, op.label, "Fetch origin")]
    assert op.win._remote_op_name == "Fetch origin"


@pytest.mark.parametrize("op", REBASES, indirect=True)
def test_a_fetch_is_refused_during_a_rebase_check(op):
    op.click()
    op.win._on_fetch_all_prune()
    op.click()
    op.win._commands.fetch_all_prune.execute.assert_not_called()
    assert op.log.log_error.call_args_list == [
        _refused(op, "Fetch --all --prune", op.label),
        _refused(op, op.label, op.label),
    ]
    op.log.log.assert_not_called()  # nothing has started yet
    assert not op.win._cancel_remote_btn.isVisibleTo(op.win)
    assert op.win.statusBar().currentMessage() == CHECKING
    op.answer()
    op.command.assert_called_once_with(*op.args)


@pytest.mark.parametrize("op", REBASES, indirect=True)
def test_a_cancelled_rebase_frees_the_slot(op):
    op.query.return_value = CONFLICT
    seen: list = []
    with patch(DIALOG) as dialog_cls:
        dialog_cls.return_value.exec.side_effect = lambda: (
            seen.append((op.win._remote_running, op.win.statusBar().currentMessage()))
            or QDialog.Rejected
        )
        op.click()
        op.answer()
    assert seen == [(True, "")]  # held under the dialog, with nothing running to name
    assert not op.win._remote_running
    op.log.log.assert_not_called()


@pytest.mark.parametrize("op", REBASES, indirect=True)
def test_a_skipped_rebase_frees_the_slot(op):
    op.click()
    _on_branch(op.win, "other")
    op.answer()
    assert not op.win._remote_running
    op.command.assert_not_called()


@pytest.mark.parametrize("op", REBASES, indirect=True)
def test_a_rebase_is_refused_while_another_check_runs(op):
    op.win._on_cherry_pick(OID)
    op.click()
    op.log.log_error.assert_called_once_with(
        f"{op.label} — skipped: another check is still running."
    )
    assert not op.win._remote_running


@pytest.mark.parametrize("op", REBASES, indirect=True)
def test_a_rebase_that_takes_too_long_to_check_starts_anyway(op, caplog):
    op.query.side_effect = ForecastTimedOut("replayed 3 of 9 commits")
    with caplog.at_level(logging.WARNING):
        _ask(op).assert_not_called()
    op.command.assert_called_once_with(*op.args)
    assert op.log.log.call_args_list[0] == call(f"{op.label} — not checked for conflicts")
    [record] = caplog.records
    assert "replayed 3 of 9 commits" in record.getMessage()
    assert record.exc_info is None


@pytest.mark.parametrize("op", REBASES[:1], indirect=True)
def test_a_branch_that_is_not_there_is_reported_once(op):
    op.win._queries.get_branches.execute.return_value = []
    op.click()
    op.log.log_error.assert_called_once_with("Branch not found: feature")
    op.log.expand.assert_called_once_with()  # the panel starts collapsed
    op.query.assert_not_called()
    assert not op.win._remote_running


@pytest.mark.parametrize("op", REBASES[:1], indirect=True)
def test_a_branch_deleted_during_the_check_gives_only_the_skip_line(op):
    op.click()
    op.win._queries.get_branches.execute.return_value = []
    op.answer()
    op.log.log_error.assert_called_once_with(
        f"{op.label} — skipped: the repository changed during the check."
    )
    op.command.assert_not_called()
