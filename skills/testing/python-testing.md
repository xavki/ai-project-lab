---
name: python-testing
description: Pytest conventions
triggers: .py, pytest, python
roles: developer, reviewer
ecc: python-testing
---
- Tests in `tests/test_*.py`; use plain `assert`, `pytest.raises(Exc, match=...)` and `pytest.mark.parametrize` for tables of cases.
- Use the `tmp_path` fixture for files and `monkeypatch` for environment variables; never touch real user files.
- Keep fixtures small and local; share them through `conftest.py` only when reused.
- Make the package importable in tests (package layout or `pythonpath` in pytest config) instead of editing `sys.path` in each test.
