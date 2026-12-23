from __future__ import annotations

from dataclasses import dataclass

from git_gui.application.commands import (
    AddRemote,
    AddSubmodule,
    AddWorktree,
    AmendCommit,
    ApplyStash,
    CancelRemoteOp,
    Checkout,
    CheckoutCommit,
    CheckoutRemoteBranch,
    CherryPickAbort,
    CherryPickCommit,
    CherryPickContinue,
    CreateBranch,
    CreateCommit,
    CreateTag,
    DeleteBranch,
    DeleteRemoteBranch,
    DeleteRemoteBranches,
    DeleteRemoteTag,
    DeleteTag,
    DiscardFile,
    DiscardHunk,
    DropStash,
    Fetch,
    FetchAllPrune,
    ForcePush,
    InteractiveRebase,
    LockWorktree,
    Merge,
    MergeAbort,
    MergeCommit,
    PopStash,
    Pull,
    Push,
    PushTag,
    Rebase,
    RebaseAbort,
    RebaseContinue,
    RebaseOntoCommit,
    RemoveRemote,
    RemoveSubmodule,
    RemoveWorktree,
    RenameBranch,
    RenameRemote,
    ResetBranch,
    ResetBranchToRef,
    RevertAbort,
    RevertCommit,
    RevertContinue,
    SetBranchUpstream,
    SetIdentity,
    SetRemoteUrl,
    SetSubmoduleUrl,
    StageFiles,
    StageHunk,
    Stash,
    UnlockWorktree,
    UnsetBranchUpstream,
    UnstageFiles,
    UnstageHunk,
)
from git_gui.application.queries import (
    FindWorktreeForBranch,
    ForecastCherryPick,
    ForecastMerge,
    ForecastRebase,
    ForecastRevert,
    GetBlame,
    GetBranches,
    GetCommitDetail,
    GetCommitDiffMap,
    GetCommitFiles,
    GetCommitGraph,
    GetCommitRange,
    GetCommitStats,
    GetFileDiff,
    GetFileHistory,
    GetFileVersions,
    GetHeadOid,
    GetIdentity,
    GetMergeAnalysis,
    GetMergeBase,
    GetMergeHead,
    GetMergeMsg,
    GetReflog,
    GetRemoteTags,
    GetRepoState,
    GetStagedDiff,
    GetStashes,
    GetTags,
    GetWorkingTree,
    GetWorkingTreeDiffMap,
    HasUnresolvedConflicts,
    IsAncestor,
    IsDirty,
    ListLocalBranchesWithUpstream,
    ListRemotes,
    ListSubmodules,
    ListWorktrees,
    RemoteDefaultBranches,
)
from git_gui.domain.ports import IRepositoryReader, IRepositoryWriter


