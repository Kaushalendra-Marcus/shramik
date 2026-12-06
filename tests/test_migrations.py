"""Alembic adoption, expected-revision checks and legacy data preservation."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from backend.migrations import head_revision

ROOT = Path(__file__).resolve().parents[1]


def _env(database: Path, data_dir: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{database.as_posix()}"
    env["SHRAMIK_DATA_DIR"] = str(data_dir)
    env["PYTHONPATH"] = str(ROOT)
    return env


def _run(args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def test_legacy_demo_database_is_stamped_without_data_loss(tmp_path):
    database = tmp_path / "legacy.db"
    env = _env(database, tmp_path / "data")

    create = _run(
        [
            sys.executable,
            "-c",
            (
                "from backend.database import Base, SessionLocal, engine\n"
                "import backend.models  # noqa: F401\n"
                "from backend.models import Worker\n"
                "Base.metadata.create_all(engine)\n"
                "with SessionLocal() as db:\n"
                "    db.add(Worker(id='legacy-worker', phone='919000000000', name='Legacy'))\n"
                "    db.commit()\n"
            ),
        ],
        env,
    )
    assert create.returncode == 0, create.stderr

    migrated = _run([sys.executable, "-m", "backend.cli", "migrate"], env)
    assert migrated.returncode == 0, migrated.stderr

    with sqlite3.connect(database) as connection:
        worker = connection.execute(
            "select name from workers where id = 'legacy-worker'"
        ).fetchone()
        revision = connection.execute("select version_num from alembic_version").fetchone()
    assert worker == ("Legacy",)
    assert revision == (head_revision(),)


def test_unmanaged_database_fails_the_startup_check(tmp_path):
    database = tmp_path / "empty.db"
    env = _env(database, tmp_path / "data")
    check = _run(
        [
            sys.executable,
            "-c",
            "from backend.migrations import assert_database_current; assert_database_current()",
        ],
        env,
    )
    assert check.returncode != 0
    assert "Database schema is not current" in check.stderr
    assert "backend.cli migrate" in check.stderr
