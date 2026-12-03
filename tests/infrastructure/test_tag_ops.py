"""TagOps: reading local tags and listing a remote's tags."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pygit2
import pytest

from git_gui.infrastructure.pygit2 import Pygit2Repository


def test_an_annotated_tag_of_a_tree_does_not_hide_the_other_tags(repo_path):
    # git.git's junio-gpg-pub tags a blob and linux's v2.6.11-tree a tree.
    raw = pygit2.Repository(str(repo_path))
    head = raw.head.peel(pygit2.Commit)
    sig = pygit2.Signature("Tagger", "tagger@example.com")
    raw.create_tag("tree-tag", head.tree_id, pygit2.GIT_OBJECT_TREE, sig, "a tree")
    raw.create_tag("v1", head.id, pygit2.GIT_OBJECT_COMMIT, sig, "release")

    tags = Pygit2Repository(str(repo_path)).get_tags()

    assert [(t.name, t.target_oid) for t in tags] == [("v1", str(head.id))]


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


@pytest.fixture
def with_origin(repo_path: Path, tmp_path: Path) -> Path:
    """repo_path with an empty bare repository as `origin`."""
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", str(remote))
    _git(repo_path, "remote", "add", "origin", str(remote))
    return repo_path


def test_a_non_ascii_remote_tag_does_not_hide_the_others(with_origin):
    # git prints "Ł" as UTF-8, which neither cp1252 nor cp950 can decode.
    _git(with_origin, "tag", "v1.0")
    _git(with_origin, "tag", "Łódź")
    _git(with_origin, "push", "-q", "origin", "--tags")

    tags = Pygit2Repository(str(with_origin)).get_remote_tags("origin")

    assert sorted(tags) == ["v1.0", "Łódź"]


# ── pushing and deleting tags on a remote ───────────────────────────────────


def _git_out(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _tags_of(repo: Path) -> dict[str, str]:
    """Every tag of ``repo`` as {name: object id}, read from the repository itself."""
    out = _git_out(repo, "for-each-ref", "--format=%(refname:strip=2) %(objectname)", "refs/tags")
    return dict(line.split(" ") for line in out.splitlines())


@pytest.fixture
def with_two_local_tags(with_origin: Path) -> Path:
    """with_origin, its remote renamed ``upstream`` so that a writer hardcoding
    ``origin`` cannot pass, plus an annotated ``v1`` and a lightweight ``v2``,
    on two commits."""
    _git(with_origin, "remote", "rename", "origin", "upstream")
    _git(with_origin, "tag", "-a", "v1", "-m", "release one")
    (with_origin / "next.txt").write_text("next\n")
    _git(with_origin, "add", ".")
    _git(with_origin, "commit", "-q", "-m", "next")
    _git(with_origin, "tag", "v2")
    return with_origin


def test_push_tag_publishes_that_tag_and_only_that_tag(with_two_local_tags, tmp_path):
    local = with_two_local_tags
    remote = tmp_path / "remote.git"

    Pygit2Repository(str(local)).push_tag("upstream", "v1")

    assert _tags_of(remote) == {"v1": _tags_of(local)["v1"]}


def test_delete_remote_tag_removes_that_tag_and_keeps_the_other_remote_tags(
    with_two_local_tags, tmp_path
):
    local = with_two_local_tags
    remote = tmp_path / "remote.git"
    _git(local, "push", "-q", "upstream", "--tags")

    Pygit2Repository(str(local)).delete_remote_tag("upstream", "v1")

    assert _tags_of(remote) == {"v2": _tags_of(local)["v2"]}
    assert "v1" in _tags_of(local), "only the remote copy should go"
