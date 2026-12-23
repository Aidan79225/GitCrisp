"""The list of files a conflict forecast expects to clash."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QPushButton

from git_gui.domain.entities import ConflictKind, ForecastFile, Hunk, LineKind
from git_gui.presentation.widgets.conflict_list import ConflictList, conflict_summary


def _hunk(lines: int = 2) -> Hunk:
    return Hunk(f"@@ -1,{lines} +1,{lines} @@", [(LineKind.ADDED, "clash\n")] * lines)


def _content(path: str = "a.txt", lines: int = 2) -> ForecastFile:
    return ForecastFile(path, ConflictKind.CONTENT, (_hunk(lines),))


def _shown(qtbot, *files: ForecastFile) -> ConflictList:
    widget = ConflictList(files)
    qtbot.addWidget(widget)
    widget.resize(500, 300)
    widget.show()
    return widget


def _click(qtbot, button: QPushButton) -> None:
    qtbot.mouseClick(button, Qt.LeftButton)


@pytest.mark.parametrize(
    ("kind", "hunks", "text"),
    [
        (ConflictKind.CONTENT, 1, "1 conflict"),
        (ConflictKind.CONTENT, 2, "2 conflicts"),
        (ConflictKind.DELETED_AND_CHANGED, 0, "deleted on one side, changed on the other"),
        (ConflictKind.BINARY, 0, "binary file changed on both sides"),
        (ConflictKind.SUBMODULE, 0, "submodule changed on both sides"),
        (ConflictKind.OTHER, 0, "cannot be merged automatically"),
    ],
)
def test_the_summary_of_a_file(kind, hunks, text):
    assert conflict_summary(ForecastFile("a.txt", kind, (_hunk(),) * hunks)) == text


def test_lines_are_built_only_when_shown(qtbot):
    widget = _shown(qtbot, *(_content(f"{i}.txt") for i in range(300)))
    assert widget.findChildren(QPlainTextEdit) == []

    _click(qtbot, widget.findChildren(QPushButton)[0])

    assert len(widget.findChildren(QPlainTextEdit)) == 1


def test_show_toggles_and_keeps_what_it_built(qtbot):
    widget = _shown(qtbot, _content(lines=40))
    button = widget.findChild(QPushButton)
    assert (button.text(), button.accessibleName()) == ("Show", "Show conflicts in a.txt")
    closed = widget.widget().sizeHint().height()

    _click(qtbot, button)
    editor = widget.findChild(QPlainTextEdit)
    assert button.text() == "Hide"
    assert editor.isVisible()

    _click(qtbot, button)
    assert button.text() == "Show"
    assert not editor.isVisible()
    qtbot.waitUntil(lambda: widget.widget().sizeHint().height() == closed)

    _click(qtbot, button)
    assert widget.findChildren(QPlainTextEdit) == [editor]
    assert editor.isVisible()


def test_a_file_without_lines_has_no_show_button(qtbot):
    widget = _shown(qtbot, ForecastFile("logo.png", ConflictKind.BINARY))

    assert widget.findChildren(QPushButton) == []


def test_a_path_with_markup_is_shown_as_typed(qtbot):
    path = "<b>x</b>.txt" + "/deeper" * 100
    widget = _shown(qtbot, _content(path))
    label = next(w for w in widget.findChildren(QLabel) if w.text() == path)

    assert label.textFormat() == Qt.PlainText
    qtbot.waitUntil(lambda: "&lt;b&gt;x&lt;/b&gt;" in label.toolTip())


def test_a_long_path_leaves_the_summary_and_button_in_view(qtbot):
    widget = _shown(qtbot, _content("folder/" * 100 + "a.txt"))
    button = widget.findChild(QPushButton)
    summary = next(w for w in widget.findChildren(QLabel) if w.text() == "1 conflict")

    for item in (button, summary):
        qtbot.waitUntil(lambda item=item: item.visibleRegion().boundingRect() == item.rect())
    assert widget.horizontalScrollBar().maximum() == 0


def test_the_wheel_over_a_tall_conflict_scrolls_the_list_to_its_end(qtbot):
    widget = _shown(qtbot, _content(lines=100))
    _click(qtbot, widget.findChild(QPushButton))
    editor = widget.findChild(QPlainTextEdit)
    bar = widget.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > editor.height() - widget.height())

    # Through the window, as a real wheel arrives: sendEvent reaches no parent.
    over_editor = QPointF(editor.viewport().mapTo(widget, QPoint(10, 10)))
    for _ in range(100):
        QTest.wheelEvent(widget.windowHandle(), over_editor, QPoint(0, -120))

    assert bar.value() == bar.maximum()
    assert editor.verticalScrollBar().value() == 0
