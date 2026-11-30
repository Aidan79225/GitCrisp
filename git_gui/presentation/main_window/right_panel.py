from __future__ import annotations

import os

from git_gui.domain.entities import WORKING_TREE_OID
from git_gui.presentation.widgets.blame_pane import BlamePane
from git_gui.presentation.widgets.clone_dialog import CloneDialog
from git_gui.presentation.widgets.insight_dialog import InsightDialog


class RightPanelMixin:
    """Right-pane orchestration — commit/working-tree stack, insight, clone, submodules.

    Mixin — not instantiable on its own. Relies on composite-provided
    attributes set up by MainWindow's __init__.
    """

    def _wire_right_panel_signals(self) -> None:
        self._graph.commit_selected.connect(self._on_commit_selected)
        self._right_pane.settled.connect(self._on_right_pane_settled)
        self._working_tree.working_tree_empty.connect(self._on_working_tree_empty)
        self._graph.insight_requested.connect(self._on_insight_requested)
        self._repo_list.clone_requested.connect(self._on_clone_requested)
        self._diff.submodule_open_requested.connect(self._on_submodule_path_clicked)
        self._working_tree.submodule_open_requested.connect(self._on_submodule_path_clicked)
        self._graph.path_filter_changed.connect(self._diff.set_path_filter)
        self._working_tree.file_history_requested.connect(self._on_file_history_requested)
        self._diff.file_history_requested.connect(self._on_file_history_requested)
        self._working_tree.blame_requested.connect(self._on_blame_requested)
        self._diff.blame_requested.connect(self._on_blame_requested)

    def _on_commit_selected(self, oid: str) -> None:
        self._sidebar.clear_stash_selection()
        self._selected_oid = oid
        if oid == WORKING_TREE_OID:
            self._right_stack.setCurrentIndex(1)
            self._working_tree.reload()
            self._right_pane.open()
        else:
            self._show_commit_in_right_pane(oid)

    def _on_right_pane_settled(self, opened: bool) -> None:
        """The pane has come in and the commit list is narrower than when its commit was picked.

        A commit on a far lane was scrolled to against the wide list; against this
        one it may be out of view again.
        """
        if opened:
            self._graph.reveal_selection()

    def _show_commit_in_right_pane(self, oid: str) -> None:
        """Put `oid` on the diff page, and bring the pane in if it is away."""
        self._right_stack.setCurrentIndex(0)
        self._diff.load_commit(oid)
        self._right_pane.open()

    def _on_diff_view_changed(self) -> None:
        """Redraw both diff panes in the newly chosen view.

        Both, not just the visible one: the other is one click away, and a
        pane still drawn the old way after the menu says otherwise is the bug
        this exists to avoid.
        """
        self._diff.refresh_view()
        self._working_tree.refresh_diff_view()

    def _on_file_history_requested(self, path: str) -> None:
        """Filter the commit list to one file's history."""
        self._graph.set_path_filter(path)

    def _on_blame_requested(self, path: str, at_oid: str | None) -> None:
        """Show blame in the commit list's column, beside the diff pane."""
        if self._queries is None:
            return
        self._close_blame_pane()
        self._close_reflog_pane()  # both live in the commit list's column

        pane = BlamePane(self._queries, path, at_oid)
        pane.commit_selected.connect(self._on_blame_commit_selected)
        pane.close_requested.connect(self._close_blame_pane)
        self._blame_pane = pane
        self._left_stack.addWidget(pane)
        self._left_stack.setCurrentWidget(pane)
        # Blame needs room to read code in; the diff pane keeps enough to read
        # a change in. The commit list is not on screen to need any.
        self._splitter.setSizes(self._blame_sizes)
        pane.setFocus()

    def _on_blame_commit_selected(self, oid: str) -> None:
        """A line was picked — show that change straight away.

        The diff is loaded directly rather than by driving the commit list,
        because the list is not on screen and reaching a commit through it can
        mean a reload. The list is re-pointed in the background so it is on the
        right commit once blame closes.
        """
        self._selected_oid = oid
        self._show_commit_in_right_pane(oid)
        self._graph.reload_with_extra_tip(oid)

    def _close_blame_pane(self) -> None:
        """Give the column back to the commit list."""
        pane = self._blame_pane
        if pane is None:
            return
        self._blame_pane = None
        self._left_stack.setCurrentIndex(0)
        self._left_stack.removeWidget(pane)
        pane.deleteLater()
        self._splitter.setSizes(self._graph_sizes)

    def _on_working_tree_empty(self) -> None:
        """Working tree has no changes — switch back to commit info and refresh graph."""
        self._graph.reload()
        oid = self._selected_oid
        if not oid or oid == WORKING_TREE_OID:
            if self._queries:
                oid = self._queries.get_head_oid.execute()
        if oid and oid != WORKING_TREE_OID:
            self._show_commit_in_right_pane(oid)

    def _on_insight_requested(self) -> None:
        if self._queries is None:
            return
        dialog = InsightDialog(self._queries, self)
        dialog.exec()

    def _on_clone_requested(self) -> None:
        dialog = CloneDialog(self)
        dialog.clone_completed.connect(self._on_clone_completed)
        dialog.cleanup_failed.connect(self._on_clone_cleanup_failed)
        dialog.exec()
        dialog.release()

    def _on_clone_completed(self, path: str) -> None:
        self._on_repo_open(path)
        self._log_panel.log(f"Cloned repository: {path}")

    def _on_clone_cleanup_failed(self, path: str, reason: str) -> None:
        self._log_panel.expand()
        self._log_panel.log_error(
            f"The cancelled clone could not remove what it wrote to {path}: {reason}. "
            "Clear that folder before cloning into it again."
        )

    def _on_submodule_open_requested(self, abs_path: str) -> None:
        """Open a submodule as a top-level repo (one-way switch).

        Inserts the submodule right after the current (parent) repo in the
        open list, so the sidebar shows submodules grouped under their parent.
        """
        # An uninitialized submodule is an empty directory; opening it would
        # find the parent repo above it and work on that under the submodule's name.
        if not os.path.exists(os.path.join(abs_path, ".git")):
            self._log_panel.expand()
            self._log_panel.log_error(
                f"Cannot open submodule {abs_path}: it is not initialized. "
                "Run `git submodule update --init` in the parent repo first."
            )
            return
        self._on_repo_open(abs_path, after=self._repo_path)

    def _on_submodule_path_clicked(self, rel_path: str) -> None:
        """Resolve a relative submodule path against the current repo and open it."""
        if not self._repo_path:
            return
        abs_path = os.path.abspath(os.path.join(self._repo_path, rel_path))
        self._on_submodule_open_requested(abs_path)
