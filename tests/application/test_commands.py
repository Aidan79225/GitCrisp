from datetime import datetime
from unittest.mock import MagicMock

from git_gui.application.commands import (
    AmendCommit,
    ApplyStash,
    CancelRemoteOp,
    Checkout,
    CreateBranch,
    CreateCommit,
    CreateTag,
    DeleteBranch,
    DeleteRemoteTag,
    DeleteTag,
    DiscardFile,
    DiscardHunk,
    DropStash,
    Fetch,
    FetchAllPrune,
    ForcePush,
    Merge,
    PopStash,
    Pull,
    Push,
    PushTag,
    Rebase,
    SetIdentity,
    StageFiles,
    StageHunk,
    Stash,
    UnstageFiles,
    UnstageHunk,
)
from git_gui.domain.entities import Branch, Commit
from git_gui.domain.ports import IRepositoryWriter


def _writer():
    return MagicMock(spec=IRepositoryWriter)


def _make_commit():
    return Commit(oid="abc", message="msg", author="A", timestamp=datetime.now(), parents=[])


def test_stage_files():
    w = _writer()
    StageFiles(w).execute(["a.py", "b.py"])
    w.stage.assert_called_once_with(["a.py", "b.py"])


def test_unstage_files():
    w = _writer()
    UnstageFiles(w).execute(["a.py"])
    w.unstage.assert_called_once_with(["a.py"])


def test_create_commit():
    w = _writer()
    w.commit.return_value = _make_commit()
    result = CreateCommit(w).execute("feat: add thing")
    w.commit.assert_called_once_with("feat: add thing")
    assert result.oid == "abc"


def test_amend_commit():
    w = _writer()
    w.amend_commit.return_value = _make_commit()
    result = AmendCommit(w).execute("fix: reworded subject")
    w.amend_commit.assert_called_once_with("fix: reworded subject")
    assert result.oid == "abc"


def test_checkout():
    w = _writer()
    Checkout(w).execute("feature/x")
    w.checkout.assert_called_once_with("feature/x")


def test_create_branch():
    w = _writer()
    w.create_branch.return_value = Branch("new", False, False, "abc")
    result = CreateBranch(w).execute("new", "abc")
    w.create_branch.assert_called_once_with("new", "abc")
    assert result.name == "new"


def test_delete_branch():
    w = _writer()
    DeleteBranch(w).execute("old")
    w.delete_branch.assert_called_once_with("old")


def test_merge():
    w = _writer()
    Merge(w).execute("feature/x")
    from git_gui.domain.entities import MergeStrategy

    w.merge.assert_called_once_with("feature/x", MergeStrategy.ALLOW_FF, None)


def test_rebase():
    w = _writer()
    Rebase(w).execute("main")
    w.rebase.assert_called_once_with("main")


def test_push():
    w = _writer()
    Push(w).execute("origin", "main")
    w.push.assert_called_once_with("origin", "main")


def test_pull():
    w = _writer()
    Pull(w).execute("origin", "main")
    w.pull.assert_called_once_with("origin", "main")


def test_fetch():
    w = _writer()
    Fetch(w).execute("origin")
    w.fetch.assert_called_once_with("origin")


def test_stash():
    w = _writer()
    Stash(w).execute("WIP: save")
    w.stash.assert_called_once_with("WIP: save")


def test_pop_stash():
    w = _writer()
    PopStash(w).execute(0)
    w.pop_stash.assert_called_once_with(0)


def test_set_identity_passes_name_email_and_scope_in_order():
    w = _writer()
    SetIdentity(w).execute("Ada Lovelace", "ada@example.test", True)
    w.set_identity.assert_called_once_with("Ada Lovelace", "ada@example.test", True)


def test_create_tag_passes_name_oid_and_message_in_order():
    w = _writer()
    CreateTag(w).execute("v1.2.3", "c0ffee", "release notes")
    w.create_tag.assert_called_once_with("v1.2.3", "c0ffee", "release notes")


def test_delete_tag_passes_name():
    w = _writer()
    DeleteTag(w).execute("v9.9.9")
    w.delete_tag.assert_called_once_with("v9.9.9")


def test_push_tag_passes_remote_then_name():
    w = _writer()
    PushTag(w).execute("upstream", "v2.0.0")
    w.push_tag.assert_called_once_with("upstream", "v2.0.0")


def test_delete_remote_tag_passes_remote_then_name():
    w = _writer()
    DeleteRemoteTag(w).execute("mirror", "v3.1.4")
    w.delete_remote_tag.assert_called_once_with("mirror", "v3.1.4")


def test_force_push_passes_remote_then_branch():
    w = _writer()
    ForcePush(w).execute("fork", "topic/force")
    w.force_push.assert_called_once_with("fork", "topic/force")


def test_fetch_all_prune_calls_writer_once():
    w = _writer()
    FetchAllPrune(w).execute()
    w.fetch_all_prune.assert_called_once_with()


def test_cancel_remote_op_calls_writer_once():
    w = _writer()
    CancelRemoteOp(w).execute()
    w.cancel_remote_op.assert_called_once_with()


