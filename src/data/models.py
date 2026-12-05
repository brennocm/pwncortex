"""SQLAlchemy models.

Schema changes go through Alembic migrations in ``src/data/migrations``.
Severities are always lowercase: critical, high, medium, low, info.
"""

import datetime
import uuid

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from src.data.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC).replace(tzinfo=None)


# ── Settings / auth ───────────────────────────────────────────────────────────


class AppSettings(Base):
    __tablename__ = "app_settings"
    key = Column(String, primary_key=True)
    value = Column(Text, nullable=True)


class AdminSession(Base):
    __tablename__ = "admin_sessions"
    token_hash = Column(String, primary_key=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    last_seen_at = Column(DateTime, default=_now, nullable=False)


# ── Projects ──────────────────────────────────────────────────────────────────


class Project(Base):
    __tablename__ = "projects"
    id = Column(String, primary_key=True, default=_uuid)
    name = Column(String, nullable=False, index=True)
    description = Column(Text, nullable=True)
    client_name = Column(String, nullable=True)
    engagement_type = Column(String, nullable=True)  # external, internal, web, ad, mixed
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)
    scope_md = Column(Text, nullable=True)
    out_of_scope_md = Column(Text, nullable=True)
    testers = Column(String, nullable=True)
    classification = Column(String, nullable=True)
    report_language = Column(String, nullable=False, default="pt-BR")
    status = Column(String, nullable=False, default="active")  # active, archived
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    nodes = relationship("Node", back_populates="project", cascade="all, delete-orphan", passive_deletes=True)
    findings = relationship("Finding", back_populates="project", cascade="all, delete-orphan", passive_deletes=True)
    notes = relationship("Note", back_populates="project", cascade="all, delete-orphan", passive_deletes=True)
    checklist_items = relationship("ChecklistItem", cascade="all, delete-orphan", passive_deletes=True)
    report = relationship("Report", uselist=False, cascade="all, delete-orphan", passive_deletes=True)


# ── Assets ────────────────────────────────────────────────────────────────────


