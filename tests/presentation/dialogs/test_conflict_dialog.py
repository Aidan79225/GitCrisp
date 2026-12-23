"""The question asked before an operation that is expected to conflict."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton

from git_gui.domain.entities import (
    ConflictForecast,
    ConflictKind,
    ForecastFile,
    ForecastStop,
    Hunk,
    LineKind,
)
from git_gui.presentation.dialogs.conflict_dialog import ConflictDialog
from git_gui.presentation.widgets.conflict_list import ConflictList

_LATER = "Later commits may conflict too, depending on how you resolve this one."


def _file(path: str) -> ForecastFile:
    hunk = Hunk("@@ -1 +1 @@", [(LineKind.ADDED, "clash\n")])
    return ForecastFile(path, ConflictKind.CONTENT, (hunk,))


def _shown(qtbot, action="Rebase", paths=("a.txt",), subject=None) -> ConflictDialog:
    stop = ForecastStop("a1b2c3d4e5f6", subject, 21, 22) if subject else None
    forecast = ConflictForecast(tuple(_file(p) for p in paths), stop)
    dialog = ConflictDialog("Rebase feature onto master", action, forecast)
    qtbot.addWidget(dialog)
    dialog.show()
    # Only an active window moves the default button with the focus.
    dialog.activateWindow()
    qtbot.waitUntil(lambda: QApplication.focusWidget() is not None)
    return dialog


def _texts(dialog: ConflictDialog) -> list[str]:
    return [label.text() for label in dialog.findChildren(QLabel)]


def _button(dialog: ConflictDialog, text: str) -> QPushButton:
    return next(b for b in dialog.findChildren(QPushButton) if b.text() == text)


def _press(qtbot, key) -> None:
    qtbot.keyClick(QApplication.focusWidget(), key)


def test_a_rebase_names_the_commit_it_stops_at(qtbot):
    subject = "<b>clash</b>"
    dialog = _shown(qtbot, subject=subject)

    headline = dialog.findChildren(QLabel)[0]
    assert headline.text() == f'⚠ Expected to stop at commit 21 of 22: a1b2c3d "{subject}"'
    assert headline.textFormat() == Qt.TextFormat.PlainText
    assert _LATER in _texts(dialog)
    assert dialog.windowTitle() == "Rebase feature onto master"


def test_an_unbroken_word_does_not_widen_the_dialog(qtbot):
    dialog = _shown(qtbot, subject="x" * 400)

    assert dialog.width() == 640


@pytest.mark.parametrize(
    ("subject", "shown"),
    [("y" * 200, "y" * 200), ("y" * 201, "y" * 199 + "…")],
)
def test_a_subject_is_cut_after_200_characters(qtbot, subject, shown):
    dialog = _shown(qtbot, subject=subject)

    assert dialog.findChildren(QLabel)[0].text().endswith(f' a1b2c3d "{shown}"')


def test_a_very_long_subject_leaves_room_for_the_list(qtbot):
    dialog = _shown(qtbot, subject="very " * 300)

    assert dialog.height() == 420
    assert dialog.findChild(ConflictList).height() >= 200


def test_a_cherry_pick_has_no_commit_count(qtbot):
    one = _shown(qtbot, "Cherry-pick")
    two = _shown(qtbot, "Cherry-pick", ("a.txt", "b.txt"))

    assert "⚠ Expected to conflict in 1 file" in _texts(one)
    assert "⚠ Expected to conflict in 2 files" in _texts(two)
    assert _LATER not in _texts(one)
    assert _button(one, "Cherry-pick anyway")


def test_enter_cancels(qtbot):
    for key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
        dialog = _shown(qtbot)
        dialog.setResult(QDialog.Accepted)
        qtbot.mouseClick(_button(dialog, "Show"), Qt.LeftButton)

        _press(qtbot, key)

        assert dialog.result() == QDialog.Rejected
        assert not dialog.isVisible()


def test_enter_cancels_with_anyway_focused(qtbot):
    dialog = _shown(qtbot)
    _button(dialog, "Rebase anyway").setFocus()

    _press(qtbot, Qt.Key_Return)

    assert dialog.result() == QDialog.Rejected
    assert not dialog.isVisible()


def test_anyway_accepts(qtbot):
    dialog = _shown(qtbot)

    qtbot.mouseClick(_button(dialog, "Rebase anyway"), Qt.LeftButton)

    assert dialog.result() == QDialog.Accepted
