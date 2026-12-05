"""API request/response models (Pydantic v2)."""

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Severity = Literal["critical", "high", "medium", "low", "info"]
Workflow = Literal["draft", "in_review", "ready"]
Remediation = Literal["open", "fixed", "accepted_risk", "false_positive"]
EngagementType = Literal["external", "internal", "web", "ad", "mixed"]
Language = Literal["pt-BR", "en"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ── Auth ──────────────────────────────────────────────────────────────────────


class AuthStatus(BaseModel):
    configured: bool
    authenticated: bool


class SetupIn(BaseModel):
    token: str
    password: str = Field(min_length=10, max_length=256)


class LoginIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=256)


# ── Projects ──────────────────────────────────────────────────────────────────


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    client_name: str | None = Field(None, max_length=200)
    engagement_type: EngagementType | None = None
    start_date: dt.date | None = None
    end_date: dt.date | None = None
    scope_md: str | None = None
    out_of_scope_md: str | None = None
    testers: str | None = Field(None, max_length=500)
    classification: str | None = Field(None, max_length=100)
    report_language: Language = "pt-BR"


class ProjectPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = None
    client_name: str | None = Field(None, max_length=200)
    engagement_type: EngagementType | None = None
    start_date: dt.date | None = None
    end_date: dt.date | None = None
    scope_md: str | None = None
    out_of_scope_md: str | None = None
    testers: str | None = Field(None, max_length=500)
    classification: str | None = Field(None, max_length=100)
    report_language: Language | None = None
    status: Literal["active", "archived"] | None = None


class ProjectStats(BaseModel):
    assets: int = 0
    open_ports: int = 0
    findings: dict[str, int] = {}
    findings_total: int = 0
    candidates_pending: int = 0
    checklist_done: int = 0
    checklist_total: int = 0
    progress: int = 0


class ProjectOut(ORM):
    id: str
    name: str
    description: str | None
    client_name: str | None
    engagement_type: str | None
    start_date: dt.date | None
    end_date: dt.date | None
    scope_md: str | None
    out_of_scope_md: str | None
    testers: str | None
    classification: str | None
    report_language: str
    status: str
    created_at: dt.datetime
    updated_at: dt.datetime
    stats: ProjectStats | None = None


# ── Assets ────────────────────────────────────────────────────────────────────


class PortOut(ORM):
    id: int
    port_number: int
    protocol: str
    state: str
    reason: str | None
    service: str | None
    product: str | None
    version: str | None
    extrainfo: str | None
    cpe: str | None
    scripts: dict | None = None

    @field_validator("scripts", mode="before")
    @classmethod
    def _scripts(cls, v):
        import json

        if isinstance(v, str):
            try:
                v = json.loads(v)
            except ValueError:
                return {"output": v}
        if isinstance(v, list):  # legacy libnmap format
            return {str(s.get("id", i)): s.get("output", "") for i, s in enumerate(v) if isinstance(s, dict)}
        return v


class AssetIn(BaseModel):
    kind: Literal["host", "web", "cloud", "other"] = "host"
    ip_address: str | None = Field(None, max_length=100)
    hostname: str | None = Field(None, max_length=255)
    url: str | None = Field(None, max_length=1000)
    os_info: str | None = Field(None, max_length=255)
    notes: str | None = None
    tags: list[str] = []
    in_scope: bool = True


class AssetPatch(BaseModel):
    kind: Literal["host", "web", "cloud", "other"] | None = None
    ip_address: str | None = Field(None, max_length=100)
    hostname: str | None = Field(None, max_length=255)
    url: str | None = Field(None, max_length=1000)
    os_info: str | None = Field(None, max_length=255)
    notes: str | None = None
    tags: list[str] | None = None
    in_scope: bool | None = None


class PortIn(BaseModel):
    port_number: int = Field(ge=0, le=65535)
    protocol: Literal["tcp", "udp", "sctp"] = "tcp"
    state: str = "open"
    service: str | None = None
    product: str | None = None
    version: str | None = None


class AssetOut(BaseModel):
    id: int
    kind: str
    label: str
    ip_address: str | None
    hostname: str | None
    url: str | None
    os_info: str | None
    notes: str | None
    tags: list[str]
    in_scope: bool
    open_ports: int
    risk: Severity | None
    findings_open: int
    extraports: list | None = None
    host_scripts: dict | None = None
    ports: list[PortOut] | None = None
    created_at: dt.datetime


# ── Findings ──────────────────────────────────────────────────────────────────


class AssetRef(BaseModel):
    node_id: int
    port_id: int | None = None
    detail: str | None = Field(None, max_length=500)


class FindingAssetOut(BaseModel):
    id: int
    node_id: int
    label: str
    hostname: str | None
    port_id: int | None
    port: str | None
    detail: str


class EvidenceIn(BaseModel):
    title: str = Field("", max_length=300)
    body_md: str = ""


