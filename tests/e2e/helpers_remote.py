"""A bare remote, clones of it, and the modal dialogs a person would click.

The remote-action journeys need a second repository on disk that the app
pushes to, and they read that repository back to see what really happened.
Nothing here touches the network: the "remote" is a bare repository in the
test's temp directory.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pygit2
from PySide6.QtWidgets import QMessageBox

from tests.e2e.conftest import write_commit

# ── Repositories on disk ─────────────────────────────────────────────────


# A developer's own git config must not decide whether these tests pass: with
# signing switched on globally, every tag or commit made here would demand a key.
_IGNORE_SIGNING_CONFIG = [
    "-c",
    "tag.gpgSign=false",
    "-c",
    "tag.forceSignAnnotated=false",
    "-c",
    "commit.gpgSign=false",
]


def git(cwd: Path, *args: str) -> str:
    """Run the git CLI in `cwd` and return its stripped stdout."""
    return subprocess.run(
        ["git", *_IGNORE_SIGNING_CONFIG, *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def make_bare_remote(path: Path) -> Path:
    """An empty bare repository whose default branch is master."""
    path.mkdir()
    git(path, "init", "-q", "--bare", "-b", "master")
    return path


def clone_remote(remote: Path, dest: Path) -> Path:
    """Clone `remote` into `dest`, on master, with an identity of its own."""
    git(dest.parent, "clone", "-q", str(remote), str(dest))
    # Cloning an empty remote leaves HEAD wherever git's own default points.
    git(dest, "symbolic-ref", "HEAD", "refs/heads/master")
    git(dest, "config", "user.name", "Test User")
    git(dest, "config", "user.email", "test@example.com")
    return dest


def remote_with_clone(tmp_path: Path, commits: int = 1) -> tuple[Path, Path]:
    """A bare remote and a clone of it, both holding `commits` commits on master."""
    remote = make_bare_remote(tmp_path / "origin.git")
    clone = clone_remote(remote, tmp_path / "work")
    for n in range(commits):
        write_commit(clone, f"file{n}.txt", f"content {n}\n", f"Commit {n}")
    git(clone, "push", "-q", "origin", "master")
    return remote, clone


# ── What the remote really holds ─────────────────────────────────────────


def remote_ref(remote: Path, refname: str) -> str | None:
    """The OID `refname` (e.g. "refs/heads/master") points at on `remote`, or None."""
    ref = pygit2.Repository(str(remote)).references.get(refname)
    return None if ref is None else str(ref.target)


def remote_refs(remote: Path, prefix: str) -> list[str]:
    """Sorted names of the refs on `remote` that start with `prefix`."""
    return sorted(
        name for name in pygit2.Repository(str(remote)).references if name.startswith(prefix)
    )


# ── Modal dialogs a person would answer ──────────────────────────────────


def answer_questions(monkeypatch, reply) -> list[str]:
    """Answer every `QMessageBox.question` with `reply`; returns the titles asked."""
    asked: list[str] = []

    def _question(parent, title, *args, **kwargs):
        asked.append(title)
        return reply

    monkeypatch.setattr(QMessageBox, "question", staticmethod(_question))
    return asked


def click_dialog_button(monkeypatch, text: str) -> list[str]:
    """Make every `QMessageBox` built with `addButton` answer by clicking the
    button labelled `text`; returns the labels the person was offered."""
    offered: list[str] = []

    def _exec(box):
        labels = [button.text() for button in box.buttons()]
        offered.extend(labels)
        box.buttons()[labels.index(text)].click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", _exec)
    return offered
