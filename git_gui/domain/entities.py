from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import NamedTuple

WORKING_TREE_OID = "WORKING_TREE"


class StagingState(StrEnum):
    """Where a changed file currently sits relative to the index."""

    STAGED = "staged"
    UNSTAGED = "unstaged"
    UNTRACKED = "untracked"
    CONFLICTED = "conflicted"


class FileDelta(StrEnum):
    """What happened to a file, independent of whether it is staged."""

    ADDED = "added"
    MODIFIED = "modified"
    DELETED = "deleted"
    RENAMED = "renamed"
    UNKNOWN = "unknown"


class LineKind(StrEnum):
    """A diff line's leading character, as libgit2 reports it.

    The three EOFNL members are libgit2's "no newline at end of file" markers.
    Each one notes that the line just before it ends without a newline (an
    ADDED_EOFNL follows a removed line, a REMOVED_EOFNL an added one, a
    CONTEXT_EOFNL a context line). A marker is not a line of either file, so
    renderers show it without a line number and do not count it.
    """

    ADDED = "+"
    REMOVED = "-"
    CONTEXT = " "
    ADDED_EOFNL = ">"
    REMOVED_EOFNL = "<"
    CONTEXT_EOFNL = "="

    @classmethod
    def _missing_(cls, value: object) -> LineKind:
        # A diff that cannot be rendered is worse than one rendered as context.
        return cls.CONTEXT


NO_NEWLINE_MARKERS = frozenset(
    {LineKind.ADDED_EOFNL, LineKind.REMOVED_EOFNL, LineKind.CONTEXT_EOFNL}
)


@dataclass
class Commit:
    oid: str
    message: str
    author: str
    timestamp: datetime
    parents: list[str]


@dataclass
class Branch:
    name: str
    is_remote: bool
    is_head: bool
    target_oid: str


def split_remote_branch(name: str, remotes: Iterable[str] = ()) -> tuple[str, str]:
    """Split a remote-tracking name such as "origin/feature/x" into (remote, branch).

    Remote names may contain '/', so the longest known remote wins. A name no
    known remote owns splits at its first '/', since a branch name may hold
    more; one with no '/' has no remote: ``("", name)``.

    The branch part is not always the name ``git checkout --track`` gives a
    local branch: git takes everything after the first '/', so checking out
    "gh/fork/topic" from remote "gh/fork" creates "fork/topic".
    """
    owner = max((r for r in remotes if name.startswith(f"{r}/")), key=len, default=None)
    if owner is not None:
        return owner, name[len(owner) + 1 :]
    remote, slash, branch = name.partition("/")
    return (remote, branch) if slash else ("", name)


@dataclass
class RemoteBranchDeleteResult:
    branch: str  # full shorthand, e.g. "origin/feature-a"
    ok: bool
    message: str


@dataclass
class Stash:
    index: int
    message: str
    oid: str
    timestamp: datetime | None = None


@dataclass
class Tag:
    name: str
    target_oid: str
    is_annotated: bool
    message: str | None
    tagger: str | None
    timestamp: datetime | None


@dataclass
class FileStat:
    path: str
    added: int
    deleted: int


@dataclass
class CommitStat:
    oid: str
    author: str
    timestamp: datetime
    files: list[FileStat]


@dataclass
class FileStatus:
    path: str
    status: StagingState
    delta: FileDelta


@dataclass
class Hunk:
    header: str
    lines: list[tuple[LineKind, str]]


@dataclass
class ReflogEntry:
    """One movement of a ref, as recorded in its reflog.

    The reflog is what makes a destructive operation recoverable: `oid_old` is
    the state the ref was in before, and it stays reachable even when nothing
    else points at it.
    """

    index: int  # 0 is the most recent — the `n` in `HEAD@{n}`
    oid_new: str  # where the ref moved to
    oid_old: str | None  # where it was; None on the entry that created the ref
    operation: str  # "commit", "reset", "checkout", "rebase (finish)", …
    summary: str  # the rest of the message, after the operation
    committer: str
    timestamp: datetime
    is_orphaned: bool = False
    # True when no branch, tag or other ref can reach `oid_new` any more. The
    # reflog is then the only way back to it, and gc will collect it when the
    # entry expires — which is what makes these the entries worth finding.


