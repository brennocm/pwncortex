import datetime
import hashlib
import os
import threading

from sqlalchemy.orm import Session

from src.data import models
from src.domain import storage
from src.domain.common import jdump
from src.domain.finding_templates_seed import T as SEED_TEMPLATES
from src.domain.jobs import JobContext, JobError
from src.domain.reports.engine import (
    ReportRenderError,
    build_context,
    builtin_template,
    render_html,
    render_pdf,
    resolve_template,
)


def seed_builtins(db: Session) -> None:
    """Keep the built-in report template current and seed finding templates once."""
    html, css = builtin_template()
    tpl = db.query(models.ReportTemplate).filter_by(builtin_key="default").first()
    if tpl is None:
        db.add(
            models.ReportTemplate(name="PwnCortex Padrão", html=html, css=css, is_builtin=True, builtin_key="default")
        )
    elif tpl.html != html or tpl.css != css:
        tpl.html, tpl.css = html, css
    seeded = {
        k for (k,) in db.query(models.FindingTemplate.seed_key).filter(models.FindingTemplate.seed_key.isnot(None))
    }
    seeded_flag = db.get(models.AppSettings, "finding_templates_seeded")
    if seeded_flag is None:
        for t in SEED_TEMPLATES:
            if t["seed_key"] in seeded:
                continue
            from src.domain.cvss_utils import try_score

            scored = try_score(t.get("cvss_vector"))
            db.add(
                models.FindingTemplate(
                    seed_key=t["seed_key"],
                    title=t["title"],
                    severity=scored.severity if scored else "medium",
                    cvss_vector=scored.vector if scored else None,
                    cwe=t.get("cwe"),
                    summary_md=t.get("summary_md"),
                    description_md=t.get("description_md"),
                    impact_md=t.get("impact_md"),
                    recommendation_md=t.get("recommendation_md"),
                    references=jdump(t.get("references", [])),
                    tags=jdump(t.get("tags", [])),
                    language="pt-BR",
                )
            )
        db.add(models.AppSettings(key="finding_templates_seeded", value="1"))
    db.commit()


def ensure_report(db: Session, project_id: str) -> models.Report:
    report = db.get(models.Report, project_id)
    if report is None:
        report = models.Report(project_id=project_id)
        db.add(report)
        db.flush()
    return report


def render_project_pdf(
    db: Session,
    project: models.Project,
    template: models.ReportTemplate | None = None,
    html_override: str | None = None,
    css_override: str | None = None,
    version_label: str | None = None,
) -> tuple[bytes, list[str], models.ReportTemplate]:
    report = ensure_report(db, project.id)
    tpl = template or resolve_template(db, report)
    ctx = build_context(db, project, version_label=version_label)
    html = render_html(html_override if html_override is not None else tpl.html, ctx)
    pdf, blocked = render_pdf(db, html, css_override if css_override is not None else tpl.css, project.id, tpl.id)
    return pdf, blocked, tpl


# The live preview re-renders after every edit; WeasyPrint takes ~0.1 s per page, so
# the preview shows the first findings only, renders one project at a time and
# reuses the last PDF while the rendered HTML/CSS is unchanged.
PREVIEW_FINDINGS = 10
PREVIEW_ASSETS = 30
_preview_locks: dict[str, threading.Lock] = {}
_preview_cache: dict[str, tuple[str, bytes, list[str]]] = {}
_preview_guard = threading.Lock()


def render_preview_pdf(
    db: Session,
    project: models.Project,
    template: models.ReportTemplate | None = None,
    html_override: str | None = None,
    css_override: str | None = None,
) -> tuple[bytes, list[str], int]:
    """PDF preview and how many findings it leaves out."""
    with _preview_guard:
        lock = _preview_locks.setdefault(project.id, threading.Lock())
    with lock:
        tpl = template or resolve_template(db, ensure_report(db, project.id))
        ctx = build_context(db, project, version_label="prévia")
        omitted = max(0, len(ctx["findings"]) - PREVIEW_FINDINGS)
        ctx["findings"] = ctx["findings"][:PREVIEW_FINDINGS]
        ctx["assets"] = ctx["assets"][:PREVIEW_ASSETS]
        html = render_html(html_override if html_override is not None else tpl.html, ctx)
        css = css_override if css_override is not None else tpl.css
        rows = db.query(models.Attachment.name, models.Attachment.sha256).filter_by(template_id=tpl.id).all()
        assets = ",".join(sorted(f"{name}:{digest}" for name, digest in rows))
        key = hashlib.sha256(f"{tpl.id}\0{assets}\0{html}\0{css}".encode()).hexdigest()
        cached = _preview_cache.get(project.id)
        if cached and cached[0] == key:
            return cached[1], cached[2], omitted
        pdf, blocked = render_pdf(db, html, css, project.id, tpl.id)
        _preview_cache[project.id] = (key, pdf, blocked)
        return pdf, blocked, omitted


def forget_preview(project_id: str) -> None:
    _preview_cache.pop(project_id, None)
    with _preview_guard:
        _preview_locks.pop(project_id, None)


def run_generate_version(ctx: JobContext, project_id: str, label: str | None) -> dict:
    db = ctx.db
    project = db.get(models.Project, project_id)
    if project is None:
        raise JobError("Projeto não encontrado.")
    ctx.progress(10, "Montando o relatório")
    count = db.query(models.ReportVersion).filter_by(project_id=project_id).count()
    label = (label or "").strip() or f"v{count + 1}"
    try:
        ctx.progress(30, "Gerando PDF")
        pdf, blocked, tpl = render_project_pdf(db, project, version_label=label)
    except ReportRenderError as exc:
        raise JobError(str(exc)) from exc
    path, digest = storage.store(pdf, storage.project_dir(project_id, "reports"), "pdf")
    findings = db.query(models.Finding).filter_by(project_id=project_id, workflow_status="ready").count()
    v = models.ReportVersion(
        project_id=project_id,
        label=label,
        template_id=tpl.id,
        template_name=tpl.name,
        pdf_path=path,
        sha256=digest,
        size=os.path.getsize(path),
        findings_count=findings,
        created_at=datetime.datetime.now(datetime.UTC).replace(tzinfo=None),
    )
    db.add(v)
    db.commit()
    return {"version_id": v.id, "label": label, "blocked_urls": blocked}
