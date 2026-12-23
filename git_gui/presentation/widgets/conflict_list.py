"""The files a conflict forecast names, each with its clashing lines on demand."""

from __future__ import annotations

import html
from collections.abc import Callable, Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QScrollBar,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from git_gui.domain.entities import ConflictKind, ForecastFile
from git_gui.presentation.widgets.diff_block import (
    MAX_AGGREGATE_FILE_BLOCKS,
    _ElidedLabel,
    make_diff_formats,
    make_muted_label,
    make_syntax_formats,
)
from git_gui.presentation.widgets.hunk_view import add_hunk_view
from git_gui.presentation.widgets.shared_hscroll import SharedHScroll

_WHY_NO_LINES = {
    ConflictKind.DELETED_AND_CHANGED: "deleted or renamed on one side, changed on the other",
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

    def __init__(self, file: ForecastFile, on_toggled: Callable[[], None]) -> None:
        super().__init__()
        self._file = file
        self._on_toggled = on_toggled
        self._lines: QWidget | None = None

        path = _PathLabel(file.path, Qt.ElideMiddle)
        path.setTextFormat(Qt.PlainText)
        # The label would give up all of its width to the summary.
        path.setMinimumWidth(80)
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
            # Enter in a dialog is for its own buttons.
            self._button.setAutoDefault(False)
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
        verb = "Hide" if showing else "Show"
        self._button.setText(verb)
        self._button.setAccessibleName(f"{verb} conflicts in {self._file.path}")
        self._on_toggled()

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


class ConflictList(QWidget):
    """A scrolling list of the files expected to conflict."""

    def __init__(self, files: Sequence[ForecastFile], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        rows = QWidget()
        self._hscroll = QScrollBar()
        self._hscroll_sync = SharedHScroll(self._hscroll, rows, self)

        rows_layout = QVBoxLayout(rows)
        rows_layout.setSpacing(8)
        for file in files[:MAX_AGGREGATE_FILE_BLOCKS]:
            rows_layout.addWidget(_FileRow(file, self._hscroll_sync.refresh_later))
        hidden = len(files) - MAX_AGGREGATE_FILE_BLOCKS
        if hidden > 0:
            rows_layout.addWidget(
                make_muted_label(f"+ {hidden} more file{'s' if hidden != 1 else ''} not shown")
            )
        rows_layout.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(rows)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)
        layout.addWidget(self._hscroll)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # Later: the hunk editors have not taken their new widths yet.
        self._hscroll_sync.refresh_later()
