"""Report rendering: Markdown → sanitized HTML, sandboxed Jinja2 templates,
HTML → PDF with WeasyPrint.

Security: templates run in a ``SandboxedEnvironment`` with autoescape; all
Markdown is rendered without raw HTML and cleaned with ``nh3``; the PDF
renderer only resolves ``pwnc://`` URLs (project attachments, template
assets) and ``data:`` URIs — any http(s)/file URL is refused, so neither a
template nor a finding can make the server fetch remote or local files.
"""

import datetime
import json
import logging
import os
import re

import nh3
from jinja2 import ChainableUndefined, TemplateError
from jinja2.sandbox import SandboxedEnvironment
from markdown_it import MarkdownIt
from markupsafe import Markup
from sqlalchemy.orm import Session
from weasyprint import CSS, HTML
from weasyprint.urls import URLFetcher, URLFetcherResponse

from src.data import models
from src.domain.common import SEVERITIES, SEVERITY_RANK, jload
from src.domain.enrichment.sources import kev_set
from src.domain.reports.i18n import translator

_log = logging.getLogger("pwncortex.report")
TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")

SEVERITY_COLORS = {
    "critical": "#9b1c1c",
    "high": "#c2410c",
    "medium": "#b7791f",
    "low": "#2f6f9f",
    "info": "#5b6470",
}

_md = MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": False}).enable(
    ["table", "strikethrough"]
)
_ALLOWED_TAGS = {
    "p",
    "br",
    "hr",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "strong",
    "em",
    "del",
    "s",
    "code",
    "pre",
    "blockquote",
    "ul",
    "ol",
    "li",
    "a",
    "img",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
}
_ALLOWED_ATTRS = {
    "a": {"href", "title"},
    "img": {"src", "alt", "title"},
    "th": {"style"},
    "td": {"style"},
    "ol": {"start"},
}
_ATTACHMENT_REF = re.compile(r"\]\(attachment:([0-9a-fA-F-]{36})")


class ReportRenderError(Exception):
    pass


def markdown_html(text: str | None) -> Markup:
    if not text:
        return Markup("")
    text = _ATTACHMENT_REF.sub(r"](pwnc://attachment/\1", text)
    html = _md.render(text)
    clean = nh3.clean(
        html,
        tags=_ALLOWED_TAGS,
        attributes=_ALLOWED_ATTRS,
        url_schemes={"http", "https", "mailto", "pwnc"},
        link_rel="noopener noreferrer",
    )
    return Markup(clean)  # noqa: S704 - sanitized by nh3 above


# ── Chart ─────────────────────────────────────────────────────────────────────


def severity_chart_svg(counts: dict[str, int], t) -> Markup:
    """Horizontal bar chart of findings per severity (server-side SVG)."""
    width, bar_h, gap, label_w = 520, 22, 10, 110
    height = len(SEVERITIES) * (bar_h + gap) + gap
    peak = max(counts.values() or [0]) or 1
    rows = []
    for i, sev in enumerate(SEVERITIES):
        y = gap + i * (bar_h + gap)
        n = counts.get(sev, 0)
        w = 0 if n == 0 else max(4, int((width - label_w - 50) * n / peak))
        rows.append(
            f'<text x="{label_w - 10}" y="{y + bar_h * 0.7:.1f}" text-anchor="end" class="lbl">'
            f"{t('severity_' + sev)}</text>"
            f'<rect x="{label_w}" y="{y}" width="{w}" height="{bar_h}" rx="3" fill="{SEVERITY_COLORS[sev]}"/>'
            f'<text x="{label_w + w + 8}" y="{y + bar_h * 0.7:.1f}" class="val">{n}</text>'
        )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
        f'height="{height}" class="severity-chart" role="img"><style>.lbl{{font:11px sans-serif;fill:#333}}'
        f".val{{font:bold 11px sans-serif;fill:#333}}</style>{''.join(rows)}</svg>"
    )
    return Markup(svg)  # noqa: S704 - built from numbers and our own label strings


# ── Context ───────────────────────────────────────────────────────────────────


def _date(d, lang: str) -> str:
    if not d:
        return ""
    return d.strftime("%d/%m/%Y") if lang == "pt-BR" else d.strftime("%Y-%m-%d")


def _asset_label(node: models.Node) -> str:
    return node.ip_address or node.url or node.hostname or f"#{node.id}"


