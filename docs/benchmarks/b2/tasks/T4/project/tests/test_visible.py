from t4_mod import migrate_user
def test_migrate():
    u = {'first_name': 'John', 'last_name': 'Doe'}
    res = migrate_user(u)
    assert res['full_name'] == 'John Doe'
