"""The right pane is absent until something is selected, then slides in.

Over a real window and a real repository, so the flows that put something in
the pane are the ones the app runs. The slide is switched off for all but the
test of it (tests/conftest.py): a test that selects a commit must not find the
pane half open.
"""

from __future__ import annotations

import subprocess

from git_gui.domain.entities import WORKING_TREE_OID
from git_gui.presentation.app_settings import get_split_sizes
from git_gui.presentation.main_window.window_state import SPLIT_GRAPH
from git_gui.presentation.widgets.slide_in_pane import SlideInPane
from tests.e2e.conftest import TIMEOUT, write_commit
from tests.e2e.helpers import graph_oids, head_oid


def _laid_out(window) -> bool:
    """Whether the diff on show has had every block built, not left as a skeleton."""
    loader = window._diff._loader
    return bool(loader._block_refs) and len(loader._realized) == len(loader._block_refs)


def _window_on(qtbot, make_repo, make_window, commits: int = 2):
    repo = make_repo("work", commits=commits)
    window = make_window(repo)
    qtbot.waitUntil(lambda: len(graph_oids(window)) == commits, timeout=TIMEOUT)
    return repo, window


def _select_head(qtbot, window, repo) -> None:
    """Select the newest commit, as a click on its row does, and wait for the pane to come in."""
    window._graph.scroll_to_oid(head_oid(repo), select=True)
    qtbot.waitUntil(window._right_pane.is_open, timeout=TIMEOUT)


def _leave_a_merge_in_progress(repo) -> None:
    """Two branches that changed one file differently, merged, with the conflict left."""
    git = ["git", "-C", str(repo)]
    write_commit(repo, "shared.txt", "base\n", "Base")
    subprocess.run([*git, "checkout", "-q", "-b", "topic"], check=True)
    write_commit(repo, "shared.txt", "topic\n", "Topic's change")
    subprocess.run([*git, "checkout", "-q", "master"], check=True)
    write_commit(repo, "shared.txt", "master\n", "Master's change")
    subprocess.run([*git, "merge", "topic"], capture_output=True)  # conflicts: left unfinished


# ── Nothing selected ─────────────────────────────────────────────────────────


def test_a_fresh_window_has_no_right_pane(qtbot, make_repo, make_window):
    _repo, window = _window_on(qtbot, make_repo, make_window)

    assert not window._right_pane.is_open()
    assert window._right_pane.isHidden()


def test_a_fresh_window_has_no_handle_to_drag_at_nothing(qtbot, make_repo, make_window):
    _repo, window = _window_on(qtbot, make_repo, make_window)

    assert not window._splitter.handle(2).isVisible()


def test_the_sidebar_does_not_move_when_the_pane_opens(qtbot, make_repo, make_window):
    repo, window = _window_on(qtbot, make_repo, make_window)
    sidebar = window._splitter.sizes()[0]

    _select_head(qtbot, window, repo)

    assert abs(window._splitter.sizes()[0] - sidebar) <= 1


# ── What opens it ────────────────────────────────────────────────────────────


def test_selecting_a_commit_opens_the_pane(qtbot, make_repo, make_window):
    repo, window = _window_on(qtbot, make_repo, make_window)

    _select_head(qtbot, window, repo)

    assert window._right_pane.is_open()


def test_once_the_pane_is_in_the_selected_commit_is_revealed_in_the_narrower_list(
    qtbot, make_repo, make_window, monkeypatch
):
    repo, window = _window_on(qtbot, make_repo, make_window)
    revealed: list[int] = []
    monkeypatch.setattr(window._graph, "reveal_selection", lambda: revealed.append(1))

    _select_head(qtbot, window, repo)

    assert revealed == [1]


def test_selecting_a_commit_shows_its_diff(qtbot, make_repo, make_window):
    repo, window = _window_on(qtbot, make_repo, make_window)

    _select_head(qtbot, window, repo)

    assert window._right_stack.currentIndex() == 0
    qtbot.waitUntil(lambda: _laid_out(window), timeout=TIMEOUT)


def test_a_diff_is_laid_out_after_the_pane_has_slid_in(qtbot, make_repo, make_window, monkeypatch):
    """The page is loaded before the pane is on show, and must still be built once it is."""
    monkeypatch.setattr(SlideInPane, "ANIMATED", True)
    repo, window = _window_on(qtbot, make_repo, make_window)

    with qtbot.waitSignal(window._right_pane.settled, timeout=TIMEOUT):
        window._graph.scroll_to_oid(head_oid(repo), select=True)

    qtbot.waitUntil(lambda: _laid_out(window), timeout=TIMEOUT)
    assert window._right_pane.width() > 0


def test_a_diff_loaded_into_a_pane_already_open_is_laid_out(qtbot, make_repo, make_window):
    repo, window = _window_on(qtbot, make_repo, make_window, commits=3)
    _select_head(qtbot, window, repo)

    window._diff.load_commit(graph_oids(window)[1])

    qtbot.waitUntil(lambda: _laid_out(window), timeout=TIMEOUT)


def test_the_uncommitted_changes_row_opens_the_pane_on_the_working_tree(
    qtbot, make_repo, make_window
):
    repo, window = _window_on(qtbot, make_repo, make_window, commits=1)
    (repo / "feature.py").write_text("print('hello')\n")
    window._reload()
    qtbot.waitUntil(lambda: WORKING_TREE_OID in graph_oids(window), timeout=TIMEOUT)

    window._graph.scroll_to_oid(WORKING_TREE_OID, select=True)

    qtbot.waitUntil(window._right_pane.is_open, timeout=TIMEOUT)
    assert window._right_stack.currentIndex() == 1


