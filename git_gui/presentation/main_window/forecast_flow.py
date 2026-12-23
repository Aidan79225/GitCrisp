"""Forecasting conflicts in the background before an operation runs."""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import suppress
from typing import NamedTuple

from PySide6.QtCore import QObject, QTimer, Signal

from git_gui.domain.entities import ConflictForecast, RepoState
from git_gui.domain.ports import ForecastTimedOut
from git_gui.presentation.bus import QueryBus
from git_gui.presentation.widgets.background import (
    BackgroundRunner,
    delete_when_done,
    start_daemon_thread,
    worker_signals,
)

logger = logging.getLogger(__name__)

# The longest an operation waits to learn whether it will conflict.
FORECAST_SECONDS = 3.0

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


class ForecastFlowMixin:
    """Conflict checks that never hold up the window.

    Mixin — not instantiable on its own.
    """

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
        self._forecast_runner(delete_when_done(signals, _worker))

    def _position(self, queries: QueryBus, target_oid: str | None) -> RepoPosition:
        repo = queries.get_repo_state.execute()
        return RepoPosition(
            repo.state,
            repo.head_branch,
            queries.get_head_oid.execute(),
            target_oid,
        )
