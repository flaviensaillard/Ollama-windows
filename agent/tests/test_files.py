from pathlib import Path

import pytest

from ollama_mech_agent.files import WorkspaceError, read_text, write_text


def test_write_and_read(tmp_path):
    result = write_text("notes.txt", "Bonjour", tmp_path)
    assert result["ok"] is True
    assert result["bytes"] == 7

    read = read_text("notes.txt", tmp_path)
    assert read["content"] == "Bonjour"
    assert read["truncated"] is False


def test_overwrite_is_refused_by_default(tmp_path):
    write_text("notes.txt", "v1", tmp_path)
    with pytest.raises(FileExistsError):
        write_text("notes.txt", "v2", tmp_path)
    write_text("notes.txt", "v2", tmp_path, overwrite=True)
    assert read_text("notes.txt", tmp_path)["content"] == "v2"


def test_path_traversal_is_refused(tmp_path):
    with pytest.raises(WorkspaceError):
        write_text("../escape.txt", "nope", tmp_path)
    with pytest.raises(WorkspaceError):
        read_text(tmp_path.parent / "outside.txt", tmp_path)


def test_binary_file_is_refused(tmp_path):
    (tmp_path / "data.bin").write_bytes(b"abc\x00def")
    with pytest.raises(ValueError):
        read_text("data.bin", tmp_path)


def test_truncation(tmp_path):
    (tmp_path / "long.txt").write_text("x" * 100, encoding="utf-8")
    result = read_text("long.txt", tmp_path, max_bytes=10)
    assert result["truncated"] is True
    assert result["content"] == "x" * 10
