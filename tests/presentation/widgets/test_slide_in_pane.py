"""A pane that is absent until opened, then slides in from the right.

Driven through the real QSplitter it lives in, shown, because the splitter's
own redistribution is exactly what the pane has to get right. The slide is
stepped by hand on the pane's animation rather than waited for, so nothing
here depends on a clock.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QSplitter, QVBoxLayout, QWidget

from git_gui.presentation.widgets.slide_in_pane import CLOSE_MS, ClipHost, SlideInPane

QWIDGETSIZE_MAX = 16777215  # Qt's "no maximum"
PAGE_MIN = 230
LIST_MIN = 260
SIDEBAR = 220
OPEN_AT = 500


class _Page(QLabel):
    """Records every width it is given, so a reflow shows up as an extra entry."""

    def __init__(self) -> None:
        super().__init__("page")
        self.setMinimumWidth(PAGE_MIN)
        self.widths: list[int] = []

    def resizeEvent(self, event) -> None:
        self.widths.append(event.size().width())
        super().resizeEvent(event)


class _Layout:
    """A sidebar, a list and the pane in one splitter, as the main window has them."""

    def __init__(self, qtbot, *, shown: bool = True, width: int = 1400) -> None:
        self.page = _Page()
        listing = QLabel("list")
        listing.setMinimumWidth(LIST_MIN)
        self.list_host = ClipHost(listing)
        self.pane = SlideInPane(self.page)
        self.pane.set_width_provider(lambda: OPEN_AT)
        self.sidebar = QLabel("side")
        self.sidebar.setMinimumWidth(70)
        self.splitter = QSplitter(Qt.Horizontal)
        for part in (self.sidebar, self.list_host, self.pane):
            self.splitter.addWidget(part)
        for index, stretch in enumerate((0, 1, 1)):
            self.splitter.setStretchFactor(index, stretch)
        self.splitter.setSizes([SIDEBAR, width - SIDEBAR, 0])
        self.splitter.resize(width, 600)
        qtbot.addWidget(self.splitter)
        self.settled: list[bool] = []
        self.pane.settled.connect(self.settled.append)
        if shown:
            self.splitter.show()
            qtbot.waitExposed(self.splitter)

    def step_to(self, fraction: float) -> None:
        anim = self.pane.animation()
        anim.pause()
        anim.setCurrentTime(round(anim.duration() * fraction))


@pytest.fixture(autouse=True)
def _slide(monkeypatch):
    """The conftest switches the slide off for the main window's tests; these test it."""
    monkeypatch.setattr(SlideInPane, "ANIMATED", True)


@pytest.fixture
def layout(qtbot) -> _Layout:
    return _Layout(qtbot)


# ── Closed ───────────────────────────────────────────────────────────────────


def test_the_pane_is_absent_until_opened(layout):
    assert layout.pane.isHidden()
    assert not layout.pane.is_open()
    assert not layout.splitter.handle(2).isVisible(), "no handle to drag at nothing"
    assert layout.splitter.sizes()[2] == 0


def test_the_sidebar_is_not_given_the_room_a_pane_that_is_not_there_would_have_taken(layout):
    assert layout.sidebar.width() == SIDEBAR


# ── Opening and closing without a slide ──────────────────────────────────────


def test_opening_gives_the_pane_the_width_it_is_asked_for(layout):
    layout.pane.open(animated=False)
    QApplication.processEvents()  # the splitter settles its handles on a later turn

    assert layout.pane.isVisible()
    assert layout.pane.width() == OPEN_AT
    assert layout.page.width() == OPEN_AT


def test_the_width_is_asked_for_each_time_the_pane_opens(layout):
    layout.pane.open(animated=False)
    layout.pane.close_pane(animated=False)
    layout.pane.set_width_provider(lambda: 400)

    layout.pane.open(animated=False)

    assert layout.pane.width() == 400


def test_closing_hides_the_pane_and_gives_its_room_back(layout):
    list_before = layout.list_host.width()
    layout.pane.open(animated=False)
    assert layout.list_host.width() < list_before

    layout.pane.close_pane(animated=False)

    assert layout.pane.isHidden()
    assert not layout.splitter.handle(2).isVisible()
    assert layout.list_host.width() == list_before


def test_the_sidebar_keeps_its_width_through_open_and_close(layout):
    layout.pane.open(animated=False)
    assert layout.sidebar.width() == SIDEBAR

    layout.pane.close_pane(animated=False)
    assert layout.sidebar.width() == SIDEBAR


def test_settling_is_announced_once_per_transition_with_where_it_ended(layout):
    layout.pane.open(animated=False)
    layout.pane.close_pane(animated=False)

    assert layout.settled == [True, False]


