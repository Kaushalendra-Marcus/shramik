# Database migrations

The schema is managed by Alembic. Application startup never creates or alters
tables; it only verifies that the database is at the expected revision.

## Commands

```bash
# Apply every pending migration (also adopts a pre-Alembic demo database once)
.venv/bin/python -m backend.cli migrate

# Create a revision after changing backend/models.py
.venv/bin/alembic revision --autogenerate -m "add example column"

# Verify the database is at head
.venv/bin/python -m backend.cli check

# Seed or replace demo data explicitly
.venv/bin/python -m backend.cli seed
.venv/bin/python -m backend.cli reset-demo

# Run the CI migration check (empty database, model drift, rollback)
.venv/bin/python scripts/check_migrations.py
```

`make run` and the Docker entrypoint run `migrate` first. The Render service
uses the same entrypoint, so a deploy applies migrations before uvicorn starts.

## Existing demo databases

Databases created by the old `create_all` startup path have no
`alembic_version` table. `backend.cli migrate` detects the baseline tables and
stamps revision `0001_baseline` before upgrading. No rows are deleted.

## Expand / contract

Production changes use expand and contract rather than destructive rewrites:

1. **Expand:** add nullable columns or new tables, backfill in batches, and keep
   the previous application version working.
2. **Switch:** deploy code that reads the new shape. Keep dual writes while old
   instances drain.
3. **Contract:** remove the old column or table in a later release, after a
   rollback window.

Every revision must have a tested `downgrade()`. If a change is intentionally
irreversible, the downgrade must fail loudly and the migration must state the
data-loss impact in its docstring.

## Deployment expectations

- Run migrations as a separate job or entrypoint step before starting the new
  app version, not from request handlers.
- Use a migration role with DDL rights and a runtime role without them.
- Set a lock timeout and statement timeout for PostgreSQL migrations.
- Create large indexes concurrently outside a transaction.
- Backfill in batches so table locks stay short.
- Record the expected head revision in the release manifest and fail the deploy
  if `backend.cli check` does not match.
- Test rollback in staging before each release.

## Current baseline

`0001_baseline` creates `workers`, `documents`, `applications`, `messages` and
`case_notes`, including their foreign keys, unique constraints and hot-path
indexes. The baseline is intentionally a single revision because the repository
started from the demo schema; all later changes must be incremental.
