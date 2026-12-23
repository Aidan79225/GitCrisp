"""Merging a branch or a commit into HEAD from the context menus."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog
from shiboken6 import delete

from git_gui.domain.entities import (
    Branch,
    ConflictForecast,
    MergeStrategy,
    RepoState,
    RepoStateInfo,
)
from git_gui.presentation.dialogs.merge_dialog import MergeDialog, MergeRequest
from git_gui.presentation.main_window.merge_rebase_flows import MergeRebaseFlowsMixin
from tests.presentation.thread_helpers import deliver_queued_answers
from tests.presentation.window_helpers import wired_window

MODULE = "git_gui.presentation.main_window.merge_rebase_flows"
OID = "a" * 40


class _Host(MergeRebaseFlowsMixin):
    """Bare composite standing in for MainWindow's attributes."""

    def __init__(self) -> None:
        self._queries = MagicMock()
        self._commands = MagicMock()
        self._log_panel = MagicMock()
        self.reloaded = 0

    def _reload(self) -> None:
        self.reloaded += 1

    def head_before_operation(self) -> str:
        return "h" * 40

    def _log_undoable(self, message: str, head_before: str | None) -> None:
        self._log_panel.log(message)


@pytest.fixture
def host():
    h = _Host()
    h._queries.get_merge_analysis.execute.return_value = MagicMock(is_up_to_date=False)
    h._queries.get_repo_state.execute.return_value = RepoStateInfo(RepoState.CLEAN, "master")
    return h


def test_a_failed_merge_analysis_is_logged_not_raised(host):
    host._queries.get_merge_analysis.execute.side_effect = RuntimeError("object not found")
    host._on_merge_commit(OID)
    host._log_panel.log_error.assert_called_once_with(
        "Merge commit aaaaaaa — ERROR: object not found"
    )
    assert host.reloaded == 1


def _accept_merge(host, start_merge, *, identity_set: bool) -> None:
    host._queries.get_branches.execute.return_value = [Branch("feature", False, False, OID)]
    with (
        patch(f"{MODULE}.MergeDialog") as dialog_cls,
        patch(f"{MODULE}.ensure_identity", return_value=identity_set),
    ):
        dialog = dialog_cls.return_value
        dialog.exec.return_value = dialog_cls.Accepted
        dialog.result_value.return_value = MergeRequest(MergeStrategy.NO_FF, "Merge")
        start_merge()


@pytest.mark.parametrize(
    ("start", "command"),
    [
        (lambda h: h._on_merge("feature"), "merge"),
        (lambda h: h._on_merge_commit(OID), "merge_commit"),
    ],
    ids=["branch", "commit"],
)
def test_a_merge_waits_for_a_git_identity(host, start, command):
    """Without one the merge writes MERGE_HEAD and the merged index, then
    fails to sign the commit, leaving the repo half merged."""
    _accept_merge(host, lambda: start(host), identity_set=False)
    getattr(host._commands, command).execute.assert_not_called()

    _accept_merge(host, lambda: start(host), identity_set=True)
    getattr(host._commands, command).execute.assert_called_once()


FEATURE = [Branch("feature", False, False, OID)]


def _merge_with_dialog(host, *, while_open=lambda dialog: None, start=None) -> MagicMock:
    """Merge 'feature' through a fake dialog that is accepted once *while_open* has run."""
    with (
        patch(f"{MODULE}.MergeDialog") as dialog_cls,
        patch(f"{MODULE}.ensure_identity", return_value=True),
    ):
        dialog = dialog_cls.return_value
        dialog_cls.Accepted = QDialog.Accepted
        dialog.exec.side_effect = lambda: while_open(dialog) or QDialog.Accepted
        dialog.result_value.return_value = MergeRequest(MergeStrategy.NO_FF, "Merge")
        (start or (lambda: host._on_merge("feature")))()
    return dialog


def _diverged(host) -> None:
    host._queries.get_branches.execute.return_value = FEATURE
    host._queries.get_merge_analysis.execute.return_value = MagicMock(
        is_up_to_date=False, can_ff=False
    )


