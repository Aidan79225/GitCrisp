"""Clicking a repo in the sidebar list must not move the list under the user's hand."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from git_gui.presentation.widgets.repo_list import _KIND_ROLE, _RowKind
from tests.e2e.conftest import TIMEOUT


def test_clicking_a_repo_keeps_the_list_where_it_was_scrolled(qtbot, make_repo, make_window):
    repos = [make_repo(f"repo{n:02d}", commits=1) for n in range(30)]
    window = make_window(repos[0])
    for path in repos[1:]:
        window._repo_store.add_open(str(path))
    window._repo_list.reload()
    window.resize(900, 500)
    tree = window._repo_list._tree
    bar = tree.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 0, timeout=TIMEOUT)
    bar.setValue(bar.maximum() // 2)
    qtbot.wait(50)
    scrolled_to = bar.value()
    assert scrolled_to > 0

    # Click the repo the user sees in the middle of the list, as they would.
    centre = tree.viewport().rect().center()
    row = tree.indexAt(centre)
    target = row.data(Qt.UserRole)
    assert row.data(_KIND_ROLE) is _RowKind.OPEN
    assert target != str(repos[0])  # the repo already open is not a switch
    QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=centre)

    qtbot.waitUntil(lambda: window._repo_path == target, timeout=TIMEOUT)
    qtbot.wait(300)  # let every reload the switch queues run
    assert bar.value() == scrolled_to
