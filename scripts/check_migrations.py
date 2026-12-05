"""CI check: migrations build from empty, match models, and roll back cleanly."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TEMP_DIR = Path(tempfile.mkdtemp(prefix="shramik-migrations-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(TEMP_DIR / 'migration-check.db').as_posix()}"
os.environ["SHRAMIK_DATA_DIR"] = str(TEMP_DIR / "data")

from alembic import command  # noqa: E402

from backend.migrations import (  # noqa: E402
    alembic_config,
    assert_database_current,
    upgrade_database,
)


def main() -> None:
    upgrade_database()
    assert_database_current()

    # Autogenerate must not find model changes outside a revision.
    command.check(alembic_config())

    # A full rollback must work, and the same database must upgrade again.
    command.downgrade(alembic_config(), "base")
    upgrade_database()
    print(f"Migrations OK: {assert_database_current()}")


if __name__ == "__main__":
    main()
