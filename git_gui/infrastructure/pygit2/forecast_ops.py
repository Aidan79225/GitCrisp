"""Try an operation in memory and report the files it would leave in conflict.

The methods run off the GUI thread, so they read everything from a scratch
repository and take only its path from the app's own.
"""

from __future__ import annotations

import re
import subprocess
import time
from dataclasses import replace

import pygit2
from pygit2.enums import FileMode

from git_gui.domain.entities import (
    ConflictForecast,
    ConflictKind,
    ForecastFile,
    ForecastStop,
    Hunk,
)
from git_gui.domain.ports import ForecastTimedOut
from git_gui.infrastructure.git_process import git_failure_message, pinned_git_env, run_git_within
from git_gui.infrastructure.pygit2._helpers import _empty_tree, conflict_hunks
from git_gui.infrastructure.pygit2.scratch_repository import scratch_repository

_Side = pygit2.IndexEntry | None

# Put before a file's own lines that look like conflict markers, so the only
# markers in merged text are libgit2's. Lines that already begin with it get one
# more, so that taking one off always gives the line back.
_ESCAPE = "\x01"
_NEEDS_ESCAPE = re.compile(rf"^(?=<<<<<<<|=======|>>>>>>>|{_ESCAPE})", re.MULTILINE)


class ForecastOps:
    """Conflict forecasts for merge, cherry-pick, revert and rebase.

    Mixin: relies on `self._repo` and `_run_dir` set up by the composite class.
    """

    _repo: pygit2.Repository  # provided by the composite
    _run_dir: str

    def forecast_merge(self, target_oid: str, target_label: str) -> ConflictForecast:
        with scratch_repository(self._repo.path) as repo:
            index = repo.merge_commits(repo.head.peel(pygit2.Commit), target_oid)
            return _forecast_of(repo, index, _head_label(repo), target_label)

    def forecast_cherry_pick(self, oid: str) -> ConflictForecast:
        with scratch_repository(self._repo.path) as repo:
            commit = repo[oid].peel(pygit2.Commit)
            index = _replay(repo, commit, repo.head.peel(pygit2.Tree))
            return _forecast_of(repo, index, _head_label(repo), _commit_label(commit))

    def forecast_revert(self, oid: str) -> ConflictForecast:
        with scratch_repository(self._repo.path) as repo:
            commit = repo[oid].peel(pygit2.Commit)
            head_tree = repo.head.peel(pygit2.Tree)
            index = repo.merge_trees(commit.tree, head_tree, _parent_tree(repo, commit))
            label = f"before {_commit_label(commit)}"
            return _forecast_of(repo, index, _head_label(repo), label)

    def forecast_rebase(
        self, target_oid: str, target_label: str, max_seconds: float
    ) -> ConflictForecast:
        deadline = time.monotonic() + max_seconds
        oids = self._commits_to_replay(target_oid, deadline)
        with scratch_repository(self._repo.path) as repo:
            tree = repo[target_oid].peel(pygit2.Tree)
            for position, oid in enumerate(oids, start=1):
                if time.monotonic() >= deadline:
                    raise ForecastTimedOut(f"replayed {position - 1} of {len(oids)} commits")
                commit = repo[oid].peel(pygit2.Commit)
                index = _replay(repo, commit, tree)
                if index.conflicts is not None:
                    forecast = _forecast_of(repo, index, target_label, _commit_label(commit))
                    stop = ForecastStop(oid, _subject(commit), position, len(oids))
                    return replace(forecast, stop=stop)
                tree = repo[index.write_tree(repo)].peel(pygit2.Tree)
        return ConflictForecast()

    def _commits_to_replay(self, target_oid: str, deadline: float) -> list[str]:
        """The commits `git rebase` would pick onto *target_oid*, oldest first."""
        # Not `_git_env`: it reads the app's repository for the ssh command,
        # which this thread must not do and a local listing does not need.
        env = pinned_git_env(git_dir=self._repo.path, work_tree=self._repo.workdir)
        # Telling equal patches apart reads files, which a partial clone would
        # download; a check uses no network and adds nothing.
        env["GIT_NO_LAZY_FETCH"] = "1"
        argv = ["git", "rev-list", "--reverse", "--topo-order", "--right-only"]
        argv += ["--cherry-pick", "--no-merges", f"{target_oid}...HEAD"]
        try:
            left = max(deadline - time.monotonic(), 0)
            result = run_git_within(argv, cwd=self._run_dir, env=env, timeout=left)
        except subprocess.TimeoutExpired as error:
            raise ForecastTimedOut("git was still listing the commits") from error
        if result.returncode != 0:
            raise RuntimeError(git_failure_message(result))
        return result.stdout.split()


