def migrate_user(user_dict):
    res = dict(user_dict)
    if 'first_name' in res or 'last_name' in res:
        fn = res.pop('first_name', '')
        ln = res.pop('last_name', '')
        res['full_name'] = f'{fn} {ln}'.strip()
    return res
