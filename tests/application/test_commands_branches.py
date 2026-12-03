from unittest.mock import MagicMock

from git_gui.application.commands import (
    CheckoutCommit,
    CheckoutRemoteBranch,
    DeleteRemoteBranch,
    RenameBranch,
    ResetBranchToRef,
    SetBranchUpstream,
    UnsetBranchUpstream,
)
from git_gui.domain.ports import IRepositoryWriter


def _writer():
    return MagicMock(spec=IRepositoryWriter)


def test_set_branch_upstream():
    w = MagicMock()
    SetBranchUpstream(w).execute("feature", "origin/feature")
    w.set_branch_upstream.assert_called_once_with("feature", "origin/feature")


def test_unset_branch_upstream():
    w = MagicMock()
    UnsetBranchUpstream(w).execute("feature")
    w.unset_branch_upstream.assert_called_once_with("feature")


def test_rename_branch():
    w = MagicMock()
    RenameBranch(w).execute("old", "new")
    w.rename_branch.assert_called_once_with("old", "new")


def test_reset_branch_to_ref():
    w = MagicMock()
    ResetBranchToRef(w).execute("feature", "origin/feature")
    w.reset_branch_to_ref.assert_called_once_with("feature", "origin/feature")


def test_checkout_commit_passes_oid():
    w = _writer()
    CheckoutCommit(w).execute("deadbeef")
    w.checkout_commit.assert_called_once_with("deadbeef")


def test_checkout_remote_branch_passes_remote_branch():
    w = _writer()
    CheckoutRemoteBranch(w).execute("origin/feature/remote")
    w.checkout_remote_branch.assert_called_once_with("origin/feature/remote")


def test_delete_remote_branch_passes_remote_then_branch():
    w = _writer()
    DeleteRemoteBranch(w).execute("origin", "feature/stale")
    w.delete_remote_branch.assert_called_once_with("origin", "feature/stale")
