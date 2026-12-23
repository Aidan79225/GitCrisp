"""Helpers for the tests of code that runs its work on worker threads.

workers_joined_on_exit lets the workers a test starts finish before it ends. A
worker left running outlives its test, and answers or logs during a later one;
joining each for up to two seconds keeps that out of the tests. It also matters
where a pane's load signals are its children, as the diff panes' and a
BlamePane's are: they are deleted with the pane, on the GUI thread, and a worker
still inside its emit at that moment would be calling into an object being torn
down, a known residual, microseconds wide. In the shipped app the diff panes are
destroyed only when the window closes, while a BlamePane is destroyed whenever
the user closes it. Signals that belong to the application (worker_signals) have
no such residual.

wait_until_deleted waits for a load's signals to be deleted. Signals that delete
themselves once answered can be gone before a waitSignal on them is woken, so a
test waits for the deletion itself.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

import shiboken6
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QPlainTextEdit


@contextmanager
def workers_joined_on_exit() -> Iterator[None]:
    """Join every thread started inside the block, up to two seconds each, before leaving it.

    A worker that finishes within that time is no longer emitting into a pane
    destroyed after the block, nor running on into a later test.
    """
    before = set(threading.enumerate())
    try:
        yield
    finally:
        for thread in set(threading.enumerate()) - before:
            thread.join(2)


def wait_until_deleted(qtbot, obj: QObject, timeout: int = 2000) -> None:
    """Wait for Qt to delete *obj*, the signals of a load or of a worker.

    A waitSignal on signals that delete themselves once answered can lose its
    wake-up to that deletion: their own deleteLater is connected before any
    observer a test adds, so they can be gone before the observer is called. The
    pane's slot is connected before deleteLater, so by the time they are gone the
    pane has had the answer.
    """
    qtbot.waitUntil(lambda: not shiboken6.isValid(obj), timeout=timeout)


def _hunk_editors(pane) -> list[QPlainTextEdit]:
    """The hunk editors of either diff pane, not the commit message's."""
    blocks = getattr(pane, "_diff_container", None) or pane._container
    return blocks.findChildren(QPlainTextEdit)


def scroll_sideways(qtbot, pane) -> None:
    """Move the shared bar to 200, and mark the editors on screen as the old content."""
    qtbot.waitUntil(lambda: pane._hscroll.isVisible())
    pane._hscroll.setValue(200)
    for editor in _hunk_editors(pane):
        editor.setProperty("old", True)


def build_blocks_at_once(pane, diff_map) -> None:
    """Build the all-files blocks before the event loop turns.

    A diff that arrives this early leaves no turn in which the skeletons alone
    are measured, as happens now and then on a busy machine.
    """
    pane._loader.set_diff_map(diff_map)
    pane._loader._check_viewport()


def new_content_is_at(qtbot, pane, position: int) -> None:
    """Wait for new editors to replace the marked ones, then expect them at *position*."""
    qtbot.waitUntil(
        lambda: (
            bool(_hunk_editors(pane)) and not any(e.property("old") for e in _hunk_editors(pane))
        )
    )
    qtbot.waitUntil(lambda: pane._hscroll.isVisible())
    qtbot.wait(20)  # let a pending re-measure run
    assert pane._hscroll.value() == position
    assert {e.horizontalScrollBar().value() for e in _hunk_editors(pane)} == {position}
