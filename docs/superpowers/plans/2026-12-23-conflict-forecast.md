# Conflict Forecast Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Say which files will conflict before a merge, rebase, cherry-pick or revert runs.

**Architecture:** A new pygit2 mixin tries the operation in memory, on a repository object of its own whose writes go to a temporary directory. Four queries expose it. The merge dialog shows the answer; a new main-window mixin checks first for the other three and asks only when a conflict is expected.

**Tech Stack:** Python 3.13, PySide6, pygit2, the `git` program, pytest-qt.

**Spec:** `docs/superpowers/specs/2026-12-23-conflict-forecast-design.md`

## Global Constraints

- Run everything with `uv run`; Qt tests need `QT_QPA_PLATFORM=offscreen`.
- Dependencies point inward: domain and application import neither pygit2 nor PySide6.
- Colours come from theme tokens, never hex values.
- A forecast changes no ref, index, working file or object in the repository.
- A forecast that raises or takes over **3 seconds** lets the operation go ahead, with one log line.
- Workers use `worker_signals` and `delete_when_done`; nothing slow runs on the GUI thread.
- User text (paths, branch names, commit subjects) goes in labels set to `Qt.TextFormat.PlainText`.
- At most about 400 changed lines per PR. Each PR passes the gate: `pytest -q`, `ruff check .`, `ruff format --check .`, `mypy git_gui/domain git_gui/application`.
- Five tests already fail offscreen on the Windows development machine, on `master` too. Compare against that list; do not fix them here.
- Commits end with the attribution line the session uses.

## Review Focus

- **Linked worktree:** its gitdir has no `objects` folder, so the forecast must find the main one (Task 2).
- **A conflicted file that is not UTF-8:** its lines are shown with replacement characters, not an error (Task 2).
- **CRLF files:** a clash is found and shown without doubled blank lines (Task 2).
- **Hundreds of conflicted files:** the list opens at once, because a file's lines are built only on Show (Task 4).
- **A long rebase:** at 3 seconds it starts unchecked and the worker stops soon after (Tasks 3 and 8).

## Pull requests

Each is stacked on the one before. The design guessed three or four; mapped to files it is five.

| PR | Tasks | Layer | Rough size |
|---|---|---|---|
| 1 | 1, 2 | Data: merge, cherry-pick, revert | 380 |
| 2 | 3 | Data: rebase | 200 |
| 3 | 4, 5 | Display, not reachable yet | 330 |
| 4 | 6 | Wiring: merge | 250 |
| 5 | 7, 8 | Wiring: cherry-pick, revert, rebase, README | 380 |

The design and this plan go in as the first commit of PR 1; they do not count towards its size.

## Files

| File | Responsibility |
|---|---|
| `git_gui/domain/entities.py` | `ConflictKind`, `ForecastFile`, `ForecastStop`, `ConflictForecast` |
| `git_gui/domain/ports.py` | Four reader methods, `ForecastTimedOut` |
| `git_gui/application/queries.py`, `git_gui/presentation/bus.py` | One query per method |
| `git_gui/infrastructure/pygit2/_helpers.py` | `conflict_hunks`, shared marker parser |
| `git_gui/infrastructure/pygit2/scratch_repository.py` (new) | A repository object that writes elsewhere |
| `git_gui/infrastructure/pygit2/forecast_ops.py` (new) | `ForecastOps` mixin |
| `git_gui/presentation/widgets/conflict_list.py` (new) | The list of conflicted files |
| `git_gui/presentation/dialogs/conflict_dialog.py` (new) | "… anyway" confirmation |
| `git_gui/presentation/dialogs/merge_dialog.py` | Forecast area |
| `git_gui/presentation/main_window/forecast_flow.py` (new) | Runs a check, applies the time limit, checks nothing moved |

---

### Task 1: Entities and the shared marker parser

**Files:** modify `git_gui/domain/entities.py`, `git_gui/infrastructure/pygit2/_helpers.py:134`; test `tests/domain/test_conflict_forecast.py`, `tests/infrastructure/test_conflict_hunks.py`

**Interfaces — Produces:**

