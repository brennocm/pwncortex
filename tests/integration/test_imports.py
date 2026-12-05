import pytest

from src.data import models
from tests.conftest import upload


def _assets(client, pid):
    return {a["label"]: a for a in client.get(f"/projects/{pid}/assets").json()}


def test_nmap_import_fills_os_ports_and_candidates(client, project):
    pid = project["id"]
    r = upload(client, pid, "nmap_full.xml")
    assert r.status_code == 202, r.text
    job = client.get(f"/jobs/{r.json()['job_id']}").json()
    assert job["status"] == "done", job
    counts = job["result"]["counts"]
    assert counts["assets_created"] == 2  # host down skipped
    assets = _assets(client, pid)
    dc = client.get(f"/projects/{pid}/assets/{assets['10.0.0.5']['id']}").json()
    assert dc["hostname"] == "dc01.acme.local"
    assert dc["os_info"] == "Microsoft Windows Server 2008 R2"  # B8: best osmatch
    assert dc["extraports"] == [{"state": "closed", "count": 995}]
    assert {p["port_number"] for p in dc["ports"]} == {22, 80, 445}
    http = next(p for p in dc["ports"] if p["port_number"] == 80)
    assert "CVE-2021-41773" in http["scripts"]["vulners"]
    cands = client.get(f"/projects/{pid}/candidates").json()
    titles = {c["title"] for c in cands}
    assert "CVE-2021-42013" in titles and "CVE-2021-41773" in titles
    ms17 = next(c for c in cands if c["rule_id"] == "nse:smb-vuln-ms17-010")
    assert ms17["cve_ids"] == ["CVE-2017-0143"]


def test_reimport_is_idempotent_and_updates(client, project, db):
    pid = project["id"]
    upload(client, pid, "nmap_full.xml")
    assert upload(client, pid, "nmap_full.xml").status_code == 409  # same file
    assert upload(client, pid, "nmap_full.xml", force="true").status_code == 202
    n_ports = db.query(models.Port).count()
    n_cands = db.query(models.FindingCandidate).count()
    n_hits = db.query(models.CandidateAsset).count()
    upload(client, pid, "nmap_full.xml", force="true")
    assert (
        db.query(models.Port).count(),
        db.query(models.FindingCandidate).count(),
        db.query(models.CandidateAsset).count(),
    ) == (n_ports, n_cands, n_hits)
    # B9: extraports replaced, hostname updated on rescan
    upload(client, pid, "nmap_rescan.xml")
    a = _assets(client, pid)["10.0.0.5"]
    dc = client.get(f"/projects/{pid}/assets/{a['id']}").json()
    assert dc["hostname"] == "dc01-new.acme.local"
    assert dc["extraports"] == [{"state": "filtered", "count": 990}]
    assert {p["port_number"] for p in dc["ports"]} == {22, 80, 445, 3389}


def test_xxe_is_refused(client, project):
    r = upload(client, project["id"], "xxe.xml")
    job = client.get(f"/jobs/{r.json()['job_id']}").json()
    assert job["status"] == "failed"
    assert "XXE" in job["error"]
    assert client.get(f"/projects/{project['id']}/assets").json() == []


@pytest.mark.parametrize(
    "name,importer,assets,candidates",
    [
        ("scan.nessus", "nessus", {"10.0.0.5", "10.0.0.20"}, 2),
        ("nuclei.jsonl", "nuclei", {"10.0.0.5", "https://app.acme.com"}, 1),  # info below threshold
        ("burp.xml", "burp", {"203.0.113.10"}, 2),
        ("openvas.xml", "openvas", {"10.0.0.9"}, 1),
        ("masscan.json", "masscan", {"10.0.0.30"}, 0),
        ("findings.csv", "csv", {"10.0.0.40", "10.0.0.41"}, 1),
    ],
)
def test_scanner_formats(client, project, name, importer, assets, candidates):
    pid = project["id"]
    r = upload(client, pid, name)
    assert r.status_code == 202, r.text
    assert r.json()["importer"] == importer
    job = client.get(f"/jobs/{r.json()['job_id']}").json()
    assert job["status"] == "done", job
    assert set(_assets(client, pid)) == assets
    assert len(client.get(f"/projects/{pid}/candidates").json()) == candidates


def test_nessus_groups_hosts_and_keeps_vector(client, project):
    pid = project["id"]
    upload(client, pid, "scan.nessus")
    cands = {c["rule_id"]: c for c in client.get(f"/projects/{pid}/candidates").json()}
    smb = cands["57608"]
    assert smb["asset_count"] == 2
    assert smb["cvss_vector"].startswith("CVSS:3.0/")
    assert cands["97833"]["severity"] == "critical"
    assert cands["97833"]["cve_ids"] == ["CVE-2017-0143", "CVE-2017-0144"]


def test_masscan_merges_ports_of_same_ip(client, project):
    upload(client, project["id"], "masscan.json")
    a = _assets(client, project["id"])["10.0.0.30"]
    assert a["open_ports"] == 2


def test_text_upload_creates_linked_note(client, project):
    pid = project["id"]
    upload(client, pid, "nmap_full.xml")
    r = upload(client, pid, "notes.md", b"# shell\nGot shell on 10.0.0.9 via telnet")
    assert r.json()["note_id"]
    note = client.get(f"/projects/{pid}/notes").json()[0]
    assert note["linked_node_id"] == _assets(client, pid)["10.0.0.9"]["id"]


def test_unknown_format(client, project):
    r = upload(client, project["id"], "x.bin", b"\x00\x01binary")
    assert r.status_code == 415


def test_undo_import_removes_only_its_data(client, project, db):
    pid = project["id"]
    upload(client, pid, "nmap_full.xml")
    r = upload(client, pid, "nuclei.jsonl")
    imp_id = r.json()["import_id"]
    before_assets = set(_assets(client, pid))
    assert "https://app.acme.com" in before_assets
    r = client.post(f"/projects/{pid}/imports/{imp_id}/undo")
    assert r.status_code == 200 and r.json()["status"] == "undone"
    after = set(_assets(client, pid))
    assert after == {"10.0.0.5", "10.0.0.9"}  # nmap assets kept, nuclei-only asset removed
    assert not any(c["source"] == "nuclei" for c in client.get(f"/projects/{pid}/candidates?status=all").json())


def test_upload_limit(client, project, monkeypatch):
    monkeypatch.setenv("PWNCORTEX_MAX_UPLOAD_MB", "1")
    r = upload(client, project["id"], "big.xml", b"<nmaprun>" + b" " * (1024 * 1024 + 10))
    assert r.status_code == 413


def test_undo_keeps_data_a_later_import_also_saw(client, project):
    pid = project["id"]
    first = upload(client, pid, "nmap_full.xml").json()["import_id"]
    upload(client, pid, "nmap_rescan.xml")  # sees 10.0.0.5 again
    r = client.post(f"/projects/{pid}/imports/{first}/undo")
    assert r.status_code == 200
    after = _assets(client, pid)
    assert "10.0.0.5" in after  # shared with the rescan
    assert "10.0.0.9" not in after  # only the first scan had it
    assert after["10.0.0.5"]["open_ports"] >= 1
