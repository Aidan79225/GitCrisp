"""How a commit row lays its info out: how wide it is, and where it starts.

The info is as wide as the list's viewport leaves it, not as wide as the cell:
a cell wider than the list is what a graph with more lanes than fit has, and
must not push a row's date and sha past the edge of the list. It starts right
after that row's own lanes, which are always drawn in full.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFont, QFontMetrics, QImage, QPainter, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QHeaderView, QStyleOptionViewItem, QTableView

from git_gui.presentation.models.graph_model import INFO_ROLE, LANE_ROLE, CommitInfo, LaneData
from git_gui.presentation.widgets.commit_row_delegate import (
    CELL_PAD,
    FALLBACK_ROW_WIDTH,
    MIN_INFO_WIDTH,
    CommitRowDelegate,
    readable_info_width,
    row_info_width,
    row_width,
)
from git_gui.presentation.widgets.graph_lane_painter import LANE_W, row_graph_width

NARROW = LaneData(lane=0, color_idx=0, n_lanes=1)
WIDE = LaneData(lane=0, color_idx=0, n_lanes=20, lines=[(19, 19, 1)])
BARE_ROW_W = 40 * LANE_W  # room for every lane of the wide row and its info
MANY_BADGES = [f"feature/some-long-branch-name-{n}" for n in range(12)]


def _info(branch_names: list[str] | None = None) -> CommitInfo:
    return CommitInfo(
        author="Alice",
        timestamp="2026-10-16",
        short_oid="bc8a15f6",
        branch_names=branch_names or [],
        head_branch=None,
        message="Fix typo",
    )


# ── The geometry ─────────────────────────────────────────────────────────────


def test_a_roomy_list_gives_the_info_the_full_minimum():
    assert readable_info_width(1000) == MIN_INFO_WIDTH


def test_a_narrow_list_never_gives_the_minimum_more_than_half_of_it():
    narrow = MIN_INFO_WIDTH

    assert readable_info_width(narrow) == narrow // 2


def test_the_info_fills_what_the_viewport_leaves_right_of_the_lanes():
    assert row_info_width(800, indent=100) == 800 - 100 - CELL_PAD * 2


def test_the_info_keeps_its_minimum_when_the_lanes_leave_it_less():
    assert row_info_width(800, indent=700) == MIN_INFO_WIDTH


def test_a_row_is_as_wide_as_the_viewport_when_its_info_fills_it():
    assert row_width(800, indent=100) == 800


def test_a_row_is_wider_than_the_viewport_only_by_the_minimum_its_lanes_squeezed():
    assert row_width(800, indent=700) == 700 + CELL_PAD * 2 + MIN_INFO_WIDTH


@pytest.mark.parametrize("indent", [0, 20, 200, 700, 2000])
def test_a_row_is_never_narrower_than_the_viewport(indent):
    assert row_width(800, indent) >= 800


# ── The delegate asked directly: the cell is all it knows ───────────────────


class _TextRecorder(QPainter):
    def __init__(self, device: QImage) -> None:
        super().__init__(device)
        self.rects: dict[str, QRect] = {}

    def drawText(self, rect, flags, text):
        self.rects[text] = QRect(rect)
        super().drawText(rect, flags, text)


def _model_of(lane_data: LaneData, info: CommitInfo) -> QStandardItemModel:
    model = QStandardItemModel(1, 1)
    item = QStandardItem()
    item.setData(lane_data, LANE_ROLE)
    item.setData(info, INFO_ROLE)
    model.setItem(0, 0, item)
    return model


def _bare_option(width: int) -> QStyleOptionViewItem:
    option = QStyleOptionViewItem()
    option.rect = QRect(0, 0, width, 200)
    option.fontMetrics = QFontMetrics(QFont(), QImage(1, 1, QImage.Format_ARGB32))
    return option


def _bare_height(info: CommitInfo, width: int) -> int:
    model = _model_of(NARROW, info)
    return CommitRowDelegate().sizeHint(_bare_option(width), model.index(0, 0)).height()


def _painted_bare(lane_data: LaneData | None, width: int) -> tuple[QImage, dict[str, QRect]]:
    model = _model_of(lane_data, _info())
    image = QImage(width, 200, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = _TextRecorder(image)
    CommitRowDelegate().paint(painter, _bare_option(width), model.index(0, 0))
    painter.end()
    return image, painter.rects


def _bare_author_width(lane_data: LaneData, width: int) -> int:
    return _painted_bare(lane_data, width)[1]["Alice"].width()


@pytest.mark.parametrize("lane_data", [NARROW, WIDE])
def test_the_info_starts_where_the_rows_own_lanes_end(lane_data):
    _image, texts = _painted_bare(lane_data, BARE_ROW_W)

    assert texts["Alice"].left() == row_graph_width(lane_data) + CELL_PAD


def test_every_lane_of_a_wide_row_is_painted_none_cut_off():
    image, _texts = _painted_bare(WIDE, BARE_ROW_W)

    last_lane_x = 19 * LANE_W + LANE_W // 2
    assert image.pixelColor(last_lane_x, 1).alpha() > 0


def test_a_row_with_no_lane_data_has_no_graph_column():
    _image, texts = _painted_bare(None, BARE_ROW_W)

    assert texts["Alice"].left() == CELL_PAD


def test_a_bare_cell_lays_the_info_out_against_its_own_width():
    assert _bare_author_width(NARROW, 800) == row_info_width(800, row_graph_width(NARROW))


def test_the_info_of_a_row_with_many_lanes_keeps_its_minimum_in_a_short_cell():
    width = 400
    indent = row_graph_width(WIDE)

    assert _bare_author_width(WIDE, width) == row_info_width(width, indent)
    assert row_info_width(width, indent) > width - indent - CELL_PAD * 2


def test_a_row_is_taller_in_a_cell_too_narrow_for_its_badges():
    info = _info(MANY_BADGES)

    assert _bare_height(info, 400) > _bare_height(info, 3000)


def test_a_cell_not_yet_sized_is_laid_out_as_if_it_had_room():
    info = _info(MANY_BADGES)

    assert _bare_height(info, 0) == _bare_height(info, row_graph_width(NARROW) + FALLBACK_ROW_WIDTH)


# ── The delegate in a view: the viewport is what it lays out against ────────


def _table(qtbot, info: CommitInfo, lane_data: LaneData = NARROW) -> QTableView:
    """A one-row table whose only column is far wider than what the table shows."""
    view = QTableView()
    view.setModel(_model_of(lane_data, info))
    view.setItemDelegate(CommitRowDelegate(view))
    view.horizontalHeader().setVisible(False)
    view.verticalHeader().setVisible(False)
    view.verticalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    view.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
    view.resize(500, 300)
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)
    return view


def test_in_a_view_the_info_follows_the_viewport_not_the_wider_cell(qtbot):
    view = _table(qtbot, _info())
    view.setColumnWidth(0, view.viewport().width() * 3)
    index = view.model().index(0, 0)
    option = QStyleOptionViewItem()
    option.widget = view
    option.rect = view.visualRect(index)
    image = QImage(option.rect.width(), option.rect.height(), QImage.Format_ARGB32)
    painter = _TextRecorder(image)

    view.itemDelegate().paint(painter, option, index)
    painter.end()

    expected = row_info_width(view.viewport().width(), row_graph_width(NARROW))
    assert painter.rects["Alice"].width() == expected
    assert expected < view.columnWidth(0)


def test_in_a_view_a_rows_height_follows_the_viewport_not_the_wider_cell(qtbot):
    """The badges wrap at the viewport's width, as they would in a cell as wide as it."""
    view = _table(qtbot, _info(MANY_BADGES))
    viewport_width = view.viewport().width()
    view.setColumnWidth(0, viewport_width)
    height_in_a_matching_cell = view.sizeHintForRow(0)

    view.setColumnWidth(0, viewport_width * 3)

    assert view.sizeHintForRow(0) == height_in_a_matching_cell


def test_in_a_view_badges_that_wrap_in_the_viewport_make_a_wide_cells_row_taller(qtbot):
    one_line = _table(qtbot, _info())
    wrapped = _table(qtbot, _info(MANY_BADGES))
    wrapped.setColumnWidth(0, wrapped.viewport().width() * 3)

    assert wrapped.sizeHintForRow(0) > one_line.sizeHintForRow(0)
