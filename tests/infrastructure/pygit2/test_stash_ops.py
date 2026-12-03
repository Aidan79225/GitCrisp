"""StashOps mixin — applying and dropping a stash entry other than the newest."""

from __future__ import annotations

import subprocess
from pathlib import Path

from git_gui.infrastructure.pygit2 import Pygit2Repository


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _stash_subjects(repo: Path) -> list[str]:
    """The stash entries, newest first, as git's own `stash list` shows them."""
    lines = _git(repo, "stash", "list", "--format=%gs").splitlines()
    return [line.split(": ", 1)[1] for line in lines]


def test_apply_stash_applies_the_chosen_entry_and_keeps_every_entry(repo_path):
    impl = Pygit2Repository(str(repo_path))
    (repo_path / "README.md").write_text("older edit\n")
    impl.stash("older")
    (repo_path / "newer.txt").write_text("newer file\n")
    impl.stash("newer")
    assert _stash_subjects(repo_path) == ["newer", "older"]

    impl.apply_stash(1)

    assert (repo_path / "README.md").read_text() == "older edit\n"
    assert not (repo_path / "newer.txt").exists()
    assert _stash_subjects(repo_path) == ["newer", "older"]


def test_drop_stash_removes_exactly_the_chosen_entry_and_leaves_the_tree_alone(repo_path):
    impl = Pygit2Repository(str(repo_path))
    for name in ("a", "b", "c"):
        (repo_path / f"{name}.txt").write_text(f"{name}\n")
        impl.stash(name)
    oid_of = {n: _git(repo_path, "rev-parse", f"stash@{{{i}}}") for i, n in enumerate("cba")}
    (repo_path / "README.md").write_text("work in progress\n")
    (repo_path / "scratch.txt").write_text("untracked\n")
    status_before = _git(repo_path, "status", "--porcelain")

    impl.drop_stash(1)

    assert _stash_subjects(repo_path) == ["c", "a"]
    assert _git(repo_path, "rev-parse", "stash@{0}") == oid_of["c"]
    assert _git(repo_path, "rev-parse", "stash@{1}") == oid_of["a"]
    assert _git(repo_path, "status", "--porcelain") == status_before
    assert (repo_path / "README.md").read_text() == "work in progress\n"
