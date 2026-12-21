"""An image file in a commit is shown as a picture, before and after."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QLabel, QWidget

from git_gui.domain.entities import Commit, FileStatus, FileVersion, FileVersions
from git_gui.presentation.widgets.diff import DiffWidget
from git_gui.presentation.widgets.image_decode import ImageFile
from git_gui.presentation.widgets.image_preview import (
    MAX_IMAGE_BYTES,
    ImageCanvas,
    ImagePreview,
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


# ── in the commit view ────────────────────────────────────────────────


def _queries(path: str):
    queries = MagicMock()
    queries.get_commit_detail.execute.return_value = Commit(
        oid="abc123",
        message="Add a picture\n",
        author="Test Author",
        timestamp=datetime(2025, 1, 1),
        parents=[],
    )
    queries.get_branches.execute.return_value = []
    queries.get_commit_files.execute.return_value = [
        FileStatus(path=path, status="staged", delta="added")
    ]
    queries.list_submodules.execute.return_value = []
    queries.get_commit_diff_map.execute.return_value = {path: []}
    queries.get_file_diff.execute.return_value = []
    queries.get_file_versions.execute.return_value = FileVersions(
        None, _version(_image_bytes(8, 4))
    )
    return queries


def _commit_view(qtbot, queries) -> DiffWidget:
    widget = DiffWidget(queries, MagicMock())
    qtbot.addWidget(widget)
    widget.resize(600, 800)
    widget.show()
    widget.load_commit("abc123")
    return widget


def test_the_commit_view_shows_an_image_file_as_a_picture(qtbot):
    queries = _queries("logo.png")
    widget = _commit_view(qtbot, queries)

    qtbot.waitUntil(lambda: bool(widget.findChildren(ImagePreview)))
    queries.get_file_versions.execute.assert_called_with("abc123", "logo.png", MAX_IMAGE_BYTES)


def test_selecting_an_image_in_the_file_list_shows_its_picture(qtbot):
    queries = _queries("logo.png")
    with patch("threading.Thread"):
        widget = _commit_view(qtbot, queries)

    widget._render_single_file("logo.png", [])

    assert widget._diff_container.findChildren(ImagePreview)


def test_other_files_are_not_read_for_a_preview(qtbot):
    queries = _queries("main.py")
    widget = _commit_view(qtbot, queries)

    widget._render_single_file("main.py", [])

    queries.get_file_versions.execute.assert_not_called()
    assert not widget.findChildren(ImagePreview)


def test_an_image_that_cannot_be_read_says_so(qtbot):
    queries = _queries("logo.png")
    queries.get_file_versions.execute.side_effect = KeyError("missing blob")
    with patch("threading.Thread"):
        widget = _commit_view(qtbot, queries)

    widget._render_single_file("logo.png", [])

    assert "Image could not be loaded." in _texts(widget._diff_container)


def test_collapsing_the_file_hides_its_picture(qtbot):
    from git_gui.presentation.widgets._collapse_toggle import _CollapseToggle

    queries = _queries("logo.png")
    with patch("threading.Thread"):
        widget = _commit_view(qtbot, queries)
    widget._render_single_file("logo.png", [])

    block = widget._diff_layout.itemAt(0).widget()  # older blocks await deletion
    qtbot.mouseClick(block.findChild(_CollapseToggle), Qt.LeftButton)

    assert block.findChild(ImagePreview).isHidden()


@pytest.mark.parametrize("height", [580, 582, 584])
def test_the_picture_settles_where_it_decides_whether_the_view_scrolls(qtbot, height):
    """A taller picture brings the scrollbar, which narrows and so shortens it."""
    queries = _queries("shot.png")
    queries.get_file_versions.execute.return_value = FileVersions(
        None, _version(_image_bytes(1600, 900))
    )
    with patch("threading.Thread"):
        widget = _commit_view(qtbot, queries)
    widget.resize(520, height)
    widget._render_single_file("shot.png", [])
    canvas = widget._diff_container.findChild(ImageCanvas)

    qtbot.wait(200)
    seen = set()
    for _ in range(50):
        qtbot.wait(2)
        seen.add(canvas.height())

    assert len(seen) == 1


def test_the_format_is_taken_from_the_content_not_the_name(qtbot):
    queries = _queries("photo.jpg")  # and the bytes are a PNG
    with patch("threading.Thread"):
        widget = _commit_view(qtbot, queries)

    widget._render_single_file("photo.jpg", [])

    assert widget._diff_container.findChildren(ImageCanvas)
