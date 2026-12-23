from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout, QWidget

from git_gui.domain.entities import ConflictForecast
from git_gui.presentation.widgets.conflict_list import ConflictList
from git_gui.presentation.widgets.diff_block import make_muted_label

# A longer subject wraps to so many lines that the list has no room left.
_SUBJECT_LIMIT = 200


def _headline(forecast: ConflictForecast) -> str:
    stop = forecast.stop
    if stop is None:
        count = len(forecast.files)
        return f"⚠ Expected to conflict in {count} file{'s' if count != 1 else ''}"
    subject = stop.subject
    if len(subject) > _SUBJECT_LIMIT:
        subject = subject[: _SUBJECT_LIMIT - 1] + "…"
    return (
        f'⚠ Expected to stop at commit {stop.position} of {stop.total}: {stop.oid[:7]} "{subject}"'
    )


class ConflictDialog(QDialog):
    """Ask whether to start an operation that is expected to conflict."""

    def __init__(
        self,
        title: str,
        action: str,
        forecast: ConflictForecast,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)

        layout = QVBoxLayout(self)
        headline = QLabel(_headline(forecast))
        headline.setTextFormat(Qt.TextFormat.PlainText)
        headline.setWordWrap(True)
        # A subject with one very long word would otherwise widen the dialog.
        headline.setMinimumWidth(1)
        layout.addWidget(headline)
        layout.addWidget(ConflictList(forecast.files), 1)
        if forecast.stop is not None:
            layout.addWidget(
                make_muted_label(
                    "Later commits may conflict too, depending on how you resolve this one."
                )
            )

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        anyway = buttons.addButton(f"{action} anyway", QDialogButtonBox.AcceptRole)
        # Focus must not turn Enter into going ahead.
        anyway.setAutoDefault(False)
        cancel = buttons.button(QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        cancel.setDefault(True)
        cancel.setFocus()

        self.resize(640, 420)
