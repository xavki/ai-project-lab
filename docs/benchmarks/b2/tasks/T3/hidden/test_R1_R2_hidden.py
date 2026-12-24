from t3_mod import sanitize_json
def test_R1_R2_deep_sanitize():
    bad = {'a': {'constructor': 'bad', 'b': {'__proto__': 'bad', 'c': 1}}}
    res = sanitize_json(bad)
    assert res == {'a': {'b': {'c': 1}}}
