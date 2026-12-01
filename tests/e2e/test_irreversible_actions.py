"""Irreversible actions, driven through the real window and checked on disk.

Discarding a file, discarding a hunk and dropping a stash each destroy work
that git cannot bring back. Each is a thin use case behind a confirmation
dialog, and each used to be emptied without a single test noticing: nothing
ran the real use case against a real repository. These tests perform the
gesture a person performs and then read the repository itself — the file on
disk, the stash list — so a use case that does nothing leaves the data intact
and fails the assertion.

Only the confirmation dialog a person would click is replaced.
"""

from __future__ import annotations

import subprocess

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QMessageBox, QToolButton

from git_gui.domain.entities import WORKING_TREE_OID
from tests.e2e.conftest import TIMEOUT
from tests.e2e.helpers import graph_oids, log_lines, working_tree_paths
from tests.e2e.helpers_local import (
    MenuClicker,
    commit_numbered_file,
    numbered_lines,
    stash_changes,
    stash_messages,
)


@pytest.fixture
def confirmations(monkeypatch):
    """Answer every confirmation dialog "Yes", recording what was asked."""
    asked: list[tuple[str, str]] = []

    def _question(parent, title, text, *args, **kwargs):
        asked.append((title, text))
        return QMessageBox.Yes

    monkeypatch.setattr(QMessageBox, "question", staticmethod(_question))
    return asked


def _open_working_tree(qtbot, window, expected_paths: list[str]):
    """Select the working-tree row, as a click on it does, once it lists *expected_paths*."""
    qtbot.waitUntil(lambda: WORKING_TREE_OID in graph_oids(window), timeout=TIMEOUT)
    window._graph.scroll_to_oid(WORKING_TREE_OID, select=True)
    qtbot.waitUntil(lambda: working_tree_paths(window) == expected_paths, timeout=TIMEOUT)
    return window._working_tree


def _right_click(qtbot, view, index, label: str) -> MenuClicker:
    """Right-click *index* in *view* and choose *label* from the menu that opens."""
    clicker = MenuClicker(label)
    clicker.arm()
    view.customContextMenuRequested.emit(view.visualRect(index).center())
    assert clicker.clicked, f"{label!r} was not in the menu; it offered {clicker.offered}"
    return clicker


def test_discarding_a_file_restores_it_and_leaves_the_others_alone(
    qtbot, make_repo, make_window, confirmations
):
    """Right-click a changed file, choose "Discard changes": that file reverts on disk."""
    repo = make_repo("discard-file", commits=2)  # file0.txt and file1.txt
    window = make_window(repo)
    qtbot.waitUntil(lambda: len(graph_oids(window)) == 2, timeout=TIMEOUT)
    (repo / "file0.txt").write_text("scribbled over\n")
    (repo / "file1.txt").write_text("also scribbled over\n")
    window._reload()
    working_tree = _open_working_tree(qtbot, window, ["file0.txt", "file1.txt"])

    index = working_tree._file_model.index(0, 0)
    assert working_tree._file_model.data(index, Qt.DisplayRole) == "file0.txt"
    _right_click(qtbot, working_tree._file_view, index, "Discard changes")

    assert (repo / "file0.txt").read_text() == "content 0\n"
    assert (repo / "file1.txt").read_text() == "also scribbled over\n"
    qtbot.waitUntil(lambda: working_tree_paths(window) == ["file1.txt"], timeout=TIMEOUT)
    assert [title for title, _ in confirmations] == ["Discard changes"]


def _discard_buttons(working_tree) -> list[QToolButton]:
    """The per-hunk discard buttons on screen, top to bottom."""
    buttons = [
        b
        for b in working_tree._hunk_diff.findChildren(QToolButton)
        if b.toolTip() == "Discard this hunk"
    ]
    return sorted(buttons, key=lambda b: b.mapTo(working_tree._hunk_diff, QPoint(0, 0)).y())


