"""The window's arrangement belongs to the user, not to the app.

Two things used to throw it away: closing blame or the reflog reasserted a
hard-coded split, and nothing survived a restart at all.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QByteArray, QSettings

from git_gui.presentation.app_settings import (
    get_split_sizes,
    get_window_geometry,
    set_split_sizes,
    set_window_geometry,
)
from git_gui.presentation.main_window.window_state import (
    DEFAULT_BLAME_SPLIT,
    DEFAULT_GRAPH_SPLIT,
    SPLIT_BLAME,
    SPLIT_GRAPH,
    SPLIT_SIDEBAR,
    _sizes_to_remember,
    _with_a_right_width,
)
from git_gui.presentation.widgets.slide_in_pane import SlideInPane

# ── Storage ──────────────────────────────────────────────────────────────────


def test_nothing_saved_reads_as_absent():
    assert get_window_geometry() is None
    assert get_split_sizes(SPLIT_GRAPH) is None


def test_split_sizes_round_trip():
    set_split_sizes(SPLIT_GRAPH, [220, 230, 950])
    assert get_split_sizes(SPLIT_GRAPH) == [220, 230, 950]


def test_a_one_pane_split_still_reads_back_as_a_list():
    """The ini backend hands a one-element list back as a bare string.

    Encoding the list here rather than handing it to QSettings is what keeps
    that from turning into a str where a list[int] is expected.
    """
    set_split_sizes(SPLIT_SIDEBAR, [400])
    assert get_split_sizes(SPLIT_SIDEBAR) == [400]


def test_window_geometry_round_trips():
    blob = QByteArray(b"\x01\xd9\xd0\xcb not really a geometry")
    set_window_geometry(blob)
    assert get_window_geometry() == blob


@pytest.mark.parametrize("stored", ["", "220,nonsense,950", "220;230;950", "220,-5"])
def test_an_unreadable_split_is_treated_as_absent(stored):
    """A corrupt settings file must not stop the window opening."""
    QSettings().setValue(f"window/split_{SPLIT_GRAPH}", stored)
    assert get_split_sizes(SPLIT_GRAPH) is None


# ── The window ───────────────────────────────────────────────────────────────


def _window(qtbot, repo_path):
    from git_gui.infrastructure.remote_tag_cache import JsonRemoteTagCache
    from git_gui.infrastructure.repo_store import JsonRepoStore
    from git_gui.presentation.main_window import MainWindow
    from main import _open_session

    queries, commands = _open_session(str(repo_path))
    window = MainWindow(
        queries,
        commands,
        JsonRepoStore(),
        JsonRemoteTagCache(),
        str(repo_path),
        session_factory=_open_session,
    )
    qtbot.addWidget(window)
    return window


def test_a_drag_while_the_commit_list_is_up_is_the_commit_list_arrangement(qtbot, repo_path):
    w = _window(qtbot, repo_path)
    w._right_pane.open(animated=False)

    w._splitter.setSizes([200, 700, 500])
    w._remember_split()

    assert w._graph_sizes == w._splitter.sizes()
    assert w._blame_sizes != w._splitter.sizes(), "blame keeps its own"


def test_a_drag_while_blame_is_up_is_blame_s_arrangement(qtbot, repo_path):
    w = _window(qtbot, repo_path)
    w._right_pane.open(animated=False)
    before = list(w._graph_sizes)

    w.open_reflog()  # anything that takes over the commit list's column
    qtbot.waitUntil(lambda: w._left_stack.currentIndex() != 0)
    w._splitter.setSizes([200, 900, 300])
    w._remember_split()

    assert w._blame_sizes == w._splitter.sizes()
    assert w._graph_sizes == before, "a drag in blame must not become the commit list's split"


def test_closing_the_reflog_gives_back_the_users_split_not_the_default(qtbot, repo_path):
    """This is the one that was felt: open the reflog, close it, and the
    splitter you had dragged minutes ago snapped back to a constant.

    Asserting on what the pane asks the splitter for, rather than on the
    sizes that come back: the widgets' own minimum widths dominate at the
    sizes a headless test runs at, which would let the default and the drag
    render identically.
    """
    w = _window(qtbot, repo_path)
    w._right_pane.open(animated=False)
    w._splitter.setSizes([200, 700, 500])
    w._remember_split()
    dragged = list(w._graph_sizes)
    assert dragged != DEFAULT_GRAPH_SPLIT, "the drag has to have registered first"

    w.open_reflog()
    qtbot.waitUntil(lambda: w._left_stack.currentIndex() != 0)

    asked_for: list[list[int]] = []
    w._splitter.setSizes = asked_for.append
    w._close_reflog_pane()

    assert asked_for == [dragged]


def test_the_arrangement_survives_a_relaunch(qtbot, repo_path):
    """Also guards where the save lives: MainWindow lists QMainWindow first,
    so a closeEvent on a mixin would look correct and never run."""
    w = _window(qtbot, repo_path)
    w._right_pane.open(animated=False)
    w._splitter.setSizes([200, 700, 500])
    w._remember_split()
    saved = list(w._graph_sizes)
    assert saved != DEFAULT_GRAPH_SPLIT, "the drag has to have registered first"
    w._sidebar_splitter.setSizes([500, 300])
    sidebar = w._sidebar_splitter.sizes()

    w.close()

    reopened = _window(qtbot, repo_path)
    assert reopened._graph_sizes == saved
    assert get_split_sizes(SPLIT_SIDEBAR) == sidebar
    assert get_window_geometry() is not None


def test_a_first_run_falls_back_to_the_defaults(qtbot, repo_path):
    w = _window(qtbot, repo_path)

    assert w._graph_sizes == DEFAULT_GRAPH_SPLIT
    assert get_split_sizes(SPLIT_BLAME) is None, "nothing is written until the window closes"


# ── The right pane's share of it ─────────────────────────────────────────────


def test_a_saved_arrangement_with_no_right_pane_width_opens_the_pane_at_its_default():
    """An older build recorded the layout with the pane hidden, as having no width."""
    assert _with_a_right_width([220, 900, 0], DEFAULT_GRAPH_SPLIT) == [
        220,
        900,
        DEFAULT_GRAPH_SPLIT[2],
    ]


@pytest.mark.parametrize("saved", [None, [220, 900], [220, 900, 400, 10]])
def test_an_arrangement_that_is_missing_or_the_wrong_shape_is_the_default(saved):
    assert _with_a_right_width(saved, DEFAULT_BLAME_SPLIT) == DEFAULT_BLAME_SPLIT


def test_a_window_opened_on_a_layout_saved_with_no_right_pane_width_opens_it_at_the_default(
    qtbot, repo_path
):
    set_split_sizes(SPLIT_GRAPH, [220, 900, 0])
    set_split_sizes(SPLIT_BLAME, [220, 900, 0])

    w = _window(qtbot, repo_path)

    assert w._graph_sizes == [220, 900, DEFAULT_GRAPH_SPLIT[2]]
    assert w._blame_sizes == [220, 900, DEFAULT_BLAME_SPLIT[2]]
    assert w._wanted_right_width() == DEFAULT_GRAPH_SPLIT[2]


def test_a_saved_arrangement_with_a_right_pane_width_is_kept():
    assert _with_a_right_width([200, 700, 500], DEFAULT_GRAPH_SPLIT) == [200, 700, 500]


def test_a_pane_that_is_there_is_remembered_as_it_is_sized():
    assert _sizes_to_remember([200, 700, 500], [220, 230, 950], pane_is_there=True) == [
        200,
        700,
        500,
    ]


def test_a_pane_that_is_away_is_remembered_at_the_width_it_opens_at():
    """Its room is the list's while it is away; the list keeps what it would have beside it."""
    assert _sizes_to_remember([200, 1200, 0], [220, 230, 950], pane_is_there=False) == [
        200,
        250,
        950,
    ]


