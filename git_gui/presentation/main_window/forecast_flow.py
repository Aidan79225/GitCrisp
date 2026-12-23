"""Forecasting conflicts in the background before an operation runs."""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import suppress
from functools import partial
from typing import NamedTuple

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QDialog
from shiboken6 import isValid

from git_gui.domain.entities import ConflictForecast, RepoState
from git_gui.domain.ports import ForecastTimedOut
from git_gui.presentation.bus import CommandBus, QueryBus
from git_gui.presentation.dialogs.conflict_dialog import ConflictDialog
from git_gui.presentation.main_window.asked_repo_guard import AskedRepoGuardMixin
from git_gui.presentation.widgets.background import (
    BackgroundRunner,
    delete_when_done,
    start_daemon_thread,
    worker_signals,
)

logger = logging.getLogger(__name__)

# The longest an operation waits to learn whether it will conflict.
FORECAST_SECONDS = 3.0

_CHECKING = "Checking for conflicts…"

# What to do with a forecast, or with None when there is none to be had.
_OnForecast = Callable[[ConflictForecast | None], None]


class _ForecastSignals(QObject):
    """Brings one check's answer to the GUI thread and passes on the first only."""

    arrived = Signal(object, object)  # ConflictForecast | None, Exception | None

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._answer: _OnForecast | None = None
        # A method of this object, not a plain callable: that would run on the
        # worker's thread.
        self.arrived.connect(self.deliver)

    def answer_with(self, answer: _OnForecast) -> None:
        self._answer = answer

    def give_up(self) -> None:
        if self._answer is not None:
            logger.warning("Checking for conflicts took over %g seconds", FORECAST_SECONDS)
            self.deliver(None)

    def deliver(self, forecast: ConflictForecast | None, error: Exception | None = None) -> None:
        """Pass an answer on, logging the *error* that left the check without one.

        Logging here, not on the worker, gives a check one record: a worker cannot
        tell that the timer is about to overtake an answer it has queued.
        """
        answer, self._answer = self._answer, None
        if answer is None:
            return
        if isinstance(error, ForecastTimedOut):
            # Expected of a long history, so no traceback.
            logger.warning("Checking for conflicts ran out of time: %s", error)
        elif error is not None:
            logger.error("Checking for conflicts failed", exc_info=error)
        answer(forecast)


class RepoPosition(NamedTuple):
    """What an operation would act on, to tell whether it moved while the user decided."""

    state: RepoState
    head_branch: str | None
    head_oid: str | None
    target_oid: str | None


