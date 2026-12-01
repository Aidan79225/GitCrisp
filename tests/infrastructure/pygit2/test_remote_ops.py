"""RemoteOps mixin — force push and fetch-all against real local remotes."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from git_gui.infrastructure.pygit2 import Pygit2Repository


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _clone(remote: Path, into: Path, remote_name: str = "origin") -> Path:
    _git(into.parent, "clone", "-q", "-o", remote_name, str(remote), str(into))
    _git(into, "config", "user.email", "t@t")
    _git(into, "config", "user.name", "t")
    return into


def _commit(repo: Path, name: str, text: str, message: str) -> str:
    (repo / name).write_text(text)
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _bare(path: Path) -> Path:
    _git(path.parent, "init", "-q", "--bare", "-b", "master", str(path))
    return path


def _branches(repo: Path, namespace: str) -> list[str]:
    names = _git(repo, "for-each-ref", "--format=%(refname:strip=2)", namespace).split()
    return [n for n in names if not n.endswith("/HEAD")]


# ── force push ──────────────────────────────────────────────────────────────

REMOTE = "upstream"
BRANCH = "topic"


@pytest.fixture
def clone_that_published_two_commits(tmp_path):
    """A clone whose ``topic`` and ``upstream/topic`` agree on two commits.

    The remote is called ``upstream`` and the branch ``topic``, so a writer that
    hardcodes ``origin`` or ``master`` cannot pass.
    """
    remote = _bare(tmp_path / "remote.git")
    clone = _clone(remote, tmp_path / "clone", REMOTE)
    _git(clone, "checkout", "-q", "-b", BRANCH)
    _commit(clone, "f.txt", "one\n", "one")
    _commit(clone, "f.txt", "two\n", "two")
    _git(clone, "push", "-q", REMOTE, BRANCH)
    return clone, remote


def _rewrite_last_commit(clone: Path) -> str:
    _git(clone, "reset", "-q", "--hard", "HEAD~1")
    return _commit(clone, "f.txt", "two, rewritten\n", "two, rewritten")


def test_force_push_replaces_a_remote_branch_the_clone_has_rewritten(
    clone_that_published_two_commits,
):
    clone, remote = clone_that_published_two_commits
    rewritten = _rewrite_last_commit(clone)
    plain = subprocess.run(
        ["git", "-C", str(clone), "push", REMOTE, BRANCH], capture_output=True, text=True
    )
    assert plain.returncode != 0, "a plain push should be rejected as non-fast-forward"
    assert _git(remote, "rev-parse", BRANCH) != rewritten

    Pygit2Repository(str(clone)).force_push(REMOTE, BRANCH)

    assert _git(remote, "rev-parse", BRANCH) == rewritten


def test_force_push_refuses_to_overwrite_a_commit_the_clone_never_fetched(
    clone_that_published_two_commits, tmp_path
):
    clone, remote = clone_that_published_two_commits
    colleague = _clone(remote, tmp_path / "colleague", REMOTE)
    _git(colleague, "checkout", "-q", "-b", BRANCH, f"{REMOTE}/{BRANCH}")
    theirs = _commit(colleague, "g.txt", "their work\n", "their work")
    _git(colleague, "push", "-q", REMOTE, BRANCH)
    _rewrite_last_commit(clone)

    with pytest.raises(RuntimeError):
        Pygit2Repository(str(clone)).force_push(REMOTE, BRANCH)

    assert _git(remote, "rev-parse", BRANCH) == theirs


# ── fetch --all --prune ─────────────────────────────────────────────────────


@pytest.fixture
def clone_with_two_remotes_that_changed(tmp_path):
    """A clone of ``origin`` that also has the remote ``second``.

    The clone has fetched both, then each remote deleted its ``old-*`` branch and
    gained a ``new-*`` one, which the clone has not seen. Returns the clone.
    """
    seed_remote = _bare(tmp_path / "origin.git")
    second = _bare(tmp_path / "second.git")
    seed = _clone(seed_remote, tmp_path / "seed")
    _commit(seed, "f.txt", "hi\n", "init")
    _git(seed, "remote", "add", "second", str(second))
    for remote, tag in (("origin", "o"), ("second", "s")):
        _git(seed, "push", "-q", remote, "HEAD:refs/heads/master", f"HEAD:refs/heads/old-{tag}")

    clone = _clone(seed_remote, tmp_path / "clone")
    _git(clone, "remote", "add", "second", str(second))
    _git(clone, "fetch", "-q", "--all")
    assert "second/old-s" in _branches(clone, "refs/remotes/second")  # the precondition

    for remote, path, tag in (("origin", seed_remote, "o"), ("second", second, "s")):
        _git(path, "branch", "-q", "-D", f"old-{tag}")
        _git(seed, "push", "-q", remote, f"HEAD:refs/heads/new-{tag}")
    return clone


def test_fetch_all_prune_updates_every_remote_and_drops_branches_deleted_there(
    clone_with_two_remotes_that_changed,
):
    clone = clone_with_two_remotes_that_changed

    Pygit2Repository(str(clone)).fetch_all_prune()

    assert _branches(clone, "refs/remotes/origin") == ["origin/master", "origin/new-o"]
    assert _branches(clone, "refs/remotes/second") == ["second/master", "second/new-s"]
