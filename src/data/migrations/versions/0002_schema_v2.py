"""Schema v2: findings, evidences, attachments, report templates, jobs,
imports/triage, enrichment caches, auth sessions, cascading foreign keys.

Legacy tables are renamed, rebuilt with the new definitions and their rows
copied. Orphan rows (left behind by the old project delete) are dropped.
Legacy ``vulnerabilities`` become ``findings`` (source=legacy, draft), and a
non-empty legacy ``report_draft`` is kept as a draft note.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-05
"""

import datetime
import json
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

LEGACY = [
    "projects",
    "nodes",
    "ports",
    "vulnerabilities",
    "checklist_items",
    "chat_messages",
    "app_settings",
    "notes",
    "node_explanations",
]

SEVERITIES = {"critical", "high", "medium", "low", "info"}


def _now():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    existing = set(insp.get_table_names())
    for table in LEGACY:
        if table not in existing:
            continue
        for ix in insp.get_indexes(table):
            conn.exec_driver_sql(f'DROP INDEX IF EXISTS "{ix["name"]}"')
        conn.exec_driver_sql(f'ALTER TABLE "{table}" RENAME TO "legacy_{table}"')

    _create_tables()
    _copy_data(conn, existing)

    for table in LEGACY:
        if table in existing:
            conn.exec_driver_sql(f'DROP TABLE "legacy_{table}"')