@dataclass
class BlameLine:
    """One line of a file with the commit that last touched it.

    `is_run_start` marks the first line of each consecutive run from the same
    commit, so a view can show the attribution once per run instead of
    repeating it on every line.
    """

    line_no: int  # 1-based, within the blamed revision of the file
    text: str  # the line itself, without its trailing newline
    commit_oid: str
    author: str
    timestamp: datetime
    summary: str  # first line of that commit's message
    is_run_start: bool


@dataclass
class Remote:
    name: str
    fetch_url: str
    push_url: str


@dataclass
class Submodule:
    path: str
    url: str
    head_sha: str | None


@dataclass(frozen=True)
class TrackedBranch:
    """What a local branch tracks, as branch.<name>.remote and .merge hold it
    and as `git pull` reads it.

    The upstream's shorthand cannot say this: a local branch named
    "origin/main" and origin's main both read "origin/main".
    """

    remote: str  # a remote's name, or "." for this repository
    ref: str  # the full ref on that remote, e.g. "refs/heads/main"

    @property
    def is_local(self) -> bool:
        return self.remote == "."

    @property
    def branch(self) -> str:
        """The ref's branch name, or the whole ref when it names no branch."""
        return self.ref.removeprefix("refs/heads/")


@dataclass
class LocalBranchInfo:
    name: str
    upstream: str | None
    last_commit_sha: str
    last_commit_message: str
    tracks: TrackedBranch | None = None


class RepoState(StrEnum):
    CLEAN = "CLEAN"
    MERGING = "MERGING"
    REBASING = "REBASING"
    CHERRY_PICKING = "CHERRY_PICKING"
    REVERTING = "REVERTING"
    DETACHED_HEAD = "DETACHED_HEAD"


@dataclass(frozen=True)
class RepoStateInfo:
    state: RepoState
    head_branch: str | None


class MergeStrategy(StrEnum):
    NO_FF = "NO_FF"
    FF_ONLY = "FF_ONLY"
    ALLOW_FF = "ALLOW_FF"


class ResetMode(StrEnum):
    SOFT = "SOFT"
    MIXED = "MIXED"
    HARD = "HARD"


class RebaseAction(StrEnum):
    """What an interactive rebase does with a commit; values are git's todo verbs."""

    PICK = "pick"
    SQUASH = "squash"
    FIXUP = "fixup"
    DROP = "drop"


class RebaseTodoEntry(NamedTuple):
    """One line of an interactive rebase's todo list."""

    action: RebaseAction
    oid: str


@dataclass(frozen=True)
class MergeAnalysisResult:
    can_ff: bool
    is_up_to_date: bool


@dataclass(frozen=True)
class Worktree:
    path: str
    branch: str | None  # None when HEAD is detached
    head_sha: str
    is_locked: bool
    lock_reason: str | None  # None when not locked or no reason given
    is_bare: bool
    is_main: bool  # True for the primary worktree
    # True when nothing is checked out at *path* on this machine: the worktree
    # was added from another machine or container, or its folder was deleted.
    is_missing: bool = False


@dataclass(frozen=True)
class FileVersion:
    """One side of a changed file."""

    size: int
    data: bytes | None  # None when the file is larger than the reader was asked for


@dataclass(frozen=True)
class FileVersions:
    """A file before and after a commit; a side is None where there is no file."""

    old: FileVersion | None
    new: FileVersion | None


class ConflictKind(StrEnum):
    """Why a file would not merge cleanly."""

    CONTENT = "content"  # has hunks to show
    DELETED_AND_CHANGED = "deleted_and_changed"
    BINARY = "binary"
    SUBMODULE = "submodule"
    OTHER = "other"


@dataclass(frozen=True)
class ForecastFile:
    """One file an operation would leave in conflict."""

    path: str
    kind: ConflictKind
    hunks: tuple[Hunk, ...] = ()  # one per clash


@dataclass(frozen=True)
class ForecastStop:
    """The commit a rebase would stop at."""

    oid: str
    subject: str
    position: int  # 1-based
    total: int


@dataclass(frozen=True)
class ConflictForecast:
    """What conflicts an operation would run into; no files means none."""

    files: tuple[ForecastFile, ...] = ()
    stop: ForecastStop | None = None

    @property
    def has_conflicts(self) -> bool:
        return bool(self.files)
