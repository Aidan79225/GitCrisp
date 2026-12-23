"""The conflict check, driven through the real window and checked on disk."""

from __future__ import annotations

import subprocess

from PySide6.QtWidgets import QDialog

from git_gui.presentation.dialogs.conflict_dialog import ConflictDialog
from tests.e2e.conftest import TIMEOUT, write_commit


def _git(repo_dir, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo_dir), *args], check=True, capture_output=True, text=True
    ).stdout


def _on_disk(repo_dir) -> tuple[str, ...]:
    """HEAD and what it names, every ref, the status, and whether a rebase is under way."""
    return (
        _git(repo_dir, "symbolic-ref", "HEAD"),
        _git(repo_dir, "show-ref"),
        _git(repo_dir, "status", "--porcelain=v2", "--branch"),
        str((repo_dir / ".git" / "rebase-merge").exists()),
    )


def test_cancelling_an_expected_conflict_leaves_the_branch_alone(
    qtbot, make_repo, make_window, monkeypatch
):
    repo_dir = make_repo("repo")
    _git(repo_dir, "switch", "-q", "-c", "clash")
    write_commit(repo_dir, "file0.txt", "theirs\n", "Change on clash")
    _git(repo_dir, "switch", "-q", "master")
    write_commit(repo_dir, "file0.txt", "ours\n", "Change on master")
    before = _on_disk(repo_dir)

    asked: list[str] = []

    def cancel(dialog: ConflictDialog) -> int:
        asked.append(dialog.windowTitle())
        return QDialog.Rejected

    monkeypatch.setattr(ConflictDialog, "exec", cancel)
    window = make_window(repo_dir)

    window._sidebar.branch_rebase_requested.emit("clash")
    qtbot.waitUntil(lambda: bool(asked) and not window._remote_running, timeout=TIMEOUT)

    assert len(asked) == 1
    assert _on_disk(repo_dir) == before
