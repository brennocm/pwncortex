"""Nmap XML (-oX). Also accepts masscan's Nmap-style XML output."""

import re
from typing import BinaryIO

from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException

from src.domain.common import severity_from_score
from src.domain.importers.base import (
    AssetIn,
    CandidateHit,
    CandidateIn,
    ImportFormatError,
    ImportResult,
    ServiceIn,
    head_text,
)

_VULNERS_LINE = re.compile(r"(CVE-\d{4}-\d{4,})\s+(\d+(?:\.\d+)?)\s+(\S+)?")
_CVE = re.compile(r"CVE-\d{4}-\d{4,}")
_VULN_STATE = re.compile(r"State:\s*(?:LIKELY\s+)?VULNERABLE", re.IGNORECASE)


class NmapImporter:
    name = "nmap"
    label = "Nmap XML"
    extensions = (".xml",)

    def detect(self, filename: str, head: bytes) -> bool:
        h = head_text(head)
        return "<nmaprun" in h

    def parse(self, stream: BinaryIO) -> ImportResult:
        try:
            root = ET.parse(stream, forbid_dtd=False, forbid_entities=True, forbid_external=True).getroot()
        except DefusedXmlException as exc:
            raise ImportFormatError("XML recusado: contém entidades/DTD não permitidos (proteção contra XXE).") from exc
        except ET.ParseError as exc:
            raise ImportFormatError(f"XML inválido: {exc}") from exc
        if root.tag != "nmaprun":
            raise ImportFormatError("Não é um XML do Nmap (raiz <nmaprun> ausente).")

        res = ImportResult()
        vulners: dict[str, CandidateIn] = {}
        vuln_scripts: dict[str, CandidateIn] = {}

        for host in root.iter("host"):
            status = host.find("status")
            if status is not None and status.get("state") not in (None, "up"):
                continue
            ip = None
            for addr in host.findall("address"):
                if addr.get("addrtype") in ("ipv4", "ipv6"):
                    ip = addr.get("addr")
                    break
            if not ip:
                continue
            hostname = None
            hn = host.find("hostnames")
            if hn is not None:
                names = hn.findall("hostname")
                user = [h.get("name") for h in names if h.get("type") == "user"]
                ptr = [h.get("name") for h in names if h.get("type") == "PTR"]
                hostname = (user or ptr or [h.get("name") for h in names] or [None])[0]
            os_name = None
            best_acc = -1
            os_el = host.find("os")
            if os_el is not None:
                for m in os_el.findall("osmatch"):
                    acc = int(m.get("accuracy") or 0)
                    if acc > best_acc:
                        best_acc, os_name = acc, m.get("name")
            extraports = []
            ports_el = host.find("ports")
            if ports_el is not None:
                for ep in ports_el.findall("extraports"):
                    extraports.append({"state": ep.get("state"), "count": int(ep.get("count") or 0)})
            host_scripts = {}
            hs = host.find("hostscript")
            if hs is not None:
                for sc in hs.findall("script"):
                    host_scripts[sc.get("id")] = (sc.get("output") or "").strip()

            res.assets.append(
                AssetIn(
                    key=ip,
                    ip=ip,
                    hostname=hostname,
                    os=os_name,
                    extraports=extraports or None,
                    host_scripts=host_scripts or None,
                )
            )
            for sid, out in host_scripts.items():
                self._script_candidates(sid, out, ip, None, "tcp", vulners, vuln_scripts)

            if ports_el is None:
                continue
            for p in ports_el.findall("port"):
                st = p.find("state")
                state = st.get("state") if st is not None else "unknown"
                svc = p.find("service")
                cpes = [c.text.strip() for c in (svc.findall("cpe") if svc is not None else []) if c.text]
                scripts = {sc.get("id"): (sc.get("output") or "").strip() for sc in p.findall("script")}
                port_no = int(p.get("portid"))
                proto = p.get("protocol") or "tcp"
                res.services.append(
                    ServiceIn(
                        asset_key=ip,
                        port=port_no,
                        protocol=proto,
                        state=state,
                        reason=st.get("reason") if st is not None else None,
                        service=svc.get("name") if svc is not None else None,
                        product=svc.get("product") if svc is not None else None,
                        version=svc.get("version") if svc is not None else None,
                        extrainfo=svc.get("extrainfo") if svc is not None else None,
                        cpe=", ".join(cpes) or None,
                        scripts=scripts or None,
                    )
                )
                for sid, out in scripts.items():
                    self._script_candidates(sid, out, ip, port_no, proto, vulners, vuln_scripts)

        res.candidates = list(vulners.values()) + list(vuln_scripts.values())
        if not res.assets:
            res.warnings.append("Nenhum host ativo no arquivo.")
        return res

    @staticmethod
    def _script_candidates(sid, output, ip, port, proto, vulners, vuln_scripts) -> None:
        if not output:
            return
        if sid == "vulners":
            for m in _VULNERS_LINE.finditer(output):
                cve, score = m.group(1), float(m.group(2))
                c = vulners.get(cve)
                if not c:
                    c = vulners[cve] = CandidateIn(
                        rule_id=cve,
                        title=cve,
                        severity=severity_from_score(score),
                        cvss_score=score,
                        cve_ids=[cve],
                        references=[f"https://nvd.nist.gov/vuln/detail/{cve}"],
                        description="Identificado pelo script NSE vulners a partir da versão do serviço. "
                        "Correlação por versão: confirme antes de reportar.",
                    )
                c.hits.append(CandidateHit(asset_key=ip, port=port, protocol=proto, evidence=m.group(0)))
            return
        if _VULN_STATE.search(output):
            c = vuln_scripts.get(sid)
            if not c:
                title_line = next(
                    (ln.strip() for ln in output.splitlines() if ln.strip() and "VULNERABLE" not in ln.upper()), sid
                )
                cves = sorted(set(_CVE.findall(output)))
                c = vuln_scripts[sid] = CandidateIn(
                    rule_id=f"nse:{sid}",
                    title=f"{title_line[:150]} ({sid})",
                    severity="high",
                    cve_ids=cves,
                    references=[f"https://nmap.org/nsedoc/scripts/{sid}.html"],
                    description=f"O script NSE `{sid}` reportou o alvo como vulnerável.",
                )
            c.hits.append(CandidateHit(asset_key=ip, port=port, protocol=proto, evidence=output[:4000]))
