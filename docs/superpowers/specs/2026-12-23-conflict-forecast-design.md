# Conflict forecast — design

**Status:** approved 2026-12-23
**Date:** 2026-12-23

## Intent

GitCrisp promises never to run a risky operation "without showing you what it
will do and how to get back". Conflicts are the gap: a rebase or cherry-pick
starts on the click, and the user learns about a conflict once they are in it.
The forecast tries the operation in memory first and says what will clash.

Decided with the user on 2026-12-23: build the forecast, and show it **before
you act** (approach A below).

## Goals

- Before a merge, rebase or cherry-pick, name the files expected to conflict
  and let the user read the clashing lines.
- Leave the clean case as quick as it is now: no extra click.
- Change nothing in the repository: no refs, index, working files or objects.

## Non-goals

- Interactive rebase, pull and stash pop. Pull merges only after its fetch, so
  it needs a flow of its own.
- Resolving conflicts in the forecast. The existing conflict banner does that.
- Local changes that make git refuse to start. That error stays as it is.
- Sidebar marks and a separate comparison pane. They may come later.

## Anti-goals

- It must never stop the user from doing what they asked. A forecast that fails
  or runs out of time lets the operation go ahead.
- It must not claim certainty it does not have (see Limits).

## Approaches

| | What it is | Trade-off |
|---|---|---|
| **A. Before you act (chosen by the user)** | The merge dialog lists conflicts; rebase and cherry-pick ask only when one is expected | Warns when it matters; says nothing until you start |
| B. Sidebar marks | Every branch marked against the current one | Seen without asking; background work after each change, and clutter |
| C. Separate pane | Compare any two branches | Most room; must be remembered and opened |

## Behaviour

### Merge

The dialog opens at once, as today. Below the fast-forward line:

```
Checking for conflicts…
```

then either `No conflicts expected`, or:

```
⚠ 2 files will conflict
   src/app.py        2 conflicts                    [Show]
   docs/logo.png     binary file changed on both sides
                                   [Cancel]  [Merge anyway]
```

- A merge that can fast-forward cannot conflict, so nothing is checked and the
  line is not shown.
- Merge can be pressed while the check runs. Closing the dialog drops the answer.

### Rebase, cherry-pick and revert

The check runs first, off the GUI thread, with `Checking for conflicts…` in the
status bar.

- **Clean:** the operation starts by itself, exactly as today.
- **Conflict expected:** a dialog asks first. Cancel is the default button and
  leaves the repository untouched.

```
Rebase feature onto master
⚠ Expected to stop at commit 21 of 22: a1b2c3d "clash"
   a.txt    1 conflict                              [Show]
Later commits may conflict too, depending on how you resolve this one.
                                [Cancel]  [Rebase anyway]
```

Cherry-pick and revert show the same dialog without the commit count and the
"Later commits" line. After "anyway", everything proceeds as today: the
operation stops on the conflict and the existing banner takes over.

### Show

Show expands the file's conflicts in place, one block per clash, drawn like the
conflict blocks in the working tree. The two sides carry real names, such as
`master` and `a1b2c3d "clash"`: during a rebase "ours" and "theirs" are the
reverse of what most people expect. Several files may be open; the list scrolls.

A conflict with no lines to show gets a sentence instead of a Show button:
deleted on one side and changed on the other, a binary file, a submodule, or any
other kind.

### When the forecast cannot answer

If the check raises, or has no answer after 3 seconds, the operation goes ahead
as today and one log line says it was not checked. In the merge dialog the line
reads `Could not check for conflicts`, and the button stays `Merge`.

A late answer is ignored.

### If something changes during the check

The window stays usable while a check runs, so the user can check out another
branch before the answer arrives. The current branch, its commit, the target
commit and the repository's state are noted at the click. If any of them differs when the operation is about
to start, after a clean check or after "anyway", it is skipped and a log line
says why. A rebase must never start by itself on a branch the user did not mean.
A merge follows the same rule when its dialog is accepted. Switching repository
skips the operation with the existing message.

If another dialog is open when the answer arrives, the operation is skipped with
a log line. Run under an open interactive rebase, a cherry-pick would be lost: the
rebase replays the list it read before the pick.

### Alongside other operations

Rebase already takes the slot that remote operations use, and its check takes it
too, so a rebase is refused during a fetch as it is today. Merge, cherry-pick and
revert do not take the slot today and still work during a fetch. Only one check
that starts an operation runs at a time; a second is refused with a log line.
The merge dialog's own check does not count, because the dialog is modal.

