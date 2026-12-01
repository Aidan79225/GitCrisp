"""BranchOps mixin — resilience against dangling/unresolvable refs."""

from __future__ import annotations

import subprocess
import threading
import time
from pathlib import Path

import pygit2
import pytest

from git_gui.domain.ports import RemoteOperationCancelled
from git_gui.infrastructure.pygit2 import Pygit2Repository


@pytest.fixture
def repo_with_dangling_remote_ref(tmp_path):
    """Repo whose packed-refs enumerate a remote ref that fails to resolve.

    Mirrors a real-world directory/file (D/F) conflict: both
    ``refs/remotes/origin/beta`` and ``refs/remotes/origin/beta/2.68.0`` are
    packed, so libgit2 *lists* the names but ``branches.remote[name]`` raises
    ``KeyError``. This reproduced the bug where a single bad ref aborted
    ``get_branches()``, killing the graph + sidebar worker and leaving the
    repo rendering empty.
    """
    p = tmp_path / "main"
    p.mkdir()
    repo = pygit2.init_repository(str(p), initial_head="master")
    repo.config["user.name"] = "T"
    repo.config["user.email"] = "t@e.com"
    sig = pygit2.Signature("T", "t@e.com")
    (p / "a.txt").write_text("hi\n")
    repo.index.add("a.txt")
    repo.index.write()
    tree = repo.index.write_tree()
    oid = repo.create_commit("refs/heads/master", sig, sig, "init", tree, [])
    (Path(repo.path) / "packed-refs").write_text(
        "# pack-refs with: peeled fully-peeled sorted \n"
        f"{oid} refs/remotes/origin/beta\n"
        f"{oid} refs/remotes/origin/beta/2.68.0\n"
    )
    return p


def test_get_branches_skips_unresolvable_remote_refs(repo_with_dangling_remote_ref):
    impl = Pygit2Repository(str(repo_with_dangling_remote_ref))

    # Must not raise despite the dangling packed remote refs.
    branches = impl.get_branches()

    names = {b.name for b in branches}
    # The resolvable local branch is still returned — the bad remote refs are
    # skipped rather than aborting the whole enumeration.
    assert "master" in names


# ── checkout of a branch held by another worktree ───────────────────────────


def _git(cwd, *args) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


@pytest.fixture
def repo_with_feat_in_a_linked_worktree(tmp_path):
    """Main worktree on a clean ``master``; ``feat`` is checked out in a
    linked worktree and differs from master in a.txt and only_feat.txt."""
    main = tmp_path / "main"
    main.mkdir()
    _git(main, "init", "-q", "-b", "master")
    _git(main, "config", "user.email", "t@t")
    _git(main, "config", "user.name", "t")
    (main / "a.txt").write_text("master\n")
    _git(main, "add", ".")
    _git(main, "commit", "-q", "-m", "init")
    wt = tmp_path / "wt"
    _git(main, "worktree", "add", "-q", "-b", "feat", str(wt))
    (wt / "a.txt").write_text("feat\n")
    (wt / "only_feat.txt").write_text("feat\n")
    _git(wt, "add", ".")
    _git(wt, "commit", "-q", "-m", "feat work")
    return main


def test_checkout_of_a_branch_held_by_another_worktree_leaves_the_tree_alone(
    repo_with_feat_in_a_linked_worktree,
):
    main = repo_with_feat_in_a_linked_worktree
    impl = Pygit2Repository(str(main))

    with pytest.raises(RuntimeError, match="already used by worktree at"):
        impl.checkout("feat")

    assert _git(main, "status", "--porcelain") == ""
    assert (main / "a.txt").read_text() == "master\n"
    assert _git(main, "symbolic-ref", "HEAD").strip() == "refs/heads/master"


def test_checkout_of_the_current_branch_still_succeeds(repo_with_feat_in_a_linked_worktree):
    impl = Pygit2Repository(str(repo_with_feat_in_a_linked_worktree))

    impl.checkout("master")

    assert impl.repo_state().head_branch == "master"


# ── remote branches of a clone ──────────────────────────────────────────────


@pytest.fixture
def clone_with_a_feature_branch(tmp_path):
    """A clone, so it has the ``origin/HEAD`` symref, of a repo whose
    ``feature`` branch changes f.txt."""
    src = tmp_path / "src"
    src.mkdir()
    _git(src, "init", "-q", "-b", "master")
    _git(src, "config", "user.email", "t@t")
    _git(src, "config", "user.name", "t")
    (src / "f.txt").write_text("master\n")
    _git(src, "add", ".")
    _git(src, "commit", "-q", "-m", "init")
    _git(src, "checkout", "-q", "-b", "feature")
    (src / "f.txt").write_text("feature\n")
    _git(src, "commit", "-q", "-am", "feature work")
    _git(src, "checkout", "-q", "master")
    clone = tmp_path / "clone"
    _git(tmp_path, "clone", "-q", str(src), str(clone))
    return clone


def test_get_branches_leaves_out_the_remote_head_symref(clone_with_a_feature_branch):
    branches = Pygit2Repository(str(clone_with_a_feature_branch)).get_branches()

    assert sorted(b.name for b in branches if b.is_remote) == ["origin/feature", "origin/master"]


def test_a_refused_remote_checkout_leaves_no_local_branch_behind(clone_with_a_feature_branch):
    clone = clone_with_a_feature_branch
    (clone / "f.txt").write_text("uncommitted edit\n")
    impl = Pygit2Repository(str(clone))

    with pytest.raises(pygit2.GitError):
        impl.checkout_remote_branch("origin/feature")

    assert _git(clone, "branch", "--list", "feature") == ""


