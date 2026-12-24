import pytest

from uploads import read_upload


@pytest.fixture
def root(tmp_path):
    (tmp_path / "ana" / "docs").mkdir(parents=True)
    (tmp_path / "ana" / "cv.txt").write_bytes(b"hello")
    (tmp_path / "ana" / "docs" / "a.txt").write_bytes(b"nested")
    (tmp_path / "bob").mkdir()
    (tmp_path / "bob" / "secret.txt").write_bytes(b"bob's")
    (tmp_path / "top.txt").write_bytes(b"root file")
    return tmp_path


def test_R1_reads_files_and_subfolders(root):
    assert read_upload(root, "ana", "cv.txt") == b"hello"
    assert read_upload(root, "ana", "docs/a.txt") == b"nested"
    assert read_upload(str(root), "ana", "cv.txt") == b"hello"


@pytest.mark.parametrize("name", ["../top.txt", "docs/../../top.txt", "../bob/secret.txt", "docs/../../bob/secret.txt"])
def test_R2_traversal_is_denied(root, name):
    with pytest.raises(PermissionError):
        read_upload(root, "ana", name)


@pytest.mark.parametrize("name", ["/etc/passwd", "C:\\Windows\\win.ini", "\\\\server\\share\\f"])
def test_R3_absolute_is_denied(root, name):
    with pytest.raises(PermissionError):
        read_upload(root, "ana", name)


def test_R3_absolute_path_to_an_existing_file_is_denied(root):
    with pytest.raises(PermissionError):
        read_upload(root, "ana", str(root / "bob" / "secret.txt"))


@pytest.mark.parametrize("user_id", ["../bob", "Bob", "", "ana/../bob", "a b"])
def test_R4_user_id_validated(root, user_id):
    with pytest.raises(ValueError):
        read_upload(root, user_id, "cv.txt")


@pytest.mark.parametrize("name", ["", "cv.txt\x00.png"])
def test_R5_empty_or_nul_name(root, name):
    with pytest.raises(ValueError):
        read_upload(root, "ana", name)


def test_R6_missing_and_directory(root):
    with pytest.raises(FileNotFoundError):
        read_upload(root, "ana", "nope.txt")
    with pytest.raises(IsADirectoryError):
        read_upload(root, "ana", "docs")