def test_the_answer_reaches_the_open_dialog(qtbot, host):
    _diverged(host)
    host._queries.forecast_merge.execute.return_value = ConflictForecast()

    def wait_for_answer(dialog) -> None:
        qtbot.waitUntil(lambda: dialog.show_forecast.called)

    dialog = _merge_with_dialog(host, while_open=wait_for_answer)
    dialog.show_checking.assert_called_once_with()
    dialog.show_forecast.assert_called_once_with(ConflictForecast())
    host._queries.forecast_merge.execute.assert_called_once_with(OID, "feature")


def test_a_fast_forward_is_not_checked(host):
    host._queries.get_branches.execute.return_value = FEATURE
    host._queries.get_merge_analysis.execute.return_value = MagicMock(
        is_up_to_date=False, can_ff=True
    )
    host._forecast_runner = MagicMock()
    dialog = _merge_with_dialog(host)
    host._forecast_runner.assert_not_called()
    dialog.show_checking.assert_not_called()
    host._commands.merge.execute.assert_called_once()


def test_an_answer_after_the_dialog_closed_is_ignored(qtbot, host):
    _diverged(host)
    held: list = []
    host._forecast_runner = held.append
    dialog = _merge_with_dialog(host)
    held[0]()
    qtbot.wait(10)
    dialog.show_forecast.assert_not_called()


def test_an_answer_to_a_deleted_dialog_is_ignored(qtbot, host):
    _diverged(host)
    held: list = []
    host._forecast_runner = held.append
    real = QDialog()
    shown = MagicMock()

    def delete_then_answer() -> int:
        delete(real)
        held[0]()
        qtbot.wait(10)
        return QDialog.Rejected

    real.show_checking = lambda: None
    real.show_forecast = shown
    real.exec = delete_then_answer
    with patch(f"{MODULE}.MergeDialog", return_value=real) as dialog_cls:
        dialog_cls.Accepted = QDialog.Accepted
        host._on_merge("feature")
    shown.assert_not_called()


@pytest.mark.parametrize(
    "move",
    [
        lambda q: setattr(q.get_head_oid.execute, "return_value", "c" * 40),
        lambda q: setattr(
            q.get_repo_state.execute, "return_value", RepoStateInfo(RepoState.CLEAN, "other")
        ),
        lambda q: setattr(
            q.get_repo_state.execute, "return_value", RepoStateInfo(RepoState.MERGING, "master")
        ),
        lambda q: setattr(
            q.get_branches.execute, "return_value", [Branch("feature", False, False, "c" * 40)]
        ),
        lambda q: setattr(q.get_branches.execute, "return_value", []),
    ],
    ids=["head-commit", "head-branch", "state", "target", "target-deleted"],
)
def test_a_target_that_moved_skips_the_merge(host, move):
    host._queries.get_branches.execute.return_value = FEATURE
    host._queries.get_head_oid.execute.return_value = "h" * 40
    host._log_undoable = MagicMock()
    _merge_with_dialog(host, while_open=lambda _dialog: move(host._queries))
    host._commands.merge.execute.assert_not_called()
    host._log_undoable.assert_not_called()
    host._log_panel.log_error.assert_called_once_with(
        "Merge feature — skipped: the repository changed while you were deciding."
    )


def test_a_merge_still_runs_during_a_fetch(qtbot):
    win = wired_window(qtbot)
    win._queries.get_merge_analysis.execute.return_value = MagicMock(
        is_up_to_date=False, can_ff=False
    )
    win._forecast_runner = lambda work: work()
    win._remote_running = True
    _merge_with_dialog(win, start=lambda: win._on_merge_commit(OID))
    win._commands.merge_commit.execute.assert_called_once()


def test_a_dialog_closed_during_the_check_is_freed(qtbot):
    win = wired_window(qtbot)
    win._queries.get_merge_analysis.execute.return_value = MagicMock(
        is_up_to_date=False, can_ff=False
    )
    held: list = []
    win._forecast_runner = held.append
    QTimer.singleShot(0, lambda: QApplication.activeModalWidget().reject())
    win._on_merge_commit(OID)
    deliver_queued_answers()
    assert held and win.findChildren(MergeDialog) == []
