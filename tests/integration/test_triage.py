from src.data import models
from tests.conftest import upload


def _cands(client, pid, status="pending"):
    return {c["rule_id"]: c for c in client.get(f"/projects/{pid}/candidates?status={status}").json()}


def test_accept_with_template_moves_assets_and_evidence(client, project):
    pid = project["id"]
    upload(client, pid, "scan.nessus")
    smb = _cands(client, pid)["57608"]
    sugg = client.get(f"/projects/{pid}/candidates/{smb['id']}/template-suggestions").json()
    tpl = next(s for s in sugg if "SMB" in s["title"])
    r = client.post(
        f"/projects/{pid}/candidates/{smb['id']}/action", json={"action": "accept", "template_id": tpl["template_id"]}
    )
    assert r.status_code == 200
    f = client.get(f"/projects/{pid}/findings/{r.json()['finding_id']}").json()
    assert f["title"] == "Assinatura SMB não exigida"
    assert f["cvss_vector"].startswith("CVSS:3.0/")  # scanner vector wins over the template default
    assert len(f["assets"]) == 2 and {a["port"] for a in f["assets"]} == {"445/tcp"}
    assert f["evidences"][0]["title"] == "Saída da ferramenta (nessus)"
    assert "57608" not in _cands(client, pid)


def test_discarded_candidates_stay_discarded(client, project, db):
    pid = project["id"]
    upload(client, pid, "scan.nessus")
    c = _cands(client, pid)["97833"]
    client.post(f"/projects/{pid}/candidates/{c['id']}/action", json={"action": "discard"})
    upload(client, pid, "scan.nessus", force="true")
    assert "97833" not in _cands(client, pid)
    assert db.query(models.FindingCandidate).filter_by(rule_id="97833").count() == 1


def test_new_hits_for_accepted_candidate_go_to_the_finding(client, project):
    pid = project["id"]
    upload(client, pid, "nmap_full.xml")
    c = _cands(client, pid)["CVE-2021-41773"]
    fid = client.post(f"/projects/{pid}/candidates/{c['id']}/action", json={"action": "accept"}).json()["finding_id"]
    xml = (upload.__globals__["FIXTURES"] / "nmap_full.xml").read_text().replace("10.0.0.5", "10.0.0.6")
    upload(client, pid, "other.xml", xml.encode())
    f = client.get(f"/projects/{pid}/findings/{fid}").json()
    assert {a["label"] for a in f["assets"]} == {"10.0.0.5", "10.0.0.6"}


def test_merge_into_finding_and_merge_candidates(client, project):
    pid = project["id"]
    upload(client, pid, "nmap_full.xml")
    upload(client, pid, "nuclei.jsonl")
    cands = client.get(f"/projects/{pid}/candidates").json()
    nse = next(c for c in cands if c["source"] == "nmap" and c["rule_id"] == "CVE-2021-41773")
    nuc = next(c for c in cands if c["source"] == "nuclei")
    assert nuc["id"] in nse["same_cve_as"]  # cross-tool duplicate hint
    r = client.post(f"/projects/{pid}/candidates/merge", json={"keep_id": nuc["id"], "merge_ids": [nse["id"]]})
    assert r.json()["merged"] == 1
    fid = client.post(f"/projects/{pid}/findings", json={"title": "Path traversal"}).json()["id"]
    client.post(f"/projects/{pid}/candidates/{nuc['id']}/action", json={"action": "merge", "finding_id": fid})
    f = client.get(f"/projects/{pid}/findings/{fid}").json()
    assert f["cve_ids"] == ["CVE-2021-41773"] and len(f["assets"]) >= 1


def test_bulk_defer_and_reopen(client, project):
    pid = project["id"]
    upload(client, pid, "scan.nessus")
    ids = [c["id"] for c in client.get(f"/projects/{pid}/candidates").json()]
    assert client.post(f"/projects/{pid}/candidates/bulk", json={"ids": ids, "action": "defer"}).json()["done"] == 2
    assert client.get(f"/projects/{pid}/candidates").json() == []
    client.post(f"/projects/{pid}/candidates/bulk", json={"ids": ids, "action": "reopen"})
    assert len(client.get(f"/projects/{pid}/candidates").json()) == 2
