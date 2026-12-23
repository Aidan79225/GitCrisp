"""The list of files a conflict forecast expects to clash."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QLabel, QPlainTextEdit, QPushButton, QScrollArea

from git_gui.domain.entities import ConflictKind, ForecastFile, Hunk, LineKind
from git_gui.presentation.theme import ColorRole, get_theme_manager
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
        (
            ConflictKind.DELETED_AND_CHANGED,
            0,
            "deleted or renamed on one side, changed on the other",
        ),
        (ConflictKind.BINARY, 0, "binary file changed on both sides"),
        (ConflictKind.SUBMODULE, 0, "submodule changed on both sides"),
        (ConflictKind.OTHER, 0, "cannot be merged automatically"),
    ],
)
def test_the_summary_of_a_file(kind, hunks, text):
    assert conflict_summary(ForecastFile("a.txt", kind, (_hunk(),) * hunks)) == text


def test_lines_are_built_only_when_shown(qtbot):
    widget = _shown(qtbot, *(_content(f"{i}.txt") for i in range(300)))
    assert len(widget.findChildren(QPushButton)) == 200
    assert widget.findChildren(QPlainTextEdit) == []

    _click(qtbot, widget.findChildren(QPushButton)[0])

    assert len(widget.findChildren(QPlainTextEdit)) == 1


def test_show_toggles_and_keeps_what_it_built(qtbot):
    widget = _shown(qtbot, _content(lines=40))
    button = widget.findChild(QPushButton)
    assert (button.text(), button.accessibleName()) == ("Show", "Show conflicts in a.txt")
    rows = widget.findChild(QScrollArea).widget()
    closed = rows.sizeHint().height()

    _click(qtbot, button)
    editor = widget.findChild(QPlainTextEdit)
    assert (button.text(), button.accessibleName()) == ("Hide", "Hide conflicts in a.txt")
    assert editor.isVisible()

    _click(qtbot, button)
    assert (button.text(), button.accessibleName()) == ("Show", "Show conflicts in a.txt")
    assert not editor.isVisible()
    qtbot.waitUntil(lambda: rows.sizeHint().height() == closed)

    _click(qtbot, button)
    assert widget.findChildren(QPlainTextEdit) == [editor]
    assert editor.isVisible()


def test_a_file_without_lines_has_no_show_button(qtbot):
    widget = _shown(qtbot, ForecastFile("logo.png", ConflictKind.BINARY))

    assert widget.findChildren(QPushButton) == []


def test_a_path_with_markup_is_shown_as_typed(qtbot):
    path = "<b>x</b>.txt" + "/deeper" * 30
    widget = _shown(qtbot, _content(path))
    label = next(w for w in widget.findChildren(QLabel) if w.text() == path)

    assert label.textFormat() == Qt.PlainText
    qtbot.waitUntil(lambda: "&lt;b&gt;x&lt;/b&gt;" in label.toolTip())

    widget.resize(4000, 300)

    qtbot.waitUntil(lambda: label.toolTip() == "")


def test_a_long_path_leaves_the_summary_and_button_in_view(qtbot):
    widget = _shown(qtbot, _content("folder/" * 100 + "a.txt"))
    button = widget.findChild(QPushButton)
    summary = next(w for w in widget.findChildren(QLabel) if w.text() == "1 conflict")

    for item in (button, summary):
        qtbot.waitUntil(lambda item=item: item.visibleRegion().boundingRect() == item.rect())
    assert widget.findChild(QScrollArea).horizontalScrollBar().maximum() == 0


def test_the_wheel_over_a_tall_conflict_scrolls_the_list_to_its_end(qtbot):
    widget = _shown(qtbot, _content(lines=100))
    _click(qtbot, widget.findChild(QPushButton))
    editor = widget.findChild(QPlainTextEdit)
    bar = widget.findChild(QScrollArea).verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > editor.height() - widget.height())

    # Through the window, as a real wheel arrives: sendEvent reaches no parent.
    over_editor = QPointF(editor.viewport().mapTo(widget, QPoint(10, 10)))
    for _ in range(100):
        QTest.wheelEvent(widget.windowHandle(), over_editor, QPoint(0, -120))

    assert bar.value() == bar.maximum()
    assert editor.verticalScrollBar().value() == 0


@pytest.mark.parametrize(
    ("count", "notice"), [(201, "+ 1 more file not shown"), (300, "+ 100 more files not shown")]
)
def test_files_past_the_cap_are_counted_in_a_last_line(qtbot, count, notice):
    widget = _shown(qtbot, *(_content(f"{i}.txt") for i in range(count)))

    assert notice in [label.text() for label in widget.findChildren(QLabel)]


def test_a_narrow_list_leaves_some_of_the_path(qtbot):
    widget = _shown(qtbot, ForecastFile("folder/" * 20, ConflictKind.DELETED_AND_CHANGED))
    widget.resize(200, 300)
    label = next(w for w in widget.findChildren(QLabel) if w.text().startswith("folder/"))

    qtbot.waitUntil(lambda: widget.width() == 200)
    assert label.width() >= 80


def test_the_show_button_is_not_a_dialogs_enter_key(qtbot):
    dialog = QDialog()
    qtbot.addWidget(dialog)
    widget = ConflictList([_content()], dialog)

    assert not widget.findChild(QPushButton).autoDefault()


def test_a_line_wider_than_the_list_gets_a_scrollbar(qtbot):
    hunk = Hunk("@@ -1 +1 @@", [(LineKind.ADDED, "wide " * 100 + "\n")])
    widget = _shown(qtbot, ForecastFile("a.txt", ConflictKind.CONTENT, (hunk,)))
    assert not widget._hscroll.isVisible()

    _click(qtbot, widget.findChild(QPushButton))
    qtbot.waitUntil(widget._hscroll.isVisible)
    widget._hscroll.setValue(widget._hscroll.maximum())

    editor = widget.findChild(QPlainTextEdit)
    assert editor.horizontalScrollBar().value() == widget._hscroll.maximum() > 0

    widget.resize(8000, 300)
    qtbot.waitUntil(lambda: not widget._hscroll.isVisible())


def test_a_file_opened_after_scrolling_lines_up_with_the_bar(qtbot):
    hunk = Hunk("@@ -1 +1 @@", [(LineKind.ADDED, "wide " * 100 + "\\n")])
    widget = _shown(
        qtbot, *(ForecastFile(name, ConflictKind.CONTENT, (hunk,)) for name in ("a", "b"))
    )
    first, second = widget.findChildren(QPushButton)
    _click(qtbot, first)
    qtbot.waitUntil(widget._hscroll.isVisible)
    widget._hscroll.setValue(200)

    _click(qtbot, second)

    qtbot.waitUntil(
        lambda: (
            [e.horizontalScrollBar().value() for e in widget.findChildren(QPlainTextEdit)]
            == [200, 200]
        )
    )


def test_an_open_hunk_is_redrawn_in_a_new_theme(qtbot):
    widget = _shown(qtbot, _content())
    _click(qtbot, widget.findChild(QPushButton))
    editor = widget.findChild(QPlainTextEdit)
    manager = get_theme_manager()

    def drawn_in_the_current_theme() -> bool:
        added = manager.current.colors.as_qcolor(ColorRole.DIFF_ADDED_OVERLAY)
        return editor.document().firstBlock().blockFormat().background().color() == added

    before = manager.mode
    try:
        for mode in ("light", "dark"):
            manager.set_mode(mode)
            assert drawn_in_the_current_theme()
    finally:
        manager.set_mode(before)
