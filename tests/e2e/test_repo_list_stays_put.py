"""Clicking a repo in the sidebar list must not move the list under the user's hand."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtTest import QTest

from git_gui.presentation.widgets.repo_list import _KIND_ROLE, _RowKind
from tests.e2e.conftest import TIMEOUT


def _row_of(tree, path: str) -> QModelIndex:
    model = tree.model()
    stack = [model.index(r, 0) for r in range(model.rowCount())]
    while stack:
        index = stack.pop()
        if index.data(Qt.UserRole) == path:
            return index
        stack.extend(model.index(r, 0, index) for r in range(model.rowCount(index)))
    raise AssertionError(f"no row for {path}")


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
    bar.setValue(bar.maximum())
    qtbot.wait(50)
    scrolled_to = bar.value()
    assert scrolled_to > 0

    target = str(repos[-2])
    index = _row_of(tree, target)
    assert index.data(_KIND_ROLE) is _RowKind.OPEN
    QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=tree.visualRect(index).center())

    qtbot.waitUntil(lambda: window._repo_path == target, timeout=TIMEOUT)
    qtbot.wait(300)  # let every reload the switch queues run
    assert bar.value() == scrolled_to
