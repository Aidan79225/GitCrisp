"""The files a conflict forecast names, each with its clashing lines on demand."""

from __future__ import annotations

import html
from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QScrollArea, QVBoxLayout, QWidget

from git_gui.domain.entities import ConflictKind, ForecastFile
from git_gui.presentation.widgets.diff_block import (
    _ElidedLabel,
    make_diff_formats,
    make_muted_label,
    make_syntax_formats,
)
from git_gui.presentation.widgets.hunk_view import add_hunk_view

_WHY_NO_LINES = {
    ConflictKind.DELETED_AND_CHANGED: "deleted on one side, changed on the other",
    ConflictKind.BINARY: "binary file changed on both sides",
    ConflictKind.SUBMODULE: "submodule changed on both sides",
    ConflictKind.OTHER: "cannot be merged automatically",
}


def conflict_summary(file: ForecastFile) -> str:
    """What is wrong with *file*, in the few words its row has room for."""
    if file.kind is not ConflictKind.CONTENT:
        return _WHY_NO_LINES[file.kind]
    count = len(file.hunks)
    return "1 conflict" if count == 1 else f"{count} conflicts"


class _PathLabel(_ElidedLabel):
    """An elided path whose tooltip, too, shows markup as typed."""

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.toolTip():
            # A tooltip has no plain-text format, so escape it instead.
            self.setToolTip(f"<qt>{html.escape(self.text())}</qt>")


class _FileRow(QWidget):
    """One file's path and summary, and its clashes once Show is pressed."""

    def __init__(self, file: ForecastFile, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._file = file
        self._lines: QWidget | None = None

        path = _PathLabel(file.path, Qt.ElideMiddle)
        path.setTextFormat(Qt.PlainText)
        summary = make_muted_label(conflict_summary(file))
        # Wrapped, it would give its width to a long path and stack its words.
        summary.setWordWrap(False)

        header = QHBoxLayout()
        header.setSpacing(8)
        header.addWidget(path, 1)
        header.addWidget(summary)
        if file.kind is ConflictKind.CONTENT:
            self._button = QPushButton("Show")
            self._button.setAccessibleName(f"Show conflicts in {file.path}")
            self._button.clicked.connect(self._toggle)
            header.addWidget(self._button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(header)

    def _toggle(self) -> None:
        showing = self._lines is None or self._lines.isHidden()
        if self._lines is None:
            self._lines = self._build_lines()
            self.layout().addWidget(self._lines)
        self._lines.setVisible(showing)
        self._button.setText("Hide" if showing else "Show")

    def _build_lines(self) -> QWidget:
        lines = QWidget()
        layout = QVBoxLayout(lines)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        # Made now rather than with the row, so they follow the current theme.
        formats, syntax_formats = make_diff_formats(), make_syntax_formats()
        for hunk in self._file.hunks:
            add_hunk_view(
                layout, hunk, formats, syntax_formats=syntax_formats, filename=self._file.path
            )
        return lines


class ConflictList(QScrollArea):
    """A scrolling list of the files expected to conflict."""

    def __init__(self, files: Sequence[ForecastFile], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        rows = QWidget()
        layout = QVBoxLayout(rows)
        layout.setSpacing(8)
        for file in files:
            layout.addWidget(_FileRow(file))
        layout.addStretch()
        self.setWidget(rows)
