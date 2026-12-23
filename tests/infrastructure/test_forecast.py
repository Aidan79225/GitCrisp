"""The conflict forecast against real repositories, checked against what git then does."""

from __future__ import annotations

import subprocess
import tempfile

import pytest

from git_gui.domain.entities import ConflictKind, LineKind
from git_gui.infrastructure.pygit2 import Pygit2Repository
from tests.infrastructure.forecast_helpers import Sandbox


@pytest.fixture
def sandbox(tmp_path):
    return Sandbox(tmp_path / "repo")


@pytest.fixture
def clash(sandbox):
    return sandbox.diverge({"a": "base\n"}, {"a": "theirs\n"}, {"a": "ours\n"})


def _merge_forecast(box: Sandbox):
    return box.repo.forecast_merge(box.oid("topic"), "topic")


def test_a_merge_forecast_names_the_files_the_merge_conflicts_in(clash):
    forecast = _merge_forecast(clash)
    clash.repo.merge("topic")

    assert {f.path for f in forecast.files} == clash.conflicted_paths() == {"a.txt"}
    assert forecast.files[0].kind is ConflictKind.CONTENT


def test_a_forecast_writes_nothing(clash, tmp_path, monkeypatch):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    before = clash.snapshot()

    _merge_forecast(clash)
    # Picking a root commit makes the forecast store an empty tree.
    clash.repo.forecast_cherry_pick(clash.oid("main~1"))

    assert clash.snapshot() == before
    assert list(scratch.iterdir()) == []


def test_the_sides_carry_their_names(clash):
    hunk = _merge_forecast(clash).files[0].hunks[0]

    assert hunk.lines[0][1] == "<<<<<<< main\n"
    assert hunk.lines[-1][1] == ">>>>>>> topic\n"


def test_a_detached_head_is_named_by_its_short_oid(clash):
    clash.git("switch", "-q", "--detach")

    hunk = _merge_forecast(clash).files[0].hunks[0]

    assert hunk.lines[0][1] == f"<<<<<<< {clash.oid('HEAD')[:7]}\n"


def test_a_clean_merge_has_no_conflicts(sandbox):
    sandbox.diverge({"a": "base\n"}, {"b": "theirs\n"}, {"c": "ours\n"})

    assert not _merge_forecast(sandbox).has_conflicts


def test_a_cherry_pick_forecast_matches_the_cherry_pick(clash):
    oid = clash.oid("topic")
    forecast = clash.repo.forecast_cherry_pick(oid)
    clash.repo.cherry_pick(oid)

    assert {f.path for f in forecast.files} == clash.conflicted_paths() == {"a.txt"}
    assert forecast.files[0].hunks[0].lines[-1][1] == f'>>>>>>> {oid[:7]} "theirs"\n'


def test_a_revert_forecast_matches_the_revert(sandbox):
    sandbox.commit("base", a="one\n")
    oid = sandbox.commit("second", a="two\n")
    sandbox.commit("third", a="three\n")

    forecast = sandbox.repo.forecast_revert(oid)
    sandbox.repo.revert_commit(oid)

    assert {f.path for f in forecast.files} == sandbox.conflicted_paths() == {"a.txt"}
    assert forecast.files[0].hunks[0].lines[-1][1] == f'>>>>>>> before {oid[:7]} "second"\n'


def test_a_merge_commit_is_picked_against_its_first_parent(sandbox):
    sandbox.diverge({"a": "base\n", "b": "base\n"}, {"a": "side\n"}, {"b": "first\n"})
    sandbox.git("switch", "-q", "-c", "merged")
    sandbox.git("merge", "-q", "--no-ff", "topic")
    oid = sandbox.oid("HEAD")
    sandbox.git("switch", "-q", "main")
    sandbox.commit("clash with both", a="here\n", b="here\n")

    forecast = sandbox.repo.forecast_cherry_pick(oid)
    sandbox.repo.cherry_pick(oid)

    assert {f.path for f in forecast.files} == sandbox.conflicted_paths() == {"a.txt"}


def test_picking_a_root_commit_that_adds_an_existing_file_conflicts(sandbox):
    sandbox.commit("base", a="ours\n")
    sandbox.git("switch", "-q", "--orphan", "other")
    oid = sandbox.commit("root", a="theirs\n")
    sandbox.git("switch", "-q", "main")

    forecast = sandbox.repo.forecast_cherry_pick(oid)
    sandbox.repo.cherry_pick(oid)

    assert {f.path for f in forecast.files} == sandbox.conflicted_paths() == {"a.txt"}


def test_a_file_added_on_both_sides_has_lines_to_show(sandbox):
    sandbox.diverge({}, {"new": "theirs\n"}, {"new": "ours\n"})

    [file] = _merge_forecast(sandbox).files
    sandbox.repo.merge("topic")

    assert {file.path} == sandbox.conflicted_paths() == {"new.txt"}
    assert file.kind is ConflictKind.CONTENT
    assert [line for _, line in file.hunks[0].lines][1:-1] == ["ours\n", "=======\n", "theirs\n"]


@pytest.mark.parametrize(
    "base, topic, main, kind",
    [
        ("base\n", "changed\n", None, ConflictKind.DELETED_AND_CHANGED),
        ("base\n", None, "changed\n", ConflictKind.DELETED_AND_CHANGED),
        (b"\x00base", b"\x00theirs", b"\x00ours", ConflictKind.BINARY),
        (b"\x00base", "theirs\n", "ours\n", ConflictKind.BINARY),
    ],
    ids=["deleted-here", "deleted-there", "binary", "was-binary"],
)
def test_a_conflict_with_no_lines_to_show(sandbox, base, topic, main, kind):
    sandbox.diverge({"a": base}, {"a": topic}, {"a": main})

    [file] = _merge_forecast(sandbox).files

    assert (file.path, file.kind, file.hunks) == ("a.txt", kind, ())


