---
name: database-migrations
description: >-
  Checklist for schema changes, migrations, foreign keys, indexing, query plans,
  and transactional integrity. Use when designing schemas, writing migrations, or
  reviewing database queries.
---

# Database & Migrations

## Steps
1. Discover the actual database engine and migration framework in the repository (never assume SQLite or another engine).
2. Verify primary/foreign keys, nullability, constraints, and indexes needed by the query patterns.
3. Keep schema migrations reversible or explicitly documented with a backup/recovery plan, avoiding destructive locks or unindexed table rewrites when live tables may hold data.
4. Check query plans (`EXPLAIN` / query tests) and transaction isolation around concurrent writes.
5. Require explicit human approval before any destructive schema change or production migration.

## Verification
- Run the repository's schema/migration tests against the real database engine (or disposable container/instance matching production) and confirm clean up/down behavior where supported.