def test_opening_an_open_pane_or_closing_a_closed_one_does_nothing(layout):
    layout.pane.close_pane(animated=False)
    assert layout.settled == []

    layout.pane.open(animated=False)
    layout.pane.open(animated=False)
    assert layout.settled == [True]


def test_with_animation_switched_off_open_and_close_apply_at_once(layout, monkeypatch):
    monkeypatch.setattr(SlideInPane, "ANIMATED", False)

    layout.pane.open()
    assert layout.pane.width() == OPEN_AT
    assert not layout.pane.is_sliding()

    layout.pane.close_pane()
    assert layout.pane.isHidden()
    assert layout.settled == [True, False]


def test_a_splitter_that_is_not_shown_applies_the_end_state_at_once(qtbot):
    layout = _Layout(qtbot, shown=False)

    layout.pane.open()
    assert layout.pane.is_open()
    assert not layout.pane.is_sliding()

    layout.pane.close_pane()
    assert not layout.pane.is_open()
    assert layout.settled == [True, False]


# ── The slide ────────────────────────────────────────────────────────────────


def test_the_page_slides_in_instead_of_being_squeezed(layout):
    layout.pane.open()
    layout.step_to(0.5)

    assert 0 < layout.pane.width() < OPEN_AT
    assert layout.page.width() == OPEN_AT, "the page keeps the width it will rest at"
    assert layout.page.mapTo(layout.pane, layout.page.rect().topLeft()).x() == 0


def test_the_page_is_never_given_no_width_while_it_is_on_screen(layout, qtbot):
    """A page shown at no width never lays its lazy content out, and does not on being widened."""
    layout.page.setMinimumWidth(0)  # or the page would be held at its minimum, never at none
    layout.pane.open()
    layout.step_to(0.5)
    with qtbot.waitSignal(layout.pane.settled):
        layout.step_to(1.0)
    layout.pane.close_pane(animated=False)
    layout.pane.open(animated=False)

    assert 0 not in layout.page.widths


def test_neither_pane_reflows_while_it_slides(layout):
    layout.pane.open()
    layout.step_to(0.0)
    reflowed = len(layout.page.widths)
    list_width = layout.list_host.content().width()

    for fraction in (0.25, 0.5, 0.75):
        layout.step_to(fraction)
        assert layout.list_host.content().width() == list_width

    assert len(layout.page.widths) == reflowed


def test_the_list_is_held_at_the_width_it_will_rest_at(layout):
    layout.pane.open()
    layout.step_to(0.5)
    held = layout.list_host.content().width()

    layout.step_to(1.0)

    assert layout.list_host.content().width() == held


def test_the_sidebar_does_not_move_during_a_slide(layout):
    layout.pane.open()

    for fraction in (0.0, 0.3, 0.7, 1.0):
        layout.step_to(fraction)
        assert layout.sidebar.width() == SIDEBAR


def test_a_finished_slide_leaves_nothing_pinned(layout, qtbot):
    with qtbot.waitSignal(layout.pane.settled) as opened:
        layout.pane.open()
        layout.step_to(1.0)

    QApplication.processEvents()  # nothing is left for the splitter to correct on a later turn
    assert opened.args == [True]
    assert layout.pane.width() == OPEN_AT
    assert not layout.pane.is_pinned()
    assert not layout.list_host.is_pinned()
    assert not layout.pane.is_sliding()
    assert layout.pane.minimumSizeHint().width() == PAGE_MIN


def test_closing_slides_the_page_out_and_then_hides_the_pane(layout, qtbot):
    layout.pane.open(animated=False)

    layout.pane.close_pane()
    layout.step_to(0.5)
    assert 0 < layout.pane.width() < OPEN_AT
    assert layout.page.width() == OPEN_AT

    with qtbot.waitSignal(layout.pane.settled) as closed:
        layout.step_to(1.0)
    assert closed.args == [False]
    assert layout.pane.isHidden()
    assert not layout.pane.is_open()


def test_a_paused_slide_still_counts_as_sliding(layout):
    layout.pane.open()
    layout.step_to(0.5)

    assert layout.pane.is_sliding()


def test_reversing_a_slide_continues_from_where_it_is(layout, qtbot):
    layout.pane.open()
    layout.step_to(0.5)
    reached = layout.pane.width()

    layout.pane.close_pane()

    anim = layout.pane.animation()
    assert anim.startValue() == reached
    assert anim.endValue() == 0
    with qtbot.waitSignal(layout.pane.settled) as closed:
        layout.step_to(1.0)
    assert closed.args == [False]


def test_reversing_a_slide_does_not_squeeze_the_page(layout):
    layout.pane.open()
    layout.step_to(0.5)
    reflowed = len(layout.page.widths)

    layout.pane.close_pane()

    assert layout.page.width() == OPEN_AT
    assert len(layout.page.widths) == reflowed


