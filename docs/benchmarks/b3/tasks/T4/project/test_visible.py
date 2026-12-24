from migration import migrate_user


def test_standard_user_migration() -> None:
    flat = {
        "id": 101,
        "name": "Alice Smith",
        "email": "alice@example.com",
        "street": "123 Main St",
        "city": "Springfield",
        "zipcode": "12345",
    }
    migrated = migrate_user(flat)
    assert migrated["id"] == 101
    assert migrated["name"] == "Alice Smith"
    assert migrated["email"] == "alice@example.com"
    assert migrated["address"] == {
        "street": "123 Main St",
        "city": "Springfield",
        "zipcode": "12345",
    }


def test_null_address_columns_give_no_address() -> None:
    flat = {"id": 104, "name": "Dana", "email": "dana@example.com", "street": None, "city": None, "zipcode": None}
    migrated = migrate_user(flat)
    assert "address" in migrated and migrated["address"] is None
