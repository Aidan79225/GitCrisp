"""A second view of a repository that leaves no objects behind."""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pygit2


def _objects_dir(gitdir: str) -> str:
    # A linked worktree's gitdir names the one that holds the objects.
    pointer = Path(gitdir, "commondir")
    if pointer.is_file():
        return str(Path(gitdir, pointer.read_text(encoding="utf-8").strip(), "objects"))
    return str(Path(gitdir, "objects"))


@contextmanager
def scratch_repository(gitdir: str) -> Iterator[pygit2.Repository]:
    """Open *gitdir* so that new objects go to a temporary directory.

    Merging in memory still stores trees and blobs. The repository's own
    objects are read as an alternate, where libgit2 changes and adds no
    content: storing an object it already has only touches that file's
    modification time.
    """
    # A file a virus scanner still holds must not throw away a finished answer.
    with tempfile.TemporaryDirectory(
        prefix="gitcrisp-forecast-", ignore_cleanup_errors=True
    ) as scratch:
        repo = pygit2.Repository(gitdir)
        try:
            odb = pygit2.Odb(scratch)
            odb.add_disk_alternate(_objects_dir(gitdir))
            repo.set_odb(odb)
            yield repo
        finally:
            # Windows cannot delete the directory while files in it are open.
            repo.free()
