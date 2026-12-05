import os

from src.data import models
from tests.conftest import upload


def test_create_project_seeds_checklist_and_report(client, project):
    pid = project["id"]
    assert project["stats"]["checklist_total"] == 125
    assert project["stats"]["progress"] == 0
    assert client.get(f"/projects/{pid}/report").status_code == 200
    items = client.get(f"/projects/{pid}/checklist").json()
    done = [i for i in items[:10]]
    for i in done:
        client.patch(f"/projects/{pid}/checklist/{i['id']}", json={"status": "done"})
    client.patch(f"/projects/{pid}/checklist/{items[10]['id']}", json={"status": "n/a"})
    stats = client.get(f"/projects/{pid}").json()["stats"]
    assert stats["checklist_done"] == 10 and stats["checklist_total"] == 124
    assert stats["progress"] == round(1000 / 124)


def test_invalid_dates_rejected(client):
    r = client.post("/projects", json={"name": "x", "start_date": "2026-12-10", "end_date": "2026-12-01"})
    assert r.status_code == 422


def test_delete_project_cascades_everything(client, project, db, env):
    pid = project["id"]
    upload(client, pid, "nmap_full.xml")
    client.post(f"/projects/{pid}/notes", json={"title": "n", "body": "10.0.0.5"})
    client.post(f"/projects/{pid}/findings", json={"title": "f"})
    assert os.path.isdir(env / "uploads" / pid)
    assert client.delete(f"/projects/{pid}").status_code == 204
    for model in (
        models.Node,
        models.Port,
        models.Note,
        models.ChecklistItem,
        models.Finding,
        models.Import,
        models.FindingCandidate,
        models.CandidateAsset,
        models.Job,
        models.Report,
    ):
        assert db.query(model).count() == 0, model.__name__
    assert not os.path.exists(env / "uploads" / pid)


def test_archive(client, project):
    pid = project["id"]
    assert client.patch(f"/projects/{pid}", json={"status": "archived"}).json()["status"] == "archived"
    assert client.get("/projects?status=active").json() == []