def test_clicking_a_stash_opens_the_pane_though_no_commit_is_selected(
    qtbot, make_repo, make_window
):
    repo, window = _window_on(qtbot, make_repo, make_window)

    window._on_stash_clicked(head_oid(repo))

    assert window._right_pane.is_open()
    assert window._right_stack.currentIndex() == 0


def test_opening_the_reflog_selects_nothing_so_it_leaves_the_pane_away(
    qtbot, make_repo, make_window
):
    _repo, window = _window_on(qtbot, make_repo, make_window)

    window.open_reflog()
    qtbot.waitUntil(lambda: window._left_stack.currentIndex() != 0, timeout=TIMEOUT)

    assert not window._right_pane.is_open()


def test_picking_a_reflog_row_opens_the_pane_at_the_reflogs_width(qtbot, make_repo, make_window):
    repo, window = _window_on(qtbot, make_repo, make_window)
    window.open_reflog()
    qtbot.waitUntil(lambda: window._left_stack.currentIndex() != 0, timeout=TIMEOUT)

    window._on_reflog_commit_selected(head_oid(repo))

    assert window._right_pane.is_open()
    qtbot.waitUntil(
        lambda: abs(window._right_pane.width() - window._blame_sizes[2]) <= 1, timeout=TIMEOUT
    )


def test_picking_a_blame_line_opens_the_pane(qtbot, make_repo, make_window):
    repo, window = _window_on(qtbot, make_repo, make_window)

    window._on_blame_commit_selected(head_oid(repo))

    assert window._right_pane.is_open()


# ── A merge in progress: Abort and Continue are in this pane and nowhere else ─


def test_a_repo_opened_in_the_middle_of_a_merge_has_its_pane_open(qtbot, make_repo, make_window):
    repo = make_repo("work", commits=1)
    _leave_a_merge_in_progress(repo)

    window = make_window(repo)

    qtbot.waitUntil(window._right_pane.is_open, timeout=TIMEOUT)


def test_a_pane_opened_at_launch_is_as_wide_as_one_opened_later(qtbot, make_repo, make_window):
    """It is opened before the window is shown, against a splitter nothing has laid out."""
    repo = make_repo("work", commits=1)
    _leave_a_merge_in_progress(repo)
    window = make_window(repo)
    qtbot.waitUntil(window._right_pane.is_open, timeout=TIMEOUT)
    at_launch = window._right_pane.width()

    window._right_pane.close_pane(animated=False)
    window._right_pane.open(animated=False)

    assert at_launch == window._right_pane.width() > 0


# ── Putting it away ──────────────────────────────────────────────────────────


def _switch_to_another_repo_from_the_working_tree(qtbot, make_repo, make_window):
    first, window = _window_on(qtbot, make_repo, make_window, commits=1)
    second = make_repo("second", commits=1)
    (first / "feature.py").write_text("print('hello')\n")
    window._reload()
    qtbot.waitUntil(lambda: WORKING_TREE_OID in graph_oids(window), timeout=TIMEOUT)
    window._graph.scroll_to_oid(WORKING_TREE_OID, select=True)
    qtbot.waitUntil(window._right_pane.is_open, timeout=TIMEOUT)
    assert window._right_stack.currentIndex() == 1
    window._repo_store.add_open(str(second))

    window._repo_list.repo_switch_requested.emit(str(second))
    qtbot.waitUntil(lambda: window._repo_path == str(second), timeout=TIMEOUT)
    return window


def test_switching_repos_puts_the_pane_away(qtbot, make_repo, make_window):
    window = _switch_to_another_repo_from_the_working_tree(qtbot, make_repo, make_window)

    assert not window._right_pane.is_open()
    assert window._right_pane.isHidden()


def test_switching_repos_forgets_what_was_selected(qtbot, make_repo, make_window):
    window = _switch_to_another_repo_from_the_working_tree(qtbot, make_repo, make_window)

    assert window._selected_oid is None


def test_switching_repos_goes_back_to_the_diff_page(qtbot, make_repo, make_window):
    window = _switch_to_another_repo_from_the_working_tree(qtbot, make_repo, make_window)

    assert window._right_stack.currentIndex() == 0


def test_closing_the_last_repo_puts_the_pane_away(qtbot, make_repo, make_window):
    repo, window = _window_on(qtbot, make_repo, make_window)
    _select_head(qtbot, window, repo)

    window._clear_window()

    assert not window._right_pane.is_open()
    assert window._selected_oid is None


# ── What a drag leaves in the saved layout ───────────────────────────────────


def test_a_drag_before_anything_was_selected_never_saves_a_pane_of_no_width(
    qtbot, make_repo, make_window
):
    _repo, window = _window_on(qtbot, make_repo, make_window)

    window._splitter.moveSplitter(300, 1)
    window._save_window_state()

    assert get_split_sizes(SPLIT_GRAPH)[2] > 0


def test_a_drag_after_the_pane_was_put_away_never_saves_a_pane_of_no_width(
    qtbot, make_repo, make_window
):
    repo, window = _window_on(qtbot, make_repo, make_window)
    _select_head(qtbot, window, repo)
    window._right_pane.close_pane(animated=False)

    window._splitter.moveSplitter(300, 1)
    window._save_window_state()

    assert get_split_sizes(SPLIT_GRAPH)[2] > 0
