"""Finding rules: CVSS-derived severity, templates, promotion and triage."""

import difflib
import re

from sqlalchemy.orm import Session

from src.data import models
from src.domain.common import SEVERITY_RANK, jdump, jload, max_severity, normalize_severity, severity_from_score
from src.domain.cvss_utils import score as cvss_score

TEXT_FIELDS = ("summary_md", "description_md", "impact_md", "recommendation_md")
_IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


class FindingError(ValueError):
    pass


def apply_cvss(finding: models.Finding, vector: str | None) -> None:
    """Set vector/score/version; severity follows the score unless overridden."""
    if vector:
        r = cvss_score(vector)  # raises InvalidVector
        finding.cvss_vector, finding.cvss_score, finding.cvss_version = r.vector, r.score, r.version
        if not finding.severity_override_reason:
            finding.severity = r.severity
    else:
        finding.cvss_vector = finding.cvss_score = finding.cvss_version = None


def set_severity(finding: models.Finding, severity: str | None, reason: str | None) -> None:
    """Manual severity: free when there is no vector, needs a reason to override one."""
    if severity is None:
        return
    severity = normalize_severity(severity)
    if finding.cvss_vector:
        if finding.cvss_score is not None and severity == severity_from_score(finding.cvss_score):
            finding.severity_override_reason = None
            finding.severity = severity
            return
        if not (reason or "").strip():
            raise FindingError("Para mudar a severidade calculada pelo CVSS, informe a justificativa.")
        finding.severity_override_reason = reason.strip()
    else:
        finding.severity_override_reason = None
    finding.severity = severity


def add_assets(db: Session, finding: models.Finding, refs: list[dict], import_id: str | None = None) -> int:
    """refs: [{node_id, port_id?, detail?}] — nodes must belong to the finding's project."""
    added = 0
    for ref in refs:
        node = db.get(models.Node, int(ref["node_id"]))
        if node is None or node.project_id != finding.project_id:
            raise FindingError(f"Ativo {ref['node_id']} não pertence a este projeto.")
        port_id = ref.get("port_id")
        if port_id is not None:
            port = db.get(models.Port, int(port_id))
            if port is None or port.node_id != node.id:
                raise FindingError("Porta não pertence ao ativo informado.")
        detail = (ref.get("detail") or "").strip()[:500]
        exists = (
            db.query(models.FindingAsset)
            .filter_by(finding_id=finding.id, node_id=node.id, port_id=port_id, detail=detail)
            .first()
        )
        if not exists:
            db.add(
                models.FindingAsset(
                    finding_id=finding.id, node_id=node.id, port_id=port_id, detail=detail, import_id=import_id
                )
            )
            added += 1
    db.flush()
    return added


def next_sort_order(db: Session, project_id: str) -> int:
    last = (
        db.query(models.Finding.sort_order)
        .filter_by(project_id=project_id)
        .order_by(models.Finding.sort_order.desc())
        .first()
    )
    return (last[0] + 1) if last else 0


def from_template(db: Session, project_id: str, tpl: models.FindingTemplate) -> models.Finding:
    f = models.Finding(
        project_id=project_id,
        title=tpl.title,
        severity=tpl.severity,
        cwe=tpl.cwe,
        references=tpl.references or "[]",
        template_id=tpl.id,
        source="template",
        sort_order=next_sort_order(db, project_id),
        **{k: getattr(tpl, k) for k in TEXT_FIELDS},
    )
    if tpl.cvss_vector:
        apply_cvss(f, tpl.cvss_vector)
    db.add(f)
    db.flush()
    return f


def save_as_template(db: Session, f: models.Finding, language: str) -> models.FindingTemplate:
    tpl = models.FindingTemplate(
        title=f.title,
        severity=f.severity,
        cvss_vector=f.cvss_vector,
        cwe=f.cwe,
        references=f.references or "[]",
        tags=jdump(jload(f.cve_ids)),
        language=language,
        **{k: getattr(f, k) for k in TEXT_FIELDS},
    )
    db.add(tpl)
    db.flush()
    return tpl


def auto_link_note(db: Session, note: models.Note) -> None:
    """Link a note to the first project asset whose IP it mentions."""
    note.linked_node_id = None
    for ip in _IP_RE.findall(note.body or ""):
        node = db.query(models.Node).filter_by(project_id=note.project_id, ip_address=ip).first()
        if node:
            note.linked_node_id = node.id
            return


def promote_note(db: Session, note: models.Note) -> models.Finding:
    f = models.Finding(
        project_id=note.project_id,
        title=note.title,
        description_md=note.body,
        severity="medium",
        source="note",
        sort_order=next_sort_order(db, note.project_id),
    )
    db.add(f)
    db.flush()
    if note.linked_node_id:
        add_assets(db, f, [{"node_id": note.linked_node_id}])
    note.finding_id = f.id
    return f


def node_risk(db: Session, project_id: str) -> dict[int, str]:
    """Highest severity among open findings per asset."""
    rows = (
        db.query(models.FindingAsset.node_id, models.Finding.severity)
        .join(models.Finding)
        .filter(models.Finding.project_id == project_id, models.Finding.remediation_status == "open")
        .all()
    )
    out: dict[int, str] = {}
    for node_id, sev in rows:
        out[node_id] = max_severity([out.get(node_id), sev])
    return out


# ── Triage ────────────────────────────────────────────────────────────────────


