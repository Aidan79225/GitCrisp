"""An image file in a commit is shown as a picture, before and after."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QLabel, QWidget

from git_gui.domain.entities import FileVersion, FileVersions
from git_gui.presentation.widgets.image_decode import ImageFile
from git_gui.presentation.widgets.image_preview import (
    MAX_IMAGE_BYTES,
    ImageCanvas,
    is_image_path,
    make_image_preview,
)

_SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"/>'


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


def _version(data: bytes) -> FileVersion:
    return FileVersion(size=len(data), data=data)


def _texts(widget: QWidget) -> list[str]:
    return [label.text() for label in widget.findChildren(QLabel)]


@pytest.mark.parametrize("path", ["a.png", "dir/b.JPG", "c.jpeg", "d.gif", "e.webp", "f.ico"])
def test_image_files_are_known_by_their_suffix(path):
    assert is_image_path(path)


@pytest.mark.parametrize("path", ["a.py", "png", "dir.png/readme", "logo.svg"])
def test_other_files_are_not_images(path):
    assert not is_image_path(path)


def test_a_modified_image_shows_both_sides_with_their_dimensions(qtbot):
    preview = make_image_preview(
        FileVersions(_version(_image_bytes(8, 4)), _version(_image_bytes(16, 6)))
    )
    qtbot.addWidget(preview)

    assert len(preview.findChildren(ImageCanvas)) == 2
    before, after = _texts(preview)
    assert before.startswith("Before · 8 × 4 · ")
    assert after.startswith("After · 16 × 6 · ")


@pytest.mark.parametrize("side", ["old", "new"])
def test_an_added_or_deleted_image_shows_the_one_side_it_has(qtbot, side):
    sides = {"old": None, "new": None, side: _version(_image_bytes(8, 4))}
    preview = make_image_preview(FileVersions(**sides))
    qtbot.addWidget(preview)

    assert len(preview.findChildren(ImageCanvas)) == 1
    assert _texts(preview)[0].startswith("Before" if side == "old" else "After")


def test_a_file_with_neither_side_has_no_preview():
    assert make_image_preview(FileVersions(None, None)) is None


def test_an_image_too_large_to_read_says_so(qtbot):
    preview = make_image_preview(
        FileVersions(None, FileVersion(size=MAX_IMAGE_BYTES + 1, data=None))
    )
    qtbot.addWidget(preview)

    assert not preview.findChildren(ImageCanvas)
    assert "Too large to preview." in _texts(preview)


@pytest.mark.parametrize("data", [b"not a picture", b"", _SVG])
def test_bytes_that_cannot_be_shown_say_so(qtbot, data):
    """SVG under a raster name is refused: it can point at files outside itself."""
    preview = make_image_preview(FileVersions(None, _version(data)))
    qtbot.addWidget(preview)

    assert not preview.findChildren(ImageCanvas)
    assert "Can't show this file as an image." in _texts(preview)


def test_the_picture_has_an_accessible_name(qtbot):
    preview = make_image_preview(FileVersions(None, _version(_image_bytes(8, 4))))
    qtbot.addWidget(preview)

    assert preview.findChild(ImageCanvas).accessibleName() == "After image"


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


@pytest.mark.parametrize(
    ("image", "width", "height"),
    [
        ((100, 50), 400, 50),  # never enlarged
        ((800, 400), 400, 200),  # fits the width
        ((400, 800), 600, 320),  # capped in height
    ],
)
def test_the_canvas_is_as_tall_as_the_picture_it_draws(qtbot, image, width, height):
    canvas = ImageCanvas(_decode(_image_bytes(*image))[0])
    qtbot.addWidget(canvas)
    canvas.resize(width, canvas.height())
    canvas.show()
    qtbot.waitUntil(lambda: canvas.height() == height)


def test_the_canvas_does_not_demand_the_width_of_its_picture(qtbot):
    canvas = ImageCanvas(_decode(_image_bytes(900, 90))[0])
    qtbot.addWidget(canvas)

    assert canvas.minimumSizeHint().width() < 100
