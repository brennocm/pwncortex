"""Turns an ImportResult into assets, services and triage candidates.

Idempotent: assets match by IP (then URL, then hostname), services by
(asset, port, protocol), candidates by ``<importer>:<rule_id>`` and their
hits by a per-asset fingerprint. Discarded candidates never come back;
hits for candidates already accepted are added to the linked finding.
"""

import io
import json

from sqlalchemy.orm import Session

from src.data import models
from src.domain import settings
from src.domain.common import SEVERITY_RANK, jdump, jload, normalize_severity
from src.domain.cvss_utils import try_score
from src.domain.importers.base import AssetIn, ImportFormatError, ImportResult
from src.domain.importers.nmap import NmapImporter
from src.domain.importers.scanners import (
    BurpImporter,
    CsvImporter,
    MasscanJsonImporter,
    NessusImporter,
    NucleiImporter,
    OpenVasImporter,
    PwncortexJsonImporter,
)
from src.domain.jobs import JobContext, JobError
from src.domain.storage import safe_remove

IMPORTERS = [
    NmapImporter(),
    NessusImporter(min_severity="info"),
    BurpImporter(),
    OpenVasImporter(min_severity="info"),
    NucleiImporter(),
    MasscanJsonImporter(),
    PwncortexJsonImporter(),
    CsvImporter(),
]
BY_NAME = {i.name: i for i in IMPORTERS}
NOTE_EXTENSIONS = (".txt", ".md", ".log")


def detect(filename: str, head: bytes):
    for imp in IMPORTERS:
        if imp.detect(filename, head):
            return imp
    return None


def _find_asset(db: Session, project_id: str, a: AssetIn) -> models.Node | None:
    q = db.query(models.Node).filter(models.Node.project_id == project_id)
    if a.ip:
        n = q.filter(models.Node.ip_address == a.ip).first()
        if n:
            return n
    if a.url:
        n = q.filter(models.Node.url == a.url).first()
        if n:
            return n
    if a.hostname:
        return q.filter(models.Node.hostname == a.hostname, models.Node.ip_address.is_(None)).first() or (
            q.filter(models.Node.hostname == a.hostname).first() if not a.ip else None
        )
    return None


def apply_result(db: Session, project_id: str, imp: models.Import, result: ImportResult) -> dict:
    def share(row) -> None:
        # A row seen by two imports belongs to neither: undoing one must not remove the other's data.
        if row.import_id and row.import_id != imp.id:
            row.import_id = None

    counts = dict.fromkeys(
        [
            "assets_created",
            "assets_updated",
            "services_created",
            "services_updated",
            "candidates_created",
            "candidate_hits_added",
            "finding_assets_added",
            "skipped_discarded",
            "skipped_below_threshold",
        ],
        0,
    )
    nodes: dict[str, models.Node] = {}
    touched: set[int] = set()

    for a in result.assets:
        node = _find_asset(db, project_id, a)
        if node is None:
            node = models.Node(
                project_id=project_id,
                kind=a.kind,
                ip_address=a.ip,
                hostname=a.hostname,
                url=a.url,
                os_info=a.os,
                import_id=imp.id,
            )
            db.add(node)
            db.flush()
            counts["assets_created"] += 1
        else:
            share(node)
            changed = False
            for attr, val in (("hostname", a.hostname), ("os_info", a.os), ("url", a.url), ("ip_address", a.ip)):
                if val and getattr(node, attr) != val:
                    setattr(node, attr, val)
                    changed = True
            counts["assets_updated"] += int(changed)
        if a.extraports is not None:
            node.extraports_json = jdump(a.extraports)
        if a.host_scripts is not None:
            node.host_scripts = jdump(a.host_scripts)
        nodes[a.key] = node
        touched.add(node.id)

    # one query for every existing service of the touched assets instead of one per service
    ports: dict[tuple, models.Port] = {}
    for p in db.query(models.Port).filter(models.Port.node_id.in_(touched)) if touched else []:
        ports[(p.node_id, p.port_number, p.protocol)] = p

    def port_for(node: models.Node, number: int | None, proto: str) -> models.Port | None:
        if not number:
            return None
        return ports.get((node.id, number, proto))

    for s in result.services:
        node = nodes.get(s.asset_key)
        if node is None:
            continue
        p = port_for(node, s.port, s.protocol)
        fields = {
            "state": s.state,
            "reason": s.reason,
            "service": s.service,
            "product": s.product,
            "version": s.version,
            "extrainfo": s.extrainfo,
            "cpe": s.cpe,
            "scripts": jdump(s.scripts) if s.scripts else None,
        }
        if p is None:
            p = models.Port(
                node_id=node.id,
                port_number=s.port,
                protocol=s.protocol,
                import_id=imp.id,
                **{k: v for k, v in fields.items() if v is not None},
            )
            db.add(p)
            db.flush()
            ports[(node.id, s.port, s.protocol)] = p
            counts["services_created"] += 1
        else:
            share(p)
            changed = False
            for k, v in fields.items():
                if v is not None and getattr(p, k) != v:
                    setattr(p, k, v)
                    changed = True
            counts["services_updated"] += int(changed)

    hits: dict[str, dict[str, models.CandidateAsset]] = {}
    min_sev = normalize_severity(settings.get(db, "import_min_severity") or "low", "low")
    for c in result.candidates:
        sev = normalize_severity(c.severity)
        if SEVERITY_RANK[sev] < SEVERITY_RANK[min_sev]:
            counts["skipped_below_threshold"] += 1
            continue
        group_key = f"{imp.importer}:{c.rule_id}"[:500]
        cand = db.query(models.FindingCandidate).filter_by(project_id=project_id, group_key=group_key).first()
        if cand and cand.status == "discarded":
            counts["skipped_discarded"] += 1
            continue
        if cand is None:
            scored = try_score(c.cvss_vector)
            cand = models.FindingCandidate(
                project_id=project_id,
                import_id=imp.id,
                source=imp.importer,
                rule_id=c.rule_id[:500],
                group_key=group_key,
                title=c.title[:500],
                severity=scored.severity if scored and not c.severity else sev,
                cvss_vector=scored.vector if scored else None,
                cvss_score=scored.score if scored else c.cvss_score,
                cve_ids=jdump(c.cve_ids),
                cwe=c.cwe,
                description=c.description,
                solution=c.solution,
                references=jdump(c.references),
            )
            db.add(cand)
            db.flush()
            counts["candidates_created"] += 1
        else:
            share(cand)

        for h in c.hits:
            node = nodes.get(h.asset_key)
            if node is None:
                continue
            port = port_for(node, h.port, h.protocol)
            if cand.status in ("accepted", "merged") and cand.finding_id:
                exists = (
                    db.query(models.FindingAsset)
                    .filter_by(
                        finding_id=cand.finding_id,
                        node_id=node.id,
                        port_id=port.id if port else None,
                        detail=h.detail or "",
                    )
                    .first()
                )
                if exists:
                    share(exists)
                else:
                    db.add(
                        models.FindingAsset(
                            finding_id=cand.finding_id,
                            node_id=node.id,
                            port_id=port.id if port else None,
                            detail=h.detail or "",
                            import_id=imp.id,
                        )
                    )
                    counts["finding_assets_added"] += 1
                continue
            fp = f"{node.id}|{h.port or ''}|{h.protocol}|{h.detail or ''}"[:1000]
            if cand.id not in hits:
                hits[cand.id] = {a.fingerprint: a for a in cand.assets}
            exists = hits[cand.id].get(fp)
            if exists:
                share(exists)
                if h.evidence:
                    exists.evidence = h.evidence
                continue
            hit = models.CandidateAsset(
                candidate_id=cand.id,
                node_id=node.id,
                port_id=port.id if port else None,
                detail=h.detail or "",
                evidence=h.evidence,
                fingerprint=fp,
                import_id=imp.id,
            )
            db.add(hit)
            hits[cand.id][fp] = hit
            counts["candidate_hits_added"] += 1
        db.flush()

    if touched:
        db.query(models.NodeExplanation).filter(models.NodeExplanation.node_id.in_(touched)).update(
            {"invalidated": True}, synchronize_session=False
        )
    return counts