_STOP = {
    "the",
    "and",
    "for",
    "not",
    "with",
    "remote",
    "server",
    "service",
    "detection",
    "version",
    "vulnerability",
    "multiple",
    "vulnerabilities",
    "uma",
    "com",
    "não",
    "para",
    "dos",
    "das",
    "em",
    "de",
}


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]{3,}", (text or "").lower()) if t not in _STOP}


def suggest_templates(
    db: Session, cand: models.FindingCandidate, limit: int = 3
) -> list[tuple[models.FindingTemplate, float]]:
    """Heuristic match: shared CVE (strong), CWE, shared keywords/tags and title similarity."""
    cves = set(jload(cand.cve_ids))
    title = (cand.title or "").lower()
    c_tokens = _tokens(title) | {c.lower() for c in cves}
    scored = []
    for tpl in db.query(models.FindingTemplate).all():
        s = 0.0
        tags = [str(t).lower() for t in jload(tpl.tags)]
        hay = " ".join([tpl.title or "", " ".join(tags), tpl.references or ""]).upper()
        if cves and any(c in hay for c in cves):
            s += 3
        if cand.cwe and tpl.cwe and cand.cwe.upper() == tpl.cwe.upper():
            s += 1.5
        s += 0.8 * len(c_tokens & (_tokens(tpl.title) | set(tags)))
        s += 3 * difflib.SequenceMatcher(None, title, (tpl.title or "").lower()).ratio()
        if s >= 1.5:
            scored.append((tpl, round(s, 2)))
    scored.sort(key=lambda x: -x[1])
    return scored[:limit]


def _hits_evidence(cand: models.FindingCandidate) -> str | None:
    blocks = []
    for h in cand.assets[:20]:
        if not h.evidence:
            continue
        where = h.node.ip_address or h.node.url or h.node.hostname or str(h.node_id)
        if h.port:
            where += f":{h.port.port_number}"
        if h.detail:
            where += f" — {h.detail}"
        body = h.evidence if h.evidence.lstrip().startswith(("```", "- ", "#")) else f"```\n{h.evidence}\n```"
        blocks.append(f"**{where}**\n\n{body}")
    return "\n\n".join(blocks) or None


def _move_hits(db: Session, cand: models.FindingCandidate, finding: models.Finding) -> None:
    add_assets(db, finding, [{"node_id": h.node_id, "port_id": h.port_id, "detail": h.detail} for h in cand.assets])
    ev = _hits_evidence(cand)
    if ev:
        db.add(
            models.Evidence(
                project_id=finding.project_id,
                finding_id=finding.id,
                title=f"Saída da ferramenta ({cand.source})",
                body_md=ev,
                sort_order=len(finding.evidences),
            )
        )


def accept_candidate(
    db: Session, cand: models.FindingCandidate, template: models.FindingTemplate | None = None
) -> models.Finding:
    if cand.status in ("accepted", "merged") and cand.finding_id:
        raise FindingError("Este candidato já foi aceito.")
    if template is not None:
        f = from_template(db, cand.project_id, template)
        if not f.description_md and cand.description:
            f.description_md = cand.description
        f.source = cand.source
    else:
        f = models.Finding(
            project_id=cand.project_id,
            title=cand.title,
            severity=cand.severity,
            cwe=cand.cwe,
            description_md=cand.description,
            recommendation_md=cand.solution,
            references=cand.references or "[]",
            source=cand.source,
            sort_order=next_sort_order(db, cand.project_id),
        )
        db.add(f)
        db.flush()
    f.cve_ids = jdump(sorted(set(jload(f.cve_ids)) | set(jload(cand.cve_ids))))
    f.fingerprint = cand.group_key
    if cand.cvss_vector:
        try:
            apply_cvss(f, cand.cvss_vector)
        except ValueError:
            pass
    elif cand.cvss_score is not None and template is None:
        f.cvss_score = cand.cvss_score
    _move_hits(db, cand, f)
    cand.status, cand.finding_id = "accepted", f.id
    db.flush()
    return f


def merge_candidate_into_finding(db: Session, cand: models.FindingCandidate, finding: models.Finding) -> None:
    if finding.project_id != cand.project_id:
        raise FindingError("O achado pertence a outro projeto.")
    _move_hits(db, cand, finding)
    finding.cve_ids = jdump(sorted(set(jload(finding.cve_ids)) | set(jload(cand.cve_ids))))
    cand.status, cand.finding_id = "merged", finding.id
    db.flush()


def merge_candidates(db: Session, keep: models.FindingCandidate, others: list[models.FindingCandidate]) -> int:
    moved = 0
    for o in others:
        if o.id == keep.id or o.project_id != keep.project_id:
            continue
        existing = {h.fingerprint for h in keep.assets}
        for h in list(o.assets):
            if h.fingerprint in existing:
                continue
            keep.assets.append(
                models.CandidateAsset(
                    node_id=h.node_id,
                    port_id=h.port_id,
                    detail=h.detail,
                    evidence=h.evidence,
                    fingerprint=h.fingerprint,
                    import_id=h.import_id,
                )
            )
            moved += 1
        keep.cve_ids = jdump(sorted(set(jload(keep.cve_ids)) | set(jload(o.cve_ids))))
        if SEVERITY_RANK[o.severity] > SEVERITY_RANK[keep.severity]:
            keep.severity = o.severity
        o.status = "merged"
    db.flush()
    return moved
