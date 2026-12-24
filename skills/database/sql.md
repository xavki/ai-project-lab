---
name: sql-databases
description: Relational schema and query practices
triggers: sql, sqlite, postgres, postgresql, mysql, database, db, orm, sqlalchemy, prisma, migration, migrations
roles: developer, reviewer
ecc: postgres-patterns
---
- Explicit schema: primary keys, NOT NULL where required, foreign keys with ON DELETE behaviour, unique constraints for natural keys.
- Index the columns used in WHERE, JOIN and ORDER BY of frequent queries.
- Migrations for schema changes; never edit a migration that was already applied.
- Transactions around multi-step writes; parameterized queries only.
- Tests use an isolated database per test (temporary SQLite or a rolled-back transaction).
