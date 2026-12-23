"""A scratch repository reads the real one and leaves nothing behind."""

from __future__ import annotations

import os
import tempfile

import pygit2
import pytest

from git_gui.infrastructure.pygit2.scratch_repository import scratch_repository


@pytest.fixture
def scratch_parent(tmp_path, monkeypatch):
    parent = tmp_path / "scratch"
    parent.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(parent))
    return parent


def test_new_objects_stay_out_of_the_repository(tmp_path, scratch_parent):
    real = pygit2.init_repository(str(tmp_path / "repo"))
    existing = real.create_blob(b"already there")

    with scratch_repository(real.path) as repo:
        assert repo[existing].data == b"already there"
        added = repo.create_blob(b"tried out")

    assert added not in real
    assert list(scratch_parent.iterdir()) == []


def test_the_scratch_directory_is_removed_when_the_body_raises(tmp_path, scratch_parent):
    real = pygit2.init_repository(str(tmp_path / "repo"))

    with pytest.raises(RuntimeError, match="boom"), scratch_repository(real.path) as repo:
        repo.create_blob(b"left in the scratch store")
        raise RuntimeError("boom")

    assert list(scratch_parent.iterdir()) == []


def test_a_directory_that_cannot_be_deleted_keeps_the_answer(tmp_path, scratch_parent, monkeypatch):
    real = pygit2.init_repository(str(tmp_path / "repo"))

    def held(*args, **kwargs):
        raise OSError("a virus scanner holds it")

    with monkeypatch.context() as patch:
        with scratch_repository(real.path) as repo:
            answer = str(repo.create_blob(b"tried out"))
            patch.setattr(os, "rmdir", held)

    assert answer
    assert list(scratch_parent.iterdir()) != []
