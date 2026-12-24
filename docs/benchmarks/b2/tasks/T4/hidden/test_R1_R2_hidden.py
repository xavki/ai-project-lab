from t4_mod import migrate_user
def test_R1_R2_idempotency():
    u = {'first_name': 'Jane', 'last_name': 'Smith'}
    res1 = migrate_user(u)
    res2 = migrate_user(res1)
    assert res2['full_name'] == 'Jane Smith'
