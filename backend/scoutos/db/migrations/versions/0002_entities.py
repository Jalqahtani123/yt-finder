"""entities of any type, their feedback, and a view that lists them beside creators

Existing tables only gain nullable or defaulted columns through ALTER TABLE ADD COLUMN. They are not rebuilt:
rebuilding would drop the old table, and with foreign keys on SQLite would cascade that into its children.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

ADDED = (
    ("browser_sessions", "entity_id", "INTEGER REFERENCES entities (id) ON DELETE CASCADE"),
    ("ai_feedback_rules", "entity_type", "VARCHAR(20) NOT NULL DEFAULT 'creator'"),
    ("ai_feedback_rules", "entity_id", "INTEGER REFERENCES entities (id) ON DELETE CASCADE"),
    ("fraud_blacklist", "entity_id", "INTEGER REFERENCES entities (id) ON DELETE SET NULL"),
)

DIRECTORY = """
CREATE VIEW directory AS
SELECT 'entity:' || id AS ref, id, workspace_id, entity_type, external_id, title, subtitle, url, lat, lng, city,
       country, contacts_json, attributes_json, ai_score, ai_reason, source_plugin, status, discovered_at
FROM entities
UNION ALL
SELECT 'creator:' || id, id, workspace_id, 'creator', platform_id, title, handle, url, NULL, NULL, '',
       country,
       json_object('email', email, 'phone', '', 'discord', discord,
                   'socials', json_object('twitter', twitter, 'instagram', instagram)),
       json_object('platform', platform, 'subscribers', subscribers, 'avg_views', avg_views,
                   'language', spoken_language, 'engagement_rate', engagement_rate),
       ai_score, pitch_hook, platform || '-scout', status, found_at
FROM creators WHERE platform <> 'entity'
"""


def upgrade() -> None:
    op.create_table(
        "entities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("entity_type", sa.String(length=20), nullable=False),
        sa.Column("external_id", sa.String(length=200), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("subtitle", sa.String(length=300), nullable=False),
        sa.Column("url", sa.String(length=600), nullable=False),
        sa.Column("lat", sa.Double(), nullable=True),
        sa.Column("lng", sa.Double(), nullable=True),
        sa.Column("city", sa.String(length=120), nullable=False),
        sa.Column("country", sa.String(length=4), nullable=False),
        sa.Column("contacts_json", sa.JSON(), nullable=False),
        sa.Column("attributes_json", sa.JSON(), nullable=False),
        sa.Column("ai_score", sa.Integer(), nullable=False),
        sa.Column("ai_reason", sa.Text(), nullable=False),
        sa.Column("scored_by", sa.String(length=80), nullable=False),
        sa.Column("source_plugin", sa.String(length=60), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("filtered_reason", sa.Text(), nullable=False),
        sa.Column("filtered_rule_id", sa.Integer(), nullable=True),
        sa.Column("fingerprint", sa.String(length=40), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=True),
        sa.Column("contact_id", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("discovered_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["contact_id"], ["creators.id"], name=op.f("fk_entities_contact_id_creators"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name=op.f("fk_entities_workspace_id_workspaces"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_entities")),
        sa.UniqueConstraint("workspace_id", "entity_type", "source_plugin", "external_id", name="uq_entities_source"),
    )
    op.create_index("ix_entities_workspace_id", "entities", ["workspace_id"])
    op.create_index("ix_entities_run_id", "entities", ["run_id"])
    op.create_index("ix_entities_discovered_at", "entities", ["discovered_at"])
    op.create_index("ix_entities_queue", "entities", ["workspace_id", "entity_type", "status", "ai_score"])
    op.create_index("ix_entities_geo", "entities", ["workspace_id", "lat", "lng"])
    op.create_index("ix_entities_fingerprint", "entities", ["workspace_id", "entity_type", "fingerprint"])
    op.create_table(
        "entity_feedback",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(length=20), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("reason_code", sa.String(length=40), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("ai_score", sa.Integer(), nullable=False),
        sa.Column("undone", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["entity_id"], ["entities.id"], name=op.f("fk_entity_feedback_entity_id_entities"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name=op.f("fk_entity_feedback_workspace_id_workspaces"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_entity_feedback")),
    )
    op.create_index("ix_entity_feedback_workspace_id", "entity_feedback", ["workspace_id"])
    op.create_index("ix_entity_feedback_entity_id", "entity_feedback", ["entity_id"])
    op.create_index("ix_entity_feedback_created_at", "entity_feedback", ["created_at"])
    for table, column, definition in ADDED:
        op.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        if column == "entity_id":
            op.create_index(f"ix_{table}_entity_id", table, ["entity_id"])
    op.execute(DIRECTORY)


def downgrade() -> None:
    # SQLite cannot drop a column that has a foreign key without rebuilding its table.
    raise NotImplementedError("To go back, restore a backup made before this upgrade (see README)")
