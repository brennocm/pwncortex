"""NVD (by CPE), CISA KEV and EPSS enrichment with local caches.

All network access is skipped in offline mode. NVD is queried with
``virtualMatchString`` built from the service CPE (application CPEs with a
version only) and rate limited per NVD's published limits.
"""

import datetime
import json
import logging
import time

import httpx
from sqlalchemy.orm import Session

from src.data import models
from src.domain import settings
from src.domain.common import SEVERITY_RANK, jdump, jload, normalize_severity, severity_from_score
from src.domain.jobs import JobContext, JobError

_log = logging.getLogger("pwncortex.enrichment")

NVD_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
EPSS_URL = "https://api.first.org/data/v1/epss"
CACHE_TTL = datetime.timedelta(days=7)
USER_AGENT = "PwnCortex (self-hosted pentest reporting)"


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC).replace(tzinfo=None)


# ── CPE helpers ───────────────────────────────────────────────────────────────


def cpe_match_strings(port: models.Port) -> list[str]:
    """CPE 2.3 match strings for an application CPE that carries a version."""
    out = []
    for raw in (port.cpe or "").split(","):
        raw = raw.strip()
        if raw.startswith("cpe:/"):
            parts = raw[5:].split(":")
        elif raw.startswith("cpe:2.3:"):
            parts = raw[8:].split(":")
        else:
            continue
        if len(parts) < 3 or parts[0] != "a":
            continue  # OS/hardware CPEs match thousands of CVEs; skip
        part, vendor, product = parts[0], parts[1], parts[2]
        version = parts[3] if len(parts) > 3 and parts[3] not in ("", "*", "-") else None
        if not version and port.version:
            version = port.version.split()[0]
        if not version:
            continue
        out.append(f"cpe:2.3:{part}:{vendor}:{product}:{version}")
    return out


# ── NVD ───────────────────────────────────────────────────────────────────────


def _parse_nvd_cve(item: dict) -> dict:
    cve = item.get("cve", {})
    desc = next((d.get("value") for d in cve.get("descriptions", []) if d.get("lang") == "en"), "")
    metrics = cve.get("metrics", {})
    vector, score = None, None
    for key in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30"):
        if metrics.get(key):
            m = next((x for x in metrics[key] if x.get("type") == "Primary"), metrics[key][0])
            vector = m.get("cvssData", {}).get("vectorString")
            score = m.get("cvssData", {}).get("baseScore")
            break
    if score is None and metrics.get("cvssMetricV2"):
        score = metrics["cvssMetricV2"][0].get("cvssData", {}).get("baseScore")
    cwe = None
    for w in cve.get("weaknesses", []):
        for d in w.get("description", []):
            if d.get("value", "").startswith("CWE-"):
                cwe = d["value"]
                break
    refs = [r.get("url") for r in cve.get("references", []) if r.get("url")][:10]
    return {
        "id": cve.get("id"),
        "description": desc,
        "cvss_vector": vector,
        "cvss_score": score,
        "cwe": cwe,
        "references": refs,
    }


class NvdClient:
    def __init__(self, api_key: str | None, sleep=time.sleep, client: httpx.Client | None = None):
        self.api_key = api_key
        self.interval = 0.7 if api_key else 6.5  # 50 req/30 s with key, 5 req/30 s without
        self._sleep = sleep
        self._last = 0.0
        self._client = client or httpx.Client(timeout=30, headers={"User-Agent": USER_AGENT})

    def _get(self, params: dict) -> dict:
        wait = self._last + self.interval - time.monotonic()
        if wait > 0:
            self._sleep(wait)
        headers = {"apiKey": self.api_key} if self.api_key else {}
        for attempt in range(4):
            self._last = time.monotonic()
            r = self._client.get(NVD_URL, params=params, headers=headers)
            if r.status_code in (403, 429, 503):
                self._sleep(min(30, 6 * (attempt + 1)))
                continue
            if r.status_code == 404:
                return {"vulnerabilities": []}
            r.raise_for_status()
            return r.json()
        raise JobError("O NVD recusou as requisições (limite de taxa). Configure uma chave NVD ou tente mais tarde.")

    def cves_for_cpe(self, match: str) -> list[dict]:
        data = self._get({"virtualMatchString": match, "resultsPerPage": 2000})
        return [_parse_nvd_cve(v) for v in data.get("vulnerabilities", [])]