@dataclass
class QueryBus:
    get_commit_graph: GetCommitGraph
    get_blame: GetBlame
    get_branches: GetBranches
    get_stashes: GetStashes
    get_tags: GetTags
    get_reflog: GetReflog
    get_remote_tags: GetRemoteTags
    get_commit_stats: GetCommitStats
    get_commit_files: GetCommitFiles
    get_file_diff: GetFileDiff
    get_file_versions: GetFileVersions
    get_staged_diff: GetStagedDiff
    get_working_tree: GetWorkingTree
    get_commit_detail: GetCommitDetail
    is_dirty: IsDirty
    get_file_history: GetFileHistory
    get_head_oid: GetHeadOid
    list_remotes: ListRemotes
    list_submodules: ListSubmodules
    list_local_branches_with_upstream: ListLocalBranchesWithUpstream
    get_repo_state: GetRepoState
    is_ancestor: IsAncestor
    get_merge_analysis: GetMergeAnalysis
    get_merge_head: GetMergeHead
    get_merge_msg: GetMergeMsg
    has_unresolved_conflicts: HasUnresolvedConflicts
    get_commit_diff_map: GetCommitDiffMap
    get_working_tree_diff_map: GetWorkingTreeDiffMap
    get_commit_range: GetCommitRange
    get_merge_base: GetMergeBase
    get_identity: GetIdentity
    list_worktrees: ListWorktrees
    find_worktree_for_branch: FindWorktreeForBranch
    remote_default_branches: RemoteDefaultBranches
    forecast_merge: ForecastMerge
    forecast_cherry_pick: ForecastCherryPick
    forecast_revert: ForecastRevert
    forecast_rebase: ForecastRebase

    @classmethod
    def from_reader(cls, reader: IRepositoryReader) -> QueryBus:
        return cls(
            get_commit_graph=GetCommitGraph(reader),
            get_blame=GetBlame(reader),
            get_branches=GetBranches(reader),
            get_stashes=GetStashes(reader),
            get_tags=GetTags(reader),
            get_reflog=GetReflog(reader),
            get_remote_tags=GetRemoteTags(reader),
            get_commit_stats=GetCommitStats(reader),
            get_commit_files=GetCommitFiles(reader),
            get_file_diff=GetFileDiff(reader),
            get_file_versions=GetFileVersions(reader),
            get_staged_diff=GetStagedDiff(reader),
            get_working_tree=GetWorkingTree(reader),
            get_commit_detail=GetCommitDetail(reader),
            is_dirty=IsDirty(reader),
            get_file_history=GetFileHistory(reader),
            get_head_oid=GetHeadOid(reader),
            list_remotes=ListRemotes(reader),
            list_submodules=ListSubmodules(reader),
            list_local_branches_with_upstream=ListLocalBranchesWithUpstream(reader),
            get_repo_state=GetRepoState(reader),
            is_ancestor=IsAncestor(reader),
            get_merge_analysis=GetMergeAnalysis(reader),
            get_merge_head=GetMergeHead(reader),
            get_merge_msg=GetMergeMsg(reader),
            has_unresolved_conflicts=HasUnresolvedConflicts(reader),
            get_commit_diff_map=GetCommitDiffMap(reader),
            get_working_tree_diff_map=GetWorkingTreeDiffMap(reader),
            get_commit_range=GetCommitRange(reader),
            get_merge_base=GetMergeBase(reader),
            get_identity=GetIdentity(reader),
            list_worktrees=ListWorktrees(reader),
            find_worktree_for_branch=FindWorktreeForBranch(reader),
            remote_default_branches=RemoteDefaultBranches(reader),
            forecast_merge=ForecastMerge(reader),
            forecast_cherry_pick=ForecastCherryPick(reader),
            forecast_revert=ForecastRevert(reader),
            forecast_rebase=ForecastRebase(reader),
        )


