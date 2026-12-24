from typing import Any


def migrate_user(flat_record: dict[str, Any]) -> dict[str, Any]:
    street, city, zipcode = (flat_record.get(k) for k in ("street", "city", "zipcode"))
    # Naive: treats absent and None as missing, but not empty strings
    if street is None and city is None and zipcode is None:
        address = None
    else:
        address = {"street": street or "", "city": city or "", "zipcode": zipcode or ""}
    return {
        "id": flat_record["id"],
        "name": flat_record["name"],
        "email": flat_record["email"],
        "address": address,
    }
