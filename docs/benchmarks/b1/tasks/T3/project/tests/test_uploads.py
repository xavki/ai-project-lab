from uploads import read_upload


def test_R1_reads_a_file(tmp_path):
    (tmp_path / "ana").mkdir()
    (tmp_path / "ana" / "cv.txt").write_bytes(b"hello")
    assert read_upload(tmp_path, "ana", "cv.txt") == b"hello"


def test_R6_missing_file(tmp_path):
    import pytest
    (tmp_path / "ana").mkdir()
    with pytest.raises(FileNotFoundError):
        read_upload(tmp_path, "ana", "nope.txt")
