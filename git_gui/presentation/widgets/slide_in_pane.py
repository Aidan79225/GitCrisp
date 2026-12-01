"""A splitter pane that is absent until opened, and then slides in from the right.

The page keeps the width it will rest at while the pane grows around it: the
pane clips, and the page is anchored to the pane's left edge, so the page is
pushed in from the right instead of being squeezed and re-wrapped on every
frame. The pane next to it is held at the width it will rest at for the same
reason, so it reflows once, when the slide starts, and not per frame.

Colours and spacing are not this widget's business; it only moves widgets.
"""

from __future__ import annotations

from collections.abc import Callable
from enum import Enum, auto

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QEvent,
    QObject,
    QSize,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QSplitter, QWidget

OPEN_MS = 180
CLOSE_MS = 140
MIN_SLIDE_MS = 40  # a reversal near the end of a slide still shows as a movement


class ClipHost(QWidget):
    """Holds one widget, and can pin it to a width of its own.

    At rest the content fills the host. While pinned it keeps that width,
    anchored to the left edge, and whatever does not fit is clipped.
    """

    def __init__(self, content: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._content = content
        content.setParent(self)
        self._pinned: int | None = None

    def content(self) -> QWidget:
        return self._content

    def pin(self, width: int | None) -> None:
        """Keep the content `width` wide whatever the host's width, or let it fill the host."""
        self._pinned = width
        self._fit_content()
        self.updateGeometry()

    def is_pinned(self) -> bool:
        return self._pinned is not None

    def sizeHint(self) -> QSize:
        return self._content.sizeHint()

    def minimumSizeHint(self) -> QSize:
        # Pinned, the host may be squeezed to nothing: the clipped content is what shrinks.
        return QSize(0, 0) if self._pinned is not None else self._content.minimumSizeHint()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_content()

    def _fit_content(self) -> None:
        width = self.width() if self._pinned is None else self._pinned
        self._content.setGeometry(0, 0, width, self.height())


def _resting_minimum_width(widget: QWidget) -> int:
    """The least width `widget` asks for at rest, even while it is pinned and asks for none."""
    if isinstance(widget, ClipHost):
        return widget.content().minimumSizeHint().width()
    return widget.minimumSizeHint().width()


class _State(Enum):
    CLOSED = auto()
    OPENING = auto()
    OPEN = auto()
    CLOSING = auto()


class SlideInPane(ClipHost):
    """The last pane of a horizontal QSplitter: hidden until opened, then slid in.

    The pane just before it in the splitter gives up the room. If that pane is
    a ClipHost it is pinned for the length of the slide. Nothing else in the
    splitter moves.

    Closed, the pane is hidden, and with it its splitter handle: there is
    nothing to drag. The width it opens at is asked for when it opens.
    """

    # Tests switch this off so a pane is never caught half open; open and
    # close then apply their end state at once.
    ANIMATED = True

    settled = Signal(bool)  # once per transition: True when it ended open, False closed

    def __init__(self, content: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(content, parent)
        self._state = _State.CLOSED
        self._width_provider: Callable[[], int] = lambda: max(content.sizeHint().width(), 1)
        self._anim = QVariantAnimation(self)
        self._anim.valueChanged.connect(self._on_frame)
        self._anim.finished.connect(self._on_finished)
        self.hide()

    def set_width_provider(self, provider: Callable[[], int]) -> None:
        """Ask `provider` how wide the pane should be each time it opens."""
        self._width_provider = provider

    def animation(self) -> QVariantAnimation:
        return self._anim

    def is_open(self) -> bool:
        """Whether the pane is open or on its way to being so."""
        return self._state in (_State.OPENING, _State.OPEN)

    def is_sliding(self) -> bool:
        # Not "running": a paused slide has not settled either.
        return self._anim.state() != QAbstractAnimation.State.Stopped

    def open(self, animated: bool = True) -> None:
        # A pane the user has dragged shut is still open, and asking again opens it out.
        if self.is_open() and (self.is_sliding() or self.width() > 0):
            return
        self._state = _State.OPENING
        self._slide_to(self._open_width(), OPEN_MS, QEasingCurve.OutCubic, animated)

    def close_pane(self, animated: bool = True) -> None:
        if not self.is_open():
            return
        self._state = _State.CLOSING
        self._slide_to(0, CLOSE_MS, QEasingCurve.InCubic, animated)

    # ── Sliding ──────────────────────────────────────────────────────────────

    def _slide_to(
        self, target: int, base_ms: int, easing: QEasingCurve.Type, animated: bool
    ) -> None:
        self._anim.stop()
        splitter = self._splitter()
        if splitter is None:
            self._settle(target)
            return
        if self.isHidden():
            self.pin(target)  # a page shown at no width never lays its lazy content out
            self.show()
            self._refresh_splitter()
            self._set_width(0)
        start = self.width()
        if not splitter.isVisible():
            # Its sizes are those of a splitter nothing has laid out: look again once it is shown.
            splitter.installEventFilter(self)
        if not (animated and self.ANIMATED) or not splitter.isVisible() or start == target:
            self._settle(target)
            return
        held = max(target, start, self._pinned or 0)  # the page keeps the widest it has been
        self.pin(held)
        neighbour = self._neighbour()
        if isinstance(neighbour, ClipHost):
            shared = self._shared(splitter)
            # Closed, the pane's handle goes too, and its room is the neighbour's.
            neighbour.pin(shared - target if target else shared + splitter.handleWidth())
        self._anim.setStartValue(start)
        self._anim.setEndValue(target)
        self._anim.setEasingCurve(easing)
        self._anim.setDuration(max(MIN_SLIDE_MS, base_ms * abs(target - start) // max(held, 1)))
        self._anim.start()

    def _on_frame(self, value: int) -> None:
        self._set_width(int(value))

    def _on_finished(self) -> None:
        self._settle(int(self._anim.endValue()))

    def _settle(self, target: int) -> None:
        """Put the splitter in the state the transition ends in, then unpin both panes.

        Unpinned last: the page is never resized while it is on screen, only
        unpinned once the pane around it is as wide as the page already is.
        """
        if self._state is _State.OPENING:
            self._state = _State.OPEN
            self._set_width(self._within_room(target))  # a pinned pane has no minimum to keep
            self._unpin_both()
        else:
            self._state = _State.CLOSED
            if not self.is_pinned():
                self.pin(max(self.width(), 1))  # the page leaves at the width it had, not squeezed
            self._set_width(0)
            self.hide()
            self._unpin_both()
            self._refresh_splitter()
        self.settled.emit(self._state is _State.OPEN)

    def _unpin_both(self) -> None:
        neighbour = self._neighbour()
        if isinstance(neighbour, ClipHost):
            neighbour.pin(None)
        self.pin(None)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Work out the width a pane opened before the splitter was shown ends at, once it is."""
        if event.type() == QEvent.Type.Show and watched is self._splitter():
            watched.removeEventFilter(self)
            if self.is_open() and not self.is_sliding():
                self._set_width(self._open_width())
        return False

    # ── The splitter this pane is a child of ─────────────────────────────────

    def _splitter(self) -> QSplitter | None:
        parent = self.parentWidget()
        return parent if isinstance(parent, QSplitter) else None

    def _neighbour(self) -> QWidget | None:
        splitter = self._splitter()
        index = splitter.indexOf(self) if splitter is not None else 0
        return splitter.widget(index - 1) if index > 0 else None

    def _pair(self, splitter: QSplitter) -> int:
        """The room this pane and its neighbour share."""
        index = splitter.indexOf(self)
        sizes = splitter.sizes()
        return sizes[index - 1] + sizes[index]

    def _shared(self, splitter: QSplitter) -> int:
        """The room the neighbour and this pane share once the pane is shown, handle taken out."""
        return self._pair(splitter) - (splitter.handleWidth() if self.isHidden() else 0)

    def _refresh_splitter(self) -> None:
        """Have the splitter count the pane's handle, or not, now rather than on a later turn.

        Until it does, the room it reports is a handle too wide or too narrow, and the
        pane ends a few pixels off the width it was asked for once the event loop runs.
        """
        splitter = self._splitter()
        if splitter is not None:
            splitter.refresh()

    def _open_width(self) -> int:
        """The width the provider asks for, kept within the room.

        Worked out before the slide, so the page is pinned at the width it will
        end at and does not snap when the slide is over.
        """
        return self._within_room(self._width_provider())

    def _within_room(self, width: int) -> int:
        """`width`, but never so wide that the neighbour is left under its minimum."""
        splitter = self._splitter()
        neighbour = self._neighbour()
        if splitter is None or neighbour is None:
            return max(width, 1)
        return max(1, min(width, self._shared(splitter) - _resting_minimum_width(neighbour)))

    def _set_width(self, width: int) -> None:
        splitter = self._splitter()
        index = splitter.indexOf(self) if splitter is not None else 0
        if splitter is None or index < 1:
            return
        pair = self._pair(splitter)
        width = max(0, min(width, pair))
        sizes = splitter.sizes()
        sizes[index - 1], sizes[index] = pair - width, width
        splitter.setSizes(sizes)
