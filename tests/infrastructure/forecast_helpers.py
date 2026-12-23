"""A real repository for the conflict forecast tests to build."""

from __future__ import annotations

import subprocess
from pathlib import Path

from git_gui.infrastructure.pygit2 import Pygit2Repository


class Sandbox:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.mkdir()
        self.git("init", "-q", "-b", "main")
        for key, value in (
            ("user.name", "T"),
            ("user.email", "t@e.com"),
            ("core.autocrlf", "false"),
        ):
            self.git("config", key, value)

    @property
    def repo(self) -> Pygit2Repository:
        return Pygit2Repository(str(self.path))

    def git(self, *args: str) -> str:
        done = subprocess.run(["git", *args], cwd=self.path, check=True, capture_output=True)
        return done.stdout.decode().strip()

    def commit(self, message: str, **files: bytes | str | None) -> str:
        """Commit *files*, keyed by name without ".txt"; None deletes one."""
        for name, content in files.items():
            target = self.path / f"{name}.txt"
            if content is None:
                target.unlink()
            else:
                target.write_bytes(content.encode() if isinstance(content, str) else content)
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.oid("HEAD")

    def diverge(self, base: dict, topic: dict, main: dict) -> Sandbox:
        self.commit("base", **base)
        self.git("switch", "-q", "-c", "topic")
        self.commit("theirs", **topic)
        self.git("switch", "-q", "main")
        self.commit("ours", **main)
        return self

    def oid(self, rev: str) -> str:
        return self.git("rev-parse", rev)

    def conflicted_paths(self) -> set[str]:
        return set(self.git("diff", "--name-only", "--diff-filter=U").splitlines())

    def snapshot(self) -> tuple:
        status = self.git("--no-optional-locks", "status", "--porcelain")
        return (
            status,
            self.git("for-each-ref"),
            self.oid("HEAD"),
            (self.path / ".git" / "index").read_bytes(),
            self.git("count-objects", "-v"),
        )