def build_context(db: Session, project: models.Project, version_label: str | None = None) -> dict:
    report = db.get(models.Report, project.id) or models.Report(project_id=project.id)
    lang = project.report_language or "pt-BR"
    t = translator(lang)
    statuses = ["ready", "in_review"] if report.include_in_review else ["ready"]
    findings = (
        db.query(models.Finding)
        .filter(models.Finding.project_id == project.id, models.Finding.workflow_status.in_(statuses))
        .all()
    )
    findings.sort(key=lambda f: (-SEVERITY_RANK.get(f.severity, 0), f.sort_order, -(f.cvss_score or 0), f.title))
    all_cves = {c for f in findings for c in jload(f.cve_ids)}
    kev = kev_set(db, all_cves)

    f_ctx = []
    counts = dict.fromkeys(SEVERITIES, 0)
    affected = set()
    for i, f in enumerate(findings, 1):
        counts[f.severity] = counts.get(f.severity, 0) + 1
        assets = []
        for a in f.assets:
            affected.add(a.node_id)
            assets.append(
                {
                    "label": _asset_label(a.node),
                    "hostname": a.node.hostname if a.node.hostname != _asset_label(a.node) else None,
                    "port": f"{a.port.port_number}/{a.port.protocol}" if a.port else None,
                    "detail": a.detail or None,
                }
            )
        cves = jload(f.cve_ids)
        f_ctx.append(
            {
                "id": f.id,
                "ref": f"F-{i:02d}",
                "title": f.title,
                "severity": f.severity,
                "severity_label": t("severity_" + f.severity),
                "severity_color": SEVERITY_COLORS.get(f.severity, "#555"),
                "cvss_score": f.cvss_score,
                "cvss_vector": f.cvss_vector,
                "cvss_version": f.cvss_version,
                "cwe": f.cwe,
                "cve_ids": cves,
                "kev": bool(kev & set(cves)),
                "in_review": f.workflow_status != "ready",
                "remediation_status": f.remediation_status,
                "remediation_label": t("remediation_" + f.remediation_status),
                "retest_date": _date(f.retest_date, lang),
                "retest_notes": markdown_html(f.retest_notes_md),
                "summary": markdown_html(f.summary_md),
                "description": markdown_html(f.description_md),
                "impact": markdown_html(f.impact_md),
                "recommendation": markdown_html(f.recommendation_md),
                "references": [r for r in jload(f.references) if isinstance(r, str)],
                "assets": assets,
                "evidences": [{"title": e.title, "body": markdown_html(e.body_md)} for e in f.evidences],
            }
        )

    nodes = db.query(models.Node).filter_by(project_id=project.id).order_by(models.Node.ip_address).all()
    a_ctx = []
    for n in nodes:
        open_ports = sorted((p for p in n.ports if p.state == "open"), key=lambda p: (p.protocol, p.port_number))
        a_ctx.append(
            {
                "label": _asset_label(n),
                "hostname": n.hostname,
                "os": n.os_info,
                "in_scope": n.in_scope,
                "ports": [
                    {
                        "port": p.port_number,
                        "protocol": p.protocol,
                        "service": p.service,
                        "version": " ".join(x for x in [p.product, p.version] if x),
                    }
                    for p in open_ports
                ],
            }
        )

    checklist = []
    if report.include_checklist_appendix:
        cats: dict[str, dict] = {}
        for item in db.query(models.ChecklistItem).filter_by(project_id=project.id).all():
            c = cats.setdefault(item.category, {"name": item.category, "done": 0, "total": 0, "na": 0})
            if item.status == "n/a":
                c["na"] += 1
                continue
            c["total"] += 1
            c["done"] += int(item.status == "done")
        checklist = [c for c in cats.values() if c["total"]]

    return {
        "lang": lang,
        "t": t,
        "generated_at": _date(datetime.date.today(), lang),
        "version_label": version_label or "",
        "project": {
            "name": project.name,
            "client_name": project.client_name or project.name,
            "engagement_type": t("type_" + project.engagement_type) if project.engagement_type else "",
            "start_date": _date(project.start_date, lang),
            "end_date": _date(project.end_date, lang),
            "testers": project.testers or "",
            "classification": project.classification or ("Confidencial" if lang == "pt-BR" else "Confidential"),
            "scope": markdown_html(project.scope_md),
            "out_of_scope": markdown_html(project.out_of_scope_md),
        },
        "report": {
            "executive_summary": markdown_html(report.executive_summary_md),
            "methodology": markdown_html(report.methodology_md),
            "conclusion": markdown_html(report.conclusion_md),
            "include_ports_appendix": report.include_ports_appendix,
            "include_checklist_appendix": report.include_checklist_appendix,
        },
        "findings": f_ctx,
        "has_in_review": any(f["in_review"] for f in f_ctx),
        "assets": a_ctx,
        "checklist": checklist,
        "stats": {
            "counts": counts,
            "total": len(f_ctx),
            "assets_total": len(nodes),
            "assets_affected": len(affected),
            "chart": severity_chart_svg(counts, t),
        },
        "severities": SEVERITIES,
        "severity_colors": SEVERITY_COLORS,
    }


# ── Rendering ─────────────────────────────────────────────────────────────────


