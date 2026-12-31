from __future__ import annotations

from alembic import context
from sqlalchemy import engine_from_config, pool

from scoutos.db.models import Base
from scoutos.db.types import UTCDateTime

config = context.config
ALTERED = {"ai_feedback_rules", "browser_sessions", "fraud_blacklist"}


def render_item(type_, obj, autogen_context):
    if type_ == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime()"
    return False


def include_object(obj, name, type_, reflected, compare_to):
    """SQLite does not report names for foreign keys added with ALTER TABLE, so these cannot be compared."""
    return not (type_ == "foreign_key_constraint" and obj.column_keys == ["entity_id"] and obj.table.name in ALTERED)


def run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=True,
        render_item=render_item,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


existing = config.attributes.get("connection")
if existing is not None:
    run(existing)
else:
    engine = engine_from_config(
        config.get_section(config.config_ini_section, {}), prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    with engine.connect() as connection:
        run(connection)