def run_nvd_enrichment(ctx: JobContext, project_id: str, client: NvdClient | None = None) -> dict:
    db = ctx.db
    if settings.offline(db):
        raise JobError("Modo offline ativo: o enriquecimento pelo NVD está desabilitado.")
    client = client or NvdClient(settings.get(db, "nvd_api_key"))
    min_sev = normalize_severity(settings.get(db, "nvd_min_severity") or "medium", "medium")
    ports = (
        db.query(models.Port)
        .join(models.Node)
        .filter(models.Node.project_id == project_id, models.Port.state == "open", models.Port.cpe.isnot(None))
        .all()
    )
    targets: dict[str, list[models.Port]] = {}
    for p in ports:
        for m in cpe_match_strings(p):
            targets.setdefault(m, []).append(p)
    counts = {"cpes": len(targets), "queried": 0, "cached": 0, "candidates_created": 0, "hits_added": 0}
    if not targets:
        return counts
    for i, (match, match_ports) in enumerate(sorted(targets.items())):
        ctx.progress(5 + int(90 * i / len(targets)), f"NVD: {match}")
        cached = db.get(models.CpeQueryCache, match)
        if cached and _now() - cached.fetched_at < CACHE_TTL:
            cve_ids = jload(cached.cve_ids)
            counts["cached"] += 1
        else:
            try:
                cves = client.cves_for_cpe(match)
            except httpx.HTTPError as exc:
                _log.warning("NVD query failed for %s: %s", match, exc)
                continue
            counts["queried"] += 1
            cve_ids = []
            for c in cves:
                if not c["id"]:
                    continue
                cve_ids.append(c["id"])
                row = db.get(models.CveCache, c["id"])
                if row:
                    row.data, row.fetched_at = jdump(c), _now()
                else:
                    db.add(models.CveCache(cve_id=c["id"], data=jdump(c)))
            if cached:
                cached.cve_ids, cached.fetched_at = jdump(cve_ids), _now()
            else:
                db.add(models.CpeQueryCache(cpe=match, cve_ids=jdump(cve_ids)))
            db.flush()
        for cve_id in cve_ids:
            row = db.get(models.CveCache, cve_id)
            if not row:
                continue
            c = json.loads(row.data)
            sev = severity_from_score(c.get("cvss_score"))
            if SEVERITY_RANK[sev] < SEVERITY_RANK[min_sev]:
                continue
            group_key = f"nvd:{cve_id}"
            cand = db.query(models.FindingCandidate).filter_by(project_id=project_id, group_key=group_key).first()
            if cand and cand.status == "discarded":
                continue
            if cand is None:
                vector = c.get("cvss_vector")
                cand = models.FindingCandidate(
                    project_id=project_id,
                    source="nvd",
                    rule_id=cve_id,
                    group_key=group_key,
                    title=f"{cve_id} — {match.split(':')[4]} {match.split(':')[5]}",
                    severity=sev,
                    cvss_vector=vector if vector and vector.startswith("CVSS:") else None,
                    cvss_score=c.get("cvss_score"),
                    cve_ids=jdump([cve_id]),
                    cwe=c.get("cwe"),
                    description=(c.get("description") or "")
                    + "\n\nCorrelação por versão do serviço (CPE): confirme a exploração antes de reportar.",
                    references=jdump([f"https://nvd.nist.gov/vuln/detail/{cve_id}", *c.get("references", [])]),
                )
                db.add(cand)
                db.flush()
                counts["candidates_created"] += 1
            if cand.status in ("accepted", "merged"):
                continue
            for p in match_ports:
                fp = f"{p.node_id}|{p.port_number}|{p.protocol}|"
                if not db.query(models.CandidateAsset).filter_by(candidate_id=cand.id, fingerprint=fp).first():
                    db.add(
                        models.CandidateAsset(
                            candidate_id=cand.id,
                            node_id=p.node_id,
                            port_id=p.id,
                            fingerprint=fp,
                            evidence=f"Serviço: {p.product or ''} {p.version or ''} ({match})",
                        )
                    )
                    counts["hits_added"] += 1
        db.commit()
    return counts


