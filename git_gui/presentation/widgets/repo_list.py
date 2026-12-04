from __future__ import annotations

from collections.abc import Callable
from enum import Enum
from pathlib import Path

import pygit2
from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from git_gui.domain.entities import Worktree
from git_gui.domain.ports import IRepoStore
from git_gui.presentation.paths import same_path_text
from git_gui.presentation.theme import ColorRole, connect_widget, get_theme_manager
from git_gui.presentation.widgets.highlighting_tree import HighlightingTreeView


def _display_path(path: str) -> str:
    """Convert an absolute repo path into a display-friendly form.

    Paths under the user's home directory are shortened with ``~``.
    All returned paths use forward slashes, regardless of OS.
    """
    p = Path(path)
    try:
        rel = p.relative_to(Path.home())
    except ValueError:
        return p.as_posix()
    if rel == Path("."):
        return "~"
    return "~/" + rel.as_posix()


def _row_key(index: QModelIndex) -> tuple:
    """What names a row across a reload: a section by its title, a repo by its path."""
    return (index.data(_KIND_ROLE), index.data(Qt.UserRole) or index.data(Qt.DisplayRole))


def _counts_as_a_repo(path: str) -> bool:
    """Whether Open Repository should try *path*.

    A .git file git cannot follow, left empty by an interrupted submodule
    checkout or a sync-tool conflict, makes discover_repository raise rather
    than answer. That folder counts, as it does at launch: opening it fails
    with git's own error in the log, which says more than "not a repository".
    """
    try:
        return pygit2.discover_repository(path) is not None
    except pygit2.GitError:
        return True


_KIND_ROLE = Qt.UserRole + 1
_IS_ACTIVE_ROLE = Qt.UserRole + 2
_IS_MISSING_ROLE = Qt.UserRole + 3  # a worktree with no checkout on this machine

_MISSING_WORKTREE_NOTE = "Not on this machine"


class _RowKind(Enum):
    OPEN_HEADER = "open_header"
    RECENT_HEADER = "recent_header"
    OPEN = "open"
    RECENT = "recent"
    WORKTREE = "worktree"


_HEADERS = (_RowKind.OPEN_HEADER, _RowKind.RECENT_HEADER)

_ROW_HEIGHT = 28


