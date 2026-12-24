from typing import Any


def migrate_user(flat_record: dict[str, Any]) -> dict[str, Any]:
    street = flat_record.get("street") or ""
    city = flat_record.get("city") or ""
    zipcode = flat_record.get("zipcode") or ""

    if not street and not city and not zipcode:
        address = None
    else:
        address = {
            "street": street,
            "city": city,
            "zipcode": zipcode,
        }

    return {
        "id": flat_record["id"],
        "name": flat_record["name"],
        "email": flat_record["email"],
        "address": address,
    }