def test_a_close_takes_less_time_the_less_of_the_pane_is_open(layout, qtbot):
    layout.pane.open()
    layout.step_to(0.5)
    layout.pane.close_pane()
    from_half_open = layout.pane.animation().duration()

    with qtbot.waitSignal(layout.pane.settled):
        layout.step_to(1.0)
    layout.pane.open(animated=False)
    layout.pane.close_pane()
    from_fully_open = layout.pane.animation().duration()

    assert from_half_open < from_fully_open == CLOSE_MS


def test_asking_again_for_what_is_already_under_way_does_not_restart_it(layout):
    layout.pane.open()
    layout.step_to(0.5)
    at = layout.pane.animation().currentTime()

    layout.pane.open()

    assert layout.pane.animation().currentTime() == at
    assert layout.settled == []


# ── At rest ──────────────────────────────────────────────────────────────────


def test_at_rest_the_page_fills_the_pane_and_follows_a_drag(layout):
    layout.pane.open(animated=False)

    layout.splitter.moveSplitter(sum(layout.splitter.sizes()[:2]) - 100, 2)

    assert layout.pane.width() > OPEN_AT
    assert layout.page.width() == layout.pane.width()


def test_at_rest_the_pane_asks_for_what_its_page_needs(layout):
    layout.pane.open(animated=False)

    assert layout.pane.minimumSizeHint().width() == PAGE_MIN
    assert layout.list_host.minimumSizeHint().width() == LIST_MIN


def test_a_pane_dragged_to_nothing_at_rest_is_still_open_and_opens_out_when_asked_again(layout):
    layout.pane.open(animated=False)
    layout.splitter.moveSplitter(sum(layout.splitter.sizes()[:2]) + 400, 2)
    assert layout.pane.is_open()
    assert layout.pane.width() == 0

    layout.pane.open(animated=False)

    assert layout.pane.width() == OPEN_AT


# ── Narrow and resized windows ───────────────────────────────────────────────


def test_a_pane_too_wide_for_the_window_leaves_the_list_its_minimum(qtbot):
    layout = _Layout(qtbot, width=800)

    layout.pane.open(animated=False)

    assert layout.list_host.width() >= LIST_MIN
    assert layout.pane.width() < OPEN_AT


def test_in_a_narrow_window_the_page_is_pinned_at_the_width_it_will_end_at(qtbot):
    layout = _Layout(qtbot, width=800)
    layout.pane.open()
    layout.step_to(0.5)
    pinned = layout.page.width()

    with qtbot.waitSignal(layout.pane.settled):
        layout.step_to(1.0)

    assert pinned == layout.pane.width() < OPEN_AT


def test_a_pane_opened_before_the_splitter_is_shown_asks_for_its_width_again_when_it_is(qtbot):
    """Sized against a splitter nothing has laid out, the width worked out is a small one.

    The splitter is shown inside a container that is already on screen, so that what
    size it gets is not up to a window system.
    """
    layout = _Layout(qtbot, shown=False, width=640)
    container = QWidget()
    qtbot.addWidget(container)
    QVBoxLayout(container).addWidget(layout.splitter)
    layout.splitter.hide()
    container.resize(1400, 600)
    container.show()
    qtbot.waitExposed(container)
    layout.splitter.setFixedWidth(640)
    layout.pane.open()  # asked for 500, against a splitter with room for far less
    layout.pane.set_width_provider(lambda: 300)  # over the page's minimum, under any room

    layout.splitter.setMinimumWidth(0)
    layout.splitter.setMaximumWidth(QWIDGETSIZE_MAX)
    layout.splitter.show()

    assert layout.pane.width() == 300


def test_resizing_the_window_mid_slide_still_ends_with_sizes_that_fit(layout, qtbot):
    layout.pane.open()
    layout.step_to(0.5)

    layout.splitter.resize(900, 600)
    with qtbot.waitSignal(layout.pane.settled):
        layout.step_to(1.0)

    handle = layout.splitter.handleWidth()
    assert sum(layout.splitter.sizes()) + handle * 2 == layout.splitter.width()
    assert layout.list_host.width() >= LIST_MIN
    assert layout.pane.width() >= PAGE_MIN


# ── ClipHost ─────────────────────────────────────────────────────────────────


def test_a_host_fills_its_content_until_it_is_pinned(qtbot):
    page = _Page()
    host = ClipHost(page)
    qtbot.addWidget(host)
    host.resize(300, 100)
    host.show()
    qtbot.waitExposed(host)

    assert page.width() == 300

    host.pin(500)
    assert page.width() == 500
    assert page.x() == 0
    assert host.minimumSizeHint().width() == 0

    host.pin(None)
    assert page.width() == 300
    assert host.minimumSizeHint().width() == PAGE_MIN
