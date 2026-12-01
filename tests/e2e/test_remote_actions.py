"""Irreversible actions, driven the way a person drives them.

Deleting a tag, deleting a remote tag or branch, and force-pushing cannot be
taken back, so the only thing worth asserting is what the repositories on disk
hold afterwards: the clone the window is open on and, for the remote actions,
the bare remote it pushes to. Each journey starts from the signal the sidebar
or the commit list emits, answers the confirmation a person would click, and
waits on the remote's own state: remote operations run on a worker thread.
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QMessageBox

from tests.e2e.conftest import TIMEOUT, write_commit
from tests.e2e.helpers import graph_oids, sidebar_section
from tests.e2e.helpers_remote import (
    answer_questions,
    click_dialog_button,
    clone_remote,
    git,
    remote_ref,
    remote_refs,
    remote_with_clone,
)


@pytest.fixture
def remote_and_clone(tmp_path):
    return remote_with_clone(tmp_path)


def _open(qtbot, make_window, clone, commits):
    window = make_window(clone)
    qtbot.waitUntil(lambda: len(graph_oids(window)) == commits, timeout=TIMEOUT)
    return window


def _wait_for_remote_op_to_finish(qtbot, window):
    qtbot.waitUntil(lambda: not window._remote_running, timeout=TIMEOUT)


def _local_tags(clone) -> list[str]:
    return sorted(git(clone, "tag", "--list").split())


def test_deleting_a_local_tag_removes_only_that_tag(
    qtbot, remote_and_clone, make_window, monkeypatch
):
    """Sidebar tag menu -> Delete, with the tag on no remote: the tag is gone
    from the clone and its neighbour is not."""
    _, clone = remote_and_clone
    git(clone, "tag", "v1")
    git(clone, "tag", "-a", "v2", "-m", "second release")
    window = _open(qtbot, make_window, clone, commits=1)
    qtbot.waitUntil(lambda: sidebar_section(window, "TAGS") == ["v2", "v1"], timeout=TIMEOUT)
    asked = answer_questions(monkeypatch, QMessageBox.Yes)

    window._sidebar.tag_delete_requested.emit("v1")

    assert asked == ["Delete Tag"]
    assert _local_tags(clone) == ["v2"]
    qtbot.waitUntil(lambda: sidebar_section(window, "TAGS") == ["v2"], timeout=TIMEOUT)


def test_deleting_a_tag_from_local_and_remote_removes_it_from_the_remote(
    qtbot, remote_and_clone, make_window, monkeypatch
):
    """The tag cache says origin has the tag, so the prompt offers "Local +
    remote"; choosing it must take the tag off the bare remote, and only it.

    That the local copy goes too is the local-delete journey's assertion.
    """
    remote, clone = remote_and_clone
    git(clone, "tag", "v1")
    git(clone, "tag", "v2")
    git(clone, "push", "-q", "origin", "refs/tags/v1", "refs/tags/v2")
    assert remote_refs(remote, "refs/tags/") == ["refs/tags/v1", "refs/tags/v2"]
    window = _open(qtbot, make_window, clone, commits=1)
    # What the app remembers of origin's tags after its last fetch or push.
    window._remote_tag_cache.save(str(clone), {"origin": ["v1", "v2"]})
    offered = click_dialog_button(monkeypatch, "Local + remote")

    window._sidebar.tag_delete_requested.emit("v1")

    assert "Local + remote" in offered
    qtbot.waitUntil(lambda: remote_refs(remote, "refs/tags/") == ["refs/tags/v2"], timeout=TIMEOUT)
    _wait_for_remote_op_to_finish(qtbot, window)


def test_deleting_a_remote_branch_removes_it_from_the_remote(
    qtbot, remote_and_clone, make_window, monkeypatch
):
    """Sidebar remote-branch menu -> Delete: the branch leaves the bare
    remote while master stays."""
    remote, clone = remote_and_clone
    git(clone, "branch", "feature")
    git(clone, "push", "-q", "origin", "feature")
    assert remote_ref(remote, "refs/heads/feature") is not None
    window = _open(qtbot, make_window, clone, commits=1)
    asked = answer_questions(monkeypatch, QMessageBox.Yes)

    window._sidebar.remote_branch_delete_requested.emit("origin", "feature")

    qtbot.waitUntil(lambda: remote_ref(remote, "refs/heads/feature") is None, timeout=TIMEOUT)
    _wait_for_remote_op_to_finish(qtbot, window)
    assert asked == ["Delete Remote Branch"]
    assert remote_ref(remote, "refs/heads/master") == git(clone, "rev-parse", "master")
    # The remote-tracking ref goes with it, so the sidebar stops listing it.
    qtbot.waitUntil(
        lambda: sidebar_section(window, "REMOTE BRANCHES") == ["origin/master"], timeout=TIMEOUT
    )


def test_force_push_after_a_rejected_push_replaces_the_remote_branch(
    qtbot, tmp_path, remote_and_clone, make_window, monkeypatch
):
    """A teammate pushed to master and this clone diverged from it. Push is
    refused as non-fast-forward, the person agrees to force, and only then
    does the remote's master become this clone's."""
    remote, clone = remote_and_clone
    teammate = clone_remote(remote, tmp_path / "teammate")
    teammates = write_commit(teammate, "theirs.txt", "theirs\n", "Teammate's work")
    git(teammate, "push", "-q", "origin", "master")
    mine = write_commit(clone, "mine.txt", "mine\n", "My work")
    git(clone, "fetch", "-q", "origin")  # knows the teammate's tip, as a pull would leave it
    assert remote_ref(remote, "refs/heads/master") == teammates
    window = _open(qtbot, make_window, clone, commits=3)  # the base, mine and theirs
    remote_tips_when_asked: list[str | None] = []

    def _force_it(parent, title, *args, **kwargs):
        remote_tips_when_asked.append(remote_ref(remote, "refs/heads/master"))
        return QMessageBox.Yes

    monkeypatch.setattr(QMessageBox, "warning", staticmethod(_force_it))

    window._graph.push_requested.emit()

    qtbot.waitUntil(lambda: remote_ref(remote, "refs/heads/master") == mine, timeout=TIMEOUT)
    _wait_for_remote_op_to_finish(qtbot, window)
    # The plain push was refused before the person was asked, and left the
    # remote alone: only the force push could have replaced the teammate's tip.
    assert remote_tips_when_asked == [teammates]
