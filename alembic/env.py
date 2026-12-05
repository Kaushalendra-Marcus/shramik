"""Alembic environment for the Shramik Saathi database."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from alembic.operations import ops
from sqlalchemy import engine_from_config, pool

from backend import models  # noqa: F401 - register metadata
from backend.config import DATABASE_URL
from backend.database import Base

config = context.config
config.set_main_option("sqlalchemy.url", DATABASE_URL.replace("%", "%%"))

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def reject_destructive_autogenerate(_context, _revision, directives) -> None:
    """Make drops a deliberate, hand-written migration decision."""

    for directive in directives:
        for operation in directive.upgrade_ops.ops:
            if isinstance(operation, (ops.DropTableOp, ops.DropColumnOp)):
                raise ValueError(
                    "Autogenerate produced a destructive operation. "
                    "Write the expand/contract migration manually and document "
                    "its rollback and data-loss impact."
                )



def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        render_as_batch=True,
        process_revision_directives=reject_destructive_autogenerate,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=True,
            process_revision_directives=reject_destructive_autogenerate,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
