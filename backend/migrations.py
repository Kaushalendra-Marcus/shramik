"""Alembic helpers shared by the CLI, startup check and tests."""

from __future__ import annotations

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect

from backend.config import BASE_DIR, EXPECTED_DB_REVISION
from backend.database import engine

ALEMBIC_INI = BASE_DIR / "alembic.ini"


def alembic_config() -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(BASE_DIR / "alembic"))
    return config


def head_revision() -> str:
    head = ScriptDirectory.from_config(alembic_config()).get_current_head()
    if head is None:  # pragma: no cover - a repository without migrations
        raise RuntimeError("No Alembic head revision is available.")
    return head


def current_revision() -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def upgrade_database() -> str:
    """Upgrade to head, adopting a pre-Alembic demo schema once if needed."""

    config = alembic_config()
    inspector = inspect(engine)
    has_version_table = inspector.has_table("alembic_version")
    has_legacy_schema = inspector.has_table("workers")

    # The first release used create_all. Stamp that exact schema as the
    # baseline so an existing data/shramik.db upgrades without data loss.
    if not has_version_table and has_legacy_schema:
        command.stamp(config, "head")

    command.upgrade(config, "head")
    return head_revision()


def assert_database_current() -> str:
    """Fail fast when the schema was not migrated to the expected revision."""

    expected = head_revision()
    if EXPECTED_DB_REVISION and EXPECTED_DB_REVISION != expected:
        raise RuntimeError(
            "Release manifest expects database revision "
            f"{EXPECTED_DB_REVISION}, but this build contains {expected}. "
            "Deploy the matching application and migration revision together."
        )

    actual = current_revision()
    if actual != expected:
        raise RuntimeError(
            "Database schema is not current "
            f"(expected {expected}, found {actual or 'unmanaged'}). "
            "Run `python -m backend.cli migrate` before starting the app."
        )
    return expected