class _RepoTree(HighlightingTreeView):
    """The repo tree, highlighting the active repo row.

    Implements manual drag-and-drop reordering for OPEN section items.
    The view detects the drag gesture itself: Qt's own detection only starts
    a drag when something is selected, and this list has no selection.
    startDrag and dropEvent are overridden so we control the data and the
    reorder logic.
    """

    repo_reorder_requested = Signal(str, int)  # (path, target_row)

    def __init__(self, parent=None) -> None:
        super().__init__(_IS_ACTIVE_ROLE, parent)
        self._drop_indicator_y: int | None = None  # y position in viewport
        self._drag_origin: QPoint | None = None
        self._drag_row = QPersistentModelIndex()

    def mousePressEvent(self, event) -> None:
        # The row is kept from the press itself: a press on blank space or an
        # expand arrow leaves currentIndex() on whatever was clicked before.
        origin = event.position().toPoint()
        pressed = self.indexAt(origin)
        grabbed = event.button() == Qt.LeftButton and pressed.data(_KIND_ROLE) is _RowKind.OPEN
        self._drag_origin = origin if grabbed else None
        self._drag_row = QPersistentModelIndex(pressed) if grabbed else QPersistentModelIndex()
        super().mousePressEvent(event)

    def _is_drag_gesture(self, event) -> bool:
        if self._drag_origin is None or not event.buttons() & Qt.LeftButton:
            return False
        moved = (event.position().toPoint() - self._drag_origin).manhattanLength()
        return moved >= QApplication.startDragDistance()

    def startDrag(self, supportedActions) -> None:
        """Override Qt's drag start to use our own mime data (repo path as text)."""
        path = self._drag_row.data(Qt.UserRole) if self._drag_row.isValid() else None
        if not path:
            return
        from PySide6.QtCore import QMimeData
        from PySide6.QtGui import QDrag

        drag = QDrag(self)
        mime = QMimeData()
        mime.setText(path)
        drag.setMimeData(mime)
        drag.exec(Qt.MoveAction)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasText():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasText():
            pos = event.position().toPoint()
            idx = self.indexAt(pos)
            if idx.isValid() and idx.data(_KIND_ROLE) is _RowKind.OPEN:
                rect = self.visualRect(idx)
                mid = rect.top() + rect.height() // 2
                if pos.y() < mid:
                    self._drop_indicator_y = rect.top()
                else:
                    self._drop_indicator_y = rect.bottom()
            else:
                self._drop_indicator_y = None
            self.viewport().update()
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._drop_indicator_y = None
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._drop_indicator_y = None
        self.viewport().update()
        if not event.mimeData().hasText():
            return
        dragged_path = event.mimeData().text()
        pos = event.position().toPoint()
        drop_idx = self.indexAt(pos)
        if not drop_idx.isValid():
            return
        kind = drop_idx.data(_KIND_ROLE)
        if kind not in (_RowKind.OPEN, _RowKind.OPEN_HEADER):
            return
        if kind is _RowKind.OPEN_HEADER:
            target_row = 0
        else:
            rect = self.visualRect(drop_idx)
            mid = rect.top() + rect.height() // 2
            if pos.y() < mid:
                target_row = drop_idx.row()
            else:
                target_row = drop_idx.row() + 1
        self.repo_reorder_requested.emit(dragged_path, target_row)
        event.acceptProposedAction()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._drop_indicator_y is not None:
            from PySide6.QtGui import QPainter, QPen

            painter = QPainter(self.viewport())
            pen = QPen(get_theme_manager().current.colors.as_qcolor(ColorRole.PRIMARY), 2)
            painter.setPen(pen)
            y = self._drop_indicator_y
            painter.drawLine(0, y, self.viewport().width(), y)
            painter.end()

    def mouseMoveEvent(self, event) -> None:
        if not self._is_drag_gesture(event):
            super().mouseMoveEvent(event)
            return
        self._track_hover(event.position().toPoint())
        self._drag_origin = None
        self.startDrag(Qt.MoveAction)


_REPO_ROW_HEIGHT = 40
_ROW_H_PADDING = 8


