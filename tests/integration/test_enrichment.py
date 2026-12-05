import json

from src.data import models
from src.domain.enrichment import sources
from src.domain.enrichment.sources import NvdClient, cpe_match_strings
from tests.conftest import upload

NVD_ITEM = {
    "cve": {
        "id": "CVE-2021-41773",
        "descriptions": [{"lang": "en", "value": "Path traversal in Apache HTTP Server 2.4.49."}],
        "metrics": {
            "cvssMetricV31": [
                {
                    "type": "Primary",
                    "cvssData": {"vectorString": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N", "baseScore": 7.5},
                }
            ]
        },
        "weaknesses": [{"description": [{"value": "CWE-22"}]}],
        "references": [{"url": "https://httpd.apache.org/security/vulnerabilities_24.html"}],
    }
}


def test_cpe_match_strings():
    p = models.Port(cpe="cpe:/a:apache:http_server:2.4.49, cpe:/o:linux:linux_kernel", version="2.4.49")
    assert cpe_match_strings(p) == ["cpe:2.3:a:apache:http_server:2.4.49"]
    p = models.Port(cpe="cpe:/a:openbsd:openssh", version="8.2p1 Ubuntu 4ubuntu0.5")
    assert cpe_match_strings(p) == ["cpe:2.3:a:openbsd:openssh:8.2p1"]
    assert cpe_match_strings(models.Port(cpe="cpe:/a:vendor:product", version=None)) == []


def test_nvd_enrichment_creates_kev_flagged_candidates(client, project, monkeypatch, db):
    pid = project["id"]
    upload(client, pid, "nmap_full.xml")
    queries = []

    class FakeClient(NvdClient):
        def cves_for_cpe(self, match):
            queries.append(match)
            return [sources._parse_nvd_cve(NVD_ITEM)] if "http_server" in match else []

    monkeypatch.setattr(sources, "NvdClient", lambda *a, **k: FakeClient(None, sleep=lambda s: None))
    kev = {
        "vulnerabilities": [
            {"cveID": "CVE-2021-41773", "vulnerabilityName": "Apache Path Traversal", "dateAdded": "2021-11-03"}
        ]
    }
    r = client.post("/enrichment/kev/upload", files={"file": ("kev.json", json.dumps(kev).encode())})
    assert r.json() == {"entries": 1}
    job = client.post(f"/projects/{pid}/enrich/nvd").json()
    assert job["status"] == "done", job
    assert set(queries) == {"cpe:2.3:a:apache:http_server:2.4.49", "cpe:2.3:a:openbsd:openssh:8.2p1"}
    cand = next(c for c in client.get(f"/projects/{pid}/candidates").json() if c["source"] == "nvd")
    assert cand["cve_ids"] == ["CVE-2021-41773"] and cand["kev"] is True
    assert cand["cvss_vector"].startswith("CVSS:3.1/") and cand["severity"] == "high"
    # second run uses the cache
    job = client.post(f"/projects/{pid}/enrich/nvd").json()
    assert job["result"]["cached"] == 2 and job["result"]["queried"] == 0
    assert len(queries) == 2


def test_offline_blocks_network_enrichment(client, project):
    client.patch("/settings", json={"offline": True})
    assert client.post(f"/projects/{project['id']}/enrich/nvd").status_code == 409
    assert client.post("/enrichment/kev/update").status_code == 409
    assert client.get("/settings").json()["offline"] is True


def test_kev_flag_on_findings(client, project):
    pid = project["id"]
    kev = {"vulnerabilities": [{"cveID": "CVE-2017-0144"}]}
    client.post("/enrichment/kev/upload", files={"file": ("kev.json", json.dumps(kev).encode())})
    f = client.post(f"/projects/{pid}/findings", json={"title": "x", "cve_ids": ["cve-2017-0144"]}).json()
    assert f["cve_ids"] == ["CVE-2017-0144"] and f["kev"] is True
