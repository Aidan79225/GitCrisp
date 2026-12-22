"""Draws an image file of a commit as a picture, before and after."""

from __future__ import annotations

from pathlib import PurePosixPath

from PySide6.QtCore import QObject, QRect, QSize, QTimer, Signal
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from git_gui.domain.entities import FileVersion, FileVersions
from git_gui.presentation.theme import ColorRole, get_theme_manager
from git_gui.presentation.widgets.diff_block import make_block_notice, make_muted_label
from git_gui.presentation.widgets.image_decode import FrameSequence, ImageFile

MAX_IMAGE_BYTES = 20 * 1024 * 1024
_MAX_SHOWN_HEIGHT = 320
_CHECKER = 8

# SVG is left to its text diff (see image_decode).
_SUFFIXES = frozenset(
    {".png", ".jpg", ".jpeg", ".jfif", ".gif", ".bmp", ".webp", ".ico", ".tif", ".tiff"}
)


def is_image_path(path: str) -> bool:
    return PurePosixPath(path).suffix.lower() in _SUFFIXES


class ImageCanvas(QWidget):
    """A picture fitted to the width it is given, never enlarged.

    It asks for no width of its own, so a wide picture cannot push the commit
    view sideways, and sets its height to what the fitted picture needs.
    """

    shown_changed = Signal(bool)  # whether it is on screen now

    def __init__(self, image: QImage, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._image = image
        self._width_fitted_to: int | None = None
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFixedHeight(min(image.height(), _MAX_SHOWN_HEIGHT))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.shown_changed.emit(True)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.shown_changed.emit(False)

    def picture(self) -> QImage:
        return self._image

    def set_picture(self, image: QImage) -> None:
        """Draw *image* instead, taking the height it needs if its size differs."""
        resized = image.size() != self._image.size()
        self._image = image
        if resized:
            self._fit_height()
        self.update()

    def _fit_height(self) -> None:
        self._width_fitted_to = self.width()
        self.setFixedHeight(self._fitted_size(_MAX_SHOWN_HEIGHT).height())

    def _fitted_size(self, max_height: int) -> QSize:
        width, height = self._image.width(), self._image.height()
        scale = min(1.0, self.width() / width, max_height / height)
        return QSize(max(1, round(width * scale)), max(1, round(height * scale)))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # Growing taller can bring the view's scrollbar, which takes width and
        # so asks for less height, which removes the scrollbar, for ever. A
        # gain of no more than a scrollbar's width is therefore not followed.
        scrollbar = self.style().pixelMetric(QStyle.PM_ScrollBarExtent, None, self)
        fitted_to = self._width_fitted_to
        if fitted_to is not None and fitted_to <= self.width() <= fitted_to + scrollbar:
            return
        self._fit_height()

    def paintEvent(self, event) -> None:
        target = QRect(self.rect().topLeft(), self._fitted_size(self.height()))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        self._paint_checkerboard(painter, target)
        painter.drawImage(target, self._image)

    def _paint_checkerboard(self, painter: QPainter, target: QRect) -> None:
        """What shows through a transparent picture, so its edges can be seen."""
        colors = get_theme_manager().current.colors
        painter.fillRect(target, colors.as_qcolor(ColorRole.SURFACE))
        square_color = colors.as_qcolor(ColorRole.SURFACE_VARIANT)
        for row, y in enumerate(range(target.top(), target.bottom() + 1, _CHECKER)):
            for x in range(target.left() + (row % 2) * _CHECKER, target.right() + 1, 2 * _CHECKER):
                painter.fillRect(QRect(x, y, _CHECKER, _CHECKER) & target, square_color)


class _Player(QObject):
    """Plays an animation on a canvas for as long as the canvas is shown."""

    def __init__(self, frames: FrameSequence, delay_ms: int, canvas: ImageCanvas) -> None:
        super().__init__(canvas)
        self._frames = frames
        self._delay_ms = delay_ms
        self._canvas = canvas
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._advance)
        canvas.shown_changed.connect(self._set_playing)
        self._set_playing(canvas.isVisible())

    def _set_playing(self, playing: bool) -> None:
        if playing:
            self._timer.start(self._delay_ms)
        else:
            self._timer.stop()

    def _advance(self) -> None:
        # Scrolled out of sight is not hidden: keep time, but decode nothing.
        if not self._canvas.visibleRegion().isEmpty():
            frame = self._frames.next_frame()
            if frame is None:
                return
            self._canvas.set_picture(frame.picture)
            self._delay_ms = frame.delay_ms
        self._timer.start(self._delay_ms)


