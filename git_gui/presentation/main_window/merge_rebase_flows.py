from __future__ import annotations

from collections.abc import Callable
from functools import partial

from shiboken6 import isValid

from git_gui.domain.entities import ConflictForecast
from git_gui.presentation.bus import CommandBus
from git_gui.presentation.dialogs.identity_dialog import ensure_identity
from git_gui.presentation.dialogs.interactive_rebase_dialog import InteractiveRebaseDialog
from git_gui.presentation.dialogs.merge_dialog import MergeDialog, MergeRequest
from git_gui.presentation.main_window.asked_repo_guard import AskedRepoGuardMixin
from git_gui.presentation.main_window.forecast_flow import (
    FORECAST_SECONDS,
    ForecastFlowMixin,
)


class MergeRebaseFlowsMixin(ForecastFlowMixin, AskedRepoGuardMixin):
    """Merge and rebase operations — merge, rebase, interactive rebase,
    abort/continue for both, plus the shared interactive-rebase helper.

    Mixin — not instantiable on its own. Relies on composite-provided
    attributes set up by MainWindow's __init__.
    """

    def _wire_merge_rebase_flow_signals(self) -> None:
        self._working_tree.merge_abort_requested.connect(self._on_merge_abort)
        self._working_tree.rebase_abort_requested.connect(self._on_rebase_abort)
        self._working_tree.merge_continue_requested.connect(self._on_merge_continue)
        self._working_tree.rebase_continue_requested.connect(self._on_rebase_continue)
        self._diff.merge_abort_requested.connect(self._on_merge_abort)
        self._diff.rebase_abort_requested.connect(self._on_rebase_abort)
        self._diff.rebase_continue_requested.connect(lambda: self._on_rebase_continue(""))
        self._sidebar.branch_merge_requested.connect(self._on_merge)
        self._sidebar.branch_rebase_requested.connect(self._on_rebase)
        self._graph.merge_branch_requested.connect(self._on_merge)
        self._graph.merge_commit_requested.connect(self._on_merge_commit)
        self._graph.rebase_onto_branch_requested.connect(self._on_rebase)
        self._graph.rebase_onto_commit_requested.connect(self._on_rebase_onto_commit)
        self._graph.interactive_rebase_branch_requested.connect(self._on_interactive_rebase_branch)
        self._graph.interactive_rebase_commit_requested.connect(self._on_interactive_rebase_commit)

    def _on_merge(self, branch: str) -> None:
        self._merge_into_head(
            branch,
            f"Merge branch '{branch}'",
            resolve_target=lambda: self._find_tip(branch),
            run=lambda commands, req: commands.merge.execute(
                branch, strategy=req.strategy, message=req.message
            ),
        )

    def _on_merge_commit(self, oid: str) -> None:
        label = f"commit {oid[:7]}"
        self._merge_into_head(
            label,
            f"Merge {label}",
            resolve_target=lambda: oid,
            run=lambda commands, req: commands.merge_commit.execute(
                oid, strategy=req.strategy, message=req.message
            ),
        )

    def _merge_into_head(
        self,
        label: str,
        default_message: str,
        *,
        resolve_target: Callable[[], str | None],
        run: Callable[[CommandBus, MergeRequest], object],
    ) -> None:
        """Merge the commit *resolve_target* finds into HEAD once the user
        confirms it in the merge dialog. *label* names the target in the log;
        *run* merges on the bus of the repo the dialog was opened in.
        *resolve_target* is asked again after the dialog, and gives None once
        there is no such target."""
        queries, commands = self._queries, self._commands
        op_name = f"Merge {label}"
        try:
            target_oid = resolve_target()
            if target_oid is None:
                self._log_branch_not_found(label)
                return
            analysis = queries.get_merge_analysis.execute(target_oid)
            asked_at = self._position(queries, target_oid)
            head_branch = asked_at.head_branch or "HEAD"
            if analysis.is_up_to_date:
                self._log_panel.log(f"Merge {label}: already up to date")
                return
            # A fast-forward cannot conflict.
            forecast = (
                None
                if analysis.can_ff
                else partial(queries.forecast_merge.execute, target_oid, label)
            )
            req = self._ask_merge(label, head_branch, default_message, forecast)
            if req is None or self._repo_switched_while_asking(commands, op_name):
                return
            if not ensure_identity(self, queries, commands):
                return
            # The identity prompt is a dialog too, so a switch can land in it as well.
            if self._repo_switched_while_asking(commands, op_name):
                return
            # Read last: a background operation, or git run elsewhere, may have moved it.
            if self._position(queries, resolve_target()) != asked_at:
                self._log_panel.expand()
                self._log_panel.log_error(
                    f"{op_name} — skipped: the repository changed while you were deciding."
                )
                return
            head_before = self.head_before_operation()
            run(commands, req)
            self._log_undoable(f"Merge: {label} into {head_branch}", head_before)
        except Exception as e:
            self._log_panel.expand()
            self._log_panel.log_error(f"Merge {label} — ERROR: {e}")
        self._reload()

    def _ask_merge(
        self,
        label: str,
        head_branch: str,
        default_message: str,
        forecast: Callable[[], ConflictForecast] | None,
    ) -> MergeRequest | None:
        """The merge the user chose in the dialog, or None if they cancelled.

        *forecast* is None for a merge that can fast-forward. Otherwise the
        dialog shows what it finds, if it is still open by then.
        """
        dlg = MergeDialog(label, head_branch, forecast is None, default_message, parent=self)
        is_open = True

        def show(result: ConflictForecast | None) -> None:
            # The window, and the dialog with it, can be destroyed during exec().
            if is_open and isValid(dlg):
                dlg.show_forecast(result)

        if forecast is not None:
            dlg.show_checking()
            self._start_forecast(forecast, show)
        try:
            accepted = dlg.exec() == MergeDialog.Accepted
            return dlg.result_value() if accepted else None
        finally:
            is_open = False
            # A check still running holds `show`, and through it the dialog.
            if isValid(dlg):
                dlg.deleteLater()

    def _tip_of_branch(self, name: str) -> str | None:
        """The commit branch *name* points at, or None (reported) if there is
        no such branch."""
        tip = self._find_tip(name)
        if tip is None:
            self._log_branch_not_found(name)
        return tip

    def _find_tip(self, name: str) -> str | None:
        branches = self._queries.get_branches.execute()
        return next((b.target_oid for b in branches if b.name == name), None)

    def _log_branch_not_found(self, name: str) -> None:
        self._log_panel.expand()
        self._log_panel.log_error(f"Branch not found: {name}")

    def _on_rebase(self, branch: str) -> None:
        self._run_rebase(
            branch,
            resolve_target=lambda: self._find_tip(branch),
            report_missing=lambda: self._log_branch_not_found(branch),
            rebase=lambda commands: commands.rebase.execute(branch),
        )

    def _on_rebase_onto_commit(self, oid: str) -> None:
        self._run_rebase(
            f"commit {oid[:7]}",
            resolve_target=lambda: oid,
            rebase=lambda commands: commands.rebase_onto_commit.execute(oid),
        )

    def _run_rebase(
        self,
        label: str,
        *,
        resolve_target: Callable[[], str | None],
        rebase: Callable[[CommandBus], object],
        report_missing: Callable[[], None] = lambda: None,
    ) -> None:
        """Rebase HEAD onto *label*, asking first if a conflict is expected.

        It runs in the remote-op slot, so that the window stays usable while git
        replays the commits, and holds the slot during the check too. *rebase*
        runs on the bus it is given: the one of the repo the user chose it in.
        """
        op_name = f"Rebase onto {label}"

        def run(commands: CommandBus) -> None:
            self._run_remote_op(
                op_name,
                lambda: rebase(commands),
                commands=commands,
                undo_to=self.head_before_operation(),
                # Cancel stops a remote git process; this is local git, so it would do nothing.
                cancellable=False,
            )

        self._check_then_run(
            op_name,
            title=lambda head: f"Rebase {head} onto {label}",
            action="Rebase",
            resolve_target=resolve_target,
            report_missing=report_missing,
            forecast=lambda queries, target: queries.forecast_rebase.execute(
                target, label, FORECAST_SECONDS
            ),
            run=run,
            holds_remote_slot=True,
        )

    def _on_interactive_rebase_branch(self, branch: str) -> None:
        try:
            target_oid = self._tip_of_branch(branch)
            if target_oid is not None:
                self._open_interactive_rebase(target_oid, branch)
        except Exception as e:
            self._log_panel.expand()
            self._log_panel.log_error(f"Interactive rebase — ERROR: {e}")

    def _on_interactive_rebase_commit(self, oid: str) -> None:
        self._open_interactive_rebase(oid, f"commit {oid[:7]}")

    def _open_interactive_rebase(self, target_oid: str, target_label: str) -> None:
        op_name = f"Interactive rebase onto {target_label}"
        # The rebase runs in the remote-op slot: check it before the user
        # edits a plan, not after.
        if self._remote_slot_busy(op_name):
            return
        commands = self._commands
        try:
            head_oid = self._queries.get_head_oid.execute()
            if not head_oid:
                self._log_panel.log_error("No HEAD — cannot rebase")
                return
            commits = self._queries.get_commit_range.execute(head_oid, target_oid)
            if not commits:
                self._log_panel.log("No commits to rebase")
                return
            dlg = InteractiveRebaseDialog(commits, target_label, parent=self)
            if dlg.exec() != InteractiveRebaseDialog.Accepted:
                return
            entries = dlg.result_entries()
            self._run_remote_op(
                op_name,
                lambda: commands.interactive_rebase.execute(target_oid, entries),
                commands=commands,
            )
        except Exception as e:
            self._log_panel.expand()
            self._log_panel.log_error(f"Interactive rebase — ERROR: {e}")

    def _on_merge_abort(self) -> None:
        try:
            self._commands.merge_abort.execute()
            self._log_panel.log("Merge aborted")
        except Exception as e:
            self._log_panel.expand()
            self._log_panel.log_error(f"Merge abort — ERROR: {e}")
        self._reload()

    def _on_rebase_abort(self) -> None:
        # The banner shows while the rebase still runs in the slot: a second git
        # on its state would lose this abort, or end the rebase behind its worker.
        if self._remote_slot_busy("Rebase abort"):
            return
        try:
            self._commands.rebase_abort.execute()
            self._log_panel.log("Rebase aborted")
        except Exception as e:
            self._log_panel.expand()
            self._log_panel.log_error(f"Rebase abort — ERROR: {e}")
        self._reload()

    def _on_merge_continue(self, msg: str) -> None:
        try:
            if self._queries.has_unresolved_conflicts.execute():
                self._log_panel.expand()
                self._log_panel.log_error("Resolve all conflicts and stage files first")
                return
            commit_msg = msg or self._queries.get_merge_msg.execute() or "Merge commit"
            self._commands.create_commit.execute(commit_msg)
            self._log_panel.log("Merge completed")
        except Exception as e:
            self._log_panel.expand()
            self._log_panel.log_error(f"Merge continue — ERROR: {e}")
        self._reload()

    def _on_rebase_continue(self, msg: str) -> None:
        if self._remote_slot_busy("Rebase continue"):  # see _on_rebase_abort
            return
        try:
            if self._queries.has_unresolved_conflicts.execute():
                self._log_panel.expand()
                self._log_panel.log_error("Resolve all conflicts and stage files first")
                return
            self._commands.rebase_continue.execute(msg)
            self._log_panel.log("Rebase continued")
        except Exception as e:
            self._log_panel.expand()
            self._log_panel.log_error(f"Rebase continue — ERROR: {e}")
        self._reload()