def test_a_submodule_moved_on_both_sides(sandbox):
    def point_at(oid: str) -> None:
        sandbox.git("update-index", "--add", "--cacheinfo", f"160000,{oid},sub")
        sandbox.git("commit", "-q", "-m", "move sub")

    first, second, third = (sandbox.commit(name) for name in ("1", "2", "3"))
    point_at(first)
    sandbox.git("switch", "-q", "-c", "topic")
    point_at(second)
    sandbox.git("switch", "-q", "main")
    point_at(third)

    [file] = _merge_forecast(sandbox).files

    assert (file.path, file.kind) == ("sub", ConflictKind.SUBMODULE)


def test_a_packed_repository(clash, tmp_path):
    clash.git("repack", "-a", "-d", "-q")
    clash.git("prune-packed")
    assert clash.git("count-objects").startswith("0 objects")
    assert _merge_forecast(clash).files[0].hunks
    # A shared clone holds no objects and reads them through its alternates file.
    subprocess.run(
        ["git", "clone", "-q", "--shared", str(clash.path), str(tmp_path / "clone")], check=True
    )

    borrowed = Pygit2Repository(str(tmp_path / "clone"))

    assert borrowed.forecast_merge(clash.oid("topic"), "topic").files[0].hunks


def test_a_linked_worktree(sandbox, tmp_path):
    sandbox.diverge({"a": "base\n"}, {"a": "theirs\n"}, {"b": "clean against topic\n"})
    sandbox.git("worktree", "add", "-q", "-b", "side", str(tmp_path / "wt"), "main~1")
    (tmp_path / "wt" / "a.txt").write_bytes(b"side\n")
    sandbox.git("-C", str(tmp_path / "wt"), "commit", "-q", "-am", "side")

    forecast = Pygit2Repository(str(tmp_path / "wt")).forecast_merge(sandbox.oid("topic"), "topic")

    assert forecast.files[0].hunks[0].lines[0][1] == "<<<<<<< side\n"


def test_a_file_that_is_not_utf8(sandbox):
    # The two sides differ only in a byte that is not UTF-8 on its own.
    sandbox.diverge({"a": b"caf\n"}, {"a": b"caf\xe8\n"}, {"a": b"caf\xe9\n"})

    [file] = _merge_forecast(sandbox).files

    [hunk] = file.hunks
    assert [line for _, line in hunk.lines][1:-1] == ["caf\ufffd\n", "=======\n", "caf\ufffd\n"]


def test_a_crlf_file(tmp_path):
    def hunks(name: str, end: str):
        box = Sandbox(tmp_path / name).diverge(
            {"a": f"base{end}"}, {"a": f"theirs{end}"}, {"a": f"ours{end}"}
        )
        return _merge_forecast(box).files[0].hunks

    assert hunks("crlf", "\r\n") == hunks("lf", "\n")


@pytest.mark.parametrize(
    "template, ours, theirs",
    [
        ("intro\n{}", "Heading\n=======\nours body\n", "theirs body\n"),
        ("<<<<<<< doc\nx\n=======\ny\n>>>>>>> doc\n\n1\n2\n3\n{}", "ours\n", "theirs\n"),
        ("<<<<<<< doc\n1\n2\n3\n{}", "ours\n", "theirs\n"),
        ("{}", "first\n>>>>>>> quoted\nlast\n", "theirs\n"),
        ("{}", "\x01=======\n\x01\x01text\n", "\x01theirs\n"),
    ],
    ids=["heading-underline", "documentation-block", "lone-marker", "closing-marker", "prefix"],
)
def test_marker_like_lines_of_the_file_are_not_taken_for_markers(sandbox, template, ours, theirs):
    base, main, topic = (template.format(text) for text in ("base\n", ours, theirs))
    sandbox.diverge({"a": base}, {"a": topic}, {"a": main})

    [hunk] = _merge_forecast(sandbox).files[0].hunks

    assert hunk.lines == [
        (LineKind.CONTEXT, "<<<<<<< main\n"),
        *((LineKind.REMOVED, line) for line in ours.splitlines(keepends=True)),
        (LineKind.CONTEXT, "=======\n"),
        *((LineKind.ADDED, line) for line in theirs.splitlines(keepends=True)),
        (LineKind.CONTEXT, ">>>>>>> topic\n"),
    ]


@pytest.mark.parametrize("name", ["中文", "\N{ROCKET}"])
@pytest.mark.parametrize(
    "forecast_of",
    [_merge_forecast, lambda box: box.repo.forecast_cherry_pick(box.oid("topic"))],
    ids=["merge", "cherry-pick"],
)
def test_a_name_outside_latin_1_does_not_lose_the_forecast(sandbox, name, forecast_of):
    sides = [{name: f"{side}\n", "plain": f"{side}\n"} for side in ("base", "theirs", "ours")]
    sandbox.diverge(*sides)

    files = forecast_of(sandbox).files

    assert {f.path for f in files} == {f"{name}.txt", "plain.txt"}
    for file in files:
        lines = [line for _, line in file.hunks[0].lines]
        assert lines[1:-1] == ["ours\n", "=======\n", "theirs\n"]