class ForecastFlowMixin(AskedRepoGuardMixin):
    """Conflict checks that never hold up the window.

    Mixin — not instantiable on its own. Relies on composite-provided
    attributes set up by MainWindow's __init__.
    """

    _checking = False
    _forecast_runner: BackgroundRunner = staticmethod(start_daemon_thread)

    def _start_forecast(
        self, forecast: Callable[[], ConflictForecast], answer: _OnForecast
    ) -> None:
        """Run *forecast* off the GUI thread and call *answer* once, on the GUI
        thread: with None if it raised or took over `FORECAST_SECONDS`."""
        signals = worker_signals(_ForecastSignals)
        signals.answer_with(answer)

        def _worker() -> None:
            result = failure = None
            try:
                result = forecast()
            except Exception as error:
                failure = error
            finally:
                # Gone if the application was torn down under the worker.
                with suppress(RuntimeError):
                    signals.arrived.emit(result, failure)
                # Its traceback holds this frame, and so `signals`: left in a cycle,
                # they would wait for whichever thread the garbage collector runs on.
                failure = None

        QTimer.singleShot(int(FORECAST_SECONDS * 1000), signals, signals.give_up)
        try:
            self._forecast_runner(delete_when_done(signals, _worker))
        except Exception:
            signals.deleteLater()  # disarms the timer: the caller reports this
            raise

    def _position(self, queries: QueryBus, target_oid: str | None) -> RepoPosition:
        repo = queries.get_repo_state.execute()
        return RepoPosition(
            repo.state,
            repo.head_branch,
            queries.get_head_oid.execute(),
            target_oid,
        )

    def _check_then_run(
        self,
        op_name: str,
        *,
        action: str,
        resolve_target: Callable[[], str | None],
        forecast: Callable[[QueryBus, str], ConflictForecast],
        run: Callable[[CommandBus], None],
        title: Callable[[str], str] | None = None,
        report_missing: Callable[[], None] = lambda: None,
        holds_remote_slot: bool = False,
    ) -> None:
        """Run *run* once *forecast* has looked at the commit *resolve_target*
        finds, asking first if it expects a conflict.

        The window stays usable meanwhile, so nothing runs if the repo, the
        branch or the target is no longer what it was at the click.
        *report_missing* says why, when there is no target at the click.
        *title* heads the dialog, given what HEAD is on; *op_name* without it.

        With *holds_remote_slot*, the remote-op slot is taken from the click
        until just before *run*, which may then take it itself.
        """
        # A second rebase hears that the first has the slot, as it does once git runs.
        if self._checking and not (holds_remote_slot and self._remote_running):
            self._log_skipped(op_name, "another check is still running.")
            return
        if holds_remote_slot and not self._hold_remote_slot(op_name):
            return
        held = holds_remote_slot
        queries, commands = self._queries, self._commands

        def free_slot() -> None:
            nonlocal held
            if held:
                held = False
                self._release_remote_slot()

        def moved() -> bool:
            """Whether the click no longer means what it did, logging why if so."""
            if self._repo_switched_while_asking(commands, op_name):
                return True
            if self._position(queries, resolve_target()) == asked_at:
                return False
            self._log_skipped(op_name, "the repository changed during the check.")
            return True

        def answer(result: ConflictForecast | None) -> None:
            try:
                # The window stays usable during the check, so it can be gone by now.
                if not isValid(self):
                    return
                self._clear_checking_status(held)
                # Running now would change the repo under what that dialog shows.
                if QApplication.activeModalWidget() is not None:
                    self._log_skipped(op_name, "another dialog was open when the check finished.")
                    return
                if moved():
                    return
                if result is None:
                    self._log_panel.expand()
                    self._log_panel.log(f"{op_name} — not checked for conflicts")
                elif result.has_conflicts:
                    heading = title(asked_at.head_branch or "HEAD") if title else op_name
                    if not self._ask_anyway(heading, action, result) or moved():
                        return
                free_slot()
                run(commands)
            except Exception as e:
                self._log_check_error(op_name, e)
            finally:
                self._checking = False
                free_slot()

        try:
            target_oid = resolve_target()
            if target_oid is None:
                report_missing()
                free_slot()
                return
            asked_at = self._position(queries, target_oid)
            self._checking = True
            self.statusBar().showMessage(_CHECKING)
            self._start_forecast(partial(forecast, queries, target_oid), answer)
        except Exception as e:
            self._checking = False
            free_slot()
            self._clear_checking_status()
            self._log_check_error(op_name, e)

    def _clear_checking_status(self, slot_held: bool = False) -> None:
        # Left alone if someone else has set a message since.
        if self.statusBar().currentMessage() != _CHECKING:
            return
        if slot_held:  # by this check: no op is running for the status to name
            self.statusBar().clearMessage()
        else:
            self._show_remote_op_status()

    def _ask_anyway(self, title: str, action: str, forecast: ConflictForecast) -> bool:
        """Whether the user wants to go ahead although *forecast* expects conflicts."""
        dlg = ConflictDialog(title, action, forecast, parent=self)
        try:
            accepted = dlg.exec() == QDialog.Accepted
        finally:
            if isValid(dlg):
                dlg.deleteLater()
        # The window can be destroyed during exec().
        return accepted and isValid(self)

    def _log_skipped(self, op_name: str, reason: str) -> None:
        self._log_panel.expand()
        self._log_panel.log_error(f"{op_name} — skipped: {reason}")

    def _log_check_error(self, op_name: str, error: Exception) -> None:
        self._log_panel.expand()
        self._log_panel.log_error(f"{op_name} — ERROR: {error}")
