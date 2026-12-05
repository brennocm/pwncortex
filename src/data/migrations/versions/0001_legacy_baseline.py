"""Legacy baseline: the schema shipped before the migration system existed.

Databases created by older versions already have these tables; they are
stamped at this revision instead of running it.

Revision ID: 0001
Revises:
Create Date: 2026-12-05
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("name", sa.String),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("status", sa.String),
        sa.Column("created_at", sa.DateTime),
        sa.Column("report_draft", sa.Text, nullable=True),
        sa.Column("report_draft_synced_at", sa.DateTime, nullable=True),
    )
    op.create_table(
        "nodes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("project_id", sa.String, sa.ForeignKey("projects.id")),
        sa.Column("ip_address", sa.String),
        sa.Column("hostname", sa.String, nullable=True),
        sa.Column("os_info", sa.String, nullable=True),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("risk_level", sa.String),
    )
    op.create_table(
        "ports",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("node_id", sa.Integer, sa.ForeignKey("nodes.id")),
        sa.Column("port_number", sa.Integer),
        sa.Column("protocol", sa.String),
        sa.Column("state", sa.String),
        sa.Column("reason", sa.String, nullable=True),
        sa.Column("service", sa.String, nullable=True),
        sa.Column("product", sa.String, nullable=True),
        sa.Column("version", sa.String, nullable=True),
        sa.Column("extrainfo", sa.String, nullable=True),
        sa.Column("cpe", sa.String, nullable=True),
        sa.Column("scripts", sa.Text, nullable=True),
    )
    op.create_table(
        "vulnerabilities",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("node_id", sa.Integer, sa.ForeignKey("nodes.id")),
        sa.Column("cve", sa.String, nullable=True),
        sa.Column("cvss_score", sa.Float, nullable=True),
        sa.Column("service_port", sa.Integer, nullable=True),
        sa.Column("name", sa.String),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("severity", sa.String),
    )
    op.create_table(
        "checklist_items",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("project_id", sa.String, sa.ForeignKey("projects.id")),
        sa.Column("wstg_id", sa.String),
        sa.Column("title", sa.String),
        sa.Column("category", sa.String),
        sa.Column("status", sa.String),
        sa.Column("notes", sa.Text, nullable=True),
    )
    op.create_table(
        "chat_messages",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("project_id", sa.String, sa.ForeignKey("projects.id")),
        sa.Column("role", sa.String),
        sa.Column("content", sa.Text),
        sa.Column("created_at", sa.DateTime),
    )
    op.create_table(
        "app_settings",
        sa.Column("key", sa.String, primary_key=True),
        sa.Column("value", sa.String, nullable=True),
    )
    op.create_table(
        "notes",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("project_id", sa.String, sa.ForeignKey("projects.id")),
        sa.Column("title", sa.String),
        sa.Column("body", sa.Text),
        sa.Column("tags", sa.Text),
        sa.Column("status", sa.String),
        sa.Column("linked_node_id", sa.Integer, sa.ForeignKey("nodes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime),
        sa.Column("updated_at", sa.DateTime),
    )
    op.create_table(
        "node_explanations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("node_id", sa.Integer, sa.ForeignKey("nodes.id"), unique=True),
        sa.Column("explanation", sa.Text),
        sa.Column("generated_at", sa.DateTime),
        sa.Column("invalidated", sa.Boolean),
    )


def downgrade() -> None:
    raise NotImplementedError("Downgrades are not supported; restore a backup instead.")
