from migration import migrate_user


def test_missing_address_fields() -> None:
    flat_no_address = {
        "id": 102,
        "name": "Bob Jones",
        "email": "bob@example.com",
    }
    migrated = migrate_user(flat_no_address)
    assert migrated["address"] is None, "Empty address fields should result in address=None"


def test_empty_string_address_fields() -> None:
    flat_empty_address = {
        "id": 103,
        "name": "Charlie",
        "email": "charlie@example.com",
        "street": "",
        "city": "",
        "zipcode": "",
    }
    migrated = migrate_user(flat_empty_address)
    assert migrated["address"] is None, "Empty string address fields should result in address=None"
