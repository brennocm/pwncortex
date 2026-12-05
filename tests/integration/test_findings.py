import base64

from tests.conftest import upload

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
V98 = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"


def _asset_ids(client, pid):
    return {a["label"]: a["id"] for a in client.get(f"/projects/{pid}/assets").json()}


def test_cvss_vector_drives_severity(client, project):
    pid = project["id"]
    r = client.post(f"/projects/{pid}/findings", json={"title": "RCE", "cvss_vector": V98})
    f = r.json()
    assert (f["cvss_score"], f["severity"], f["cvss_version"]) == (9.8, "critical", "3.1")
    assert client.post("/cvss/score", json={"vector": "CVSS:3.1/AV:X"}).status_code == 422
    r = client.patch(f"/projects/{pid}/findings/{f['id']}", json={"cvss_vector": "CVSS:3.1/AV:X"})
    assert r.status_code == 422
    v4 = "CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N"
    f = client.patch(f"/projects/{pid}/findings/{f['id']}", json={"cvss_vector": v4}).json()
    assert (f["cvss_version"], f["cvss_score"], f["severity"]) == ("4.0", 9.3, "critical")


def test_severity_override_needs_reason(client, project):
    pid = project["id"]
    fid = client.post(f"/projects/{pid}/findings", json={"title": "x", "cvss_vector": V98}).json()["id"]
    assert client.patch(f"/projects/{pid}/findings/{fid}", json={"severity": "medium"}).status_code == 422
    f = client.patch(
        f"/projects/{pid}/findings/{fid}", json={"severity": "medium", "severity_override_reason": "Exige VPN"}
    ).json()
    assert f["severity"] == "medium" and f["severity_override_reason"] == "Exige VPN"
    f = client.patch(f"/projects/{pid}/findings/{fid}", json={"severity_override_reason": ""}).json()
    assert f["severity"] == "critical" and f["severity_override_reason"] is None
    # no vector: severity is free
    fid2 = client.post(f"/projects/{pid}/findings", json={"title": "y", "severity": "low"}).json()["id"]
    assert client.patch(f"/projects/{pid}/findings/{fid2}", json={"severity": "high"}).json()["severity"] == "high"


def test_assets_must_belong_to_project(client, project):
    pid = project["id"]
    other = client.post("/projects", json={"name": "Outro"}).json()["id"]
    upload(client, other, "nmap_full.xml")
    foreign = list(_asset_ids(client, other).values())[0]
    r = client.post(f"/projects/{pid}/findings", json={"title": "x", "assets": [{"node_id": foreign}]})
    assert r.status_code == 422


def test_from_template_assets_and_risk(client, project):
    pid = project["id"]
    upload(client, pid, "nmap_full.xml")
    ids = _asset_ids(client, pid)
    tpl = next(
        t for t in client.get("/library/finding-templates").json() if t["title"].startswith("Vulnerabilidade MS17")
    )
    r = client.post(
        f"/projects/{pid}/findings/from-template",
        json={"template_id": tpl["id"], "assets": [{"node_id": ids["10.0.0.5"]}, {"node_id": ids["10.0.0.9"]}]},
    )
    f = r.json()
    assert r.status_code == 201 and f["source"] == "template" and len(f["assets"]) == 2
    assert f["severity"] == tpl["severity"] and f["recommendation_md"]
    risk = {a["label"]: a["risk"] for a in client.get(f"/projects/{pid}/assets").json()}
    assert risk["10.0.0.5"] == f["severity"]  # B1: lower-case risk feeds the graph
    graph = client.get(f"/projects/{pid}/assets/graph").json()["elements"]
    assert any(e["data"].get("risk") == f["severity"] for e in graph)
    assert any(e["data"]["type"] == "group" and e["data"]["label"] == "10.0.0.0/24" for e in graph)
    # fixed findings no longer drive risk
    client.patch(f"/projects/{pid}/findings/{f['id']}", json={"remediation_status": "fixed"})
    assert {a["label"]: a["risk"] for a in client.get(f"/projects/{pid}/assets").json()}["10.0.0.5"] is None


def test_evidence_and_attachments(client, project):
    pid = project["id"]
    fid = client.post(f"/projects/{pid}/findings", json={"title": "x"}).json()["id"]
    r = client.post(f"/projects/{pid}/attachments", files={"file": ("shot.png", PNG)})
    assert r.status_code == 201
    att = r.json()
    assert att["mime"] == "image/png" and att["markdown"] == f"![shot](attachment:{att['id']})"
    img = client.get(f"/projects/{pid}/attachments/{att['id']}")
    assert img.status_code == 200 and img.content == PNG
    assert "sandbox" in img.headers["content-security-policy"]
    html = client.post(f"/projects/{pid}/attachments", files={"file": ("x.png", b"<svg onload=alert(1)>\x00")})
    assert html.status_code == 415
    e = client.post(f"/projects/{pid}/findings/{fid}/evidences", json={"title": "Print", "body_md": att["markdown"]})
    assert e.status_code == 201
    f = client.get(f"/projects/{pid}/findings/{fid}").json()
    assert f["evidence_count"] == 1 and f["evidences"][0]["title"] == "Print"
    other = client.post("/projects", json={"name": "Outro"}).json()["id"]
    assert client.get(f"/projects/{other}/attachments/{att['id']}").status_code == 404


def test_bulk_reorder_and_save_template(client, project):
    pid = project["id"]
    a = client.post(f"/projects/{pid}/findings", json={"title": "A"}).json()["id"]
    b = client.post(f"/projects/{pid}/findings", json={"title": "B"}).json()["id"]
    client.post(f"/projects/{pid}/findings/reorder", json={"ids": [b, a]})
    assert [f["title"] for f in client.get(f"/projects/{pid}/findings").json()] == ["B", "A"]
    client.post(f"/projects/{pid}/findings/bulk", json={"ids": [a, b], "workflow_status": "ready"})
    assert {f["workflow_status"] for f in client.get(f"/projects/{pid}/findings").json()} == {"ready"}
    t = client.post(f"/projects/{pid}/findings/{a}/save-as-template").json()
    assert t["title"] == "A"
    client.post(f"/projects/{pid}/findings/bulk", json={"ids": [a], "delete": True})
    assert len(client.get(f"/projects/{pid}/findings").json()) == 1


def test_promote_note(client, project):
    pid = project["id"]
    upload(client, pid, "nmap_full.xml")
    n = client.post(f"/projects/{pid}/notes", json={"title": "Telnet aberto", "body": "10.0.0.9 aceita telnet"}).json()
    assert n["linked_node_id"]
    f = client.post(f"/projects/{pid}/notes/{n['id']}/promote")
    assert f.status_code == 201 and f.json()["assets"][0]["label"] == "10.0.0.9"
    assert client.post(f"/projects/{pid}/notes/{n['id']}/promote").status_code == 409


def test_template_library_import_export(client):
    exported = client.get("/library/finding-templates/export")
    data = exported.json()
    assert data["format"] == "pwncortex-finding-templates" and len(data["templates"]) == 25
    r = client.post(
        "/library/finding-templates/import",
        files={"file": ("t.json", b'{"templates": [{"title": "Novo", "severity": "low"}, {"x": 1}]}')},
    )
    assert r.json()["created"] == 1 and len(r.json()["errors"]) == 1
