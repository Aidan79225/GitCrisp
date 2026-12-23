"""Running a conflict check in the background and answering on the GUI thread."""

from __future__ import annotations

import logging
import threading

import pytest
from shiboken6 import delete

from git_gui.domain.entities import ConflictForecast
from git_gui.domain.ports import ForecastTimedOut
from git_gui.presentation.main_window import forecast_flow
from git_gui.presentation.main_window.forecast_flow import ForecastFlowMixin
from git_gui.presentation.widgets.background import worker_signals

CLEAN = ConflictForecast()

# What a check can raise, and whether its log record needs the traceback.
FAILURES = [
    pytest.param(ForecastTimedOut("replayed 3 of 9"), logging.WARNING, False, id="timed-out"),
    pytest.param(RuntimeError("object not found"), logging.ERROR, True, id="failed"),
]


class _Host(ForecastFlowMixin):
    pass


def _check(qtbot, forecast, runner=None) -> list:
    """Start *forecast* and collect (answer, thread it arrived on) until the first one."""
    host = _Host()
    if runner is not None:
        host._forecast_runner = runner
    answers: list = []
    host._start_forecast(forecast, lambda r: answers.append((r, threading.current_thread())))
    qtbot.waitUntil(lambda: bool(answers))
    return answers


def test_the_answer_of_a_real_worker_arrives_on_the_gui_thread(qtbot):
    worked_on = []
    answers = _check(qtbot, lambda: worked_on.append(threading.current_thread()) or CLEAN)
    assert answers == [(CLEAN, threading.main_thread())]
    assert worked_on != [threading.main_thread()]


def test_the_first_answer_wins(qtbot, monkeypatch):
    monkeypatch.setattr(forecast_flow, "FORECAST_SECONDS", 0.01)
    answers = _check(qtbot, lambda: CLEAN, runner=lambda work: work())
    qtbot.wait(50)
    assert [result for result, _ in answers] == [CLEAN]


def test_a_slow_check_answers_none(qtbot, monkeypatch, caplog):
    monkeypatch.setattr(forecast_flow, "FORECAST_SECONDS", 0.01)
    held: list = []
    answers = _check(qtbot, lambda: CLEAN, runner=held.append)
    held[0]()  # the late answer
    qtbot.wait(50)
    assert [result for result, _ in answers] == [None]
    assert [r.levelno for r in caplog.records] == [logging.WARNING]


@pytest.mark.parametrize(("error", "level", "traced"), FAILURES)
def test_a_failing_check_answers_none_and_leaves_one_record(qtbot, caplog, error, level, traced):
    def fail() -> ConflictForecast:
        raise error

    answers = _check(qtbot, fail)
    assert [result for result, _ in answers] == [None]
    [record] = caplog.records
    assert record.levelno == level
    assert str(error) in caplog.text
    assert bool(record.exc_info) == traced


@pytest.mark.parametrize(("error", "_level", "_traced"), FAILURES)
def test_the_timer_firing_before_a_failure_is_delivered_leaves_one_record(
    qtbot, monkeypatch, caplog, error, _level, _traced
):
    made: list = []
    monkeypatch.setattr(
        forecast_flow, "worker_signals", lambda t: made.append(worker_signals(t)) or made[0]
    )

    def run_to_the_end(work) -> None:
        worker = threading.Thread(target=work)
        worker.start()
        worker.join()

    def fail() -> ConflictForecast:
        raise error

    host = _Host()
    host._forecast_runner = run_to_the_end
    answers: list = []
    host._start_forecast(fail, answers.append)
    made[0].give_up()  # the worker's answer is still queued for this thread
    qtbot.wait(50)
    assert answers == [None]
    assert [r.levelno for r in caplog.records] == [logging.WARNING]


def test_a_check_that_fails_after_the_timeout_leaves_one_record(qtbot, monkeypatch, caplog):
    monkeypatch.setattr(forecast_flow, "FORECAST_SECONDS", 0.01)

    def fail() -> ConflictForecast:
        raise RuntimeError("object not found")

    held: list = []
    _check(qtbot, fail, runner=held.append)
    held[0]()
    assert [r.levelno for r in caplog.records] == [logging.WARNING]


def test_a_worker_that_outlives_the_application_ends_quietly(qtbot, monkeypatch):
    made: list = []
    monkeypatch.setattr(
        forecast_flow, "worker_signals", lambda t: made.append(worker_signals(t)) or made[0]
    )
    held: list = []
    host = _Host()
    host._forecast_runner = held.append
    host._start_forecast(lambda: CLEAN, lambda _result: None)
    delete(made[0])  # as tearing the application down does
    held[0]()
