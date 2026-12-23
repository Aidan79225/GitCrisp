from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import datetime

from git_gui.domain.entities import (
    BlameLine,
    Branch,
    Commit,
    CommitStat,
    ConflictForecast,
    FileStatus,
    FileVersions,
    Hunk,
    LocalBranchInfo,
    MergeAnalysisResult,
    ReflogEntry,
    Remote,
    RepoStateInfo,
    StagingState,
    Stash,
    Submodule,
    Tag,
    Worktree,
)
from git_gui.domain.ports import IRepositoryReader


class GetCommitGraph:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(
        self,
        limit: int = 200,
        skip: int = 0,
        extra_tips: list[str] | None = None,
        *,
        first_parent: bool = False,
        pin_unreachable: bool = False,
    ) -> list[Commit]:
        return self._reader.get_commits(
            limit,
            skip,
            extra_tips=extra_tips,
            first_parent=first_parent,
            pin_unreachable=pin_unreachable,
        )


class GetBranches:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> list[Branch]:
        return self._reader.get_branches()


class GetStashes:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> list[Stash]:
        return self._reader.get_stashes()


class GetTags:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> list[Tag]:
        return self._reader.get_tags()


class GetIdentity:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> tuple[str | None, str | None]:
        return self._reader.get_identity()


class GetRemoteTags:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, remote: str) -> list[str]:
        return self._reader.get_remote_tags(remote)


class GetCommitStats:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(
        self,
        since: datetime | None = None,
        until: datetime | None = None,
        *,
        cancel: Callable[[], bool] | None = None,
    ) -> Iterator[CommitStat]:
        """Per-commit line and file counts in the range, merges excluded."""
        return self._reader.get_commit_stats(since, until, cancel=cancel)


class GetCommitFiles:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, oid: str) -> list[FileStatus]:
        return self._reader.get_commit_files(oid)


class GetFileDiff:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, oid: str, path: str) -> list[Hunk]:
        return self._reader.get_file_diff(oid, path)


class GetFileVersions:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, oid: str, path: str, max_bytes: int) -> FileVersions:
        return self._reader.get_file_versions(oid, path, max_bytes)


class GetStagedDiff:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, path: str) -> list[Hunk]:
        return self._reader.get_staged_diff(path)


class GetWorkingTree:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> list[FileStatus]:
        return self._reader.get_working_tree()


class IsDirty:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> bool:
        return self._reader.is_dirty()


class GetHeadOid:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> str | None:
        return self._reader.get_head_oid()


class GetCommitDetail:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, oid: str) -> Commit:
        return self._reader.get_commit(oid)


class GetBlame:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, path: str, *, at_oid: str | None = None) -> list[BlameLine]:
        return self._reader.get_blame(path, at_oid=at_oid)


class GetReflog:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, ref: str = "HEAD", limit: int = 100) -> list[ReflogEntry]:
        return self._reader.get_reflog(ref, limit)


class GetFileHistory:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, path: str, limit: int, skip: int = 0, *, follow: bool = True) -> list[Commit]:
        return self._reader.get_file_history(path, limit, skip, follow=follow)


class ListRemotes:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> list[Remote]:
        return self._reader.list_remotes()


class ListSubmodules:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> list[Submodule]:
        return self._reader.list_submodules()


class ListLocalBranchesWithUpstream:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> list[LocalBranchInfo]:
        return self._reader.list_local_branches_with_upstream()


class GetRepoState:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> RepoStateInfo:
        return self._reader.repo_state()


class IsAncestor:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, ancestor_oid: str, descendant_oid: str) -> bool:
        return self._reader.is_ancestor(ancestor_oid, descendant_oid)


class GetMergeAnalysis:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, oid: str) -> MergeAnalysisResult:
        return self._reader.merge_analysis(oid)


class GetMergeHead:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> str | None:
        return self._reader.get_merge_head()


class GetMergeMsg:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> str | None:
        return self._reader.get_merge_msg()


class HasUnresolvedConflicts:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> bool:
        return self._reader.has_unresolved_conflicts()


class GetCommitDiffMap:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, oid: str) -> dict[str, list[Hunk]]:
        return self._reader.get_commit_diff_map(oid)


class GetWorkingTreeDiffMap:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, paths: list[str] | None = None) -> dict[str, dict[StagingState, list[Hunk]]]:
        return self._reader.get_working_tree_diff_map(paths)


class GetCommitRange:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, head_oid: str, base_oid: str) -> list[Commit]:
        return self._reader.get_commit_range(head_oid, base_oid)


class GetMergeBase:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, oid_a: str, oid_b: str) -> str | None:
        return self._reader.merge_base(oid_a, oid_b)


class ListWorktrees:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> list[Worktree]:
        return self._reader.list_worktrees()


class FindWorktreeForBranch:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, branch: str) -> Worktree | None:
        return self._reader.find_worktree_for_branch(branch)


class RemoteDefaultBranches:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self) -> dict[str, str]:
        return self._reader.remote_default_branches()


class ForecastMerge:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, target_oid: str, target_label: str) -> ConflictForecast:
        return self._reader.forecast_merge(target_oid, target_label)


class ForecastCherryPick:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, oid: str) -> ConflictForecast:
        return self._reader.forecast_cherry_pick(oid)


class ForecastRevert:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, oid: str) -> ConflictForecast:
        return self._reader.forecast_revert(oid)


class ForecastRebase:
    def __init__(self, reader: IRepositoryReader) -> None:
        self._reader = reader

    def execute(self, target_oid: str, target_label: str, max_seconds: float) -> ConflictForecast:
        return self._reader.forecast_rebase(target_oid, target_label, max_seconds)
