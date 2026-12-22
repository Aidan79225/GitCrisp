"""An animated picture plays, and a file of several pages can be leafed through."""

from __future__ import annotations

import struct

import pytest
from PySide6.QtWidgets import QLabel, QToolButton

from git_gui.domain.entities import FileVersion, FileVersions
from git_gui.presentation.widgets.image_decode import ImageFile
from git_gui.presentation.widgets.image_preview import ImageCanvas, _Player, make_image_preview
from tests.presentation.widgets.image_bytes import gif_bytes, tiff_bytes, webp_bytes

_RED, _BLUE = "#ff0000", "#0000ff"


def _preview(qtbot, data: bytes):
    preview = make_image_preview(FileVersions(None, FileVersion(len(data), data)))
    qtbot.addWidget(preview)
    preview.resize(600, 400)
    return preview


def _color(canvas: ImageCanvas) -> str:
    return canvas.picture().pixelColor(0, 0).name()


def test_an_animated_gif_plays_and_starts_over(qtbot):
    preview = _preview(qtbot, gif_bytes([0, 1]))
    canvas = preview.findChild(ImageCanvas)
    seen = [_color(canvas)]
    preview.show()

    def changed_twice():
        if _color(canvas) != seen[-1]:
            seen.append(_color(canvas))
        assert len(seen) >= 3

    qtbot.waitUntil(changed_twice)
    assert seen[:3] == [_RED, _BLUE, _RED]


def test_an_animation_stops_while_it_is_hidden(qtbot):
    preview = _preview(qtbot, gif_bytes([0, 1]))
    canvas = preview.findChild(ImageCanvas)
    preview.show()
    preview.hide()
    shown = _color(canvas)

    qtbot.wait(300)

    assert _color(canvas) == shown


def test_an_animated_webp_plays(qtbot):
    preview = _preview(qtbot, webp_bytes([_RED, _BLUE]))
    canvas = preview.findChild(ImageCanvas)
    preview.show()

    qtbot.waitUntil(lambda: _color(canvas) == _BLUE)


@pytest.mark.parametrize(("asked", "played"), [(0, 100), (10, 100), (11, 11), (40, 40)])
def test_a_frame_that_asks_for_no_time_is_not_played_flat_out(asked, played):
    """WebP, unlike GIF, reaches us with whatever delay the file says."""
    frames = ImageFile(webp_bytes([_RED, _BLUE], delay_ms=asked)).frames()

    assert frames.next_frame().delay_ms == played


def test_a_one_frame_gif_has_no_controls(qtbot):
    preview = _preview(qtbot, gif_bytes([1]))

    assert not preview.findChildren(QToolButton)
    assert _color(preview.findChild(ImageCanvas)) == _BLUE


def test_a_multi_page_tiff_can_be_leafed_through(qtbot):
    preview = _preview(qtbot, tiff_bytes([(40, 20), (80, 60)]))
    preview.show()
    canvas = preview.findChild(ImageCanvas)
    previous, following = preview.findChildren(QToolButton)

    def texts():
        return [label.text() for label in preview.findChildren(QLabel)]

    assert "Page 1 of 2" in texts()
    assert any("40 × 20" in text for text in texts())
    assert not previous.isEnabled()

    following.click()

    assert "Page 2 of 2" in texts()
    assert any("80 × 60" in text for text in texts())
    assert canvas.picture().width() == 80
    qtbot.waitUntil(lambda: canvas.height() == 60)
    assert not following.isEnabled()

    previous.click()

    assert "Page 1 of 2" in texts()
    qtbot.waitUntil(lambda: canvas.height() == 20)


def test_the_page_buttons_have_spoken_names(qtbot):
    preview = _preview(qtbot, tiff_bytes([(4, 4), (4, 4)]))

    names = [button.accessibleName() for button in preview.findChildren(QToolButton)]

    assert names == ["Previous page", "Next page"]


def test_a_page_that_cannot_be_read_says_so(qtbot):
    data = bytearray(tiff_bytes([(40, 20), (80, 60)]))
    strip_offset_tag = struct.pack("<HHI", 273, 4, 1)
    second = data.index(strip_offset_tag, data.index(strip_offset_tag) + 1)
    struct.pack_into("<I", data, second + 8, 0x7FFFFFFF)  # page two points past the end
    preview = _preview(qtbot, bytes(data))
    preview.show()
    previous, following = preview.findChildren(QToolButton)

    following.click()

    texts = [label.text() for label in preview.findChildren(QLabel) if not label.isHidden()]
    assert "Can't show this page." in texts
    assert preview.findChild(ImageCanvas).isHidden()

    previous.click()

    assert not preview.findChild(ImageCanvas).isHidden()


def test_an_animation_given_a_canvas_already_on_screen_plays(qtbot):
    frames = ImageFile(gif_bytes([0, 1])).frames()
    first = frames.next_frame()
    canvas = ImageCanvas(first.picture)
    qtbot.addWidget(canvas)
    canvas.show()

    _Player(frames, first.delay_ms, canvas)

    qtbot.waitUntil(lambda: _color(canvas) == _BLUE)
