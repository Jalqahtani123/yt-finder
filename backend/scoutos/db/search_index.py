"""Full-text search beside the real tables. Triggers keep it in step, so nothing else has to think of it.

Each index only points at its table (FTS5 "external content"), and the triggers sit on that table, never on a view:
SQLite does not run triggers for changes made underneath a view. Some SQLite builds have no FTS5. There, nothing is
created and search uses LIKE.

Changing a table or trigger here needs a migration that drops the old ones and calls `create` again.
"""

from __future__ import annotations

from sqlalchemy import Connection, text
from sqlalchemy.exc import DatabaseError

COLUMNS = {
    "creators": ("title", "handle", "email"),
    "entities": ("title", "subtitle", "city"),
    "lead_notes": ("body",),
    "outreach_messages": ("subject", "body"),
}
TOKENS = "porter unicode61 remove_diacritics 2"  # "billing" finds "billed", and "cafe" finds "café"


def tables() -> dict[str, str]:
    return {
        f"{table}_fts": f"CREATE VIRTUAL TABLE {table}_fts USING fts5({', '.join(columns)}, content='{table}', "
        f"content_rowid='id', tokenize='{TOKENS}')"
        for table, columns in COLUMNS.items()
    }


def triggers() -> dict[str, str]:
    found = {}
    for table, columns in COLUMNS.items():
        names = ", ".join(columns)
        old, new = (", ".join(f"{row}.{name}" for name in columns) for row in ("old", "new"))
        add = f"INSERT INTO {table}_fts(rowid, {names}) VALUES (new.id, {new});"
        drop = f"INSERT INTO {table}_fts({table}_fts, rowid, {names}) VALUES ('delete', old.id, {old});"
        found |= {
            f"{table}_fts_ai": f"CREATE TRIGGER {table}_fts_ai AFTER INSERT ON {table} BEGIN {add} END",
            f"{table}_fts_ad": f"CREATE TRIGGER {table}_fts_ad AFTER DELETE ON {table} BEGIN {drop} END",
            f"{table}_fts_au": f"CREATE TRIGGER {table}_fts_au AFTER UPDATE OF {names} ON {table} "
            f"BEGIN {drop} {add} END",
        }
    return found


def supported(connection: Connection) -> bool:
    options = text("SELECT 1 FROM pragma_compile_options WHERE compile_options = 'ENABLE_FTS5'")
    return connection.execute(options).first() is not None


def ensure(connection: Connection) -> bool:
    """Called at every start, as a database can move between computers whose SQLite differs. False if search uses LIKE."""
    if not supported(connection):
        for name in triggers():  # without FTS5 they would make every change of a lead fail
            connection.execute(text(f"DROP TRIGGER IF EXISTS {name}"))
        return False
    return ready(connection) or create(connection)


def ready(connection: Connection) -> bool:
    wanted = [*tables(), *triggers()]
    names = ", ".join(f"'{name}'" for name in wanted)
    return connection.execute(text(f"SELECT count(*) FROM sqlite_master WHERE name IN ({names})")).scalar() == len(
        wanted
    )


def create(connection: Connection) -> bool:
    """Make whatever is missing and fill it from the rows that are already there."""
    if not supported(connection):
        return False
    have = set(connection.execute(text("SELECT name FROM sqlite_master WHERE name LIKE '%_fts%'")).scalars())
    for name, sql in {**tables(), **triggers()}.items():
        if name not in have:
            connection.execute(text(sql))
    rebuild(connection)
    return True


def rebuild(connection: Connection) -> list[str]:
    for name in tables():
        # Without this, changing a row from before the index would ask it to forget words it never knew, which breaks it.
        connection.execute(text(f"INSERT INTO {name}({name}) VALUES ('rebuild')"))
    return list(tables())


def remake(connection: Connection) -> list[str]:
    """Throw every index away and build it again from the rows. One transaction, so a search never finds it missing."""
    connection.execute(text("BEGIN IMMEDIATE"))
    for name in triggers():
        connection.execute(text(f"DROP TRIGGER IF EXISTS {name}"))
    for name in tables():
        connection.execute(text(f"DROP TABLE IF EXISTS {name}"))
    made = list(tables()) if create(connection) else []
    connection.commit()
    return made


def healthy(connection: Connection) -> bool:
    """Compare every index with its table."""
    try:
        for name in tables():
            connection.execute(text(f"INSERT INTO {name}({name}, rank) VALUES ('integrity-check', 1)"))
    except DatabaseError:
        return False
    return True
