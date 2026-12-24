from typing import Any


def migrate_user(flat_record: dict[str, Any]) -> dict[str, Any]:
    street = flat_record.get("street")
    city = flat_record.get("city")
    zipcode = flat_record.get("zipcode")

    def is_missing(value: Any) -> bool:
        return value is None or value == ""

    if is_missing(street) and is_missing(city) and is_missing(zipcode):
        address = None
    else:
        address = {
            "street": street if not is_missing(street) else "",
            "city": city if not is_missing(city) else "",
            "zipcode": zipcode if not is_missing(zipcode) else "",
        }

    return {
        "id": flat_record["id"],
        "name": flat_record["name"],
        "email": flat_record["email"],
        "address": address,
    }
