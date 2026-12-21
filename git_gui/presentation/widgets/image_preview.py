"""Draws an image file of a commit as a picture, before and after."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import NamedTuple

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRect, QSize, Qt
from PySide6.QtGui import QImage, QImageIOHandler, QImageReader, QPainter
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from git_gui.domain.entities import FileVersion, FileVersions
from git_gui.presentation.theme import ColorRole, get_theme_manager
from git_gui.presentation.widgets.diff_block import make_block_notice, make_muted_label

MAX_IMAGE_BYTES = 20 * 1024 * 1024
_MAX_DECODE_SIDE = 1600
_MAX_SHOWN_HEIGHT = 320
_CHECKER = 8

# SVG is left to its text diff: it can name files and network paths outside
# itself, and the commits on screen may come from anyone.
_SUFFIXES = frozenset(
    {".png", ".jpg", ".jpeg", ".jfif", ".gif", ".bmp", ".webp", ".ico", ".tif", ".tiff"}
)
_FORMATS = frozenset({b"png", b"jpeg", b"gif", b"bmp", b"webp", b"ico", b"tiff"})


def is_image_path(path: str) -> bool:
    return PurePosixPath(path).suffix.lower() in _SUFFIXES


class DecodedImage(NamedTuple):
    picture: QImage  # scaled down when the file holds a huge one
    real_size: QSize


def decode_image(data: bytes) -> DecodedImage | None:
    """The picture in *data*, or None when it is not one that can be shown."""
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.ReadOnly)
    # By content, so a PNG saved as .jpg still shows and an SVG named .png is
    # not handed to the SVG renderer.
    detected = bytes(QImageReader.imageFormat(buffer).data())
    if detected not in _FORMATS:
        return None
    reader = QImageReader(buffer, detected)
    if detected == b"ico":
        _go_to_largest_picture(reader)
    reader.setAutoTransform(True)
    size = reader.size()
    if max(size.width(), size.height()) > _MAX_DECODE_SIDE:
        bounds = QSize(_MAX_DECODE_SIDE, _MAX_DECODE_SIDE)
        # A thin strip would otherwise scale to no width at all.
        reader.setScaledSize(size.scaled(bounds, Qt.KeepAspectRatio).expandedTo(QSize(1, 1)))
    if reader.transformation() & QImageIOHandler.Transformation.TransformationRotate90:
        size.transpose()
    image = reader.read()
    if image.isNull():
        return None
    return DecodedImage(image, size if size.isValid() else image.size())


def _go_to_largest_picture(reader: QImageReader) -> None:
    """An .ico holds several sizes, and the first is usually the smallest."""
    areas = []
    for index in range(reader.imageCount()):
        reader.jumpToImage(index)
        areas.append(reader.size().width() * reader.size().height())
    if areas:
        reader.jumpToImage(areas.index(max(areas)))


class ImageCanvas(QWidget):
    """A picture fitted to the width it is given, never enlarged.

    It asks for no width of its own, so a wide picture cannot push the commit
    view sideways, and sets its height to what the fitted picture needs.
    """

    def __init__(self, image: QImage, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._image = image
        self._width_fitted_to: int | None = None
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFixedHeight(min(image.height(), _MAX_SHOWN_HEIGHT))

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
        self._width_fitted_to = self.width()
        self.setFixedHeight(self._fitted_size(_MAX_SHOWN_HEIGHT).height())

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


class ImagePreview(QWidget):
    """The sides of one image file, next to each other."""

    def __init__(self, versions: FileVersions, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(16)
        for title, version in (("Before", versions.old), ("After", versions.new)):
            if version is not None:
                layout.addLayout(_build_side(title, version), 1)


def _build_side(title: str, version: FileVersion) -> QVBoxLayout:
    decoded = decode_image(version.data) if version.data is not None else None
    facts = [title]
    if decoded is not None:
        facts.append(f"{decoded.real_size.width()} × {decoded.real_size.height()}")
    facts.append(_format_size(version.size))

    side = QVBoxLayout()
    side.setSpacing(4)
    side.addWidget(make_muted_label(" · ".join(facts)))
    if decoded is not None:
        canvas = ImageCanvas(decoded.picture)
        canvas.setAccessibleName(f"{title} image")
        side.addWidget(canvas)
    elif version.data is None:
        side.addWidget(make_muted_label("Too large to preview."))
    else:
        side.addWidget(make_muted_label("Can't show this file as an image."))
    side.addStretch()
    return side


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