class _RepoItemDelegate(QStyledItemDelegate):
    """Two-line item delegate for repo rows.

    Line 1: the row's label — the repo name, or a worktree's branch — default font.
    Line 2: _display_path(path), smaller font, dimmer color, middle-elided.

    A worktree with no checkout on this machine is drawn in the dimmer color
    throughout, its path line saying so: the row looks like what it is, a
    worktree that cannot be opened from here, before anyone clicks it.

    Section header rows keep their default rendering by deferring to
    super().paint/sizeHint.
    """

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        if index.data(_KIND_ROLE) in _HEADERS:
            return super().sizeHint(option, index)
        return QSize(option.rect.width(), _REPO_ROW_HEIGHT)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        if index.data(_KIND_ROLE) in _HEADERS:
            super().paint(painter, option, index)
            return

        path = index.data(Qt.UserRole)
        if not path:
            super().paint(painter, option, index)
            return

        name = index.data(Qt.DisplayRole)
        disp = _display_path(path)
        is_active = bool(index.data(_IS_ACTIVE_ROLE))
        is_missing = bool(index.data(_IS_MISSING_ROLE))
        if is_missing:
            disp = f"{_MISSING_WORKTREE_NOTE} · {disp}"

        colors = get_theme_manager().current.colors
        path_color = colors.as_qcolor(ColorRole.ON_SURFACE_VARIANT)
        if is_active:
            name_color = colors.as_qcolor(ColorRole.ON_PRIMARY)
        elif is_missing:
            name_color = path_color
        else:
            name_color = colors.as_qcolor(ColorRole.ON_SURFACE)

        rect = option.rect
        text_left = rect.left() + _ROW_H_PADDING
        text_right = rect.right() - _ROW_H_PADDING
        text_width = max(0, text_right - text_left)

        # Top half: repo name
        name_font = QFont(option.font)
        if is_active:
            name_font.setBold(True)
        name_metrics = QFontMetrics(name_font)
        name_height = name_metrics.height()
        name_top = rect.top() + (rect.height() // 2) - name_height
        name_rect = QRect(text_left, name_top, text_width, name_height)

        painter.save()
        painter.setFont(name_font)
        painter.setPen(name_color)
        elided_name = name_metrics.elidedText(name, Qt.ElideMiddle, text_width)
        painter.drawText(name_rect, Qt.AlignLeft | Qt.AlignVCenter, elided_name)

        # Bottom half: display path
        path_font = QFont(option.font)
        path_font.setPointSizeF(max(1.0, path_font.pointSizeF() * 0.85))
        path_metrics = QFontMetrics(path_font)
        path_height = path_metrics.height()
        path_top = name_rect.bottom() + 2
        path_rect = QRect(text_left, path_top, text_width, path_height)

        painter.setFont(path_font)
        painter.setPen(path_color)
        elided_path = path_metrics.elidedText(disp, Qt.ElideMiddle, text_width)
        painter.drawText(path_rect, Qt.AlignLeft | Qt.AlignVCenter, elided_path)

        painter.restore()


class RepoListWidget(QWidget):
    repo_switch_requested = Signal(str)
    repo_open_requested = Signal(str)
    repo_close_requested = Signal(str)
    repo_remove_recent_requested = Signal(str)
    clone_requested = Signal()
    save_failed = Signal(str)  # why a drag-reordered list could not be saved
    worktree_action_requested = Signal(
        str, str
    )  # (action, path) — action ∈ {"add", "manage", "open", "lock", "unlock", "remove"}

    def __init__(self, repo_store: IRepoStore, parent=None) -> None:
        super().__init__(parent)
        self._store = repo_store
        # The repo drawn as the one on screen; see show_open_repo_from.
        self._open_repo: Callable[[], str | None] = repo_store.get_active
        self._active_worktrees: list[Worktree] = []
        # The open repo whose worktree group is currently loaded. Tracked
        # separately from the active path so that switching into a worktree
        # (active path = a linked worktree, not an open repo) keeps the group
        # rendered under its owning main repo.
        self._worktree_owner: str | None = None

        # Header with "+" button
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(4, 4, 4, 4)
        self._title = QLabel("REPOSITORIES")
        self._title.setFixedHeight(_ROW_HEIGHT)
        self._restyle_title()
        header_layout.addWidget(self._title, 1)
        header_layout.addSpacing(8)

        self._btn_add = QPushButton("Open")
        self._btn_add.setFixedHeight(28)
        self._btn_add.setStyleSheet(
            "QPushButton { padding: 4px 10px; border: none; "
            "border-radius: 4px; background: palette(button); } "
            "QPushButton:hover { background: palette(alternate-base); } "
            "QPushButton:pressed { background: palette(highlight); color: palette(highlighted-text); }"
        )
        self._btn_add.setToolTip("Open Repository...")
        self._btn_add.clicked.connect(self._on_add_clicked)

        self._btn_clone = QPushButton("Clone")
        self._btn_clone.setFixedHeight(28)
        self._btn_clone.setStyleSheet(
            "QPushButton { padding: 4px 10px; border: none; "
            "border-radius: 4px; background: palette(button); } "
            "QPushButton:hover { background: palette(alternate-base); } "
            "QPushButton:pressed { background: palette(highlight); color: palette(highlighted-text); }"
        )
        self._btn_clone.setToolTip("Clone Repository...")
        self._btn_clone.clicked.connect(lambda: self.clone_requested.emit())
        header_layout.addWidget(self._btn_add)
        header_layout.addSpacing(6)
        header_layout.addWidget(self._btn_clone)

        # Tree view
        self._tree = _RepoTree()
        self._tree.setAccessibleName("Repositories")
        self._tree.setHeaderHidden(True)
        self._tree.setRootIsDecorated(True)
        # This list has no "selected" state — the active repo is its own
        # indicator (full-row fill), and hover is painted by the view. Qt's
        # selection highlight is redundant and, because the custom delegate
        # suppresses it in the item body, only leaks into the branch (indent)
        # column as a stray block on click. Disable it; click-to-switch and the
        # context menu work without it, and _RepoTree starts drags itself.
        self._tree.setSelectionMode(QAbstractItemView.NoSelection)
        self._tree.setAcceptDrops(True)
        self._tree.setDropIndicatorShown(True)
        self._tree.viewport().setAttribute(Qt.WA_Hover, True)
        self._tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._show_context_menu)
        self._tree.clicked.connect(self._on_item_clicked)

        self._model = QStandardItemModel()
        self._tree.repo_reorder_requested.connect(self._on_repo_reorder)
        self._tree.setModel(self._model)
        self._tree.setItemDelegate(_RepoItemDelegate(self._tree))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(header_layout)
        layout.addWidget(self._tree)

        connect_widget(self, rebuild=self._restyle_title)

    def _restyle_title(self) -> None:
        """Bold, a point under the body text, at the current typography scale.

        A point size a widget sets is kept across a theme change, so it is
        rebuilt from the application font each time rather than left at the
        scale it was first built at.
        """
        font = QFont(QApplication.font())
        font.setBold(True)
        font.setPointSize(font.pointSize() - 1)
        self._title.setFont(font)

    def set_active_worktrees(
        self, worktrees: list[Worktree], owner_path: str | None = None
    ) -> None:
        """Set the worktrees to render under their owning open repo row.

        *owner_path* is the open repo these worktrees belong to. When omitted,
        the group is rendered under whichever open repo is the active path
        (legacy behaviour). Tracking the owner explicitly lets the group stay
        attached to its main repo even while a child worktree is the active
        path.
        """
        self._active_worktrees = list(worktrees)
        self._worktree_owner = owner_path

    def worktree_owner(self) -> str | None:
        """The open repo whose worktree group is loaded, if any.

        Stays pointed at the main repo while a child worktree is the active
        path, which is what makes it the place to return to when that child is
        deleted.
        """
        return self._worktree_owner

    def main_worktree(self) -> str | None:
        """The main worktree of the loaded group, as git lists it, if any.

        Where a linked worktree opened on a row of its own goes back to when
        it is deleted: it is its own owner, and the main worktree may not be
        an open repo at all.
        """
        return next(
            (str(wt.path) for wt in self._active_worktrees if wt.is_main and not wt.is_bare),
            None,
        )

    def show_open_repo_from(self, source: Callable[[], str | None]) -> None:
        """Draw the repo *source* names as the one on screen, and ignore clicks on it.

        Without a window to ask, that is the store's active repo. But the store
        keeps a repo that would not open at launch as active, to try it first
        next time: drawn as open, with nothing on screen, it could not be
        clicked to retry it or to see why it failed.
        """
        self._open_repo = source

    def owner_of(self, path: str | None) -> str | None:
        """The open repo whose loaded worktree group lists *path*, if any."""
        if any(str(wt.path) == path for wt in self._active_worktrees):
            return self._worktree_owner
        return None

    def reload(self) -> None:
        place = self._place_in_the_list()
        self._model.clear()
        active = self._open_repo()

        # The worktree group is rendered under its owning open repo. While a
        # child worktree is the active path (active not in open_repos), the
        # owner keeps the group attached to its main repo so it stays visible.
        group_owner = self._worktree_owner if self._worktree_owner is not None else active

        # Open repos section (drag-and-drop reorderable via custom DnD)
        open_repos = self._store.get_open_repos()
        if open_repos:
            open_header = QStandardItem("OPEN")
            open_header.setEditable(False)
            open_header.setSelectable(False)
            open_header.setData(_RowKind.OPEN_HEADER, _KIND_ROLE)
            open_header.setSizeHint(QSize(0, _ROW_HEIGHT))
            for path in open_repos:
                item = self._make_repo_item(path, _RowKind.OPEN, is_active=(path == active))
                if path == group_owner and self._active_worktrees:
                    for wt in self._active_worktrees:
                        # Left out: the main worktree (told by is_main, not by path:
                        # git names it by its real path, which a row opened through
                        # a link does not match as text) and the folder of this very
                        # row (a linked worktree opened on a row of its own). Under a
                        # linked worktree's row the main worktree is left out too,
                        # though it is not that row.
                        if wt.is_main or same_path_text(str(wt.path), path):
                            continue
                        item.appendRow(
                            self._make_worktree_item(wt, is_active=(str(wt.path) == active))
                        )
                open_header.appendRow(item)
            self._model.appendRow(open_header)

        # Recent repos section (not reorderable)
        recent_repos = self._store.get_recent_repos()
        if recent_repos:
            recent_header = QStandardItem("RECENT")
            recent_header.setEditable(False)
            recent_header.setSelectable(False)
            recent_header.setData(_RowKind.RECENT_HEADER, _KIND_ROLE)
            recent_header.setSizeHint(QSize(0, _ROW_HEIGHT))
            for path in recent_repos:
                item = self._make_repo_item(path, _RowKind.RECENT, is_active=False)
                recent_header.appendRow(item)
            self._model.appendRow(recent_header)

        self._tree.expandAll()
        self._return_to(place)

    def _place_in_the_list(self) -> tuple[int, set[tuple]]:
        """Where the user has the list: how far it is scrolled, and which rows they folded.

        A reload rebuilds every row, and the tree starts over at the top with
        everything open. Reloads follow clicks, so without this the list moves
        under the user's hand each time they pick a repo.
        """
        folded = {
            _row_key(index)
            for index in self._rows_with_children()
            if not self._tree.isExpanded(index)
        }
        return self._tree.verticalScrollBar().value(), folded

    def _return_to(self, place: tuple[int, set[tuple]]) -> None:
        scrolled, folded = place
        for index in self._rows_with_children():
            if _row_key(index) in folded:
                self._tree.collapse(index)
        self._tree.verticalScrollBar().setValue(scrolled)

    def _rows_with_children(self) -> list[QModelIndex]:
        found: list[QModelIndex] = []
        pending = [self._model.index(r, 0) for r in range(self._model.rowCount())]
        while pending:
            index = pending.pop()
            if self._model.hasChildren(index):
                found.append(index)
                pending.extend(
                    self._model.index(r, 0, index) for r in range(self._model.rowCount(index))
                )
        return found

    def _make_worktree_item(self, wt: Worktree, is_active: bool = False) -> QStandardItem:
        label = wt.branch or "(detached)"
        item = QStandardItem(label)
        item.setEditable(False)
        item.setData(str(wt.path), Qt.UserRole)
        item.setData(_RowKind.WORKTREE, _KIND_ROLE)
        if wt.is_missing:
            item.setData(True, _IS_MISSING_ROLE)
            tooltip = f"{_MISSING_WORKTREE_NOTE}\n{wt.path}"
        else:
            tooltip = str(wt.path)
        item.setToolTip(tooltip)
        if is_active:
            font = item.font()
            font.setBold(True)
            item.setFont(font)
            item.setData(True, _IS_ACTIVE_ROLE)
        return item

    def _make_repo_item(self, path: str, kind: _RowKind, is_active: bool) -> QStandardItem:
        display_name = Path(path).name
        item = QStandardItem(display_name)
        item.setEditable(False)
        item.setToolTip(path)
        item.setData(path, Qt.UserRole)
        item.setData(kind, _KIND_ROLE)
        if is_active:
            font = item.font()
            font.setBold(True)
            item.setFont(font)
            item.setData(True, _IS_ACTIVE_ROLE)
        return item

    def _on_repo_reorder(self, path: str, target_row: int) -> None:
        current = self._store.get_open_repos()
        if path not in current:
            return
        old_idx = current.index(path)
        current.remove(path)
        # Adjust target if the item was above the target position
        if old_idx < target_row:
            target_row = max(0, target_row - 1)
        target_row = min(target_row, len(current))
        current.insert(target_row, path)
        self._store.set_open_order(current)
        self._save_order()
        self.reload()

    def _save_order(self) -> None:
        # The store already holds the new order. An OSError escaping the drop
        # (a read-only or locked repos.json) would skip the reload, leaving the
        # list on screen in the old order with nothing said.
        try:
            self._store.save()
        except OSError as e:
            self.save_failed.emit(str(e))

    def _on_item_clicked(self, index) -> None:
        kind = index.data(_KIND_ROLE)
        path = index.data(Qt.UserRole)
        if index.data(_IS_ACTIVE_ROLE):
            return  # already open; switching would rebuild the whole session
        if kind in (_RowKind.OPEN, _RowKind.WORKTREE) and path:
            self.repo_switch_requested.emit(path)
        elif kind is _RowKind.RECENT and path:
            self.repo_open_requested.emit(path)

    def _build_context_actions_for_active_repo(self, path: str) -> list[dict]:
        return [
            {"label": "Add Worktree…", "action": "add", "path": path},
            {"label": "Manage Worktrees…", "action": "manage", "path": path},
        ]

    def _build_context_actions_for_worktree(self, path: str, *, locked: bool) -> list[dict]:
        actions = [{"label": "Open", "action": "open", "path": path}]
        if locked:
            actions.append({"label": "Unlock", "action": "unlock", "path": path})
        else:
            actions.append({"label": "Lock…", "action": "lock", "path": path})
        actions.append({"label": "Remove…", "action": "remove", "path": path})
        return actions

    def _emit_worktree_action(self, action: str, path: str) -> None:
        self.worktree_action_requested.emit(action, path)

    def _is_worktree_locked(self, path: str) -> bool:
        for wt in self._active_worktrees:
            if str(wt.path) == path:
                return wt.is_locked
        return False

    def _show_context_menu(self, pos) -> None:
        index = self._tree.indexAt(pos)
        kind = index.data(_KIND_ROLE)
        path = index.data(Qt.UserRole)
        active = self._open_repo()

        menu = QMenu(self)
        if kind is _RowKind.OPEN and path:
            menu.addAction("Close").triggered.connect(lambda: self.repo_close_requested.emit(path))
            if path == active:
                menu.addSeparator()
                for entry in self._build_context_actions_for_active_repo(path):
                    a = menu.addAction(entry["label"])
                    a.triggered.connect(
                        lambda _checked=False, e=entry: self._emit_worktree_action(
                            e["action"], e["path"]
                        )
                    )
        elif kind is _RowKind.WORKTREE and path:
            locked = self._is_worktree_locked(path)
            for entry in self._build_context_actions_for_worktree(path, locked=locked):
                a = menu.addAction(entry["label"])
                a.triggered.connect(
                    lambda _checked=False, e=entry: self._emit_worktree_action(
                        e["action"], e["path"]
                    )
                )
        elif kind is _RowKind.RECENT and path:
            menu.addAction("Remove from recent").triggered.connect(
                lambda: self.repo_remove_recent_requested.emit(path)
            )
        elif kind is _RowKind.OPEN_HEADER:
            menu.addAction("Open Repository...").triggered.connect(self._on_add_clicked)
            menu.addAction("Clone Repository...").triggered.connect(
                lambda: self.clone_requested.emit()
            )
        else:
            return
        menu.exec(self._tree.viewport().mapToGlobal(pos))

    def _on_add_clicked(self) -> None:
        while True:
            dialog = QFileDialog(self)
            dialog.setWindowTitle("Open Repository")
            dialog.setFileMode(QFileDialog.Directory)
            dialog.setOption(QFileDialog.ShowDirsOnly, True)
            if dialog.exec() != QFileDialog.Accepted:
                return
            dirs = dialog.selectedFiles()
            if not dirs:
                return
            path = dirs[0]
            if _counts_as_a_repo(path):
                self.repo_open_requested.emit(path)
                return
            QMessageBox.warning(
                self,
                "Not a Git Repository",
                "The selected folder is not a Git repository.\n"
                "Please choose a folder that contains a Git repository.",
            )
