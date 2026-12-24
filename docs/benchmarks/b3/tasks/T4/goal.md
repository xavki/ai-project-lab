# Task T4: ORM Schema Migration & JSON Document Nested Mapping

Implement nested document migration in `migration.py`.
`migrate_user(flat_record)` must transform flat relational records into nested user documents.
Address fields (`street`, `city`, `zipcode`) must be nested inside an `address` dictionary.
The returned document must always contain the `address` key. An address field counts as missing when it is absent,
`None` or an empty string. If all three address fields are missing, `address` must be `None` (the key is kept, never
omitted), avoiding empty `{"street": "", "city": "", "zipcode": ""}` dictionaries.