@dataclass
class CommandBus:
    stage_files: StageFiles
    unstage_files: UnstageFiles
    create_commit: CreateCommit
    amend_commit: AmendCommit
    checkout: Checkout
    checkout_commit: CheckoutCommit
    checkout_remote_branch: CheckoutRemoteBranch
    create_branch: CreateBranch
    delete_branch: DeleteBranch
    delete_remote_branch: DeleteRemoteBranch
    delete_remote_branches: DeleteRemoteBranches
    create_tag: CreateTag
    delete_tag: DeleteTag
    push_tag: PushTag
    delete_remote_tag: DeleteRemoteTag
    merge: Merge
    rebase: Rebase
    merge_commit: MergeCommit
    rebase_onto_commit: RebaseOntoCommit
    push: Push
    force_push: ForcePush
    pull: Pull
    fetch: Fetch
    stash: Stash
    pop_stash: PopStash
    apply_stash: ApplyStash
    drop_stash: DropStash
    stage_hunk: StageHunk
    unstage_hunk: UnstageHunk
    discard_file: DiscardFile
    discard_hunk: DiscardHunk
    fetch_all_prune: FetchAllPrune
    cancel_remote_op: CancelRemoteOp
    add_remote: AddRemote
    remove_remote: RemoveRemote
    rename_remote: RenameRemote
    set_remote_url: SetRemoteUrl
    add_submodule: AddSubmodule
    remove_submodule: RemoveSubmodule
    set_submodule_url: SetSubmoduleUrl
    set_branch_upstream: SetBranchUpstream
    unset_branch_upstream: UnsetBranchUpstream
    rename_branch: RenameBranch
    reset_branch_to_ref: ResetBranchToRef
    merge_abort: MergeAbort
    rebase_abort: RebaseAbort
    rebase_continue: RebaseContinue
    interactive_rebase: InteractiveRebase
    cherry_pick: CherryPickCommit
    revert_commit: RevertCommit
    reset_branch: ResetBranch
    cherry_pick_abort: CherryPickAbort
    cherry_pick_continue: CherryPickContinue
    revert_abort: RevertAbort
    revert_continue: RevertContinue
    set_identity: SetIdentity
    add_worktree: AddWorktree
    remove_worktree: RemoveWorktree
    lock_worktree: LockWorktree
    unlock_worktree: UnlockWorktree

    @classmethod
    def from_writer(cls, writer: IRepositoryWriter) -> CommandBus:
        return cls(
            stage_files=StageFiles(writer),
            unstage_files=UnstageFiles(writer),
            create_commit=CreateCommit(writer),
            amend_commit=AmendCommit(writer),
            checkout=Checkout(writer),
            checkout_commit=CheckoutCommit(writer),
            checkout_remote_branch=CheckoutRemoteBranch(writer),
            create_branch=CreateBranch(writer),
            delete_branch=DeleteBranch(writer),
            delete_remote_branch=DeleteRemoteBranch(writer),
            delete_remote_branches=DeleteRemoteBranches(writer),
            create_tag=CreateTag(writer),
            delete_tag=DeleteTag(writer),
            push_tag=PushTag(writer),
            delete_remote_tag=DeleteRemoteTag(writer),
            merge=Merge(writer),
            rebase=Rebase(writer),
            merge_commit=MergeCommit(writer),
            rebase_onto_commit=RebaseOntoCommit(writer),
            push=Push(writer),
            force_push=ForcePush(writer),
            pull=Pull(writer),
            fetch=Fetch(writer),
            stash=Stash(writer),
            pop_stash=PopStash(writer),
            apply_stash=ApplyStash(writer),
            drop_stash=DropStash(writer),
            stage_hunk=StageHunk(writer),
            unstage_hunk=UnstageHunk(writer),
            discard_file=DiscardFile(writer),
            discard_hunk=DiscardHunk(writer),
            fetch_all_prune=FetchAllPrune(writer),
            cancel_remote_op=CancelRemoteOp(writer),
            add_remote=AddRemote(writer),
            remove_remote=RemoveRemote(writer),
            rename_remote=RenameRemote(writer),
            set_remote_url=SetRemoteUrl(writer),
            add_submodule=AddSubmodule(writer),
            remove_submodule=RemoveSubmodule(writer),
            set_submodule_url=SetSubmoduleUrl(writer),
            set_branch_upstream=SetBranchUpstream(writer),
            unset_branch_upstream=UnsetBranchUpstream(writer),
            rename_branch=RenameBranch(writer),
            reset_branch_to_ref=ResetBranchToRef(writer),
            merge_abort=MergeAbort(writer),
            rebase_abort=RebaseAbort(writer),
            rebase_continue=RebaseContinue(writer),
            interactive_rebase=InteractiveRebase(writer),
            cherry_pick=CherryPickCommit(writer),
            revert_commit=RevertCommit(writer),
            reset_branch=ResetBranch(writer),
            cherry_pick_abort=CherryPickAbort(writer),
            cherry_pick_continue=CherryPickContinue(writer),
            revert_abort=RevertAbort(writer),
            revert_continue=RevertContinue(writer),
            set_identity=SetIdentity(writer),
            add_worktree=AddWorktree(writer),
            remove_worktree=RemoveWorktree(writer),
            lock_worktree=LockWorktree(writer),
            unlock_worktree=UnlockWorktree(writer),
        )