# ── CISA KEV ──────────────────────────────────────────────────────────────────


def load_kev(db: Session, data: dict) -> int:
    vulns = data.get("vulnerabilities") if isinstance(data, dict) else None
    if not isinstance(vulns, list):
        raise ValueError("Arquivo KEV inválido: campo 'vulnerabilities' ausente.")
    db.query(models.KevEntry).delete()
    n = 0
    for v in vulns:
        cve = (v.get("cveID") or "").upper()
        if cve.startswith("CVE-"):
            db.add(models.KevEntry(cve_id=cve, name=v.get("vulnerabilityName"), date_added=v.get("dateAdded")))
            n += 1
    settings.set(db, "kev_updated_at", _now().isoformat(timespec="seconds"))
    db.commit()
    return n


def run_kev_update(ctx: JobContext) -> dict:
    if settings.offline(ctx.db):
        raise JobError("Modo offline ativo: importe o catálogo KEV por arquivo.")
    try:
        r = httpx.get(KEV_URL, timeout=60, headers={"User-Agent": USER_AGENT}, follow_redirects=True)
        r.raise_for_status()
        data = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise JobError(f"Não foi possível baixar o catálogo KEV: {type(exc).__name__}") from exc
    return {"entries": load_kev(ctx.db, data)}


def kev_set(db: Session, cve_ids: set[str]) -> set[str]:
    if not cve_ids:
        return set()
    rows = db.query(models.KevEntry.cve_id).filter(models.KevEntry.cve_id.in_(list(cve_ids))).all()
    return {r[0] for r in rows}


# ── EPSS ──────────────────────────────────────────────────────────────────────


def run_epss_update(ctx: JobContext, project_id: str) -> dict:
    db = ctx.db
    if settings.offline(db):
        raise JobError("Modo offline ativo: EPSS indisponível.")
    cves: set[str] = set()
    for (raw,) in db.query(models.FindingCandidate.cve_ids).filter_by(project_id=project_id):
        cves.update(jload(raw))
    for (raw,) in db.query(models.Finding.cve_ids).filter_by(project_id=project_id):
        cves.update(jload(raw))
    cves = {c for c in cves if c.startswith("CVE-")}
    updated = 0
    ids = sorted(cves)
    for i in range(0, len(ids), 100):
        batch = ids[i : i + 100]
        ctx.progress(int(100 * i / max(len(ids), 1)), "Consultando EPSS")
        try:
            r = httpx.get(EPSS_URL, params={"cve": ",".join(batch)}, timeout=30, headers={"User-Agent": USER_AGENT})
            r.raise_for_status()
            rows = r.json().get("data", [])
        except (httpx.HTTPError, ValueError) as exc:
            raise JobError(f"Falha ao consultar o EPSS: {type(exc).__name__}") from exc
        for row in rows:
            cve = row.get("cve")
            try:
                score = float(row.get("epss"))
            except (TypeError, ValueError):
                continue
            cache = db.get(models.CveCache, cve)
            if cache:
                cache.epss = score
            else:
                db.add(models.CveCache(cve_id=cve, data=jdump({"id": cve}), epss=score))
            updated += 1
        db.commit()
    return {"cves": len(ids), "updated": updated}


def epss_map(db: Session, cve_ids: set[str]) -> dict[str, float]:
    if not cve_ids:
        return {}
    rows = (
        db.query(models.CveCache.cve_id, models.CveCache.epss)
        .filter(models.CveCache.cve_id.in_(list(cve_ids)), models.CveCache.epss.isnot(None))
        .all()
    )
    return dict(rows)