def _create_tables() -> None:
    op.create_table(
        "admin_sessions",
        sa.Column("token_hash", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("token_hash"),
    )
    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("value", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_table(
        "cpe_query_cache",
        sa.Column("cpe", sa.String(), nullable=False),
        sa.Column("cve_ids", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("cpe"),
    )
    op.create_table(
        "cve_cache",
        sa.Column("cve_id", sa.String(), nullable=False),
        sa.Column("data", sa.Text(), nullable=False),
        sa.Column("epss", sa.Float(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("cve_id"),
    )
    op.create_table(
        "finding_templates",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("severity", sa.String(), nullable=False),
        sa.Column("cvss_vector", sa.String(), nullable=True),
        sa.Column("cwe", sa.String(), nullable=True),
        sa.Column("summary_md", sa.Text(), nullable=True),
        sa.Column("description_md", sa.Text(), nullable=True),
        sa.Column("impact_md", sa.Text(), nullable=True),
        sa.Column("recommendation_md", sa.Text(), nullable=True),
        sa.Column("references", sa.Text(), nullable=False),
        sa.Column("tags", sa.Text(), nullable=False),
        sa.Column("language", sa.String(), nullable=False),
        sa.Column("seed_key", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("seed_key"),
    )
    op.create_table(
        "kev_entries",
        sa.Column("cve_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("date_added", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("cve_id"),
    )
    op.create_table(
        "projects",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("client_name", sa.String(), nullable=True),
        sa.Column("engagement_type", sa.String(), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("scope_md", sa.Text(), nullable=True),
        sa.Column("out_of_scope_md", sa.Text(), nullable=True),
        sa.Column("testers", sa.String(), nullable=True),
        sa.Column("classification", sa.String(), nullable=True),
        sa.Column("report_language", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_projects_name"), "projects", ["name"], unique=False)
    op.create_table(
        "report_templates",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("html", sa.Text(), nullable=False),
        sa.Column("css", sa.Text(), nullable=False),
        sa.Column("is_builtin", sa.Boolean(), nullable=False),
        sa.Column("builtin_key", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("builtin_key"),
    )
    op.create_table(
        "attachments",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=True),
        sa.Column("template_id", sa.String(), nullable=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("mime", sa.String(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("original_name", sa.String(), nullable=False),
        sa.Column("storage_path", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["template_id"], ["report_templates.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_attachments_project_id"), "attachments", ["project_id"], unique=False
    )
    op.create_index(
        op.f("ix_attachments_template_id"), "attachments", ["template_id"], unique=False
    )
    op.create_table(
        "chat_messages",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_chat_messages_project_id"),
        "chat_messages",
        ["project_id"],
        unique=False,
    )
    op.create_table(
        "findings",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("cvss_version", sa.String(), nullable=True),
        sa.Column("cvss_vector", sa.String(), nullable=True),
        sa.Column("cvss_score", sa.Float(), nullable=True),
        sa.Column("severity", sa.String(), nullable=False),
        sa.Column("severity_override_reason", sa.Text(), nullable=True),
        sa.Column("workflow_status", sa.String(), nullable=False),
        sa.Column("remediation_status", sa.String(), nullable=False),
        sa.Column("retest_date", sa.Date(), nullable=True),
        sa.Column("retest_notes_md", sa.Text(), nullable=True),
        sa.Column("summary_md", sa.Text(), nullable=True),
        sa.Column("description_md", sa.Text(), nullable=True),
        sa.Column("impact_md", sa.Text(), nullable=True),
        sa.Column("recommendation_md", sa.Text(), nullable=True),
        sa.Column("references", sa.Text(), nullable=False),
        sa.Column("cve_ids", sa.Text(), nullable=False),
        sa.Column("cwe", sa.String(), nullable=True),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("template_id", sa.String(), nullable=True),
        sa.Column("fingerprint", sa.String(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["template_id"], ["finding_templates.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_findings_fingerprint"), "findings", ["fingerprint"], unique=False
    )
    op.create_index(
        op.f("ix_findings_project_id"), "findings", ["project_id"], unique=False
    )
    op.create_table(
        "imports",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("importer", sa.String(), nullable=False),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("storage_path", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("counts", sa.Text(), nullable=False),
        sa.Column("warnings", sa.Text(), nullable=False),
        sa.Column("job_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_imports_project_id"), "imports", ["project_id"], unique=False
    )
    op.create_table(
        "jobs",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("message", sa.String(), nullable=True),
        sa.Column("result_json", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_jobs_project_id"), "jobs", ["project_id"], unique=False)
    op.create_table(
        "report_versions",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("label", sa.String(), nullable=True),
        sa.Column("template_id", sa.String(), nullable=True),
        sa.Column("template_name", sa.String(), nullable=True),
        sa.Column("pdf_path", sa.String(), nullable=False),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("findings_count", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["template_id"], ["report_templates.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_report_versions_project_id"),
        "report_versions",
        ["project_id"],
        unique=False,
    )
    op.create_table(
        "reports",
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("executive_summary_md", sa.Text(), nullable=True),
        sa.Column("methodology_md", sa.Text(), nullable=True),
        sa.Column("conclusion_md", sa.Text(), nullable=True),
        sa.Column("template_id", sa.String(), nullable=True),
        sa.Column("include_checklist_appendix", sa.Boolean(), nullable=False),
        sa.Column("include_ports_appendix", sa.Boolean(), nullable=False),
        sa.Column("include_in_review", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["template_id"], ["report_templates.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("project_id"),
    )
    op.create_table(
        "checklist_items",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("wstg_id", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("finding_id", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["finding_id"], ["findings.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_checklist_items_project_id"),
        "checklist_items",
        ["project_id"],
        unique=False,
    )
    op.create_table(
        "evidences",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("finding_id", sa.String(), nullable=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("body_md", sa.Text(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["finding_id"], ["findings.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_evidences_finding_id"), "evidences", ["finding_id"], unique=False
    )
    op.create_index(
        op.f("ix_evidences_project_id"), "evidences", ["project_id"], unique=False
    )
    op.create_table(
        "finding_candidates",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("import_id", sa.String(), nullable=True),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("rule_id", sa.String(), nullable=False),
        sa.Column("group_key", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("severity", sa.String(), nullable=False),
        sa.Column("cvss_vector", sa.String(), nullable=True),
        sa.Column("cvss_score", sa.Float(), nullable=True),
        sa.Column("cve_ids", sa.Text(), nullable=False),
        sa.Column("cwe", sa.String(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("solution", sa.Text(), nullable=True),
        sa.Column("references", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("finding_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["finding_id"], ["findings.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["import_id"], ["imports.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "group_key", name="uq_candidate_group"),
    )
    op.create_index(
        op.f("ix_finding_candidates_import_id"),
        "finding_candidates",
        ["import_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_finding_candidates_project_id"),
        "finding_candidates",
        ["project_id"],
        unique=False,
    )
    op.create_table(
        "nodes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("ip_address", sa.String(), nullable=True),
        sa.Column("hostname", sa.String(), nullable=True),
        sa.Column("url", sa.String(), nullable=True),
        sa.Column("os_info", sa.String(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("tags", sa.Text(), nullable=False),
        sa.Column("in_scope", sa.Boolean(), nullable=False),
        sa.Column("extraports_json", sa.Text(), nullable=True),
        sa.Column("host_scripts", sa.Text(), nullable=True),
        sa.Column("import_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["import_id"], ["imports.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_nodes_ip_address"), "nodes", ["ip_address"], unique=False)
    op.create_index(op.f("ix_nodes_project_id"), "nodes", ["project_id"], unique=False)
    op.create_table(
        "node_explanations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("node_id", sa.Integer(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("generated_at", sa.DateTime(), nullable=False),
        sa.Column("invalidated", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["node_id"], ["nodes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("node_id"),
    )
    op.create_table(
        "notes",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("tags", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("linked_node_id", sa.Integer(), nullable=True),
        sa.Column("finding_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["finding_id"], ["findings.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["linked_node_id"], ["nodes.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_notes_project_id"), "notes", ["project_id"], unique=False)
    op.create_table(
        "ports",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("node_id", sa.Integer(), nullable=False),
        sa.Column("port_number", sa.Integer(), nullable=False),
        sa.Column("protocol", sa.String(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=True),
        sa.Column("service", sa.String(), nullable=True),
        sa.Column("product", sa.String(), nullable=True),
        sa.Column("version", sa.String(), nullable=True),
        sa.Column("extrainfo", sa.String(), nullable=True),
        sa.Column("cpe", sa.String(), nullable=True),
        sa.Column("scripts", sa.Text(), nullable=True),
        sa.Column("import_id", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["import_id"], ["imports.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["node_id"], ["nodes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("node_id", "port_number", "protocol", name="uq_port"),
    )
    op.create_index(op.f("ix_ports_node_id"), "ports", ["node_id"], unique=False)
    op.create_table(
        "candidate_assets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("candidate_id", sa.String(), nullable=False),
        sa.Column("node_id", sa.Integer(), nullable=False),
        sa.Column("port_id", sa.Integer(), nullable=True),
        sa.Column("detail", sa.String(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("import_id", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(
            ["candidate_id"], ["finding_candidates.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["import_id"], ["imports.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["node_id"], ["nodes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["port_id"], ["ports.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", "fingerprint", name="uq_candidate_asset"),
    )
    op.create_index(
        op.f("ix_candidate_assets_candidate_id"),
        "candidate_assets",
        ["candidate_id"],
        unique=False,
    )
    op.create_table(
        "finding_assets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("finding_id", sa.String(), nullable=False),
        sa.Column("node_id", sa.Integer(), nullable=False),
        sa.Column("port_id", sa.Integer(), nullable=True),
        sa.Column("detail", sa.String(), nullable=False),
        sa.Column("import_id", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["import_id"], ["imports.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["finding_id"], ["findings.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["node_id"], ["nodes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["port_id"], ["ports.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "finding_id", "node_id", "port_id", "detail", name="uq_finding_asset"
        ),
    )
    op.create_index(
        op.f("ix_finding_assets_finding_id"),
        "finding_assets",
        ["finding_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_finding_assets_node_id"), "finding_assets", ["node_id"], unique=False
    )


def _copy_data(conn, existing: set) -> None:
    now = _now()
    x = conn.exec_driver_sql

    if "app_settings" in existing:
        x(
            "INSERT INTO app_settings (key, value) SELECT key, value FROM legacy_app_settings"
        )

    if "projects" not in existing:
        return

    x(
        "INSERT INTO projects (id, name, description, report_language, status, created_at, updated_at) "
        "SELECT id, COALESCE(NULLIF(name, ''), 'Projeto'), description, 'pt-BR', "
        "CASE lower(COALESCE(status, '')) WHEN 'archived' THEN 'archived' ELSE 'active' END, "
        "COALESCE(created_at, ?), COALESCE(created_at, ?) FROM legacy_projects",
        (now, now),
    )
    x(
        "INSERT INTO nodes (id, project_id, kind, ip_address, hostname, os_info, notes, tags, in_scope, created_at) "
        "SELECT id, project_id, 'host', ip_address, hostname, os_info, notes, '[]', 1, ? "
        "FROM legacy_nodes WHERE project_id IN (SELECT id FROM projects)",
        (now,),
    )
    # Keep the most recent row when the legacy table had duplicate ports.
    x(
        "INSERT OR IGNORE INTO ports (id, node_id, port_number, protocol, state, reason, service, product, "
        "version, extrainfo, cpe, scripts) "
        "SELECT id, node_id, port_number, COALESCE(protocol, 'tcp'), COALESCE(state, 'open'), reason, service, "
        "product, version, extrainfo, cpe, scripts FROM legacy_ports "
        "WHERE node_id IN (SELECT id FROM nodes) AND port_number IS NOT NULL ORDER BY id DESC"
    )
    x(
        "INSERT INTO node_explanations (id, node_id, explanation, generated_at, invalidated) "
        "SELECT id, node_id, COALESCE(explanation, ''), COALESCE(generated_at, ?), COALESCE(invalidated, 0) "
        "FROM legacy_node_explanations WHERE node_id IN (SELECT id FROM nodes)",
        (now,),
    )
    x(
        "INSERT INTO notes (id, project_id, title, body, tags, status, linked_node_id, created_at, updated_at) "
        "SELECT id, project_id, COALESCE(NULLIF(title, ''), 'Nota'), COALESCE(body, ''), COALESCE(tags, '[]'), "
        "CASE WHEN lower(status) IN ('draft', 'verified', 'reported') THEN lower(status) ELSE 'draft' END, "
        "CASE WHEN linked_node_id IN (SELECT id FROM nodes) THEN linked_node_id END, "
        "COALESCE(created_at, ?), COALESCE(updated_at, created_at, ?) "
        "FROM legacy_notes WHERE project_id IN (SELECT id FROM projects)",
        (now, now),
    )
    x(
        "INSERT INTO checklist_items (id, project_id, wstg_id, title, category, status, notes) "
        "SELECT id, project_id, COALESCE(wstg_id, ''), COALESCE(title, ''), COALESCE(category, 'Web'), "
        "CASE WHEN status IN ('pending', 'in_progress', 'done', 'n/a') THEN status ELSE 'pending' END, notes "
        "FROM legacy_checklist_items WHERE project_id IN (SELECT id FROM projects)"
    )
    x(
        "INSERT INTO chat_messages (id, project_id, role, content, created_at) "
        "SELECT id, project_id, role, COALESCE(content, ''), COALESCE(created_at, ?) FROM legacy_chat_messages "
        "WHERE project_id IN (SELECT id FROM projects) AND role IN ('user', 'assistant')",
        (now,),
    )

    # Operator report notes kept in the chat table by very old versions.
    for pid, content, created in x(
        "SELECT project_id, content, created_at FROM legacy_chat_messages "
        "WHERE role = 'report_note' AND project_id IN (SELECT id FROM projects)"
    ).fetchall():
        x(
            "INSERT INTO notes (id, project_id, title, body, tags, status, created_at, updated_at) "
            "VALUES (?, ?, 'Nota do relatório', ?, '[]', 'verified', ?, ?)",
            (str(uuid.uuid4()), pid, content or "", created or now, created or now),
        )

    # One report row per project; legacy free-form drafts become a draft note.
    for pid, draft in x(
        "SELECT id, report_draft FROM legacy_projects WHERE id IN (SELECT id FROM projects)"
    ):
        x(
            "INSERT INTO reports (project_id, include_checklist_appendix, include_ports_appendix, "
            "include_in_review, updated_at) VALUES (?, 1, 1, 0, ?)",
            (pid, now),
        )
        if draft and draft.strip():
            x(
                "INSERT INTO notes (id, project_id, title, body, tags, status, created_at, updated_at) "
                "VALUES (?, ?, 'Rascunho do relatório (versão anterior)', ?, '[\"legado\"]', 'draft', ?, ?)",
                (str(uuid.uuid4()), pid, draft, now, now),
            )

    # Legacy vulnerabilities -> findings.
    rows = x(
        "SELECT v.node_id, v.cve, v.cvss_score, v.service_port, v.name, v.description, v.severity, n.project_id "
        "FROM legacy_vulnerabilities v JOIN nodes n ON n.id = v.node_id"
    ).fetchall()
    for node_id, cve, score, port, name, desc, sev, pid in rows:
        sev = (sev or "").lower()
        if sev not in SEVERITIES:
            sev = "info"
        fid = str(uuid.uuid4())
        x(
            "INSERT INTO findings (id, project_id, title, cvss_score, severity, workflow_status, "
            'remediation_status, description_md, "references", cve_ids, source, sort_order, created_at, updated_at) '
            "VALUES (?, ?, ?, ?, ?, 'draft', 'open', ?, '[]', ?, 'legacy', 0, ?, ?)",
            (
                fid,
                pid,
                name or "Achado",
                score,
                sev,
                desc,
                json.dumps([cve] if cve else []),
                now,
                now,
            ),
        )
        port_id = None
        if port is not None:
            r = x(
                "SELECT id FROM ports WHERE node_id = ? AND port_number = ?",
                (node_id, port),
            ).first()
            port_id = r[0] if r else None
        x(
            "INSERT OR IGNORE INTO finding_assets (finding_id, node_id, port_id, detail) VALUES (?, ?, ?, '')",
            (fid, node_id, port_id),
        )
