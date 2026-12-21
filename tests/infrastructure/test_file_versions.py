"""The bytes of one file on both sides of a commit, for previews of binary files."""

from pathlib import Path

import pygit2

from git_gui.domain.entities import FileVersion, FileVersions
from git_gui.infrastructure.pygit2 import Pygit2Repository

_LIMIT = 1024


def _commit(impl: Pygit2Repository, name: str, data: bytes | None, mode=None) -> str:
    """Commit *name* holding *data* on top of HEAD; ``None`` deletes it."""
    repo = impl._repo
    builder = repo.TreeBuilder(repo.head.peel(pygit2.Commit).tree)
    if data is None:
        builder.remove(name)
    else:
        builder.insert(name, repo.create_blob(data), mode or pygit2.GIT_FILEMODE_BLOB)
    sig = repo.default_signature
    oid = repo.create_commit("HEAD", sig, sig, name, builder.write(), [repo.head.target])
    return str(oid)


def test_an_added_file_has_only_the_new_side(repo_path: Path):
    impl = Pygit2Repository(str(repo_path))
    oid = _commit(impl, "logo.png", b"one")

    assert impl.get_file_versions(oid, "logo.png", _LIMIT) == FileVersions(
        old=None, new=FileVersion(size=3, data=b"one")
    )


def test_a_modified_file_has_both_sides(repo_path: Path):
    impl = Pygit2Repository(str(repo_path))
    _commit(impl, "logo.png", b"one")
    oid = _commit(impl, "logo.png", b"three")

    assert impl.get_file_versions(oid, "logo.png", _LIMIT) == FileVersions(
        old=FileVersion(size=3, data=b"one"), new=FileVersion(size=5, data=b"three")
    )


def test_a_deleted_file_has_only_the_old_side(repo_path: Path):
    impl = Pygit2Repository(str(repo_path))
    _commit(impl, "logo.png", b"one")
    oid = _commit(impl, "logo.png", None)

    assert impl.get_file_versions(oid, "logo.png", _LIMIT) == FileVersions(
        old=FileVersion(size=3, data=b"one"), new=None
    )


def test_a_side_over_the_limit_reports_its_size_without_the_bytes(repo_path: Path):
    impl = Pygit2Repository(str(repo_path))
    oid = _commit(impl, "big.png", b"x" * 11)

    assert impl.get_file_versions(oid, "big.png", 10).new == FileVersion(size=11, data=None)


def test_a_root_commit_shows_its_files_as_added(repo_path: Path):
    impl = Pygit2Repository(str(repo_path))
    root = str(impl._repo.head.target)

    versions = impl.get_file_versions(root, "README.md", _LIMIT)

    assert versions.old is None
    assert versions.new is not None


def test_a_type_change_takes_each_side_from_its_own_delta(repo_path: Path):
    impl = Pygit2Repository(str(repo_path))
    _commit(impl, "logo.png", b"picture")
    oid = _commit(impl, "logo.png", b"other.png", mode=pygit2.GIT_FILEMODE_LINK)

    assert impl.get_file_versions(oid, "logo.png", _LIMIT) == FileVersions(
        old=FileVersion(size=7, data=b"picture"), new=FileVersion(size=9, data=b"other.png")
    )


def test_a_submodule_has_no_bytes_on_either_side(repo_path: Path):
    impl = Pygit2Repository(str(repo_path))
    repo = impl._repo
    builder = repo.TreeBuilder(repo.head.peel(pygit2.Commit).tree)
    builder.insert("sub.png", repo.head.target, pygit2.GIT_FILEMODE_COMMIT)
    sig = repo.default_signature
    oid = repo.create_commit("HEAD", sig, sig, "sub", builder.write(), [repo.head.target])

    assert impl.get_file_versions(str(oid), "sub.png", _LIMIT) == FileVersions(None, None)


def test_a_file_the_commit_did_not_touch_has_neither_side(repo_path: Path):
    impl = Pygit2Repository(str(repo_path))
    oid = _commit(impl, "logo.png", b"one")

    assert impl.get_file_versions(oid, "README.md", _LIMIT) == FileVersions(None, None)
