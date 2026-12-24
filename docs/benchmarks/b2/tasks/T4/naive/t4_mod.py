def migrate_user(user_dict):
    # BUG: fails if run twice or if full_name already present
    fn = user_dict.pop('first_name')
    ln = user_dict.pop('last_name')
    user_dict['full_name'] = f'{fn} {ln}'
    return user_dict
