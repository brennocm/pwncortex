import base64

from src.data import models
from src.domain.reports.engine import RestrictedFetcher, markdown_html
from tests.conftest import upload
from tests.integration.test_findings import PNG

V = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"


def _ready_finding(client, pid, **extra):
    upload(client, pid, "nmap_full.xml")
    node = client.get(f"/projects/{pid}/assets").json()[0]["id"]
    body = {
        "title": "RCE",
        "cvss_vector": V,
        "workflow_status": "ready",
        "recommendation_md": "Atualizar.",
        "assets": [{"node_id": node}],
        **extra,
    }
    return client.post(f"/projects/{pid}/findings", json=body).json()


def test_report_text_persists_and_preflight(client, project):
    pid = project["id"]
    r = client.get(f"/projects/{pid}/report").json()
    assert any("Nenhum achado" in w for w in r["warnings"])
    r = client.put(f"/projects/{pid}/report", json={"executive_summary_md": "# Resumo"}).json()
    assert r["executive_summary_md"] == "# Resumo"
    assert client.get(f"/projects/{pid}/report").json()["executive_summary_md"] == "# Resumo"  # B4


def test_preview_and_versions(client, project):
    pid = project["id"]
    att = client.post(f"/projects/{pid}/attachments", files={"file": ("s.png", PNG)}).json()
    f = _ready_finding(client, pid, description_md=f"Veja {att['markdown']}")
    client.post(f"/projects/{pid}/findings/{f['id']}/evidences", json={"title": "e", "body_md": "```\nid\n```"})
    pdf = client.get(f"/projects/{pid}/report/preview.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert pdf.headers["x-blocked-urls"] == "0"
    job = client.post(f"/projects/{pid}/report/render", json={"label": "v1.0"}).json()
    assert job["status"] == "done", job
    versions = client.get(f"/projects/{pid}/report/versions").json()
    assert versions[0]["label"] == "v1.0" and versions[0]["findings_count"] == 1
    dl = client.get(f"/projects/{pid}/report/versions/{versions[0]['id']}/pdf")
    assert dl.content.startswith(b"%PDF") and "attachment" in dl.headers["content-disposition"]


def test_markdown_is_sanitized():
    html = markdown_html("<script>alert(1)</script> [x](javascript:alert(1)) ![i](http://evil/x.png)")
    assert "<script" not in html and 'href="javascript' not in html


def test_fetcher_blocks_remote_and_local_urls(db, project):
    f = RestrictedFetcher(db, project["id"], None)
    for url in ("http://169.254.169.254/latest", "file:///etc/passwd", "https://example.com/x.png"):
        try:
            f.fetch(url)
        except ValueError:
            pass
        else:
            raise AssertionError(f"{url} was fetched")


def test_template_cannot_reach_network_or_escape_sandbox(client, project):
    pid = project["id"]
    tpl = client.get("/library/report-templates").json()[0]
    assert tpl["is_builtin"]
    assert client.patch(f"/library/report-templates/{tpl['id']}", json={"html": "x"}).status_code == 403
    copy = client.post(f"/library/report-templates/{tpl['id']}/duplicate").json()
    html = '<img src="http://127.0.0.1:9/x.png"><link rel="stylesheet" href="file:///etc/passwd">{{ project.name }}'
    r = client.post(
        f"/library/report-templates/{copy['id']}/preview", json={"project_id": pid, "html": html, "css": ""}
    )
    assert r.status_code == 200 and int(r.headers["x-blocked-urls"]) == 2
    evil = "{{ ''.__class__.__mro__[1].__subclasses__() }}"
    r = client.post(f"/library/report-templates/{copy['id']}/preview", json={"project_id": pid, "html": evil})
    assert r.status_code == 422


def test_cross_project_attachment_not_rendered(client, project, db):
    pid = project["id"]
    other = client.post("/projects", json={"name": "Outro"}).json()["id"]
    att = client.post(f"/projects/{other}/attachments", files={"file": ("s.png", PNG)}).json()
    f = RestrictedFetcher(db, pid, None)
    try:
        f.fetch(f"pwnc://attachment/{att['id']}")
        raise AssertionError("foreign attachment fetched")
    except ValueError:
        pass


def test_template_assets(client, project):
    tpl = client.get("/library/report-templates").json()[0]
    copy = client.post(f"/library/report-templates/{tpl['id']}/duplicate").json()
    r = client.post(
        f"/library/report-templates/{copy['id']}/assets", data={"name": "logo.png"}, files={"file": ("logo.png", PNG)}
    )
    assert r.status_code == 201 and r.json()["assets"][0]["name"] == "logo.png"
    html = "<img src=\"{{ asset('logo.png') }}\">"
    r = client.post(f"/library/report-templates/{copy['id']}/preview", json={"project_id": project["id"], "html": html})
    assert r.headers["x-blocked-urls"] == "0"
    assert base64  # keep import


def test_in_review_findings_optional(client, project, db):
    pid = project["id"]
    _ready_finding(client, pid, workflow_status="in_review")
    from src.domain.reports.engine import build_context

    p = db.get(models.Project, pid)
    assert build_context(db, p)["findings"] == []
    client.put(f"/projects/{pid}/report", json={"include_in_review": True})
    db.expire_all()
    ctx = build_context(db, p)
    assert len(ctx["findings"]) == 1 and ctx["has_in_review"]
