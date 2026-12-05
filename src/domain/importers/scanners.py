"""Importers for Nessus, Nuclei, Burp Suite, OpenVAS/Greenbone, masscan JSON,
generic CSV and the simple PwnCortex JSON host list."""

import base64
import csv
import io
import ipaddress
import json
import re
from typing import BinaryIO
from urllib.parse import urlsplit

from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException

from src.domain.common import normalize_severity, severity_from_score
from src.domain.importers.base import (
    AssetIn,
    CandidateHit,
    CandidateIn,
    ImportFormatError,
    ImportResult,
    ServiceIn,
    head_text,
    text,
)

_CVE = re.compile(r"CVE-\d{4}-\d{4,}", re.IGNORECASE)
_CWE = re.compile(r"CWE-(\d+)", re.IGNORECASE)
_URL = re.compile(r"https?://[^\s<>\"')]+")


def _parse_xml(stream: BinaryIO):
    try:
        return ET.parse(stream, forbid_dtd=False, forbid_entities=True, forbid_external=True).getroot()
    except DefusedXmlException as exc:
        raise ImportFormatError("XML recusado: contém entidades/DTD não permitidos (proteção contra XXE).") from exc
    except ET.ParseError as exc:
        raise ImportFormatError(f"XML inválido: {exc}") from exc


def _is_ip(value: str | None) -> bool:
    if not value:
        return False
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def _asset_for_host(host: str, assets: dict[str, AssetIn], url: str | None = None) -> str:
    """Register an asset for an IP or hostname and return its key."""
    host = (host or "").strip().strip("[]")
    if not host:
        host = url or "desconhecido"
    if host not in assets:
        assets[host] = AssetIn(key=host, ip=host if _is_ip(host) else None, hostname=None if _is_ip(host) else host)
    return host


def _cwe(value: str | None) -> str | None:
    if not value:
        return None
    m = _CWE.search(str(value))
    if m:
        return f"CWE-{m.group(1)}"
    return f"CWE-{value}" if str(value).isdigit() else None


# ── Nessus ────────────────────────────────────────────────────────────────────


class NessusImporter:
    name = "nessus"
    label = "Nessus (.nessus)"
    extensions = (".nessus", ".xml")

    def __init__(self, min_severity: str = "low"):
        self.min_severity = min_severity

    def detect(self, filename: str, head: bytes) -> bool:
        h = head_text(head)
        return "<nessusclientdata_v2" in h

    def parse(self, stream: BinaryIO) -> ImportResult:
        root = _parse_xml(stream)
        if root.tag != "NessusClientData_v2":
            raise ImportFormatError("Não é um arquivo .nessus v2.")
        res = ImportResult()
        assets: dict[str, AssetIn] = {}
        cands: dict[str, CandidateIn] = {}
        order = ["info", "low", "medium", "high", "critical"]
        min_rank = order.index(self.min_severity) if self.min_severity in order else 1
        for rh in root.iter("ReportHost"):
            props = {t.get("name"): (t.text or "").strip() for t in rh.findall("HostProperties/tag")}
            ip = props.get("host-ip") or rh.get("name")
            key = ip
            assets[key] = AssetIn(
                key=key,
                ip=ip if _is_ip(ip) else None,
                hostname=props.get("host-fqdn")
                or props.get("netbios-name")
                or (None if _is_ip(rh.get("name")) else rh.get("name")),
                os=props.get("operating-system"),
            )
            for it in rh.findall("ReportItem"):
                port = int(it.get("port") or 0)
                proto = it.get("protocol") or "tcp"
                if port > 0:
                    res.services.append(
                        ServiceIn(
                            asset_key=key,
                            port=port,
                            protocol=proto,
                            service=(it.get("svc_name") or "").rstrip("?") or None,
                        )
                    )
                sev = normalize_severity(it.get("severity"))
                if order.index(sev) < min_rank:
                    continue
                pid = it.get("pluginID")
                c = cands.get(pid)
                if not c:
                    vector = text(it, "cvss3_vector")
                    if vector and not vector.startswith("CVSS:"):
                        vector = "CVSS:3.0/" + vector
                    score = text(it, "cvss3_base_score") or text(it, "cvss_base_score")
                    refs = [r for r in (text(it, "see_also") or "").split() if r.startswith("http")]
                    c = cands[pid] = CandidateIn(
                        rule_id=pid,
                        title=it.get("pluginName") or f"Nessus plugin {pid}",
                        severity=sev,
                        cvss_vector=vector,
                        cvss_score=float(score) if score else None,
                        cve_ids=sorted({(e.text or "").strip().upper() for e in it.findall("cve") if e.text}),
                        cwe=_cwe(text(it, "cwe")),
                        description="\n\n".join(x for x in [text(it, "synopsis"), text(it, "description")] if x),
                        solution=text(it, "solution"),
                        references=refs[:15],
                    )
                c.hits.append(
                    CandidateHit(
                        asset_key=key,
                        port=port or None,
                        protocol=proto,
                        evidence=(text(it, "plugin_output") or "")[:4000] or None,
                    )
                )
        res.assets = list(assets.values())
        res.candidates = list(cands.values())
        return res


