"""A reload rebuilds the repo list; it must not take the user's place in it away."""

from __future__ import annotations

from PySide6.QtCore import Qt

from git_gui.presentation.widgets.repo_list import RepoListWidget
from tests.presentation.widgets.test_repo_list_worktrees import _FakeStore

_OPEN = [f"C:/a/open{n:02d}" for n in range(40)]
_RECENT = ["C:/b/recent1", "C:/b/recent2"]


def _shown_list(qtbot) -> RepoListWidget:
    w = RepoListWidget(_FakeStore(open_=_OPEN, recent=_RECENT, active=_OPEN[0]))
    qtbot.addWidget(w)
    w.resize(320, 300)
    w.reload()
    w.show()
    qtbot.waitExposed(w)
    return w


def _header(w: RepoListWidget, title: str):
    model = w._model
    return next(model.item(r) for r in range(model.rowCount()) if model.item(r).text() == title)


def test_a_reload_keeps_the_list_scrolled_where_it_was(qtbot):
    w = _shown_list(qtbot)
    bar = w._tree.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 0)
    bar.setValue(bar.maximum() // 2)
    scrolled_to = bar.value()

    w.reload()

    assert bar.value() == scrolled_to


def test_a_reload_keeps_a_folded_section_folded(qtbot):
    w = _shown_list(qtbot)
    recent = w._model.indexFromItem(_header(w, "RECENT"))
    w._tree.collapse(recent)

    w.reload()

    assert not w._tree.isExpanded(w._model.indexFromItem(_header(w, "RECENT")))
    assert w._tree.isExpanded(w._model.indexFromItem(_header(w, "OPEN")))


def test_a_reload_still_opens_a_section_that_was_not_folded(qtbot):
    w = _shown_list(qtbot)

    w.reload()

    for title in ("OPEN", "RECENT"):
        assert w._tree.isExpanded(w._model.indexFromItem(_header(w, title)))
    assert _header(w, "OPEN").child(0).data(Qt.UserRole) == _OPEN[0]