## How it works

Tried on 2026-12-23 with throwaway scripts:

- `pygit2` `merge_commits` over this repository's last 150 merges: median 4 ms,
  slowest 30 ms.
- A 22-commit replay with `merge_trees` stopped at the same commit as the real
  `git rebase`, in 0.4 s, and left `git count-objects` and `git status` unchanged.

Rules that follow:

- **Merge:** `merge_commits(HEAD, target)`, the engine the real merge uses.
- **Cherry-pick:** `merge_trees(parent, HEAD, commit)`. **Revert:**
  `merge_trees(commit, HEAD, parent)`. For a merge commit the parent is the
  first one, matching the `-m 1` the app passes. A root commit has an empty tree
  as its parent.
- **Rebase:** replay the commits oldest first as cherry-picks, stopping at the
  first conflict. The list must match git's own: no merge commits, and none whose
  patch the target already has
  (`git rev-list --reverse --topo-order --right-only --cherry-pick --no-merges target...HEAD`).
  "21 of 22" counts this list.
- **No writes:** a replay needs each tree stored for the next step. Use a
  separate `pygit2.Repository` whose object database writes to a temporary
  directory and reads the real one, packs and alternates included. The directory
  is deleted afterwards. The app's own `Repository` is not touched off its thread.
- **Three seconds** is checked between commits, so a worker does not run on.

## Limits

- After a rebase's first stop nothing can be known, so only that one is named.
- Rebase, cherry-pick and revert really run through the `git` program, whose
  rename handling, merge drivers and remembered resolutions (rerere) can differ.
  Their wording is "expected"; merge says "will".
- When both branches hold commits that change no file, `git rev-list` takes them
  for the same patch, so the "21 of 22" count can come out short. The stopping
  commit and its files are still right.
- With `rebase.rebaseMerges` set, git rebuilds merge commits, which the forecast
  leaves out, so the stop can differ.
- When both sides moved a checked-out submodule and one commit is a fast-forward
  of the other, git resolves it for a rebase or cherry-pick, but the forecast
  expects a stop there.
- In a partial clone nothing is downloaded for a check, so an operation that needs
  missing objects goes unchecked. For a rebase this relies on git honouring
  `GIT_NO_LAZY_FETCH` (seen with 2.54); a git that ignores it may download them.

## Layers

- **Domain:** a frozen `ConflictForecast` (the conflicted files, and for a rebase
  the stopping commit with its position and total) and `ForecastFile` (path, kind,
  hunks). Four reader methods on the port, one per operation.
- **Application:** one query per method.
- **Infrastructure:** a new `forecast_ops.py` mixin. The code that turns conflict
  markers into hunks (`_synthesise_conflict_hunk`) is split so both callers share it.
- **Presentation:** one widget for the file list, used by the merge dialog and
  the new confirmation dialog. Workers use `worker_signals` and
  `delete_when_done`. Colours come from theme tokens.

## Tests

- Real temporary repositories: clean, content, delete/change, both-added, binary,
  root commit, merge commit, a patch already on the target, and a packed repository.
- For each operation, one test runs the forecast and then the real command, and
  checks that they agree on the files (for a rebase, the commit too).
- Refs, index, working tree and object count are the same before and after.
- Widgets: clean starts without a dialog, Cancel runs nothing, failure and timeout
  go ahead, a late answer is ignored, a repository switch skips.
- A checkout during the check, or a target branch that moved, skips the operation.
- Cherry-pick, revert and merge still run while a fetch is going.

## Delivery

About 1,000 changed lines, in stacked PRs of at most about 400:

1. **Data:** entities, port, queries, `forecast_ops.py`. Split in two (merge,
   cherry-pick and revert, then rebase) if it passes 400.
2. **Display:** the file list and the confirmation dialog, not reachable yet.
3. **Wiring:** the merge dialog, rebase, cherry-pick and revert, and the README.

## Left to the builder

Class and method names beyond those above, spacing within MD3, and the exact
wording of the no-lines sentences.

## Calls made without the user

Revert is included because it is cherry-pick mirrored. Also: the 3-second limit,
going ahead when a check fails, Cancel as the default button, leaving out pull
and interactive rebase, skipping when the branch or target moved during the
check, and letting only rebase take the remote-operation slot.
