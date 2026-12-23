from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from contextlib import suppress

from PySide6.QtCore import QObject, QSize, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QMessageBox,
    QScrollArea,
    QScrollBar,
    QSizePolicy,
    QSpacerItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from git_gui.domain.entities import WORKING_TREE_OID, Hunk, StagingState
from git_gui.presentation.asked_repo import skipped_after_repo_switch
from git_gui.presentation.bus import CommandBus, QueryBus
from git_gui.presentation.theme import connect_widget
from git_gui.presentation.widgets.diff_block import (
    MAX_AGGREGATE_FILE_BLOCKS,
    make_diff_formats,
    make_file_block,
    make_overflow_notice,
    make_skeleton_container,
    make_syntax_formats,
)
from git_gui.presentation.widgets.hunk_view import add_hunk_view, hide_block_content_if_collapsed
from git_gui.presentation.widgets.shared_hscroll import SharedHScroll
from git_gui.presentation.widgets.viewport_block_loader import (
    BlockRef,
    DiffMapSignals,
    ViewportBlockLoader,
)
from git_gui.resources import get_resource_path

logger = logging.getLogger(__name__)

# Resolved once, against the project root or the PyInstaller bundle rather than
# the working directory: a packaged GitCrisp starts wherever the user launched
# it from, and a relative path finds nothing there. The cost of getting that
# wrong is not a missing icon — Qt's "Cannot open file" warning reaches the
# message handler from inside the hunk block being built, and in a windowed
# build that handler had no stderr to write to, so the warning came back as an
# exception that aborted the diff render.
_CLOSE_ICON_PATH = str(get_resource_path("arts") / "ic_close.svg")

# Names each hunk's discard button, so a stage or discard can find them all.
_DISCARD_BUTTON_NAME = "discard_hunk"


def _adds_whole_file(hunk_header: str) -> bool:
    """Whether the hunk's old side is empty: the file is new, or untracked.

    Such a hunk is always its file's only one, the one git shows for an
    empty old side and the one synthesised for an untracked file.
    """
    return hunk_header.startswith("@@ -0,0")


def _removes_whole_file(hunk_header: str) -> bool:
    """Whether the hunk's new side is empty: the file was deleted."""
    return "+0,0 @@" in hunk_header


def _read_file_hunks(queries: QueryBus, path: str) -> tuple[list[Hunk], list[Hunk]]:
    """*path*'s staged hunks and its unstaged ones, each empty if it cannot be read.

    Read the same way on the first load, off the UI thread, and on the redraw
    after a command, on it. A working file another process holds open fails
    every read: raised from the redraw, it left the pane blank and the owner
    never told to reload the file list. Each side falls back alone, so a
    file whose working copy is unreadable still shows what is staged.
    """
    try:
        staged_hunks = queries.get_staged_diff.execute(path)
    except Exception:
        logger.warning("Failed to load the staged diff of %r", path, exc_info=True)
        staged_hunks = []
    try:
        unstaged_hunks = queries.get_file_diff.execute(WORKING_TREE_OID, path)
    except Exception:
        logger.warning("Failed to load the unstaged diff of %r", path, exc_info=True)
        unstaged_hunks = []
    return staged_hunks, unstaged_hunks


class _LoadSignals(QObject):
    done = Signal(str, list, list, int)  # path, staged_hunks, unstaged_hunks, load generation