def _parent_tree(repo: pygit2.Repository, commit: pygit2.Commit) -> pygit2.Tree:
    """The first parent's tree, as `-m 1` picks it; empty for a root commit."""
    return commit.parents[0].tree if commit.parents else _empty_tree(repo)


def _replay(repo: pygit2.Repository, commit: pygit2.Commit, onto_tree: pygit2.Tree) -> pygit2.Index:
    """The index cherry-picking *commit* onto *onto_tree* would produce."""
    return repo.merge_trees(_parent_tree(repo, commit), onto_tree, commit.tree)


def _head_label(repo: pygit2.Repository) -> str:
    if repo.head_is_detached:
        return str(repo.head.target)[:7]
    return repo.head.shorthand


def _subject(commit: pygit2.Commit) -> str:
    return commit.message.strip().partition("\n")[0]


def _commit_label(commit: pygit2.Commit) -> str:
    return f'{str(commit.id)[:7]} "{_subject(commit)}"'


def _forecast_of(
    repo: pygit2.Repository, index: pygit2.Index, ours: str, theirs: str
) -> ConflictForecast:
    """The conflicts in a merged *index*, with its sides named *ours* and *theirs*."""
    if index.conflicts is None:
        return ConflictForecast()
    files = [_forecast_file(repo, sides, ours, theirs) for sides in index.conflicts]
    return ConflictForecast(files=tuple(sorted(files, key=lambda f: f.path)))


def _forecast_file(
    repo: pygit2.Repository, sides: tuple[_Side, _Side, _Side], ours: str, theirs: str
) -> ForecastFile:
    ancestor, mine, other = sides
    path = next(entry.path for entry in (mine, other, ancestor) if entry is not None)
    present = [entry for entry in sides if entry is not None]
    if any(entry.mode == FileMode.COMMIT for entry in present):
        return ForecastFile(path, ConflictKind.SUBMODULE)
    if ancestor is not None and (mine is None or other is None):
        return ForecastFile(path, ConflictKind.DELETED_AND_CHANGED)
    # The ancestor counts too: libgit2 returns no text to read for a binary one.
    if any(b"\0" in repo[entry.id].data for entry in present):
        return ForecastFile(path, ConflictKind.BINARY)
    if mine is None or other is None or mine.id == other.id:
        return ForecastFile(path, ConflictKind.OTHER)
    hunks = tuple(_named(h, ours, theirs) for h in _clashes(repo, sides))
    return ForecastFile(path, ConflictKind.CONTENT if hunks else ConflictKind.OTHER, hunks)


def _clashes(repo: pygit2.Repository, sides: tuple[_Side, _Side, _Side]) -> list[Hunk]:
    """The clashing blocks, with "\\n" endings as the working tree view has."""
    merged = repo.merge_file_from_index(*(_escaped_copy(repo, entry) for entry in sides))
    text = merged.contents.encode("latin-1").decode("utf-8", errors="replace")
    return [
        Hunk(
            header=hunk.header,
            lines=[(kind, line.removeprefix(_ESCAPE)) for kind, line in hunk.lines],
        )
        for hunk in conflict_hunks(text.replace("\r\n", "\n"))
    ]


def _escaped_copy(repo: pygit2.Repository, entry: _Side) -> _Side:
    """*entry* with its marker-like lines escaped, as a blob pygit2 can read back.

    pygit2 decodes merged text as strict UTF-8. Reading the bytes as Latin-1
    gives each its own character, so any file survives the round trip.
    """
    if entry is None:
        return None
    text = _NEEDS_ESCAPE.sub(_ESCAPE, repo[entry.id].data.decode("latin-1"))
    # libgit2 writes the name into the marker lines, where one outside Latin-1
    # cannot be turned back into bytes; `_named` replaces those labels anyway.
    return pygit2.IndexEntry("file", repo.create_blob(text.encode("utf-8")), entry.mode)


def _named(hunk: Hunk, ours: str, theirs: str) -> Hunk:
    """*hunk* with its first and last marker naming the sides instead of the file."""
    first = (hunk.lines[0][0], f"<<<<<<< {ours}\n")
    last = (hunk.lines[-1][0], f">>>>>>> {theirs}\n")
    return Hunk(header=hunk.header, lines=[first, *hunk.lines[1:-1], last])
