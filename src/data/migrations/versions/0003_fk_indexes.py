"""Indexes on foreign keys used by import undo, cascades and lookups.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-05
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

INDEXES = [
    ("nodes", "import_id"),
    ("ports", "import_id"),
    ("finding_assets", "port_id"),
    ("finding_assets", "import_id"),
    ("notes", "linked_node_id"),
    ("notes", "finding_id"),
    ("checklist_items", "finding_id"),
    ("finding_candidates", "finding_id"),
    ("candidate_assets", "node_id"),
    ("candidate_assets", "port_id"),
    ("candidate_assets", "import_id"),
]


def upgrade() -> None:
    for table, column in INDEXES:
        op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade() -> None:
    for table, column in INDEXES:
        op.drop_index(f"ix_{table}_{column}", table_name=table)
