"""The rebase forecast against real repositories, checked against what git then does."""

from __future__ import annotations

import contextlib
import tempfile
from types import SimpleNamespace

import pytest

from git_gui.domain.ports import ForecastTimedOut
from git_gui.infrastructure.pygit2 import forecast_ops
from tests.infrastructure.forecast_helpers import Sandbox


class Stack(Sandbox):
    """`topic`, checked out, holds three commits; the second clashes with `main`."""

    def __init__(self, path) -> None:
        super().__init__(path)
        self.commit("base", a="base\n")
        self.git("switch", "-q", "-c", "topic")
        self.commit("first", b="one\n")
        self.commit("clash", a="theirs\n")
        self.commit("third", c="three\n")
        self.git("switch", "-q", "main")
        self.commit("ours", a="ours\n")
        self.git("switch", "-q", "topic")

    def read_ref(self, ref: str) -> str:
        return self.oid(ref)

    def cherry_pick_onto(self, branch: str, rev: str) -> None:
        oid = self.oid(rev)
        self.git("switch", "-q", branch)
        self.git("cherry-pick", oid)
        self.git("switch", "-q", "topic")


@pytest.fixture
def stack(tmp_path):
    return Stack(tmp_path / "repo")


@pytest.fixture
def two_edits(tmp_path):
    """The second commit edits what the first adds, so it needs the first's result."""
    box = Sandbox(tmp_path / "repo")
    box.commit("base", a="base\n")
    box.git("switch", "-q", "-c", "topic")
    box.commit("add", b="one\n")
    box.commit("edit", b="two\n")
    box.git("switch", "-q", "main")
    box.commit("ours", a="ours\n")
    box.git("switch", "-q", "topic")
    return box


def _forecast(box: Sandbox, max_seconds: float = 60):
    return box.repo.forecast_rebase(box.oid("main"), "main", max_seconds)


def test_a_rebase_forecast_stops_where_the_rebase_stops(stack):
    forecast = _forecast(stack)
    with pytest.raises(RuntimeError):
        stack.repo.rebase("main")

    assert forecast.stop.oid == stack.read_ref("REBASE_HEAD")
    assert (forecast.stop.position, forecast.stop.total) == (2, 3)
    assert forecast.stop.subject == "clash"
    assert {f.path for f in forecast.files} == stack.conflicted_paths() == {"a.txt"}


def test_the_sides_of_a_rebase_are_the_target_and_the_commit(stack):
    hunk = _forecast(stack).files[0].hunks[0]

    assert hunk.lines[0][1] == "<<<<<<< main\n"
    assert hunk.lines[-1][1] == f'>>>>>>> {stack.oid("topic~1")[:7]} "clash"\n'


def test_a_commit_the_target_already_has_is_not_counted(stack):
    stack.cherry_pick_onto("main", "topic~2")

    assert _forecast(stack).stop.total == 2


def test_running_out_of_time_raises(stack):
    with pytest.raises(ForecastTimedOut):
        _forecast(stack, 0)


def test_time_is_checked_before_each_commit(stack, monkeypatch):
    # In time for the call and the listing, too late for the first commit.
    clock = iter([0.0, 0.0, 100.0])
    monkeypatch.setattr(forecast_ops, "time", SimpleNamespace(monotonic=lambda: next(clock)))

    with pytest.raises(ForecastTimedOut, match="replayed 0 of 3"):
        _forecast(stack)


def test_a_clean_rebase_has_no_stop(two_edits):
    forecast = _forecast(two_edits)

    assert (forecast.has_conflicts, forecast.stop) == (False, None)


def test_a_merge_commit_in_the_branch_is_left_out(stack):
    stack.git("switch", "-q", "-c", "side", "topic~2")
    stack.commit("side", d="side\n")
    stack.git("switch", "-q", "topic")
    stack.git("merge", "-q", "--no-ff", "side")

    assert _forecast(stack).stop.total == 4


def test_a_rebase_forecast_writes_nothing(stack, tmp_path, monkeypatch):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    before = stack.snapshot()

    _forecast(stack)

    assert stack.snapshot() == before
    assert list(scratch.iterdir()) == []


def test_nothing_to_replay_is_clean(two_edits):
    box = two_edits
    box.git("switch", "-q", "main")

    forecast = _forecast(box)

    assert (forecast.has_conflicts, forecast.stop) == (False, None)


class PartialClone(Sandbox):
    """A blobless clone of *source*, on `topic`: it holds the files of that tip only."""

    def __init__(self, source: Sandbox, path) -> None:
        source.git("config", "uploadpack.allowFilter", "true")
        source.git("clone", "-q", "--filter=blob:none", source.path.as_uri(), str(path))
        self.path = path
        self.git("switch", "-q", "topic")

    def object_files(self) -> set[str]:
        objects = self.path / ".git" / "objects"
        return {str(p.relative_to(objects)) for p in objects.rglob("*") if p.is_file()}


def test_a_rebase_forecast_downloads_nothing_into_a_partial_clone(tmp_path):
    source = Sandbox(tmp_path / "source")
    source.commit("base", a="base\n")
    source.git("switch", "-q", "-c", "topic")
    source.commit("first", a="one\n")
    source.commit("second", a="two\n")
    source.git("switch", "-q", "main")
    source.commit("ours", a="ours\n")
    source.commit("more", a="more\n")
    clone = PartialClone(source, tmp_path / "clone")
    assert "?" in clone.git("rev-list", "--objects", "--all", "--missing=print")
    before = clone.object_files()

    # It may go unchecked instead of answering.
    with contextlib.suppress(Exception):
        clone.repo.forecast_rebase(clone.oid("origin/main"), "main", 60)

    assert clone.object_files() == before
