"""The commit pane's shared horizontal bar does not outlive the pane."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

from git_gui.domain.entities import Commit, FileStatus, Hunk, LineKind
from git_gui.presentation.widgets.diff import DiffWidget
from tests.presentation.widgets.hunk_diff_helpers import (
    build_blocks_at_once,
    new_content_is_at,
    scroll_sideways,
    workers_joined_on_exit,
)


def test_a_re_measure_still_pending_when_the_pane_is_destroyed_is_dropped(qtbot):
    """Otherwise it reaches into the destroyed container and raises."""
    queries = MagicMock()
    queries.list_submodules.execute.return_value = []
    widget = DiffWidget(queries, MagicMock())
    widget.set_buses(queries, MagicMock())  # clears the blocks, queuing a re-measure

    widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    qtbot.wait(20)


# ── Where the bar is when the pane shows something else ──────────────────────


@pytest.fixture
def commit_pane(qtbot):
    """A shown commit view of two files with a line far wider than the pane."""
    hunk = Hunk(header="@@ -1,1 +1,1 @@", lines=[(LineKind.ADDED, "x" * 600 + "\n")])
    queries = MagicMock()
    queries.list_submodules.execute.return_value = []
    queries.get_branches.execute.return_value = []
    queries.get_commit_detail.execute.return_value = Commit(
        oid="one", message="m\n", author="a", timestamp=datetime(2025, 1, 1), parents=[]
    )
    queries.get_commit_files.execute.return_value = [
        FileStatus(path=name, status="staged", delta="added") for name in ("a.txt", "b.txt")
    ]
    queries.get_commit_diff_map.execute.return_value = {"a.txt": [hunk], "b.txt": [hunk]}
    queries.get_file_diff.execute.return_value = [hunk]
    with workers_joined_on_exit():
        widget = DiffWidget(queries, MagicMock())
        qtbot.addWidget(widget)
        widget.resize(900, 900)
        widget.show()
        widget.load_commit("one")
        yield widget


def _select_file(widget: DiffWidget, row: int) -> None:
    widget._file_navigator._list_view.setCurrentIndex(widget._diff_model.index(row))


@pytest.mark.parametrize(
    "switch",
    ["another commit", "one file", "another file", "all files", "reload over one file", "filter"],
)
def test_different_content_starts_at_the_left(qtbot, commit_pane, switch):
    if switch in ("another file", "all files", "reload over one file"):
        _select_file(commit_pane, 0)
    scroll_sideways(qtbot, commit_pane)

    if switch == "another commit":
        commit_pane.load_commit("two")
    elif switch == "one file":
        _select_file(commit_pane, 0)
    elif switch == "another file":
        _select_file(commit_pane, 1)
    elif switch == "all files":
        commit_pane._file_navigator._list_view._deselect()
    elif switch == "reload over one file":
        commit_pane.load_commit("one")
    else:
        commit_pane.set_path_filter("b.txt")

    new_content_is_at(qtbot, commit_pane, 0)


def test_all_files_start_at_the_left_even_if_their_diff_arrives_at_once(qtbot, commit_pane):
    diff_map = commit_pane._queries.get_commit_diff_map.execute.return_value
    scroll_sideways(qtbot, commit_pane)

    commit_pane.load_commit("two")
    build_blocks_at_once(commit_pane, diff_map)

    new_content_is_at(qtbot, commit_pane, 0)
