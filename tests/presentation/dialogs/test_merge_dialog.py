from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QPushButton

from git_gui.domain.entities import (
    ConflictForecast,
    ConflictKind,
    ForecastFile,
    Hunk,
    MergeStrategy,
)
from git_gui.presentation.dialogs.merge_dialog import MergeDialog
from git_gui.presentation.widgets.conflict_list import ConflictList


def test_default_strategy_is_no_ff(qtbot):
    dlg = MergeDialog("feature", "main", can_ff=True, default_message="Merge branch 'feature'")
    qtbot.addWidget(dlg)
    assert dlg._radio_no_ff.isChecked()


def test_ff_possible_all_radios_enabled(qtbot):
    dlg = MergeDialog("feature", "main", can_ff=True, default_message="msg")
    qtbot.addWidget(dlg)
    assert dlg._radio_no_ff.isEnabled()
    assert dlg._radio_ff_only.isEnabled()
    assert dlg._radio_allow_ff.isEnabled()


def test_ff_not_possible_ff_only_disabled(qtbot):
    dlg = MergeDialog("feature", "main", can_ff=False, default_message="msg")
    qtbot.addWidget(dlg)
    assert dlg._radio_ff_only.isEnabled() is False
    assert "Cannot fast-forward" in dlg._radio_ff_only.toolTip()


def test_no_ff_message_editor_enabled(qtbot):
    dlg = MergeDialog("feature", "main", can_ff=True, default_message="msg")
    qtbot.addWidget(dlg)
    dlg._radio_no_ff.setChecked(True)
    assert dlg._message_edit.isEnabled() is True


def test_ff_only_message_editor_disabled(qtbot):
    dlg = MergeDialog("feature", "main", can_ff=True, default_message="msg")
    qtbot.addWidget(dlg)
    dlg._radio_ff_only.setChecked(True)
    assert dlg._message_edit.isEnabled() is False


def test_allow_ff_can_ff_message_editor_disabled(qtbot):
    dlg = MergeDialog("feature", "main", can_ff=True, default_message="msg")
    qtbot.addWidget(dlg)
    dlg._radio_allow_ff.setChecked(True)
    assert dlg._message_edit.isEnabled() is False


def test_allow_ff_cannot_ff_message_editor_enabled(qtbot):
    dlg = MergeDialog("feature", "main", can_ff=False, default_message="msg")
    qtbot.addWidget(dlg)
    dlg._radio_allow_ff.setChecked(True)
    assert dlg._message_edit.isEnabled() is True


def test_analysis_label_can_ff(qtbot):
    dlg = MergeDialog("feature", "main", can_ff=True, default_message="msg")
    qtbot.addWidget(dlg)
    assert "fast-forwarded" in dlg._analysis_label.text()


def test_analysis_label_cannot_ff(qtbot):
    dlg = MergeDialog("feature", "main", can_ff=False, default_message="msg")
    qtbot.addWidget(dlg)
    assert "requires a merge commit" in dlg._analysis_label.text()


def test_result_value_no_ff(qtbot):
    dlg = MergeDialog("feature", "main", can_ff=True, default_message="Merge branch 'feature'")
    qtbot.addWidget(dlg)
    dlg._radio_no_ff.setChecked(True)
    dlg._message_edit.setPlainText("Custom message")
    result = dlg.result_value()
    assert result.strategy == MergeStrategy.NO_FF
    assert result.message == "Custom message"


def test_result_value_ff_only(qtbot):
    dlg = MergeDialog("feature", "main", can_ff=True, default_message="msg")
    qtbot.addWidget(dlg)
    dlg._radio_ff_only.setChecked(True)
    result = dlg.result_value()
    assert result.strategy == MergeStrategy.FF_ONLY
    assert result.message is None


def test_result_value_allow_ff_can_ff(qtbot):
    dlg = MergeDialog("feature", "main", can_ff=True, default_message="msg")
    qtbot.addWidget(dlg)
    dlg._radio_allow_ff.setChecked(True)
    result = dlg.result_value()
    assert result.strategy == MergeStrategy.ALLOW_FF
    assert result.message is None


def test_result_value_allow_ff_cannot_ff(qtbot):
    dlg = MergeDialog("feature", "main", can_ff=False, default_message="msg")
    qtbot.addWidget(dlg)
    dlg._radio_allow_ff.setChecked(True)
    dlg._message_edit.setPlainText("Merge msg")
    result = dlg.result_value()
    assert result.strategy == MergeStrategy.ALLOW_FF
    assert result.message == "Merge msg"


def _forecast(*paths: str) -> ConflictForecast:
    return ConflictForecast(tuple(ForecastFile(p, ConflictKind.BINARY) for p in paths))


def _checking_dialog(qtbot) -> MergeDialog:
    dlg = MergeDialog("feature", "main", can_ff=False, default_message="msg")
    qtbot.addWidget(dlg)
    dlg.show_checking()
    dlg.show()
    return dlg


def _merge_button(dlg: MergeDialog):
    return dlg._buttons.button(QDialogButtonBox.Ok)


@pytest.mark.parametrize(
    ("files", "line"),
    [(["a"], "⚠ 1 file will conflict"), (["a", "b"], "⚠ 2 files will conflict")],
)
def test_a_conflict_changes_the_merge_button(qtbot, files, line):
    dlg = _checking_dialog(qtbot)
    assert dlg._forecast_label.text() == "Checking for conflicts…"
    height = dlg.height()
    dlg.show_forecast(_forecast(*files))
    assert dlg._forecast_label.text() == line
    assert _merge_button(dlg).text() == "Merge anyway"
    qtbot.waitUntil(dlg.findChild(ConflictList).isVisible)
    screen = dlg.screen().availableGeometry()
    assert height < dlg.height() <= screen.height()
    assert dlg.width() <= screen.width()


@pytest.mark.parametrize(
    ("forecast", "line"),
    [(None, "Could not check for conflicts"), (ConflictForecast(), "No conflicts expected")],
)
def test_a_failed_check_leaves_the_merge_button(qtbot, forecast, line):
    dlg = _checking_dialog(qtbot)
    size = dlg.size()
    dlg.show_forecast(forecast)
    assert dlg._forecast_label.text() == line
    assert _merge_button(dlg).text() == "Merge"
    assert dlg.size() == size


@pytest.mark.parametrize(
    ("forecast", "code"),
    [(ConflictForecast(), QDialog.Accepted), (_forecast("a"), QDialog.Rejected)],
    ids=["clean", "conflict"],
)
def test_return_merges_only_when_no_conflict_is_listed(qtbot, forecast, code):
    dlg = _checking_dialog(qtbot)
    dlg.show_forecast(forecast)
    results = []
    dlg.finished.connect(results.append)
    qtbot.keyClick(dlg._radio_no_ff, Qt.Key_Return)
    assert results == [code]


def test_tab_goes_from_the_listed_conflicts_to_the_strategies(qtbot):
    hunk = Hunk("@@ -1 +1 @@", [("+", "x")])
    dlg = _checking_dialog(qtbot)
    dlg.show_forecast(ConflictForecast((ForecastFile("a", ConflictKind.CONTENT, (hunk,)),)))
    show = dlg.findChild(ConflictList).findChild(QPushButton)
    qtbot.waitUntil(show.isVisible)
    show.setFocus()
    qtbot.keyClick(show, Qt.Key_Tab)
    assert dlg.focusWidget() is dlg._radio_no_ff