def test_remote_checkout_switches_to_a_local_branch_tracking_it(clone_with_a_feature_branch):
    clone = clone_with_a_feature_branch

    Pygit2Repository(str(clone)).checkout_remote_branch("origin/feature")

    assert _git(clone, "rev-parse", "--abbrev-ref", "HEAD@{upstream}").strip() == "origin/feature"
    assert _git(clone, "symbolic-ref", "--short", "HEAD").strip() == "feature"


# ── deleting a branch on a remote that stalls ───────────────────────────────


@pytest.fixture
def clone_whose_remote_stalls_on_push(tmp_path):
    """A clone of a bare remote with a ``feature`` branch, whose pre-receive
    hook touches the returned marker file and then hangs, as a stalled
    connection would."""
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "master", str(remote))
    src = tmp_path / "src"
    _git(tmp_path, "clone", "-q", str(remote), str(src))
    _git(src, "config", "user.email", "t@t")
    _git(src, "config", "user.name", "t")
    (src / "f.txt").write_text("hi\n")
    _git(src, "add", ".")
    _git(src, "commit", "-q", "-m", "init")
    _git(src, "push", "-q", "origin", "HEAD:master", "HEAD:feature")
    marker = tmp_path / "push-started"
    hooks = tmp_path / "remote-hooks"
    hooks.mkdir()
    hook = hooks / "pre-receive"
    hook.write_text(f"#!/bin/sh\ntouch '{marker.as_posix()}'\nsleep 30\n", newline="\n")
    hook.chmod(0o755)
    _git(remote, "config", "core.hooksPath", hooks.as_posix())
    return src, remote, marker


def test_cancel_stops_a_remote_branch_delete_and_keeps_the_branch(
    clone_whose_remote_stalls_on_push,
):
    clone, remote, marker = clone_whose_remote_stalls_on_push
    impl = Pygit2Repository(str(clone))
    outcome: dict = {}

    def _delete() -> None:
        try:
            impl.delete_remote_branch("origin", "feature")
        except Exception as e:  # whatever it raises is the outcome
            outcome["exc"] = e

    worker = threading.Thread(target=_delete, daemon=True)
    worker.start()
    deadline = time.monotonic() + 15
    while not marker.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert marker.exists(), "the push never reached the remote"

    impl.cancel_remote_op()
    worker.join(timeout=10)

    assert not worker.is_alive(), "Cancel did not stop the delete"
    assert isinstance(outcome.get("exc"), RemoteOperationCancelled)
    assert _git(remote, "branch", "--list", "feature").strip() == "feature"


# ── checking out a commit ───────────────────────────────────────────────────


@pytest.fixture
def repo_with_two_commits(tmp_path):
    """A repo on ``master`` whose second commit changes a.txt and adds b.txt.

    Returns (path, first_oid, second_oid).
    """
    main = tmp_path / "main"
    main.mkdir()
    _git(main, "init", "-q", "-b", "master")
    _git(main, "config", "user.email", "t@t")
    _git(main, "config", "user.name", "t")
    (main / "a.txt").write_text("one\n")
    _git(main, "add", ".")
    _git(main, "commit", "-q", "-m", "first")
    first = _git(main, "rev-parse", "HEAD").strip()
    (main / "a.txt").write_text("two\n")
    (main / "b.txt").write_text("added later\n")
    _git(main, "add", ".")
    _git(main, "commit", "-q", "-m", "second")
    return main, first, _git(main, "rev-parse", "HEAD").strip()


def test_checkout_commit_detaches_head_at_that_commit_and_restores_its_files(
    repo_with_two_commits,
):
    main, first, _second = repo_with_two_commits

    Pygit2Repository(str(main)).checkout_commit(first)

    assert _git(main, "rev-parse", "HEAD").strip() == first
    detached = subprocess.run(
        ["git", "symbolic-ref", "-q", "HEAD"], cwd=main, capture_output=True, text=True
    )
    assert detached.returncode != 0, "HEAD still names a branch"
    assert (main / "a.txt").read_text() == "one\n"
    assert not (main / "b.txt").exists()
    assert _git(main, "status", "--porcelain") == ""


# ── deleting a branch on a remote ───────────────────────────────────────────


@pytest.fixture
def clone_of_a_remote_with_three_branches(tmp_path):
    """A clone checked out on ``master`` whose bare remote also holds ``feature``
    and ``other``, neither of which exists locally. The remote is named
    ``upstream`` so that a writer hardcoding ``origin`` cannot pass.
    Returns (clone, remote)."""
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "master", str(remote))
    src = tmp_path / "src"
    _git(tmp_path, "clone", "-q", "-o", "upstream", str(remote), str(src))
    _git(src, "config", "user.email", "t@t")
    _git(src, "config", "user.name", "t")
    (src / "f.txt").write_text("hi\n")
    _git(src, "add", ".")
    _git(src, "commit", "-q", "-m", "init")
    _git(src, "push", "-q", "upstream", "HEAD:master", "HEAD:feature", "HEAD:other")
    return src, remote


def test_delete_remote_branch_removes_only_that_branch_from_the_remote(
    clone_of_a_remote_with_three_branches,
):
    clone, remote = clone_of_a_remote_with_three_branches

    Pygit2Repository(str(clone)).delete_remote_branch("upstream", "feature")

    heads = _git(remote, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()
    assert heads == ["master", "other"]
