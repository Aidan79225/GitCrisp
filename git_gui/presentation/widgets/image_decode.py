"""Reads the pictures out of an image file's bytes: a still, pages or frames."""

from __future__ import annotations

from typing import NamedTuple

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt
from PySide6.QtGui import QImage, QImageIOHandler, QImageReader

_MAX_DECODE_SIDE = 1600
# What browsers do with a frame that asks for (next to) no time at all.
_HURRIED_DELAY_MS = 10
_DEFAULT_DELAY_MS = 100

# SVG is not among these: it can name files and network paths outside itself,
# and the commits on screen may come from anyone.
_FORMATS = frozenset({b"png", b"jpeg", b"gif", b"bmp", b"webp", b"ico", b"tiff"})


class DecodedImage(NamedTuple):
    picture: QImage  # scaled down when the file holds a huge one
    real_size: QSize


class Frame(NamedTuple):
    picture: QImage
    delay_ms: int


class _Reader:
    """A QImageReader together with the buffer it reads, which it does not own."""

    def __init__(self, data: bytes) -> None:
        self._buffer = QBuffer()
        self._buffer.setData(QByteArray(data))
        self._buffer.open(QIODevice.ReadOnly)
        # By content, so a PNG saved as .jpg still shows and an SVG named .png
        # is not handed to the SVG renderer.
        detected = bytes(QImageReader.imageFormat(self._buffer).data())
        self.format = detected if detected in _FORMATS else None
        self.qt = QImageReader(self._buffer, detected) if self.format else None

    def __del__(self) -> None:
        # The reader's format handler still uses the buffer while it closes, and
        # Python would free the buffer first, being the older attribute: a crash
        # on Linux and macOS.
        self.qt = None

    def read(self) -> DecodedImage | None:
        """The image the reader stands on, turned upright and no larger than needed."""
        reader = self.qt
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


class ImageFile:
    """The pictures one image file holds."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        probe = _Reader(data)
        self._format = probe.format
        count = probe.qt.imageCount() if probe.qt else 0
        self.is_animated = count > 1 and probe.qt.supportsAnimation()
        self.page_count = count if self._format == b"tiff" and count > 1 else 1

    def read_page(self, index: int = 0) -> DecodedImage | None:
        """The picture on page *index*, or None when it cannot be shown."""
        if self._format is None:
            return None
        reader = _Reader(self._data)
        if self._format == b"ico":
            _go_to_largest_picture(reader.qt)
        elif index:
            reader.qt.jumpToImage(index)
        return reader.read()

    def frames(self) -> FrameSequence:
        return FrameSequence(self._data)


class FrameSequence:
    """The frames of an animation in order, starting over after the last."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._reader = _Reader(data)

    def next_frame(self) -> Frame | None:
        # Animations are read front to back: not every format can jump.
        if not self._reader.qt.canRead():
            self._reader = _Reader(self._data)
        decoded = self._reader.read()
        if decoded is None:
            return None
        delay = self._reader.qt.nextImageDelay()
        if delay <= _HURRIED_DELAY_MS:
            delay = _DEFAULT_DELAY_MS
        return Frame(decoded.picture, delay)


def _go_to_largest_picture(reader: QImageReader) -> None:
    """An .ico holds several sizes, and the first is usually the smallest."""
    areas = []
    for index in range(reader.imageCount()):
        reader.jumpToImage(index)
        areas.append(reader.size().width() * reader.size().height())
    if areas:
        reader.jumpToImage(areas.index(max(areas)))