```python
class ConflictKind(str, Enum):
    CONTENT = "content"              # has hunks to show
    DELETED_AND_CHANGED = "deleted_and_changed"
    BINARY = "binary"
    SUBMODULE = "submodule"
    OTHER = "other"

@dataclass(frozen=True)
class ForecastFile:
    path: str
    kind: ConflictKind
    hunks: tuple[Hunk, ...] = ()     # one per clash

@dataclass(frozen=True)
class ForecastStop:                  # where a rebase stops
    oid: str
    subject: str
    position: int                    # 1-based
    total: int

@dataclass(frozen=True)
class ConflictForecast:
    files: tuple[ForecastFile, ...] = ()
    stop: ForecastStop | None = None
    @property
    def has_conflicts(self) -> bool: ...

def conflict_hunks(text: str) -> list[Hunk]      # in _helpers.py
```

- [ ] **Step 1: Write the failing tests**

```python
def test_a_forecast_without_files_has_no_conflicts():
    assert not ConflictForecast().has_conflicts
    assert ConflictForecast((ForecastFile("a", ConflictKind.BINARY),)).has_conflicts

def test_each_marked_block_becomes_one_hunk():
    text = "x\n<<<<<<< a\n1\n=======\n2\n>>>>>>> b\ny\n<<<<<<< a\n3\n=======\n4\n>>>>>>> b\n"
    hunks = conflict_hunks(text)
    assert [h.header for h in hunks] == ["@@ -2,5 +2,5 @@", "@@ -8,5 +8,5 @@"]
    assert hunks[0].lines[1] == (LineKind.REMOVED, "1\n")
    assert hunks[0].lines[3] == (LineKind.ADDED, "2\n")

def test_text_without_markers_has_no_hunks():
    assert conflict_hunks("a\n") == []
```

- [ ] **Step 2:** `uv run pytest -q tests/domain/test_conflict_forecast.py tests/infrastructure/test_conflict_hunks.py` — expected: import errors.
- [ ] **Step 3:** Add the entities. Move the loop of `_synthesise_conflict_hunk` into `conflict_hunks`; the old function keeps its signature, reads the file and calls it.
- [ ] **Step 4:** Run the same tests plus `tests/infrastructure` — expected: all pass.
- [ ] **Step 5:** Commit `Add the conflict forecast entities and share the marker parser`.

### Task 2: Forecast a merge, cherry-pick and revert

**Files:** create `scratch_repository.py`, `forecast_ops.py`; modify `repository.py` (add `ForecastOps` to the bases), `ports.py`, `queries.py`, `bus.py`; test `tests/infrastructure/test_forecast.py`

**Interfaces**
- Consumes: Task 1.
- Produces, on `IRepositoryReader` and `ForecastOps`:

```python
def forecast_merge(self, target_oid: str, target_label: str) -> ConflictForecast
def forecast_cherry_pick(self, oid: str) -> ConflictForecast
def forecast_revert(self, oid: str) -> ConflictForecast
```

- Queries `ForecastMerge`, `ForecastCherryPick`, `ForecastRevert`, whose `execute` takes the same arguments; `QueryBus` fields `forecast_merge`, `forecast_cherry_pick`, `forecast_revert`.
- `scratch_repository(gitdir: str) -> Iterator[pygit2.Repository]`, a context manager.
- In `forecast_ops.py`: `_forecast_of(repo, index, ours: str, theirs: str) -> ConflictForecast` and `_replay(repo, commit, onto_tree) -> pygit2.Index`, both used by Task 3.

Decisions the signatures do not show:

