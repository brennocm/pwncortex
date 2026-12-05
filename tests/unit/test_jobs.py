from src.data import models
from src.domain import jobs


def _ok(ctx, value):
    ctx.progress(50, "meio")
    return {"value": value}


def _expected(ctx):
    raise jobs.JobError("falha conhecida")


def _crash(ctx):
    raise RuntimeError("secret internal detail")


def test_job_lifecycle(db):
    j = jobs.submit(db, "t", None, _ok, 3)
    assert (j.status, j.progress) == ("done", 100)
    assert jobs.submit(db, "t", None, _expected).error == "falha conhecida"
    crashed = jobs.submit(db, "t", None, _crash)
    assert crashed.status == "failed" and "secret" not in crashed.error


def test_interrupted_jobs_fail_on_startup(db):
    db.add(models.Job(kind="x", status="running"))
    db.commit()
    assert jobs.fail_interrupted(db) == 1
    assert db.query(models.Job).one().status == "failed"


def test_interrupted_imports_become_failed(db):
    p = models.Project(name="x")
    db.add(p)
    db.flush()
    imp = models.Import(project_id=p.id, importer="nmap", filename="x.xml", sha256="0", status="running")
    db.add(imp)
    db.commit()
    jobs.fail_interrupted(db)
    db.refresh(imp)
    assert imp.status == "failed"
