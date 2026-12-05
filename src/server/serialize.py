"""ORM → response dictionaries with derived fields."""

from sqlalchemy.orm import Session

from src.data import models
from src.domain.common import jload
from src.domain.enrichment.sources import epss_map, kev_set
from src.domain.findings import node_risk


def asset_label(node: models.Node) -> str:
    return node.ip_address or node.url or node.hostname or f"ativo #{node.id}"


def asset(node: models.Node, risk: dict[int, str], open_counts: dict[int, int], with_ports: bool = False) -> dict:
    return {
        "id": node.id,
        "kind": node.kind,
        "label": asset_label(node),
        "ip_address": node.ip_address,
        "hostname": node.hostname,
        "url": node.url,
        "os_info": node.os_info,
        "notes": node.notes,
        "tags": jload(node.tags),
        "in_scope": node.in_scope,
        "open_ports": sum(1 for p in node.ports if p.state == "open"),
        "risk": risk.get(node.id),
        "findings_open": open_counts.get(node.id, 0),
        "extraports": jload(node.extraports_json, None) if node.extraports_json else None,
        "host_scripts": jload(node.host_scripts, None) if node.host_scripts else None,
        "ports": sorted(node.ports, key=lambda p: (p.protocol, p.port_number)) if with_ports else None,
        "created_at": node.created_at,
    }


def open_finding_counts(db: Session, project_id: str) -> dict[int, int]:
    rows = (
        db.query(models.FindingAsset.node_id, models.FindingAsset.finding_id)
        .join(models.Finding)
        .filter(models.Finding.project_id == project_id, models.Finding.remediation_status == "open")
        .distinct()
        .all()
    )
    out: dict[int, int] = {}
    for node_id, _ in rows:
        out[node_id] = out.get(node_id, 0) + 1
    return out


def assets_list(db: Session, project_id: str, nodes: list[models.Node], with_ports=False) -> list[dict]:
    risk = node_risk(db, project_id)
    counts = open_finding_counts(db, project_id)
    return [asset(n, risk, counts, with_ports) for n in nodes]


def finding_asset(fa: models.FindingAsset) -> dict:
    return {
        "id": fa.id,
        "node_id": fa.node_id,
        "label": asset_label(fa.node),
        "hostname": fa.node.hostname,
        "port_id": fa.port_id,
        "port": f"{fa.port.port_number}/{fa.port.protocol}" if fa.port else None,
        "detail": fa.detail,
    }


LONG_FIELDS = ("retest_notes_md", "summary_md", "description_md", "impact_md", "recommendation_md")


def findings(db: Session, items: list[models.Finding], with_evidences: bool = False, brief: bool = False) -> list[dict]:
    """``brief`` drops the Markdown bodies (lists only need titles and status; the editor loads the detail)."""
    cves = {c for f in items for c in jload(f.cve_ids)}
    kev = kev_set(db, cves)
    epss = epss_map(db, cves)
    out = []
    for f in items:
        fc = jload(f.cve_ids)
        out.append(
            {
                "id": f.id,
                "project_id": f.project_id,
                "title": f.title,
                "severity": f.severity,
                "severity_override_reason": f.severity_override_reason,
                "cvss_version": f.cvss_version,
                "cvss_vector": f.cvss_vector,
                "cvss_score": f.cvss_score,
                "workflow_status": f.workflow_status,
                "remediation_status": f.remediation_status,
                "retest_date": f.retest_date,
                "retest_notes_md": f.retest_notes_md,
                "summary_md": f.summary_md,
                "description_md": f.description_md,
                "impact_md": f.impact_md,
                "recommendation_md": f.recommendation_md,
                "references": jload(f.references),
                "cve_ids": fc,
                "cwe": f.cwe,
                "source": f.source,
                "template_id": f.template_id,
                "sort_order": f.sort_order,
                "kev": bool(kev & set(fc)),
                "epss": max((epss[c] for c in fc if c in epss), default=None),
                "assets": [finding_asset(a) for a in f.assets],
                "evidence_count": len(f.evidences),
                "evidences": list(f.evidences) if with_evidences else None,
                "created_at": f.created_at,
                "updated_at": f.updated_at,
            }
        )
        if brief:
            out[-1].update(dict.fromkeys(LONG_FIELDS))
    return out


def note(n: models.Note) -> dict:
    return {
        "id": n.id,
        "project_id": n.project_id,
        "title": n.title,
        "body": n.body,
        "tags": jload(n.tags),
        "status": n.status,
        "linked_node_id": n.linked_node_id,
        "finding_id": n.finding_id,
        "created_at": n.created_at,
        "updated_at": n.updated_at,
    }


def candidates(db: Session, items: list[models.FindingCandidate], with_assets: bool = False) -> list[dict]:
    cves = {c for x in items for c in jload(x.cve_ids)}
    kev = kev_set(db, cves)
    epss = epss_map(db, cves)
    by_cve: dict[str, list[str]] = {}
    for x in items:
        if x.status == "pending":
            for c in jload(x.cve_ids):
                by_cve.setdefault(c, []).append(x.id)
    out = []
    for x in items:
        cc = jload(x.cve_ids)
        same = sorted({o for c in cc for o in by_cve.get(c, []) if o != x.id}) if x.status == "pending" else []
        out.append(
            {
                "id": x.id,
                "source": x.source,
                "rule_id": x.rule_id,
                "title": x.title,
                "severity": x.severity,
                "cvss_vector": x.cvss_vector,
                "cvss_score": x.cvss_score,
                "cve_ids": cc,
                "cwe": x.cwe,
                "description": x.description,
                "solution": x.solution,
                "references": jload(x.references),
                "status": x.status,
                "finding_id": x.finding_id,
                "kev": bool(kev & set(cc)),
                "epss": max((epss[c] for c in cc if c in epss), default=None),
                "asset_count": len(x.assets),
                "assets": [
                    {
                        "id": a.id,
                        "node_id": a.node_id,
                        "label": asset_label(a.node),
                        "port": f"{a.port.port_number}/{a.port.protocol}" if a.port else None,
                        "detail": a.detail,
                        "evidence": a.evidence,
                    }
                    for a in x.assets
                ]
                if with_assets
                else None,
                "same_cve_as": same,
                "created_at": x.created_at,
            }
        )
    return out