def test_apply_stash_passes_index():
    w = _writer()
    ApplyStash(w).execute(3)
    w.apply_stash.assert_called_once_with(3)


def test_drop_stash_passes_index():
    w = _writer()
    DropStash(w).execute(4)
    w.drop_stash.assert_called_once_with(4)


def test_stage_hunk_passes_path_then_header():
    w = _writer()
    StageHunk(w).execute("src/stage.py", "@@ -1,2 +3,4 @@")
    w.stage_hunk.assert_called_once_with("src/stage.py", "@@ -1,2 +3,4 @@")


def test_unstage_hunk_passes_path_then_header():
    w = _writer()
    UnstageHunk(w).execute("src/unstage.py", "@@ -5,6 +7,8 @@")
    w.unstage_hunk.assert_called_once_with("src/unstage.py", "@@ -5,6 +7,8 @@")


def test_discard_file_passes_path():
    w = _writer()
    DiscardFile(w).execute("docs/discard-me.md")
    w.discard_file.assert_called_once_with("docs/discard-me.md")


def test_discard_hunk_passes_path_then_header():
    w = _writer()
    DiscardHunk(w).execute("src/discard.py", "@@ -9,1 +9,2 @@")
    w.discard_hunk.assert_called_once_with("src/discard.py", "@@ -9,1 +9,2 @@")


from git_gui.application.commands import MergeCommit, RebaseOntoCommit


class _FakeMergeCommitWriter:
    def __init__(self):
        self.merge_commit_called = None
        self.rebase_onto_commit_called = None

    def merge_commit(self, oid, strategy=None, message=None):
        self.merge_commit_called = oid

    def rebase_onto_commit(self, oid):
        self.rebase_onto_commit_called = oid


def test_merge_commit_passes_oid():
    w = _FakeMergeCommitWriter()
    MergeCommit(w).execute("abcdef1234")
    assert w.merge_commit_called == "abcdef1234"


def test_rebase_onto_commit_passes_oid():
    w = _FakeMergeCommitWriter()
    RebaseOntoCommit(w).execute("abcdef1234")
    assert w.rebase_onto_commit_called == "abcdef1234"


from git_gui.domain.entities import MergeStrategy


class _FakeStrategyWriter:
    def __init__(self):
        self.merge_args = None
        self.merge_commit_args = None

    def merge(self, branch, strategy=None, message=None):
        self.merge_args = (branch, strategy, message)

    def merge_commit(self, oid, strategy=None, message=None):
        self.merge_commit_args = (oid, strategy, message)


def test_merge_passes_strategy_and_message():
    w = _FakeStrategyWriter()
    Merge(w).execute("feature", strategy=MergeStrategy.NO_FF, message="custom")
    assert w.merge_args == ("feature", MergeStrategy.NO_FF, "custom")


def test_merge_commit_passes_strategy_and_message():
    w = _FakeStrategyWriter()
    MergeCommit(w).execute("abc123", strategy=MergeStrategy.FF_ONLY, message=None)
    assert w.merge_commit_args == ("abc123", MergeStrategy.FF_ONLY, None)


from git_gui.application.commands import MergeAbort, RebaseAbort, RebaseContinue


class _FakeAbortWriter:
    def __init__(self):
        self.merge_abort_called = False
        self.rebase_abort_called = False
        self.rebase_continue_called = False

    def merge_abort(self):
        self.merge_abort_called = True

    def rebase_abort(self):
        self.rebase_abort_called = True

    def rebase_continue(self, message=""):
        self.rebase_continue_called = True


def test_merge_abort_delegates():
    w = _FakeAbortWriter()
    MergeAbort(w).execute()
    assert w.merge_abort_called


def test_rebase_abort_delegates():
    w = _FakeAbortWriter()
    RebaseAbort(w).execute()
    assert w.rebase_abort_called


def test_rebase_continue_delegates():
    w = _FakeAbortWriter()
    RebaseContinue(w).execute()
    assert w.rebase_continue_called


from git_gui.application.commands import InteractiveRebase
from git_gui.domain.entities import RebaseAction


class _FakeInteractiveRebaseWriter:
    def __init__(self):
        self.called_with = None

    def interactive_rebase(self, target_oid, entries):
        self.called_with = (target_oid, entries)


def test_interactive_rebase_delegates():
    w = _FakeInteractiveRebaseWriter()
    entries = [(RebaseAction.PICK, "abc"), (RebaseAction.SQUASH, "def")]
    InteractiveRebase(w).execute("target123", entries)
    assert w.called_with == ("target123", entries)


def test_delete_remote_branches_delegates():
    from unittest.mock import MagicMock

    from git_gui.application.commands import DeleteRemoteBranches

    w = MagicMock()
    w.delete_remote_branches.return_value = ["result"]
    cmd = DeleteRemoteBranches(w)
    out = cmd.execute("origin", ["a", "b"])
    w.delete_remote_branches.assert_called_once_with("origin", ["a", "b"])
    assert out == ["result"]