class HunkDiffWidget(QWidget):
    hunk_toggled = Signal()
    discard_hunk_requested = Signal(str, str)  # path, hunk_header
    submodule_open_requested = Signal(str)  # emits the submodule path (relative)
    operation_failed = Signal(str)  # what failed and why, for the log panel

    def __init__(self, queries: QueryBus, commands: CommandBus, parent=None) -> None:
        super().__init__(parent)
        self._queries = queries
        self._commands = commands
        self._current_path: str | None = None
        self._all_paths: list[str] | None = None  # None = single-file or empty mode
        self._submodule_paths: set[str] = set()
        # The all-files view's blocks by path, so a reload can find the height
        # each one had before it is rebuilt as a skeleton.
        self._aggregate_blocks: dict[str, QFrame] = {}
        # Bumped whenever the blocks are torn down. A diff map hands back the
        # generation it was asked for, so one meant for blocks that are gone,
        # after a repo switch or a newer load, is dropped.
        self._blocks_generation = 0
        # Bumped by every single-file load, which hands it back with its hunks.
        # A slower load of the same file would pass the path check, and put its
        # older hunks over the newer load's.
        self._file_load_generation = 0
        # The old file can still be scrolled while the new one loads, so the bar
        # is reset when the new one is drawn, not when it is asked for.
        self._next_file_starts_at_left = False

        # Lazy loading — initialized after scroll area is created (see below)
        self._loader: ViewportBlockLoader | None = None

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)

        self._container = QWidget()
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(4, 8, 4, 4)
        self._scroll.setWidget(self._container)

        # One horizontal bar for every hunk, under the pane rather than inside
        # each of them — see SharedHScroll.
        self._hscroll = QScrollBar()
        self._hscroll_sync = SharedHScroll(self._hscroll, self._container, self)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._scroll)
        outer.addWidget(self._hscroll, 0)

        # Diff render formats — line backgrounds plus Pygments syntax colours and
        # word-level overlays, matching the commit-detail diff view. Rebuilt on
        # theme change so blocks realised after a theme switch use fresh colours.
        self._formats = make_diff_formats()
        self._syntax_formats = make_syntax_formats()
        connect_widget(self, rebuild=self._on_theme_changed)

        self._loader = ViewportBlockLoader(self._scroll, self._realize_block_from_loader)

    def _on_theme_changed(self) -> None:
        self._formats = make_diff_formats()
        self._syntax_formats = make_syntax_formats()

    def set_buses(self, queries: QueryBus | None, commands: CommandBus | None) -> None:
        self._queries = queries
        self._commands = commands
        if queries is None:
            self.clear()

    def load_file(self, path: str) -> None:
        if path != self._current_path:  # not a reload, which keeps its place
            self._next_file_starts_at_left = True
        self._current_path = path
        self._all_paths = None
        self._fetch_and_render()

    def load_all_files(self, paths: list[str]) -> None:
        """Load and display hunks for the given paths with a bordered file block per file.

        To keep the UI responsive when the working tree holds a very large
        number of changes, at most ``MAX_AGGREGATE_FILE_BLOCKS`` diff blocks are
        built; any remainder is summarised by a trailing notice. Every file
        stays inspectable via the file list (single-file mode).
        """
        self._current_path = None
        self._all_paths = list(paths)
        last_heights = self._aggregate_block_heights()
        if not paths:
            self._clear_layout()
            return

        # The skeletons empty the bar only if a re-measure runs before the diffs arrive.
        self._hscroll_sync.reset()
        self._clear_for_redraw()

        shown = paths[:MAX_AGGREGATE_FILE_BLOCKS]
        hidden = len(paths) - len(shown)

        block_refs: list[BlockRef] = []
        for path in shown:
            frame, inner = self._make_file_block(path)
            # A skeleton is far shorter than the block it stands for. Holding
            # the block's last height until the loader settles it, with its
            # diff or with a notice, keeps the content above the user's place
            # the same height, so the unchanged scroll value still shows the
            # same file after a stage or discard.
            frame.setMinimumHeight(last_heights.get(path, 0))
            self._aggregate_blocks[path] = frame
            skeleton = make_skeleton_container()
            inner.addWidget(skeleton)
            self._layout.addWidget(frame)
            spacer = QSpacerItem(0, 8, QSizePolicy.Minimum, QSizePolicy.Fixed)
            self._layout.addItem(spacer)
            block_refs.append((path, frame, inner, skeleton))

        if hidden > 0:
            self._layout.addWidget(make_overflow_notice(hidden))

        self._layout.addStretch()
        self._loader.set_blocks(block_refs)

        queries = self._queries
        generation = self._blocks_generation
        # A child of this pane that deletes itself once answered, so Qt frees it
        # on the GUI thread. Parentless, a load a newer one had replaced was held
        # only by its worker, which then deleted the signals on its own thread.
        signals = DiffMapSignals(self)
        signals.done.connect(self._on_diff_map_loaded)
        signals.done.connect(signals.deleteLater)
        self._load_all_signals = signals  # the newest load's, for tests to wait on

        def _worker():
            try:
                # Only compute diffs for the paths we actually render — computing
                # hunks for every changed file is what makes large working trees
                # hang, even off the UI thread.
                result = queries.get_working_tree_diff_map.execute(shown)
            except Exception:
                logger.warning("Failed to load the working tree's diffs", exc_info=True)
                result = {}
            # Covers an emit after the pane is gone, which finds its signals
            # deleted with it. A delete landing inside the emit itself is a
            # known residual: this pane dies only when the window is destroyed
            # at exit.
            with suppress(RuntimeError):
                signals.done.emit(result, generation)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_diff_map_loaded(self, diff_map: dict, generation: int) -> None:
        if generation == self._blocks_generation:
            self._loader.set_diff_map(diff_map)

    def _aggregate_block_heights(self) -> dict[str, int]:
        """Each all-files block's height: its content's, or the one it still holds.

        Read from the size hint rather than the geometry, which a block not
        yet laid out does not have.
        """
        return {
            path: max(frame.sizeHint().height(), frame.minimumHeight())
            for path, frame in self._aggregate_blocks.items()
        }

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # A wider pane means less of the content is out of reach.
        self._hscroll_sync.refresh()

    def clear(self) -> None:
        self._current_path = None
        self._all_paths = None
        self._clear_layout()
        self._hscroll_sync.refresh_later()

    def refresh_view(self) -> None:
        """Redraw after the unified/side-by-side choice changed, keeping the
        file selection: one file stays one file, and the aggregate view stays
        aggregate."""
        if self._current_path is not None:
            self.load_file(self._current_path)
        elif self._all_paths is not None:
            self.load_all_files(self._all_paths)

    def _fetch_and_render(self) -> None:
        if self._current_path is None:
            return
        path = self._current_path
        queries = self._queries
        self._file_load_generation += 1
        generation = self._file_load_generation

        # Deleted by Qt on the GUI thread once answered; see load_all_files.
        signals = _LoadSignals(self)
        signals.done.connect(self._on_load_done)
        signals.done.connect(signals.deleteLater)
        self._load_signals = signals  # the newest load's, for tests to wait on

        def _worker():
            staged_hunks, unstaged_hunks = _read_file_hunks(queries, path)
            with suppress(RuntimeError):  # an emit after the pane is gone; see load_all_files
                signals.done.emit(path, staged_hunks, unstaged_hunks, generation)

        threading.Thread(target=_worker, daemon=True).start()

    def _refresh_submodule_paths(self) -> None:
        if self._queries is None:
            self._submodule_paths = set()
            return
        try:
            self._submodule_paths = {s.path for s in self._queries.list_submodules.execute()}
        except Exception:
            logger.warning("Failed to list the submodules", exc_info=True)
            self._submodule_paths = set()

    def _submodule_opener(self, path: str) -> Callable[[], None] | None:
        """What a click on one of *path*'s headers does: open it, if it is a submodule."""
        if path not in self._submodule_paths:
            return None
        return lambda: self.submodule_open_requested.emit(path)

    def _make_file_block(self, path: str):
        return make_file_block(
            path,
            on_header_clicked=self._submodule_opener(path),
            on_state_changed=self._on_block_toggled,
        )

    def _on_block_toggled(self, _expanded: bool) -> None:
        """A block collapsed or expanded: the blocks below it moved, and the
        editors the shared bar measures were hidden or shown."""
        self._loader.check_viewport()
        self._hscroll_sync.refresh_later()

    def _on_load_done(
        self, path: str, staged_hunks: list[Hunk], unstaged_hunks: list[Hunk], generation: int
    ) -> None:
        if path != self._current_path or generation != self._file_load_generation:
            return
        self._clear_for_redraw()
        self._show_file(path, staged_hunks, unstaged_hunks)

    def _realize_block_from_loader(self, path: str, inner, skeleton, entry) -> None:
        """Callback for ViewportBlockLoader — replace skeleton with staged/unstaged hunks."""
        if skeleton is not None:
            inner.removeWidget(skeleton)
            skeleton.deleteLater()
        self._add_file_hunks(
            inner,
            path,
            entry.get(StagingState.STAGED, []),
            entry.get(StagingState.UNSTAGED, []),
        )
        hide_block_content_if_collapsed(inner)
        self._hscroll_sync.refresh_later()

    def _render_sync(self) -> None:
        """Post-action refresh for single-file mode."""
        self._clear_for_redraw()
        if self._current_path is None:
            return
        path = self._current_path
        self._show_file(path, *_read_file_hunks(self._queries, path))

    def _clear_for_redraw(self) -> None:
        """Empty the pane, re-reading which paths are submodules for the new blocks."""
        self._refresh_submodule_paths()
        self._clear_layout()

    def _show_file(self, path: str, staged_hunks: list[Hunk], unstaged_hunks: list[Hunk]) -> None:
        """Lay out the single-file view: one block holding all of the file's hunks."""
        if self._next_file_starts_at_left:
            self._next_file_starts_at_left = False
            self._hscroll_sync.reset()
        frame, inner = self._make_file_block(path)
        self._add_file_hunks(inner, path, staged_hunks, unstaged_hunks)
        self._layout.addWidget(frame)
        self._layout.addStretch()
        self._hscroll_sync.refresh_later()

    def _add_file_hunks(
        self,
        inner: QVBoxLayout,
        path: str,
        staged_hunks: list[Hunk],
        unstaged_hunks: list[Hunk],
    ) -> None:
        """Add a file's staged hunks to its block, then its unstaged ones."""
        for hunk in staged_hunks:
            self._add_hunk_block(hunk, is_staged=True, path=path, parent_layout=inner)
        for hunk in unstaged_hunks:
            self._add_hunk_block(hunk, is_staged=False, path=path, parent_layout=inner)

    def _redraw_after_command(self) -> None:
        """Redraw from the index after a stage, unstage or discard.

        Only the single-file view redraws itself. The all-files view is left
        to its owner, which reloads it on hunk_toggled / discard_hunk_requested
        with the new list of changed files, a list only the owner knows: a
        discard can take a file out of it. Reloading here as well rebuilt
        every block and queried every diff twice per click.

        Until that reload rebuilds them, the all-files view's stage and
        discard controls are disabled: the command may have moved the line
        numbers of the hunks below it, so their headers no longer name a hunk
        the index has.
        """
        if self._all_paths is None:
            self._render_sync()
        else:
            self._disable_hunk_controls()

    def _disable_hunk_controls(self) -> None:
        # Only the controls: disabling the container would grey every diff
        # line on screen until the reload lands, a flash on each click.
        controls = self._container.findChildren(QCheckBox) + self._container.findChildren(
            QToolButton, _DISCARD_BUTTON_NAME
        )
        for control in controls:
            control.setEnabled(False)

    def _add_hunk_block(
        self,
        hunk: Hunk,
        is_staged: bool,
        path: str,
        parent_layout: QVBoxLayout,
    ) -> None:
        """Add *hunk*'s view with its stage box and, while it is unstaged, a discard button."""
        discard = [] if is_staged else [self._make_discard_button(path, hunk.header)]
        add_hunk_view(
            parent_layout,
            hunk,
            self._formats,
            extra_left_widgets=[self._make_stage_checkbox(path, hunk.header, is_staged)],
            extra_right_widgets=discard,
            on_header_clicked=self._submodule_opener(path),
            syntax_formats=self._syntax_formats,
            filename=path,
        )

    def _make_stage_checkbox(self, path: str, header: str, is_staged: bool) -> QCheckBox:
        checkbox = QCheckBox()
        checkbox.setAccessibleName(f"Stage hunk {header}")
        checkbox.setChecked(is_staged)
        checkbox.toggled.connect(lambda checked: self._on_hunk_toggled(path, header, checked))
        return checkbox

    def _make_discard_button(self, path: str, header: str) -> QToolButton:
        # Whole-file add (`@@ -0,0 ...`) or whole-file delete (`+0,0 @@`)
        # is best handled by discard_file (full reset), since `git apply
        # --reverse` only touches the working tree and leaves the index
        # in a confusing state.
        is_whole_file = _adds_whole_file(header) or _removes_whole_file(header)
        button = QToolButton()
        button.setObjectName(_DISCARD_BUTTON_NAME)
        button.setIcon(QIcon(_CLOSE_ICON_PATH))
        button.setIconSize(QSize(16, 16))
        button.setFixedSize(22, 22)
        button.setToolTip("Discard this file" if is_whole_file else "Discard this hunk")
        button.setAccessibleName(button.toolTip())
        button.setAutoRaise(True)
        if is_whole_file:
            button.clicked.connect(lambda: self._on_discard_file_clicked(path))
        else:
            button.clicked.connect(lambda: self._on_discard_hunk_clicked(path, header))
        return button

    def _on_hunk_toggled(self, path: str, hunk_header: str, checked: bool) -> None:
        verb = "Stage" if checked else "Unstage"
        self._run_command(
            f"{verb} {path}", lambda: self._stage_or_unstage(path, hunk_header, checked)
        )
        self._redraw_after_command()
        self.hunk_toggled.emit()

    def _stage_or_unstage(self, path: str, hunk_header: str, checked: bool) -> None:
        # Whole-file add (untracked → stage, or staged-add → unstage):
        # the synthesised "@@ -0,0 +1,N @@" hunk can't be processed by
        # `git apply [--cached] [--reverse]`, so route to stage/unstage_files.
        if _adds_whole_file(hunk_header):
            if checked:
                self._commands.stage_files.execute([path])
            else:
                self._commands.unstage_files.execute([path])
        elif checked:
            self._commands.stage_hunk.execute(path, hunk_header)
        else:
            self._commands.unstage_hunk.execute(path, hunk_header)

    def _run_command(self, action: str, command: Callable[[], None]) -> None:
        """Run a staging or discard command, reporting a failure to the user.

        A failure must not escape the Qt slot: it would skip the redraw that
        puts the checkbox back in step with the index, and reach nothing but
        the log file, so the user would commit believing the hunk was staged.
        """
        try:
            command()
        except Exception as e:
            self.operation_failed.emit(f"{action} failed: {e}")

    def _on_discard_file_clicked(self, path: str) -> None:
        self._confirm_and_discard(
            ("Discard file", f"Discard all changes to {path}? This cannot be undone."),
            f"Discard {path}",
            lambda commands: commands.discard_file.execute(path),
            path,
            "",
        )

    def _on_discard_hunk_clicked(self, path: str, hunk_header: str) -> None:
        self._confirm_and_discard(
            ("Discard hunk", "Discard this hunk? This cannot be undone."),
            f"Discard hunk in {path}",
            lambda commands: commands.discard_hunk.execute(path, hunk_header),
            path,
            hunk_header,
        )

    def _confirm_and_discard(
        self,
        prompt: tuple[str, str],
        op_name: str,
        discard: Callable[[CommandBus], None],
        path: str,
        hunk_header: str,
    ) -> None:
        """Ask with *prompt* (title, question), then discard in the repo the user was asked in.

        Both discards go through here. Written twice, the copies drifted: only
        one redrew, and the other left a checkbox naming a hunk the index no
        longer had. *hunk_header* is empty for a whole file.
        """
        commands = self._commands
        title, question = prompt
        reply = QMessageBox.question(
            self, title, question, QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if reply != QMessageBox.Yes or self._repo_switched_while_asking(commands, op_name):
            return
        self._run_command(op_name, lambda: discard(commands))
        self._redraw_after_command()
        self.discard_hunk_requested.emit(path, hunk_header)

    def _repo_switched_while_asking(self, asked_in: CommandBus | None, op_name: str) -> bool:
        """Whether the open repo is no longer *asked_in*'s, reporting *op_name* as skipped if so.

        The confirmation runs a nested event loop, and a repo switch already
        on its way lands inside it and hands this pane the new repo's buses;
        what the user answered was about the file on screen when they were asked.
        """
        if self._commands is asked_in:
            return False
        self.operation_failed.emit(skipped_after_repo_switch(op_name))
        return True

    def _clear_layout(self) -> None:
        self._aggregate_blocks = {}
        self._blocks_generation += 1
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        if self._loader:
            self._loader.clear()
