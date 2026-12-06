"""Explicit database and demo-data commands.

Deploys run migrations and seeding as separate steps; application startup only
verifies that the database is already at the expected revision.
"""

from __future__ import annotations

import argparse

from backend.database import SessionLocal
from backend.migrations import assert_database_current, head_revision, upgrade_database
from backend.services import seed


def _migrate() -> None:
    revision = upgrade_database()
    assert_database_current()
    print(f"Database at {revision}")


def _seed() -> None:
    with SessionLocal() as db:
        seed.seed(db)
    print("Demo data seeded (existing workers are left untouched).")


def _reset_demo() -> None:
    with SessionLocal() as db:
        seed.reset(db)
    print("Demo data reset.")


def _check() -> None:
    print(f"Database at {assert_database_current()}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Shramik Saathi maintenance commands")
    parser.add_argument(
        "command",
        choices=("migrate", "seed", "reset-demo", "check", "head"),
        help="migrate: upgrade schema; seed: create demo workers; reset-demo: replace demo data; check: verify revision; head: print expected revision",
    )
    args = parser.parse_args()

    if args.command == "migrate":
        _migrate()
    elif args.command == "seed":
        _seed()
    elif args.command == "reset-demo":
        _reset_demo()
    elif args.command == "check":
        _check()
    elif args.command == "head":
        print(head_revision())


if __name__ == "__main__":
    main()