class _Pager(QWidget):
    """Previous and next buttons around "Page n of m"."""

    page_changed = Signal(int)

    def __init__(self, page_count: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._page_count = page_count
        self._page = 0
        self._previous = _page_button("‹", "Previous page")
        self._next = _page_button("›", "Next page")
        self._label = make_muted_label("")
        self._label.setWordWrap(False)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in (self._previous, self._label, self._next):
            layout.addWidget(widget)
        layout.addStretch()
        self._previous.clicked.connect(self._go_back)
        self._next.clicked.connect(self._go_forward)
        self._describe()

    def _go_back(self) -> None:
        self._go_to(self._page - 1)

    def _go_forward(self) -> None:
        self._go_to(self._page + 1)

    def _go_to(self, page: int) -> None:
        self._page = page
        self._describe()
        self.page_changed.emit(page)

    def _describe(self) -> None:
        self._label.setText(f"Page {self._page + 1} of {self._page_count}")
        self._previous.setEnabled(self._page > 0)
        self._next.setEnabled(self._page < self._page_count - 1)


def _page_button(text: str, name: str) -> QToolButton:
    button = QToolButton()
    button.setText(text)
    button.setToolTip(name)
    button.setAccessibleName(name)
    button.setAutoRaise(True)
    return button


class _Side(QWidget):
    """One side of an image file: its facts and its picture."""

    def __init__(self, title: str, version: FileVersion, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = title
        self._byte_size = version.size
        self._file: ImageFile | None = None
        self._canvas: ImageCanvas | None = None

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(4)
        self._caption = make_muted_label("")
        self._layout.addWidget(self._caption)
        self._build_body(version.data)
        self._layout.addStretch()

    def _build_body(self, data: bytes | None) -> None:
        if data is None:
            self._describe(None)
            self._layout.addWidget(make_muted_label("Too large to preview."))
            return
        image_file = ImageFile(data)
        decoded = image_file.read_page()
        self._describe(decoded)
        if decoded is None:
            self._layout.addWidget(make_muted_label("Can't show this file as an image."))
            return
        if image_file.page_count > 1:
            self._add_pager(image_file)
        self._canvas = ImageCanvas(decoded.picture)
        self._canvas.setAccessibleName(f"{self._title} image")
        self._layout.addWidget(self._canvas)
        if image_file.is_animated:
            self._play(image_file)

    def _add_pager(self, image_file: ImageFile) -> None:
        # Kept only here: the pages are read from it as they are asked for.
        self._file = image_file
        pager = _Pager(image_file.page_count)
        pager.page_changed.connect(self._show_page)
        self._layout.addWidget(pager)
        self._unreadable = make_muted_label("Can't show this page.")
        self._unreadable.hide()
        self._layout.addWidget(self._unreadable)

    def _play(self, image_file: ImageFile) -> None:
        frames = image_file.frames()
        first = frames.next_frame()
        if first is not None:
            _Player(frames, first.delay_ms, self._canvas)

    def _show_page(self, page: int) -> None:
        decoded = self._file.read_page(page)
        self._describe(decoded)
        self._unreadable.setVisible(decoded is None)
        self._canvas.setVisible(decoded is not None)
        if decoded is not None:
            self._canvas.set_picture(decoded.picture)

    def _describe(self, decoded) -> None:
        facts = [self._title]
        if decoded is not None:
            facts.append(f"{decoded.real_size.width()} × {decoded.real_size.height()}")
        facts.append(_format_size(self._byte_size))
        self._caption.setText(" · ".join(facts))


class ImagePreview(QWidget):
    """The sides of one image file, next to each other."""

    def __init__(self, versions: FileVersions, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(16)
        for title, version in (("Before", versions.old), ("After", versions.new)):
            if version is not None:
                layout.addWidget(_Side(title, version), 1)


def _format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def make_image_preview(versions: FileVersions) -> ImagePreview | None:
    """A preview of *versions*, or None when there is no file on either side."""
    if versions.old is None and versions.new is None:
        return None
    return ImagePreview(versions)


def make_image_unavailable_notice() -> QLabel:
    """What a block shows when the file's bytes could not be read."""
    return make_block_notice("Image could not be loaded.")