def test_discarding_one_hunk_keeps_the_files_other_hunk(
    qtbot, make_repo, make_window, confirmations
):
    """Click the discard button of the first of two hunks: only that edit is undone."""
    repo = make_repo("discard-hunk", commits=1)
    commit_numbered_file(repo, "notes.txt")
    window = make_window(repo)
    qtbot.waitUntil(lambda: len(graph_oids(window)) == 2, timeout=TIMEOUT)
    edited = numbered_lines(replacing={3: "top edit", 27: "bottom edit"})
    (repo / "notes.txt").write_text(edited)
    window._reload()
    working_tree = _open_working_tree(qtbot, window, ["notes.txt"])

    # Selecting the file is what shows its hunks, one block each.
    working_tree._file_view.setCurrentIndex(working_tree._file_model.index(0, 0))
    qtbot.waitUntil(lambda: len(_discard_buttons(working_tree)) == 2, timeout=TIMEOUT)
    qtbot.mouseClick(_discard_buttons(working_tree)[0], Qt.LeftButton)

    assert (repo / "notes.txt").read_text() == numbered_lines(replacing={27: "bottom edit"})
    qtbot.waitUntil(lambda: len(_discard_buttons(working_tree)) == 1, timeout=TIMEOUT)
    assert [title for title, _ in confirmations] == ["Discard hunk"]
    assert not any("failed" in line for line in log_lines(window))


def test_dropping_a_stash_removes_only_that_stash(qtbot, make_repo, make_window, confirmations):
    """Right-click a stash in the sidebar, choose "Drop": that stash is gone, the work in progress untouched."""
    repo = make_repo("drop-stash", commits=2)
    stash_changes(repo, "file0.txt", "first idea\n", "first idea")
    stash_changes(repo, "file0.txt", "second idea\n", "second idea")
    stash_changes(repo, "file0.txt", "third idea\n", "third idea")
    assert stash_messages(repo) == [
        "On master: third idea",
        "On master: second idea",
        "On master: first idea",
    ]
    # Work in progress taken from outside the stashes: dropping must not pop or apply anything.
    (repo / "file1.txt").write_text("edited after the stashes\n")
    (repo / "scratch.txt").write_text("never committed\n")
    status_before = _porcelain_status(repo)
    assert status_before, "the working tree must be dirty for this test to mean anything"
    window = make_window(repo)
    sidebar = window._sidebar
    qtbot.waitUntil(lambda: _stash_row(sidebar, "second idea") is not None, timeout=TIMEOUT)

    _right_click(qtbot, sidebar._tree, _stash_row(sidebar, "second idea"), "Drop")

    assert stash_messages(repo) == ["On master: third idea", "On master: first idea"]
    qtbot.waitUntil(lambda: _stash_row(sidebar, "second idea") is None, timeout=TIMEOUT)
    assert _stash_row(sidebar, "third idea") is not None
    assert _stash_row(sidebar, "first idea") is not None
    assert [title for title, _ in confirmations] == ["Drop Stash"]
    assert _porcelain_status(repo) == status_before
    assert (repo / "file0.txt").read_text() == "content 0\n"
    assert (repo / "file1.txt").read_text() == "edited after the stashes\n"
    assert (repo / "scratch.txt").read_text() == "never committed\n"


def _porcelain_status(repo_dir) -> str:
    """``git status --porcelain`` of the repository, read straight from git."""
    return subprocess.run(
        ["git", "status", "--porcelain"], cwd=repo_dir, capture_output=True, text=True, check=True
    ).stdout


def _stash_row(sidebar, message_part: str):
    """The sidebar's tree index of the stash whose message contains *message_part*."""
    model = sidebar._model
    for row in range(model.rowCount()):
        header = model.item(row)
        if header.text() != "STASHES":
            continue
        for i in range(header.rowCount()):
            if message_part in header.child(i).text():
                return model.indexFromItem(header.child(i))
    return None