- `scratch_repository` opens a new `pygit2.Repository(gitdir)`, gives it `pygit2.Odb(tmp)` with `add_disk_alternate(<real objects>)`, and calls `set_odb`. Tried on 2026-12-23: this reads packed and borrowed objects and writes only to the temporary directory.
- pygit2 has no `commondir` attribute. When the gitdir holds a `commondir` file, the objects folder is under the path it names, relative to the gitdir.
- Merge: `repo.merge_commits(head, target)`. Cherry-pick: `merge_trees(parent, head, commit)`. Revert: `merge_trees(commit, head, parent)`. The parent is the first; for a root commit it is the empty tree from `repo.TreeBuilder().write()`.
- Hunks come from `repo.merge_file_from_index(...).contents`, passed to `conflict_hunks`. The text after `<<<<<<<` and `>>>>>>>` is replaced by the side's label.
- Labels: ours is the current branch, or the short oid when detached. Theirs is `target_label` for a merge, `a1b2c3d "subject"` for a cherry-pick, `before a1b2c3d "subject"` for a revert.
- Kind, first match wins: a gitlink on any side → `SUBMODULE`; one side missing with an ancestor → `DELETED_AND_CHANGED`; a NUL byte on either side → `BINARY`; hunks found → `CONTENT`; else `OTHER`.

- [ ] **Step 1: Write the failing tests.** Fixtures build real repositories with the `git` program. Each operation test runs the forecast, then the real command, and compares paths:

```python
def test_a_merge_forecast_names_the_files_the_merge_conflicts_in(clash):
    forecast = clash.repo.forecast_merge(clash.oid("topic"), "topic")
    clash.repo.merge("topic")
    assert {f.path for f in forecast.files} == clash.conflicted_paths() == {"a.txt"}

def test_a_forecast_writes_nothing(clash):
    before = clash.snapshot()        # refs, index bytes, status, count-objects -v
    clash.repo.forecast_merge(clash.oid("topic"), "topic")
    assert clash.snapshot() == before

def test_the_sides_carry_their_names(clash):
    hunk = clash.repo.forecast_merge(clash.oid("topic"), "topic").files[0].hunks[0]
    assert hunk.lines[0][1] == "<<<<<<< main\n"
    assert hunk.lines[-1][1] == ">>>>>>> topic\n"
```

Also, one test each, asserting what the name says: `test_a_clean_merge_has_no_conflicts`, `test_a_cherry_pick_forecast_matches_the_cherry_pick`, `test_a_revert_forecast_matches_the_revert`, `test_a_merge_commit_is_picked_against_its_first_parent`, `test_picking_a_root_commit_that_adds_an_existing_file_conflicts`, `test_a_file_added_on_both_sides_has_lines_to_show`, `test_a_file_deleted_here_and_changed_there` (kind `DELETED_AND_CHANGED`, no hunks), `test_a_binary_file_changed_on_both_sides` (kind `BINARY`), `test_a_detached_head_is_named_by_its_short_oid`, `test_a_packed_repository`, `test_a_linked_worktree`, `test_a_file_that_is_not_utf8` (latin-1 `é`; one hunk, no exception), `test_a_crlf_file` (the lines of the hunk equal those of its LF twin apart from the ending).

- [ ] **Step 2:** `uv run pytest -q tests/infrastructure/test_forecast.py` — expected: `AttributeError: ... forecast_merge`.
- [ ] **Step 3:** Implement as decided above, then the port, queries and bus.
- [ ] **Step 4:** Run it with `tests/infrastructure/test_pygit2_ports.py` and `tests/application` — expected: all pass.
- [ ] **Step 5:** Run the gate. Commit `Forecast the conflicts of a merge, cherry-pick or revert`. **End of PR 1.**

### Task 3: Forecast a rebase

**Files:** modify `forecast_ops.py`, `ports.py`, `queries.py`, `bus.py`; test `tests/infrastructure/test_forecast_rebase.py`

**Interfaces**
- Consumes: `_forecast_of`, `_replay`, `scratch_repository`.
- Produces: `class ForecastTimedOut(RuntimeError)` in `ports.py`; `forecast_rebase(self, target_oid: str, target_label: str, max_seconds: float) -> ConflictForecast`; query `ForecastRebase`, bus field `forecast_rebase`.

