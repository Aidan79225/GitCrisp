"""Setup and gestures for the e2e tests of irreversible actions.

Kept apart from ``helpers.py`` so the two can grow independently. The first
half builds repository states with pygit2 (a multi-hunk file, a stack of
stashes); the second half performs the one gesture a headless run cannot do
with a plain signal: choosing an entry of a context menu that blocks in
``QMenu.exec``.
"""

from __future__ import annotations

import time
from pathlib import Path

import pygit2
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

from tests.e2e.conftest import write_commit

_NAME = "Test User"
_EMAIL = "test@example.com"

# ── Repository states ────────────────────────────────────────────────────


def numbered_lines(count: int = 30, replacing: dict[int, str] | None = None) -> str:
    """``line 1`` .. ``line N``, one per line, with some lines swapped for other text.

    Two edits far enough apart (more than six lines) land in two separate
    hunks of the diff, since git keeps three lines of context around each.
    """
    replacing = replacing or {}
    return "".join(f"{replacing.get(n, f'line {n}')}\n" for n in range(1, count + 1))


def commit_numbered_file(repo_dir: Path, name: str) -> None:
    write_commit(repo_dir, name, numbered_lines(), f"Add {name}")


def stash_changes(repo_dir: Path, filename: str, content: str, message: str) -> None:
    """Edit a tracked file and stash the edit, leaving the working tree clean."""
    repo = pygit2.Repository(str(repo_dir))
    (repo_dir / filename).write_text(content)
    repo.stash(pygit2.Signature(_NAME, _EMAIL), message=message)


def stash_messages(repo_dir: Path) -> list[str]:
    """Messages of the stash list, newest first (index 0 is ``stash@{0}``)."""
    return [s.message for s in pygit2.Repository(str(repo_dir)).listall_stashes()]


# ── Context menus ────────────────────────────────────────────────────────


class MenuClicker:
    """Clicks an entry of the next context menu a widget opens.

    ``QMenu.exec`` blocks the test thread inside the handler that opened it, so
    the click has to come from a timer that fires while the menu's own event
    loop is running. It finds the popup on screen and clicks the entry with a
    real mouse event at the entry's position — the same thing a hand does.
    """

    def __init__(self, label: str, timeout_s: float = 10.0) -> None:
        self._label = label
        self._deadline = time.monotonic() + timeout_s
        self.clicked = False
        self.offered: list[str] = []

    def arm(self) -> None:
        QTimer.singleShot(0, self._poll)

    def _poll(self) -> None:
        popup = QApplication.activePopupWidget()
        if isinstance(popup, QMenu) and popup.isVisible():
            self._click(popup)
        elif time.monotonic() < self._deadline:
            QTimer.singleShot(10, self._poll)
        else:
            self._close_every_menu()  # never found: unblock QMenu.exec so the test fails on its own assertion

    @staticmethod
    def _close_every_menu() -> None:
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QMenu) and widget.isVisible():
                widget.close()

    def _click(self, menu: QMenu) -> None:
        self.offered = [a.text() for a in menu.actions() if not a.isSeparator()]
        for action in menu.actions():
            if action.text() == self._label:
                QTest.mouseClick(menu, Qt.LeftButton, pos=menu.actionGeometry(action).center())
                self.clicked = True
                return
        menu.close()  # the entry is not there: let the handler return and the test fail on it