def run_import(ctx: JobContext, import_id: str, forced_importer: str | None = None) -> dict:
    db = ctx.db
    imp = db.get(models.Import, import_id)
    if imp is None:
        raise JobError("Import não encontrado.")
    imp.status = "running"
    db.commit()
    try:
        ctx.progress(5, "Lendo arquivo")
        with open(imp.storage_path, "rb") as fh:
            data = fh.read()
        importer = BY_NAME.get(forced_importer or imp.importer)
        if importer is None:
            raise JobError("Formato não reconhecido.")
        ctx.progress(15, f"Interpretando {importer.label}")
        try:
            result = importer.parse(io.BytesIO(data))
        except ImportFormatError as exc:
            raise JobError(str(exc)) from exc
        ctx.progress(55, f"Gravando {len(result.assets)} ativo(s) e {len(result.candidates)} candidato(s)")
        counts = apply_result(db, imp.project_id, imp, result)
        imp.counts = jdump(counts)
        imp.warnings = jdump(result.warnings)
        imp.status = "done"
        db.commit()
    except Exception:
        db.rollback()
        imp = db.get(models.Import, import_id)
        imp.status = "failed"
        db.commit()
        raise
    return {"import_id": import_id, "counts": counts, "warnings": result.warnings}


def undo_import(db: Session, imp: models.Import) -> dict:
    removed = {
        "candidates": db.query(models.FindingCandidate).filter_by(import_id=imp.id).delete(synchronize_session=False),
        "candidate_hits": db.query(models.CandidateAsset).filter_by(import_id=imp.id).delete(synchronize_session=False),
        "finding_assets": db.query(models.FindingAsset).filter_by(import_id=imp.id).delete(synchronize_session=False),
        "services": db.query(models.Port).filter_by(import_id=imp.id).delete(synchronize_session=False),
        "assets": db.query(models.Node).filter_by(import_id=imp.id).delete(synchronize_session=False),
    }
    imp.status = "undone"
    imp.counts = json.dumps({**jload(imp.counts, {}), "removed": removed})
    path, imp.storage_path = imp.storage_path, None
    db.commit()
    # a forced re-import of the same file shares its content-addressed path
    if path and not db.query(models.Import).filter_by(storage_path=path).first():
        safe_remove(path)
    return removed
