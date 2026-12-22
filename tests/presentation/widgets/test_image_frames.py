"""An animated picture plays, and a file of several pages can be leafed through."""

from __future__ import annotations

import pytest

from git_gui.presentation.widgets.image_decode import ImageFile
from tests.presentation.widgets.image_bytes import webp_bytes

_RED, _BLUE = "#ff0000", "#0000ff"


@pytest.mark.parametrize(("asked", "played"), [(0, 100), (10, 100), (11, 11), (40, 40)])
def test_a_frame_that_asks_for_no_time_is_not_played_flat_out(asked, played):
    """WebP, unlike GIF, reaches us with whatever delay the file says."""
    frames = ImageFile(webp_bytes([_RED, _BLUE], delay_ms=asked)).frames()

    assert frames.next_frame().delay_ms == played