The commits come from `git rev-list --reverse --topo-order --right-only --cherry-pick --no-merges <target>...HEAD`, run with `run_git` and `self._git_env`. Each is replayed onto the tree before it, starting from the target's; a clean result is stored with `index.write_tree(repo)`. The first conflict ends the replay. The deadline (`time.monotonic`) is checked before each commit and raises `ForecastTimedOut`. Ours is `target_label`, theirs `a1b2c3d "subject"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_rebase_forecast_stops_where_the_rebase_stops(stack):   # 3 commits, the 2nd clashes
    forecast = stack.repo.forecast_rebase(stack.oid("main"), "main", 60)
    stack.repo.rebase("main")
    assert forecast.stop.oid == stack.read_ref("REBASE_HEAD")
    assert (forecast.stop.position, forecast.stop.total) == (2, 3)
    assert {f.path for f in forecast.files} == stack.conflicted_paths()

def test_a_commit_the_target_already_has_is_not_counted(stack):
    stack.cherry_pick_onto("main", "topic~2")
    assert stack.repo.forecast_rebase(stack.oid("main"), "main", 60).stop.total == 2

def test_running_out_of_time_raises(stack):
    with pytest.raises(ForecastTimedOut):
        stack.repo.forecast_rebase(stack.oid("main"), "main", 0)
```

Also `test_a_clean_rebase_has_no_stop`, `test_a_merge_commit_in_the_branch_is_left_out`, `test_a_rebase_forecast_writes_nothing`, `test_nothing_to_replay_is_clean`.

- [ ] **Step 2:** Run them — expected: `AttributeError`.
- [ ] **Step 3:** Implement. **Step 4:** Run them — expected: all pass.
- [ ] **Step 5:** Gate. Commit `Forecast where a rebase will stop`. **End of PR 2.**

### Task 4: The list of conflicted files

**Files:** create `git_gui/presentation/widgets/conflict_list.py`; test `tests/presentation/widgets/test_conflict_list.py`

**Interfaces**
- Consumes: `ForecastFile`, `ConflictKind`, `add_hunk_view`, `make_diff_formats`, `make_syntax_formats`.
- Produces: `class ConflictList(QScrollArea)` with `__init__(self, files: Sequence[ForecastFile], parent: QWidget | None = None)`; `def conflict_summary(file: ForecastFile) -> str`.

`conflict_summary`: `1 conflict` / `2 conflicts`; `deleted or renamed on one side, changed on the other`; `binary file changed on both sides`; `submodule changed on both sides`; `cannot be merged automatically`. Only `CONTENT` rows have a Show button, which reads Hide while open and whose accessible name is `Show conflicts in <path>`. Hunks are built on the first Show and then kept.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize(("kind", "hunks", "text"), [...])   # the five strings above, and the plural
def test_the_summary_of_a_file(kind, hunks, text): ...

def test_lines_are_built_only_when_shown(qtbot):
    # 300 content files: no QPlainTextEdit exists; after one click exactly one does.

def test_show_toggles_and_keeps_what_it_built(qtbot): ...
def test_a_file_without_lines_has_no_show_button(qtbot): ...
def test_a_path_with_markup_is_shown_as_typed(qtbot):        # "<b>x</b>.txt"
```

- [ ] **Step 2:** Run — expected: `ModuleNotFoundError`. **Step 3:** Implement. **Step 4:** Run — expected: pass.
- [ ] **Step 5:** Commit `List the files a forecast expects to conflict`.

### Task 5: The confirmation dialog

**Files:** create `git_gui/presentation/dialogs/conflict_dialog.py`; test `tests/presentation/dialogs/test_conflict_dialog.py`

**Interfaces**
- Consumes: `ConflictList`, `ConflictForecast`.
- Produces: `class ConflictDialog(QDialog)` with `__init__(self, title: str, action: str, forecast: ConflictForecast, parent: QWidget | None = None)`.

The title is the window title, such as `Rebase feature onto master`. Headline with a stop: `⚠ Expected to stop at commit 21 of 22: a1b2c3d "clash"`, and below the list `Later commits may conflict too, depending on how you resolve this one.` Without a stop: `⚠ Expected to conflict in 1 file` / `in 2 files`, and no lower line. Buttons: `Cancel` (default) and `<action> anyway`.