class EvidencePatch(BaseModel):
    title: str | None = Field(None, max_length=300)
    body_md: str | None = None
    sort_order: int | None = None


class EvidenceOut(ORM):
    id: str
    finding_id: str | None
    title: str
    body_md: str
    sort_order: int
    created_at: dt.datetime
    updated_at: dt.datetime


class FindingIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    severity: Severity | None = None
    severity_override_reason: str | None = None
    cvss_vector: str | None = None
    workflow_status: Workflow = "draft"
    remediation_status: Remediation = "open"
    summary_md: str | None = None
    description_md: str | None = None
    impact_md: str | None = None
    recommendation_md: str | None = None
    references: list[str] = []
    cve_ids: list[str] = []
    cwe: str | None = Field(None, max_length=30)
    assets: list[AssetRef] = []


class FindingPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=300)
    severity: Severity | None = None
    severity_override_reason: str | None = None
    cvss_vector: str | None = None
    workflow_status: Workflow | None = None
    remediation_status: Remediation | None = None
    retest_date: dt.date | None = None
    retest_notes_md: str | None = None
    summary_md: str | None = None
    description_md: str | None = None
    impact_md: str | None = None
    recommendation_md: str | None = None
    references: list[str] | None = None
    cve_ids: list[str] | None = None
    cwe: str | None = Field(None, max_length=30)
    sort_order: int | None = None


class FindingOut(BaseModel):
    id: str
    project_id: str
    title: str
    severity: Severity
    severity_override_reason: str | None
    cvss_version: str | None
    cvss_vector: str | None
    cvss_score: float | None
    workflow_status: str
    remediation_status: str
    retest_date: dt.date | None
    retest_notes_md: str | None
    summary_md: str | None
    description_md: str | None
    impact_md: str | None
    recommendation_md: str | None
    references: list[str]
    cve_ids: list[str]
    cwe: str | None
    source: str
    template_id: str | None
    sort_order: int
    kev: bool = False
    epss: float | None = None
    assets: list[FindingAssetOut] = []
    evidence_count: int = 0
    evidences: list[EvidenceOut] | None = None
    created_at: dt.datetime
    updated_at: dt.datetime


class BulkFindingsIn(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=1000)
    workflow_status: Workflow | None = None
    remediation_status: Remediation | None = None
    delete: bool = False


class ReorderIn(BaseModel):
    ids: list[str]


class FromTemplateIn(BaseModel):
    template_id: str
    assets: list[AssetRef] = []


class AttachmentOut(ORM):
    id: str
    mime: str
    size: int
    original_name: str
    markdown: str
    created_at: dt.datetime


# ── Templates ─────────────────────────────────────────────────────────────────


class FindingTemplateIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    severity: Severity = "medium"
    cvss_vector: str | None = None
    cwe: str | None = Field(None, max_length=30)
    summary_md: str | None = None
    description_md: str | None = None
    impact_md: str | None = None
    recommendation_md: str | None = None
    references: list[str] = []
    tags: list[str] = []
    language: Language = "pt-BR"


class FindingTemplatePatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=300)
    severity: Severity | None = None
    cvss_vector: str | None = None
    cwe: str | None = Field(None, max_length=30)
    summary_md: str | None = None
    description_md: str | None = None
    impact_md: str | None = None
    recommendation_md: str | None = None
    references: list[str] | None = None
    tags: list[str] | None = None
    language: Language | None = None


class FindingTemplateOut(BaseModel):
    id: str
    title: str
    severity: str
    cvss_vector: str | None
    cvss_score: float | None = None
    cwe: str | None
    summary_md: str | None
    description_md: str | None
    impact_md: str | None
    recommendation_md: str | None
    references: list[str]
    tags: list[str]
    language: str
    created_at: dt.datetime
    updated_at: dt.datetime


class ReportTemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    html: str
    css: str = ""


class ReportTemplatePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    html: str | None = None
    css: str | None = None


class TemplateAssetOut(BaseModel):
    id: str
    name: str
    mime: str
    size: int


class ReportTemplateOut(ORM):
    id: str
    name: str
    html: str
    css: str
    is_builtin: bool
    created_at: dt.datetime
    updated_at: dt.datetime
    assets: list[TemplateAssetOut] = []


class TemplatePreviewIn(BaseModel):
    project_id: str
    html: str | None = None
    css: str | None = None


# ── Report ────────────────────────────────────────────────────────────────────


class ReportIn(BaseModel):
    executive_summary_md: str | None = None
    methodology_md: str | None = None
    conclusion_md: str | None = None
    template_id: str | None = None
    include_checklist_appendix: bool | None = None
    include_ports_appendix: bool | None = None
    include_in_review: bool | None = None


class ReportOut(ORM):
    project_id: str
    executive_summary_md: str | None
    methodology_md: str | None
    conclusion_md: str | None
    template_id: str | None
    include_checklist_appendix: bool
    include_ports_appendix: bool
    include_in_review: bool
    updated_at: dt.datetime
    warnings: list[str] = []