# ── Nuclei JSONL ──────────────────────────────────────────────────────────────


class NucleiImporter:
    name = "nuclei"
    label = "Nuclei (JSONL)"
    extensions = (".jsonl", ".json")

    def detect(self, filename: str, head: bytes) -> bool:
        h = head_text(head)
        return '"template-id"' in h and ('"matched-at"' in h or '"host"' in h)

    def parse(self, stream: BinaryIO) -> ImportResult:
        raw = stream.read().decode("utf-8", errors="replace").strip()
        items: list[dict] = []
        if raw.startswith("["):
            try:
                items = json.loads(raw)
            except ValueError as exc:
                raise ImportFormatError(f"JSON inválido: {exc}") from exc
        else:
            for n, line in enumerate(raw.splitlines(), 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    items.append(json.loads(line))
                except ValueError as exc:
                    raise ImportFormatError(f"Linha {n} não é JSON válido: {exc}") from exc
        res = ImportResult()
        assets: dict[str, AssetIn] = {}
        cands: dict[str, CandidateIn] = {}
        for it in items:
            if not isinstance(it, dict) or "template-id" not in it:
                continue
            info = it.get("info") or {}
            cls = info.get("classification") or {}
            matched = it.get("matched-at") or it.get("host") or ""
            host_url = it.get("host") or matched
            parts = urlsplit(host_url if "://" in host_url else f"//{host_url}")
            hostname = parts.hostname or host_url
            ip = it.get("ip")
            key = ip or hostname
            if key not in assets:
                is_web = "://" in host_url
                assets[key] = AssetIn(
                    key=key,
                    ip=ip if _is_ip(ip) else (hostname if _is_ip(hostname) else None),
                    hostname=None if _is_ip(hostname) else hostname,
                    url=f"{parts.scheme}://{parts.netloc}" if is_web else None,
                    kind="web" if is_web and not ip else "host",
                )
            port = it.get("port") or parts.port
            try:
                port = int(port) if port else None
            except ValueError:
                port = None
            if port:
                res.services.append(ServiceIn(asset_key=key, port=port, protocol="tcp", service=parts.scheme or None))
            tid = it["template-id"]
            c = cands.get(tid)
            if not c:
                cves = cls.get("cve-id") or []
                cwes = cls.get("cwe-id") or []
                refs = info.get("reference") or []
                if isinstance(refs, str):
                    refs = [refs]
                if isinstance(cves, str):
                    cves = [cves]
                if isinstance(cwes, str):
                    cwes = [cwes]
                score = cls.get("cvss-score")
                c = cands[tid] = CandidateIn(
                    rule_id=tid,
                    title=info.get("name") or tid,
                    severity=normalize_severity(info.get("severity")),
                    cvss_vector=cls.get("cvss-metrics") or None,
                    cvss_score=float(score) if score not in (None, "") else None,
                    cve_ids=sorted({str(x).upper() for x in cves if x}),
                    cwe=_cwe(cwes[0]) if cwes else None,
                    description=info.get("description"),
                    solution=info.get("remediation"),
                    references=[r for r in refs if isinstance(r, str) and r.startswith("http")][:15],
                )
            ev = it.get("extracted-results") or it.get("matcher-name") or it.get("curl-command")
            c.hits.append(
                CandidateHit(
                    asset_key=key,
                    port=port,
                    detail=matched[:500],
                    evidence=json.dumps(ev, ensure_ascii=False)[:4000] if ev else None,
                )
            )
        if not cands and not assets:
            raise ImportFormatError("Nenhum resultado do Nuclei encontrado no arquivo.")
        res.assets = list(assets.values())
        res.candidates = list(cands.values())
        return res


# ── Burp Suite issues XML ─────────────────────────────────────────────────────


def _strip_html(value: str | None) -> str | None:
    if not value:
        return value
    value = re.sub(r"<\s*br\s*/?>|</p>|</li>", "\n", value, flags=re.IGNORECASE)
    value = re.sub(r"<li>", "- ", value, flags=re.IGNORECASE)
    value = re.sub(r"<[^>]+>", "", value)
    return re.sub(r"\n{3,}", "\n\n", value).strip()


class BurpImporter:
    name = "burp"
    label = "Burp Suite (XML de issues)"
    extensions = (".xml",)

    def detect(self, filename: str, head: bytes) -> bool:
        h = head_text(head)
        return "<issues" in h and "burpversion" in h

    def parse(self, stream: BinaryIO) -> ImportResult:
        root = _parse_xml(stream)
        if root.tag != "issues":
            raise ImportFormatError("Não é um export XML de issues do Burp Suite.")
        res = ImportResult()
        assets: dict[str, AssetIn] = {}
        cands: dict[str, CandidateIn] = {}
        for issue in root.findall("issue"):
            host_el = issue.find("host")
            base = (host_el.text or "").strip() if host_el is not None else ""
            ip = host_el.get("ip") if host_el is not None else None
            parts = urlsplit(base)
            key = parts.hostname or ip or base
            if key not in assets:
                assets[key] = AssetIn(
                    key=key,
                    ip=ip if _is_ip(ip) else None,
                    hostname=parts.hostname if not _is_ip(parts.hostname) else None,
                    url=f"{parts.scheme}://{parts.netloc}" if parts.scheme else None,
                    kind="web",
                )
            port = parts.port or (443 if parts.scheme == "https" else 80 if parts.scheme == "http" else None)
            if port:
                res.services.append(ServiceIn(asset_key=key, port=port, service=parts.scheme or None))
            itype = text(issue, "type") or text(issue, "name")
            sev = normalize_severity(text(issue, "severity"))
            if (text(issue, "confidence") or "").lower() == "false positive":
                continue
            c = cands.get(itype)
            if not c:
                refs_html = (text(issue, "references") or "") + (text(issue, "vulnerabilityClassifications") or "")
                cwe = _CWE.search(text(issue, "vulnerabilityClassifications") or "")
                c = cands[itype] = CandidateIn(
                    rule_id=itype,
                    title=text(issue, "name") or itype,
                    severity=sev,
                    cwe=f"CWE-{cwe.group(1)}" if cwe else None,
                    description=_strip_html(text(issue, "issueBackground")),
                    solution=_strip_html(text(issue, "remediationBackground")),
                    references=sorted(set(_URL.findall(refs_html)))[:15],
                )
            path = text(issue, "path") or ""
            detail = _strip_html(text(issue, "issueDetail"))
            req = issue.find("requestresponse/request")
            ev = None
            if req is not None and req.text:
                try:
                    ev = (
                        base64.b64decode(req.text).decode("utf-8", "replace")
                        if req.get("base64") == "true"
                        else req.text
                    )[:3000]
                except ValueError:
                    ev = None
            evidence = "\n\n".join(x for x in [detail, f"```http\n{ev}\n```" if ev else None] if x) or None
            c.hits.append(CandidateHit(asset_key=key, port=port, detail=f"{base}{path}"[:500], evidence=evidence))
        res.assets = list(assets.values())
        res.candidates = list(cands.values())
        return res


# ── OpenVAS / Greenbone ───────────────────────────────────────────────────────


class OpenVasImporter:
    name = "openvas"
    label = "OpenVAS / Greenbone (XML)"
    extensions = (".xml",)

    def __init__(self, min_severity: str = "low"):
        self.min_severity = min_severity

    def detect(self, filename: str, head: bytes) -> bool:
        h = head_text(head)
        return "<report" in h and ("<results" in h or "gmp" in h or "openvas" in h or "<omp" in h or "format_id" in h)

    def parse(self, stream: BinaryIO) -> ImportResult:
        root = _parse_xml(stream)
        results = list(root.iter("result"))
        if not results:
            raise ImportFormatError("Nenhum <result> do OpenVAS/Greenbone encontrado.")
        res = ImportResult()
        assets: dict[str, AssetIn] = {}
        cands: dict[str, CandidateIn] = {}
        order = ["info", "low", "medium", "high", "critical"]
        min_rank = order.index(self.min_severity) if self.min_severity in order else 1
        for r in results:
            host_el = r.find("host")
            if host_el is None:
                continue
            ip = (host_el.text or "").strip()
            if not ip:
                continue
            hostname = text(host_el, "hostname")
            if ip not in assets:
                assets[ip] = AssetIn(key=ip, ip=ip if _is_ip(ip) else None, hostname=hostname)
            port_txt = text(r, "port") or ""
            m = re.match(r"(\d+)/(\w+)", port_txt)
            port, proto = (int(m.group(1)), m.group(2)) if m else (None, "tcp")
            if port:
                res.services.append(ServiceIn(asset_key=ip, port=port, protocol=proto))
            nvt = r.find("nvt")
            if nvt is None:
                continue
            score_txt = text(r, "severity") or text(nvt, "cvss_base")
            score = float(score_txt) if score_txt and re.match(r"^\d+(\.\d+)?$", score_txt) else None
            sev = normalize_severity(text(r, "threat")) if text(r, "threat") else severity_from_score(score)
            if sev not in order or order.index(sev) < min_rank:
                continue
            oid = nvt.get("oid") or text(nvt, "name")
            c = cands.get(oid)
            if not c:
                tags = dict(part.split("=", 1) for part in (text(nvt, "tags") or "").split("|") if "=" in part)
                vector = tags.get("cvss_base_vector")
                if vector and not vector.startswith("CVSS:"):
                    vector = vector if vector.startswith("CVSS:3") else None  # v2 vectors are not scored
                cves = [ref.get("id") for ref in nvt.findall("refs/ref") if ref.get("type") == "cve"]
                urls = [ref.get("id") for ref in nvt.findall("refs/ref") if ref.get("type") == "url"]
                c = cands[oid] = CandidateIn(
                    rule_id=oid,
                    title=text(nvt, "name") or oid,
                    severity=sev,
                    cvss_vector=vector,
                    cvss_score=score,
                    cve_ids=sorted({c.upper() for c in cves if c}),
                    description="\n\n".join(x for x in [tags.get("summary"), tags.get("insight")] if x) or None,
                    solution=text(nvt, "solution") or tags.get("solution"),
                    references=[u for u in urls if u and u.startswith("http")][:15],
                )
            c.hits.append(
                CandidateHit(
                    asset_key=ip, port=port, protocol=proto, evidence=(text(r, "description") or "")[:4000] or None
                )
            )
        res.assets = list(assets.values())
        res.candidates = list(cands.values())
        return res


# ── masscan JSON ──────────────────────────────────────────────────────────────


class MasscanJsonImporter:
    name = "masscan"
    label = "masscan (JSON)"
    extensions = (".json",)

    def detect(self, filename: str, head: bytes) -> bool:
        h = head_text(head)
        return '"ip"' in h and '"ports"' in h and '"proto"' in h

    def parse(self, stream: BinaryIO) -> ImportResult:
        raw = stream.read().decode("utf-8", errors="replace").strip()
        # masscan writes a trailing comma before the closing bracket
        raw = re.sub(r",\s*\]\s*$", "]", raw)
        if not raw.startswith("["):
            raw = "[" + raw.rstrip(",") + "]"
        try:
            items = json.loads(raw)
        except ValueError as exc:
            raise ImportFormatError(f"JSON do masscan inválido: {exc}") from exc
        res = ImportResult()
        seen = set()
        for it in items:
            ip = it.get("ip")
            if not ip:
                continue
            if ip not in seen:
                seen.add(ip)
                res.assets.append(AssetIn(key=ip, ip=ip))
            for p in it.get("ports") or []:
                res.services.append(
                    ServiceIn(
                        asset_key=ip,
                        port=int(p["port"]),
                        protocol=p.get("proto", "tcp"),
                        state=p.get("status", "open"),
                        reason=p.get("reason"),
                    )
                )
        return res


# ── Generic CSV ───────────────────────────────────────────────────────────────

_CSV_ALIASES = {
    "ip": {"ip", "ip_address", "ipaddress", "host", "address", "endereço", "endereco"},
    "hostname": {"hostname", "fqdn", "dns", "name_host"},
    "port": {"port", "porta"},
    "protocol": {"protocol", "proto", "protocolo"},
    "service": {"service", "serviço", "servico", "svc"},
    "title": {"title", "name", "vulnerability", "finding", "título", "titulo", "achado", "plugin name"},
    "severity": {"severity", "risk", "severidade", "risco"},
    "description": {"description", "descrição", "descricao", "synopsis"},
    "solution": {"solution", "remediation", "recommendation", "solução", "solucao", "recomendação"},
    "cve": {"cve", "cves"},
    "cvss_vector": {"cvss_vector", "cvss vector", "vector", "vetor"},
}


class CsvImporter:
    name = "csv"
    label = "CSV genérico"
    extensions = (".csv",)

    def detect(self, filename: str, head: bytes) -> bool:
        return filename.lower().endswith(".csv")

    def parse(self, stream: BinaryIO) -> ImportResult:
        raw = stream.read().decode("utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(raw[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        reader = csv.DictReader(io.StringIO(raw), dialect=dialect)
        if not reader.fieldnames:
            raise ImportFormatError("CSV sem cabeçalho.")
        mapping = {}
        for col in reader.fieldnames:
            norm = (col or "").strip().lower()
            for field, aliases in _CSV_ALIASES.items():
                if norm in aliases and field not in mapping:
                    mapping[field] = col
        if "ip" not in mapping and "hostname" not in mapping:
            raise ImportFormatError(
                "O CSV precisa de uma coluna de ativo (ip, host, address ou hostname). "
                f"Colunas encontradas: {', '.join(reader.fieldnames)}"
            )
        res = ImportResult()
        assets: dict[str, AssetIn] = {}
        cands: dict[str, CandidateIn] = {}
        g = lambda row, f: (row.get(mapping[f]) or "").strip() if f in mapping else ""  # noqa: E731
        for row in reader:
            host = g(row, "ip") or g(row, "hostname")
            if not host:
                continue
            key = _asset_for_host(host, assets)
            if g(row, "hostname") and not assets[key].hostname and g(row, "hostname") != host:
                assets[key].hostname = g(row, "hostname")
            port = int(g(row, "port")) if g(row, "port").isdigit() else None
            if port:
                res.services.append(
                    ServiceIn(
                        asset_key=key,
                        port=port,
                        protocol=g(row, "protocol") or "tcp",
                        service=g(row, "service") or None,
                    )
                )
            title = g(row, "title")
            if not title:
                continue
            c = cands.get(title)
            if not c:
                c = cands[title] = CandidateIn(
                    rule_id=title[:200],
                    title=title,
                    severity=normalize_severity(g(row, "severity"), "medium"),
                    cvss_vector=g(row, "cvss_vector") or None,
                    cve_ids=sorted({m.upper() for m in _CVE.findall(g(row, "cve"))}),
                    description=g(row, "description") or None,
                    solution=g(row, "solution") or None,
                )
            c.hits.append(CandidateHit(asset_key=key, port=port))
        res.assets = list(assets.values())
        res.candidates = list(cands.values())
        if not res.assets:
            raise ImportFormatError("Nenhuma linha com ativo no CSV.")
        return res


# ── PwnCortex JSON host list ──────────────────────────────────────────────────


class PwncortexJsonImporter:
    name = "pwncortex-json"
    label = 'Lista de hosts JSON ({"hosts": [...]})'
    extensions = (".json",)

    def detect(self, filename: str, head: bytes) -> bool:
        return '"hosts"' in head_text(head)

    def parse(self, stream: BinaryIO) -> ImportResult:
        try:
            data = json.loads(stream.read().decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ImportFormatError(f"JSON inválido: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("hosts"), list):
            raise ImportFormatError('Formato esperado: {"hosts": [{"ip": "...", "hostname": "...", "ports": [...]}]}')
        res = ImportResult()
        for h in data["hosts"]:
            if not isinstance(h, dict):
                continue
            ip = h.get("ip") or h.get("ip_address")
            host = ip or h.get("hostname")
            if not host:
                continue
            res.assets.append(AssetIn(key=host, ip=ip, hostname=h.get("hostname"), os=h.get("os")))
            for p in h.get("ports") or []:
                if isinstance(p, int):
                    res.services.append(ServiceIn(asset_key=host, port=p))
                elif isinstance(p, dict) and str(p.get("port", "")).isdigit():
                    res.services.append(
                        ServiceIn(
                            asset_key=host,
                            port=int(p["port"]),
                            protocol=p.get("protocol", "tcp"),
                            service=p.get("service"),
                            product=p.get("product"),
                            version=p.get("version"),
                        )
                    )
        return res
