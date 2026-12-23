from git_gui.domain.entities import LineKind
from git_gui.infrastructure.pygit2._helpers import _synthesise_conflict_hunk, conflict_hunks

_TWO_BLOCKS = "x\n<<<<<<< a\n1\n=======\n2\n>>>>>>> b\ny\n<<<<<<< a\n3\n=======\n4\n>>>>>>> b\n"


def test_each_marked_block_becomes_one_hunk():
    hunks = conflict_hunks(_TWO_BLOCKS)
    assert [h.header for h in hunks] == ["@@ -2,5 +2,5 @@", "@@ -8,5 +8,5 @@"]
    assert hunks[0].lines[1] == (LineKind.REMOVED, "1\n")
    assert hunks[0].lines[3] == (LineKind.ADDED, "2\n")


def test_text_without_markers_has_no_hunks():
    assert conflict_hunks("a\n") == []


def test_only_a_newline_ends_a_line():
    hunks = conflict_hunks("<<<<<<< a\n1\f2\u20283\n=======\n>>>>>>> b")
    assert hunks[0].lines[1] == (LineKind.REMOVED, "1\f2\u20283\n")
    assert hunks[0].lines[-1] == (LineKind.CONTEXT, ">>>>>>> b\n")


def test_a_conflicted_file_is_read_with_its_line_endings_normalised(tmp_path):
    (tmp_path / "f").write_bytes(_TWO_BLOCKS.replace("\n", "\r\n").encode())
    assert _synthesise_conflict_hunk(str(tmp_path), "f") == conflict_hunks(_TWO_BLOCKS)


def test_a_missing_conflicted_file_has_no_hunks(tmp_path):
    assert _synthesise_conflict_hunk(str(tmp_path), "absent") == []
