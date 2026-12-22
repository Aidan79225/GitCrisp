"""An image file in a commit is shown as a picture, before and after."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage

from git_gui.presentation.widgets.image_decode import ImageFile


def _image_bytes(width: int, height: int, fmt: str = "PNG") -> bytes:
    image = QImage(width, height, QImage.Format_ARGB32)
    image.fill(QColor("red"))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    assert image.save(buffer, fmt)
    return bytes(data.data())


def _decode(data: bytes):
    return ImageFile(data).read_page()


@pytest.mark.parametrize("shape", [(5000, 1), (1, 5000)])
def test_a_very_thin_picture_still_decodes(qtbot, shape):
    """Scaling it down must not take its short side to nothing."""
    decoded = _decode(_image_bytes(*shape))

    assert decoded is not None
    assert (decoded.real_size.width(), decoded.real_size.height()) == shape


def test_a_huge_image_is_decoded_smaller_and_reports_its_real_size(qtbot):
    image, size = _decode(_image_bytes(4000, 100))

    assert (size.width(), size.height()) == (4000, 100)
    assert image.width() == 1600


def test_an_icon_shows_its_largest_picture():
    """An .ico lists several sizes and the first is usually the smallest."""
    small, large = _image_bytes(16, 16), _image_bytes(48, 48)
    header = (0).to_bytes(2, "little") + (1).to_bytes(2, "little") + (2).to_bytes(2, "little")
    offset = 6 + 16 * 2
    entries = b""
    for side, data in ((16, small), (48, large)):
        entries += bytes([side, side, 0, 0]) + (1).to_bytes(2, "little")
        entries += (32).to_bytes(2, "little") + len(data).to_bytes(4, "little")
        entries += offset.to_bytes(4, "little")
        offset += len(data)

    image, size = _decode(header + entries + small + large)

    assert (image.width(), size.width()) == (48, 48)