def test_a_pane_dragged_to_nothing_is_not_remembered_as_having_no_width():
    assert _sizes_to_remember([200, 1200, 0], [220, 230, 950], pane_is_there=True) == [
        200,
        250,
        950,
    ]


def test_the_right_pane_starts_away_and_the_sidebar_keeps_its_width(qtbot, repo_path):
    w = _window(qtbot, repo_path)
    w.show()
    qtbot.waitExposed(w)
    sidebar = w._splitter.sizes()[0]

    assert not w._right_pane.is_open()
    assert w._splitter.sizes()[2] == 0
    w._right_pane.open(animated=False)
    assert w._splitter.sizes()[0] == sidebar
    w._right_pane.close_pane(animated=False)
    assert w._splitter.sizes()[0] == sidebar


def test_a_drag_while_the_pane_is_away_never_records_it_as_having_no_width(qtbot, repo_path):
    w = _window(qtbot, repo_path)
    before = list(w._graph_sizes)

    w._splitter.setSizes([200, 1000, 0])
    sidebar, listing, nothing = w._splitter.sizes()
    w._remember_split()

    assert nothing == 0
    assert w._graph_sizes == [sidebar, max(listing - before[2], 1), before[2]]


def test_the_pane_opens_at_the_width_of_the_mode_the_column_is_in(qtbot, repo_path):
    w = _window(qtbot, repo_path)
    assert w._wanted_right_width() == w._graph_sizes[2]

    w.open_reflog()
    qtbot.waitUntil(lambda: w._left_stack.currentIndex() != 0)

    assert w._wanted_right_width() == w._blame_sizes[2]


def test_a_drag_made_while_the_pane_slides_is_not_remembered(qtbot, repo_path, monkeypatch):
    monkeypatch.setattr(SlideInPane, "ANIMATED", True)
    w = _window(qtbot, repo_path)
    w.show()
    qtbot.waitExposed(w)
    before = list(w._graph_sizes)
    w._right_pane.open()
    w._right_pane.animation().pause()  # a slide under way, held where it is
    assert w._right_pane.is_sliding()

    w._splitter.setSizes([200, 700, 500])
    w._remember_split()

    assert w._graph_sizes == before