class Node(Base):
    """An asset: a host (IP), a web application (URL) or anything else in scope."""

    __tablename__ = "nodes"
    id = Column(Integer, primary_key=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String, nullable=False, default="host")  # host, web, cloud, other
    ip_address = Column(String, nullable=True, index=True)
    hostname = Column(String, nullable=True)
    url = Column(String, nullable=True)
    os_info = Column(String, nullable=True)
    notes = Column(Text, nullable=True)
    tags = Column(Text, nullable=False, default="[]")
    in_scope = Column(Boolean, nullable=False, default=True)
    extraports_json = Column(Text, nullable=True)
    host_scripts = Column(Text, nullable=True)
    import_id = Column(String, ForeignKey("imports.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, default=_now, nullable=False)

    project = relationship("Project", back_populates="nodes")
    ports = relationship(
        "Port", back_populates="node", cascade="all, delete-orphan", passive_deletes=True, lazy="selectin"
    )


class Port(Base):
    __tablename__ = "ports"
    __table_args__ = (UniqueConstraint("node_id", "port_number", "protocol", name="uq_port"),)
    id = Column(Integer, primary_key=True)
    node_id = Column(Integer, ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    port_number = Column(Integer, nullable=False)
    protocol = Column(String, nullable=False, default="tcp")
    state = Column(String, nullable=False, default="open")
    reason = Column(String, nullable=True)
    service = Column(String, nullable=True)
    product = Column(String, nullable=True)
    version = Column(String, nullable=True)
    extrainfo = Column(String, nullable=True)
    cpe = Column(String, nullable=True)
    scripts = Column(Text, nullable=True)  # JSON object {script_id: output}
    import_id = Column(String, ForeignKey("imports.id", ondelete="SET NULL"), nullable=True, index=True)

    node = relationship("Node", back_populates="ports")


class NodeExplanation(Base):
    __tablename__ = "node_explanations"
    id = Column(Integer, primary_key=True)
    node_id = Column(Integer, ForeignKey("nodes.id", ondelete="CASCADE"), unique=True, nullable=False)
    explanation = Column(Text, nullable=False)
    generated_at = Column(DateTime, default=_now, nullable=False)
    invalidated = Column(Boolean, default=False, nullable=False)


# ── Findings ──────────────────────────────────────────────────────────────────


class Finding(Base):
    __tablename__ = "findings"
    id = Column(String, primary_key=True, default=_uuid)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String, nullable=False)
    cvss_version = Column(String, nullable=True)  # 3.1, 4.0
    cvss_vector = Column(String, nullable=True)
    cvss_score = Column(Float, nullable=True)
    severity = Column(String, nullable=False, default="info")
    severity_override_reason = Column(Text, nullable=True)
    workflow_status = Column(String, nullable=False, default="draft")  # draft, in_review, ready
    remediation_status = Column(String, nullable=False, default="open")  # open, fixed, accepted_risk, false_positive
    retest_date = Column(Date, nullable=True)
    retest_notes_md = Column(Text, nullable=True)
    summary_md = Column(Text, nullable=True)
    description_md = Column(Text, nullable=True)
    impact_md = Column(Text, nullable=True)
    recommendation_md = Column(Text, nullable=True)
    references = Column(Text, nullable=False, default="[]")
    cve_ids = Column(Text, nullable=False, default="[]")
    cwe = Column(String, nullable=True)
    source = Column(String, nullable=False, default="manual")
    template_id = Column(String, ForeignKey("finding_templates.id", ondelete="SET NULL"), nullable=True)
    fingerprint = Column(String, nullable=True, index=True)
    sort_order = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    project = relationship("Project", back_populates="findings")
    assets = relationship(
        "FindingAsset", back_populates="finding", cascade="all, delete-orphan", passive_deletes=True, lazy="selectin"
    )
    evidences = relationship(
        "Evidence",
        back_populates="finding",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Evidence.sort_order",
        lazy="selectin",
    )


class FindingAsset(Base):
    __tablename__ = "finding_assets"
    __table_args__ = (UniqueConstraint("finding_id", "node_id", "port_id", "detail", name="uq_finding_asset"),)
    id = Column(Integer, primary_key=True)
    finding_id = Column(String, ForeignKey("findings.id", ondelete="CASCADE"), nullable=False, index=True)
    node_id = Column(Integer, ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    port_id = Column(Integer, ForeignKey("ports.id", ondelete="SET NULL"), nullable=True, index=True)
    detail = Column(String, nullable=False, default="")
    import_id = Column(String, ForeignKey("imports.id", ondelete="SET NULL"), nullable=True, index=True)

    finding = relationship("Finding", back_populates="assets")
    node = relationship("Node", lazy="selectin")
    port = relationship("Port", lazy="selectin")


class Evidence(Base):
    __tablename__ = "evidences"
    id = Column(String, primary_key=True, default=_uuid)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    finding_id = Column(String, ForeignKey("findings.id", ondelete="CASCADE"), nullable=True, index=True)
    title = Column(String, nullable=False, default="")
    body_md = Column(Text, nullable=False, default="")
    sort_order = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    finding = relationship("Finding", back_populates="evidences")


class Attachment(Base):
    __tablename__ = "attachments"
    id = Column(String, primary_key=True, default=_uuid)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    template_id = Column(String, ForeignKey("report_templates.id", ondelete="CASCADE"), nullable=True, index=True)
    name = Column(String, nullable=True)  # template assets are referenced by name
    sha256 = Column(String, nullable=False)
    mime = Column(String, nullable=False)
    size = Column(Integer, nullable=False)
    original_name = Column(String, nullable=False)
    storage_path = Column(String, nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)


class FindingTemplate(Base):
    __tablename__ = "finding_templates"
    id = Column(String, primary_key=True, default=_uuid)
    title = Column(String, nullable=False)
    severity = Column(String, nullable=False, default="medium")
    cvss_vector = Column(String, nullable=True)
    cwe = Column(String, nullable=True)
    summary_md = Column(Text, nullable=True)
    description_md = Column(Text, nullable=True)
    impact_md = Column(Text, nullable=True)
    recommendation_md = Column(Text, nullable=True)
    references = Column(Text, nullable=False, default="[]")
    tags = Column(Text, nullable=False, default="[]")
    language = Column(String, nullable=False, default="pt-BR")
    seed_key = Column(String, nullable=True, unique=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


# ── Notes, checklist, chat ────────────────────────────────────────────────────


class Note(Base):
    __tablename__ = "notes"
    id = Column(String, primary_key=True, default=_uuid)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String, nullable=False)
    body = Column(Text, nullable=False, default="")
    tags = Column(Text, nullable=False, default="[]")
    status = Column(String, nullable=False, default="draft")  # draft, verified, reported
    linked_node_id = Column(Integer, ForeignKey("nodes.id", ondelete="SET NULL"), nullable=True, index=True)
    finding_id = Column(String, ForeignKey("findings.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    project = relationship("Project", back_populates="notes")


class ChecklistItem(Base):
    __tablename__ = "checklist_items"
    id = Column(String, primary_key=True, default=_uuid)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    wstg_id = Column(String, nullable=False)
    title = Column(String, nullable=False)
    category = Column(String, nullable=False)
    status = Column(String, nullable=False, default="pending")  # pending, in_progress, done, n/a
    notes = Column(Text, nullable=True)
    finding_id = Column(String, ForeignKey("findings.id", ondelete="SET NULL"), nullable=True, index=True)


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id = Column(String, primary_key=True, default=_uuid)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String, nullable=False)  # user, assistant
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)


# ── Report ────────────────────────────────────────────────────────────────────


class Report(Base):
    __tablename__ = "reports"
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    executive_summary_md = Column(Text, nullable=True)
    methodology_md = Column(Text, nullable=True)
    conclusion_md = Column(Text, nullable=True)
    template_id = Column(String, ForeignKey("report_templates.id", ondelete="SET NULL"), nullable=True)
    include_checklist_appendix = Column(Boolean, nullable=False, default=True)
    include_ports_appendix = Column(Boolean, nullable=False, default=True)
    include_in_review = Column(Boolean, nullable=False, default=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class ReportTemplate(Base):
    __tablename__ = "report_templates"
    id = Column(String, primary_key=True, default=_uuid)
    name = Column(String, nullable=False)
    html = Column(Text, nullable=False)
    css = Column(Text, nullable=False, default="")
    is_builtin = Column(Boolean, nullable=False, default=False)
    builtin_key = Column(String, nullable=True, unique=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class ReportVersion(Base):
    __tablename__ = "report_versions"
    id = Column(String, primary_key=True, default=_uuid)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    label = Column(String, nullable=True)
    template_id = Column(String, ForeignKey("report_templates.id", ondelete="SET NULL"), nullable=True)
    template_name = Column(String, nullable=True)
    pdf_path = Column(String, nullable=False)
    sha256 = Column(String, nullable=False)
    size = Column(Integer, nullable=False)
    findings_count = Column(Integer, nullable=False, default=0)


# ── Jobs, imports, triage ─────────────────────────────────────────────────────


class Job(Base):
    __tablename__ = "jobs"
    id = Column(String, primary_key=True, default=_uuid)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    kind = Column(String, nullable=False)
    status = Column(String, nullable=False, default="queued")  # queued, running, done, failed
    progress = Column(Integer, nullable=False, default=0)
    message = Column(String, nullable=True)
    result_json = Column(Text, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)


class Import(Base):
    __tablename__ = "imports"
    id = Column(String, primary_key=True, default=_uuid)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    importer = Column(String, nullable=False)
    filename = Column(String, nullable=False)
    sha256 = Column(String, nullable=False)
    storage_path = Column(String, nullable=True)
    status = Column(String, nullable=False, default="queued")  # queued, running, done, failed, undone
    counts = Column(Text, nullable=False, default="{}")
    warnings = Column(Text, nullable=False, default="[]")
    job_id = Column(String, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)


class FindingCandidate(Base):
    __tablename__ = "finding_candidates"
    __table_args__ = (UniqueConstraint("project_id", "group_key", name="uq_candidate_group"),)
    id = Column(String, primary_key=True, default=_uuid)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    import_id = Column(String, ForeignKey("imports.id", ondelete="CASCADE"), nullable=True, index=True)
    source = Column(String, nullable=False)
    rule_id = Column(String, nullable=False)
    group_key = Column(String, nullable=False)
    title = Column(String, nullable=False)
    severity = Column(String, nullable=False, default="info")
    cvss_vector = Column(String, nullable=True)
    cvss_score = Column(Float, nullable=True)
    cve_ids = Column(Text, nullable=False, default="[]")
    cwe = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    solution = Column(Text, nullable=True)
    references = Column(Text, nullable=False, default="[]")
    status = Column(String, nullable=False, default="pending")  # pending, accepted, merged, discarded, deferred
    finding_id = Column(String, ForeignKey("findings.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, default=_now, nullable=False)

    assets = relationship(
        "CandidateAsset",
        back_populates="candidate",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="selectin",
    )


class CandidateAsset(Base):
    __tablename__ = "candidate_assets"
    __table_args__ = (UniqueConstraint("candidate_id", "fingerprint", name="uq_candidate_asset"),)
    id = Column(Integer, primary_key=True)
    candidate_id = Column(String, ForeignKey("finding_candidates.id", ondelete="CASCADE"), nullable=False, index=True)
    node_id = Column(Integer, ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    port_id = Column(Integer, ForeignKey("ports.id", ondelete="SET NULL"), nullable=True, index=True)
    detail = Column(String, nullable=False, default="")
    evidence = Column(Text, nullable=True)
    fingerprint = Column(String, nullable=False)
    import_id = Column(String, ForeignKey("imports.id", ondelete="CASCADE"), nullable=True, index=True)

    candidate = relationship("FindingCandidate", back_populates="assets")
    node = relationship("Node", lazy="selectin")
    port = relationship("Port", lazy="selectin")


# ── Enrichment caches ─────────────────────────────────────────────────────────


class CveCache(Base):
    __tablename__ = "cve_cache"
    cve_id = Column(String, primary_key=True)
    data = Column(Text, nullable=False)  # JSON: description, cvss_vector, cvss_score, references, cwe
    epss = Column(Float, nullable=True)
    fetched_at = Column(DateTime, default=_now, nullable=False)


class CpeQueryCache(Base):
    __tablename__ = "cpe_query_cache"
    cpe = Column(String, primary_key=True)
    cve_ids = Column(Text, nullable=False, default="[]")
    fetched_at = Column(DateTime, default=_now, nullable=False)


class KevEntry(Base):
    __tablename__ = "kev_entries"
    cve_id = Column(String, primary_key=True)
    name = Column(String, nullable=True)
    date_added = Column(String, nullable=True)