- [ ] **Step 1: Write the failing tests:** `test_a_rebase_names_the_commit_it_stops_at`, `test_a_cherry_pick_has_no_commit_count`, `test_enter_cancels` (Return on the shown dialog gives `Rejected`), `test_anyway_accepts` — each asserting the exact strings above.
- [ ] **Step 2:** Run — expected: `ModuleNotFoundError`. **Step 3:** Implement. **Step 4:** Run — expected: pass.
- [ ] **Step 5:** Draw both widgets in the light and dark themes in a throwaway script and look at the pictures. Gate. Commit `Ask before an operation expected to conflict`. **End of PR 3.**

### Task 6: Merge

**Files:** create `git_gui/presentation/main_window/forecast_flow.py`; modify `merge_dialog.py`, `merge_rebase_flows.py:59`, `main_window.py`; test `tests/presentation/test_forecast_flow.py`, `test_merge_dialog.py`, `test_merge_flows.py`

**Interfaces — Produces:**

```python
FORECAST_SECONDS = 3.0

class RepoPosition(NamedTuple):
    head_branch: str | None
    head_oid: str | None
    target_oid: str | None

class ForecastFlowMixin:
    def _start_forecast(
        self,
        forecast: Callable[[], ConflictForecast],
        answer: Callable[[ConflictForecast | None], None],   # None: could not check
    ) -> None: ...
    def _position(self, queries: QueryBus, target_oid: str | None) -> RepoPosition: ...

class MergeDialog:
    def show_checking(self) -> None: ...
    def show_forecast(self, forecast: ConflictForecast | None) -> None: ...
```

- `_start_forecast` runs *forecast* through `self._forecast_runner` (a new `MainWindow` parameter `forecast_runner: BackgroundRunner = start_daemon_thread`) and calls *answer* exactly once on the GUI thread: with the result, or with `None` after an exception or `FORECAST_SECONDS`. Later answers are dropped. An exception is logged with `logger.exception`.
- Dialog texts: `Checking for conflicts…`; `No conflicts expected`; `⚠ 1 file will conflict` / `⚠ 2 files will conflict`; `Could not check for conflicts`. Only a conflict changes the button to `Merge anyway`.
- `_merge_into_head` starts the check before `exec()`, and only when `can_ff` is false. It calls `show_forecast` only while the dialog is open.
- After the dialog and the identity prompt, the position is read again, resolving the target anew. If it differs from the one read before the dialog, nothing runs and the log says `Merge feature — skipped: the branch changed while you were deciding.`

- [ ] **Step 1: Write the failing tests**

```python
def test_the_first_answer_wins(...): ...            # result, then timer: one call, with the result
def test_a_slow_check_answers_none(...): ...        # runner never runs; FORECAST_SECONDS patched to 0.01
def test_a_failing_check_answers_none(...): ...
def test_a_conflict_changes_the_merge_button(qtbot): ...
def test_a_failed_check_leaves_the_merge_button(qtbot): ...
def test_a_fast_forward_is_not_checked(host): ...
def test_an_answer_after_the_dialog_closed_is_ignored(host): ...
def test_a_target_that_moved_skips_the_merge(host): ...
def test_a_merge_still_runs_during_a_fetch(qtbot): ...
```

- [ ] **Step 2:** Run — expected: failures on the missing names. **Step 3:** Implement. **Step 4:** Run them with `tests/presentation/test_undo_capture.py` and `test_a_repo_opening_mid_confirm.py` — expected: pass.
- [ ] **Step 5:** Drive the real window on a throwaway repository and profile: one clean and one conflicting merge. Gate. Commit `Show the expected conflicts in the merge dialog`. **End of PR 4.**

### Task 7: Cherry-pick and revert

**Files:** modify `forecast_flow.py`, `cherry_pick_revert_flows.py:23`; test `tests/presentation/test_check_before_running.py`

**Interfaces**
- Consumes: Task 6, `ConflictDialog`.
- Produces:

```python
def _check_then_run(
    self,
    op_name: str,                                      # used in the log and status bar
    *,
    title: str,
    action: str,                                       # "Cherry-pick", "Revert", "Rebase"
    resolve_target: Callable[[], str | None],
    forecast: Callable[[QueryBus, str], ConflictForecast],
    run: Callable[[CommandBus], None],
    holds_remote_slot: bool = False,
) -> None
```

