"""notes, tags, reminders, duplicate decisions, what a score is made of, exact undo and full-text search

Only adds: new tables, and new columns that may be empty.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

from scoutos.db import search_index

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

ADDED = (
    ("creators", "snoozed_until", "DATETIME"),
    ("entities", "snoozed_until", "DATETIME"),
    ("entities", "score_parts", "JSON"),
    ("feedback_events", "before", "VARCHAR(20)"),
    ("feedback_events", "replaced_id", "INTEGER"),
    ("entity_feedback", "before", "VARCHAR(20)"),
    ("entity_feedback", "replaced_id", "INTEGER"),
)
ONE_LEAD = "(creator_id IS NULL) <> (entity_id IS NULL)"


def _lead(table: str) -> list[sa.ForeignKeyConstraint]:
    return [
        sa.ForeignKeyConstraint(["creator_id"], ["creators.id"], name=op.f(f"fk_{table}_creator_id_creators"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["entity_id"], ["entities.id"], name=op.f(f"fk_{table}_entity_id_entities"), ondelete="CASCADE"),
    ]


def _workspace(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name=op.f(f"fk_{table}_workspace_id_workspaces"), ondelete="CASCADE")


def upgrade() -> None:
    op.create_table(
        "lead_notes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("creator_id", sa.Integer(), nullable=True),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("author_user_id", sa.Integer(), nullable=True),
        sa.Column("author_name", sa.String(length=80), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("pinned", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(ONE_LEAD, name="ck_lead_notes_one_lead"),
        _workspace("lead_notes"),
        *_lead("lead_notes"),
        sa.ForeignKeyConstraint(["author_user_id"], ["users.id"], name=op.f("fk_lead_notes_author_user_id_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_lead_notes")),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_lead_notes_ws_creator", "lead_notes", ["workspace_id", "creator_id", "pinned", "updated_at"])
    op.create_index("ix_lead_notes_ws_entity", "lead_notes", ["workspace_id", "entity_id", "pinned", "updated_at"])
    op.create_table(
        "tags",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("slug", sa.String(length=48), nullable=False),
        sa.Column("tone", sa.String(length=10), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        _workspace("tags"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tags")),
        sa.UniqueConstraint("workspace_id", "slug", name="uq_tags_slug"),
    )
    op.create_table(
        "entity_tags",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tag_id", sa.Integer(), nullable=False),
        sa.Column("creator_id", sa.Integer(), nullable=True),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.CheckConstraint(ONE_LEAD, name="ck_entity_tags_one_lead"),
        sa.ForeignKeyConstraint(["tag_id"], ["tags.id"], name=op.f("fk_entity_tags_tag_id_tags"), ondelete="CASCADE"),
        *_lead("entity_tags"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_entity_tags")),
        sa.UniqueConstraint("tag_id", "creator_id", name="uq_entity_tags_creator"),
        sa.UniqueConstraint("tag_id", "entity_id", name="uq_entity_tags_entity"),
    )
    op.create_index("ix_entity_tags_creator_id", "entity_tags", ["creator_id"])
    op.create_index("ix_entity_tags_entity_id", "entity_tags", ["entity_id"])
    op.create_table(
        "duplicate_dismissals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("first_id", sa.Integer(), nullable=False),
        sa.Column("second_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        _workspace("duplicate_dismissals"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_duplicate_dismissals")),
        sa.UniqueConstraint("workspace_id", "kind", "first_id", "second_id", name="uq_duplicate_dismissals_pair"),
    )
    for table, column, definition in ADDED:
        op.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    search_index.create(op.get_bind())


def downgrade() -> None:
    raise NotImplementedError("To go back, restore a backup made before this upgrade (see README)")
