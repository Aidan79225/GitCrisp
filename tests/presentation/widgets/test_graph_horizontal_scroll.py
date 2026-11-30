"""A history with more lanes than fit beside the commit info scrolls sideways.

The whole list scrolls, lanes and commit info together, under the list's own
scrollbar: the graph is always drawn in full, and what does not fit is reached
with the scrollbar, the wheel, or by selecting a commit.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QAbstractItemView, QApplication

from git_gui.domain.entities import Commit
from git_gui.presentation.models.graph_model import LANE_ROLE
from git_gui.presentation.theme import ColorRole, get_theme_manager
from git_gui.presentation.widgets.commit_row_delegate import CELL_PAD, row_width
from git_gui.presentation.widgets.graph_lane_painter import LANE_W, graph_width
from tests.presentation.widgets.graph_helpers import graph_widget

LANES = 40


def _commit(oid: str, parents: list[str] | None = None) -> Commit:
    return Commit(
        oid=oid,
        message=oid,
        author="A <a@example.com>",
        timestamp=datetime(2026, 1, 1),
        parents=parents or [],
    )


def _wide_history(lanes: int) -> list[Commit]:
    """`lanes` tips that all descend from one root: the root row spans every lane."""
    tips = [_commit(f"tip{i}", ["root"]) for i in range(lanes)]
    return [*tips, _commit("root")]


def _shown(qtbot, commits: list[Commit], width: int = 900):
    widget = graph_widget(qtbot)
    widget.resize(width, 500)
    widget.show()
    qtbot.waitExposed(widget)
    widget._model.reload(commits, {})
    return widget


def _bar(widget):
    return widget._view.horizontalScrollBar()


def _shown_scrollable(qtbot, commits: list[Commit], width: int = 900):
    """Like `_shown`, once the list has a sideways range: Qt settles it on a later turn."""
    widget = _shown(qtbot, commits, width)
    qtbot.waitUntil(lambda: _bar(widget).maximum() > 0)
    return widget


def _needed(widget, lanes: int) -> int:
    """How wide the widest row of a `lanes`-lane history is, in this list."""
    return row_width(widget._view.viewport().width(), graph_width(lanes))


def _wheel(widget, *, dx: int = 0, dy: int = 0, modifiers=Qt.NoModifier) -> None:
    view = widget._view
    event = QWheelEvent(
        QPointF(40, 40),
        view.viewport().mapToGlobal(QPointF(40, 40)),
        QPoint(0, 0),
        QPoint(dx, dy),
        Qt.NoButton,
        modifiers,
        Qt.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(view.viewport(), event)


def test_a_history_that_fits_beside_the_info_has_no_scrollbar(qtbot):
    widget = _shown(qtbot, _wide_history(3))

    assert _bar(widget).maximum() == 0
    assert not _bar(widget).isVisible()


def test_a_history_wider_than_the_list_gets_a_scrollbar(qtbot):
    widget = _shown(qtbot, _wide_history(LANES))

    qtbot.waitUntil(lambda: _bar(widget).isVisible())


def test_the_scrollbar_reaches_exactly_the_end_of_the_widest_row(qtbot):
    widget = _shown(qtbot, _wide_history(LANES))
    view = widget._view
    qtbot.waitUntil(lambda: _bar(widget).maximum() > 0)

    assert view.columnWidth(0) == _needed(widget, LANES)
    assert _bar(widget).maximum() + view.viewport().width() == view.columnWidth(0)


def test_a_history_that_fits_gets_a_column_as_wide_as_the_list(qtbot):
    widget = _shown(qtbot, _wide_history(3))

    assert widget._view.columnWidth(0) == widget._view.viewport().width()


def test_a_wider_list_has_less_to_scroll(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES), width=700)
    narrow_max = _bar(widget).maximum()

    widget.resize(1100, 500)

    qtbot.waitUntil(lambda: _bar(widget).maximum() < narrow_max)


def test_a_narrow_list_of_a_plain_history_has_no_scrollbar(qtbot):
    """Rows must not outgrow a list too narrow for the readable minimum."""
    widget = _shown(qtbot, _wide_history(1), width=260)

    assert _bar(widget).maximum() == 0


def test_the_whole_list_scrolls_by_the_pixel(qtbot):
    widget = _shown(qtbot, _wide_history(LANES))

    assert widget._view.horizontalScrollMode() == QAbstractItemView.ScrollPerPixel
    assert _bar(widget).singleStep() == LANE_W


def test_the_wheel_with_shift_held_scrolls_the_list_sideways(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES))
    top = widget._view.verticalScrollBar().value()

    _wheel(widget, dy=-120, modifiers=Qt.ShiftModifier)

    assert _bar(widget).value() > 0
    assert widget._view.verticalScrollBar().value() == top


def test_a_sideways_wheel_scrolls_the_list(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES))

    _wheel(widget, dx=-120)

    assert _bar(widget).value() > 0


def test_the_plain_wheel_scrolls_the_list_up_and_down_not_sideways(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(200))
    widget._view.verticalScrollBar().setValue(0)

    _wheel(widget, dy=-120)

    assert _bar(widget).value() == 0
    assert widget._view.verticalScrollBar().value() > 0


def test_a_touchpad_swipe_that_is_mostly_vertical_does_not_nudge_the_list_sideways(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(200))
    _bar(widget).setValue(4 * LANE_W)
    widget._view.verticalScrollBar().setValue(0)

    _wheel(widget, dx=40, dy=-120)

    assert widget._view.verticalScrollBar().value() > 0
    assert _bar(widget).value() == 4 * LANE_W


def test_a_touchpad_swipe_that_is_mostly_sideways_does_not_nudge_the_list_up_or_down(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(200))
    widget._view.verticalScrollBar().setValue(40)

    _wheel(widget, dx=-120, dy=40)

    assert _bar(widget).value() > 0
    assert widget._view.verticalScrollBar().value() == 40


def test_shift_on_a_sideways_wheel_still_moves_by_the_notch_not_by_a_page(qtbot):
    """Held, Shift makes a slider scroll a page per notch; some mice send Shift with a sideways delta."""
    widget = _shown_scrollable(qtbot, _wide_history(150))
    _bar(widget).setValue(10 * LANE_W)

    _wheel(widget, dx=-120)
    plain = _bar(widget).value() - 10 * LANE_W
    _bar(widget).setValue(10 * LANE_W)
    _wheel(widget, dx=-120, modifiers=Qt.ShiftModifier)

    assert _bar(widget).value() - 10 * LANE_W == plain == 3 * LANE_W


def test_scrolling_to_a_row_keeps_the_sideways_position(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES) + [_commit(f"c{i}") for i in range(100)])
    _bar(widget).setValue(5 * LANE_W)
    view = widget._view

    for hint in (
        QAbstractItemView.EnsureVisible,
        QAbstractItemView.PositionAtTop,
        QAbstractItemView.PositionAtCenter,
        QAbstractItemView.PositionAtBottom,
    ):
        view.scrollTo(widget._model.index(90, 0), hint)
        assert _bar(widget).value() == 5 * LANE_W, hint


def test_moving_by_keyboard_keeps_the_sideways_position(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES))
    _bar(widget).setValue(2 * LANE_W)
    widget._view.setCurrentIndex(widget._model.index(3, 0))

    qtbot.keyClick(widget._view, Qt.Key_Down)

    assert widget._view.currentIndex().row() == 4
    assert _bar(widget).value() == 2 * LANE_W


def test_a_reload_keeps_the_sideways_position(qtbot):
    commits = _wide_history(LANES)
    widget = _shown_scrollable(qtbot, commits)
    _bar(widget).setValue(5 * LANE_W)

    widget._model.reload(commits, {})
    widget.scroll_to_oid("tip2")  # as restoring the scroll position after a reload does

    assert _bar(widget).value() == 5 * LANE_W


def _row_geometry(widget, row: int) -> tuple[int, int]:
    """Where a row's node sits and where its info starts, in the list's own pixels."""
    lane_data = widget._model.data(widget._model.index(row, 0), LANE_ROLE)
    return lane_data.lane * LANE_W + LANE_W // 2, graph_width(lane_data.span) + CELL_PAD


def _visible(widget, x: int) -> bool:
    return _bar(widget).value() <= x <= _bar(widget).value() + widget._view.viewport().width()


def test_selecting_a_commit_on_a_far_lane_scrolls_to_its_node_and_the_start_of_its_info(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES), width=400)
    far_row = LANES - 1  # the tip on the last lane
    node_x, info_x = _row_geometry(widget, far_row)
    assert not _visible(widget, node_x), "the node starts out of view"

    widget._view.selectRow(far_row)

    assert _bar(widget).value() > 0
    assert _visible(widget, node_x)
    assert _visible(widget, info_x)


def test_when_the_node_and_the_info_cannot_both_be_in_view_the_info_wins(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES), width=400)
    root_row = LANES  # its node is on lane 0 and its lanes span all of them
    node_x, info_x = _row_geometry(widget, root_row)
    assert info_x - node_x > widget._view.viewport().width()

    widget._view.selectRow(root_row)

    assert _visible(widget, info_x)
    assert not _visible(widget, node_x)


def test_a_far_lane_selected_before_the_widget_is_shown_is_revealed_once_it_is(qtbot):
    widget = graph_widget(qtbot)
    widget._model.reload(_wide_history(LANES), {})
    node_x, info_x = _row_geometry(widget, LANES - 1)

    widget._view.selectRow(LANES - 1)  # while the list has the size nothing has given it yet
    widget.resize(260, 500)  # narrower than that, so a reveal made then is not the one it needs
    widget.show()
    qtbot.waitExposed(widget)

    qtbot.waitUntil(lambda: _bar(widget).value() > 0)
    assert _visible(widget, node_x)
    assert _visible(widget, info_x)


def test_selecting_a_commit_already_in_view_leaves_the_scroll_alone(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES))
    _bar(widget).setValue(2 * LANE_W)

    widget._view.selectRow(3)  # lane 3 is inside the list at that scroll

    assert _bar(widget).value() == 2 * LANE_W


def test_restoring_the_same_selection_does_not_pull_the_list_back_to_its_node(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES))
    widget._view.selectRow(1)
    _bar(widget).setValue(4 * LANE_W)  # the user looks elsewhere

    widget._on_row_changed(widget._view.currentIndex(), widget._view.currentIndex())

    assert _bar(widget).value() == 4 * LANE_W


def test_a_narrower_history_hides_the_scrollbar_and_rewinds_the_list(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES))
    _bar(widget).setValue(10 * LANE_W)

    widget._model.reload(_wide_history(3), {})

    qtbot.waitUntil(lambda: not _bar(widget).isVisible())
    assert _bar(widget).value() == 0
    assert widget._view.columnWidth(0) == widget._view.viewport().width()


def test_a_later_page_that_widens_the_graph_extends_the_scrollbar(qtbot):
    # The first page ends before the root, so every tip's lane is still open when the next arrives.
    first_page = _wide_history(LANES)[:-1]
    widget = _shown_scrollable(qtbot, first_page)
    before = _bar(widget).maximum()

    widget._model.append([_commit(f"extra{i}", ["root"]) for i in range(10)], {})

    qtbot.waitUntil(lambda: _bar(widget).maximum() == before + 10 * LANE_W)


def test_a_listing_without_a_graph_has_no_scrollbar(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES))

    widget._model.reload(_wide_history(LANES), {}, show_graph=False)

    qtbot.waitUntil(lambda: _bar(widget).maximum() == 0)


def test_the_column_follows_the_viewport_when_the_vertical_scrollbar_appears(qtbot):
    widget = _shown(qtbot, _wide_history(LANES)[:3])
    assert not widget._view.verticalScrollBar().isVisible()
    wide_viewport = widget._view.viewport().width()

    widget._model.reload(_wide_history(200), {})
    qtbot.waitUntil(lambda: widget._view.verticalScrollBar().isVisible())

    view = widget._view
    assert view.viewport().width() < wide_viewport
    assert view.columnWidth(0) == max(view.viewport().width(), _needed(widget, 200))


def test_row_heights_follow_the_list_width_while_the_column_stays_as_wide(qtbot):
    """The commit info wraps to the list, not to the column that scrolls past it."""
    commits = _wide_history(LANES)
    badges = {"tip0": [f"feature/long-branch-name-{i}" for i in range(12)]}
    widget = _shown(qtbot, [])
    widget._model.reload(commits, badges)
    view = widget._view
    qtbot.waitUntil(lambda: view.columnWidth(0) > view.viewport().width())
    column = view.columnWidth(0)
    wide_height = view.rowHeight(0)

    widget.resize(widget.width() - 150, 500)

    qtbot.waitUntil(lambda: view.rowHeight(0) > wide_height)
    assert view.columnWidth(0) >= column


def test_the_column_and_the_scrollbar_settle_after_the_vertical_scrollbar_appears(qtbot):
    """The vertical bar narrows the viewport, which re-wraps rows, which could change it again."""
    widget = _shown(qtbot, _wide_history(LANES)[:3])
    widget._model.reload(_wide_history(200), {})
    view = widget._view
    qtbot.waitUntil(lambda: view.verticalScrollBar().isVisible())
    qtbot.waitUntil(lambda: _bar(widget).maximum() > 0)

    settled = (view.columnWidth(0), _bar(widget).maximum(), view.viewport().width())
    for _ in range(5):
        qtbot.wait(20)
        assert (view.columnWidth(0), _bar(widget).maximum(), view.viewport().width()) == settled


def test_the_selection_fills_the_visible_row_at_every_sideways_position(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES) + [_commit(f"c{i}") for i in range(10)])
    view = widget._view
    row = LANES + 3  # a row with no lanes of its own to the right, so its info is short
    view.selectRow(row)
    selected = get_theme_manager().current.colors.as_qcolor(ColorRole.PRIMARY).name()
    row_rect = view.visualRect(widget._model.index(row, 0))
    y = row_rect.bottom() - 3  # below the text, above the divider
    assert 0 <= y < view.viewport().height()

    for value in (0, _bar(widget).maximum() // 2, _bar(widget).maximum()):
        _bar(widget).setValue(value)
        image = view.viewport().grab().toImage()
        scale = image.devicePixelRatio()
        left = image.pixelColor(0, int(y * scale))
        right = image.pixelColor(int((view.viewport().width() - 1) * scale), int(y * scale))
        assert left.name() == selected, value
        assert right.name() == selected, value


def test_a_new_repo_starts_at_the_left_even_if_its_graph_is_as_wide(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES))
    _bar(widget).setValue(5 * LANE_W)

    widget.set_buses(None, None)

    assert _bar(widget).value() == 0


def test_widening_the_list_in_one_step_keeps_the_position_clamped_not_reset(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES), width=400)
    _bar(widget).setValue(_bar(widget).maximum())

    widget.resize(900, 500)

    qtbot.waitUntil(lambda: _bar(widget).maximum() < 400)
    assert _bar(widget).value() == _bar(widget).maximum() > 0


def test_the_selected_commit_is_revealed_again_for_a_list_that_has_since_narrowed(qtbot):
    widget = _shown(qtbot, _wide_history(LANES), width=1400)  # wide enough to need no scrolling
    widget._view.selectRow(LANES)  # the root: its node on lane 0, its info after all 40 lanes
    _node_x, info_x = _row_geometry(widget, LANES)
    assert _visible(widget, info_x), "in the wide list there was nothing to scroll to"
    widget.resize(260, 500)
    qtbot.waitUntil(lambda: not _visible(widget, info_x))

    widget.reveal_selection()

    assert _visible(widget, info_x)


def test_revealing_with_nothing_selected_does_nothing(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES))
    _bar(widget).setValue(3 * LANE_W)

    widget.reveal_selection()

    assert _bar(widget).value() == 3 * LANE_W


def test_a_node_less_than_a_lane_from_the_left_edge_is_given_a_lane_of_room(qtbot):
    widget = _shown_scrollable(qtbot, _wide_history(LANES))
    row = 5
    node_x, _info_x = _row_geometry(widget, row)
    _bar(widget).setValue(node_x - 4)  # in view, but not by a lane

    widget._view.selectRow(row)

    assert _bar(widget).value() == node_x - LANE_W


def test_shift_on_a_vertical_wheel_with_nothing_to_scroll_sideways_is_left_to_the_list(qtbot):
    widget = _shown(qtbot, _wide_history(3) + [_commit(f"c{i}") for i in range(100)])
    qtbot.waitUntil(lambda: widget._view.verticalScrollBar().maximum() > 0)
    assert _bar(widget).maximum() == 0
    widget._view.verticalScrollBar().setValue(0)

    _wheel(widget, dy=-120, modifiers=Qt.ShiftModifier)

    assert widget._view.verticalScrollBar().value() > 0