def _env() -> SandboxedEnvironment:
    env = SandboxedEnvironment(autoescape=True, undefined=ChainableUndefined, trim_blocks=True, lstrip_blocks=True)
    env.globals["asset"] = lambda name: f"pwnc://template-asset/{name}"
    env.filters["tojson"] = lambda v: Markup(json.dumps(v))  # noqa: S704
    return env


def render_html(template_html: str, context: dict) -> str:
    try:
        return _env().from_string(template_html).render(**context)
    except TemplateError as exc:
        line = getattr(exc, "lineno", None)
        raise ReportRenderError(f"Erro no template{f' (linha {line})' if line else ''}: {exc}") from exc
    except Exception as exc:  # noqa: BLE001 - sandbox SecurityError and friends
        raise ReportRenderError(f"Erro ao renderizar o template: {type(exc).__name__}: {exc}") from exc


class RestrictedFetcher(URLFetcher):
    def __init__(self, db: Session, project_id: str | None, template_id: str | None):
        super().__init__(timeout=1, allowed_protocols={"pwnc", "data"})
        self.db = db
        self.project_id = project_id
        self.template_id = template_id
        self.blocked: list[str] = []

    def fetch(self, url, headers=None):
        if url.startswith("data:"):
            return super().fetch(url, headers)
        if url.startswith("pwnc://attachment/") and self.project_id:
            att = self.db.get(models.Attachment, url.rsplit("/", 1)[-1])
            if att and att.project_id == self.project_id and att.mime.startswith("image/"):
                return self._file(att)
        elif url.startswith("pwnc://template-asset/") and self.template_id:
            name = url.split("pwnc://template-asset/", 1)[1]
            att = self.db.query(models.Attachment).filter_by(template_id=self.template_id, name=name).first()
            if att:
                return self._file(att)
        self.blocked.append(url[:200])
        raise ValueError(f"URL bloqueada pelo PwnCortex: {url[:200]}")

    @staticmethod
    def _file(att: models.Attachment) -> URLFetcherResponse:
        with open(att.storage_path, "rb") as fh:
            body = fh.read()
        return URLFetcherResponse(f"pwnc://file/{att.id}", body=body, headers={"Content-Type": att.mime})


def render_pdf(
    db: Session, html: str, css: str, project_id: str | None, template_id: str | None
) -> tuple[bytes, list[str]]:
    fetcher = RestrictedFetcher(db=db, project_id=project_id, template_id=template_id)
    try:
        doc = HTML(string=html, base_url="pwnc://report/", url_fetcher=fetcher)
        stylesheets = [CSS(string=css, base_url="pwnc://report/", url_fetcher=fetcher)] if css else []
        pdf = doc.write_pdf(stylesheets=stylesheets)
    except Exception as exc:  # noqa: BLE001
        _log.exception("PDF rendering failed")
        raise ReportRenderError(f"Falha ao gerar o PDF: {type(exc).__name__}: {exc}") from exc
    return pdf, fetcher.blocked


def builtin_template() -> tuple[str, str]:
    with open(os.path.join(TEMPLATES_DIR, "default.html"), encoding="utf-8") as fh:
        html = fh.read()
    with open(os.path.join(TEMPLATES_DIR, "default.css"), encoding="utf-8") as fh:
        css = fh.read()
    return html, css


def resolve_template(db: Session, report: models.Report | None) -> models.ReportTemplate:
    tpl = db.get(models.ReportTemplate, report.template_id) if report and report.template_id else None
    if tpl is None:
        tpl = db.query(models.ReportTemplate).filter_by(builtin_key="default").first()
    if tpl is None:
        raise ReportRenderError("Nenhum template de relatório disponível.")
    return tpl


def preflight(db: Session, project: models.Project) -> list[str]:
    """Warnings shown before generating."""
    warnings = []
    report = db.get(models.Report, project.id)
    statuses = ["ready", "in_review"] if report and report.include_in_review else ["ready"]
    findings = (
        db.query(models.Finding)
        .filter(models.Finding.project_id == project.id, models.Finding.workflow_status.in_(statuses))
        .all()
    )
    if not findings:
        warnings.append("Nenhum achado com status “Pronto”: o relatório sairá sem achados.")
    no_rec = [f.title for f in findings if not (f.recommendation_md or "").strip()]
    if no_rec:
        warnings.append(f"{len(no_rec)} achado(s) sem recomendação: {', '.join(no_rec[:3])}")
    no_asset = [f.title for f in findings if not f.assets]
    if no_asset:
        warnings.append(f"{len(no_asset)} achado(s) sem ativo afetado: {', '.join(no_asset[:3])}")
    if not report or not (report.executive_summary_md or "").strip():
        warnings.append("O sumário executivo está vazio.")
    drafts = db.query(models.Finding).filter_by(project_id=project.id, workflow_status="draft").count()
    if drafts:
        warnings.append(f"{drafts} achado(s) em rascunho não entram no relatório.")
    return warnings
