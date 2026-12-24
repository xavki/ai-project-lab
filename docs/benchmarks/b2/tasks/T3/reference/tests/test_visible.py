from t3_mod import sanitize_json
def test_top_level_proto():
    res = sanitize_json({'__proto__': 'bad', 'a': 1})
    assert 'a' in res and '__proto__' not in res