In order: refuse if a check is running, with `<op_name> — skipped: another check is still running.`; note the buses and the position; show `Checking for conflicts…` in the status bar; start the forecast. On the answer: if a conflict is expected, ask with `ConflictDialog`; stop on Cancel. `_repo_switched_while_asking`, then the position check with `<op_name> — skipped: the branch changed during the check.` Then `run`. On `None`, log `<op_name> — not checked for conflicts` and go on. The check counts as running until this ends, and clears its state in a `finally`.

`_on_cherry_pick` and `_on_revert` move their present bodies into `run` unchanged, so `head_before` is still read just before the command.

- [ ] **Step 1: Write the failing tests**, for cherry-pick and revert by parametrisation: `test_a_clean_check_runs_without_asking`, `test_a_conflict_asks_and_cancel_runs_nothing`, `test_anyway_runs_it`, `test_a_failed_check_runs_it_and_says_so`, `test_a_checkout_during_the_check_skips_it`, `test_a_target_that_moved_during_the_check_skips_it` (rebase onto a branch, added in Task 8), `test_a_repo_switch_during_the_check_skips_it`, `test_a_second_check_is_refused`, `test_it_runs_during_a_fetch`, `test_the_next_one_works_after_a_cancel`. Each asserts the command mock's calls and the exact log text.
- [ ] **Step 2:** Run — expected: failures, because the command runs at once. **Step 3:** Implement.
- [ ] **Step 4:** Run with `test_undo_capture.py`, giving its host a runner that calls the work directly — expected: pass.
- [ ] **Step 5:** Commit `Check a cherry-pick or revert for conflicts before running it`.

### Task 8: Rebase and the README

**Files:** modify `merge_rebase_flows.py:114-136`, `remote_op_queue.py`, `forecast_flow.py`, `README.md`; test `tests/presentation/test_check_before_running.py`, `test_rebase_runs_in_the_background.py`, `tests/e2e/test_conflict_forecast.py`

**Interfaces**
- Consumes: `_check_then_run(..., holds_remote_slot=True)`, `FORECAST_SECONDS`.
- Produces, on `RemoteOpQueueMixin`: `_hold_remote_slot(self, name: str) -> bool` (False, with the existing message, when busy) and `_release_remote_slot(self) -> None`. `_hold_remote_slot` leaves the Cancel button hidden.

The slot is held through the check and the dialog and released just before `run`, which takes it again through `_run_remote_op`; both happen in one GUI-thread call, so nothing gets in between. `undo_to` is read inside `run`. The adapter gets `max_seconds=FORECAST_SECONDS`.

- [ ] **Step 1: Write the failing tests:** add rebase onto a branch and onto a commit to the Task 7 parameters, except `test_it_runs_during_a_fetch`. Add `test_a_rebase_is_refused_during_a_fetch`, `test_a_fetch_is_refused_during_a_rebase_check`, `test_a_cancelled_rebase_frees_the_slot`, `test_a_skipped_rebase_frees_the_slot`, and `test_a_rebase_that_takes_too_long_to_check_starts_anyway`.
- [ ] **Step 2:** Write one end-to-end test on a real repository: `test_cancelling_an_expected_conflict_leaves_the_branch_alone` (HEAD, status and repository state unchanged after Cancel).
- [ ] **Step 3:** Run — expected: failures, because the rebase starts at once. **Step 4:** Implement. **Step 5:** Run — expected: pass.
- [ ] **Step 6:** Add a **Conflict forecast** bullet at the top of the README's *Conflict Resolution* section: what is checked, that a clean operation starts by itself, that a rebase names only its first stop, and that pull and interactive rebase are not checked.
- [ ] **Step 7:** Drive the real window: a clean rebase, a conflicting one cancelled, then the same one run anyway until the banner shows. Run the full suite in the Ubuntu container too. Gate. Commit `Check a rebase for conflicts before running it`. **End of PR 5.**
