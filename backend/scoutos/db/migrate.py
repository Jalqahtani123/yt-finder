"""Run Alembic migrations in-process so upgrades happen on container start."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from . import search_index
from .session import Database

MIGRATIONS = Path(__file__).parent / "migrations"


def alembic_config(url: str) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def pending(db: Database) -> bool:
    """Whether a database with data in it is about to change shape. False for a new one."""
    with db.engine.connect() as connection:
        current = MigrationContext.configure(connection).get_current_heads()
    return bool(current) and set(current) != set(ScriptDirectory(str(MIGRATIONS)).get_heads())


def upgrade(db: Database) -> None:
    config = alembic_config(str(db.engine.url))
    with db.engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        search_index.ensure(connection)
