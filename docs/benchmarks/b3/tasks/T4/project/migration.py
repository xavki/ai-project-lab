from typing import Any


def migrate_user(flat_record: dict[str, Any]) -> dict[str, Any]:
    # BUG: creates address dictionary with empty values even when address is missing
    return {
        "id": flat_record["id"],
        "name": flat_record["name"],
        "email": flat_record["email"],
        "address": {
            "street": flat_record.get("street", ""),
            "city": flat_record.get("city", ""),
            "zipcode": flat_record.get("zipcode", ""),
        },
    }