class ReportVersionOut(ORM):
    id: str
    label: str | None
    template_name: str | None
    created_at: dt.datetime
    size: int
    sha256: str
    findings_count: int


class RenderIn(BaseModel):
    label: str | None = Field(None, max_length=100)


# ── Notes / checklist / chat ──────────────────────────────────────────────────


class NoteIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    body: str = ""
    tags: list[str] = []
    status: Literal["draft", "verified", "reported"] = "draft"
    linked_node_id: int | None = None


class NotePatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=300)
    body: str | None = None
    tags: list[str] | None = None
    status: Literal["draft", "verified", "reported"] | None = None
    linked_node_id: int | None = None


class NoteOut(BaseModel):
    id: str
    project_id: str
    title: str
    body: str
    tags: list[str]
    status: str
    linked_node_id: int | None
    finding_id: str | None
    created_at: dt.datetime
    updated_at: dt.datetime


class ChecklistItemOut(ORM):
    id: str
    wstg_id: str
    title: str
    category: str
    status: str
    notes: str | None
    finding_id: str | None


class ChecklistPatch(BaseModel):
    status: Literal["pending", "in_progress", "done", "n/a"] | None = None
    notes: str | None = None
    finding_id: str | None = None


class ChatIn(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    focus: str | None = Field(None, max_length=500)


class ChatMessageOut(ORM):
    id: str
    role: str
    content: str
    created_at: dt.datetime


# ── Jobs / imports / triage ───────────────────────────────────────────────────


class JobOut(BaseModel):
    id: str
    project_id: str | None
    kind: str
    status: str
    progress: int
    message: str | None
    result: dict | None
    error: str | None
    created_at: dt.datetime
    finished_at: dt.datetime | None


class ImportOut(BaseModel):
    id: str
    importer: str
    importer_label: str
    filename: str
    sha256: str
    status: str
    counts: dict
    warnings: list[str]
    job_id: str | None
    created_at: dt.datetime


class ImportStarted(BaseModel):
    import_id: str | None = None
    job_id: str | None = None
    note_id: str | None = None
    importer: str
    message: str


class CandidateAssetOut(BaseModel):
    id: int
    node_id: int
    label: str
    port: str | None
    detail: str
    evidence: str | None


class CandidateOut(BaseModel):
    id: str
    source: str
    rule_id: str
    title: str
    severity: str
    cvss_vector: str | None
    cvss_score: float | None
    cve_ids: list[str]
    cwe: str | None
    description: str | None
    solution: str | None
    references: list[str]
    status: str
    finding_id: str | None
    kev: bool = False
    epss: float | None = None
    asset_count: int = 0
    assets: list[CandidateAssetOut] | None = None
    same_cve_as: list[str] = []
    created_at: dt.datetime


class CandidateAction(BaseModel):
    action: Literal["accept", "merge", "discard", "defer", "reopen"]
    template_id: str | None = None
    finding_id: str | None = None


class CandidateBulk(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=2000)
    action: Literal["accept", "discard", "defer", "reopen"]


class MergeCandidatesIn(BaseModel):
    keep_id: str
    merge_ids: list[str] = Field(min_length=1)


class TemplateSuggestion(BaseModel):
    template_id: str
    title: str
    score: float


# ── Settings / AI ─────────────────────────────────────────────────────────────


class SettingsOut(BaseModel):
    llm_provider: str
    ollama_model: str
    openrouter_model: str
    openrouter_api_key_set: bool
    nvd_api_key_set: bool
    llm_timeout: int
    offline: bool
    offline_forced: bool
    auto_enrich: bool
    epss_enabled: bool
    nvd_min_severity: str
    import_min_severity: str
    kev_entries: int
    kev_updated_at: str | None


class SettingsPatch(BaseModel):
    llm_provider: Literal["ollama", "openrouter"] | None = None
    ollama_model: str | None = Field(None, max_length=200)
    openrouter_model: str | None = Field(None, max_length=200)
    openrouter_api_key: str | None = Field(None, max_length=500)
    nvd_api_key: str | None = Field(None, max_length=200)
    llm_timeout: int | None = Field(None, ge=10, le=600)
    offline: bool | None = None
    auto_enrich: bool | None = None
    epss_enabled: bool | None = None
    nvd_min_severity: Severity | None = None
    import_min_severity: Severity | None = None


class LLMTestIn(BaseModel):
    llm_provider: Literal["ollama", "openrouter"] | None = None
    ollama_model: str | None = None
    openrouter_model: str | None = None
    openrouter_api_key: str | None = None


class DraftFindingIn(BaseModel):
    text: str = Field(min_length=3, max_length=20000)
    language: Language | None = None


class TranslateIn(BaseModel):
    target: Language


class CvssIn(BaseModel):
    vector: str = Field(max_length=300)


class CvssOut(BaseModel):
    version: str
    vector: str
    score: float
    severity: str
    metrics: dict
